"""
Máquina de estados del documento.

`transicionar()` es la ÚNICA forma de cambiar `Documento.estado`. Valida la
transición contra la tabla de la sección 4 (constantes.TRANSICIONES) y contra
el flujo congelado de la versión actual, la ejecuta y la registra en la
auditoría, todo en una misma transacción. El modelo rechaza cualquier otro
cambio de estado (EstadoProtegido).
"""

from django.db import transaction
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.errores import Conflicto, ErrorNegocio

from .constantes import ORIGENES_CAMBIO_FLUJO, TRANSICIONES, Estado
from .models import Documento

E = Estado


def _guardia(documento, origen, destino, motivo, por_nueva_version, por_cambio_flujo):
    """Condiciones adicionales a la tabla, según el flujo de la versión actual."""
    version = documento.version_actual
    if version is None:
        raise ErrorNegocio("El documento no tiene versiones.", codigo="sin_version")

    if destino == E.BORRADOR and not (por_nueva_version or por_cambio_flujo):
        return "Solo se vuelve a Borrador al subir una nueva versión o al aceptar un cambio de flujo."

    if origen == E.BORRADOR:
        if destino == E.EN_REVISION and not version.requiere_aprobacion:
            return "El flujo de este documento no requiere aprobación."
        if destino == E.POR_FIRMAR and (version.requiere_aprobacion or not version.requiere_firma):
            return "Según su flujo, este documento no pasa directo a Por firmar."
        if destino == E.VIGENTE and (version.requiere_aprobacion or version.requiere_firma):
            return "Según su flujo, este documento no puede pasar directo a Vigente."

    if origen == E.APROBADO:
        if destino == E.VIGENTE and version.requiere_firma:
            return "El documento requiere firma antes de quedar vigente."
        if destino == E.POR_FIRMAR and not version.requiere_firma:
            return "El flujo de este documento no requiere firma."

    if destino in (E.RECHAZADO, E.CAMBIOS_SOLICITADOS) and not (motivo or "").strip():
        return "Rechazar o solicitar cambios exige un comentario."  # RN-12

    if destino == E.FIRMADO and not version.firmada:
        return "La versión actual aún no está firmada."

    if destino == E.VENCIDO:
        if not documento.fecha_vencimiento or documento.fecha_vencimiento > timezone.localdate():
            return "El documento aún no alcanza su fecha de vencimiento."
    return None


def transicionar(ctx, documento, destino, *, motivo="", datos=None, por_nueva_version=False, por_cambio_flujo=False):
    """
    Cambia el estado del documento a `destino` si la transición es válida.

    Devuelve el documento actualizado (bloqueado con SELECT ... FOR UPDATE
    hasta el fin de la transacción). Lanza Conflicto (409) si la transición no
    está permitida.
    """
    destino = Estado(destino)
    with transaction.atomic():
        doc = Documento.objects.select_for_update(of=("self",)).select_related("version_actual").get(pk=documento.pk)
        origen = Estado(doc.estado)

        permitidos = set(TRANSICIONES[origen])
        if por_cambio_flujo and origen in ORIGENES_CAMBIO_FLUJO:
            permitidos.add(E.BORRADOR)
        if destino not in permitidos:
            raise Conflicto(
                f"No se puede pasar de «{origen.label}» a «{destino.label}».",
                codigo="transicion_invalida",
                detalles={"estado_actual": origen, "destino": destino},
            )
        if destino == E.FIRMADO:
            # Solo el firmante asignado firma; el autor nunca firma lo suyo (regla fija).
            from apps.firmas.reglas import exigir_puede_firmar

            exigir_puede_firmar(ctx.actor, doc)
        problema = _guardia(doc, origen, destino, motivo, por_nueva_version, por_cambio_flujo)
        if problema:
            raise Conflicto(
                problema,
                codigo="transicion_invalida",
                detalles={"estado_actual": origen, "destino": destino},
            )

        doc.estado = destino
        doc.fecha_estado = timezone.now()
        doc._transicion_autorizada = True
        doc.save(update_fields=["estado", "fecha_estado", "fecha_actualizacion"])

        registrar_evento(
            ctx,
            acciones.DOCUMENTO_ESTADO_CAMBIADO,
            doc,
            {
                "antes": origen,
                "despues": destino,
                "version": doc.version_actual.numero,
                "motivo": motivo,
                **(datos or {}),
            },
        )
        return doc


def estado_siguiente_por_flujo(version):
    """Estado al que pasa un Borrador según su flujo (CU-01 paso 7)."""
    if version.requiere_aprobacion:
        return E.EN_REVISION
    if version.requiere_firma:
        return E.POR_FIRMAR
    return E.VIGENTE


def aplicar_flujo(ctx, documento):
    """El sistema saca el documento de Borrador según las reglas (HU-17). El usuario no decide."""
    doc = Documento.objects.select_related("version_actual").get(pk=documento.pk)
    destino = estado_siguiente_por_flujo(doc.version_actual)
    doc = transicionar(ctx, doc, destino, motivo="Flujo aplicado automáticamente según las reglas.")
    from .avisos import avisar_responsables

    avisar_responsables(doc)
    return doc
