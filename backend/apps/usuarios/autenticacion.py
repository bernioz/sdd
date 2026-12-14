"""
Flujo de autenticación por sesión con doble factor por correo (obligatorio para todos).

1. `iniciar_sesion`: valida correo + contraseña. NO inicia la sesión: guarda una
   "preautenticación" de corta duración en la sesión anónima y envía un código
   de 6 dígitos al correo del usuario.
2. `verificar_segundo_factor`: valida el código e inicia la sesión marcada como
   verificada (django-otp, dispositivo `EmailDevice`).
3. `reenviar_codigo`: envía un código nuevo (con espera mínima entre envíos).

En desarrollo (`DEBUG`) con `MFA_CODIGO_FIJO_DEV`, el código enviado es ese valor fijo.
"""

import time
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django_otp import login as otp_login
from django_otp.plugins.otp_email.models import EmailDevice
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.contexto import Contexto
from apps.core.errores import ErrorNegocio

from .models import Usuario

CLAVE_PREAUTH = "_sdd_preauth"
BACKEND = "django.contrib.auth.backends.ModelBackend"

AUTENTICADO = "autenticado"
REQUIERE_2FA = "requiere_2fa"


def _registrar(request, accion, objeto=None, datos=None, actor=None):
    ctx = Contexto.desde_request(request)
    if actor is not None:
        ctx = Contexto(actor=actor, ip=ctx.ip, user_agent=ctx.user_agent)
    with transaction.atomic():
        registrar_evento(ctx, accion, objeto, datos)


# --------------------------------------------------------------- preauth --
def _guardar_preauth(request, usuario):
    request.session[CLAVE_PREAUTH] = {
        "uid": usuario.pk,
        "exp": time.time() + settings.MFA_PREAUTH_SEGUNDOS,
        "intentos": 0,
        "ultimo_envio": time.time(),
    }


def _leer_preauth(request):
    datos = request.session.get(CLAVE_PREAUTH)
    if not datos:
        return None, None
    if datos["exp"] < time.time():
        request.session.pop(CLAVE_PREAUTH, None)
        return None, None
    usuario = Usuario.objects.filter(pk=datos["uid"], is_active=True).first()
    if usuario is None:
        request.session.pop(CLAVE_PREAUTH, None)
        return None, None
    return usuario, datos


def _preauth_obligatoria(request):
    usuario, datos = _leer_preauth(request)
    if usuario is None:
        raise ErrorNegocio(
            "La verificación expiró o no existe. Inicia sesión de nuevo.",
            codigo="preautenticacion_expirada",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return usuario, datos


def _contar_fallo(request, usuario, datos):
    datos["intentos"] += 1
    _registrar(request, acciones.MFA_FALLIDO, usuario, {"intento": datos["intentos"]}, actor=usuario)
    if datos["intentos"] >= settings.MFA_MAX_INTENTOS:
        request.session.pop(CLAVE_PREAUTH, None)
        raise ErrorNegocio(
            "Demasiados intentos fallidos. Inicia sesión de nuevo.",
            codigo="mfa_bloqueado",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    request.session[CLAVE_PREAUTH] = datos
    raise ErrorNegocio(
        "El código es incorrecto o ya venció.",
        codigo="codigo_invalido",
        detalles={"intentos_restantes": settings.MFA_MAX_INTENTOS - datos["intentos"]},
    )


def _completar_login(request, usuario, dispositivo=None):
    request.session.pop(CLAVE_PREAUTH, None)
    login(request, usuario, backend=BACKEND)  # rota la clave de sesión (evita fijación)
    if dispositivo is not None:
        otp_login(request, dispositivo)
    _registrar(request, acciones.LOGIN_EXITOSO, usuario, {"mfa": dispositivo is not None}, actor=usuario)


# ------------------------------------------------------- código por correo --
def _dispositivo(usuario):
    dispositivo = EmailDevice.objects.filter(user=usuario).first()
    if dispositivo is None:
        dispositivo = EmailDevice.objects.create(user=usuario, name="Correo", confirmed=True)
    return dispositivo


def _codigo_fijo():
    fijo = getattr(settings, "MFA_CODIGO_FIJO_DEV", "")
    return fijo if settings.DEBUG and fijo else ""


def enmascarar(correo):
    usuario, _, dominio = correo.partition("@")
    return f"{usuario[:2]}{'•' * max(len(usuario) - 2, 1)}@{dominio}"


def _enviar_codigo(request, usuario):
    dispositivo = _dispositivo(usuario)
    minutos = max(settings.MFA_CODIGO_SEGUNDOS // 60, 1)
    fijo = _codigo_fijo()
    if fijo:
        dispositivo.token = fijo
        dispositivo.valid_until = timezone.now() + timedelta(seconds=settings.MFA_CODIGO_SEGUNDOS)
        dispositivo.save(update_fields=["token", "valid_until"])
    else:
        dispositivo.generate_token(valid_secs=settings.MFA_CODIGO_SEGUNDOS)
    send_mail(
        subject="Tu código para iniciar sesión",
        message=(
            f"Hola {usuario.nombre}:\n\n"
            f"Tu código para iniciar sesión en el Sistema de Gestión Documental es: {dispositivo.token}\n\n"
            f"Vence en {minutos} minutos y solo sirve una vez. Si no intentaste iniciar sesión, "
            "cambia tu contraseña y avisa a un administrador.\n"
        ),
        from_email=None,
        recipient_list=[usuario.email],
        fail_silently=False,
    )
    _registrar(request, acciones.MFA_CODIGO_ENVIADO, usuario, {"canal": "correo"}, actor=usuario)
    return enmascarar(usuario.email)


def _codigo_valido(dispositivo, codigo):
    return dispositivo.verify_token(codigo)


# ----------------------------------------------------------------- flujo --
def iniciar_sesion(request, email, password):
    """Devuelve el correo enmascarado al que se envió el código."""
    usuario = authenticate(request, username=email.strip().lower(), password=password)
    if usuario is None:
        _registrar(request, acciones.LOGIN_FALLIDO, datos={"email": email.strip().lower()[:254]})
        # Mismo mensaje para correo inexistente, contraseña errónea o cuenta
        # desactivada: no se revela qué cuentas existen.
        raise AuthenticationFailed("Correo o contraseña incorrectos.")

    logout(request)  # descarta cualquier sesión previa en este navegador
    _guardar_preauth(request, usuario)
    return _enviar_codigo(request, usuario)


def reenviar_codigo(request):
    usuario, datos = _preauth_obligatoria(request)
    ultimo = datos.get("ultimo_envio", 0)
    espera = settings.MFA_ESPERA_REENVIO_SEGUNDOS - (time.time() - ultimo)
    if espera > 0:
        raise ErrorNegocio(
            f"Espera {int(espera) + 1} segundos antes de pedir un código nuevo.",
            codigo="espera_reenvio", detalles={"segundos": int(espera) + 1}, status_code=429,
        )
    datos["ultimo_envio"] = time.time()
    request.session[CLAVE_PREAUTH] = datos
    return _enviar_codigo(request, usuario)


def verificar_segundo_factor(request, codigo):
    usuario, datos = _preauth_obligatoria(request)
    dispositivo = _dispositivo(usuario)
    if not _codigo_valido(dispositivo, codigo):
        _contar_fallo(request, usuario, datos)
    _completar_login(request, usuario, dispositivo)
    return usuario


def cerrar_sesion(request):
    if request.user.is_authenticated:
        _registrar(request, acciones.LOGOUT, request.user)
    logout(request)
