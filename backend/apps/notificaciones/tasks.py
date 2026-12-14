"""Envío de correos de notificación (HU-34) con Celery."""

import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from . import mensajes
from .models import EstadoCorreo, Notificacion

logger = logging.getLogger(__name__)


def max_intentos():
    return getattr(settings, "NOTIFICACIONES_CORREO_MAX_INTENTOS", 5)


@shared_task
def enviar_correo_notificacion(notificacion_id):
    """Envía el correo de un aviso. Si falla, queda pendiente para el barrido periódico."""
    with transaction.atomic():
        n = (
            Notificacion.objects.select_for_update(skip_locked=True).select_related("usuario")
            .filter(pk=notificacion_id, correo_estado=EstadoCorreo.PENDIENTE).first()
        )
        if n is None:
            return "omitida"
        if not getattr(settings, "NOTIFICACIONES_CORREO_ACTIVO", True) or not (n.usuario.is_active and n.usuario.email):
            n.correo_estado = EstadoCorreo.NO_APLICA
            n.save(update_fields=["correo_estado"])
            return "no_aplica"
        n.correo_intentos += 1
        try:
            send_mail(
                subject=n.asunto, message=mensajes.cuerpo_correo(n), from_email=None,
                recipient_list=[n.usuario.email], fail_silently=False,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("No se pudo enviar el correo de la notificación %s: %s", n.pk, exc)
            n.correo_error = str(exc)[:300]
            n.correo_estado = EstadoCorreo.ERROR if n.correo_intentos >= max_intentos() else EstadoCorreo.PENDIENTE
            n.save(update_fields=["correo_intentos", "correo_error", "correo_estado"])
            return "error"
        n.correo_estado = EstadoCorreo.ENVIADO
        n.correo_fecha_envio = timezone.now()
        n.correo_error = ""
        n.save(update_fields=["correo_intentos", "correo_estado", "correo_fecha_envio", "correo_error"])
        return "enviada"


@shared_task
def reenviar_correos_pendientes():
    """Barrido periódico: reintenta los correos pendientes (cola caída, SMTP caído, etc.)."""
    limite = timezone.now() - timedelta(minutes=2)  # da tiempo a la tarea original
    ids = list(
        Notificacion.objects.filter(correo_estado=EstadoCorreo.PENDIENTE, fecha_creacion__lte=limite)
        .order_by("fecha_creacion").values_list("pk", flat=True)[:500]
    )
    for notificacion_id in ids:
        enviar_correo_notificacion(notificacion_id)
    return len(ids)
