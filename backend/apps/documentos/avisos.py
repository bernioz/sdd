"""A quién avisar cuando un documento queda esperando a alguien (CU-01 paso 8, HU-34)."""

from django.contrib.auth import get_user_model

from apps.flujos.models import TipoFirma
from apps.notificaciones import eventos

from .constantes import Estado


def firmantes_para(tipo_firma):
    """Firmantes que podrían firmar un tipo de firma (referencia; el aviso va solo al firmante asignado)."""
    Usuario = get_user_model()
    if tipo_firma == TipoFirma.FES:
        return list(Usuario.objects.filter(rol__in=["FIRMANTE_FES", "FIRMANTE_FEA"], is_active=True))
    if tipo_firma == TipoFirma.FEA:
        from apps.usuarios.services import firmante_fea_vigente

        designacion = firmante_fea_vigente()
        return [designacion.usuario] if designacion and designacion.usuario.is_active else []
    return []


def avisar_responsables(documento):
    version = documento.version_actual
    if documento.estado == Estado.EN_REVISION:
        from apps.firmas.previos import pendientes

        previos = pendientes(version)
        if previos:  # S-156: primero firman los firmantes previos; el firmante final recibe el aviso al final
            eventos.notificar(
                eventos.DOCUMENTO_POR_FIRMAR, previos, documento=documento, datos={"tipo_firma": TipoFirma.FES}
            )
        else:
            eventos.notificar(eventos.DOCUMENTO_POR_APROBAR, [version.aprobador], documento=documento)
    elif documento.estado == Estado.POR_FIRMAR:
        eventos.notificar(  # solo al firmante asignado
            eventos.DOCUMENTO_POR_FIRMAR, [version.firmante], documento=documento,
            datos={"tipo_firma": version.tipo_firma},
        )
