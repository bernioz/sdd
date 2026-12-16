"""S-159: categorías con plantilla de «Crear archivo» y FEA opcional (FES por defecto)."""

import io

import pikepdf
import pytest

from apps.carpetas.models import NivelAcceso
from apps.core.errores import ErrorNegocio
from apps.documentos import services as documentos
from apps.documentos.constantes import Estado
from apps.documentos.models import Documento
from apps.documentos.tests.archivos import pdf_real
from apps.flujos import services as flujos
from apps.flujos.models import Plantilla, TipoFirma
from apps.redaccion import services as redaccion
from apps.redaccion.pdf import generar_pdf

pytestmark = pytest.mark.django_db
CUERPO = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Cláusula primera."}]}]}


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    u = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(u, carpeta, NivelAcceso.EDICION)
    return u


def _categoria(ctx_admin, nombre, plantilla, fea_opcional=True):
    return flujos.crear_categoria(ctx_admin, nombre=nombre, requiere_aprobacion=False, tipo_firma=TipoFirma.FES,
                                  fea_opcional=fea_opcional, plantilla=plantilla)[0]


@pytest.fixture
def memo(ctx_admin):
    return _categoria(ctx_admin, "Memorándum", Plantilla.MEMORANDUM)


def _recargar(doc):
    return Documento.objects.select_related("version_actual").get(pk=doc.pk)


# ------------------------------------------------------------ FEA opcional --
def test_por_defecto_fes_y_se_puede_elegir_fea(memo, autor, ctx_de, carpeta, firmante, firmante_fea):
    fes = documentos.subir_documento(ctx_de(autor), archivo=pdf_real(), carpeta=carpeta, categoria=memo,
                                     firmante=firmante)
    assert fes.version_actual.tipo_firma == TipoFirma.FES and fes.version_actual.firmante == firmante

    fea = documentos.subir_documento(ctx_de(autor), archivo=pdf_real(), carpeta=carpeta, categoria=memo,
                                     tipo_firma="FEA")
    assert fea.version_actual.tipo_firma == TipoFirma.FEA and fea.version_actual.firmante == firmante_fea
    assert fea.estado == Estado.EN_REVISION


def test_sin_fea_opcional_la_eleccion_se_ignora(ctx_admin, autor, ctx_de, carpeta, firmante, firmante_fea):
    cat = _categoria(ctx_admin, "Certificado", Plantilla.SIN_FORMATO, fea_opcional=False)
    doc = documentos.subir_documento(ctx_de(autor), archivo=pdf_real(), carpeta=carpeta, categoria=cat,
                                     firmante=firmante, tipo_firma="FEA")
    assert doc.version_actual.tipo_firma == TipoFirma.FES  # manda la regla (RN-01)


def test_fea_opcional_exige_categoria_fes(ctx_admin):
    with pytest.raises(ErrorNegocio) as exc:
        flujos.crear_categoria(ctx_admin, nombre="X", requiere_aprobacion=False, tipo_firma=TipoFirma.SIN_FIRMA,
                               fea_opcional=True)
    assert exc.value.codigo == "fea_opcional_sin_fes"


def test_nueva_version_conserva_la_fea_elegida(memo, autor, ctx_de, carpeta, firmante_fea):
    from apps.flujos import aprobaciones

    doc = documentos.subir_documento(ctx_de(autor), archivo=pdf_real(), carpeta=carpeta, categoria=memo,
                                     tipo_firma="FEA")
    doc, _ = aprobaciones.decidir(ctx_de(firmante_fea), doc, "CAMBIOS_SOLICITADOS", "Corrige")
    doc = _recargar(documentos.subir_nueva_version(ctx_de(autor), _recargar(doc), archivo=pdf_real()))
    assert doc.version_actual.numero == 2 and doc.version_actual.tipo_firma == TipoFirma.FEA


def test_resumen_de_flujo_con_fea_elegida(memo, autor, carpeta, cliente, firmante_fea):
    url = f"/api/v1/categorias/{memo.pk}/resumen-flujo/"
    r = cliente(autor).get(url, {"carpeta": carpeta.pk})
    assert r.status_code == 200, r.data
    assert r.data["tipo_firma"] == "FES" and r.data["fea_opcional"] and r.data["plantilla"] == "MEMORANDUM"
    r = cliente(autor).get(url, {"carpeta": carpeta.pk, "firma": "FEA"})  # `tipo_firma` ya filtra la lista
    assert r.data["tipo_firma"] == "FEA" and r.data["fea_opcional"]


# ---------------------------------------------------- plantillas del PDF --
def _imagenes_primera_pagina(contenido):
    with pikepdf.open(io.BytesIO(contenido)) as pdf:
        recursos = pdf.pages[0].Resources
        return len(recursos.get("/XObject", {}))


def test_plantillas(ctx_admin, autor, ctx_de, carpeta):
    contrato = _categoria(ctx_admin, "Contrato", Plantilla.CONTRATO)
    resolucion = _categoria(ctx_admin, "Resolución", Plantilla.SIN_FORMATO)
    b = redaccion.crear_borrador(ctx_de(autor), titulo="Contrato de arriendo", cuerpo=CUERPO, categoria=contrato)
    assert _imagenes_primera_pagina(generar_pdf(b)) == 1  # la cabecera institucional
    b = redaccion.actualizar_borrador(ctx_de(autor), b, categoria=resolucion)
    assert _imagenes_primera_pagina(generar_pdf(b)) == 0  # sin formato: sin logo ni cabecera


def test_crear_archivo_con_fea_elegida_y_sin_materia(memo, ctx_admin, autor, ctx_de, carpeta, firmante_fea):
    contrato = _categoria(ctx_admin, "Contrato", Plantilla.CONTRATO)
    b = redaccion.crear_borrador(ctx_de(autor), titulo="Contrato", cuerpo=CUERPO, carpeta=carpeta,
                                 categoria=contrato, tipo_firma="FEA")
    doc = redaccion.crear_documento(ctx_de(autor), b)  # contrato: no pide materia
    assert doc.version_actual.tipo_firma == TipoFirma.FEA and doc.version_actual.firmante == firmante_fea

    b = redaccion.crear_borrador(ctx_de(autor), titulo="Memo", cuerpo=CUERPO, carpeta=carpeta, categoria=memo)
    with pytest.raises(ErrorNegocio) as exc:
        redaccion.crear_documento(ctx_de(autor), b)
    assert "materia" in exc.value.detalles  # memorándum y oficio sí la piden


# ------------------------------------------------------- S-160: resolución --
def test_resolucion_numera_vistos_considerando_y_resuelvo(ctx_admin, autor, ctx_de, carpeta, firmante):
    res = _categoria(ctx_admin, "Resolución", Plantilla.RESOLUCION)
    seccion = lambda *ps: {"type": "doc", "content": [  # noqa: E731
        {"type": "paragraph", "content": [{"type": "text", "text": p}]} for p in ps]}
    b = redaccion.crear_borrador(ctx_de(autor), titulo="Res", carpeta=carpeta, categoria=res, firmante=firmante,
                                 cuerpo=seccion("AUTORÍZASE el llamado."))
    with pytest.raises(ErrorNegocio) as exc:
        redaccion.crear_documento(ctx_de(autor), b)
    assert {"materia", "vistos"} <= set(exc.value.detalles)  # CONSIDERANDO es opcional

    b = redaccion.actualizar_borrador(ctx_de(autor), b, materia="Autoriza llamado",
                                      vistos=seccion("Lo dispuesto en la Ley A.", "El Decreto B."),
                                      considerando=seccion("Que, corresponde."))
    texto = generar_pdf(b).decode("latin-1")
    with pikepdf.open(io.BytesIO(generar_pdf(b))) as pdf:
        assert len(pdf.pages[0].Resources.get("/XObject", {})) == 1  # el logo
    doc = redaccion.crear_documento(ctx_de(autor), b)
    assert doc.version_actual.extension == "pdf" and texto.startswith("%PDF-")


def test_resolucion_admite_parrafos_sin_numero(ctx_admin, autor, ctx_de, carpeta, firmante):
    """S-163: un párrafo «sin número» continúa el punto anterior y no consume número."""
    import pypdfium2

    res = _categoria(ctx_admin, "Resolución", Plantilla.RESOLUCION)
    parrafo = lambda t, sin=False: {"type": "paragraph", "content": [{"type": "text", "text": t}],  # noqa: E731
                                    **({"attrs": {"sinNumero": True}} if sin else {})}
    resuelvo = {"type": "doc", "content": [parrafo("AUTORIZASE uno."), parrafo("Continuacion del uno.", True),
                                           parrafo("APRUEBASE dos.")]}
    b = redaccion.crear_borrador(ctx_de(autor), titulo="Res", carpeta=carpeta, categoria=res, firmante=firmante,
                                 materia="Autoriza", cuerpo=resuelvo,
                                 vistos={"type": "doc", "content": [parrafo("Ley A.")]})
    assert b.cuerpo["content"][1]["attrs"] == {"sinNumero": True}  # el saneamiento conserva la marca
    pdf = pypdfium2.PdfDocument(generar_pdf(b))
    plano = " ".join(" ".join(pdf[n].get_textpage().get_text_range() for n in range(len(pdf))).split())
    assert "1. AUTORIZASE uno." in plano
    assert "2. APRUEBASE dos." in plano and "2. Continuacion" not in plano and "Continuacion del uno." in plano
