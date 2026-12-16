"""
Firmantes previos (S-156, S-158): varios Firmantes FES antes del firmante final.

- En versiones con firma FEA (el firmante final es el Firmante FEA designado)
  o FES (S-158: el firmante final es el elegido en «Enviar a firmar a»). El
  autor elige, al subir, uno o más firmantes (perfil Firmante FES o FEA),
  nunca a sí mismo ni al firmante final.
- Firman en cualquier orden mientras el documento está En revisión. Firmar es
  su visto bueno; también pueden rechazarlo o pedir cambios, y entonces vuelve
  al autor: la nueva versión la firman todos de nuevo.
- Cuando firmaron todos, el documento llega al firmante final, que lo revisa y
  firma como hoy (S-148) sobre el PDF que ya trae los timbres anteriores.
"""

from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q

from apps.core.errores import ErrorNegocio
from apps.documentos.constantes import Estado
from apps.flujos.models import TipoFirma

MAX_FIRMANTES_PREVIOS = 10
FIRMAS_PREVIAS_PENDIENTES = "firmas_previas_pendientes"


def normalizar_ids(valores):
    """Lista de ids (sin repetir, en el orden recibido) a partir de lo que llega del formulario."""
    ids = []
    for v in valores or []:
        if v in (None, ""):
            continue
        pk = getattr(v, "pk", v)
        try:
            pk = int(pk)
        except (TypeError, ValueError) as exc:
            raise ErrorNegocio("Firmante previo inválido.", codigo="firmante_previo_invalido") from exc
        if pk not in ids:
            ids.append(pk)
    return ids


def resolver_previos(tipo_firma, elegidos, *, firmante, autor, creador=None):
    """
    Valida los firmantes previos de una versión nueva y los devuelve como
    usuarios, en orden. `firmante` es el firmante final ya resuelto.
    """
    ids = normalizar_ids(elegidos)
    if not ids:
        return []
    if tipo_firma not in (TipoFirma.FES, TipoFirma.FEA):
        raise ErrorNegocio(
            "Solo los documentos que requieren firma llevan firmantes FES previos.",
            codigo="previos_sin_firma",
        )
    if len(ids) > MAX_FIRMANTES_PREVIOS:
        raise ErrorNegocio(
            f"Puedes agregar hasta {MAX_FIRMANTES_PREVIOS} firmantes previos.", codigo="demasiados_previos"
        )
    usuarios = get_user_model().objects.in_bulk(ids)
    excluidos = {u.pk for u in (autor, creador) if u is not None}
    resultado = []
    for pk in ids:
        u = usuarios.get(pk)
        if pk in excluidos:
            raise ErrorNegocio("No puedes agregarte como firmante de tu propio documento.", codigo="firmante_es_autor")
        if u is None or not (u.is_active and u.es_firmante_autorizado):
            nombre = u.nombre_completo if u else f"#{pk}"
            raise ErrorNegocio(
                f"{nombre} no tiene un perfil de firmante activo (Firmante FES o Firmante FEA).",
                codigo="firmante_previo_invalido",
            )
        if firmante is not None and pk == firmante.pk:
            raise ErrorNegocio(
                f"{u.nombre_completo} es el firmante final: firma al último, no hace falta agregarlo como previo.",
                codigo="previo_es_firmante_final",
            )
        resultado.append(u)
    return resultado


def crear_previos(version, usuarios):
    from apps.documentos.models import FirmantePrevio

    FirmantePrevio.objects.bulk_create(
        [FirmantePrevio(version=version, usuario=u, orden=i) for i, u in enumerate(usuarios, start=1)]
    )


def previos_de(version):
    """[(FirmantePrevio, Firma | None)] en orden."""
    if version is None:
        return []
    firmas = {f.firmante_id: f for f in version.firmas.all()}
    return [(p, firmas.get(p.usuario_id)) for p in version.firmantes_previos.select_related("usuario")]


def pendientes(version):
    """Firmantes previos que aún no firman la versión."""
    return [p.usuario for p, firma in previos_de(version) if firma is None]


def hay_pendientes(version):
    if version is None:
        return False
    from apps.firmas.models import Firma

    return version.firmantes_previos.exclude(
        Exists(Firma.objects.filter(version_id=OuterRef("version_id"), firmante_id=OuterRef("usuario_id")))
    ).exists()


def q_previo_pendiente(usuario, prefijo="version_actual__"):
    """Q sobre Documento: `usuario` es firmante previo de la versión actual y aún no firma."""
    from apps.documentos.models import FirmantePrevio
    from apps.firmas.models import Firma

    pendiente = FirmantePrevio.objects.filter(
        version_id=OuterRef(prefijo.removesuffix("__") + "_id"), usuario=usuario
    ).exclude(Exists(Firma.objects.filter(version_id=OuterRef("version_id"), firmante_id=OuterRef("usuario_id"))))
    return Q(Exists(pendiente))


def q_sin_previos_pendientes(prefijo="version_actual__"):
    from apps.documentos.models import FirmantePrevio
    from apps.firmas.models import Firma

    pendiente = FirmantePrevio.objects.filter(version_id=OuterRef(prefijo.removesuffix("__") + "_id")).exclude(
        Exists(Firma.objects.filter(version_id=OuterRef("version_id"), firmante_id=OuterRef("usuario_id")))
    )
    return ~Q(Exists(pendiente))


def es_previo_pendiente(usuario, documento):
    """El documento espera la firma de `usuario` como firmante previo."""
    version = documento.version_actual
    if documento.estado != Estado.EN_REVISION or documento.en_papelera or version is None:
        return False
    pk = getattr(usuario, "pk", None)
    return any(u.pk == pk for u in pendientes(version))


def admite_previos(tipo_firma):
    """S-158: llevan firmantes previos las versiones con firma (FES o FEA)."""
    return tipo_firma in (TipoFirma.FES, TipoFirma.FEA)


def tiene_firmas_previas(version):
    """La versión ya tiene firmas de sus firmantes previos (aún no está firmada por completo)."""
    return version is not None and not version.firmada and version.firmas.exists()


def resumen(version):
    """Para mostrar: [{usuario, orden, firmado, fecha}]."""
    return [
        {
            "usuario": p.usuario,
            "orden": p.orden,
            "firmado": firma is not None,
            "fecha": firma.fecha if firma else None,
        }
        for p, firma in previos_de(version)
    ]
