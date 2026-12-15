"""
Recuperar la contraseña olvidada desde el inicio de sesión (S-151).

1. `solicitar(request, email)`: si hay un usuario ACTIVO con ese correo, le envía
   un código de 6 dígitos. La respuesta es la misma exista o no la cuenta (no se
   revela qué correos están registrados). El estado se guarda en la sesión
   anónima (en la base de datos, solo la huella HMAC del código, nunca el código).
2. `reenviar(request)`: código nuevo, con la misma espera mínima que el 2FA.
3. `confirmar(request, codigo, nueva)`: valida el código (vence, un solo uso,
   intentos limitados) y fija la nueva contraseña. Al cambiar la contraseña,
   Django invalida las sesiones abiertas del usuario. No inicia sesión: la
   persona entra después con su correo, la contraseña nueva y el código 2FA.

En desarrollo, con `MFA_CODIGO_FIJO_DEV`, el código es ese valor fijo (S-125).
"""

import hashlib
import hmac
import secrets
import time

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from rest_framework import status

from apps.auditoria import acciones
from apps.core.errores import ErrorNegocio

from .autenticacion import _codigo_fijo, _registrar
from .models import Usuario

CLAVE = "_sdd_recuperar"
MENSAJE_ENVIADO = (
    "Si el correo corresponde a una cuenta activa, te enviamos un código para restablecer la contraseña."
)


def _huella(codigo):
    return hmac.new(settings.SECRET_KEY.encode(), f"recuperar:{codigo}".encode(), hashlib.sha256).hexdigest()


def _nuevo_codigo():
    return _codigo_fijo() or f"{secrets.randbelow(10**6):06d}"


def _enviar(request, usuario, datos):
    codigo = _nuevo_codigo()
    datos.update(huella=_huella(codigo), exp=time.time() + settings.MFA_CODIGO_SEGUNDOS, ultimo_envio=time.time())
    minutos = max(settings.MFA_CODIGO_SEGUNDOS // 60, 1)
    send_mail(
        subject="Código para restablecer tu contraseña",
        message=(
            f"Hola {usuario.nombre}:\n\n"
            f"Tu código para restablecer la contraseña del Sistema de Gestión Documental es: {codigo}\n\n"
            f"Vence en {minutos} minutos y solo sirve una vez. Si no lo pediste, ignora este correo: "
            "tu contraseña no cambia.\n"
        ),
        from_email=None,
        recipient_list=[usuario.email],
        fail_silently=False,
    )
    _registrar(request, acciones.PASSWORD_RECUPERACION_SOLICITADA, usuario, {"canal": "correo"}, actor=usuario)


def _guardar(request, datos):
    request.session[CLAVE] = datos


def solicitar(request, email):
    email = (email or "").strip().lower()
    usuario = Usuario.objects.filter(email__iexact=email, is_active=True).first()
    # Sin cuenta: se guarda un estado "vacío" para que los pasos siguientes
    # respondan igual que con una cuenta real (código incorrecto).
    datos = {"uid": usuario.pk if usuario else None, "intentos": 0, "huella": "", "exp": 0, "ultimo_envio": time.time()}
    if usuario:
        _enviar(request, usuario, datos)
    else:
        _registrar(request, acciones.PASSWORD_RECUPERACION_SOLICITADA, datos={"email": email[:254], "existe": False})
    _guardar(request, datos)
    return MENSAJE_ENVIADO


def _estado(request):
    datos = request.session.get(CLAVE)
    if not datos:
        raise ErrorNegocio(
            "La solicitud expiró o no existe. Vuelve a pedir el código.",
            codigo="recuperacion_expirada", status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return datos


def reenviar(request):
    datos = _estado(request)
    espera = settings.MFA_ESPERA_REENVIO_SEGUNDOS - (time.time() - datos.get("ultimo_envio", 0))
    if espera > 0:
        raise ErrorNegocio(
            f"Espera {int(espera) + 1} segundos antes de pedir un código nuevo.",
            codigo="espera_reenvio", detalles={"segundos": int(espera) + 1}, status_code=429,
        )
    usuario = Usuario.objects.filter(pk=datos["uid"], is_active=True).first() if datos["uid"] else None
    datos["ultimo_envio"] = time.time()
    if usuario:
        _enviar(request, usuario, datos)
    _guardar(request, datos)
    return MENSAJE_ENVIADO


def _fallo(request, datos, usuario):
    datos["intentos"] += 1
    if usuario:
        _registrar(request, acciones.PASSWORD_RECUPERACION_FALLIDA, usuario, {"intento": datos["intentos"]}, actor=usuario)
    if datos["intentos"] >= settings.MFA_MAX_INTENTOS:
        request.session.pop(CLAVE, None)
        raise ErrorNegocio(
            "Demasiados intentos fallidos. Vuelve a pedir el código.",
            codigo="recuperacion_bloqueada", status_code=status.HTTP_401_UNAUTHORIZED,
        )
    _guardar(request, datos)
    raise ErrorNegocio(
        "El código es incorrecto o ya venció.",
        codigo="codigo_invalido",
        detalles={"intentos_restantes": settings.MFA_MAX_INTENTOS - datos["intentos"]},
    )


def confirmar(request, codigo, nueva):
    datos = _estado(request)
    usuario = Usuario.objects.filter(pk=datos["uid"], is_active=True).first() if datos["uid"] else None
    valido = (
        usuario is not None
        and datos["huella"]
        and datos["exp"] >= time.time()
        and hmac.compare_digest(datos["huella"], _huella((codigo or "").strip()))
    )
    if not valido:
        _fallo(request, datos, usuario)
    try:
        validate_password(nueva, usuario)
    except ValidationError as exc:
        raise ErrorNegocio(" ".join(exc.messages), codigo="password_invalida", detalles={"nueva": exc.messages})

    with transaction.atomic():
        usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
        usuario.set_password(nueva)  # cambia el hash: las sesiones abiertas quedan invalidadas
        usuario.debe_cambiar_password = False
        usuario.save()
        _registrar(request, acciones.PASSWORD_RECUPERADA, usuario, actor=usuario)
    request.session.pop(CLAVE, None)  # el código sirve una sola vez
    send_mail(
        subject="Tu contraseña fue cambiada",
        message=(
            f"Hola {usuario.nombre}:\n\nLa contraseña de tu cuenta del Sistema de Gestión Documental se restableció "
            "recién. Si no fuiste tú, avisa de inmediato a un administrador.\n"
        ),
        from_email=None,
        recipient_list=[usuario.email],
        fail_silently=True,  # el cambio ya está hecho; el aviso es informativo
    )
    return usuario
