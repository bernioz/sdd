import logging

from celery import shared_task

from . import certificados

logger = logging.getLogger(__name__)


@shared_task(name="apps.firmas.tasks.avisar_certificado_fea")
def avisar_certificado_fea():
    """Diaria: aviso 30 días antes del vencimiento del certificado FEA y al vencer (HU-32)."""
    resultado = certificados.avisar_vencimiento()
    logger.info("Certificado FEA: %s", resultado)
    return resultado
