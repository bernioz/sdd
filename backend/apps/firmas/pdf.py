"""
PDF sellado y comprobante de la FES (HU-27, HU-28).

- Sello visible en el pie de cada página del original.
- Página de firma al final, con la evidencia (sin QR por ahora: S-111).
- Comprobante: PDF aparte con la evidencia completa, incluido el hash del sellado.

El contenido de las páginas originales no se modifica: el sello se agrega como
una capa encima (pikepdf), y la página de firma se anexa al final.
"""

import io
from dataclasses import dataclass
from datetime import datetime

import pikepdf
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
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

    @property
    def fecha_texto(self):
        local = timezone.localtime(self.fecha)
        return local.strftime("%d/%m/%Y %H:%M:%S") + f" ({timezone.get_current_timezone_name()}, UTC{local:%z})"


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
        ("Tipo de firma", "Firma electrónica simple (FES)" if datos.tipo_firma == "FES" else datos.tipo_firma),
        ("Firmante", f"{datos.firmante_nombre} <{datos.firmante_correo}>"),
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


def _capa_sello(ancho, alto, texto):
    salida = io.BytesIO()
    c = canvas.Canvas(salida, pagesize=(ancho, alto))
    tamano = 7 if ancho >= 400 else 5
    c.setFont("Helvetica", tamano)
    lineas = _partir(texto, ancho - 20, c, "Helvetica", tamano)
    alto_caja = 6 + len(lineas) * (tamano + 2)
    c.setFillColor(colors.Color(1, 1, 1, alpha=0.85))
    c.setStrokeColor(colors.HexColor("#1f3a5f"))
    c.rect(8, 6, ancho - 16, alto_caja, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1f3a5f"))
    for i, linea in enumerate(reversed(lineas)):
        c.drawString(12, 10 + i * (tamano + 2), linea)
    c.showPage()
    c.save()
    return salida.getvalue()


# ----------------------------------------------------------------- públicas --
def sellar(original: bytes, datos: DatosFirma) -> bytes:
    """Devuelve el PDF sellado: sello en cada página + página de firma."""
    try:
        pdf = pikepdf.open(io.BytesIO(original))
    except pikepdf.PasswordError as exc:
        raise ErrorPDF("El PDF está protegido con contraseña y no se puede sellar.") from exc
    except pikepdf.PdfError as exc:
        raise ErrorPDF("El PDF está dañado y no se puede sellar.") from exc

    with pdf:
        if len(pdf.pages) == 0:
            raise ErrorPDF("El PDF no tiene páginas.")
        texto = (
            f"Firmado electrónicamente (FES) por {datos.firmante_nombre} el {datos.fecha_texto}. "
            f"Código de verificación: {datos.codigo_verificacion}. Ver página de firma al final."
        )
        capas = {}
        for pagina in pdf.pages:
            caja = pikepdf.Rectangle(pagina.trimbox if "/TrimBox" in pagina.obj else pagina.mediabox)
            clave = (round(caja.width, 2), round(caja.height, 2))
            if clave not in capas:
                capas[clave] = pikepdf.open(io.BytesIO(_capa_sello(caja.width, caja.height, texto)))
            pagina.add_overlay(capas[clave].pages[0], caja)

        firma = pikepdf.open(io.BytesIO(_pagina_evidencia("Página de firma electrónica", datos, False)))
        pdf.pages.extend(firma.pages)
        pdf.docinfo["/SDDCodigoVerificacion"] = datos.codigo_verificacion
        pdf.docinfo["/SDDSha256Original"] = datos.sha256_original
        salida = io.BytesIO()
        pdf.save(salida)
        for capa in capas.values():
            capa.close()
        firma.close()
    return salida.getvalue()


def comprobante(datos: DatosFirma) -> bytes:
    """Comprobante descargable de la firma (HU-28)."""
    return _pagina_evidencia("Comprobante de firma electrónica", datos, True)
