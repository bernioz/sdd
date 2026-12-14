"""Búsqueda de texto en español con PostgreSQL (HU-10, CU-08)."""

import datetime

import pytest
from django.utils import timezone

from apps.carpetas.models import NivelAcceso

from .archivos import pdf

pytestmark = pytest.mark.django_db
URL = "/api/v1/documentos/"


def _ids(r):
    return [d["id"] for d in r.data["results"]]


@pytest.fixture
def docs(subir):
    return {
        "local": subir("libre", titulo="Contrato de arriendo local", etiquetas=["inmuebles"]),
        "bodega": subir("libre", titulo="Arriendo de bodega y contrato anexo"),
        "informe": subir("libre", titulo="Informe mensual", etiquetas=["contrato"]),
        "politica": subir("libre", titulo="Política de firmas electrónicas"),
        "orden": subir("libre", titulo="Orden de compra OC-2026-15", archivo=pdf("presupuesto_anual-2026.pdf")),
    }


def _buscar(c, texto, **extra):
    r = c.get(URL, {"buscar": texto, **extra})
    assert r.status_code == 200, r.data
    return r


def test_reconoce_plurales_y_conjugaciones(admin, cliente, docs):
    c = cliente(admin)
    assert set(_ids(_buscar(c, "contratos"))) == {docs["local"].pk, docs["bodega"].pk, docs["informe"].pk}
    assert _ids(_buscar(c, "firma electronica")) == [docs["politica"].pk]  # singular y sin tilde
    assert _ids(_buscar(c, "POLITICAS")) == [docs["politica"].pk]


def test_frase_exacta(admin, cliente, docs):
    assert _ids(_buscar(cliente(admin), '"contrato de arriendo"')) == [docs["local"].pk]


def test_excluir_terminos(admin, cliente, docs):
    assert set(_ids(_buscar(cliente(admin), "contrato -anexo"))) == {docs["local"].pk, docs["informe"].pk}


def test_alternativas_con_o(admin, cliente, docs):
    assert set(_ids(_buscar(cliente(admin), "bodega o local"))) == {docs["local"].pk, docs["bodega"].pk}


def test_relevancia_titulo_antes_que_etiquetas(admin, cliente, docs):
    ids = _ids(_buscar(cliente(admin), "contrato"))
    assert ids[-1] == docs["informe"].pk  # solo coincide en una etiqueta


def test_un_orden_explicito_reemplaza_la_relevancia(admin, cliente, docs):
    titulos = [d["titulo"] for d in _buscar(cliente(admin), "contrato", orden="titulo").data["results"]]
    assert titulos == sorted(titulos)


def test_partes_de_palabra_y_codigos(admin, cliente, docs):
    c = cliente(admin)
    assert set(_ids(_buscar(c, "arrien"))) == {docs["local"].pk, docs["bodega"].pk}
    assert _ids(_buscar(c, "OC-2026")) == [docs["orden"].pk]
    assert _ids(_buscar(c, "presupuesto")) == [docs["orden"].pk]  # nombre del archivo


def test_resaltado_entiende_raices(admin, cliente, docs):
    filas = {d["id"]: d for d in _buscar(cliente(admin), "contratos").data["results"]}
    assert filas[docs["local"].pk]["resaltado"] == "<mark>Contrato</mark> de arriendo local"


def test_resaltado_sigue_siendo_html_seguro(admin, cliente, subir):
    subir("libre", titulo="<b>Contratos</b> & anexos")
    resaltado = _buscar(cliente(admin), "contrato").data["results"][0]["resaltado"]
    assert "<b>" not in resaltado and "&lt;b&gt;" in resaltado and "<mark>" in resaltado and "&amp;" in resaltado


def test_el_indice_se_actualiza_al_editar(admin, cliente, docs):
    c = cliente(admin)
    c.patch(f"{URL}{docs['informe'].pk}/", {"titulo": "Balance trimestral"}, format="json")
    assert _ids(_buscar(c, "trimestral")) == [docs["informe"].pk]
    assert _ids(_buscar(c, "mensual")) == []


def test_sin_resultados_entrega_sugerencias(admin, cliente, docs):
    r = _buscar(cliente(admin), "zzzz", estado="VIGENTE")
    assert r.data["count"] == 0
    assert any("ortografía" in s for s in r.data["sugerencias"])
    assert any("filtros" in s for s in r.data["sugerencias"])
    assert "sugerencias" not in _buscar(cliente(admin), "contrato").data


def test_no_encuentra_lo_que_no_se_puede_ver(subir, crear_usuario, carpeta, dar_permiso, cliente, ctx_de):
    autor = crear_usuario()
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    extrano = crear_usuario()
    dar_permiso(extrano, carpeta, NivelAcceso.LECTURA)
    subir("libre", ctx=ctx_de(autor), titulo="Sumario confidencial", visibilidad="RESTRINGIDO")
    r = _buscar(cliente(extrano), "sumario")
    assert r.data["count"] == 0 and "Sumario" not in str(r.content, "utf-8")
    assert _buscar(cliente(autor), "sumario").data["count"] == 1


def test_consultas_raras_no_fallan(admin, cliente, docs):
    for texto in ['"', "-", "o", "&|!:*", "a" * 500, "\x00contrato", "(contrato"]:
        assert cliente(admin).get(URL, {"buscar": texto}).status_code == 200


def test_filtro_por_vencer(admin, cliente, subir):
    hoy = timezone.localdate()
    pronto = subir("libre", titulo="Pronto", fecha_vencimiento=hoy + datetime.timedelta(days=5))
    subir("libre", titulo="Lejos", fecha_vencimiento=hoy + datetime.timedelta(days=90))
    subir("libre", titulo="Sin fecha")
    assert _ids(cliente(admin).get(URL, {"por_vencer": "true"})) == [pronto.pk]
