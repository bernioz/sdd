"""
Genera el PDF de un oficio o memorándum (formato oficio, 216 × 330 mm) a partir
de un borrador, y le agrega los anexos PDF al final.

Todo el texto del usuario se ESCAPA antes de pasarlo a reportlab (que interpreta
un mini-HTML en Paragraph); el formato (negrita, cursiva, subrayado) sale solo
de las marcas validadas en contenido.py.
"""

import io
from contextlib import ExitStack
from pathlib import Path
from xml.sax.saxutils import escape

import pikepdf
from django.utils import formats
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable, Image, KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from apps.core.errores import ErrorNegocio

from .models import Formato

PAGINA = (216 * mm, 330 * mm)
# Medidas tomadas de «Modelo de Oficio.docx»: márgenes laterales de 30 mm y el bloque
# «OFICIO N° / MAT.» (y la fecha) comenzando a 92,5 mm del margen izquierdo, alineado a la izquierda.
MARGEN_X = 30 * mm
ANCHO_UTIL = PAGINA[0] - 2 * MARGEN_X
SANGRIA_REFERENCIA = 92.5 * mm
LOGO = Path(__file__).resolve().parent / "recursos" / "logo-oficio.png"
AZUL = colors.HexColor("#00556b")

_BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=10.5, leading=15)
ESTILOS = {
    "cuerpo": ParagraphStyle("cuerpo", parent=_BASE, alignment=TA_JUSTIFY, spaceAfter=7),
    "parrafo": ParagraphStyle("parrafo", parent=_BASE, alignment=TA_JUSTIFY, spaceAfter=7, firstLineIndent=12.7 * mm),
    "referencia": ParagraphStyle("referencia", parent=_BASE, fontName="Helvetica-Bold", alignment=TA_LEFT, leading=14,
                                 leftIndent=SANGRIA_REFERENCIA),
    "fecha": ParagraphStyle("fecha", parent=_BASE, fontName="Helvetica-Bold", alignment=TA_LEFT,
                            leftIndent=SANGRIA_REFERENCIA, spaceBefore=10, spaceAfter=14),
    "etiqueta": ParagraphStyle("etiqueta", parent=_BASE, fontName="Helvetica-Bold"),
    "parte": ParagraphStyle("parte", parent=_BASE, leading=14),
    "firma": ParagraphStyle("firma", parent=_BASE, fontName="Helvetica-Bold", alignment=TA_CENTER, leading=14),
    "distribucion": ParagraphStyle("distribucion", parent=_BASE, fontSize=8, leading=10.5),
    "celda": ParagraphStyle("celda", parent=_BASE, fontSize=9.5, leading=12.5, alignment=TA_LEFT),
    "celda_titulo": ParagraphStyle("celda_titulo", parent=_BASE, fontName="Helvetica-Bold", fontSize=9.5, leading=12.5),
}
ETIQUETAS_MARCA = {"bold": "b", "italic": "i", "underline": "u"}
ALTO_ZONA_FIRMA = 27 * mm  # espacio en blanco sobre el nombre del firmante, donde va el timbre FES


class ZonaFirma(Flowable):
    """
    Espacio vacío sobre el bloque de firma. Al dibujarse anota su posición real
    (página y coordenadas) para que, al firmar, el timbre caiga justo ahí.
    """

    def __init__(self, ancho, alto, destino):
        super().__init__()
        self.width, self.height, self.destino = ancho, alto, destino

    def wrap(self, *_):
        return self.width, self.height

    def draw(self):
        x, y = self.canv.absolutePosition(0, 0)
        self.destino.clear()
        self.destino.update(pagina=self.canv.getPageNumber() - 1, x=round(x, 2), y=round(y, 2),
                            ancho=round(self.width, 2), alto=round(self.height, 2))


def _txt(valor):
    return escape(valor or "")


def _lineas(valor):
    return [linea.strip() for linea in (valor or "").splitlines() if linea.strip()]


# ------------------------------------------------------------------- cuerpo --
def _inline(nodos):
    partes = []
    for nodo in nodos:
        if nodo["type"] == "hardBreak":
            partes.append("<br/>")
            continue
        texto = _txt(nodo["text"])
        for marca in nodo.get("marks", []):
            etiqueta = ETIQUETAS_MARCA[marca["type"]]
            texto = f"<{etiqueta}>{texto}</{etiqueta}>"
        partes.append(texto)
    return "".join(partes)


def _parrafo(nodo, estilo):
    contenido = _inline(nodo.get("content", []))
    return Paragraph(contenido, estilo) if contenido else Spacer(1, estilo.leading * 0.6)


def _bloques(nodos, estilo, ancho):
    salida = []
    for nodo in nodos:
        tipo = nodo["type"]
        if tipo == "paragraph":
            salida.append(_parrafo(nodo, estilo))
        elif tipo in ("bulletList", "orderedList"):
            salida.append(_lista(nodo, ESTILOS["cuerpo"] if estilo is ESTILOS["parrafo"] else estilo, ancho))
        elif tipo == "table":
            salida += [Spacer(1, 2 * mm), _cuadro(nodo, ancho), Spacer(1, 4 * mm)]
    return salida


def _lista(nodo, estilo, ancho):
    items = [ListItem(_bloques(item["content"], estilo, ancho - 18) or [Spacer(1, 1)]) for item in nodo["content"]]
    if nodo["type"] == "orderedList":
        return ListFlowable(items, bulletType="1", start=nodo.get("attrs", {}).get("start", 1), bulletFormat="%s.",
                            bulletFontName="Helvetica", bulletFontSize=estilo.fontSize, leftIndent=18)
    return ListFlowable(items, bulletType="bullet", start="•", bulletFontSize=estilo.fontSize, leftIndent=18)


def _cuadro(nodo, ancho):
    columnas = max(len(fila["content"]) for fila in nodo["content"])
    ancho_col = ancho / columnas
    datos, estilo_tabla = [], [
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#7f98a1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for r, fila in enumerate(nodo["content"]):
        celdas = []
        for c, celda in enumerate(fila["content"]):
            es_titulo = celda["type"] == "tableHeader"
            estilo = ESTILOS["celda_titulo" if es_titulo else "celda"]
            celdas.append(_bloques(celda["content"], estilo, ancho_col - 10) or "")
            if es_titulo:
                estilo_tabla.append(("BACKGROUND", (c, r), (c, r), colors.HexColor("#e6f6fa")))
        celdas += [""] * (columnas - len(celdas))
        datos.append(celdas)
    tabla = Table(datos, colWidths=[ancho_col] * columnas, repeatRows=1 if any(
        c["type"] == "tableHeader" for c in nodo["content"][0]["content"]) else 0, hAlign="LEFT")
    tabla.setStyle(TableStyle(estilo_tabla))
    return tabla


# ---------------------------------------------------------------- documento --
def _fecha_larga(fecha):
    if not fecha:
        return ""
    return formats.date_format(fecha, "j \\d\\e F \\d\\e Y")


def _partes(borrador):
    # Como en el modelo, todo el bloque A:/DE: va en negrita.
    def celda(lineas):
        return Paragraph("<br/>".join(f"<b>{_txt(l)}</b>" for l in lineas) or "&nbsp;", ESTILOS["parte"])

    filas = [
        [Paragraph("A:", ESTILOS["etiqueta"]), celda(
            ([borrador.destinatario] if borrador.destinatario else []) + _lineas(borrador.destinatario_cargo))],
        [Paragraph("DE:", ESTILOS["etiqueta"]), celda(
            [x for x in (borrador.remitente_nombre, borrador.remitente_cargo, borrador.remitente_organizacion) if x])],
    ]
    tabla = Table(filas, colWidths=[16 * mm, ANCHO_UTIL - 16 * mm], hAlign="LEFT")
    tabla.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return tabla


def generar_pdf_principal(borrador, zona_firma=None):
    """Si se pasa `zona_firma` (dict), se llena con la posición del espacio del timbre."""
    salida = io.BytesIO()
    nombre_doc = "MEMORANDUM" if borrador.formato == Formato.MEMORANDUM else "OFICIO"
    anio = (borrador.fecha.year if borrador.fecha else None) or ""
    documento = SimpleDocTemplate(
        salida, pagesize=PAGINA, leftMargin=MARGEN_X, rightMargin=MARGEN_X, topMargin=14 * mm, bottomMargin=20 * mm,
        title=borrador.titulo or nombre_doc.title(), author=borrador.remitente_nombre or "",
        subject=borrador.materia or "", creator="SDD · Corporación Municipal de San Miguel",
    )
    historia = []
    if LOGO.exists():
        historia.append(Image(str(LOGO), width=24 * mm, height=24 * mm * 645 / 475, hAlign="LEFT"))
        historia.append(Spacer(1, 4 * mm))
    historia += [
        # La numeración no está definida todavía (supuesto S-136): se deja «S/N».
        Paragraph(f"{nombre_doc} N° S/N{f' / {anio}' if anio else ''}", ESTILOS["referencia"]),
        Paragraph(f"MAT.: {_txt(borrador.materia) or '—'}", ESTILOS["referencia"]),
        Paragraph(f"San Miguel, {_fecha_larga(borrador.fecha)}" if borrador.fecha else "San Miguel", ESTILOS["fecha"]),
        _partes(borrador),
        Spacer(1, 5 * mm),
    ]
    # Párrafos de primer nivel con sangría de primera línea (12,7 mm, como el modelo);
    # dentro de listas y cuadros, sin sangría.
    historia += _bloques(borrador.cuerpo.get("content", []), ESTILOS["parrafo"], ANCHO_UTIL)
    firma = [ZonaFirma(ANCHO_UTIL, ALTO_ZONA_FIRMA, zona_firma if zona_firma is not None else {})] + [
        Paragraph(_txt(x), ESTILOS["firma"])
        for x in (borrador.remitente_nombre, borrador.remitente_cargo, borrador.remitente_organizacion) if x
    ]
    historia.append(KeepTogether(firma))
    distribucion = _lineas(borrador.distribucion)
    if distribucion:
        historia.append(Spacer(1, 12 * mm))
        historia.append(Paragraph("<b>DISTRIBUCIÓN:</b><br/>" + "<br/>".join(_txt(l) for l in distribucion),
                                  ESTILOS["distribucion"]))

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(AZUL)
        canvas.setLineWidth(0.6)
        canvas.line(MARGEN_X, 14 * mm, PAGINA[0] - MARGEN_X, 14 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#4d6670"))
        canvas.drawString(MARGEN_X, 10 * mm, "Corporación Municipal de San Miguel")
        canvas.drawRightString(PAGINA[0] - MARGEN_X, 10 * mm, f"Página {doc.page}")
        canvas.restoreState()

    documento.build(historia, onFirstPage=pie, onLaterPages=pie)
    return salida.getvalue()


def generar_pdf(borrador, zona_firma=None):
    """PDF final: documento principal + anexos (en orden). Devuelve bytes."""
    principal = generar_pdf_principal(borrador, zona_firma)
    anexos = list(borrador.anexos.all())
    if not anexos:
        return principal
    # pikepdf exige que los PDF de origen sigan abiertos hasta guardar el resultado.
    with ExitStack() as pila:
        pdf = pila.enter_context(pikepdf.open(io.BytesIO(principal)))
        for anexo in anexos:
            try:
                with anexo.archivo.open("rb") as f:
                    datos = f.read()
                extra = pila.enter_context(pikepdf.open(io.BytesIO(datos)))
                pdf.pages.extend(extra.pages)
            except pikepdf.PdfError as exc:
                raise ErrorNegocio(
                    f"No se pudo incorporar el anexo «{anexo.nombre_original}» (¿está protegido con contraseña o dañado?).",
                    codigo="anexo_invalido",
                ) from exc
        salida = io.BytesIO()
        pdf.save(salida)
    return salida.getvalue()
