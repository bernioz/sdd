"""
Acceso a documentos: único punto de control de la visibilidad.

Público: lo ve quien ve la carpeta (por su área, por ser compartida o por
ser firmante, ver `apps.carpetas.acceso`, S-153).
Restringido: solo los participantes (autor, firmante asignado, firmantes
previos y aprobador si el flujo tiene aprobación, de cualquier versión) y los administradores. El
acceso a la carpeta NO lo habilita para nadie más (supuestos S-70, S-71).

- Sin acceso → 404 (no se revela que el documento existe).
- Solo lectura → ver, descargar, ver versiones y actividad.
- Edición → además nuevas versiones, editar metadatos, papelera. Solo la tiene
  el AUTOR mientras su área tenga acceso a la carpeta, y los administradores
  (S-153). El autor siempre puede ver sus propios documentos.
- Documentos en papelera: solo su autor (con Edición) y los administradores.

Todo lo que muestra documentos (listados, búsqueda, contadores, bandejas,
solicitudes, notificaciones) debe pasar por estas funciones.
"""

from django.db.models import Exists, OuterRef, Q
from rest_framework.exceptions import NotFound

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.carpetas.acceso import ResolutorAcceso
from apps.carpetas.models import ORDEN_NIVEL, Carpeta, NivelAcceso
from apps.core.errores import SinPermiso

from .constantes import Estado, Visibilidad
from .models import Documento, VersionDocumento


def _versiones_donde_participa(usuario):
    return VersionDocumento.objects.filter(
        Q(firmante=usuario) | Q(aprobador=usuario, requiere_aprobacion=True)
        | Q(firmantes_previos__usuario=usuario)  # S-156
    )


def q_participante(usuario, prefijo=""):
    """Q sobre Documento (o sobre un modelo con FK `documento` si prefijo="documento__")."""
    ref = prefijo.removesuffix("__") + "_id" if prefijo else "pk"
    return Q(**{f"{prefijo}autor": usuario}) | Q(
        Exists(_versiones_donde_participa(usuario).filter(documento_id=OuterRef(ref)))
    )


def es_participante(usuario, documento):
    if getattr(usuario, "pk", None) is None:
        return False
    return documento.autor_id == usuario.pk or _versiones_donde_participa(usuario).filter(documento=documento).exists()


def q_visibilidad(usuario, prefijo=""):
    """Q que deja fuera los documentos restringidos en los que el usuario no participa."""
    return Q(**{f"{prefijo}visibilidad": Visibilidad.PUBLICO}) | q_participante(usuario, prefijo)


def documentos_visibles(usuario, resolutor=None, *, papelera=False):
    """Documentos que el usuario puede ver o, con papelera=True, los de la papelera que puede gestionar."""
    resolutor = resolutor or ResolutorAcceso(usuario)
    qs = Documento.objects.filter(en_papelera=papelera)
    ids = resolutor.ids_visibles()
    if ids is None:  # administradores: todo
        return qs
    if papelera:
        rutas = Carpeta.objects.filter(id__in=ids).values_list("id", "ruta")
        ids = {cid for cid, ruta in rutas if resolutor.nivel(ruta=ruta) == NivelAcceso.EDICION}
        return qs.filter(autor=usuario, carpeta_id__in=ids)
    publicos = Q(visibilidad=Visibilidad.PUBLICO) & (Q(carpeta_id__in=ids) | Q(autor=usuario))
    restringidos = Q(visibilidad=Visibilidad.RESTRINGIDO) & q_participante(usuario)
    return qs.filter(publicos | restringidos)


def es_aprobador_pendiente(usuario, documento):
    """
    Supuesto S-61: el aprobador asignado puede LEER un documento mientras
    espera su decisión, aunque la matriz de la carpeta no se lo permita.
    """
    return (
        documento.estado == Estado.EN_REVISION
        and documento.version_actual is not None
        and documento.version_actual.aprobador_id == getattr(usuario, "pk", None)
        and not documento.en_papelera
    )


def es_firmante_pendiente(usuario, documento):
    """Supuesto S-72: lo mismo para el firmante asignado mientras el documento espera su firma."""
    return (
        documento.estado == Estado.POR_FIRMAR
        and documento.version_actual is not None
        and documento.version_actual.firmante_id == getattr(usuario, "pk", None)
        and not documento.en_papelera
    )


def es_destino_de_cambio_pendiente(usuario, documento):
    """S-155: a quien se le deriva un documento por un cambio de flujo puede leerlo para decidir."""
    return documento.solicitudes_flujo.filter(estado="PENDIENTE", firmante_id=getattr(usuario, "pk", None)).exists()


def nivel_documento(usuario, documento, resolutor=None):
    """Nivel efectivo del usuario sobre el documento (SIN_ACCESO si no debe verlo)."""
    if not getattr(usuario, "is_active", False):
        return NivelAcceso.SIN_ACCESO
    resolutor = resolutor or ResolutorAcceso(usuario)
    nivel = resolutor.nivel(documento.carpeta)
    if usuario.es_admin:
        return nivel
    es_autor = documento.autor_id == usuario.pk
    if documento.visibilidad == Visibilidad.RESTRINGIDO:
        if not (es_participante(usuario, documento) or es_destino_de_cambio_pendiente(usuario, documento)):
            return NivelAcceso.SIN_ACCESO
    elif nivel == NivelAcceso.SIN_ACCESO and not (
        es_autor or es_aprobador_pendiente(usuario, documento) or es_firmante_pendiente(usuario, documento)
        or es_destino_de_cambio_pendiente(usuario, documento)
    ):
        return NivelAcceso.SIN_ACCESO
    # S-153: solo el autor modifica su documento, y solo si su área sigue teniendo acceso a la carpeta.
    if es_autor and nivel == NivelAcceso.EDICION:
        return NivelAcceso.EDICION
    return NivelAcceso.LECTURA


def puede_ver(usuario, documento):
    nivel = nivel_documento(usuario, documento)
    if documento.en_papelera:
        return nivel == NivelAcceso.EDICION
    return nivel != NivelAcceso.SIN_ACCESO


def exigir_acceso(usuario, documento, nivel_minimo=NivelAcceso.LECTURA, resolutor=None):
    """Devuelve el nivel efectivo del usuario sobre el documento o lanza 404/403."""
    nivel = nivel_documento(usuario, documento, resolutor)
    if nivel == NivelAcceso.SIN_ACCESO:
        raise NotFound()
    if documento.en_papelera and nivel != NivelAcceso.EDICION:
        raise NotFound()
    if ORDEN_NIVEL[nivel] < ORDEN_NIVEL[nivel_minimo]:
        raise SinPermiso(
            "Solo quien subió el documento puede modificarlo (y su área debe tener acceso a la carpeta).",
            codigo="requiere_edicion",
        )
    return nivel


def auditar_acceso_admin(ctx, documento, via):
    """
    Cada acceso de un administrador a un documento restringido del que no es
    participante queda en la auditoría (supuesto S-78: por documento, no por
    cada fila de un listado).
    """
    actor = ctx.actor
    if (
        getattr(actor, "es_admin", False)
        and documento.visibilidad == Visibilidad.RESTRINGIDO
        and not es_participante(actor, documento)
    ):
        registrar_evento(ctx, acciones.DOCUMENTO_RESTRINGIDO_ACCESO_ADMIN, documento, {"via": via})
