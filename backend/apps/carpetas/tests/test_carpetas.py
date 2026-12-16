import pytest

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas import services
from apps.carpetas.acceso import ResolutorAcceso
from apps.carpetas.models import Carpeta, NivelAcceso
from apps.core.contexto import Contexto
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso
from apps.usuarios.models import Area, Rol

pytestmark = pytest.mark.django_db
URL = "/api/v1/carpetas/"
L, E, S = NivelAcceso.LECTURA, NivelAcceso.EDICION, NivelAcceso.SIN_ACCESO


@pytest.fixture
def arbol(ctx_admin):
    """Legal / Contratos / 2026  y  RRHH."""
    legal = services.crear_carpeta(ctx_admin, nombre="Legal")
    contratos = services.crear_carpeta(ctx_admin, nombre="Contratos", padre=legal)
    anio = services.crear_carpeta(ctx_admin, nombre="2026", padre=contratos)
    rrhh = services.crear_carpeta(ctx_admin, nombre="RRHH")
    return {"legal": legal, "contratos": contratos, "anio": anio, "rrhh": rrhh}


@pytest.fixture
def areas(db):
    return {n: Area.objects.create(nombre=n) for n in ("Legal", "RRHH", "Finanzas")}


@pytest.fixture
def de_legal(crear_usuario, areas):
    return crear_usuario(area=areas["Legal"])


def _acceso(ctx, carpeta, *areas_, compartida=False):
    services.configurar_acceso(ctx, carpeta, areas=list(areas_), compartida=compartida)


def test_rutas_materializadas(arbol):
    assert arbol["anio"].ruta == f"/{arbol['legal'].pk}/{arbol['contratos'].pk}/{arbol['anio'].pk}/"
    assert arbol["anio"].profundidad == 2


# ------------------------------------------------------------ acceso por áreas (S-153)
def test_area_sin_carpetas_no_ve_nada(de_legal, arbol):
    r = ResolutorAcceso(de_legal)
    assert r.ids_visibles() == set()
    assert r.nivel(arbol["legal"]) == S


def test_acceso_del_area_se_hereda_a_subcarpetas(ctx_admin, de_legal, areas, arbol):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    r = ResolutorAcceso(de_legal)
    assert r.ids_visibles() == {arbol["legal"].pk, arbol["contratos"].pk, arbol["anio"].pk}
    assert r.nivel_y_origen(arbol["anio"]) == (E, arbol["legal"].pk)
    assert r.nivel(arbol["rrhh"]) == S


def test_una_subcarpeta_puede_sumar_otra_area(ctx_admin, crear_usuario, areas, arbol):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    _acceso(ctx_admin, arbol["contratos"], areas["Finanzas"])
    r = ResolutorAcceso(crear_usuario(area=areas["Finanzas"]))
    assert r.ids_visibles() == {arbol["contratos"].pk, arbol["anio"].pk}
    assert r.nivel(arbol["legal"]) == S


def test_carpeta_compartida_la_ven_todos_y_suben_los_firmantes(ctx_admin, crear_usuario, areas, arbol):
    _acceso(ctx_admin, arbol["rrhh"], compartida=True)
    comun = ResolutorAcceso(crear_usuario(area=areas["Finanzas"]))
    assert comun.nivel(arbol["rrhh"]) == L
    for rol in (Rol.FIRMANTE_FES, Rol.FIRMANTE_FEA):
        assert ResolutorAcceso(crear_usuario(rol=rol, area=areas["Finanzas"])).nivel(arbol["rrhh"]) == E


def test_firmante_ve_todas_las_carpetas_y_sube_solo_en_las_de_su_area(ctx_admin, crear_usuario, areas, arbol):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    r = ResolutorAcceso(crear_usuario(rol=Rol.FIRMANTE_FES, area=areas["Legal"]))
    assert r.ids_visibles() == {c.pk for c in arbol.values()}
    assert r.nivel(arbol["anio"]) == E and r.nivel(arbol["rrhh"]) == L


def test_sin_area_o_area_inactiva_no_ve_nada(ctx_admin, crear_usuario, de_legal, areas, arbol):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    _acceso(ctx_admin, arbol["rrhh"], compartida=True)
    assert ResolutorAcceso(crear_usuario()).ids_visibles() == set()
    Area.objects.filter(pk=areas["Legal"].pk).update(activa=False)
    de_legal.refresh_from_db()
    assert ResolutorAcceso(de_legal).ids_visibles() == set()


def test_administrador_ve_todo(admin, arbol):
    r = ResolutorAcceso(admin)
    assert r.ids_visibles() is None
    assert all(r.nivel(c) == E for c in arbol.values())


def test_usuario_inactivo_no_tiene_acceso(ctx_admin, de_legal, areas, arbol):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    de_legal.is_active = False
    assert ResolutorAcceso(de_legal).nivel(arbol["legal"]) == S


# --------------------------------------------------------------------- API
def test_listado_solo_carpetas_visibles(ctx_admin, de_legal, areas, arbol, cliente):
    _acceso(ctx_admin, arbol["contratos"], areas["Legal"])
    r = cliente(de_legal).get(URL)
    assert r.status_code == 200
    assert {c["id"] for c in r.data["results"]} == {arbol["contratos"].pk, arbol["anio"].pk}
    # "Contratos" es raíz para este usuario y no se revela el id de "Legal".
    contratos = next(c for c in r.data["results"] if c["id"] == arbol["contratos"].pk)
    assert contratos["padre"] is None and contratos["padre_visible"] is None
    assert contratos["nivel_acceso"] == "EDICION" and contratos["compartida"] is False
    r = cliente(de_legal).get(URL, {"raiz": "true"})
    assert [c["id"] for c in r.data["results"]] == [arbol["contratos"].pk]


def test_carpeta_sin_acceso_responde_404(ctx_admin, de_legal, areas, arbol, cliente):
    _acceso(ctx_admin, arbol["contratos"], areas["Legal"])
    c = cliente(de_legal)
    assert c.get(f"{URL}{arbol['rrhh'].pk}/").status_code == 404
    r = c.get(f"{URL}{arbol['anio'].pk}/")
    assert r.status_code == 200
    assert r.data["migas"] == [
        {"id": arbol["contratos"].pk, "nombre": "Contratos"},
        {"id": arbol["anio"].pk, "nombre": "2026"},
    ]


def test_solo_el_administrador_crea_renombra_y_mueve(ctx_admin, de_legal, areas, arbol, cliente):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    c = cliente(de_legal)
    r = c.post(URL, {"nombre": "Nueva", "padre": arbol["legal"].pk}, format="json")
    assert r.status_code == 403 and r.data["codigo"] == "requiere_administrador"
    assert c.post(URL, {"nombre": "Raíz nueva"}, format="json").status_code == 403
    r = c.patch(f"{URL}{arbol['anio'].pk}/", {"nombre": "2027"}, format="json")
    assert r.status_code == 403
    with pytest.raises(SinPermiso):
        services.actualizar_carpeta(Contexto(actor=de_legal), arbol["anio"], padre=arbol["legal"])


def test_nombre_duplicado_en_el_mismo_nivel(ctx_admin, arbol):
    with pytest.raises(Conflicto):
        services.crear_carpeta(ctx_admin, nombre="legal")
    services.crear_carpeta(ctx_admin, nombre="Legal", padre=arbol["rrhh"])  # otro nivel: permitido


def test_mover_carpeta_actualiza_el_subarbol(ctx_admin, arbol):
    services.actualizar_carpeta(ctx_admin, arbol["contratos"], padre=arbol["rrhh"])
    anio = Carpeta.objects.get(pk=arbol["anio"].pk)
    assert anio.ruta == f"/{arbol['rrhh'].pk}/{arbol['contratos'].pk}/{anio.pk}/"
    assert anio.profundidad == 2
    assert EventoAuditoria.objects.filter(accion=acciones.CARPETA_MOVIDA).exists()


def test_no_se_mueve_dentro_de_si_misma(ctx_admin, arbol):
    with pytest.raises(ErrorNegocio) as exc:
        services.actualizar_carpeta(ctx_admin, arbol["legal"], padre=arbol["anio"])
    assert exc.value.codigo == "movimiento_circular"


def test_eliminar_solo_admin_y_vacia(ctx_admin, de_legal, areas, arbol, cliente, admin):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    assert cliente(de_legal).delete(f"{URL}{arbol['anio'].pk}/").status_code == 403
    c = cliente(admin)
    r = c.delete(f"{URL}{arbol['legal'].pk}/")
    assert r.status_code == 409 and r.data["codigo"] == "carpeta_no_vacia"
    assert c.delete(f"{URL}{arbol['anio'].pk}/").status_code == 204


# ------------------------------------------------------- configuración del acceso
def test_configurar_acceso_y_cambios_auditados(admin, areas, arbol, cliente):
    c = cliente(admin)
    r = c.put(f"{URL}{arbol['legal'].pk}/acceso/", {
        "areas": [areas["Legal"].pk, areas["RRHH"].pk], "compartida": False, "motivo": "Equipo legal",
    }, format="json")
    assert r.status_code == 200, r.data
    assert {a["nombre"] for a in r.data["areas"]} == {"Legal", "RRHH"}

    r = c.get(f"{URL}{arbol['anio'].pk}/acceso/")
    assert r.data["areas"] == [] and r.data["compartida"] is False
    assert {(h["area"]["nombre"], h["desde"]["nombre"]) for h in r.data["areas_heredadas"]} == {
        ("Legal", "Legal"), ("RRHH", "Legal"),
    }

    c.put(f"{URL}{arbol['legal'].pk}/acceso/", {"areas": [areas["Legal"].pk], "compartida": True}, format="json")
    assert c.get(f"{URL}{arbol['anio'].pk}/acceso/").data["compartida_heredada_de"] == {
        "id": arbol["legal"].pk, "nombre": "Legal",
    }

    eventos = EventoAuditoria.objects.filter(accion=acciones.ACCESO_CARPETA_CAMBIADO).order_by("secuencia")
    assert [(e.datos["antes"]["areas_nombres"], e.datos["despues"]["areas_nombres"]) for e in eventos] == [
        ([], ["Legal", "RRHH"]), (["Legal", "RRHH"], ["Legal"]),
    ]
    assert eventos[1].datos["despues"]["compartida"] is True
    assert eventos[0].datos["motivo"] == "Equipo legal" and eventos[0].actor == admin


def test_guardar_lo_mismo_no_genera_evento(ctx_admin, areas, arbol):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    assert EventoAuditoria.objects.filter(accion=acciones.ACCESO_CARPETA_CAMBIADO).count() == 1


def test_no_se_asignan_areas_desactivadas(ctx_admin, areas, arbol):
    Area.objects.filter(pk=areas["RRHH"].pk).update(activa=False)
    with pytest.raises(ErrorNegocio) as exc:
        _acceso(ctx_admin, arbol["legal"], Area.objects.get(pk=areas["RRHH"].pk))
    assert exc.value.codigo == "area_inactiva"


def test_acceso_solo_para_administradores(ctx_admin, de_legal, areas, arbol, cliente):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    c = cliente(de_legal)
    assert c.get(f"{URL}{arbol['legal'].pk}/acceso/").status_code == 403
    r = c.put(f"{URL}{arbol['legal'].pk}/acceso/", {"areas": [], "compartida": True}, format="json")
    assert r.status_code == 403


def test_el_arbol_muestra_las_areas_solo_al_administrador(ctx_admin, admin, de_legal, areas, arbol, cliente):
    _acceso(ctx_admin, arbol["legal"], areas["Legal"])
    datos = {c["id"]: c for c in cliente(admin).get(f"{URL}arbol/").data}
    assert datos[arbol["legal"].pk]["areas"] == [{"id": areas["Legal"].pk, "nombre": "Legal", "nombre_completo": "Legal"}]
    assert datos[arbol["anio"].pk]["areas"] == []
    assert all("areas" not in c for c in cliente(de_legal).get(f"{URL}arbol/").data)
