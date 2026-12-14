"""
PDF sellado y comprobante de la FES (HU-27, HU-28).

- Leyenda de firma en el pie de CADA página (una línea, sin tapar el pie del oficio).
- Timbre de firma sobre el nombre del firmante, solo si la versión trae `zona_firma`
  (PDFs generados con «Crear archivo»; en un PDF subido no se sabe dónde va la firma).
- Sin página de firma al final (decisión del usuario, 14/12/2026): la evidencia
  completa va en el comprobante, un PDF aparte.

El contenido de las páginas originales no se modifica: leyenda y timbre se agregan
como una capa encima (pikepdf).
"""

import io
from dataclasses import dataclass
from datetime import datetime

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


def _dibujar_leyenda(c, ancho, texto):
    """Franja al borde inferior, por debajo del pie del oficio (que está a 10-14 mm)."""
    tamano = 6.5 if ancho >= 400 else 5
    lineas = simpleSplit(texto, "Helvetica", tamano, ancho - 24)
    alto = 4 + len(lineas) * (tamano + 1.5)
    c.setFillColor(colors.Color(1, 1, 1, alpha=0.9))
    c.rect(0, 0, ancho, alto + 4, fill=1, stroke=0)
    c.setFillColor(CELESTE_SELLO)
    c.setFont("Helvetica", tamano)
    for i, linea in enumerate(reversed(lineas)):
        c.drawCentredString(ancho / 2, 5 + i * (tamano + 1.5), linea)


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
    _dibujar_leyenda(c, ancho, _leyenda(datos))
    if zona:
        _dibujar_timbre(c, zona, datos)
    c.showPage()
    c.save()
    return salida.getvalue()


def _zona_valida(zona, pdf):
    """La zona viene de la BD (la anota el generador del oficio); igual se valida antes de dibujar."""
    try:
        pagina = int(zona["pagina"])
        x, y, ancho, alto = (float(zona[k]) for k in ("x", "y", "ancho", "alto"))
    except (TypeError, KeyError, ValueError):
        return None
    if not 0 <= pagina < len(pdf.pages):
        return None
    caja = pikepdf.Rectangle(pdf.pages[pagina].mediabox)
    if ancho <= 0 or alto <= 0 or x < 0 or y < 0 or x + ancho > caja.width or y + alto > caja.height:
        return None
    return {"pagina": pagina, "x": x, "y": y, "ancho": ancho, "alto": alto}


# ----------------------------------------------------------------- públicas --
def sellar(original: bytes, datos: DatosFirma) -> bytes:
    """Devuelve el PDF sellado: leyenda en cada página + timbre sobre la firma (si hay zona)."""
    try:
        pdf = pikepdf.open(io.BytesIO(original))
    except pikepdf.PasswordError as exc:
        raise ErrorPDF("El PDF está protegido con contraseña y no se puede sellar.") from exc
    except pikepdf.PdfError as exc:
        raise ErrorPDF("El PDF está dañado y no se puede sellar.") from exc

    with pdf:
        if len(pdf.pages) == 0:
            raise ErrorPDF("El PDF no tiene páginas.")
        zona = _zona_valida(datos.zona_firma, pdf) if datos.zona_firma else None
        capas = {}
        for indice, pagina in enumerate(pdf.pages):
            caja = pikepdf.Rectangle(pagina.trimbox if "/TrimBox" in pagina.obj else pagina.mediabox)
            con_timbre = zona is not None and zona["pagina"] == indice
            clave = (round(caja.width, 2), round(caja.height, 2), con_timbre)
            if clave not in capas:
                capas[clave] = pikepdf.open(io.BytesIO(_capa(caja.width, caja.height, datos, zona if con_timbre else None)))
            pagina.add_overlay(capas[clave].pages[0], caja)

        pdf.docinfo["/SDDCodigoVerificacion"] = datos.codigo_verificacion
        pdf.docinfo["/SDDSha256Original"] = datos.sha256_original
        salida = io.BytesIO()
        pdf.save(salida)
        for capa in capas.values():
            capa.close()
    return salida.getvalue()


def comprobante(datos: DatosFirma) -> bytes:
    """Comprobante descargable de la firma (HU-28)."""
    return _pagina_evidencia("Comprobante de firma electrónica", datos, True)
