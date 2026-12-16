"""
Firma electrónica simple (FES): CU-03, HU-26 a HU-28, CU-10.

Tres pasos, todos validados en el servidor:
  1. iniciar_firma()    envía un código de 6 dígitos al correo del firmante.
  2. verificar_codigo() comprueba el código y entrega un token de confirmación.
  3. confirmar_firma()  con el token y la confirmación explícita (RN-07), firma:
     congela la versión, registra la evidencia, genera el PDF sellado y el
     comprobante, y pasa el documento a Firmado. Todo o nada.

En cada paso se vuelve a comprobar (exigir_puede_firmar) que quien firma es el
firmante asignado, que no es el autor y que tiene el permiso (RN-08, RN-10,
RN-14). El código y el token nunca se guardan en claro.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.carpetas.models import NivelAcceso
from apps.core.almacenamiento import almacenamiento_privado
from apps.core.errores import Conflicto, ErrorNegocio
from apps.documentos.acceso import exigir_acceso
from apps.documentos.constantes import Estado
from apps.documentos.estados import transicionar
from apps.documentos.models import Documento, VersionDocumento
from apps.documentos.validacion import sha256_de_ruta
from apps.flujos.models import TipoFirma
from apps.notificaciones import eventos

from . import pdf
from .models import (
    ESTADOS_ABIERTOS,
    EstadoSolicitudFirma,
    Firma,
    MetodoVerificacion,
    SolicitudFirma,
)
from . import previos as firmas_previas
from .reglas import exigir_puede_firmar, tipo_firma_de

logger = logging.getLogger(__name__)
E = EstadoSolicitudFirma

PREGUNTA_CONFIRMACION = "¿Estás seguro de que quieres firmar este documento?"  # RN-07


# ---------------------------------------------------------------- ajustes --
def _ajuste(nombre, defecto):
    return getattr(settings, nombre, defecto)


def vigencia_codigo():
    return timedelta(minutes=_ajuste("FIRMA_CODIGO_VIGENCIA_MIN", 10))


def vigencia_confirmacion():
    return timedelta(minutes=_ajuste("FIRMA_CONFIRMACION_VIGENCIA_MIN", 5))


# ------------------------------------------------------------- utilidades --
def _hmac(solicitud_id, valor):
    clave = settings.SECRET_KEY.encode()
    return hmac.new(clave, f"{solicitud_id}:{valor}".encode(), hashlib.sha256).hexdigest()


def _coincide(solicitud_id, valor, guardado):
    return bool(guardado) and hmac.compare_digest(_hmac(solicitud_id, valor), guardado)


def _codigo_seis_digitos():
    return f"{secrets.randbelow(10**6):06d}"


def _codigo_verificacion():
    alfabeto = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin caracteres ambiguos (0/O, 1/I)
    bloques = ["".join(secrets.choice(alfabeto) for _ in range(4)) for _ in range(4)]
    return "SDD-" + "-".join(bloques)


def enmascarar(correo):
    usuario, _, dominio = correo.partition("@")
    return f"{usuario[:2]}{'*' * max(len(usuario) - 2, 1)}@{dominio}"


def resumen(documento, usuario=None):
    """Lo que se muestra antes de firmar (CU-03 paso 3)."""
    version = documento.version_actual
    previo = usuario is not None and firmas_previas.es_previo_pendiente(usuario, documento)
    return {
        "documento_id": documento.pk,
        "titulo": documento.titulo,
        "version": version.numero,
        "nombre_archivo": version.nombre_original,
        "tipo_firma": TipoFirma.FES if previo else version.tipo_firma,
        "firmante": usuario.nombre_completo if previo else (version.firmante.nombre_completo if version.firmante else None),
    }


def _validar_firmable(usuario, documento):
    """Reglas del servidor para cualquier paso de la firma FES."""
    exigir_puede_firmar(usuario, documento)  # Por firmar (o firmante previo, S-156), no autor, con permiso
    version = documento.version_actual
    if tipo_firma_de(usuario, documento) != TipoFirma.FES:
        raise Conflicto(
            "Este documento exige firma avanzada (FEA): usa «Firmar con FEA».",
            codigo="requiere_fea",
        )
    if version.extension != "pdf":
        raise Conflicto("Solo se firman documentos PDF.", codigo="requiere_pdf")
    if not usuario.email:
        raise ErrorNegocio("No tienes un correo registrado para recibir el código.", codigo="sin_correo")


def _documento_bloqueado(pk):
    Documento.objects.select_for_update(of=("self",)).filter(pk=pk).first()
    return Documento.objects.select_related("version_actual", "version_actual__firmante", "autor").get(pk=pk)


def _solicitud_propia(ctx, solicitud_id):
    solicitud = SolicitudFirma.objects.select_for_update().filter(pk=solicitud_id, firmante=ctx.actor).first()
    if solicitud is None:
        raise ErrorNegocio("La solicitud de firma no existe.", codigo="no_encontrada", status_code=404)
    return solicitud


def _cerrar(solicitud, estado):
    solicitud.estado = estado
    solicitud.token_hash = ""
    solicitud.fecha_cierre = timezone.now()
    solicitud.save(update_fields=["estado", "token_hash", "fecha_cierre"])


# ---------------------------------------------------------------- paso 1 --
def _limitar_envios(usuario, documento):
    ahora = timezone.now()
    espera = _ajuste("FIRMA_CODIGO_REENVIO_SEG", 60)
    ultima = (
        SolicitudFirma.objects.filter(firmante=usuario, documento=documento)
        .order_by("-fecha_creacion").values_list("fecha_creacion", flat=True).first()
    )
    if ultima and (ahora - ultima).total_seconds() < espera:
        faltan = int(espera - (ahora - ultima).total_seconds()) + 1
        raise ErrorNegocio(
            f"Espera {faltan} segundos antes de pedir un código nuevo.",
            codigo="espera_reenvio", detalles={"segundos": faltan}, status_code=429,
        )
    tope = _ajuste("FIRMA_CODIGOS_POR_HORA", 10)
    if SolicitudFirma.objects.filter(firmante=usuario, fecha_creacion__gte=ahora - timedelta(hours=1)).count() >= tope:
        raise ErrorNegocio(
            "Pediste demasiados códigos en la última hora. Inténtalo más tarde.",
            codigo="demasiados_codigos", status_code=429,
        )


def _enviar_codigo(usuario, codigo, minutos):
    # Texto neutro: nunca el nombre del documento (RN-18).
    send_mail(
        subject="Tu código para firmar un documento",
        message=(
            f"Hola {usuario.nombre}:\n\n"
            f"Tu código de verificación para firmar un documento es: {codigo}\n\n"
            f"Vence en {minutos} minutos y solo sirve una vez. Si no fuiste tú, ignora este correo "
            "y avisa a un administrador.\n"
        ),
        from_email=None,
        recipient_list=[usuario.email],
        fail_silently=False,
    )


def iniciar_firma(ctx, documento):
    """CU-03 pasos 2 y 3: valida, anula códigos anteriores y envía uno nuevo."""
    exigir_acceso(ctx.actor, documento, NivelAcceso.LECTURA)
    with transaction.atomic():
        doc = _documento_bloqueado(documento.pk)
        _validar_firmable(ctx.actor, doc)
        _limitar_envios(ctx.actor, doc)
        for anterior in SolicitudFirma.objects.select_for_update().filter(
            documento=doc, firmante=ctx.actor, estado__in=ESTADOS_ABIERTOS
        ):
            _cerrar(anterior, E.ANULADA)

        vigencia = vigencia_codigo()
        solicitud = SolicitudFirma(
            documento=doc, version=doc.version_actual, firmante=ctx.actor, correo=ctx.actor.email,
            codigo_expira=timezone.now() + vigencia, max_intentos=_ajuste("FIRMA_CODIGO_MAX_INTENTOS", 5),
            ip=ctx.ip,
        )
        codigo = _codigo_seis_digitos()
        solicitud.codigo_hash = _hmac(solicitud.pk, codigo)
        solicitud.save()
        registrar_evento(
            ctx, acciones.FIRMA_CODIGO_ENVIADO, doc,
            {"solicitud_id": str(solicitud.pk), "version": doc.version_actual.numero,
             "correo": enmascarar(solicitud.correo), "expira": solicitud.codigo_expira.isoformat()},
        )
        try:
            _enviar_codigo(ctx.actor, codigo, int(vigencia.total_seconds() // 60))
        except Exception as exc:  # noqa: BLE001 - cualquier fallo del correo revierte la solicitud
            logger.exception("No se pudo enviar el código de firma")
            raise ErrorNegocio(
                "No se pudo enviar el código a tu correo. Inténtalo de nuevo en unos minutos.",
                codigo="correo_no_enviado", status_code=503,
            ) from exc
    return solicitud, resumen(doc, ctx.actor)


# ---------------------------------------------------------------- paso 2 --
def _revalidar(ctx, solicitud):
    """El documento, la versión y el permiso pueden haber cambiado desde que se pidió el código."""
    doc = _documento_bloqueado(solicitud.documento_id)
    if doc.version_actual_id != solicitud.version_id:
        _cerrar(solicitud, E.ANULADA)
        return doc, Conflicto(
            "El documento cambió desde que pediste el código. Pide uno nuevo.", codigo="version_cambiada"
        )
    try:
        _validar_firmable(ctx.actor, doc)
    except ErrorNegocio as exc:
        _cerrar(solicitud, E.ANULADA)
        return doc, exc
    return doc, None


def verificar_codigo(ctx, solicitud_id, codigo):
    """
    CU-03 paso 4. Un código incorrecto o vencido muestra un error y permite
    reintentar (A1); al agotar los intentos la solicitud se bloquea. Los
    intentos fallidos se guardan aunque la respuesta sea un error.
    """
    error = None
    resultado = None
    with transaction.atomic():
        solicitud = _solicitud_propia(ctx, solicitud_id)
        if solicitud.estado == E.BLOQUEADA:
            error = ErrorNegocio(
                "Superaste el número de intentos. Pide un código nuevo.", codigo="intentos_agotados", status_code=429
            )
        elif solicitud.estado == E.VERIFICADA:
            error = Conflicto("El código ya fue verificado: confirma la firma.", codigo="codigo_ya_verificado")
        elif solicitud.estado != E.PENDIENTE:
            error = Conflicto("Esta solicitud de firma ya no está vigente. Pide un código nuevo.", codigo="solicitud_cerrada")
        else:
            doc, error = _revalidar(ctx, solicitud)
            if error is None and timezone.now() >= solicitud.codigo_expira:
                error = ErrorNegocio("El código venció. Pide uno nuevo.", codigo="codigo_vencido")
            elif error is None and not _coincide(solicitud.pk, (codigo or "").strip(), solicitud.codigo_hash):
                solicitud.intentos += 1
                restantes = solicitud.max_intentos - solicitud.intentos
                if restantes <= 0:
                    solicitud.estado = E.BLOQUEADA
                    solicitud.fecha_cierre = timezone.now()
                solicitud.save(update_fields=["intentos", "estado", "fecha_cierre"])
                registrar_evento(
                    ctx, acciones.FIRMA_CODIGO_BLOQUEADO if restantes <= 0 else acciones.FIRMA_CODIGO_FALLIDO, doc,
                    {"solicitud_id": str(solicitud.pk), "intentos": solicitud.intentos},
                )
                if restantes <= 0:
                    error = ErrorNegocio(
                        "Código incorrecto. Superaste el número de intentos: pide un código nuevo.",
                        codigo="intentos_agotados", status_code=429,
                    )
                else:
                    error = ErrorNegocio(
                        f"Código incorrecto. Te quedan {restantes} intentos.",
                        codigo="codigo_incorrecto", detalles={"intentos_restantes": restantes},
                    )
            elif error is None:
                token = secrets.token_urlsafe(32)
                solicitud.estado = E.VERIFICADA
                solicitud.token_hash = _hmac(solicitud.pk, token)
                solicitud.token_expira = timezone.now() + vigencia_confirmacion()
                solicitud.fecha_verificacion = timezone.now()
                solicitud.codigo_hash = ""  # el código ya no sirve
                solicitud.save()
                registrar_evento(ctx, acciones.FIRMA_CODIGO_VERIFICADO, doc, {"solicitud_id": str(solicitud.pk)})
                resultado = {
                    "token_confirmacion": token,
                    "expira": solicitud.token_expira,
                    "pregunta": PREGUNTA_CONFIRMACION,
                    "resumen": resumen(doc, ctx.actor),
                }
    if error is not None:  # fuera de la transacción: el intento fallido ya quedó guardado
        raise error
    return resultado


# ---------------------------------------------------------------- paso 3 --
def confirmar_firma(ctx, solicitud_id, token, confirmo, timbre=None):
    """
    CU-03 pasos 6 a 10. Sin la confirmación explícita y un token válido no se firma.
    `timbre` ({pagina, x, y} en puntos PDF) es la posición elegida por el firmante;
    si no viene, el timbre va en la posición por defecto (S-147).
    """
    if confirmo is not True or not token:
        raise ErrorNegocio(
            f"Debes confirmar la firma respondiendo «{PREGUNTA_CONFIRMACION}».", codigo="confirmacion_requerida"
        )
    error = None
    firma = None
    almacen = almacenamiento_privado()
    escritos = []
    try:
        with transaction.atomic():
            solicitud = _solicitud_propia(ctx, solicitud_id)
            if solicitud.estado == E.PENDIENTE:
                error = Conflicto("Primero ingresa el código de verificación.", codigo="codigo_no_verificado")
            elif solicitud.estado != E.VERIFICADA:
                error = Conflicto("Esta solicitud de firma ya no está vigente. Pide un código nuevo.",
                                  codigo="solicitud_cerrada")
            elif timezone.now() >= solicitud.token_expira:
                _cerrar(solicitud, E.ANULADA)
                error = ErrorNegocio("La confirmación venció. Pide un código nuevo.", codigo="confirmacion_vencida")
            elif not _coincide(solicitud.pk, token, solicitud.token_hash):
                _cerrar(solicitud, E.ANULADA)  # un token equivocado invalida la solicitud
                error = ErrorNegocio("La confirmación no es válida. Pide un código nuevo.",
                                     codigo="confirmacion_invalida")
            else:
                doc, error = _revalidar(ctx, solicitud)
                if error is None:
                    firma = _firmar(ctx, doc, solicitud, almacen, escritos, timbre)
    except Exception:
        for nombre in escritos:  # si algo falló, no quedan archivos huérfanos
            try:
                almacen.eliminar(nombre)
            except OSError:
                logger.exception("No se pudo eliminar el archivo huérfano %s", nombre)
        raise
    if error is not None:
        raise error
    return firma


def _guardar(almacen, carpeta, contenido, escritos):
    nombre = almacen.save(f"{carpeta}/{timezone.now():%Y/%m}/{secrets.token_hex(16)}", ContentFile(contenido))
    escritos.append(nombre)
    almacen.proteger(nombre)
    return nombre


def _original_verificado(version):
    """Bytes del archivo de la versión, comprobando que no cambió desde que se subió."""
    almacen = almacenamiento_privado()
    original = None
    if almacen.exists(version.archivo.name):
        with open(almacen.path(version.archivo.name), "rb") as f:
            original = f.read()
    # Se verifica la huella de los mismos bytes que se van a sellar.
    if original is None or hashlib.sha256(original).hexdigest() != version.sha256:
        logger.critical("Integridad ALTERADA antes de firmar la versión %s", version.pk)
        raise ErrorNegocio(
            "El archivo no coincide con el registrado al subirlo y no se puede firmar. Avisa a un administrador.",
            codigo="archivo_alterado", status_code=409,
        )
    return original


def pdf_para_firmar(version):
    """
    Bytes sobre los que se firma: el original o, si ya firmaron firmantes
    previos (S-156), el PDF con sus timbres. Ambos se verifican antes.
    """
    original = _original_verificado(version)
    if version.firmada or not version.archivo_sellado:
        return original
    almacen = almacenamiento_privado()
    contenido = None
    if almacen.exists(version.archivo_sellado.name):
        with open(almacen.path(version.archivo_sellado.name), "rb") as f:
            contenido = f.read()
    if contenido is None or hashlib.sha256(contenido).hexdigest() != version.sha256_sellado:
        logger.critical("Integridad ALTERADA en el PDF con firmas previas de la versión %s", version.pk)
        raise ErrorNegocio(
            "El PDF con las firmas anteriores no coincide con el registrado y no se puede firmar. "
            "Avisa a un administrador.",
            codigo="archivo_alterado", status_code=409,
        )
    return contenido


def _firmas_anteriores(version):
    return version.firmas.count() if not version.firmada else 0


def _leyendas_reservadas(version):
    """
    S-156/S-158: con firmantes previos, el pie queda reservado para las leyendas
    de todas las firmas que llevará el PDF: una por firmante previo y, con FES,
    la del firmante final (la FEA no agrega leyenda). 0 si no hay previos.
    """
    previos = version.firmantes_previos.count()
    if not previos:
        return 0
    return previos + (1 if version.tipo_firma == TipoFirma.FES else 0)


def _zona_del_timbre(version, original, timbre, previo=False):
    total = _leyendas_reservadas(version)
    try:
        if timbre:
            zona = pdf.zona_elegida(original, timbre.get("pagina"), timbre.get("x"), timbre.get("y"))
            franja = pdf.franja_leyendas(total)
            if total and zona["y"] < franja:
                # S-156: un timbre dentro de la franja de leyendas quedaría tapado por las firmas siguientes.
                raise ErrorNegocio(
                    "El timbre no puede ir tan abajo: ese espacio queda reservado para las leyendas de las firmas. "
                    "Súbelo un poco.", codigo="timbre_invalido", detalles={"y_minima": franja},
                )
            return zona
        if previo:  # S-156: los timbres previos no van sobre el nombre del Firmante FEA
            return pdf.zona_timbre_previo(original, _firmas_anteriores(version), total)
        if total and not version.zona_firma:
            # S-158: FES final en un PDF subido: junto a los timbres previos (siguiente casilla), sin taparlos.
            return pdf.zona_timbre_previo(original, version.firmantes_previos.count(), total)
        zona = pdf.zona_timbre(original, version.zona_firma)
        if total:  # el timbre final tampoco queda bajo las leyendas
            zona["y"] = max(zona["y"], pdf.franja_leyendas(total))
        return zona
    except pdf.ErrorPDF as exc:
        raise ErrorNegocio(str(exc), codigo="timbre_invalido" if timbre else "pdf_no_sellable", status_code=400 if timbre else 422) from exc


def vista_timbre(ctx, documento):
    """Datos para ubicar el timbre antes de firmar: tamaño de las páginas y posición por defecto."""
    _validar_firmable(ctx.actor, documento)
    version = documento.version_actual
    base = pdf_para_firmar(version)
    previo = firmas_previas.es_previo_pendiente(ctx.actor, documento)
    try:
        paginas = pdf.paginas(base)
    except pdf.ErrorPDF as exc:
        raise ErrorNegocio(str(exc), codigo="pdf_no_sellable", status_code=422) from exc
    # S-156: con firmantes previos, el pie queda reservado para las leyendas de todas las firmas.
    total = _leyendas_reservadas(version)
    y_minima = pdf.franja_leyendas(total) if total else 0
    return {"version": version.numero, "paginas": paginas, "zona": _zona_del_timbre(version, base, None, previo),
            "y_minima": y_minima}


def imagen_pagina(ctx, documento, indice):
    """PNG de una página del documento por firmar (solo para el firmante designado)."""
    _validar_firmable(ctx.actor, documento)
    base = pdf_para_firmar(documento.version_actual)  # S-156: con los timbres que ya tiene
    try:
        return pdf.imagen_pagina(base, indice)
    except pdf.ErrorPDF as exc:
        raise ErrorNegocio(str(exc), codigo="pagina_invalida", status_code=404) from exc


def _firmar(ctx, doc, solicitud, almacen, escritos, timbre=None):
    version = VersionDocumento.objects.get(pk=doc.version_actual_id)
    previo = firmas_previas.es_previo_pendiente(ctx.actor, doc)  # S-156: firma parcial, el flujo sigue
    original = pdf_para_firmar(version)
    tipo_firma = TipoFirma.FES if previo else version.tipo_firma
    anteriores = _firmas_anteriores(version)

    fecha = timezone.now()
    codigo = _codigo_verificacion()
    datos = pdf.DatosFirma(
        titulo=doc.titulo, numero_version=version.numero, nombre_original=version.nombre_original,
        firmante_nombre=ctx.actor.nombre_completo, firmante_correo=solicitud.correo, fecha=fecha,
        ip=ctx.ip or "", metodo=MetodoVerificacion.CODIGO_CORREO.label + " + doble factor de la sesión",
        tipo_firma=tipo_firma, sha256_original=version.sha256, codigo_verificacion=codigo,
        firmante_cargo=ctx.actor.cargo, firmas_anteriores=anteriores,
    )
    datos.zona_firma = _zona_del_timbre(version, original, timbre, previo)
    try:
        sellado = pdf.sellar(original, datos)
    except pdf.ErrorPDF as exc:
        raise ErrorNegocio(str(exc), codigo="pdf_no_sellable", status_code=422) from exc
    except Exception as exc:  # noqa: BLE001 - CU-03 A4: error técnico, se puede reintentar
        logger.exception("Error técnico al sellar el PDF de la versión %s", version.pk)
        raise ErrorNegocio(
            "Ocurrió un error técnico al firmar. No se firmó nada; inténtalo de nuevo.",
            codigo="error_tecnico_firma", status_code=503,
        ) from exc
    datos.sha256_sellado = hashlib.sha256(sellado).hexdigest()
    comprobante = pdf.comprobante(datos)

    nombre_sellado = _guardar(almacen, "sellados", sellado, escritos)
    nombre_comprobante = _guardar(almacen, "comprobantes", comprobante, escritos)

    firma = Firma.objects.create(
        documento=doc, version=version, firmante=ctx.actor, cargo_firmante=ctx.actor.cargo, solicitud=solicitud, tipo_firma=tipo_firma,
        metodo=MetodoVerificacion.CODIGO_CORREO, correo_verificacion=solicitud.correo, fecha=fecha, ip=ctx.ip,
        user_agent=(ctx.user_agent or "")[:500], sha256_original=version.sha256,
        sha256_sellado=datos.sha256_sellado, codigo_verificacion=codigo, comprobante=nombre_comprobante,
        sha256_comprobante=hashlib.sha256(comprobante).hexdigest(), zona_timbre=datos.zona_firma,
        archivo_sellado=nombre_sellado, sha256_entrada=hashlib.sha256(original).hexdigest(),
    )
    _cerrar(solicitud, E.FIRMADA)
    datos_evento = {
        "firma_id": firma.pk, "version": version.numero, "tipo_firma": tipo_firma,
        "metodo": firma.metodo, "sha256_original": firma.sha256_original, "sha256_entrada": firma.sha256_entrada,
        "sha256_sellado": firma.sha256_sellado, "codigo_verificacion": codigo,
        "timbre": {**datos.zona_firma, "movido": bool(timbre)},
    }
    if previo:
        # La versión aún no queda firmada: se guarda el PDF con este timbre para el siguiente firmante.
        VersionDocumento.objects.filter(pk=version.pk).update(
            archivo_sellado=nombre_sellado, sha256_sellado=datos.sha256_sellado
        )
        faltan = firmas_previas.pendientes(version)
        registrar_evento(ctx, acciones.FIRMA_PREVIA, doc, {**datos_evento, "faltan": [u.pk for u in faltan]})
        eventos.notificar(
            eventos.FIRMA_PREVIA, [doc.autor, version.creada_por], documento=doc,
            datos={"firma_id": firma.pk, "firmante": ctx.actor.nombre_completo, "faltan": len(faltan)},
        )
        if not faltan:  # firmaron todos: ahora lo revisa y firma el Firmante FEA
            from apps.documentos.avisos import avisar_responsables

            avisar_responsables(doc)
        return firma
    # Desde aquí la fila de la versión queda bloqueada por el trigger (RN-06).
    VersionDocumento.objects.filter(pk=version.pk).update(
        firmada=True, archivo_sellado=nombre_sellado, sha256_sellado=datos.sha256_sellado
    )
    registrar_evento(ctx, acciones.DOCUMENTO_FIRMADO, doc, datos_evento)
    doc = transicionar(ctx, doc, Estado.FIRMADO, motivo="Firma electrónica simple.", datos={"firma_id": firma.pk})
    eventos.notificar(
        eventos.DOCUMENTO_FIRMADO, [doc.autor, version.creada_por], documento=doc,
        datos={"firma_id": firma.pk},
    )
    return firma


def cancelar_firma(ctx, solicitud_id):
    """CU-03 A2: el firmante cancela; el documento queda sin cambios."""
    with transaction.atomic():
        solicitud = _solicitud_propia(ctx, solicitud_id)
        if solicitud.estado in ESTADOS_ABIERTOS:
            _cerrar(solicitud, E.CANCELADA)
            registrar_evento(ctx, acciones.FIRMA_CANCELADA, solicitud.documento, {"solicitud_id": str(solicitud.pk)})
    return solicitud


# ------------------------------------------------------- integridad (CU-10) --
def _hash_archivo(nombre):
    almacen = almacenamiento_privado()
    return sha256_de_ruta(almacen.path(nombre)) if nombre and almacen.exists(nombre) else None


def estado_integridad(firma):
    """Recalcula las huellas del original, del PDF sellado y del comprobante."""
    version = firma.version
    original = _hash_archivo(version.archivo.name)
    # S-156: cada firma guarda su propio PDF; las antiguas usan el sellado de la versión.
    archivo = firma.archivo_sellado.name if firma.archivo_sellado else (
        version.archivo_sellado.name if version.archivo_sellado else None
    )
    sellado = _hash_archivo(archivo)
    comprobante_ = _hash_archivo(firma.comprobante.name)
    detalle = {
        "original": {"registrado": firma.sha256_original, "actual": original},
        "sellado": {"registrado": firma.sha256_sellado, "actual": sellado},
        "comprobante": {"registrado": firma.sha256_comprobante, "actual": comprobante_},
    }
    integro = all(d["registrado"] == d["actual"] for d in detalle.values()) and version.sha256 == firma.sha256_original
    return integro, detalle


def verificar_integridad_firma(ctx, firma):
    exigir_acceso(ctx.actor, firma.documento, NivelAcceso.LECTURA)
    integro, detalle = estado_integridad(firma)
    if not integro:
        logger.critical("Integridad ALTERADA en la firma %s (documento %s)", firma.pk, firma.documento_id)
    with transaction.atomic():
        registrar_evento(
            ctx, acciones.FIRMA_INTEGRIDAD_VERIFICADA, firma.documento,
            {"firma_id": firma.pk, "version": firma.version.numero, "integro": integro},
        )
    return {
        "firma_id": firma.pk,
        "version": firma.version.numero,
        "codigo_verificacion": firma.codigo_verificacion,
        "integro": integro,
        "resultado": "Íntegro" if integro else "Alterado",
        "detalle": detalle,
        "verificado_en": timezone.now(),
    }


def abrir_comprobante(ctx, firma):
    exigir_acceso(ctx.actor, firma.documento, NivelAcceso.LECTURA)
    almacen = almacenamiento_privado()
    if not almacen.exists(firma.comprobante.name):
        raise ErrorNegocio("El comprobante no está disponible. Avisa a un administrador.",
                           codigo="archivo_no_disponible", status_code=500)
    with transaction.atomic():
        registrar_evento(ctx, acciones.COMPROBANTE_DESCARGADO, firma.documento, {"firma_id": firma.pk})
    return almacen.open(firma.comprobante.name, "rb")
