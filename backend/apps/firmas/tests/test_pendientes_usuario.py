"""V-06 / S-163: antes de desactivar a alguien se ve qué documentos esperan su revisión o firma."""
import pytest

from apps.carpetas.models import NivelAcceso
from apps.documentos.tests.archivos import pdf_real
from apps.usuarios import services

pytestmark = pytest.mark.django_db


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


def test_pendientes_del_firmante_por_api(subir, autor, ctx_de, firmante, admin, cliente):
    doc = subir("fes", ctx=ctx_de(autor), titulo="Contrato X", archivo=pdf_real())
    datos = services.pendientes_del_usuario(firmante)
    assert datos["total"] == 1 and datos["documentos"][0]["id"] == doc.pk
    assert datos["documentos"][0]["espera"] in ("Su firma", "Su revisión")
    assert services.pendientes_del_usuario(autor)["total"] == 0

    r = cliente(admin).get(f"/api/v1/usuarios/{firmante.pk}/pendientes/")
    assert r.status_code == 200 and r.data["total"] == 1 and r.data["documentos"][0]["titulo"] == "Contrato X"
    assert cliente(autor).get(f"/api/v1/usuarios/{firmante.pk}/pendientes/").status_code == 403
