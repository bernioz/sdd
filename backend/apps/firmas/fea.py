"""
Firma electrónica avanzada (FEA) manual (S-152; HU-29 a HU-31, CU-04).

El Firmante FEA asignado:
  1. descarga el PDF pendiente (`/documentos/{id}/descargar/`, queda auditado);
  2. lo firma FUERA del sistema con su certificado (token, tarjeta o firma en
     la nube, con la herramienta que use);
  3. sube el PDF firmado (`firmar_fea_manual`).

El sistema exige que el archivo subido sea un PDF válido con al menos una firma
digital incrustada. NO valida la criptografía, la cadena del certificado ni la
revocación (ver docs/fea.md, pyHanko). El PDF subido se guarda tal cual, sin
sello visible (cualquier cambio rompería la firma), como el archivo firmado de
la versión; el original queda intacto. Se registra la evidencia (`Firma` con
método FEA_MANUAL), el comprobante y el paso a Firmado, todo o nada.

El certificado registrado (HU-04) ya no bloquea: si no está registrado o está
vencido, solo se advierte y queda anotado en la evidencia.
"""

import hashlib
import logging

from django.db import transaction
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.almacenamiento import almacenamiento_privado
from apps.core.errores import Conflicto, ErrorNegocio
from apps.documentos.constantes import Estado
from apps.documentos.estados import transicionar
from apps.documentos.models import Documento, VersionDocumento
from apps.documentos.services import escanear_archivo
from apps.documentos.validacion import limpiar_nombre, validar_archivo
from apps.flujos.models import TipoFirma
from apps.notificaciones import eventos

from . import certificados, pdf
from .models import Firma, MetodoVerificacion
from .reglas import exigir_puede_firmar

logger = logging.getLogger(__name__)
METODO = "manual"


def metodo():
    return METODO


def aviso_certificado():
    """Mensaje de advertencia si el certificado registrado falta o venció (no impide firmar); si no, None."""
    bloqueo = certificados.bloqueo_certificado()
    return bloqueo[1] if bloqueo else None


def bloqueo_fea():
    """Precondiciones propias de la FEA además de bloqueo_para_firmar: ninguna (el certificado solo avisa)."""
    return None


def _exigir_fea(ctx, documento):
    exigir_puede_firmar(ctx.actor, documento)  # Por firmar, Firmante FEA asignado, no autor, con permiso
    version = documento.version_actual
    if version.tipo_firma != TipoFirma.FEA:
        raise Conflicto("Este documento se firma con FES: usa «Firmar con FES».", codigo="requiere_fes")
    if version.extension != "pdf":
        raise Conflicto("Solo se firman documentos PDF.", codigo="requiere_pdf")


def iniciar_firma_fea(ctx, documento):
    """Paso previo del asistente: valida que este usuario pueda firmar con FEA y devuelve las advertencias."""
    _exigir_fea(ctx, documento)
    return {"metodo": METODO, "aviso_certificado": aviso_certificado()}


def _guardar(almacen, carpeta, contenido, escritos):
    from .services import _guardar as guardar

    return guardar(almacen, carpeta, contenido, escritos)


def firmar_fea_manual(ctx, documento, archivo):
    """Recibe el PDF firmado fuera del sistema y deja el documento Firmado (S-152)."""
    validado = validar_archivo(archivo, solo_pdf=True)
    escanear_archivo(ctx, archivo, {"documento_id": documento.pk, "uso": "firma_fea"})
    archivo.seek(0)
    contenido = archivo.read()
    try:
        firmas = pdf.firmas_digitales(contenido)
    except pdf.ErrorPDF as exc:
        raise ErrorNegocio(str(exc), codigo="pdf_invalido") from exc
    if not firmas:
        raise ErrorNegocio(
            "El PDF no trae una firma digital. Fírmalo con tu certificado FEA y vuelve a subirlo.",
            codigo="pdf_sin_firma_digital",
        )

    almacen = almacenamiento_privado()
    escritos = []
    try:
        with transaction.atomic():
            Documento.objects.select_for_update().filter(pk=documento.pk).first()
            doc = Documento.objects.select_related("version_actual").get(pk=documento.pk)
            _exigir_fea(ctx, doc)
            version = VersionDocumento.objects.get(pk=doc.version_actual_id)
            from .services import _codigo_verificacion, _original_verificado

            original = _original_verificado(version)
            if validado.sha256 == version.sha256:
                raise ErrorNegocio("Subiste el mismo archivo sin firmar.", codigo="pdf_sin_firma_digital")
            # Las herramientas de firma PAdES agregan la firma al final sin tocar lo anterior:
            # si el subido empieza con los bytes del original, es ese mismo documento firmado.
            conserva_original = contenido.startswith(original)
            aviso = aviso_certificado()
            fecha = timezone.now()
            codigo = _codigo_verificacion()
            datos = pdf.DatosFirma(
                titulo=doc.titulo, numero_version=version.numero, nombre_original=version.nombre_original,
                firmante_nombre=ctx.actor.nombre_completo, firmante_correo=ctx.actor.email, fecha=fecha,
                ip=ctx.ip or "", metodo=MetodoVerificacion.FEA_MANUAL.label + " + doble factor de la sesión",
                tipo_firma=TipoFirma.FEA, sha256_original=version.sha256, codigo_verificacion=codigo,
                sha256_sellado=validado.sha256, firmante_cargo=ctx.actor.cargo,
            )
            comprobante = pdf.comprobante(datos)
            nombre_firmado = _guardar(almacen, "sellados", contenido, escritos)
            nombre_comprobante = _guardar(almacen, "comprobantes", comprobante, escritos)
            detalle = {
                "archivo_subido": limpiar_nombre(validado.nombre_original),
                "firmas_detectadas": firmas,
                "conserva_original": conserva_original,
                "aviso_certificado": aviso,
                "validacion": "Solo se comprobó que el PDF trae una firma digital incrustada (sin validar el certificado).",
            }
            firma = Firma.objects.create(
                documento=doc, version=version, firmante=ctx.actor, cargo_firmante=ctx.actor.cargo, solicitud=None,
                tipo_firma=TipoFirma.FEA, metodo=MetodoVerificacion.FEA_MANUAL, correo_verificacion=ctx.actor.email,
                fecha=fecha, ip=ctx.ip, user_agent=(ctx.user_agent or "")[:500], sha256_original=version.sha256,
                sha256_sellado=validado.sha256, codigo_verificacion=codigo, comprobante=nombre_comprobante,
                sha256_comprobante=hashlib.sha256(comprobante).hexdigest(), detalle_fea=detalle,
            )
            # Desde aquí la fila de la versión queda bloqueada por el trigger (RN-06).
            VersionDocumento.objects.filter(pk=version.pk).update(
                firmada=True, archivo_sellado=nombre_firmado, sha256_sellado=validado.sha256
            )
            registrar_evento(
                ctx, acciones.DOCUMENTO_FIRMADO, doc,
                {"firma_id": firma.pk, "version": version.numero, "tipo_firma": TipoFirma.FEA,
                 "metodo": firma.metodo, "sha256_original": version.sha256, "sha256_sellado": validado.sha256,
                 "codigo_verificacion": codigo, **detalle},
            )
            doc = transicionar(ctx, doc, Estado.FIRMADO, motivo="Firma electrónica avanzada (PDF firmado subido).",
                               datos={"firma_id": firma.pk})
            eventos.notificar(
                eventos.DOCUMENTO_FIRMADO, [doc.autor, version.creada_por], documento=doc, datos={"firma_id": firma.pk},
            )
    except Exception:
        for nombre in escritos:  # si algo falló, no quedan archivos huérfanos
            try:
                almacen.eliminar(nombre)
            except OSError:
                logger.exception("No se pudo eliminar el archivo huérfano %s", nombre)
        raise
    return firma
