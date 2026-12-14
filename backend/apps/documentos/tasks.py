from celery import shared_task

from . import vencimientos


@shared_task
def procesar_vencimientos_diarios():
    """HU-35: marca los vencidos y avisa los por vencer (Celery beat, a diario)."""
    return vencimientos.procesar()
