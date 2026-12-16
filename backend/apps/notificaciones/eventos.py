"""
Punto único de emisión de notificaciones (HU-34).

Los servicios llaman a `notificar()` en cada evento que requiere la atención de
alguien. El aviso dentro del sistema se guarda en la MISMA transacción que el
evento (si se revierte, no queda aviso); el correo se envía al confirmarse la
transacción, con Celery (tasks.enviar_correo_notificacion).

Visibilidad: solo se notifica a quien puede ver el documento, y los avisos de
documentos restringidos son neutros (sin título ni nombre de archivo).
"""

import logging

from django.db import transaction

from . import mensajes

logger = logging.getLogger(__name__)

# Tipos de notificación
DOCUMENTO_POR_APROBAR = "documento_por_aprobar"
DOCUMENTO_POR_FIRMAR = "documento_por_firmar"
DECISION_APROBACION = "decision_aprobacion"
SOLICITUD_CAMBIO_FLUJO = "solicitud_cambio_flujo"
SOLICITUD_CAMBIO_FLUJO_RESUELTA = "solicitud_cambio_flujo_resuelta"
DOCUMENTO_FIRMADO = "documento_firmado"
FIRMA_PREVIA = "firma_previa"
DOCUMENTO_POR_VENCER = "documento_por_vencer"
DOCUMENTO_VENCIDO = "documento_vencido"
AUDITORIA_ALTERADA = "auditoria_alterada"
CERTIFICADO_FEA_POR_VENCER = "certificado_fea_por_vencer"
CERTIFICADO_FEA_VENCIDO = "certificado_fea_vencido"


def _emitir(tipo, destinatarios, mensaje, ids=()):
    """Después del commit: encola el correo de cada aviso. Nunca registra títulos en el log."""
    logger.info(
        "Notificación %s para usuarios %s (documento %s)",
        tipo, sorted(u.pk for u in destinatarios), mensaje["documento_id"],
    )
    from .tasks import enviar_correo_notificacion

    for notificacion_id in ids:
        try:
            enviar_correo_notificacion.delay(notificacion_id)
        except Exception:  # noqa: BLE001 - si la cola no responde, el barrido periódico lo reintenta
            logger.exception("No se pudo encolar el correo de la notificación %s", notificacion_id)


def destinatarios_validos(destinatarios, documento=None):
    from apps.documentos.acceso import puede_ver

    unicos = {u.pk: u for u in destinatarios if u is not None and u.is_active}
    if documento is None:
        return list(unicos.values())
    return [u for u in unicos.values() if puede_ver(u, documento)]


def notificar(tipo, destinatarios, *, documento=None, datos=None):
    from .models import EstadoCorreo, Notificacion

    destinatarios = destinatarios_validos(destinatarios, documento)
    if not destinatarios:
        return []
    mensaje = mensajes.construir(tipo, documento, datos)
    creadas = Notificacion.objects.bulk_create(
        [
            Notificacion(
                usuario=u, tipo=tipo, asunto=mensaje["asunto"], documento_id=mensaje["documento_id"],
                datos=mensaje["datos"], restringida=mensaje["restringida"],
                correo_estado=EstadoCorreo.PENDIENTE if u.email else EstadoCorreo.NO_APLICA,
            )
            for u in destinatarios
        ]
    )
    ids = [n.pk for n in creadas if n.correo_estado == EstadoCorreo.PENDIENTE]
    transaction.on_commit(lambda: _emitir(tipo, destinatarios, mensaje, ids))
    return creadas
