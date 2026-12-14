"""Permisos por carpeta aplicados a documentos (RN-11, HU-05, CU-01 A2)."""

import pytest

from apps.carpetas import services as carpetas

from .archivos import pdf

pytestmark = pytest.mark.django_db
URL = "/api/v1/documentos/"
SIN, LECTURA, EDICION = None, "LECTURA", "EDICION"


@pytest.fixture
def escenario(usuario, carpeta, subir, dar_permiso, cliente):
    """Devuelve (cliente del usuario, documento Vigente) con el nivel pedido sobre la carpeta."""

    def _preparar(nivel):
        if nivel:
            dar_permiso(usuario, carpeta, nivel)
        return cliente(usuario), subir("libre")

    return _preparar


# (método, ruta relativa al documento, cuerpo, esperado SIN / LECTURA / EDICION)
ACCIONES = [
    ("get", "", None, (404, 200, 200)),
    ("get", "descargar/", None, (404, 200, 200)),
    ("get", "versiones/", None, (404, 200, 200)),
    ("get", "versiones/1/vista-previa/", None, (404, 200, 200)),
    ("get", "versiones/1/integridad/", None, (404, 200, 200)),
    ("get", "actividad/", None, (404, 200, 200)),
    ("post", "favorito/", None, (404, 204, 204)),
    ("patch", "", {"titulo": "Otro"}, (404, 403, 200)),
    ("post", "versiones/", "archivo", (404, 403, 201)),
    ("post", "papelera/", {}, (404, 403, 200)),
]


@pytest.mark.parametrize("indice_nivel, nivel", [(0, SIN), (1, LECTURA), (2, EDICION)])
@pytest.mark.parametrize("metodo, ruta, cuerpo, esperado", ACCIONES)
def test_matriz_de_acciones_por_nivel(escenario, indice_nivel, nivel, metodo, ruta, cuerpo, esperado):
    c, documento = escenario(nivel)
    url = f"{URL}{documento.pk}/{ruta}"
    if cuerpo == "archivo":
        r = c.post(url, {"archivo": pdf()}, format="multipart")
    elif metodo == "get":
        r = c.get(url)
    else:
        r = getattr(c, metodo)(url, cuerpo, format="json")
    assert r.status_code == esperado[indice_nivel], getattr(r, "data", None)
    if r.status_code == 403:
        assert r.data["codigo"] == "requiere_edicion"


@pytest.mark.parametrize("nivel, esperado", [(SIN, 404), (LECTURA, 403), (EDICION, 201)])
def test_subir_requiere_edicion_en_la_carpeta(usuario, carpeta, categorias, dar_permiso, cliente, nivel, esperado):
    if nivel:
        dar_permiso(usuario, carpeta, nivel)
    r = cliente(usuario).post(URL, {"archivo": pdf(), "carpeta": carpeta.pk, "categoria": categorias["libre"].pk},
                              format="multipart")
    assert r.status_code == esperado
    if esperado == 201:
        assert r.data["propietario"]["id"] == usuario.pk


def test_listado_y_busqueda_solo_muestran_carpetas_con_acceso(usuario, ctx_admin, carpeta, subir, dar_permiso, cliente):
    rrhh = carpetas.crear_carpeta(ctx_admin, nombre="RRHH")
    visible = subir("libre", titulo="Contrato visible")
    oculto = subir("libre", titulo="Contrato oculto", carpeta_destino=rrhh)
    c = cliente(usuario)
    assert c.get(URL).data["count"] == 0
    dar_permiso(usuario, carpeta, LECTURA)
    assert [d["id"] for d in c.get(URL).data["results"]] == [visible.pk]
    assert [d["id"] for d in c.get(URL, {"buscar": "contrato"}).data["results"]] == [visible.pk]
    assert c.get(URL, {"carpeta": rrhh.pk}).data["count"] == 0
    assert c.get(f"{URL}{oculto.pk}/").status_code == 404


def test_sin_acceso_explicito_en_subcarpeta_oculta_sus_documentos(usuario, ctx_admin, carpeta, subir, dar_permiso, cliente):
    sub = carpetas.crear_carpeta(ctx_admin, nombre="Confidencial", padre=carpeta)
    dar_permiso(usuario, carpeta, EDICION)
    dar_permiso(usuario, sub, "SIN_ACCESO")
    publico, secreto = subir("libre"), subir("libre", carpeta_destino=sub)
    c = cliente(usuario)
    assert [d["id"] for d in c.get(URL).data["results"]] == [publico.pk]
    assert c.get(f"{URL}{secreto.pk}/descargar/").status_code == 404


def test_permiso_heredado_de_carpeta_padre(usuario, ctx_admin, carpeta, subir, dar_permiso, cliente):
    sub = carpetas.crear_carpeta(ctx_admin, nombre="2026", padre=carpeta)
    dar_permiso(usuario, carpeta, LECTURA)
    documento = subir("libre", carpeta_destino=sub)
    c = cliente(usuario)
    assert c.get(f"{URL}{documento.pk}/").data["mi_nivel_acceso"] == "LECTURA"
    assert c.patch(f"{URL}{documento.pk}/", {"titulo": "x"}, format="json").status_code == 403


def test_mover_requiere_edicion_en_ambas_carpetas(usuario, ctx_admin, carpeta, subir, dar_permiso, cliente):
    destino = carpetas.crear_carpeta(ctx_admin, nombre="Destino")
    dar_permiso(usuario, carpeta, EDICION)
    documento = subir("libre")
    c = cliente(usuario)
    assert c.patch(f"{URL}{documento.pk}/", {"carpeta": destino.pk}, format="json").status_code == 404
    dar_permiso(usuario, destino, LECTURA)
    assert c.patch(f"{URL}{documento.pk}/", {"carpeta": destino.pk}, format="json").status_code == 403
    dar_permiso(usuario, destino, EDICION)
    assert c.patch(f"{URL}{documento.pk}/", {"carpeta": destino.pk}, format="json").status_code == 200


def test_papelera_solo_para_quien_tiene_edicion(usuario, crear_usuario, carpeta, subir, dar_permiso, cliente):
    lector = crear_usuario()
    dar_permiso(usuario, carpeta, EDICION)
    dar_permiso(lector, carpeta, LECTURA)
    documento = subir("libre")
    cliente(usuario).post(f"{URL}{documento.pk}/papelera/", {}, format="json")
    assert cliente(lector).get(f"{URL}{documento.pk}/").status_code == 404
    assert cliente(lector).get(URL, {"papelera": "true"}).data["count"] == 0
    assert cliente(usuario).get(URL, {"papelera": "true"}).data["count"] == 1


def test_perder_el_acceso_corta_la_descarga(usuario, ctx_admin, carpeta, subir, dar_permiso, cliente):
    dar_permiso(usuario, carpeta, LECTURA)
    documento = subir("libre")
    c = cliente(usuario)
    assert c.get(f"{URL}{documento.pk}/descargar/").status_code == 200
    carpetas.asignar_permisos(ctx_admin, carpeta, [{"usuario": usuario, "nivel": None}])
    assert c.get(f"{URL}{documento.pk}/descargar/").status_code == 404


def test_administrador_accede_a_todo(admin, ctx_admin, cliente, subir):
    rrhh = carpetas.crear_carpeta(ctx_admin, nombre="RRHH")
    documento = subir("libre", carpeta_destino=rrhh)
    assert cliente(admin).get(f"{URL}{documento.pk}/descargar/").status_code == 200
