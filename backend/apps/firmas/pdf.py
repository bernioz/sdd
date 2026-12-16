"""
PDF sellado y comprobante de la FES (HU-27, HU-28).

- Leyenda de firma en el pie de CADA página (una línea, sin tapar el pie del oficio).
- Timbre de firma: por defecto sobre el nombre del firmante (PDFs de «Crear archivo», que
  anotan `zona_firma`) o abajo a la derecha de la última página (PDFs subidos). El firmante
  puede moverlo antes de firmar (S-147).
- Sin página de firma al final (decisión del usuario, 14/12/2026): la evidencia
  completa va en el comprobante, un PDF aparte.

El contenido de las páginas originales no se modifica: leyenda y timbre se agregan
como una capa encima (pikepdf).
"""

import io
import math
from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace

import pikepdf
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

NOTA_LEGAL = (
    "Firma electrónica simple (Ley 19.799). La integridad se verifica comparando la huella SHA-256 "
    "del archivo con la registrada al firmar."
)


# Tamaño del recuadro del timbre (incluye 2 mm de aire bajo el sello).
ANCHO_TIMBRE = 82 * mm
ALTO_TIMBRE = 27 * mm
# Posición por defecto en PDFs subidos: última página, abajo a la derecha, sobre la leyenda.
MARGEN_DERECHO_TIMBRE = 18 * mm
ALTURA_TIMBRE_POR_DEFECTO = 16 * mm
# S-156: con varias firmas en el mismo PDF, cada leyenda va sobre la anterior.
PASO_LEYENDA = 24
MARGEN_IZQUIERDO_TIMBRE = 18 * mm
SEPARACION_TIMBRES = 5 * mm


class ErrorPDF(Exception):
    """El PDF no se pudo procesar (protegido, dañado, etc.)."""


@dataclass
class DatosFirma:
    titulo: str
    numero_version: int
    nombre_original: str
    firmante_nombre: str
    firmante_correo: str
    fecha: datetime
    ip: str
    metodo: str
    tipo_firma: str
    sha256_original: str
    codigo_verificacion: str
    sha256_sellado: str = ""
    firmante_cargo: str = ""
    zona_firma: dict | None = None
    firmas_anteriores: int = 0  # S-156: timbres que ya trae el PDF (la leyenda va sobre las suyas)

    @property
    def fecha_texto(self):
        local = timezone.localtime(self.fecha)
        return local.strftime("%d/%m/%Y %H:%M:%S") + f" ({timezone.get_current_timezone_name()}, UTC{local:%z})"

    @property
    def fecha_corta(self):
        return timezone.localtime(self.fecha).strftime("%d/%m/%Y %H:%M") + " hrs."

    @property
    def tipo_texto(self):
        return "Firma electrónica simple (FES)" if self.tipo_firma == "FES" else self.tipo_firma


# ------------------------------------------------------------------- dibujo --
def _partir(texto, ancho_max, c, fuente, tamano):
    """Parte un texto largo (por ejemplo, un hash) en líneas que caben en el ancho."""
    lineas, actual = [], ""
    for caracter in texto:
        if c.stringWidth(actual + caracter, fuente, tamano) > ancho_max:
            lineas.append(actual)
            actual = ""
        actual += caracter
    return lineas + ([actual] if actual else [])


def _tabla(c, filas, x, y, ancho):
    for etiqueta, valor in filas:
        c.setFont("Helvetica-Bold", 9)
        c.drawString(x, y, etiqueta)
        c.setFont("Helvetica", 9)
        lineas = _partir(str(valor), ancho - 52 * mm, c, "Helvetica", 9) or [""]
        for i, linea in enumerate(lineas):
            c.drawString(x + 52 * mm, y - i * 11, linea)
        y -= 11 * len(lineas) + 6
    return y


def _filas(datos, con_sellado):
    filas = [
        ("Documento", datos.titulo),
        ("Versión", datos.numero_version),
        ("Archivo original", datos.nombre_original),
        ("Tipo de firma", datos.tipo_texto),
        ("Firmante", f"{datos.firmante_nombre} <{datos.firmante_correo}>"),
        ("Cargo", datos.firmante_cargo or "no informado"),
        ("Fecha y hora", datos.fecha_texto),
        ("Dirección IP", datos.ip or "no disponible"),
        ("Método de verificación", datos.metodo),
        ("SHA-256 del original", datos.sha256_original),
    ]
    if con_sellado:
        filas.append(("SHA-256 del PDF sellado", datos.sha256_sellado))
    filas.append(("Código de verificación", datos.codigo_verificacion))
    return filas


def _pagina_evidencia(titulo_pagina, datos, con_sellado):
    salida = io.BytesIO()
    ancho, alto = A4
    c = canvas.Canvas(salida, pagesize=A4)
    c.setTitle(titulo_pagina)
    margen = 20 * mm
    c.setFillColor(colors.HexColor("#1f3a5f"))
    c.rect(0, alto - 28 * mm, ancho, 28 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(margen, alto - 17 * mm, titulo_pagina)
    c.setFillColor(colors.black)
    y = _tabla(c, _filas(datos, con_sellado), margen, alto - 42 * mm, ancho - 2 * margen)

    c.setFont("Helvetica", 8)
    c.drawString(margen, y - 6 * mm, "Para verificar esta firma, busca el código de verificación dentro del sistema.")

    c.setFont("Helvetica-Oblique", 7.5)
    for i, linea in enumerate(_partir(NOTA_LEGAL, ancho - 2 * margen, c, "Helvetica-Oblique", 7.5)):
        c.drawString(margen, 15 * mm - i * 9, linea)
    c.showPage()
    c.save()
    return salida.getvalue()


AZUL_SELLO = colors.HexColor("#00556b")
CELESTE_SELLO = colors.HexColor("#0083a4")


def _leyenda(datos):
    cargo = f", {datos.firmante_cargo}" if datos.firmante_cargo else ""
    return (f"Firmado electrónicamente ({datos.tipo_firma}) por {datos.firmante_nombre}{cargo} el {datos.fecha_corta} "
            f"· Código de verificación: {datos.codigo_verificacion}")


def _dibujar_leyenda(c, ancho, texto, base=0):
    """Franja al borde inferior, por debajo del pie del oficio (que está a 10-14 mm)."""
    tamano = 6.5 if ancho >= 400 else 5
    lineas = simpleSplit(texto, "Helvetica", tamano, ancho - 24)
    alto = 4 + len(lineas) * (tamano + 1.5)
    c.setFillColor(colors.Color(1, 1, 1, alpha=0.9))
    c.rect(0, base, ancho, alto + 4, fill=1, stroke=0)
    c.setFillColor(CELESTE_SELLO)
    c.setFont("Helvetica", tamano)
    for i, linea in enumerate(reversed(lineas)):
        c.drawCentredString(ancho / 2, base + 5 + i * (tamano + 1.5), linea)


def _dibujar_timbre(c, zona, datos):
    """Recuadro con nombre, cargo, fecha y código, centrado y apoyado sobre el nombre impreso."""
    ancho = min(82 * mm, zona["ancho"])
    cx = zona["x"] + zona["ancho"] / 2
    texto_ancho = ancho - 8 * mm
    lineas = [("Helvetica-Bold", 7.5, AZUL_SELLO, f"FIRMADO ELECTRÓNICAMENTE ({datos.tipo_firma})")]
    for fuente, tamano, valor in (("Helvetica-Bold", 8, datos.firmante_nombre), ("Helvetica", 7.5, datos.firmante_cargo),
                                  ("Helvetica", 7, datos.fecha_corta),
                                  ("Helvetica", 7, f"Código de verificación: {datos.codigo_verificacion}")):
        for linea in simpleSplit(valor or "", fuente, tamano, texto_ancho):
            lineas.append((fuente, tamano, colors.HexColor("#1f3540"), linea))
    alto = min(6 * mm + sum(t + 2.5 for _, t, _, _ in lineas), zona["alto"] - 2 * mm)
    y0 = zona["y"] + 2 * mm  # 2 mm sobre el nombre impreso
    c.setStrokeColor(CELESTE_SELLO)
    c.setFillColor(colors.HexColor("#eef9fb"))
    c.setLineWidth(0.9)
    c.roundRect(cx - ancho / 2, y0, ancho, alto, 2.5 * mm, fill=1, stroke=1)
    y = y0 + alto - 3 * mm
    for fuente, tamano, color, linea in lineas:
        y -= tamano
        if y < y0 + 1.5 * mm:
            break
        c.setFont(fuente, tamano)
        c.setFillColor(color)
        c.drawCentredString(cx, y, linea)
        y -= 2.5


def _capa(ancho, alto, datos, zona=None):
    salida = io.BytesIO()
    c = canvas.Canvas(salida, pagesize=(ancho, alto))
    _dibujar_leyenda(c, ancho, _leyenda(datos), datos.firmas_anteriores * PASO_LEYENDA)
    if zona:
        _dibujar_timbre(c, zona, datos)
    c.showPage()
    c.save()
    return salida.getvalue()


def _caja(pagina):
    """Área en la que se dibuja la capa (la misma que usa `sellar`), en el espacio SIN rotar."""
    return pikepdf.Rectangle(pagina.trimbox if "/TrimBox" in pagina.obj else pagina.mediabox)


def _rotacion(pagina):
    """Giro con que se muestra la página (/Rotate, también heredado del árbol de páginas): 0, 90, 180 o 270."""
    obj = pagina.obj
    for _ in range(32):  # el árbol de páginas es poco profundo; se corta ante ciclos
        if obj is None:
            break
        if "/Rotate" in obj:
            try:
                giro = int(obj.Rotate) % 360
            except (TypeError, ValueError):
                return 0
            return giro if giro in (0, 90, 180, 270) else 0
        obj = obj.get("/Parent")
    return 0


def _vista(pagina):
    """
    S-163: tamaño de la página TAL COMO SE VE (con /Rotate 90 o 270, ancho y alto se
    intercambian). Las zonas del timbre y la leyenda se miden en este espacio, el mismo
    de la vista previa (pdfium dibuja la página girada).
    """
    caja = _caja(pagina)
    ancho, alto = float(caja.width), float(caja.height)
    if _rotacion(pagina) in (90, 270):
        ancho, alto = alto, ancho
    return SimpleNamespace(width=ancho, height=alto)


def _matriz_vista(pagina):
    """Matriz que lleva coordenadas de la página vista (origen abajo a la izquierda) al espacio sin rotar."""
    caja = _caja(pagina)
    x0, y0, ancho, alto = float(caja.lower_left[0]), float(caja.lower_left[1]), float(caja.width), float(caja.height)
    return {
        0: (1, 0, 0, 1, x0, y0),
        90: (0, 1, -1, 0, x0 + ancho, y0),
        180: (-1, 0, 0, -1, x0 + ancho, y0 + alto),
        270: (0, -1, 1, 0, x0, y0 + alto),
    }[_rotacion(pagina)]


def _superponer(pdf, pagina, capa):
    """Dibuja `capa` (hecha al tamaño de la página vista) sobre la página, respetando su giro."""
    if _rotacion(pagina) == 0:
        pagina.add_overlay(capa.pages[0], _caja(pagina))
        return
    forma = pdf.copy_foreign(capa.pages[0].as_form_xobject())
    nombre = pagina.add_resource(forma, pikepdf.Name.XObject, prefix="SddCapa")
    matriz = " ".join(f"{v:.4f}" for v in _matriz_vista(pagina))
    pagina.contents_add(pikepdf.Stream(pdf, b"q\n"), prepend=True)
    pagina.contents_add(pikepdf.Stream(pdf, f"Q\nq {matriz} cm {nombre} Do Q\n".encode()))


def _zona_valida(zona, pdf):
    """Valida página y límites de una zona (de la BD o elegida por el firmante) antes de dibujar."""
    try:
        pagina = int(zona["pagina"])
        x, y, ancho, alto = (float(zona[k]) for k in ("x", "y", "ancho", "alto"))
    except (TypeError, KeyError, ValueError):
        return None
    if not all(map(math.isfinite, (x, y, ancho, alto))) or not 0 <= pagina < len(pdf.pages):
        return None
    caja = _vista(pdf.pages[pagina])
    tolerancia = 0.5  # redondeos del navegador
    if ancho <= 0 or alto <= 0 or x < -tolerancia or y < -tolerancia             or x + ancho > caja.width + tolerancia or y + alto > caja.height + tolerancia:
        return None
    return {"pagina": pagina, "x": max(0.0, x), "y": max(0.0, y), "ancho": ancho, "alto": alto}


def _abrir(original):
    try:
        return pikepdf.open(io.BytesIO(original))
    except pikepdf.PasswordError as exc:
        raise ErrorPDF("El PDF está protegido con contraseña y no se puede sellar.") from exc
    except pikepdf.PdfError as exc:
        raise ErrorPDF("El PDF está dañado y no se puede sellar.") from exc


# ----------------------------------------------------------------- públicas --
def sellar(original: bytes, datos: DatosFirma) -> bytes:
    """Devuelve el PDF sellado: leyenda en cada página + timbre sobre la firma (si hay zona)."""
    pdf = _abrir(original)
    with pdf:
        if len(pdf.pages) == 0:
            raise ErrorPDF("El PDF no tiene páginas.")
        zona = _zona_valida(datos.zona_firma, pdf) if datos.zona_firma else None
        capas = {}
        for indice, pagina in enumerate(pdf.pages):
            vista = _vista(pagina)
            con_timbre = zona is not None and zona["pagina"] == indice
            clave = (round(vista.width, 2), round(vista.height, 2), con_timbre)
            if clave not in capas:
                capas[clave] = pikepdf.open(io.BytesIO(_capa(vista.width, vista.height, datos, zona if con_timbre else None)))
            _superponer(pdf, pagina, capas[clave])

        pdf.docinfo["/SDDCodigoVerificacion"] = datos.codigo_verificacion
        pdf.docinfo["/SDDSha256Original"] = datos.sha256_original
        salida = io.BytesIO()
        pdf.save(salida)
        for capa in capas.values():
            capa.close()
    return salida.getvalue()


def paginas(original: bytes) -> list[dict]:
    """Tamaño (en puntos) de cada página, para la vista previa del timbre."""
    pdf = _abrir(original)
    with pdf:
        return [{"ancho": _vista(p).width, "alto": _vista(p).height} for p in pdf.pages]


def zona_timbre(original: bytes, zona_version=None) -> dict:
    """
    Posición por defecto del timbre (recuadro de ANCHO_TIMBRE × ALTO_TIMBRE):
    - si la versión trae `zona_firma` válida (oficio de «Crear archivo»): centrado sobre el nombre;
    - si no: última página, abajo a la derecha, sobre la leyenda.
    """
    pdf = _abrir(original)
    with pdf:
        if len(pdf.pages) == 0:
            raise ErrorPDF("El PDF no tiene páginas.")
        zona = _zona_valida(zona_version, pdf) if zona_version else None
        if zona:
            ancho = min(ANCHO_TIMBRE, zona["ancho"])
            return {"pagina": zona["pagina"], "x": zona["x"] + (zona["ancho"] - ancho) / 2, "y": zona["y"],
                    "ancho": ancho, "alto": zona["alto"]}
        indice = len(pdf.pages) - 1
        caja = _vista(pdf.pages[indice])
        ancho, alto = min(ANCHO_TIMBRE, float(caja.width)), min(ALTO_TIMBRE, float(caja.height))
        x = max(0.0, float(caja.width) - MARGEN_DERECHO_TIMBRE - ancho)
        y = min(ALTURA_TIMBRE_POR_DEFECTO, max(0.0, float(caja.height) - alto))
        return {"pagina": indice, "x": x, "y": y, "ancho": ancho, "alto": alto}


def franja_leyendas(total_firmas: int) -> float:
    """Alto que ocupan al pie las leyendas de `total_firmas` firmas apiladas (S-156)."""
    return total_firmas * PASO_LEYENDA + 6


def zona_timbre_previo(original: bytes, indice: int, total: int | None = None) -> dict:
    """
    Posición por defecto del timbre de un firmante previo (S-156): última página,
    abajo desde la izquierda, dos por fila, SIEMPRE sobre la franja que ocuparán
    las leyendas de todas las firmas (`total`), para que ninguna leyenda tape un
    timbre. No usa la zona del oficio: esa queda para el Firmante FEA.
    """
    pdf = _abrir(original)
    with pdf:
        if len(pdf.pages) == 0:
            raise ErrorPDF("El PDF no tiene páginas.")
        pagina = len(pdf.pages) - 1
        caja = _vista(pdf.pages[pagina])
        ancho_pag, alto_pag = float(caja.width), float(caja.height)
        ancho, alto = min(ANCHO_TIMBRE, ancho_pag), min(ALTO_TIMBRE, alto_pag)
        columna, fila = indice % 2, indice // 2
        x = MARGEN_IZQUIERDO_TIMBRE + columna * (ancho + SEPARACION_TIMBRES)
        if x + ancho > ancho_pag:
            x = max(0.0, ancho_pag - ancho)
        franja = franja_leyendas(max(total or 0, indice + 1))
        y = max(ALTURA_TIMBRE_POR_DEFECTO, franja) + fila * (alto + SEPARACION_TIMBRES)
        y = min(y, max(0.0, alto_pag - alto))
        return {"pagina": pagina, "x": x, "y": y, "ancho": ancho, "alto": alto}


def zona_elegida(original: bytes, pagina, x, y) -> dict:
    """Zona del timbre movido por el firmante (esquina inferior izquierda, en puntos). Error si no cabe."""
    pdf = _abrir(original)
    with pdf:
        try:
            caja = _vista(pdf.pages[int(pagina)]) if 0 <= int(pagina) < len(pdf.pages) else None
        except (TypeError, ValueError):
            caja = None
        if caja is None:
            raise ErrorPDF("La página elegida para el timbre no existe.")
        zona = {"pagina": int(pagina), "x": x, "y": y,
                "ancho": min(ANCHO_TIMBRE, float(caja.width)), "alto": min(ALTO_TIMBRE, float(caja.height))}
        valida = _zona_valida(zona, pdf)
        if valida is None:
            raise ErrorPDF("El timbre queda fuera de la página. Muévelo dentro de la hoja.")
        return valida


def imagen_pagina(original: bytes, indice: int, ancho_px: int = 900) -> bytes:
    """PNG de una página, para ubicar el timbre en la vista previa."""
    import pypdfium2 as pdfium  # solo se carga al pedir una vista previa

    try:
        documento = pdfium.PdfDocument(original)
    except pdfium.PdfiumError as exc:
        raise ErrorPDF("No se pudo abrir el PDF para la vista previa.") from exc
    try:
        if not 0 <= indice < len(documento):
            raise ErrorPDF("La página no existe.")
        pagina = documento[indice]
        escala = ancho_px / pagina.get_width()
        imagen = pagina.render(scale=escala).to_pil()
        salida = io.BytesIO()
        imagen.save(salida, format="PNG", optimize=True)
        return salida.getvalue()
    finally:
        documento.close()


def comprobante(datos: DatosFirma) -> bytes:
    """Comprobante descargable de la firma (HU-28)."""
    return _pagina_evidencia("Comprobante de firma electrónica", datos, True)


# ------------------------------------------------------- FEA manual (S-152) --
def _texto(valor):
    try:
        return str(valor) if valor is not None else ""
    except Exception:  # noqa: BLE001 - un texto ilegible no impide reconocer la firma
        return ""


def firmas_digitales(contenido: bytes) -> list[dict]:
    """
    Firmas digitales incrustadas en el PDF (campos /Sig con valor y /ByteRange).
    Solo reconoce que existan: NO valida la criptografía ni el certificado
    (eso requiere pyHanko, ver docs/fea.md). Devuelve nombre, fecha y formato
    declarados en cada firma.
    """
    try:
        documento = pikepdf.open(io.BytesIO(contenido))
    except pikepdf.PasswordError as exc:
        raise ErrorPDF("El PDF está protegido con contraseña.") from exc
    except pikepdf.PdfError as exc:
        raise ErrorPDF("El PDF está dañado o no es un PDF válido.") from exc
    encontradas, vistos = [], set()
    with documento:
        for objeto in documento.objects:
            if not isinstance(objeto, pikepdf.Dictionary):
                continue
            valor = objeto.get("/V") if objeto.get("/FT") == pikepdf.Name.Sig else None
            firma = valor if isinstance(valor, pikepdf.Dictionary) else (
                objeto if objeto.get("/Type") == pikepdf.Name.Sig else None
            )
            if firma is None or "/ByteRange" not in firma or "/Contents" not in firma:
                continue
            clave = firma.objgen if firma.is_indirect else id(firma)
            if clave in vistos:
                continue
            vistos.add(clave)
            encontradas.append({
                "nombre": _texto(firma.get("/Name")),
                "fecha": _texto(firma.get("/M")),
                "formato": _texto(firma.get("/SubFilter")).lstrip("/"),
            })
    return encontradas
