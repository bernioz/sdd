"""
Servicios de documentos y versiones. Toda la lógica de negocio vive aquí; las
vistas solo validan la entrada y serializan.
"""

import logging

from django.db import transaction
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.carpetas.acceso import ResolutorAcceso
from apps.carpetas.models import NivelAcceso
from apps.core.almacenamiento import almacenamiento_privado
from apps.core.antivirus import obtener_antivirus
from apps.core.errores import ErrorNegocio
from apps.firmas import previos as firmas_previas
from apps.firmas.reglas import resolver_firmante
from apps.flujos.models import TipoFirma
from apps.flujos.services import elegir_firma, resolver_flujo

from .acceso import exigir_acceso
from .constantes import (
    ESTADOS_ADMITEN_NUEVA_VERSION,
    ESTADOS_EN_CURSO,
    ESTADOS_METADATOS_EDITABLES,
    Estado,
    Visibilidad,
)
from .estados import aplicar_flujo, transicionar
from .models import Documento, VersionDocumento
from .validacion import PREVISUALIZABLES, sha256_de_ruta, validar_archivo

logger = logging.getLogger(__name__)

MAX_ETIQUETAS = 20


# --------------------------------------------------------------- utilidades --
def normalizar_etiquetas(etiquetas):
    resultado = []
    for etiqueta in etiquetas or []:
        for parte in str(etiqueta).split(","):
            parte = " ".join(parte.split()).lower()
            if not parte:
                continue
            if len(parte) > 50:
                raise ErrorNegocio("Cada etiqueta puede tener como máximo 50 caracteres.", codigo="etiqueta_larga")
            if parte not in resultado:
                resultado.append(parte)
    if len(resultado) > MAX_ETIQUETAS:
        raise ErrorNegocio(f"Se permiten como máximo {MAX_ETIQUETAS} etiquetas.", codigo="demasiadas_etiquetas")
    return resultado


def _validar_vencimiento(fecha):
    if fecha is not None and fecha <= timezone.localdate():
        raise ErrorNegocio("La fecha de vencimiento debe ser posterior a hoy.", codigo="vencimiento_invalido")


def _escanear(ctx, archivo, contexto):
    resultado = obtener_antivirus().escanear(archivo)
    archivo.seek(0)
    if not resultado.limpio:
        with transaction.atomic():
            registrar_evento(
                ctx,
                acciones.ARCHIVO_RECHAZADO,
                datos={"motivo": "antivirus", "detalle": resultado.detalle, "nombre": archivo.name, **contexto},
            )
        raise ErrorNegocio(
            "El archivo fue bloqueado por el antivirus y no se guardó.", codigo="archivo_infectado"
        )


# Uso desde otras apps (p. ej. anexos de borradores en redaccion).
escanear_archivo = _escanear


def _guardar_archivo(version, archivo):
    almacen = almacenamiento_privado()
    version.archivo.save("archivo", archivo, save=False)
    almacen.proteger(version.archivo.name)
    return version.archivo.name


def _crear_version(ctx, documento, numero, archivo, validado, flujo, nota_cambios, firmante, zona_firma=None,
                   previos=()):
    version = VersionDocumento(
        documento=documento,
        numero=numero,
        nombre_original=validado.nombre_original,
        extension=validado.extension,
        tipo_mime=validado.tipo_mime,
        tamano=validado.tamano,
        sha256=validado.sha256,
        nota_cambios=nota_cambios,
        requiere_aprobacion=flujo.requiere_aprobacion,
        tipo_firma=flujo.tipo_firma,
        aprobador=firmante if flujo.requiere_firma else flujo.aprobador,  # S-148: aprueba el firmante
        firmante=firmante,
        origen_flujo=flujo.origen,
        origen_flujo_id=flujo.origen_id,
        creada_por=ctx.actor,
        zona_firma=zona_firma,
    )
    _guardar_archivo(version, archivo)
    version.save()
    firmas_previas.crear_previos(version, previos)  # S-156
    return version


def _datos_version(version):
    return {
        "version": version.numero,
        "nombre_original": version.nombre_original,
        "sha256": version.sha256,
        "tamano": version.tamano,
        "flujo": {
            "requiere_aprobacion": version.requiere_aprobacion,
            "tipo_firma": version.tipo_firma,
            "aprobador_id": version.aprobador_id,
            "firmante_id": version.firmante_id,
            "firmantes_previos_ids": list(version.firmantes_previos.values_list("usuario_id", flat=True)),
            "origen": version.origen_flujo,
            "origen_id": version.origen_flujo_id,
        },
    }


class _LimpiezaSiFalla:
    """Si la transacción se revierte, borra el archivo ya escrito (evita huérfanos)."""

    def __init__(self):
        self.archivos = []

    def __enter__(self):
        return self

    def __exit__(self, tipo, *_):
        if tipo is not None:
            for nombre in self.archivos:
                try:
                    almacenamiento_privado().eliminar(nombre)
                except OSError:
                    logger.exception("No se pudo eliminar el archivo huérfano %s", nombre)
        return False


# ------------------------------------------------------------------ subida --
def subir_documento(ctx, *, archivo, carpeta, categoria, titulo="", etiquetas=None, fecha_vencimiento=None,
                    visibilidad=None, firmante=None, zona_firma=None, firmantes_previos=None, tipo_firma=None):
    """
    CU-01. El flujo lo decide el sistema por la categoría (o la carpeta); el
    usuario no lo marca (RN-01). El documento nace como versión 1 en Borrador y
    el sistema lo encamina de inmediato (HU-17). Si requiere firma, el autor
    elige el firmante (FES) o se asigna el Firmante FEA designado; con FEA puede
    agregar firmantes FES que firman antes (S-156). En categorías con «FEA
    opcional», `tipo_firma="FEA"` cambia la firma FES por FEA (S-159).
    """
    resolutor = ResolutorAcceso(ctx.actor)
    resolutor.exigir(carpeta, NivelAcceso.EDICION)  # CU-01 A2
    if not categoria.activa:
        raise ErrorNegocio("La categoría está desactivada.", codigo="categoria_inactiva")
    flujo = elegir_firma(resolver_flujo(categoria, carpeta), tipo_firma)  # CU-01 A3, S-159
    validado = validar_archivo(archivo, solo_pdf=flujo.solo_pdf)  # CU-01 A1
    firmante = resolver_firmante(flujo.tipo_firma, firmante, autor=ctx.actor)
    previos = firmas_previas.resolver_previos(flujo.tipo_firma, firmantes_previos, firmante=firmante, autor=ctx.actor)
    etiquetas = normalizar_etiquetas(etiquetas)
    _validar_vencimiento(fecha_vencimiento)
    _escanear(ctx, archivo, {"carpeta_id": carpeta.pk})

    titulo = (titulo or "").strip() or validado.nombre_original.rsplit(".", 1)[0]
    with _LimpiezaSiFalla() as limpieza, transaction.atomic():
        documento = Documento.objects.create(
            titulo=titulo[:255],
            carpeta=carpeta,
            categoria=categoria,
            autor=ctx.actor,
            etiquetas=etiquetas,
            fecha_vencimiento=fecha_vencimiento,
            visibilidad=visibilidad or Visibilidad.PUBLICO,
        )
        version = _crear_version(ctx, documento, 1, archivo, validado, flujo, "", firmante, zona_firma, previos)
        limpieza.archivos.append(version.archivo.name)
        documento.version_actual = version
        documento.save(update_fields=["version_actual", "fecha_actualizacion"])
        registrar_evento(
            ctx,
            acciones.DOCUMENTO_CREADO,
            documento,
            {"titulo": documento.titulo, "carpeta_id": carpeta.pk, "categoria_id": categoria.pk,
             "visibilidad": documento.visibilidad, **_datos_version(version)},
        )
        documento = aplicar_flujo(ctx, documento)  # también avisa al aprobador o firmante (CU-01 paso 8)
    return documento


def _firmante_heredado(documento, flujo):
    """Supuesto S-75: la nueva versión conserva el firmante de la anterior si el tipo de firma es el mismo."""
    anterior = documento.version_actual
    if anterior and anterior.firmante_id and anterior.tipo_firma == flujo.tipo_firma == TipoFirma.FES:
        return anterior.firmante
    return None


def _firma_heredada(documento, flujo):
    """S-159: si la versión anterior se eligió con FEA (FEA opcional), la nueva sigue con FEA."""
    anterior = documento.version_actual
    if flujo.fea_opcional and anterior and anterior.tipo_firma == TipoFirma.FEA:
        return TipoFirma.FEA
    return None


def _previos_heredados(documento, flujo):
    """S-156/S-158: si no se indican, la nueva versión conserva los firmantes previos de la anterior (mismo tipo de firma)."""
    anterior = documento.version_actual
    if anterior and anterior.tipo_firma == flujo.tipo_firma and flujo.tipo_firma in (TipoFirma.FES, TipoFirma.FEA):
        return list(anterior.firmantes_previos.values_list("usuario_id", flat=True))
    return []


def subir_nueva_version(ctx, documento, *, archivo, nota_cambios="", firmante=None, firmantes_previos=None,
                        zona_firma=None, tipo_firma=None):
    """
    CU-05. La nueva versión vuelve a Borrador y reinicia aprobación y firma con
    las reglas vigentes (RN-05). Las versiones anteriores (incluidas las
    firmadas) se conservan sin cambios (RN-06).
    """
    exigir_acceso(ctx.actor, documento, NivelAcceso.EDICION)
    if documento.en_papelera:
        raise ErrorNegocio("Restaura el documento antes de subir una nueva versión.", codigo="documento_en_papelera")
    # S-153: una vez firmado, el archivo no se modifica; solo un administrador puede hacerlo,
    # para corregir errores, y queda marcado en la auditoría.
    correccion_admin = documento.versiones.filter(firmada=True).exists()
    if correccion_admin and not ctx.actor.es_admin:
        raise ErrorNegocio(
            "Un documento firmado no se puede modificar. Si hay un error, pide a un administrador que lo corrija.",
            codigo="documento_firmado",
            status_code=409,
        )
    if documento.estado not in ESTADOS_ADMITEN_NUEVA_VERSION:
        raise ErrorNegocio(
            f"No se puede subir una nueva versión mientras el documento está «{Estado(documento.estado).label}».",
            codigo="nueva_version_no_permitida",
            status_code=409,
        )
    flujo = resolver_flujo(documento.categoria, documento.carpeta)
    flujo = elegir_firma(flujo, tipo_firma or _firma_heredada(documento, flujo))  # S-159
    firmante = resolver_firmante(
        flujo.tipo_firma, firmante or _firmante_heredado(documento, flujo), autor=documento.autor, creador=ctx.actor
    )
    previos = firmas_previas.resolver_previos(
        flujo.tipo_firma,
        _previos_heredados(documento, flujo) if firmantes_previos is None else firmantes_previos,
        firmante=firmante, autor=documento.autor, creador=ctx.actor,
    )
    validado = validar_archivo(archivo, solo_pdf=flujo.solo_pdf)
    _escanear(ctx, archivo, {"documento_id": documento.pk})

    with _LimpiezaSiFalla() as limpieza, transaction.atomic():
        doc = Documento.objects.select_for_update().get(pk=documento.pk)
        anterior = doc.version_actual
        numero = (doc.versiones.order_by("-numero").values_list("numero", flat=True).first() or 0) + 1
        version = _crear_version(
            ctx, doc, numero, archivo, validado, flujo, (nota_cambios or "").strip(), firmante, zona_firma,
            previos=previos,
        )
        limpieza.archivos.append(version.archivo.name)
        doc.version_actual = version
        doc.save(update_fields=["version_actual", "fecha_actualizacion"])
        registrar_evento(
            ctx,
            acciones.VERSION_CREADA,
            doc,
            {"version_anterior": anterior.numero if anterior else None, "nota_cambios": version.nota_cambios,
             **({"correccion_de_firmado_por_admin": True} if correccion_admin else {}),
             **_datos_version(version)},
        )
        doc = transicionar(ctx, doc, Estado.BORRADOR, motivo=f"Nueva versión {numero}.", por_nueva_version=True)
        doc = aplicar_flujo(ctx, doc)
    return doc


# ---------------------------------------------------------------- edición --
CAMPOS_METADATOS = ("titulo", "etiquetas", "fecha_vencimiento", "visibilidad")


def actualizar_documento(ctx, documento, **cambios):
    """Edita metadatos y/o mueve el documento de carpeta."""
    resolutor = ResolutorAcceso(ctx.actor)
    exigir_acceso(ctx.actor, documento, NivelAcceso.EDICION, resolutor)
    if documento.en_papelera:
        raise ErrorNegocio("Restaura el documento antes de modificarlo.", codigo="documento_en_papelera")

    nueva_carpeta = cambios.pop("carpeta", None)
    metadatos = {k: v for k, v in cambios.items() if k in CAMPOS_METADATOS}
    if metadatos and documento.estado not in ESTADOS_METADATOS_EDITABLES:
        raise ErrorNegocio(
            f"Los datos de un documento «{Estado(documento.estado).label}» no se pueden modificar.",
            codigo="documento_bloqueado",
            status_code=409,
        )
    if "visibilidad" in metadatos and not (ctx.actor.es_admin or ctx.actor.pk == documento.autor_id):
        raise ErrorNegocio(  # supuesto S-77
            "Solo el autor o un administrador puede cambiar la visibilidad.",
            codigo="visibilidad_solo_autor",
            status_code=403,
        )
    if "etiquetas" in metadatos:
        metadatos["etiquetas"] = normalizar_etiquetas(metadatos["etiquetas"])
    if "fecha_vencimiento" in metadatos:
        _validar_vencimiento(metadatos["fecha_vencimiento"])
    if "titulo" in metadatos:
        metadatos["titulo"] = (metadatos["titulo"] or "").strip()
        if not metadatos["titulo"]:
            raise ErrorNegocio("El título es obligatorio.", codigo="titulo_vacio")
    if nueva_carpeta is not None and nueva_carpeta.pk != documento.carpeta_id:
        resolutor.exigir(nueva_carpeta, NivelAcceso.EDICION)
    else:
        nueva_carpeta = None

    with transaction.atomic():
        doc = Documento.objects.select_for_update().get(pk=documento.pk)
        antes = {k: getattr(doc, k) for k in metadatos}
        for campo, valor in metadatos.items():
            setattr(doc, campo, valor)
        diferencias = {k: {"antes": antes[k], "despues": v} for k, v in metadatos.items() if antes[k] != v}
        if nueva_carpeta is not None:
            registrar_evento(
                ctx, acciones.DOCUMENTO_MOVIDO, doc, {"antes": doc.carpeta_id, "despues": nueva_carpeta.pk}
            )
            doc.carpeta = nueva_carpeta
        if diferencias or nueva_carpeta is not None:
            doc.save()
        if diferencias:
            registrar_evento(ctx, acciones.DOCUMENTO_ACTUALIZADO, doc, {"cambios": diferencias})
    return doc


# --------------------------------------------------------------- papelera --
def enviar_a_papelera(ctx, documento, motivo=""):
    exigir_acceso(ctx.actor, documento, NivelAcceso.EDICION)
    with transaction.atomic():
        doc = Documento.objects.select_for_update().get(pk=documento.pk)
        if doc.en_papelera:
            return doc
        if doc.versiones.filter(firmada=True).exists():
            raise ErrorNegocio(
                "Un documento con versiones firmadas no se puede enviar a la papelera.",
                codigo="documento_firmado",
                status_code=409,
            )
        if doc.estado in ESTADOS_EN_CURSO:
            raise ErrorNegocio(
                f"No se puede enviar a la papelera un documento «{Estado(doc.estado).label}».",
                codigo="documento_en_curso",
                status_code=409,
            )
        doc.en_papelera = True
        doc.fecha_papelera = timezone.now()
        doc.enviado_a_papelera_por = ctx.actor
        doc.save()
        registrar_evento(ctx, acciones.DOCUMENTO_A_PAPELERA, doc, {"motivo": motivo})
    return doc


def restaurar_documento(ctx, documento):
    exigir_acceso(ctx.actor, documento, NivelAcceso.EDICION)
    with transaction.atomic():
        doc = Documento.objects.select_for_update().get(pk=documento.pk)
        if not doc.en_papelera:
            return doc
        doc.en_papelera = False
        doc.fecha_papelera = None
        doc.enviado_a_papelera_por = None
        doc.save()
        registrar_evento(ctx, acciones.DOCUMENTO_RESTAURADO, doc)
    return doc


# ------------------------------------------------------- descarga e integridad --
MODO_DESCARGA = "descarga"
MODO_VISTA_PREVIA = "vista_previa"


def abrir_para_descarga(ctx, documento, version, modo=MODO_DESCARGA, original=False):
    """
    Valida el permiso, registra la descarga en la auditoría (HU-33) y devuelve
    el archivo abierto. Nunca se entrega una URL pública (regla 8). De una
    versión firmada se entrega el PDF sellado, salvo que se pida el original.
    """
    exigir_acceso(ctx.actor, documento, NivelAcceso.LECTURA)
    if modo == MODO_VISTA_PREVIA and version.extension not in PREVISUALIZABLES:
        raise ErrorNegocio(
            "La vista previa solo está disponible para PDF e imágenes.", codigo="vista_previa_no_disponible"
        )
    almacen = almacenamiento_privado()
    sellado = bool(version.archivo_sellado) and not original  # S-156: también con firmas previas
    nombre = version.archivo_sellado.name if sellado else version.archivo.name
    if not almacen.exists(nombre):
        logger.critical("Falta el archivo de la versión %s (%s)", version.pk, nombre)
        raise ErrorNegocio(
            "El archivo no está disponible. Avisa a un administrador.", codigo="archivo_no_disponible", status_code=500
        )
    with transaction.atomic():
        registrar_evento(
            ctx,
            acciones.DOCUMENTO_DESCARGADO,
            documento,
            {"version": version.numero, "sha256": version.sha256_sellado if sellado else version.sha256,
             "modo": modo, "sellado": sellado},
        )
    return almacen.open(nombre, "rb")


def verificar_integridad(ctx, documento, version):
    """Recalcula el hash del archivo y lo compara con el registrado al subirlo."""
    exigir_acceso(ctx.actor, documento, NivelAcceso.LECTURA)
    almacen = almacenamiento_privado()
    actual = sha256_de_ruta(almacen.path(version.archivo.name)) if almacen.exists(version.archivo.name) else None
    integro = actual == version.sha256
    if not integro:
        logger.critical("Integridad ALTERADA en la versión %s del documento %s", version.numero, documento.pk)
    with transaction.atomic():
        registrar_evento(
            ctx, acciones.INTEGRIDAD_VERIFICADA, documento, {"version": version.numero, "integro": integro}
        )
    return {
        "version": version.numero,
        "sha256_registrado": version.sha256,
        "sha256_actual": actual,
        "integro": integro,
        "resultado": "Íntegro" if integro else "Alterado",
        "verificado_en": timezone.now(),
    }
