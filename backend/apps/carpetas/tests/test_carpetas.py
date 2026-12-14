import pytest

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas import services
from apps.carpetas.acceso import ResolutorAcceso
from apps.carpetas.models import Carpeta, NivelAcceso, PermisoCarpeta
from apps.core.contexto import Contexto
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso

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


def _dar(ctx, carpeta, usuario, nivel):
    services.asignar_permisos(ctx, carpeta, [{"usuario": usuario, "nivel": nivel}])


def test_rutas_materializadas(arbol):
    assert arbol["anio"].ruta == f"/{arbol['legal'].pk}/{arbol['contratos'].pk}/{arbol['anio'].pk}/"
    assert arbol["anio"].profundidad == 2


# ------------------------------------------------------------ herencia (RN-11)
def test_sin_permisos_no_ve_nada(usuario, arbol):
    r = ResolutorAcceso(usuario)
    assert r.ids_visibles() == set()
    assert r.nivel(arbol["legal"]) == S


def test_permiso_se_hereda_a_subcarpetas(ctx_admin, usuario, arbol):
    _dar(ctx_admin, arbol["legal"], usuario, L)
    r = ResolutorAcceso(usuario)
    assert r.ids_visibles() == {arbol["legal"].pk, arbol["contratos"].pk, arbol["anio"].pk}
    assert r.nivel_y_origen(arbol["anio"]) == (L, arbol["legal"].pk)


def test_sin_acceso_explicito_corta_la_herencia(ctx_admin, usuario, arbol):
    _dar(ctx_admin, arbol["legal"], usuario, E)
    _dar(ctx_admin, arbol["contratos"], usuario, S)
    r = ResolutorAcceso(usuario)
    assert r.ids_visibles() == {arbol["legal"].pk}
    assert r.nivel(arbol["anio"]) == S


def test_permiso_mas_cercano_prevalece(ctx_admin, usuario, arbol):
    _dar(ctx_admin, arbol["legal"], usuario, L)
    _dar(ctx_admin, arbol["anio"], usuario, E)
    r = ResolutorAcceso(usuario)
    assert r.nivel(arbol["contratos"]) == L
    assert r.nivel(arbol["anio"]) == E


def test_administrador_ve_todo(admin, arbol):
    r = ResolutorAcceso(admin)
    assert r.ids_visibles() is None
    assert all(r.nivel(c) == E for c in arbol.values())


def test_usuario_inactivo_no_tiene_acceso(ctx_admin, usuario, arbol):
    _dar(ctx_admin, arbol["legal"], usuario, E)
    usuario.is_active = False
    assert ResolutorAcceso(usuario).nivel(arbol["legal"]) == S


# --------------------------------------------------------------------- API
def test_listado_solo_carpetas_visibles(ctx_admin, usuario, arbol, cliente):
    _dar(ctx_admin, arbol["contratos"], usuario, L)
    r = cliente(usuario).get(URL)
    assert r.status_code == 200
    assert {c["id"] for c in r.data["results"]} == {arbol["contratos"].pk, arbol["anio"].pk}
    # "Contratos" es raíz para este usuario y no se revela el id de "Legal".
    contratos = next(c for c in r.data["results"] if c["id"] == arbol["contratos"].pk)
    assert contratos["padre"] is None and contratos["padre_visible"] is None
    assert contratos["nivel_acceso"] == "LECTURA"
    r = cliente(usuario).get(URL, {"raiz": "true"})
    assert [c["id"] for c in r.data["results"]] == [arbol["contratos"].pk]


def test_carpeta_sin_acceso_responde_404(ctx_admin, usuario, arbol, cliente):
    _dar(ctx_admin, arbol["contratos"], usuario, L)
    c = cliente(usuario)
    assert c.get(f"{URL}{arbol['rrhh'].pk}/").status_code == 404
    r = c.get(f"{URL}{arbol['anio'].pk}/")
    assert r.status_code == 200
    assert r.data["migas"] == [
        {"id": arbol["contratos"].pk, "nombre": "Contratos"},
        {"id": arbol["anio"].pk, "nombre": "2026"},
    ]


def test_crear_carpetas_segun_nivel(ctx_admin, usuario, arbol, cliente):
    c = cliente(usuario)
    r = c.post(URL, {"nombre": "Raíz nueva"}, format="json")
    assert r.status_code == 403
    _dar(ctx_admin, arbol["legal"], usuario, L)
    r = c.post(URL, {"nombre": "Nueva", "padre": arbol["legal"].pk}, format="json")
    assert r.status_code == 403 and r.data["codigo"] == "requiere_edicion"
    _dar(ctx_admin, arbol["legal"], usuario, E)
    r = c.post(URL, {"nombre": "Nueva", "padre": arbol["contratos"].pk}, format="json")
    assert r.status_code == 201 and r.data["nivel_acceso"] == "EDICION"
    # Carpeta padre sin acceso: 404, no se revela que existe.
    r = c.post(URL, {"nombre": "X", "padre": arbol["rrhh"].pk}, format="json")
    assert r.status_code == 404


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


def test_mover_requiere_edicion_en_destino(ctx_admin, usuario, arbol):
    _dar(ctx_admin, arbol["legal"], usuario, E)
    _dar(ctx_admin, arbol["rrhh"], usuario, L)
    with pytest.raises(SinPermiso):
        services.actualizar_carpeta(Contexto(actor=usuario), arbol["anio"], padre=arbol["rrhh"])


def test_eliminar_solo_admin_y_vacia(ctx_admin, usuario, arbol, cliente, admin):
    _dar(ctx_admin, arbol["legal"], usuario, E)
    assert cliente(usuario).delete(f"{URL}{arbol['anio'].pk}/").status_code == 403
    c = cliente(admin)
    r = c.delete(f"{URL}{arbol['legal'].pk}/")
    assert r.status_code == 409 and r.data["codigo"] == "carpeta_no_vacia"
    assert c.delete(f"{URL}{arbol['anio'].pk}/").status_code == 204


# ------------------------------------------------------- matriz de permisos
def test_matriz_y_cambios_auditados(admin, usuario, crear_usuario, arbol, cliente):
    otro = crear_usuario()
    c = cliente(admin)
    r = c.put(f"{URL}{arbol['legal'].pk}/permisos/", {
        "cambios": [{"usuario": usuario.pk, "nivel": "EDICION"}, {"usuario": otro.pk, "nivel": "LECTURA"}],
        "motivo": "Equipo legal",
    }, format="json")
    assert r.status_code == 200, r.data

    r = c.get(f"{URL}{arbol['anio'].pk}/matriz/")
    filas = {f["usuario"]["id"]: f for f in r.data}
    assert filas[usuario.pk]["nivel_efectivo"] == "EDICION"
    assert filas[usuario.pk]["nivel_explicito"] is None
    assert filas[usuario.pk]["heredado_de"] == {"id": arbol["legal"].pk, "nombre": "Legal"}
    assert filas[admin.pk]["por_rol_administrador"] is True

    # Quitar el permiso explícito (nivel null) vuelve a heredar.
    c.put(f"{URL}{arbol['legal'].pk}/permisos/", {"cambios": [{"usuario": otro.pk, "nivel": None}]}, format="json")
    assert not PermisoCarpeta.objects.filter(usuario=otro).exists()

    eventos = EventoAuditoria.objects.filter(accion=acciones.PERMISO_CARPETA_CAMBIADO).order_by("secuencia")
    assert [(e.datos["usuario_id"], e.datos["antes"], e.datos["despues"]) for e in eventos] == [
        (usuario.pk, None, "EDICION"), (otro.pk, None, "LECTURA"), (otro.pk, "LECTURA", None),
    ]
    assert eventos[0].datos["motivo"] == "Equipo legal" and eventos[0].actor == admin


def test_reasignar_el_mismo_nivel_no_genera_evento(ctx_admin, usuario, arbol):
    _dar(ctx_admin, arbol["legal"], usuario, L)
    _dar(ctx_admin, arbol["legal"], usuario, L)
    assert EventoAuditoria.objects.filter(accion=acciones.PERMISO_CARPETA_CAMBIADO).count() == 1


def test_matriz_solo_para_administradores(ctx_admin, usuario, arbol, cliente):
    _dar(ctx_admin, arbol["legal"], usuario, E)
    c = cliente(usuario)
    assert c.get(f"{URL}{arbol['legal'].pk}/matriz/").status_code == 403
    r = c.put(f"{URL}{arbol['legal'].pk}/permisos/", {"cambios": [{"usuario": usuario.pk, "nivel": "EDICION"}]}, format="json")
    assert r.status_code == 403


def test_no_se_asignan_permisos_a_administradores(ctx_admin, admin, arbol):
    with pytest.raises(ErrorNegocio) as exc:
        _dar(ctx_admin, arbol["legal"], admin, L)
    assert exc.value.codigo == "usuario_es_admin"


def test_permisos_de_un_usuario(admin, ctx_admin, usuario, arbol, cliente):
    _dar(ctx_admin, arbol["legal"], usuario, L)
    _dar(ctx_admin, arbol["rrhh"], usuario, E)
    r = cliente(admin).get(f"/api/v1/usuarios/{usuario.pk}/permisos-carpetas/")
    assert r.status_code == 200
    assert {(p["carpeta_nombre"], p["nivel"]) for p in r.data["results"]} == {("Legal", "LECTURA"), ("RRHH", "EDICION")}
