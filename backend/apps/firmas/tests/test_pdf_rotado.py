"""S-163: timbre y leyenda en páginas con /Rotate quedan derechos y donde se ven en la vista previa."""
import io

import pikepdf
import pypdfium2
import pytest
from django.utils import timezone
from reportlab.pdfgen import canvas

from apps.firmas import pdf

A4 = (595.0, 842.0)


def _pdf_rotado(giro):
    salida = io.BytesIO()
    c = canvas.Canvas(salida, pagesize=A4)
    c.drawString(100, 700, "Contenido")
    c.showPage()
    c.save()
    with pikepdf.open(io.BytesIO(salida.getvalue())) as doc:
        doc.pages[0].obj.Rotate = giro
        final = io.BytesIO()
        doc.save(final)
    return final.getvalue()


def _datos(zona):
    return pdf.DatosFirma(titulo="T", numero_version=1, nombre_original="t.pdf", firmante_nombre="Ana Firmante",
                          firmante_correo="a@b.cl", fecha=timezone.now(), ip="", metodo="m", tipo_firma="FES",
                          sha256_original="0" * 64, codigo_verificacion="SDD-PRUEBA", zona_firma=zona)


def _tinta(imagen, caja):
    """Cantidad de píxeles oscuros en la caja (x0, y0, x1, y1) de la imagen (y hacia abajo)."""
    recorte = imagen.convert("L").crop(caja)
    return sum(recorte.histogram()[:200])


@pytest.mark.parametrize("giro", [90, 180, 270])
def test_timbre_en_pagina_rotada_queda_donde_se_ve(giro):
    original = _pdf_rotado(giro)
    vista = pdf.paginas(original)[0]
    if giro in (90, 270):  # la página se ve apaisada
        assert (vista["ancho"], vista["alto"]) == (A4[1], A4[0])
    # Timbre en la esquina superior derecha de la página TAL COMO SE VE.
    zona = pdf.zona_elegida(original, 0, vista["ancho"] - pdf.ANCHO_TIMBRE - 10, vista["alto"] - pdf.ALTO_TIMBRE - 10)
    sellado = pdf.sellar(original, _datos(zona))

    doc = pypdfium2.PdfDocument(sellado)
    imagen = doc[0].render(scale=1).to_pil()
    ancho, alto = imagen.size
    assert (ancho, alto) == (round(vista["ancho"]), round(vista["alto"]))
    # El timbre aparece arriba a la derecha de la vista y la leyenda al pie de la vista.
    assert _tinta(imagen, (ancho - int(pdf.ANCHO_TIMBRE) - 20, 0, ancho, int(pdf.ALTO_TIMBRE) + 20)) > 50
    assert _tinta(imagen, (0, alto - 40, ancho, alto)) > 50
    # Nada quedó tirado en la franja izquierda (donde caería sin compensar el giro).
    assert _tinta(imagen, (0, 120, 25, alto - 60)) == 0
