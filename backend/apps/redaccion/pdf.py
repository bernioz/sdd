"""
Genera el PDF de «Crear archivo» (hoja oficio, 216 × 330 mm) a partir de un
borrador, y le agrega los anexos PDF al final. El diseño lo decide la
plantilla de la categoría (S-159): Oficio, Memorándum, Contrato (cabecera
institucional en cada página), Resolución (S-160: VISTOS, CONSIDERANDO y
RESUELVO numerados) o Sin formato (título, cuerpo y firma).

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
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable, Image, KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from apps.core.errores import ErrorNegocio

from apps.flujos.models import Plantilla

# S-164: fuente incrustada Carlito (libre, OFL; mismas medidas que Calibri, la de la vista
# previa). Cubre latín extendido, griego y cirílico; Helvetica solo cubría Latin-1.
FUENTES = Path(__file__).resolve().parent / "recursos" / "fuentes"
FUENTE, FUENTE_NEGRITA = "Carlito", "Carlito-Bold"
for _nombre, _archivo in (("Carlito", "Regular"), ("Carlito-Bold", "Bold"), ("Carlito-Italic", "Italic"),
                          ("Carlito-BoldItalic", "BoldItalic")):
    pdfmetrics.registerFont(TTFont(_nombre, str(FUENTES / f"Carlito-{_archivo}.ttf")))
registerFontFamily("Carlito", normal="Carlito", bold="Carlito-Bold", italic="Carlito-Italic",
                   boldItalic="Carlito-BoldItalic")

PAGINA = (216 * mm, 330 * mm)
# Medidas tomadas de «Modelo de Oficio.docx»: márgenes laterales de 30 mm y el bloque
# «OFICIO N° / MAT.» (y la fecha) comenzando a 92,5 mm del margen izquierdo, alineado a la izquierda.
MARGEN_X = 30 * mm
ANCHO_UTIL = PAGINA[0] - 2 * MARGEN_X
SANGRIA_REFERENCIA = 92.5 * mm
LOGO = Path(__file__).resolve().parent / "recursos" / "logo-oficio.png"
CABECERA_CONTRATO = Path(__file__).resolve().parent / "recursos" / "cabecera-contrato.png"
CABECERA_PROPORCION = 152 / 990  # alto / ancho de la imagen
CON_REFERENCIA = (Plantilla.OFICIO, Plantilla.MEMORANDUM)  # llevan N°, MAT., A: y DE:
CON_MATERIA = (*CON_REFERENCIA, Plantilla.RESOLUCION)
CON_DISTRIBUCION = CON_MATERIA
# S-160: medidas del modelo de resolución (hoja oficio, márgenes 30 mm, logo arriba a la izquierda
# en cada página y el bloque materia / N° / fecha a 87,5 mm del margen izquierdo).
LOGO_RESOLUCION = Path(__file__).resolve().parent / "recursos" / "logo-resolucion.png"
LOGO_RESOLUCION_TAMANO = (39 * mm, 39 * mm * 160 / 294)
SANGRIA_RESOLUCION = 87.5 * mm
AZUL = colors.HexColor("#00556b")

_BASE = ParagraphStyle("base", fontName=FUENTE, fontSize=10.5, leading=15)
ESTILOS = {
    "cuerpo": ParagraphStyle("cuerpo", parent=_BASE, alignment=TA_JUSTIFY, spaceAfter=7),
    "parrafo": ParagraphStyle("parrafo", parent=_BASE, alignment=TA_JUSTIFY, spaceAfter=7, firstLineIndent=12.7 * mm),
    "referencia": ParagraphStyle("referencia", parent=_BASE, fontName=FUENTE_NEGRITA, alignment=TA_LEFT, leading=14,
                                 leftIndent=SANGRIA_REFERENCIA),
    "fecha": ParagraphStyle("fecha", parent=_BASE, fontName=FUENTE_NEGRITA, alignment=TA_LEFT,
                            leftIndent=SANGRIA_REFERENCIA, spaceBefore=10, spaceAfter=14),
    "etiqueta": ParagraphStyle("etiqueta", parent=_BASE, fontName=FUENTE_NEGRITA),
    "parte": ParagraphStyle("parte", parent=_BASE, leading=14),
    "titulo": ParagraphStyle("titulo", parent=_BASE, fontName=FUENTE_NEGRITA, fontSize=12, leading=16,
                             alignment=TA_CENTER, spaceAfter=4),
    "bloque_resolucion": ParagraphStyle("bloque_resolucion", parent=_BASE, fontName=FUENTE_NEGRITA, fontSize=10,
                                        leading=15, alignment=TA_LEFT, leftIndent=SANGRIA_RESOLUCION),
    "seccion": ParagraphStyle("seccion", parent=_BASE, fontName=FUENTE_NEGRITA, fontSize=10, alignment=TA_CENTER,
                              spaceBefore=10, spaceAfter=10),
    "numerado": ParagraphStyle("numerado", parent=_BASE, fontSize=10, leading=14.5, alignment=TA_JUSTIFY,
                               spaceAfter=10),
    "cierre": ParagraphStyle("cierre", parent=_BASE, fontName=FUENTE_NEGRITA, fontSize=10, alignment=TA_CENTER,
                             spaceBefore=14),
    "distribucion_resolucion": ParagraphStyle("distribucion_resolucion", parent=_BASE, fontSize=7, leading=9.5),
    "lugar_fecha": ParagraphStyle("lugar_fecha", parent=_BASE, alignment=TA_LEFT, spaceBefore=6, spaceAfter=12),
    "firma": ParagraphStyle("firma", parent=_BASE, fontName=FUENTE_NEGRITA, alignment=TA_CENTER, leading=14),
    "distribucion": ParagraphStyle("distribucion", parent=_BASE, fontSize=8, leading=10.5),
    "celda": ParagraphStyle("celda", parent=_BASE, fontSize=9.5, leading=12.5, alignment=TA_LEFT),
    "celda_titulo": ParagraphStyle("celda_titulo", parent=_BASE, fontName=FUENTE_NEGRITA, fontSize=9.5, leading=12.5),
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
                            bulletFontName=FUENTE, bulletFontSize=estilo.fontSize, leftIndent=18)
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


def _numerados(nodos, ancho):
    """S-160: cada párrafo de primer nivel de una sección de la resolución lleva su número (1., 2., ...).
    S-163: los marcados «sin número» son párrafos de continuación: van sin número y no lo consumen."""
    salida, numero = [], 0
    for nodo in nodos:
        contenido = _inline(nodo.get("content", [])) if nodo["type"] == "paragraph" else ""
        if contenido and (nodo.get("attrs") or {}).get("sinNumero"):
            salida.append(Paragraph(contenido, ESTILOS["numerado"]))
        elif contenido:
            numero += 1
            salida.append(Paragraph(f"<b>{numero}.</b>&nbsp;&nbsp;&nbsp;{contenido}", ESTILOS["numerado"]))
        elif nodo["type"] != "paragraph":
            salida += _bloques([nodo], ESTILOS["numerado"], ancho)
    return salida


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


def plantilla_de(borrador):
    """S-159: el diseño lo da la categoría; sin categoría, sin formato."""
    categoria = borrador.categoria
    return categoria.plantilla if categoria is not None else Plantilla.SIN_FORMATO


def _encabezado_oficio(borrador, plantilla):
    nombre_doc = "MEMORANDUM" if plantilla == Plantilla.MEMORANDUM else "OFICIO"
    anio = (borrador.fecha.year if borrador.fecha else None) or ""
    historia = []
    if LOGO.exists():
        historia.append(Image(str(LOGO), width=24 * mm, height=24 * mm * 645 / 475, hAlign="LEFT"))
        historia.append(Spacer(1, 4 * mm))
    return historia + [
        # La numeración no está definida todavía (supuesto S-136): se deja «S/N».
        Paragraph(f"{nombre_doc} N° S/N{f' / {anio}' if anio else ''}", ESTILOS["referencia"]),
        Paragraph(f"MAT.: {_txt(borrador.materia) or '—'}", ESTILOS["referencia"]),
        Paragraph(f"San Miguel, {_fecha_larga(borrador.fecha)}" if borrador.fecha else "San Miguel", ESTILOS["fecha"]),
        _partes(borrador),
        Spacer(1, 5 * mm),
    ]


def _encabezado_resolucion(borrador):
    anio = (borrador.fecha.year if borrador.fecha else None) or ""
    estilo = ESTILOS["bloque_resolucion"]
    return [
        Paragraph(_txt((borrador.materia or "").upper()) or "&nbsp;", estilo),
        Spacer(1, 5 * mm),
        # La numeración no está definida todavía (supuesto S-136): se deja «S/N».
        Paragraph(f"RESOLUCIÓN N° S/N{f' / {anio}' if anio else ''}", estilo),
        Spacer(1, 5 * mm),
        Paragraph(f"San Miguel, {_fecha_larga(borrador.fecha)}" if borrador.fecha else "San Miguel", estilo),
        Spacer(1, 6 * mm),
    ]


def _secciones_resolucion(borrador):
    from .contenido import tiene_contenido

    historia = []
    for titulo, contenido in (("VISTOS:", borrador.vistos), ("CONSIDERANDO:", borrador.considerando),
                              ("RESUELVO:", borrador.cuerpo)):
        if titulo != "RESUELVO:" and not tiene_contenido(contenido or {}):
            continue  # CONSIDERANDO es opcional
        historia.append(Paragraph(titulo, ESTILOS["seccion"]))
        historia += _numerados((contenido or {}).get("content", []), ANCHO_UTIL)
    historia.append(Paragraph("ANÓTESE, COMUNÍQUESE Y ARCHÍVESE.", ESTILOS["cierre"]))
    return historia


def _encabezado_simple(borrador):
    """Contrato y sin formato: título centrado y, si hay fecha, lugar y fecha."""
    historia = [Paragraph(_txt(borrador.titulo.upper()) or "&nbsp;", ESTILOS["titulo"])]
    if borrador.fecha:
        historia.append(Paragraph(f"San Miguel, {_fecha_larga(borrador.fecha)}", ESTILOS["lugar_fecha"]))
    else:
        historia.append(Spacer(1, 6 * mm))
    return historia


def generar_pdf_principal(borrador, zona_firma=None):
    """Si se pasa `zona_firma` (dict), se llena con la posición del espacio del timbre."""
    salida = io.BytesIO()
    plantilla = plantilla_de(borrador)
    con_cabecera = plantilla == Plantilla.CONTRATO and CABECERA_CONTRATO.exists()
    alto_cabecera = PAGINA[0] * CABECERA_PROPORCION
    con_logo_resolucion = plantilla == Plantilla.RESOLUCION and LOGO_RESOLUCION.exists()
    if con_logo_resolucion:
        margen_superior = 12.5 * mm + LOGO_RESOLUCION_TAMANO[1] + 6 * mm
    elif con_cabecera:
        margen_superior = alto_cabecera + 4 * mm
    else:
        margen_superior = 14 * mm
    documento = SimpleDocTemplate(
        salida, pagesize=PAGINA, leftMargin=MARGEN_X, rightMargin=MARGEN_X,
        topMargin=margen_superior, bottomMargin=20 * mm,
        title=borrador.titulo or Plantilla(plantilla).label, author=borrador.remitente_nombre or "",
        subject=borrador.materia or "", creator="SDD · Corporación Municipal de San Miguel",
    )
    if plantilla in CON_REFERENCIA:
        historia = _encabezado_oficio(borrador, plantilla)
    elif plantilla == Plantilla.RESOLUCION:
        historia = _encabezado_resolucion(borrador) + _secciones_resolucion(borrador)
    else:
        historia = _encabezado_simple(borrador)
    # Párrafos de primer nivel con sangría de primera línea (12,7 mm, como el modelo);
    # dentro de listas y cuadros, sin sangría.
    if plantilla != Plantilla.RESOLUCION:  # en la resolución, el cuerpo es el RESUELVO (ya agregado)
        historia += _bloques(borrador.cuerpo.get("content", []), ESTILOS["parrafo"], ANCHO_UTIL)
    firma = [ZonaFirma(ANCHO_UTIL, ALTO_ZONA_FIRMA, zona_firma if zona_firma is not None else {})] + [
        Paragraph(_txt(x), ESTILOS["firma"])
        for x in (borrador.remitente_nombre, borrador.remitente_cargo, borrador.remitente_organizacion) if x
    ]
    historia.append(KeepTogether(firma))
    distribucion = _lineas(borrador.distribucion) if plantilla in CON_DISTRIBUCION else []
    if distribucion and plantilla == Plantilla.RESOLUCION:
        historia.append(Spacer(1, 10 * mm))
        historia.append(Paragraph("<u>Distribución:</u><br/>" + "<br/>".join(f"- {_txt(l)}" for l in distribucion),
                                  ESTILOS["distribucion_resolucion"]))
    elif distribucion:
        historia.append(Spacer(1, 12 * mm))
        historia.append(Paragraph("<b>DISTRIBUCIÓN:</b><br/>" + "<br/>".join(_txt(l) for l in distribucion),
                                  ESTILOS["distribucion"]))

    def pie(canvas, doc):
        canvas.saveState()
        if con_cabecera:  # S-159: la cabecera institucional del contrato va en todas las páginas
            canvas.drawImage(str(CABECERA_CONTRATO), 0, PAGINA[1] - alto_cabecera, width=PAGINA[0],
                             height=alto_cabecera, mask="auto")
        if con_logo_resolucion:  # S-160: logo arriba a la izquierda en cada página
            ancho, alto = LOGO_RESOLUCION_TAMANO
            canvas.drawImage(str(LOGO_RESOLUCION), MARGEN_X, PAGINA[1] - 12.5 * mm - alto, width=ancho, height=alto,
                             mask="auto")
        if plantilla in (Plantilla.SIN_FORMATO, Plantilla.RESOLUCION):
            canvas.setFont(FUENTE, 7.5)
            canvas.setFillColor(colors.HexColor("#4d6670"))
            canvas.drawRightString(PAGINA[0] - MARGEN_X, 10 * mm, f"Página {doc.page}")
            canvas.restoreState()
            return
        canvas.setStrokeColor(AZUL)
        canvas.setLineWidth(0.6)
        canvas.line(MARGEN_X, 14 * mm, PAGINA[0] - MARGEN_X, 14 * mm)
        canvas.setFont(FUENTE, 7.5)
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
