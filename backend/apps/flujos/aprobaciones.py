"""
Proceso de aprobación (CU-02, HU-20 a HU-24).

Solo decide el aprobador asignado a la versión (decisión C-02). Los
administradores ven la bandeja completa, pero en modo lectura.

S-156: si la versión tiene firmantes previos, cada uno que aún no firma puede
rechazarla o pedir cambios (su «aprobación» es firmar). El aprobador (Firmante
FEA) decide recién cuando firmaron todos.
"""

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso
from apps.documentos.avisos import avisar_responsables
from apps.documentos.constantes import Estado
from apps.documentos.estados import transicionar
from apps.documentos.models import Documento
from apps.notificaciones import eventos

from .models import Aprobacion, Decision

# Bloqueos posibles para decidir: (código, mensaje, clase de error)
NO_EN_REVISION = "no_en_revision"
SIN_PERMISO_APROBADOR = "requiere_aprobador"
NO_ES_APROBADOR_ASIGNADO = "no_es_aprobador_asignado"
SEPARACION_FUNCIONES = "separacion_de_funciones"
SOLICITUD_FLUJO_PENDIENTE = "solicitud_flujo_pendiente"
MENSAJE_SOLICITUD_PENDIENTE = "Hay un cambio de flujo pendiente: espera a que se acepte o rechace."
PREVIO_APRUEBA_FIRMANDO = "previo_aprueba_firmando"


def _faltan(version):
    from apps.firmas.previos import pendientes

    nombres = [u.nombre_completo for u in pendientes(version)]
    return ", ".join(nombres)


def bloqueo_para_decidir(usuario, documento, decision=None):
    """None si `usuario` puede decidir (`decision`, si se indica); si no, (código, mensaje)."""
    from apps.firmas.previos import FIRMAS_PREVIAS_PENDIENTES, es_previo_pendiente, hay_pendientes

    version = documento.version_actual
    if documento.estado != Estado.EN_REVISION or documento.en_papelera:
        return NO_EN_REVISION, "El documento no está en revisión."
    if es_previo_pendiente(usuario, documento):  # S-156
        if decision == Decision.APROBADO:
            return PREVIO_APRUEBA_FIRMANDO, "Para dar tu visto bueno, firma el documento."
        from .cambios import hay_solicitud_pendiente

        if hay_solicitud_pendiente(documento):
            return SOLICITUD_FLUJO_PENDIENTE, MENSAJE_SOLICITUD_PENDIENTE
        return None
    if not usuario.puede_aprobar:
        return SIN_PERMISO_APROBADOR, "No tienes el permiso Aprobador."
    if version.aprobador_id != usuario.pk:
        nombre = version.aprobador.nombre_completo if version.aprobador else "sin asignar"
        return NO_ES_APROBADOR_ASIGNADO, f"Solo el aprobador asignado ({nombre}) puede decidir sobre este documento."
    if settings.SEPARACION_FUNCIONES and usuario.pk in {documento.autor_id, version.creada_por_id}:
        return SEPARACION_FUNCIONES, (
            "No puedes aprobar un documento del que eres autor (separación de funciones). "
            "Solicita un cambio de flujo para reasignar el aprobador."
        )
    if hay_pendientes(version):
        return FIRMAS_PREVIAS_PENDIENTES, f"Antes deben firmar: {_faltan(version)}."
    from .cambios import hay_solicitud_pendiente

    if hay_solicitud_pendiente(documento):  # S-155: sigue en la bandeja, pero no se decide hasta resolverlo
        return SOLICITUD_FLUJO_PENDIENTE, MENSAJE_SOLICITUD_PENDIENTE
    return None


def bandeja(usuario):
    """
    Pendientes de revisión (HU-20): los propios para un aprobador; todos para un administrador.
    S-156: los que esperan mi firma como firmante previo; al aprobador le llegan cuando firmaron todos.
    """
    from apps.firmas.previos import q_previo_pendiente, q_sin_previos_pendientes

    qs = Documento.objects.filter(estado=Estado.EN_REVISION, en_papelera=False).select_related(
        "version_actual", "version_actual__aprobador", "categoria", "autor", "carpeta"
    )
    if usuario.es_admin:
        return qs.order_by("fecha_estado")
    if usuario.puede_aprobar:
        return qs.filter(
            (Q(version_actual__aprobador=usuario) & q_sin_previos_pendientes()) | q_previo_pendiente(usuario)
        ).order_by("fecha_estado")
    raise SinPermiso(
        "La bandeja de aprobaciones es solo para aprobadores y administradores.", codigo=SIN_PERMISO_APROBADOR
    )


def decidir(ctx, documento, decision, comentario=""):
    """
    Registra la decisión y mueve el documento. Si se aprueba, el flujo sigue
    solo: a Vigente si no requiere firma, a Por firmar si la requiere (HU-21).
    """
    decision = Decision(decision)
    comentario = (comentario or "").strip()
    if decision != Decision.APROBADO and not comentario:
        raise ErrorNegocio(
            "Rechazar o solicitar cambios exige un comentario.", codigo="comentario_requerido"  # RN-12, CU-02 A1
        )

    with transaction.atomic():
        Documento.objects.select_for_update().filter(pk=documento.pk).first()
        doc = Documento.objects.select_related("version_actual", "version_actual__aprobador").get(pk=documento.pk)
        bloqueo = bloqueo_para_decidir(ctx.actor, doc, decision)
        if bloqueo:
            codigo, mensaje = bloqueo
            if codigo == NO_EN_REVISION:
                raise Conflicto(mensaje, codigo=codigo)
            raise SinPermiso(mensaje, codigo=codigo)  # CU-02 A2

        version = doc.version_actual
        aprobacion = Aprobacion.objects.create(
            documento=doc, version=version, aprobador=ctx.actor, decision=decision, comentario=comentario, ip=ctx.ip
        )
        registrar_evento(
            ctx,
            acciones.APROBACION_DECIDIDA,
            doc,
            {"aprobacion_id": aprobacion.pk, "version": version.numero, "decision": decision, "comentario": comentario},
        )
        doc = transicionar(ctx, doc, Estado(decision), motivo=comentario, datos={"aprobacion_id": aprobacion.pk})
        if decision == Decision.APROBADO:
            siguiente = Estado.POR_FIRMAR if version.requiere_firma else Estado.VIGENTE
            doc = transicionar(ctx, doc, siguiente, motivo="Aprobado: el flujo continúa automáticamente.")
            if version.firmante_id != ctx.actor.pk:  # quien aprueba y firma no necesita el aviso «por firmar»
                avisar_responsables(doc)

        eventos.notificar(  # HU-21, HU-23: el autor recibe la decisión con el comentario
            eventos.DECISION_APROBACION,
            [doc.autor, version.creada_por],
            documento=doc,
            datos={"decision": decision, "comentario": comentario},
        )
    return doc, aprobacion
