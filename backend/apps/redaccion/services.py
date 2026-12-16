"""
Lógica de «Crear archivo»: borradores privados y su conversión en documento.

- Un borrador solo lo ve y modifica quien lo creó (supuesto S-134).
- La auditoría registra QUE se creó/guardó/eliminó un borrador, pero nunca su
  contenido: el texto es privado hasta que se crea el archivo.
- «Crear archivo» genera el PDF (con los anexos al final) y lo sube con
  documentos.services.subir_documento: aplican exactamente las mismas reglas
  que al subir un archivo (permiso de Edición, flujo por categoría, firmante...).
"""

import logging

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from rest_framework.exceptions import NotFound

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.carpetas.acceso import ResolutorAcceso
from apps.carpetas.models import NivelAcceso
from apps.core.almacenamiento import almacenamiento_privado
from apps.core.errores import ErrorNegocio
from apps.documentos import services as documentos
from apps.documentos.validacion import limpiar_nombre, validar_archivo
from apps.flujos.models import Plantilla, TipoFirma
from apps.flujos.services import elegir_firma, resolver_flujo

from .contenido import tiene_contenido, validar_cuerpo
from .models import AnexoBorrador, Borrador
from .pdf import CON_MATERIA, generar_pdf, plantilla_de

logger = logging.getLogger(__name__)

CAMPOS = (
    "titulo", "materia", "fecha", "destinatario", "destinatario_cargo", "remitente_nombre",
    "remitente_cargo", "remitente_organizacion", "distribucion", "cuerpo", "vistos", "considerando", "carpeta", "categoria",
    "firmante", "firmantes_previos", "tipo_firma", "visibilidad",
)


def _max_borradores():
    return getattr(settings, "REDACCION_MAX_BORRADORES", 200)


def _max_anexos():
    return getattr(settings, "REDACCION_MAX_ANEXOS", 5)


def _max_mb_anexo():
    return getattr(settings, "REDACCION_ANEXO_MAX_MB", 10)


def exigir_propietario(ctx, borrador):
    # 404 (no 403): no se revela que el borrador existe.
    if borrador.propietario_id != ctx.actor.pk:
        raise NotFound()


def _validar_cambios(ctx, cambios):
    for campo in ("cuerpo", "vistos", "considerando"):
        if campo in cambios:
            cambios[campo] = validar_cuerpo(cambios[campo])
    carpeta = cambios.get("carpeta")
    if carpeta is not None:
        ResolutorAcceso(ctx.actor).exigir(carpeta, NivelAcceso.EDICION)
    if "firmantes_previos" in cambios:  # S-156: se validan al crear el documento
        from apps.firmas.previos import normalizar_ids

        cambios["firmantes_previos"] = normalizar_ids(cambios["firmantes_previos"])
    categoria = cambios.get("categoria")
    if categoria is not None and not categoria.activa:
        raise ErrorNegocio("La categoría está desactivada.", codigo="categoria_inactiva")
    return cambios


@transaction.atomic
def crear_borrador(ctx, **datos):
    if Borrador.objects.filter(propietario=ctx.actor, documento__isnull=True).count() >= _max_borradores():
        raise ErrorNegocio(
            f"Tienes {_max_borradores()} borradores. Elimina alguno antes de crear otro.", codigo="demasiados_borradores"
        )
    datos = _validar_cambios(ctx, {k: v for k, v in datos.items() if k in CAMPOS})
    borrador = Borrador.objects.create(propietario=ctx.actor, **datos)
    registrar_evento(ctx, acciones.BORRADOR_CREADO, borrador, {}, objeto_repr=f"Borrador {borrador.pk}")
    return borrador


@transaction.atomic
def actualizar_borrador(ctx, borrador, **cambios):
    borrador = Borrador.objects.select_for_update().get(pk=borrador.pk)
    exigir_propietario(ctx, borrador)
    # S-157: carpeta, categoría y visibilidad son del documento; se cambian en el documento, no aquí.
    fijos = {"carpeta", "categoria", "visibilidad"} if borrador.documento_id else set()
    cambios = _validar_cambios(ctx, {k: v for k, v in cambios.items() if k in CAMPOS and k not in fijos})
    for campo, valor in cambios.items():
        setattr(borrador, campo, valor)
    borrador.save()
    registrar_evento(ctx, acciones.BORRADOR_GUARDADO, borrador, {"campos": sorted(cambios)},
                     objeto_repr=f"Borrador {borrador.pk}")
    return borrador


def _borrar_archivos(nombres):
    almacen = almacenamiento_privado()
    for nombre in nombres:
        try:
            almacen.eliminar(nombre)
        except OSError:  # no debe tumbar la operación; queda en el log para limpiarlo
            logger.exception("No se pudo borrar el archivo %s", nombre)


@transaction.atomic
def eliminar_borrador(ctx, borrador, *, motivo="eliminado"):
    borrador = Borrador.objects.select_for_update().get(pk=borrador.pk)
    exigir_propietario(ctx, borrador)
    archivos = [a.archivo.name for a in borrador.anexos.all()]
    pk = borrador.pk
    registrar_evento(ctx, acciones.BORRADOR_ELIMINADO, borrador, {"motivo": motivo, "anexos": len(archivos)},
                     objeto_repr=f"Borrador {pk}")
    borrador.delete()
    transaction.on_commit(lambda: _borrar_archivos(archivos))


@transaction.atomic
def agregar_anexo(ctx, borrador, archivo):
    borrador = Borrador.objects.select_for_update().get(pk=borrador.pk)
    exigir_propietario(ctx, borrador)
    if borrador.anexos.count() >= _max_anexos():
        raise ErrorNegocio(f"Puedes adjuntar hasta {_max_anexos()} anexos.", codigo="demasiados_anexos")
    if archivo.size > _max_mb_anexo() * 1024 * 1024:
        raise ErrorNegocio(f"Cada anexo puede pesar hasta {_max_mb_anexo()} MB.", codigo="archivo_demasiado_grande")
    validado = validar_archivo(archivo, solo_pdf=True)
    documentos.escanear_archivo(ctx, archivo, {"borrador_id": borrador.pk})
    ultimo = borrador.anexos.order_by("-orden").values_list("orden", flat=True).first()
    anexo = AnexoBorrador(
        borrador=borrador, nombre_original=validado.nombre_original, tamano=validado.tamano,
        sha256=validado.sha256, orden=(ultimo or 0) + 1,
    )
    anexo.archivo.save("anexo", archivo, save=False)
    nombre = anexo.archivo.name
    # El archivo ya está escrito: si algo falla abajo, se borra.
    try:
        almacenamiento_privado().proteger(nombre)
        anexo.save()
        borrador.save(update_fields=["fecha_actualizacion"])
        registrar_evento(ctx, acciones.BORRADOR_ANEXO_AGREGADO, borrador, {"anexo_id": anexo.pk, "tamano": anexo.tamano},
                         objeto_repr=f"Borrador {borrador.pk}")
    except Exception:
        _borrar_archivos([nombre])
        raise
    return anexo


@transaction.atomic
def quitar_anexo(ctx, anexo):
    anexo = AnexoBorrador.objects.select_for_update().select_related("borrador").get(pk=anexo.pk)
    exigir_propietario(ctx, anexo.borrador)
    nombre = anexo.archivo.name
    registrar_evento(ctx, acciones.BORRADOR_ANEXO_QUITADO, anexo.borrador, {"anexo_id": anexo.pk},
                     objeto_repr=f"Borrador {anexo.borrador_id}")
    anexo.delete()
    anexo.borrador.save(update_fields=["fecha_actualizacion"])
    transaction.on_commit(lambda: _borrar_archivos([nombre]))


def _exigir_completo(borrador):
    errores = {}
    if not borrador.titulo.strip():
        errores["titulo"] = ["Escribe un título para el archivo."]
    plantilla = plantilla_de(borrador)
    if plantilla in CON_MATERIA and not borrador.materia.strip():  # S-159/S-160: oficio, memo y resolución
        errores["materia"] = ["Indica la materia del documento."]
    if plantilla == Plantilla.RESOLUCION:  # S-160: VISTOS y RESUELVO obligatorios; CONSIDERANDO opcional
        if not tiene_contenido(borrador.vistos):
            errores["vistos"] = ["Escribe los VISTOS de la resolución."]
        if not tiene_contenido(borrador.cuerpo):
            errores["cuerpo"] = ["Escribe lo que se RESUELVE."]
    elif not tiene_contenido(borrador.cuerpo):
        errores["cuerpo"] = ["Escribe el cuerpo del documento."]
    if borrador.carpeta_id is None:
        errores["carpeta"] = ["Elige la carpeta donde se guardará."]
    if borrador.categoria_id is None:
        errores["categoria"] = ["Elige una categoría."]
    if errores:
        raise ErrorNegocio("Completa los campos indicados antes de crear el archivo.", codigo="validacion",
                           detalles=errores)


def _firma_elegida(borrador, flujo):
    """
    S-159: con «FEA opcional», lo que eligió el autor en el borrador (FES si no
    eligió FEA); en otras categorías no hay elección y manda la regla.
    """
    if not flujo.fea_opcional:
        return None
    return TipoFirma.FEA if borrador.tipo_firma == TipoFirma.FEA else TipoFirma.FES


def crear_documento(ctx, borrador, *, etiquetas=None, fecha_vencimiento=None):
    """
    Genera el PDF del borrador (más sus anexos) y lo sube como documento en la
    carpeta y categoría elegidas. Si todo sale bien, el borrador queda vinculado
    al documento (S-157).
    """
    borrador = Borrador.objects.select_related("carpeta", "categoria", "firmante").get(pk=borrador.pk)
    exigir_propietario(ctx, borrador)
    if borrador.documento_id:
        raise ErrorNegocio("Este borrador ya es un documento: guarda los cambios como una nueva versión.",
                           codigo="ya_es_documento", status_code=409)
    _exigir_completo(borrador)
    base = resolver_flujo(borrador.categoria, borrador.carpeta)
    tipo = _firma_elegida(borrador, base)
    flujo = elegir_firma(base, tipo)
    zona_firma = {}
    contenido = generar_pdf(borrador, zona_firma)
    nombre = limpiar_nombre(f"{borrador.titulo.strip()}.pdf")
    archivo = SimpleUploadedFile(nombre, contenido, content_type="application/pdf")

    with transaction.atomic():
        documento = documentos.subir_documento(
            ctx, archivo=archivo, carpeta=borrador.carpeta, categoria=borrador.categoria, titulo=borrador.titulo,
            etiquetas=etiquetas, fecha_vencimiento=fecha_vencimiento, visibilidad=borrador.visibilidad,
            firmante=borrador.firmante if flujo.tipo_firma == TipoFirma.FES else None,
            firmantes_previos=borrador.firmantes_previos if flujo.tipo_firma != TipoFirma.SIN_FIRMA else None,
            zona_firma=zona_firma or None, tipo_firma=tipo,
        )
        registrar_evento(ctx, acciones.BORRADOR_CONVERTIDO, borrador,
                         {"documento_id": documento.pk, "plantilla": plantilla_de(borrador),
                          "anexos": borrador.anexos.count()},
                         objeto_repr=f"Borrador {borrador.pk}")
        # S-157: el borrador queda vinculado al documento para editarlo en una nueva versión.
        Borrador.objects.filter(pk=borrador.pk).update(documento=documento)
    return documento


def borrador_editable(usuario, documento):
    """El borrador del que salió `documento`, si `usuario` es su autor (S-157); si no, None."""
    if getattr(usuario, "pk", None) is None or documento.autor_id != usuario.pk:
        return None
    return Borrador.objects.filter(documento=documento, propietario=usuario).first()


def crear_version(ctx, borrador, *, nota_cambios=""):
    """
    S-157: genera el PDF con el texto editado del borrador vinculado y lo sube
    como la siguiente versión del documento (mismas reglas que «Nueva versión»).
    """
    borrador = Borrador.objects.select_related("documento", "firmante", "categoria").get(pk=borrador.pk)
    exigir_propietario(ctx, borrador)
    documento = borrador.documento
    if documento is None:
        raise ErrorNegocio("Este borrador aún no es un documento: usa «Crear archivo».", codigo="sin_documento")
    if not borrador.titulo.strip():
        raise ErrorNegocio("Completa los campos indicados antes de crear la versión.", codigo="validacion",
                           detalles={"titulo": ["Escribe el título del documento."]})
    base = resolver_flujo(documento.categoria, documento.carpeta)
    tipo = _firma_elegida(borrador, base)
    flujo = elegir_firma(base, tipo)
    zona_firma = {}
    contenido = generar_pdf(borrador, zona_firma)
    archivo = SimpleUploadedFile(limpiar_nombre(f"{borrador.titulo.strip()}.pdf"), contenido,
                                 content_type="application/pdf")
    with transaction.atomic():
        documento = documentos.subir_nueva_version(
            ctx, documento, archivo=archivo, nota_cambios=nota_cambios,
            firmante=borrador.firmante if flujo.tipo_firma == TipoFirma.FES else None,
            firmantes_previos=(borrador.firmantes_previos or [""]) if flujo.tipo_firma != TipoFirma.SIN_FIRMA else None,
            zona_firma=zona_firma or None, tipo_firma=tipo,
        )
        registrar_evento(ctx, acciones.BORRADOR_CONVERTIDO, borrador,
                         {"documento_id": documento.pk, "version": documento.version_actual.numero,
                          "plantilla": plantilla_de(borrador), "anexos": borrador.anexos.count()},
                         objeto_repr=f"Borrador {borrador.pk}")
    return documento
