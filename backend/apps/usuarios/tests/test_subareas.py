"""S-162: subáreas de un solo nivel; el área principal ve las carpetas de sus subáreas."""
import pytest

from apps.carpetas import services as carpetas
from apps.carpetas.acceso import ResolutorAcceso
from apps.carpetas.models import NivelAcceso
from apps.core.errores import ErrorNegocio
from apps.usuarios import services
from apps.usuarios.models import Area

pytestmark = pytest.mark.django_db


def test_crear_subarea_por_api(admin, cliente):
    c = cliente(admin)
    finanzas = c.post("/api/v1/areas/", {"nombre": "Finanzas"}, format="json").data
    r = c.post("/api/v1/areas/", {"nombre": "Contabilidad", "padre": finanzas["id"]}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["padre"] == finanzas["id"] and r.data["nombre_completo"] == "Finanzas › Contabilidad"
    lista = {a["nombre"]: a for a in c.get("/api/v1/areas/").data["results"]}
    assert lista["Finanzas"]["subareas"] == 1


def test_un_solo_nivel_y_sin_ciclos(ctx_admin):
    finanzas = services.crear_area(ctx_admin, nombre="Finanzas")
    conta = services.crear_area(ctx_admin, nombre="Contabilidad", padre=finanzas)
    with pytest.raises(ErrorNegocio) as e:
        services.crear_area(ctx_admin, nombre="Tesorería", padre=conta)
    assert e.value.codigo == "subarea_anidada"
    with pytest.raises(ErrorNegocio):  # un área con subáreas no puede pasar a ser subárea
        services.actualizar_area(ctx_admin, finanzas, padre=services.crear_area(ctx_admin, nombre="Legal"))
    with pytest.raises(ErrorNegocio):
        services.actualizar_area(ctx_admin, finanzas, padre=finanzas)


def test_no_se_crea_bajo_un_area_desactivada(ctx_admin):
    vieja = services.crear_area(ctx_admin, nombre="Vieja")
    services.actualizar_area(ctx_admin, vieja, activa=False)
    with pytest.raises(ErrorNegocio):
        services.crear_area(ctx_admin, nombre="Nueva", padre=vieja)


def test_area_principal_ve_carpetas_de_sus_subareas(ctx_admin, crear_usuario):
    finanzas = services.crear_area(ctx_admin, nombre="Finanzas")
    conta = services.crear_area(ctx_admin, nombre="Contabilidad", padre=finanzas)
    de_finanzas = carpetas.crear_carpeta(ctx_admin, nombre="Presupuesto")
    de_conta = carpetas.crear_carpeta(ctx_admin, nombre="Balances")
    carpetas.configurar_acceso(ctx_admin, de_finanzas, areas=[finanzas], compartida=False)
    carpetas.configurar_acceso(ctx_admin, de_conta, areas=[conta], compartida=False)

    jefe = ResolutorAcceso(crear_usuario(area=finanzas))
    assert jefe.nivel(de_finanzas) != NivelAcceso.SIN_ACCESO
    assert jefe.nivel(de_conta) != NivelAcceso.SIN_ACCESO
    contador = ResolutorAcceso(crear_usuario(area=conta))
    assert contador.nivel(de_conta) != NivelAcceso.SIN_ACCESO
    assert contador.nivel(de_finanzas) == NivelAcceso.SIN_ACCESO

    # Una subárea desactivada deja de dar acceso también al área principal.
    services.actualizar_area(ctx_admin, conta, activa=False)
    assert ResolutorAcceso(crear_usuario(area=finanzas)).nivel(de_conta) == NivelAcceso.SIN_ACCESO
    assert Area.objects.get(pk=conta.pk).nombre_completo == "Finanzas › Contabilidad"


def test_nombre_se_repite_solo_bajo_areas_distintas(ctx_admin):
    """S-164: único entre principales y dentro de cada área; repetible bajo áreas distintas."""
    from apps.core.errores import Conflicto

    finanzas = services.crear_area(ctx_admin, nombre="Finanzas")
    legal = services.crear_area(ctx_admin, nombre="Legal")
    services.crear_area(ctx_admin, nombre="Administración", padre=finanzas)
    otra = services.crear_area(ctx_admin, nombre="administración", padre=legal)  # otra área: se permite
    with pytest.raises(Conflicto):
        services.crear_area(ctx_admin, nombre="ADMINISTRACIÓN", padre=finanzas)
    with pytest.raises(Conflicto):
        services.crear_area(ctx_admin, nombre="finanzas")  # entre principales sigue siendo único
    services.crear_area(ctx_admin, nombre="Administración")  # principal con el mismo nombre que subáreas: sí
    with pytest.raises(Conflicto):  # mover la de Legal a Finanzas chocaría
        services.actualizar_area(ctx_admin, otra, padre=finanzas)
