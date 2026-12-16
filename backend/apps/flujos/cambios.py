"""
Solicitudes de cambio de flujo (CU-07, HU-18, HU-19, RN-03).

Lo SOLICITA, con motivo obligatorio, el autor del documento o quien lo está
revisando o firmando (S-155: desde «Por revisar y firmar», para derivarlo a otro
tipo de firma u otra persona). Lo RESUELVE la persona a quien se deriva (el
firmante propuesto; si la propuesta no cambia de firmante, quien revisa hoy).
Si quien pide es esa misma persona, se aplica de inmediato. Si se acepta, el
nuevo flujo reemplaza al de la versión actual y el flujo se reinicia desde
Borrador (supuesto S-60).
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
        "firmantes_previos_ids": list(version.firmantes_previos.values_list("usuario_id", flat=True)),
        "origen": version.origen_flujo,
        "origen_id": version.origen_flujo_id,
    }


def _admins_activos():
    return list(get_user_model().objects.filter(rol="ADMIN", is_active=True))


ESTADOS_EN_REVISION_O_FIRMA = frozenset({Estado.EN_REVISION, Estado.APROBADO, Estado.POR_FIRMAR})


def revisor_actual(version):
    """Quien tiene hoy el documento: el aprobador si hay aprobación (S-148: es el firmante), si no el firmante."""
    if version is None:
        return None
    if version.requiere_aprobacion and version.aprobador_id:
        return version.aprobador
    return version.firmante


def es_revisor_actual(usuario, documento):
    """El documento espera la revisión o la firma de `usuario` (S-155)."""
    if documento.estado not in ESTADOS_EN_REVISION_O_FIRMA or documento.en_papelera:
        return False
    from apps.firmas.previos import es_previo_pendiente

    if es_previo_pendiente(usuario, documento):  # S-156
        return True
    version = documento.version_actual
    return getattr(usuario, "pk", None) in {
        version.aprobador_id if version.requiere_aprobacion else None, version.firmante_id,
    } - {None}


def destino_de(solicitud):
    """Persona a quien se deriva el documento y que resuelve la solicitud (S-155)."""
    return solicitud.firmante or revisor_actual(solicitud.documento.version_actual)


def hay_solicitud_pendiente(documento):
    return documento.solicitudes_flujo.filter(estado=EstadoSolicitud.PENDIENTE).exists()


def por_resolver(usuario):
    """Solicitudes pendientes que debe aceptar o rechazar `usuario` (S-155)."""
    pendientes = SolicitudCambioFlujo.objects.filter(estado=EstadoSolicitud.PENDIENTE).select_related(
        "firmante", "documento__version_actual"
    ).filter(Q(firmante=usuario) | Q(firmante__isnull=True, documento__version_actual__firmante=usuario)
             | Q(firmante__isnull=True, documento__version_actual__aprobador=usuario))
    return [s for s in pendientes if (d := destino_de(s)) is not None and d.pk == usuario.pk]


def _persona(u):
    return {"id": u.pk, "email": u.email, "nombre_completo": u.nombre_completo} if u else None


def resumen_pendiente(documento):
    """Cambio de flujo pendiente del documento para mostrarlo en bandejas y seguimiento (S-155), o None."""
    solicitud = (
        documento.solicitudes_flujo.filter(estado=EstadoSolicitud.PENDIENTE)
        .select_related("solicitante", "firmante", "documento__version_actual").first()
    )
    if solicitud is None:
        return None
    return {
        "id": solicitud.pk,
        "solicitante": _persona(solicitud.solicitante),
        "destino": _persona(destino_de(solicitud)),
        "tipo_firma": solicitud.tipo_firma,
        "motivo": solicitud.motivo,
        "fecha": solicitud.fecha_creacion,
    }


def solicitudes_visibles(usuario):
    qs = SolicitudCambioFlujo.objects.select_related(
        "documento", "documento__version_actual", "solicitante", "aprobador", "resuelta_por"
    )
    if usuario.es_admin:
        return qs
    filtro = (
        Q(solicitante=usuario)
        | Q(documento__version_actual__aprobador=usuario, documento__version_actual__requiere_aprobacion=True)
        | Q(documento__version_actual__firmante=usuario)
    )
    # Un documento restringido no aparece ni se insinúa para quien no participa en él, salvo
    # para la persona a quien se le deriva (S-155), que debe poder decidir.
    return qs.filter((filtro & q_visibilidad(usuario, "documento__")) | Q(firmante=usuario))


def _firmante_propuesto(documento, version, tipo_firma, firmante):
    """
    FES: se elige el firmante (S-155: se puede derivar a otra persona); si no se
    indica y el flujo ya era FES, se conserva. FEA: el designado.
    """
    from apps.firmas.reglas import resolver_firmante

    if tipo_firma == TipoFirma.FES and version.tipo_firma == TipoFirma.FES and firmante is None:
        firmante = version.firmante
    return resolver_firmante(tipo_firma, firmante, autor=documento.autor, creador=version.creada_por)


def _exigir_sin_firmas_previas(version):
    from apps.firmas.previos import tiene_firmas_previas

    if tiene_firmas_previas(version):  # S-156
        raise Conflicto(
            "Ya firmaron algunos firmantes previos: no se puede cambiar el flujo de esta versión. "
            "Recházalo o pide cambios para que el autor suba una nueva versión.",
            codigo="con_firmas_previas",
        )


def crear_solicitud(ctx, documento, *, requiere_aprobacion, tipo_firma, motivo, aprobador=None, firmante=None):
    revisor = es_revisor_actual(ctx.actor, documento)
    exigir_acceso(ctx.actor, documento, NivelAcceso.LECTURA if revisor else NivelAcceso.EDICION)
    if revisor and not ctx.actor.es_admin and documento.autor_id != ctx.actor.pk and tipo_firma == TipoFirma.SIN_FIRMA:
        raise ErrorNegocio(  # S-155: desde la revisión se deriva, no se quita la firma
            "Desde la revisión solo puedes derivar el documento a otro tipo de firma u otra persona. "
            "Si no corresponde firmarlo, recházalo.",
            codigo="revision_requiere_firma",
        )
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
    _exigir_sin_firmas_previas(documento.version_actual)
    if tipo_firma != TipoFirma.SIN_FIRMA:
        # S-148: con firma, revisa el propio firmante; la aprobación y el aprobador que vengan no aplican.
        requiere_aprobacion, aprobador = False, None
    validar_regla(requiere_aprobacion, tipo_firma, aprobador)
    version = documento.version_actual
    firmante = _firmante_propuesto(documento, version, tipo_firma, firmante)
    propuesta = {"requiere_aprobacion": requiere_aprobacion, "tipo_firma": tipo_firma,
                 "aprobador_id": aprobador.pk if aprobador else None, "firmante_id": firmante.pk if firmante else None}
    actual = flujo_de(version)
    req_ef, aprob_ef = aprobacion_efectiva(requiere_aprobacion, tipo_firma, aprobador, firmante)
    efectiva = {"requiere_aprobacion": req_ef, "tipo_firma": tipo_firma,
                "aprobador_id": aprob_ef.pk if aprob_ef else None, "firmante_id": firmante.pk if firmante else None}
    if all(actual[k] == v for k, v in efectiva.items()):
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
        destino = destino_de(solicitud)
        if destino is None or destino.pk != ctx.actor.pk:
            eventos.notificar(  # S-155: se avisa a quien debe decidir (sin destino, a los administradores)
                eventos.SOLICITUD_CAMBIO_FLUJO, [destino] if destino else _admins_activos(), documento=doc,
                datos={"solicitud_id": solicitud.pk},
            )
    if destino is not None and destino.pk == ctx.actor.pk:
        # Quien pide el cambio es la misma persona a quien se deriva: se aplica de inmediato.
        solicitud, _ = aceptar_solicitud(ctx, solicitud, "Aplicado de inmediato: lo pidió la persona a quien se deriva.")
    return solicitud, advertencias_regla(tipo_firma)


def bloqueo_para_resolver(usuario, solicitud):
    """None si `usuario` puede resolver; si no, (código, mensaje)."""
    if not usuario.is_active:
        return "sin_permiso", "Usuario inactivo."
    destino = destino_de(solicitud)
    es_destino = destino is not None and destino.pk == usuario.pk
    if not (usuario.es_admin or es_destino):
        nombre = destino.nombre_completo if destino else "un administrador"
        return "sin_permiso", f"Solo {nombre}, a quien se deriva el documento, puede aceptar o rechazar el cambio."
    if settings.SEPARACION_FUNCIONES and usuario.pk == solicitud.solicitante_id and not es_destino:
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
        if solicitud.requiere_aprobacion and solicitud.tipo_firma == TipoFirma.SIN_FIRMA:
            validar_aprobador(solicitud.aprobador)
        from apps.firmas.reglas import resolver_firmante

        resolver_firmante(  # el firmante debe seguir siendo válido al aceptar
            solicitud.tipo_firma, solicitud.firmante, autor=doc.autor, creador=doc.version_actual.creada_por
        )

        version = VersionDocumento.objects.get(pk=doc.version_actual_id)
        _exigir_sin_firmas_previas(version)
        antes = flujo_de(version)
        if solicitud.tipo_firma == TipoFirma.SIN_FIRMA:  # S-156/S-158: sin firma no hay firmantes previos
            version.firmantes_previos.all().delete()
        elif solicitud.firmante_id:  # el nuevo firmante final no puede ser además firmante previo
            version.firmantes_previos.filter(usuario_id=solicitud.firmante_id).delete()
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
