"""
Invitación para crear la cuenta (S-165).

El administrador crea a la persona SIN contraseña y el sistema le envía al correo un
enlace de un solo uso (vence en `INVITACION_HORAS`). Al abrirlo, la persona crea su
propia contraseña: el administrador nunca ve ni entrega contraseñas. Después entra como
siempre (correo, contraseña y código al correo).

- `invitar(ctx, usuario)`: crea la invitación (anula las anteriores) y envía el correo.
- `consultar(token)`: datos para mostrar en la pantalla de la invitación.
- `aceptar(request, token, password)`: fija la contraseña y deja la invitación usada.

Solo se guarda la huella HMAC del token, nunca el token.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.errores import Conflicto, ErrorNegocio

from .autenticacion import _registrar
from .models import Invitacion, Usuario

log = logging.getLogger(__name__)

INVALIDA = "El enlace de invitación no es válido o ya se usó. Si aún no tienes contraseña, pide al administrador que te reenvíe la invitación."


def _huella(token):
    return hmac.new(settings.SECRET_KEY.encode(), f"invitacion:{token}".encode(), hashlib.sha256).hexdigest()


def pendiente(usuario):
    """La persona aún no creó su contraseña (cuenta creada por invitación)."""
    return not usuario.has_usable_password()


def estado(usuario):
    """«PENDIENTE», «VENCIDA» o None (ya tiene contraseña). Usa las invitaciones precargadas si las hay."""
    if not pendiente(usuario):
        return None, None
    ultima = next(iter(sorted(usuario.invitaciones.all(), key=lambda i: i.fecha_creacion, reverse=True)), None)
    if ultima and ultima.vigente():
        return "PENDIENTE", ultima.expira
    return "VENCIDA", ultima.expira if ultima else None


def enlace(token):
    return f"{settings.FRONTEND_URL.rstrip('/')}/?{urlencode({'invitacion': token})}"


def invitar(ctx, usuario):
    """Crea una invitación nueva (anulando las vigentes) y envía el correo. Devuelve si el correo salió."""
    from .services import _exigir_admin

    _exigir_admin(ctx)
    if not usuario.is_active:
        raise ErrorNegocio("La cuenta está desactivada: actívala antes de invitar.", codigo="usuario_inactivo")
    if not pendiente(usuario):
        raise Conflicto(
            "Esta persona ya creó su contraseña. Si la olvidó, puede recuperarla desde el inicio de sesión.",
            codigo="invitacion_innecesaria",
        )
    token = secrets.token_urlsafe(32)
    ahora = timezone.now()
    with transaction.atomic():
        Invitacion.objects.filter(usuario=usuario, fecha_uso__isnull=True, fecha_anulacion__isnull=True).update(
            fecha_anulacion=ahora
        )
        invitacion = Invitacion.objects.create(
            usuario=usuario, huella=_huella(token), creada_por=ctx.actor,
            expira=ahora + timedelta(hours=settings.INVITACION_HORAS),
        )
        registrar_evento(ctx, acciones.USUARIO_INVITADO, usuario, {"expira": invitacion.expira.isoformat()})
    try:
        send_mail(
            subject="Te invitamos al Sistema de Gestión Documental",
            message=(
                f"Hola {usuario.nombre}:\n\n"
                "Se creó tu cuenta en el Sistema de Gestión Documental de la Corporación Municipal de San Miguel.\n"
                "Para activarla, abre este enlace y crea tu contraseña:\n\n"
                f"{enlace(token)}\n\n"
                f"El enlace sirve una sola vez y vence en {settings.INVITACION_HORAS} horas. "
                "Si vence, pide al administrador que te lo reenvíe.\n"
            ),
            from_email=None,
            recipient_list=[usuario.email],
            fail_silently=False,
        )
    except Exception:  # noqa: BLE001 - la invitación queda creada; el admin puede reenviarla
        log.exception("No se pudo enviar la invitación a %s", usuario.pk)
        return False
    return True


def _buscar(token):
    invitacion = (
        Invitacion.objects.select_related("usuario").filter(huella=_huella((token or "").strip())).first()
        if token else None
    )
    if (invitacion is None or invitacion.fecha_uso or invitacion.fecha_anulacion
            or not invitacion.usuario.is_active or not pendiente(invitacion.usuario)):
        raise ErrorNegocio(INVALIDA, codigo="invitacion_invalida", status_code=404)
    if not invitacion.vigente():
        raise ErrorNegocio(
            "El enlace de invitación venció. Pide al administrador que te lo reenvíe.",
            codigo="invitacion_vencida", status_code=410,
        )
    return invitacion


def consultar(token):
    invitacion = _buscar(token)
    u = invitacion.usuario
    return {"email": u.email, "nombre": u.nombre_completo, "expira": invitacion.expira}


def aceptar(request, token, password):
    invitacion = _buscar(token)
    usuario = invitacion.usuario
    try:
        validate_password(password, usuario)
    except ValidationError as exc:
        raise ErrorNegocio(" ".join(exc.messages), codigo="password_invalida", detalles={"password": exc.messages})
    with transaction.atomic():
        invitacion = Invitacion.objects.select_for_update().get(pk=invitacion.pk)
        if not invitacion.vigente():  # otra pestaña la usó recién
            raise ErrorNegocio(INVALIDA, codigo="invitacion_invalida", status_code=404)
        usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
        usuario.set_password(password)
        usuario.debe_cambiar_password = False
        usuario.save()
        invitacion.fecha_uso = timezone.now()
        invitacion.save(update_fields=["fecha_uso"])
        _registrar(request, acciones.INVITACION_ACEPTADA, usuario, actor=usuario)
    return usuario
