"""
Reglas del firmante asignado (ajuste de requerimientos, 09/12/2026).

- Al subir un documento con firma, el autor elige UN firmante (FES) entre los
  Firmantes autorizados, nunca a sí mismo. Si la regla exige FEA, el firmante
  es automáticamente el Firmante FEA designado.
- Solo el firmante asignado firma. El autor nunca firma su propio documento
  (regla fija, no configurable).
- La reasignación de firmante está prevista pero no implementada: el firmante
  vive en la versión (`VersionDocumento.firmante`) y se cambiaría ahí, antes de
  la firma y con auditoría.
"""

from django.contrib.auth import get_user_model

from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso
from apps.documentos.constantes import Estado
from apps.flujos.models import TipoFirma

NO_POR_FIRMAR = "no_por_firmar"
NO_ES_FIRMANTE_ASIGNADO = "no_es_firmante_asignado"
AUTOR_NO_FIRMA = "autor_no_firma"
FIRMANTE_SIN_PERMISO = "firmante_sin_permiso"


def firmantes_disponibles(excluir=()):
    """Opciones del campo "Enviar a firmar a": Firmantes FES y FEA activos, sin el autor."""
    from apps.usuarios.models import ROLES_FIRMANTES

    excluir = [u.pk for u in excluir if u is not None]
    return (
        get_user_model().objects.filter(rol__in=ROLES_FIRMANTES, is_active=True)
        .exclude(pk__in=excluir).order_by("nombre", "apellidos")
    )


def _firmante_fea():
    from apps.usuarios.services import firmante_fea_vigente

    designacion = firmante_fea_vigente()
    return designacion.usuario if designacion and designacion.usuario.is_active else None


def resolver_firmante(tipo_firma, elegido, *, autor, creador=None):
    """
    Firmante de una versión nueva según su tipo de firma. `autor` y `creador`
    (quien sube la versión) nunca pueden ser el firmante.
    """
    excluidos = {u.pk for u in (autor, creador) if u is not None}
    if tipo_firma == TipoFirma.SIN_FIRMA:
        if elegido is not None:
            raise ErrorNegocio(
                "Este documento no requiere firma: no corresponde indicar firmante.", codigo="firmante_no_corresponde"
            )
        return None

    if tipo_firma == TipoFirma.FEA:
        designado = _firmante_fea()
        if designado is None:
            raise ErrorNegocio(
                "La categoría exige firma avanzada (FEA) y no hay un Firmante FEA designado. "
                "Pide a un administrador que lo designe.",
                codigo="sin_firmante_fea",
            )
        if elegido is not None and elegido.pk != designado.pk:
            raise ErrorNegocio(
                "La firma avanzada (FEA) la realiza siempre el Firmante FEA designado: no se elige firmante.",
                codigo="firmante_fea_automatico",
            )
        if designado.pk in excluidos:
            raise Conflicto(  # supuesto S-74: sin suplente definido
                "Eres el Firmante FEA designado y no puedes firmar tu propio documento. "
                "Mientras no exista un suplente, pide a otra persona que suba el documento.",
                codigo="firmante_es_autor",
            )
        return designado

    if elegido is None:
        raise ErrorNegocio("Indica a quién enviar el documento a firmar.", codigo="firmante_requerido")
    if elegido.pk in excluidos:
        raise ErrorNegocio("No puedes enviarte a firmar tu propio documento.", codigo="firmante_es_autor")
    if not (elegido.is_active and elegido.es_firmante_autorizado):
        raise ErrorNegocio(
            "La persona elegida no tiene un perfil de firmante (Firmante FES o Firmante FEA).", codigo="firmante_invalido"
        )
    return elegido


def tiene_permiso_de_firma(usuario, tipo_firma):
    if not usuario.is_active:
        return False
    if tipo_firma == TipoFirma.FEA:
        designado = _firmante_fea()
        return designado is not None and designado.pk == usuario.pk
    return usuario.es_firmante_autorizado  # FES: perfiles Firmante FES y Firmante FEA (el administrador no firma)


def tipo_firma_de(usuario, documento):
    """
    Con qué firma `usuario` firmaría hoy la versión actual: FES si es un
    firmante previo pendiente (S-156); si no, el tipo de firma de la versión.
    """
    from .previos import es_previo_pendiente

    if es_previo_pendiente(usuario, documento):
        return TipoFirma.FES
    return documento.version_actual.tipo_firma if documento.version_actual else None


def _bloqueo_previo(usuario, documento):
    version = documento.version_actual
    if usuario.pk in {documento.autor_id, version.creada_por_id}:
        return AUTOR_NO_FIRMA, "No puedes firmar un documento del que eres autor."
    if not tiene_permiso_de_firma(usuario, TipoFirma.FES):
        return FIRMANTE_SIN_PERMISO, "Ya no tienes el permiso necesario para firmar este documento."
    from apps.flujos.aprobaciones import MENSAJE_SOLICITUD_PENDIENTE, SOLICITUD_FLUJO_PENDIENTE
    from apps.flujos.cambios import hay_solicitud_pendiente

    if hay_solicitud_pendiente(documento):
        return SOLICITUD_FLUJO_PENDIENTE, MENSAJE_SOLICITUD_PENDIENTE
    return None


def bloqueo_para_firmar(usuario, documento):
    """None si `usuario` puede firmar la versión actual; si no, (código, mensaje)."""
    from .previos import es_previo_pendiente

    version = documento.version_actual
    if es_previo_pendiente(usuario, documento):  # S-156: firma FES antes del Firmante FEA
        return _bloqueo_previo(usuario, documento)
    if documento.estado != Estado.POR_FIRMAR or documento.en_papelera:
        return NO_POR_FIRMAR, "El documento no está pendiente de firma."
    if version.firmante_id != getattr(usuario, "pk", None):
        return NO_ES_FIRMANTE_ASIGNADO, "Solo el firmante asignado puede firmar este documento."
    if usuario.pk in {documento.autor_id, version.creada_por_id}:
        return AUTOR_NO_FIRMA, "No puedes firmar un documento del que eres autor."
    if not tiene_permiso_de_firma(usuario, version.tipo_firma):
        return FIRMANTE_SIN_PERMISO, "Ya no tienes el permiso necesario para firmar este documento."
    from apps.flujos.aprobaciones import MENSAJE_SOLICITUD_PENDIENTE, SOLICITUD_FLUJO_PENDIENTE
    from apps.flujos.cambios import hay_solicitud_pendiente

    if hay_solicitud_pendiente(documento):  # S-155
        return SOLICITUD_FLUJO_PENDIENTE, MENSAJE_SOLICITUD_PENDIENTE
    return None


def acciones_firma(usuario, documento):
    """
    Botones «Firmar con FES» y «Firmar con FEA» del detalle del documento.

    `visible`: el documento está Por firmar y exige ese tipo de firma (los
    administradores y lectores lo ven deshabilitado, HU-29). `habilitado`: este
    usuario puede usarlo ahora; si no, `codigo` y `motivo` explican por qué.
    """
    from .fea import aviso_certificado, bloqueo_fea

    from .previos import es_previo_pendiente

    version = documento.version_actual
    previo = es_previo_pendiente(usuario, documento)
    resultado = {}
    for tipo in (TipoFirma.FES, TipoFirma.FEA):
        visible = (
            version is not None and version.tipo_firma == tipo
            and documento.estado == Estado.POR_FIRMAR and not documento.en_papelera
        ) or (previo and tipo == TipoFirma.FES)
        bloqueo = None
        if visible:
            bloqueo = bloqueo_para_firmar(usuario, documento)
            if bloqueo is None and version.extension != "pdf":
                bloqueo = ("requiere_pdf", "Solo se firman documentos PDF.")
            if bloqueo is None and tipo == TipoFirma.FEA and not previo:
                bloqueo = bloqueo_fea()
        resultado[tipo.lower()] = {
            "visible": visible,
            "habilitado": visible and bloqueo is None,
            "codigo": bloqueo[0] if bloqueo else None,
            "motivo": bloqueo[1] if bloqueo else None,
            # FEA (S-152): el certificado registrado ya no bloquea, solo se advierte.
            "aviso": aviso_certificado() if visible and bloqueo is None and tipo == TipoFirma.FEA else None,
        }
    return resultado


def exigir_puede_firmar(usuario, documento):
    bloqueo = bloqueo_para_firmar(usuario, documento)
    if bloqueo:
        codigo, mensaje = bloqueo
        if codigo == NO_POR_FIRMAR:
            raise Conflicto(mensaje, codigo=codigo)
        raise SinPermiso(mensaje, codigo=codigo)


def pendientes_de_firma(usuario):
    """Sección "Por firmar": solo los documentos asignados a este firmante (también para administradores)."""
    from apps.documentos.models import Documento

    return (
        Documento.objects.filter(estado=Estado.POR_FIRMAR, en_papelera=False, version_actual__firmante=usuario)
        .select_related("version_actual", "categoria", "carpeta", "autor")
        .order_by("fecha_estado")
    )
