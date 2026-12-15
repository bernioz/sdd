"""Acceso por áreas aplicado a documentos (S-153; antes RN-11 por persona)."""

import pytest

from apps.carpetas import services as carpetas
from apps.usuarios.models import Area, Rol, Usuario

from .archivos import pdf

pytestmark = pytest.mark.django_db
URL = "/api/v1/documentos/"
SIN, AREA, AUTOR = 0, 1, 2


@pytest.fixture
def escenario(usuario, carpeta, subir, dar_permiso, ctx_de, cliente):
    """
    (cliente del usuario, documento Vigente) según el caso:
    SIN = su área no tiene acceso; AREA = su área tiene acceso pero lo subió otro; AUTOR = lo subió él.
    """

    def _preparar(caso):
        if caso != SIN:
            dar_permiso(usuario, carpeta, "EDICION")
        documento = subir("libre", ctx=ctx_de(usuario)) if caso == AUTOR else subir("libre")
        return cliente(usuario), documento

    return _preparar


# (método, ruta relativa al documento, cuerpo, esperado SIN / AREA / AUTOR)
ACCIONES = [
    ("get", "", None, (404, 200, 200)),
    ("get", "descargar/", None, (404, 200, 200)),
    ("get", "versiones/", None, (404, 200, 200)),
    ("get", "versiones/1/vista-previa/", None, (404, 200, 200)),
    ("get", "versiones/1/integridad/", None, (404, 200, 200)),
    ("get", "actividad/", None, (404, 200, 200)),
    ("patch", "", {"titulo": "Otro"}, (404, 403, 200)),
    ("post", "versiones/", "archivo", (404, 403, 201)),
    ("post", "papelera/", {}, (404, 403, 200)),
]


@pytest.mark.parametrize("caso", [SIN, AREA, AUTOR])
@pytest.mark.parametrize("metodo, ruta, cuerpo, esperado", ACCIONES)
def test_matriz_de_acciones(escenario, caso, metodo, ruta, cuerpo, esperado):
    c, documento = escenario(caso)
    url = f"{URL}{documento.pk}/{ruta}"
    if cuerpo == "archivo":
        r = c.post(url, {"archivo": pdf()}, format="multipart")
    elif metodo == "get":
        r = c.get(url)
    else:
        r = getattr(c, metodo)(url, cuerpo, format="json")
    assert r.status_code == esperado[caso], getattr(r, "data", None)
    if r.status_code == 403:
        assert r.data["codigo"] == "requiere_edicion"


def _subir_api(c, carpeta, categorias):
    return c.post(URL, {"archivo": pdf(), "carpeta": carpeta.pk, "categoria": categorias["libre"].pk},
                  format="multipart")


@pytest.mark.parametrize("con_acceso, esperado", [(False, 404), (True, 201)])
def test_subir_requiere_que_el_area_tenga_acceso(usuario, carpeta, categorias, dar_permiso, cliente,
                                                  con_acceso, esperado):
    if con_acceso:
        dar_permiso(usuario, carpeta, "EDICION")
    r = _subir_api(cliente(usuario), carpeta, categorias)
    assert r.status_code == esperado
    if esperado == 201:
        assert r.data["propietario"]["id"] == usuario.pk


def test_todos_los_de_la_misma_area_ven_y_descargan(usuario, crear_usuario, carpeta, subir, dar_permiso,
                                                    ctx_de, cliente):
    dar_permiso(usuario, carpeta, "EDICION")
    colega = crear_usuario(area=Usuario.objects.get(pk=usuario.pk).area)
    documento = subir("libre", ctx=ctx_de(usuario))
    c = cliente(colega)
    assert c.get(f"{URL}{documento.pk}/descargar/").status_code == 200
    assert c.get(f"{URL}{documento.pk}/").data["mi_nivel_acceso"] == "LECTURA"
    assert c.get(f"{URL}{documento.pk}/").data["puede_editar"] is False


def test_varias_areas_en_una_carpeta(ctx_admin, crear_usuario, carpeta, subir, cliente):
    rrhh, finanzas, legal = (Area.objects.create(nombre=n) for n in ("RRHH", "Finanzas", "Legal"))
    carpetas.configurar_acceso(ctx_admin, carpeta, areas=[rrhh, finanzas], compartida=False)
    documento = subir("libre")
    assert cliente(crear_usuario(area=rrhh)).get(f"{URL}{documento.pk}/").status_code == 200
    assert cliente(crear_usuario(area=finanzas)).get(f"{URL}{documento.pk}/").status_code == 200
    assert cliente(crear_usuario(area=legal)).get(f"{URL}{documento.pk}/").status_code == 404


def test_listado_y_busqueda_solo_muestran_carpetas_del_area(usuario, ctx_admin, carpeta, subir, dar_permiso, cliente):
    rrhh = carpetas.crear_carpeta(ctx_admin, nombre="RRHH")
    visible = subir("libre", titulo="Contrato visible")
    oculto = subir("libre", titulo="Contrato oculto", carpeta_destino=rrhh)
    c = cliente(usuario)
    assert c.get(URL).data["count"] == 0
    dar_permiso(usuario, carpeta, "EDICION")
    assert [d["id"] for d in c.get(URL).data["results"]] == [visible.pk]
    assert [d["id"] for d in c.get(URL, {"buscar": "contrato"}).data["results"]] == [visible.pk]
    assert c.get(URL, {"carpeta": rrhh.pk}).data["count"] == 0
    assert c.get(f"{URL}{oculto.pk}/").status_code == 404


def test_acceso_heredado_de_carpeta_padre(usuario, ctx_admin, carpeta, subir, dar_permiso, ctx_de, cliente):
    sub = carpetas.crear_carpeta(ctx_admin, nombre="2026", padre=carpeta)
    dar_permiso(usuario, carpeta, "EDICION")
    ajeno = subir("libre", carpeta_destino=sub)
    propio = subir("libre", carpeta_destino=sub, ctx=ctx_de(usuario))
    c = cliente(usuario)
    assert c.get(f"{URL}{ajeno.pk}/").data["mi_nivel_acceso"] == "LECTURA"
    assert c.patch(f"{URL}{ajeno.pk}/", {"titulo": "x"}, format="json").status_code == 403
    assert c.get(f"{URL}{propio.pk}/").data["mi_nivel_acceso"] == "EDICION"


def test_mover_requiere_acceso_del_area_al_destino(usuario, ctx_admin, carpeta, subir, dar_permiso, ctx_de, cliente):
    destino = carpetas.crear_carpeta(ctx_admin, nombre="Destino")
    dar_permiso(usuario, carpeta, "EDICION")
    documento = subir("libre", ctx=ctx_de(usuario))
    c = cliente(usuario)
    assert c.patch(f"{URL}{documento.pk}/", {"carpeta": destino.pk}, format="json").status_code == 404
    dar_permiso(usuario, destino, "EDICION")
    assert c.patch(f"{URL}{documento.pk}/", {"carpeta": destino.pk}, format="json").status_code == 200


def test_papelera_solo_para_su_autor(usuario, crear_usuario, carpeta, subir, dar_permiso, ctx_de, cliente):
    dar_permiso(usuario, carpeta, "EDICION")
    colega = crear_usuario(area=Usuario.objects.get(pk=usuario.pk).area)
    documento = subir("libre", ctx=ctx_de(usuario))
    assert cliente(colega).post(f"{URL}{documento.pk}/papelera/", {}, format="json").status_code == 403
    assert cliente(usuario).post(f"{URL}{documento.pk}/papelera/", {}, format="json").status_code == 200
    assert cliente(colega).get(f"{URL}{documento.pk}/").status_code == 404
    assert cliente(colega).get(URL, {"papelera": "true"}).data["count"] == 0
    assert cliente(usuario).get(URL, {"papelera": "true"}).data["count"] == 1


def test_perder_el_acceso_corta_la_descarga(usuario, carpeta, subir, dar_permiso, cliente):
    dar_permiso(usuario, carpeta, "EDICION")
    documento = subir("libre")
    c = cliente(usuario)
    assert c.get(f"{URL}{documento.pk}/descargar/").status_code == 200
    dar_permiso(usuario, carpeta, None)
    assert c.get(f"{URL}{documento.pk}/descargar/").status_code == 404


def test_el_autor_sigue_viendo_lo_suyo_sin_acceso_pero_no_lo_edita(usuario, carpeta, subir, dar_permiso,
                                                                   ctx_de, cliente):
    dar_permiso(usuario, carpeta, "EDICION")
    documento = subir("libre", ctx=ctx_de(usuario))
    dar_permiso(usuario, carpeta, None)
    c = cliente(usuario)
    r = c.get(f"{URL}{documento.pk}/")
    assert r.status_code == 200 and r.data["puede_editar"] is False
    assert [d["id"] for d in c.get(URL).data["results"]] == [documento.pk]
    assert c.patch(f"{URL}{documento.pk}/", {"titulo": "x"}, format="json").status_code == 403


def test_usuario_sin_area_no_ve_nada(usuario, ctx_admin, carpeta, subir, dar_permiso, cliente):
    dar_permiso(usuario, carpeta, "EDICION")
    compartida = carpetas.crear_carpeta(ctx_admin, nombre="Reglamentos")
    carpetas.configurar_acceso(ctx_admin, compartida, areas=[], compartida=True)
    subir("libre")
    subir("libre", carpeta_destino=compartida)
    Usuario.objects.filter(pk=usuario.pk).update(area=None)
    c = cliente(usuario)
    assert c.get(URL).data["count"] == 0
    assert c.get("/api/v1/carpetas/arbol/").data == []


def test_area_desactivada_no_da_acceso(usuario, carpeta, subir, dar_permiso, cliente):
    dar_permiso(usuario, carpeta, "EDICION")
    documento = subir("libre")
    Area.objects.filter(usuarios=usuario).update(activa=False)
    assert cliente(usuario).get(f"{URL}{documento.pk}/").status_code == 404


def test_firmante_ve_lo_publico_de_todas_las_areas_sin_editar(crear_usuario, ctx_admin, carpeta, categorias,
                                                              subir, cliente):
    otra = Area.objects.create(nombre="Otra área")
    fes = crear_usuario(rol=Rol.FIRMANTE_FES, area=otra)
    publico = subir("libre")
    restringido = subir("libre", visibilidad="RESTRINGIDO")
    c = cliente(fes)
    ids = [d["id"] for d in c.get(URL).data["results"]]
    assert publico.pk in ids and restringido.pk not in ids
    assert c.get(f"{URL}{publico.pk}/descargar/").status_code == 200
    assert c.get(f"{URL}{restringido.pk}/").status_code == 404
    assert c.get(f"{URL}{publico.pk}/").data["mi_nivel_acceso"] == "LECTURA"
    assert _subir_api(c, carpeta, categorias).status_code == 403  # su área no tiene acceso: solo consulta


def test_carpeta_compartida(crear_usuario, ctx_admin, categorias, cliente):
    area = Area.objects.create(nombre="Operaciones")
    comun = crear_usuario(area=area)
    fes = crear_usuario(rol=Rol.FIRMANTE_FES, area=area)
    fea = crear_usuario(rol=Rol.FIRMANTE_FEA, area=area)
    reglamentos = carpetas.crear_carpeta(ctx_admin, nombre="Reglamentos")
    sub = carpetas.crear_carpeta(ctx_admin, nombre="2026", padre=reglamentos)
    carpetas.configurar_acceso(ctx_admin, reglamentos, areas=[], compartida=True)
    # Todos los usuarios con área la ven; suben los firmantes (FES y FEA) y los administradores.
    assert _subir_api(cliente(comun), sub, categorias).status_code == 403
    assert _subir_api(cliente(fes), sub, categorias).status_code == 201
    r = _subir_api(cliente(fea), sub, categorias)
    assert r.status_code == 201
    c = cliente(comun)
    assert c.get(f"{URL}{r.data['id']}/descargar/").status_code == 200
    assert {x["id"] for x in c.get("/api/v1/carpetas/arbol/").data} == {reglamentos.pk, sub.pk}


def test_administrador_accede_a_todo(admin, ctx_admin, cliente, subir):
    rrhh = carpetas.crear_carpeta(ctx_admin, nombre="RRHH")
    documento = subir("libre", carpeta_destino=rrhh)
    assert cliente(admin).get(f"{URL}{documento.pk}/descargar/").status_code == 200
