"""Listado, filtros, orden y búsqueda (HU-09, HU-10, CU-08)."""

import datetime

import pytest
from django.utils import timezone

from apps.carpetas import services as carpetas

from .archivos import PDF, docx, pdf, png

pytestmark = pytest.mark.django_db
URL = "/api/v1/documentos/"


def _ids(r):
    return [d["id"] for d in r.data["results"]]


@pytest.fixture
def docs(subir, ctx_admin, carpeta, crear_usuario, ctx_de, dar_permiso, firmar):
    autora = crear_usuario(nombre="Autora")
    dar_permiso(autora, carpeta, "EDICION")
    sub = carpetas.crear_carpeta(ctx_admin, nombre="2026", padre=carpeta)
    vence = timezone.localdate() + datetime.timedelta(days=10)
    return {
        "contrato": subir("libre", titulo="Contratos de arriendo", etiquetas=["legal", "arriendo"],
                          archivo=pdf(contenido=PDF + b"x" * 500), fecha_vencimiento=vence),
        "situacion": subir("libre", titulo="Situación financiera", etiquetas=["finanzas"], archivo=docx("balance.docx"),
                           ctx=ctx_de(autora)),
        "foto": subir("libre", titulo="Logo", archivo=png(), carpeta_destino=sub, visibilidad="RESTRINGIDO"),
        "revision": subir("aprobacion", titulo="Política de contratos"),
        "firmado": firmar(subir("fes", titulo="Certificado laboral", etiquetas=["legal"])),
        "por_firmar": subir("fes", titulo="Anexo"),
        "autora": autora,
        "sub": sub,
    }


def test_busqueda_global_sin_tildes_ni_mayusculas(admin, cliente, docs):
    c = cliente(admin)
    assert set(_ids(c.get(URL, {"buscar": "contrato"}))) == {docs["contrato"].pk, docs["revision"].pk}
    assert _ids(c.get(URL, {"buscar": "SITUACION"})) == [docs["situacion"].pk]
    assert _ids(c.get(URL, {"buscar": "balance"})) == [docs["situacion"].pk]  # nombre del archivo
    assert set(_ids(c.get(URL, {"buscar": "arriendo legal"}))) == {docs["contrato"].pk}  # todos los términos
    r = c.get(URL, {"buscar": "zzz"})
    assert r.status_code == 200 and r.data["count"] == 0


def test_resaltado_es_html_seguro(admin, cliente, subir):
    subir("libre", titulo="<script>alert(1)</script> Plan anual")
    r = cliente(admin).get(URL, {"buscar": "plan"})
    assert r.data["results"][0]["resaltado"] == "&lt;script&gt;alert(1)&lt;/script&gt; <mark>Plan</mark> anual"
    assert cliente(admin).get(URL, {"buscar": "situacion"}).data["count"] == 0


def test_resaltado_respeta_tildes(admin, cliente, docs):
    r = cliente(admin).get(URL, {"buscar": "situacion"})
    assert r.data["results"][0]["resaltado"] == "<mark>Situación</mark> financiera"


@pytest.mark.parametrize(
    "filtros, esperados",
    [
        ({"estado": ["EN_REVISION", "POR_FIRMAR"]}, ["revision", "por_firmar"]),
        ({"tipo": "docx"}, ["situacion"]),
        ({"tipo": ["png", "docx"]}, ["situacion", "foto"]),
        ({"etiquetas": "legal"}, ["contrato", "firmado"]),
        ({"etiquetas": "legal,arriendo"}, ["contrato"]),
        ({"firma": "firmado"}, ["firmado"]),
        ({"firma": "pendiente"}, ["por_firmar"]),
        ({"firma": "no_requiere"}, ["contrato", "situacion", "foto", "revision"]),
        ({"tipo_firma": "FES"}, ["firmado", "por_firmar"]),
        ({"visibilidad": "RESTRINGIDO"}, ["foto"]),
    ],
)
def test_filtros(admin, cliente, docs, filtros, esperados):
    r = cliente(admin).get(URL, filtros)
    assert r.status_code == 200, r.data
    assert set(_ids(r)) == {docs[n].pk for n in esperados}


def test_filtros_por_autor_carpeta_y_fechas(admin, cliente, docs, carpeta):
    c = cliente(admin)
    assert _ids(c.get(URL, {"autor": docs["autora"].pk})) == [docs["situacion"].pk]
    assert _ids(c.get(URL, {"carpeta": docs["sub"].pk})) == [docs["foto"].pk]
    assert docs["foto"].pk not in _ids(c.get(URL, {"carpeta": carpeta.pk}))
    assert docs["foto"].pk in _ids(c.get(URL, {"carpeta": carpeta.pk, "incluir_subcarpetas": "true"}))
    hoy = timezone.localdate()
    assert c.get(URL, {"creado_desde": hoy.isoformat()}).data["count"] == 6
    assert c.get(URL, {"creado_hasta": (hoy - datetime.timedelta(days=1)).isoformat()}).data["count"] == 0
    assert _ids(c.get(URL, {"vence_hasta": (hoy + datetime.timedelta(days=30)).isoformat()})) == [docs["contrato"].pk]


def test_orden(admin, cliente, docs):
    c = cliente(admin)
    r = c.get(URL, {"orden": "-tamano"})
    assert r.data["results"][0]["id"] == docs["contrato"].pk
    titulos = [d["titulo"] for d in c.get(URL, {"orden": "titulo"}).data["results"]]
    assert titulos == sorted(titulos, key=str.lower) or titulos == sorted(titulos)


def test_columnas_del_listado(admin, cliente, docs):
    r = cliente(admin).get(URL, {"buscar": "certificado"})
    fila = r.data["results"][0]
    assert fila["firmado"] is True  # candado (HU-09)
    for columna in ("titulo", "tipo", "estado", "estado_etiqueta", "propietario", "fecha_actualizacion", "tamano"):
        assert columna in fila
    assert fila["estado_etiqueta"] == "Firmado"


def test_paginacion(admin, cliente, docs):
    r = cliente(admin).get(URL, {"por_pagina": 2, "pagina": 2})
    assert r.data["count"] == 6 and len(r.data["results"]) == 2
