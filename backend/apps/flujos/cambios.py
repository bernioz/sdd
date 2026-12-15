"""
Solicitudes de cambio de flujo (CU-07, HU-18, HU-19, RN-03).

Un usuario con Edición en la carpeta SOLICITA el cambio, con motivo
obligatorio. Lo RESUELVE un administrador o el aprobador asignado al
documento. Si se acepta, el nuevo flujo reemplaza al de la versión actual y el
flujo se reinicia desde Borrador (supuesto S-60).
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.carpetas.models import NivelAcceso
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso
from apps.documentos.acceso import exigir_acceso, q_visibilidad
from apps.documentos.constantes import Estado
from apps.documentos.estados import aplicar_flujo, transicionar
from apps.documentos.models import Documento, VersionDocumento
from apps.notificaciones import eventos

from .models import EstadoSolicitud, SolicitudCambioFlujo, TipoFirma
from .services import advertencias_regla, aprobacion_efectiva, validar_aprobador, validar_regla

ORIGEN_SOLICITUD = "solicitud"


def flujo_de(version):
    return {
        "requiere_aprobacion": version.requiere_aprobacion,
        "tipo_firma": version.tipo_firma,
        "aprobador_id": version.aprobador_id,
        "firmante_id": version.firmante_id,
        "origen": version.origen_flujo,
        "origen_id": version.origen_flujo_id,
    }


def _admins_activos():
    return list(get_user_model().objects.filter(rol="ADMIN", is_active=True))


def solicitudes_visibles(usuario):
    qs = SolicitudCambioFlujo.objects.select_related(
        "documento", "documento__version_actual", "solicitante", "aprobador", "resuelta_por"
    )
    if usuario.es_admin:
        return qs
    filtro = Q(solicitante=usuario)
    if usuario.puede_aprobar:
        filtro |= Q(documento__version_actual__aprobador=usuario)
    # Un documento restringido no aparece ni se insinúa para quien no participa en él.
    return qs.filter(filtro).filter(q_visibilidad(usuario, "documento__"))


def _firmante_propuesto(documento, version, tipo_firma, firmante):
    """
    FES: si el flujo ya era FES se conserva el firmante (cambiarlo sería una
    reasignación, aún no disponible); si no, se elige. FEA: el designado.
    """
    from apps.firmas.reglas import resolver_firmante

    if tipo_firma == TipoFirma.FES and version.tipo_firma == TipoFirma.FES:
        if firmante is not None and firmante.pk != version.firmante_id:
            raise ErrorNegocio(
                "La reasignación de firmante aún no está disponible.", codigo="reasignacion_no_disponible"
            )
        firmante = version.firmante
    return resolver_firmante(tipo_firma, firmante, autor=documento.autor, creador=version.creada_por)


def crear_solicitud(ctx, documento, *, requiere_aprobacion, tipo_firma, motivo, aprobador=None, firmante=None):
    exigir_acceso(ctx.actor, documento, NivelAcceso.EDICION)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorNegocio("El motivo es obligatorio.", codigo="motivo_requerido")  # CU-07 A1
    if documento.en_papelera:
        raise ErrorNegocio("El documento está en la papelera.", codigo="documento_en_papelera")
    if documento.estado == Estado.FIRMADO or (
        documento.versiones.filter(firmada=True).exists() and not ctx.actor.es_admin
    ):
        raise Conflicto(  # CU-07 A2, HU-18; S-153: tampoco después de vencer (salvo un administrador)
            "Un documento firmado no admite cambio de flujo.", codigo="documento_firmado"
        )
    validar_regla(requiere_aprobacion, tipo_firma, aprobador)
    version = documento.version_actual
    firmante = _firmante_propuesto(documento, version, tipo_firma, firmante)
    propuesta = {"requiere_aprobacion": requiere_aprobacion, "tipo_firma": tipo_firma,
                 "aprobador_id": aprobador.pk if aprobador else None, "firmante_id": firmante.pk if firmante else None}
    actual = flujo_de(version)
    if all(actual[k] == v for k, v in propuesta.items()):
        raise ErrorNegocio("El flujo propuesto es igual al actual.", codigo="sin_cambios")
    if tipo_firma != TipoFirma.SIN_FIRMA and version.extension != "pdf":
        raise ErrorNegocio(
            "Las firmas solo se aplican a PDF: sube primero una versión en PDF.", codigo="requiere_pdf"
        )

    with transaction.atomic():
        doc = Documento.objects.select_for_update().get(pk=documento.pk)
        if doc.solicitudes_flujo.filter(estado=EstadoSolicitud.PENDIENTE).exists():
            raise Conflicto("El documento ya tiene una solicitud de cambio de flujo pendiente.", codigo="solicitud_pendiente")
        try:
            with transaction.atomic():
                solicitud = SolicitudCambioFlujo.objects.create(
                    documento=doc, version=version, solicitante=ctx.actor, motivo=motivo,
                    requiere_aprobacion=requiere_aprobacion, tipo_firma=tipo_firma, aprobador=aprobador,
                    firmante=firmante, flujo_anterior=actual,
                )
        except IntegrityError as exc:
            raise Conflicto(
                "El documento ya tiene una solicitud de cambio de flujo pendiente.", codigo="solicitud_pendiente"
            ) from exc
        registrar_evento(
            ctx, acciones.SOLICITUD_FLUJO_CREADA, doc,
            {"solicitud_id": solicitud.pk, "motivo": motivo, "flujo_actual": actual, "flujo_propuesto": propuesta},
        )
        eventos.notificar(  # CU-07 paso 3: se notifica a los administradores (y al aprobador asignado)
            eventos.SOLICITUD_CAMBIO_FLUJO, _admins_activos() + [version.aprobador], documento=doc,
            datos={"solicitud_id": solicitud.pk},
        )
    return solicitud, advertencias_regla(tipo_firma)


def bloqueo_para_resolver(usuario, solicitud):
    """None si `usuario` puede resolver; si no, (código, mensaje)."""
    if not usuario.is_active:
        return "sin_permiso", "Usuario inactivo."
    asignado = solicitud.documento.version_actual.aprobador_id == usuario.pk and usuario.puede_aprobar
    if not (usuario.es_admin or asignado):
        return "sin_permiso", "Solo un administrador o el aprobador del documento puede resolver la solicitud."
    if settings.SEPARACION_FUNCIONES and usuario.pk == solicitud.solicitante_id:
        return "separacion_de_funciones", "No puedes resolver una solicitud que creaste tú."
    return None


def _preparar_resolucion(ctx, solicitud):
    solicitud = SolicitudCambioFlujo.objects.select_for_update().get(pk=solicitud.pk)
    if solicitud.estado != EstadoSolicitud.PENDIENTE:
        raise Conflicto("La solicitud ya fue resuelta.", codigo="solicitud_resuelta")
    solicitud = SolicitudCambioFlujo.objects.select_related("documento__version_actual").get(pk=solicitud.pk)
    bloqueo = bloqueo_para_resolver(ctx.actor, solicitud)
    if bloqueo:
        raise SinPermiso(bloqueo[1], codigo=bloqueo[0])
    return solicitud


def _cerrar(ctx, solicitud, estado, comentario):
    solicitud.estado = estado
    solicitud.resuelta_por = ctx.actor
    solicitud.comentario_resolucion = (comentario or "").strip()
    solicitud.fecha_resolucion = timezone.now()
    solicitud.save()


def aceptar_solicitud(ctx, solicitud, comentario=""):
    with transaction.atomic():
        solicitud = _preparar_resolucion(ctx, solicitud)
        doc = Documento.objects.select_for_update().get(pk=solicitud.documento_id)
        if doc.estado == Estado.FIRMADO:
            raise Conflicto("El documento ya está firmado: no admite cambio de flujo.", codigo="documento_firmado")
        if doc.version_actual_id != solicitud.version_id:
            raise Conflicto(
                "El documento tiene una versión nueva desde que se creó la solicitud. Recházala y crea una nueva.",
                codigo="version_cambiada",
            )
        if solicitud.requiere_aprobacion:
            validar_aprobador(solicitud.aprobador)
        from apps.firmas.reglas import resolver_firmante

        resolver_firmante(  # el firmante debe seguir siendo válido al aceptar
            solicitud.tipo_firma, solicitud.firmante, autor=doc.autor, creador=doc.version_actual.creada_por
        )

        version = VersionDocumento.objects.get(pk=doc.version_actual_id)
        antes = flujo_de(version)
        version.requiere_aprobacion, version.aprobador = aprobacion_efectiva(  # S-148
            solicitud.requiere_aprobacion, solicitud.tipo_firma, solicitud.aprobador, solicitud.firmante
        )
        version.tipo_firma = solicitud.tipo_firma
        version.firmante = solicitud.firmante
        version.origen_flujo = ORIGEN_SOLICITUD
        version.origen_flujo_id = solicitud.pk
        version.save(update_fields=[
            "requiere_aprobacion", "tipo_firma", "aprobador", "firmante", "origen_flujo", "origen_flujo_id"
        ])
        _cerrar(ctx, solicitud, EstadoSolicitud.ACEPTADA, comentario)

        registrar_evento(
            ctx, acciones.SOLICITUD_FLUJO_ACEPTADA, doc,
            {"solicitud_id": solicitud.pk, "comentario": solicitud.comentario_resolucion},
        )
        registrar_evento(  # RN-04: cambio de flujo con quién, cuándo y por qué
            ctx, acciones.FLUJO_DOCUMENTO_CAMBIADO, doc,
            {"version": version.numero, "antes": antes, "despues": flujo_de(version),
             "solicitud_id": solicitud.pk, "motivo": solicitud.motivo},
        )
        doc = transicionar(
            ctx, doc, Estado.BORRADOR, motivo=f"Cambio de flujo aceptado (solicitud #{solicitud.pk}).",
            por_cambio_flujo=True,
        )
        doc = aplicar_flujo(ctx, doc)
        eventos.notificar(
            eventos.SOLICITUD_CAMBIO_FLUJO_RESUELTA, [solicitud.solicitante], documento=doc,
            datos={"solicitud_id": solicitud.pk, "estado": EstadoSolicitud.ACEPTADA},
        )
    return solicitud, doc


def rechazar_solicitud(ctx, solicitud, comentario=""):
    with transaction.atomic():
        solicitud = _preparar_resolucion(ctx, solicitud)
        _cerrar(ctx, solicitud, EstadoSolicitud.RECHAZADA, comentario)
        registrar_evento(
            ctx, acciones.SOLICITUD_FLUJO_RECHAZADA, solicitud.documento,
            {"solicitud_id": solicitud.pk, "comentario": solicitud.comentario_resolucion},
        )
        eventos.notificar(
            eventos.SOLICITUD_CAMBIO_FLUJO_RESUELTA, [solicitud.solicitante], documento=solicitud.documento,
            datos={"solicitud_id": solicitud.pk, "estado": EstadoSolicitud.RECHAZADA},
        )
    return solicitud
