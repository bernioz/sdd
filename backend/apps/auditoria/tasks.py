import logging

from celery import shared_task

from .services import verificar_cadena

logger = logging.getLogger(__name__)


@shared_task
def verificar_cadena_auditoria():
    """Verificación nocturna de la cadena de auditoría."""
    from apps.core.resumen_admin import recordar_verificacion

    resultado = verificar_cadena()
    recordar_verificacion(resultado)
    if not resultado["integra"]:
        logger.critical("Cadena de auditoría ALTERADA: %s", resultado["primer_error"])
        from django.contrib.auth import get_user_model
        from django.db import transaction

        from apps.notificaciones import eventos

        with transaction.atomic():
            eventos.notificar(
                eventos.AUDITORIA_ALTERADA,
                list(get_user_model().objects.filter(rol="ADMIN", is_active=True)),
                datos={"primer_error": resultado["primer_error"]},
            )
    else:
        logger.info("Cadena de auditoría íntegra (%s eventos).", resultado["eventos_verificados"])
    return resultado
