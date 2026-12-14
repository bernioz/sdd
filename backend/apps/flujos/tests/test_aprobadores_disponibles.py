import pytest

pytestmark = pytest.mark.django_db


def test_lista_solo_aprobadores_activos(crear_usuario, cliente):
    activo = crear_usuario(es_aprobador=True, nombre="Aprobadora")
    crear_usuario(es_aprobador=True, is_active=False)
    crear_usuario()
    r = cliente(crear_usuario()).get("/api/v1/aprobadores-disponibles/")
    assert r.status_code == 200 and [u["id"] for u in r.data] == [activo.pk]
    assert set(r.data[0]) == {"id", "email", "nombre_completo"}
