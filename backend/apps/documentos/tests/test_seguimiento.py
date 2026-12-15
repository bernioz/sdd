"""Seguimiento de los documentos propios (S-149)."""

import pytest

from apps.carpetas.models import NivelAcceso
from apps.documentos.constantes import Estado

pytestmark = pytest.mark.django_db
URL = "/api/v1/documentos/seguimiento/"


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


def test_solo_los_propios_con_etapa_responsable_y_decision(subir, autor, ctx_de, crear_usuario, carpeta, dar_permiso,
                                                          firmante, cliente, cliente_verificado, firmar):
    otro = crear_usuario()
    dar_permiso(otro, carpeta, NivelAcceso.EDICION)
    en_revision = subir("fes", ctx=ctx_de(autor), titulo="En revisión", aprobar=False)
    devuelto = subir("fes", ctx=ctx_de(autor), titulo="Devuelto", aprobar=False)
    firmado = firmar(subir("fes", ctx=ctx_de(autor), titulo="Firmado"))
    subir("libre", ctx=ctx_de(otro), titulo="Ajeno")
    cliente_verificado(firmante).post(f"/api/v1/documentos/{devuelto.pk}/decision/",
                                      {"decision": "solicitar_cambios", "comentario": "Falta la firma del jefe"},
                                      format="json")

    c = cliente(autor)
    filas = {f["titulo"]: f for f in c.get(URL).data["results"]}
    assert set(filas) == {"En revisión", "Devuelto", "Firmado"}  # nunca los de otros
    assert filas["En revisión"]["firmante"]["id"] == firmante.pk
    assert [p["situacion"] for p in filas["En revisión"]["progreso"] if p["estado"] == Estado.EN_REVISION] == ["actual"]
    assert filas["Devuelto"]["ultima_decision"]["comentario"] == "Falta la firma del jefe"
    assert filas["Firmado"]["firmado"] is True and filas["Firmado"]["estado"] == Estado.FIRMADO

    por_etapa = {e: [f["id"] for f in c.get(URL, {"etapa": e}).data["results"]] for e in ("en_curso", "devueltos", "terminados")}
    assert por_etapa == {"en_curso": [en_revision.pk], "devueltos": [devuelto.pk], "terminados": [firmado.pk]}

    r = c.get(f"/api/v1/documentos/{firmado.pk}/descargar/")
    assert r.status_code == 200
