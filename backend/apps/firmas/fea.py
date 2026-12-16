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

S-161: si FirmaGob está configurado (`FIRMAGOB_ACTIVO`), «Firmar con FEA» envía
el PDF a la API de FirmaGob con el OTP del firmante y guarda el PDF firmado que
devuelve (`firmar_fea_firmagob`). La subida manual queda como respaldo.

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

from . import certificados, firmagob, pdf
from .models import Firma, MetodoVerificacion
from .reglas import exigir_puede_firmar

logger = logging.getLogger(__name__)
METODO = "manual"


def metodo():
    return "firmagob" if firmagob.activo() else METODO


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
    datos = {"metodo": metodo(), "aviso_certificado": aviso_certificado(), "requiere_otp": False,
             "ambiente_pruebas": False, "falta_rut": False, "muy_grande_firmagob": False}
    if firmagob.activo():
        from .services import pdf_para_firmar

        c = firmagob.configuracion()
        version = VersionDocumento.objects.get(pk=documento.version_actual_id)
        datos.update(requiere_otp=c.atendida, ambiente_pruebas=c.es_pruebas,
                     falta_rut=not (c.run_prueba or firmagob.run_sin_dv(ctx.actor.rut)),
                     # S-163: se avisa antes, en vez de fallar al enviar a FirmaGob.
                     muy_grande_firmagob=not firmagob.cabe_en_solicitud(pdf_para_firmar(version)))
    return datos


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

    detalle = {
        "archivo_subido": limpiar_nombre(validado.nombre_original),
        "firmas_detectadas": firmas,
        "validacion": "Solo se comprobó que el PDF trae una firma digital incrustada (sin validar el certificado).",
    }
    firma = _registrar(ctx, documento, contenido, metodo_firma=MetodoVerificacion.FEA_MANUAL, detalle=detalle,
                       motivo="Firma electrónica avanzada (PDF firmado subido).", sha256_subido=validado.sha256)
    return firma


def _registrar(ctx, documento, contenido, *, metodo_firma, detalle, motivo, sha256_subido=None, sha256_enviado=None):
    """
    Guarda el PDF firmado con FEA como archivo firmado de la versión, la evidencia (`Firma`), el
    comprobante, la auditoría y el paso a Firmado, todo o nada. `sha256_enviado` (FirmaGob): huella del
    PDF que se mandó a firmar; si la versión cambió entretanto, no se registra.
    """
    sha256_firmado = sha256_subido or hashlib.sha256(contenido).hexdigest()
    almacen = almacenamiento_privado()
    escritos = []
    try:
        with transaction.atomic():
            Documento.objects.select_for_update().filter(pk=documento.pk).first()
            doc = Documento.objects.select_related("version_actual").get(pk=documento.pk)
            _exigir_fea(ctx, doc)
            version = VersionDocumento.objects.get(pk=doc.version_actual_id)
            from .services import _codigo_verificacion, pdf_para_firmar

            # S-156: si hubo firmantes previos, se firma el PDF que ya trae sus timbres.
            original = pdf_para_firmar(version)
            sha256_entrada = hashlib.sha256(original).hexdigest()
            if sha256_enviado and sha256_enviado != sha256_entrada:
                raise Conflicto("El documento cambió mientras se firmaba. Vuelve a intentarlo.", codigo="documento_cambio")
            if sha256_firmado in {version.sha256, sha256_entrada}:
                raise ErrorNegocio("Subiste el mismo archivo sin firmar.", codigo="pdf_sin_firma_digital")
            # Las herramientas de firma PAdES agregan la firma al final sin tocar lo anterior:
            # si el firmado empieza con los bytes del original, es ese mismo documento firmado.
            detalle = {**detalle, "conserva_original": contenido.startswith(original),
                       "aviso_certificado": aviso_certificado()}
            fecha = timezone.now()
            codigo = _codigo_verificacion()
            datos = pdf.DatosFirma(
                titulo=doc.titulo, numero_version=version.numero, nombre_original=version.nombre_original,
                firmante_nombre=ctx.actor.nombre_completo, firmante_correo=ctx.actor.email, fecha=fecha,
                ip=ctx.ip or "", metodo=MetodoVerificacion(metodo_firma).label + " + doble factor de la sesión",
                tipo_firma=TipoFirma.FEA, sha256_original=version.sha256, codigo_verificacion=codigo,
                sha256_sellado=sha256_firmado, firmante_cargo=ctx.actor.cargo,
            )
            comprobante = pdf.comprobante(datos)
            nombre_firmado = _guardar(almacen, "sellados", contenido, escritos)
            nombre_comprobante = _guardar(almacen, "comprobantes", comprobante, escritos)
            firma = Firma.objects.create(
                documento=doc, version=version, firmante=ctx.actor, cargo_firmante=ctx.actor.cargo, solicitud=None,
                tipo_firma=TipoFirma.FEA, metodo=metodo_firma, correo_verificacion=ctx.actor.email,
                fecha=fecha, ip=ctx.ip, user_agent=(ctx.user_agent or "")[:500], sha256_original=version.sha256,
                sha256_sellado=sha256_firmado, codigo_verificacion=codigo, comprobante=nombre_comprobante,
                sha256_comprobante=hashlib.sha256(comprobante).hexdigest(), detalle_fea=detalle,
                archivo_sellado=nombre_firmado, sha256_entrada=sha256_entrada,
            )
            # Desde aquí la fila de la versión queda bloqueada por el trigger (RN-06).
            VersionDocumento.objects.filter(pk=version.pk).update(
                firmada=True, archivo_sellado=nombre_firmado, sha256_sellado=sha256_firmado
            )
            registrar_evento(
                ctx, acciones.DOCUMENTO_FIRMADO, doc,
                {"firma_id": firma.pk, "version": version.numero, "tipo_firma": TipoFirma.FEA,
                 "metodo": firma.metodo, "sha256_original": version.sha256, "sha256_entrada": sha256_entrada,
                 "sha256_sellado": sha256_firmado, "codigo_verificacion": codigo, **detalle},
            )
            doc = transicionar(ctx, doc, Estado.FIRMADO, motivo=motivo, datos={"firma_id": firma.pk})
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


def firmar_fea_firmagob(ctx, documento, otp=None, *, enviar=None):
    """
    S-161: firma con FirmaGob. Se envía el PDF pendiente (con los timbres previos, S-156) y la
    firma visible en la zona del firmante; FirmaGob lo firma con el certificado del funcionario
    (validado con su OTP) y el PDF firmado queda como archivo de la versión.
    """
    if not firmagob.activo():
        raise Conflicto("La firma con FirmaGob no está configurada: sube el PDF firmado.", codigo="firmagob_inactivo")
    _exigir_fea(ctx, documento)
    from .services import _zona_del_timbre, pdf_para_firmar

    version = VersionDocumento.objects.get(pk=documento.version_actual_id)
    original = pdf_para_firmar(version)
    c = firmagob.configuracion()
    run = c.run_prueba if c.es_pruebas and c.run_prueba else firmagob.run_sin_dv(ctx.actor.rut)
    try:
        zona = _zona_del_timbre(version, original, None)
        layout = firmagob.layout_xml(zona, firmagob.imagen_firma(ctx.actor.nombre_completo, ctx.actor.cargo))
    except ErrorNegocio:
        zona, layout = None, None  # sin posición válida se firma igual, sin firma visible
    # La llamada externa va FUERA de la transacción (puede tardar hasta FIRMAGOB_TIMEOUT_SEG).
    resultado = firmagob.firmar_pdf(original, run=run, otp=otp, descripcion=documento.titulo, layout=layout, c=c,
                                    enviar=enviar)
    try:
        firmas = pdf.firmas_digitales(resultado.contenido)
    except pdf.ErrorPDF as exc:
        raise ErrorNegocio("FirmaGob devolvió un PDF que no se puede leer.", codigo="firmagob_no_firmado",
                           status_code=502) from exc
    if not firmas:
        raise ErrorNegocio("FirmaGob devolvió el PDF sin firma digital.", codigo="firmagob_no_firmado", status_code=502)
    detalle = {
        "proveedor": "FirmaGob",
        "ambiente": "pruebas (firma NO válida)" if c.es_pruebas else "producción",
        "id_solicitud": resultado.id_solicitud,
        "estado_firmagob": resultado.estado_documento,
        "firmas_detectadas": firmas,
        "firma_visible": zona,
        "validacion": "Firmado por la API de FirmaGob con el certificado del funcionario"
                      + (" y su OTP." if c.atendida else " (firma desatendida)."),
    }
    return _registrar(ctx, documento, resultado.contenido, metodo_firma=MetodoVerificacion.FIRMAGOB, detalle=detalle,
                      motivo="Firma electrónica avanzada con FirmaGob.", sha256_enviado=hashlib.sha256(original).hexdigest())
