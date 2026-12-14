"""
Vencimiento de documentos (HU-35, RN-13).

- Un documento Vigente o Firmado pasa a Vencido al cumplirse su fecha de
  vencimiento (y requiere una nueva versión para renovarse).
- «Por vencer»: vence dentro de DOCUMENTOS_DIAS_POR_VENCER días (S-06). Se avisa
  al autor una sola vez por documento y fecha de vencimiento.
- Se ejecuta a diario con Celery beat (tasks.procesar_vencimientos_diarios) y
  también con `manage.py procesar_vencimientos`. Si un día no corre, el
  siguiente procesa todos los atrasados.
- Los documentos en la papelera no vencen (S-109). Los restringidos vencen como
  los demás; el aviso solo llega a quien puede verlos (S-109).
"""

import datetime
import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.contexto import Contexto
from apps.notificaciones import eventos

from .constantes import Estado
from .estados import transicionar
from .models import Documento

logger = logging.getLogger(__name__)

ESTADOS_VENCIBLES = (Estado.VIGENTE, Estado.FIRMADO)


def dias_por_vencer():
    return getattr(settings, "DOCUMENTOS_DIAS_POR_VENCER", 30)


def q_por_vencer(hoy=None):
    hoy = hoy or timezone.localdate()
    return Q(
        estado__in=ESTADOS_VENCIBLES,
        fecha_vencimiento__gte=hoy,
        fecha_vencimiento__lte=hoy + datetime.timedelta(days=dias_por_vencer()),
    )


def procesar_vencidos(hoy=None):
    """Pasa a Vencido lo que ya cumplió su fecha. Cada documento, en su propia transacción."""
    hoy = hoy or timezone.localdate()
    ctx = Contexto.sistema()
    pendientes = list(
        Documento.objects.filter(estado__in=ESTADOS_VENCIBLES, en_papelera=False, fecha_vencimiento__lte=hoy)
        .order_by("fecha_vencimiento", "pk").values_list("pk", flat=True)
    )
    vencidos, errores = 0, 0
    for pk in pendientes:
        try:
            with transaction.atomic():
                doc = Documento.objects.select_for_update(of=("self",)).select_related("autor").get(pk=pk)
                if doc.estado not in ESTADOS_VENCIBLES or doc.en_papelera or not doc.fecha_vencimiento \
                        or doc.fecha_vencimiento > hoy:
                    continue  # cambió desde la consulta
                fecha = doc.fecha_vencimiento
                doc = transicionar(
                    ctx, doc, Estado.VENCIDO,
                    motivo=f"Se cumplió la fecha de vencimiento ({fecha:%d/%m/%Y}).",
                    datos={"fecha_vencimiento": fecha.isoformat()},
                )
                eventos.notificar(
                    eventos.DOCUMENTO_VENCIDO, [doc.autor], documento=doc,
                    datos={"fecha_vencimiento": fecha.isoformat()},
                )
                vencidos += 1
        except Exception:  # noqa: BLE001 - un documento con problemas no detiene a los demás
            errores += 1
            logger.exception("No se pudo marcar como vencido el documento %s", pk)
    return {"vencidos": vencidos, "errores": errores}


def avisar_por_vencer(hoy=None):
    """Avisa una sola vez por documento y fecha de vencimiento."""
    from apps.notificaciones.models import Notificacion

    hoy = hoy or timezone.localdate()
    avisados = 0
    candidatos = Documento.objects.filter(q_por_vencer(hoy), en_papelera=False).select_related("autor")
    for doc in candidatos.iterator():
        fecha = doc.fecha_vencimiento.isoformat()
        if Notificacion.objects.filter(
            tipo=eventos.DOCUMENTO_POR_VENCER, documento=doc, datos__fecha_vencimiento=fecha
        ).exists():
            continue
        with transaction.atomic():
            creadas = eventos.notificar(
                eventos.DOCUMENTO_POR_VENCER, [doc.autor], documento=doc,
                datos={"fecha_vencimiento": fecha, "dias": (doc.fecha_vencimiento - hoy).days},
            )
        avisados += bool(creadas)
    return {"avisados": avisados}


def procesar(hoy=None):
    resultado = procesar_vencidos(hoy)
    resultado.update(avisar_por_vencer(hoy))
    logger.info("Vencimientos procesados: %s", resultado)
    return resultado
