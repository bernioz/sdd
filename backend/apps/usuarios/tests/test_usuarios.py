import pytest
from django.db import IntegrityError, transaction

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.core.contexto import Contexto
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso
from apps.usuarios import services
from apps.usuarios.models import DesignacionFirmanteFEA, Rol, Usuario

pytestmark = pytest.mark.django_db
URL = "/api/v1/usuarios/"


# ------------------------------------------- Perfiles (decisión del usuario, S-126)
def test_perfiles_y_permisos_derivados(crear_usuario):
    admin = crear_usuario(rol=Rol.ADMIN)
    fes = crear_usuario(rol=Rol.FIRMANTE_FES)
    normal = crear_usuario(rol=Rol.USUARIO)
    assert not admin.es_firmante_autorizado and admin.puede_ver_directorio
    assert fes.es_firmante_autorizado and not fes.es_firmante_fea and fes.puede_ver_directorio  # S-150
    assert not normal.es_firmante_autorizado and not normal.puede_ver_directorio
    assert all(u.requiere_2fa for u in (admin, fes, normal))


def test_bd_impide_dos_perfiles_firmante_fea_activos(crear_usuario):
    crear_usuario(rol=Rol.FIRMANTE_FEA)
    with pytest.raises(IntegrityError), transaction.atomic():
        crear_usuario(rol=Rol.FIRMANTE_FEA)


def test_asignar_perfil_fea_designa_y_degrada_al_anterior(ctx_admin, crear_usuario):
    primero = services.crear_usuario(ctx_admin, email="p@ejemplo.cl", nombre="P", password_temporal="Temporal-2026!x", rol=Rol.FIRMANTE_FEA)
    assert primero.rol == Rol.FIRMANTE_FEA
    segundo = crear_usuario(rol=Rol.FIRMANTE_FES)
    with pytest.raises(Conflicto) as exc:
        services.actualizar_usuario(ctx_admin, segundo, rol=Rol.FIRMANTE_FEA)
    assert exc.value.codigo == "requiere_confirmar_reasignacion"
    services.actualizar_usuario(ctx_admin, segundo, rol=Rol.FIRMANTE_FEA, confirmar_reasignacion=True)
    primero.refresh_from_db(), segundo.refresh_from_db()
    assert segundo.es_firmante_fea and primero.rol == Rol.FIRMANTE_FES
    assert DesignacionFirmanteFEA.objects.get(vigente=True).usuario == segundo


def test_quitar_perfil_fea_cierra_la_designacion(ctx_admin, crear_usuario):
    u = crear_usuario()
    services.designar_firmante_fea(ctx_admin, u)
    services.actualizar_usuario(ctx_admin, u, rol=Rol.USUARIO)
    u.refresh_from_db()
    assert u.rol == Rol.USUARIO
    assert not DesignacionFirmanteFEA.objects.filter(vigente=True).exists()


def test_un_administrador_no_puede_ser_firmante_fea(ctx_admin, crear_usuario):
    with pytest.raises(ErrorNegocio) as exc:
        services.designar_firmante_fea(ctx_admin, crear_usuario(rol=Rol.ADMIN))
    assert exc.value.codigo == "admin_no_firma"


def test_api_cambia_perfil_y_area(admin, usuario, ctx_admin, cliente):
    area = services.crear_area(ctx_admin, nombre="Finanzas")
    r = cliente(admin).patch(f"{URL}{usuario.pk}/", {"rol": "FIRMANTE_FES", "area": area.pk}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["rol"] == "FIRMANTE_FES" and r.data["rol_etiqueta"] == "Firmante FES"
    assert r.data["area"]["nombre"] == "Finanzas"
    assert r.data["es_firmante_autorizado"] is True


def test_reactivar_ex_firmante_fea_con_otro_designado_vuelve_como_fes(ctx_admin, crear_usuario):
    primero, segundo = crear_usuario(nombre="Primero"), crear_usuario(nombre="Segundo")
    services.designar_firmante_fea(ctx_admin, primero)
    services.desactivar_usuario(ctx_admin, primero)
    services.designar_firmante_fea(ctx_admin, segundo, confirmar_reasignacion=True)
    services.activar_usuario(ctx_admin, primero)
    primero.refresh_from_db()
    assert primero.is_active and primero.rol == Rol.FIRMANTE_FES


# --------------------------------------------------------------------- Áreas
def test_areas_crud_y_auditoria(admin, cliente):
    c = cliente(admin)
    r = c.post("/api/v1/areas/", {"nombre": "Legal"}, format="json")
    assert r.status_code == 201, r.data
    assert c.post("/api/v1/areas/", {"nombre": "legal"}, format="json").status_code == 409
    r = c.patch(f"/api/v1/areas/{r.data['id']}/", {"activa": False}, format="json")
    assert r.status_code == 200 and r.data["activa"] is False
    assert EventoAuditoria.objects.filter(accion=acciones.AREA_CREADA).count() == 1
    assert EventoAuditoria.objects.filter(accion=acciones.AREA_ACTUALIZADA).count() == 1


def test_no_se_asigna_un_area_inactiva(ctx_admin, usuario):
    area = services.crear_area(ctx_admin, nombre="Vieja")
    services.actualizar_area(ctx_admin, area, activa=False)
    with pytest.raises(ErrorNegocio):
        services.actualizar_usuario(ctx_admin, usuario, area=area)


@pytest.mark.parametrize("rol,puede", [
    (Rol.ADMIN, True), (Rol.FIRMANTE_FEA, True), (Rol.FIRMANTE_FES, True), (Rol.USUARIO, False),
])
def test_directorio_solo_admin_y_firmantes(crear_usuario, cliente, rol, puede):
    crear_usuario(rol=Rol.ADMIN)  # que siempre haya un administrador
    u = crear_usuario(rol=rol)
    r = cliente(u).get("/api/v1/directorio/")
    assert r.status_code == (200 if puede else 403)
    if puede:
        fila = r.data["results"][0]
        assert "email" in fila and "area" in fila
    # Las áreas se leen con el mismo permiso; escribirlas es solo del administrador.
    assert cliente(u).get("/api/v1/areas/").status_code == (200 if puede else 403)
    if rol in (Rol.FIRMANTE_FEA, Rol.FIRMANTE_FES):
        assert cliente(u).post("/api/v1/areas/", {"nombre": "X"}, format="json").status_code == 403


def test_aprobador_se_asigna_a_ambos_roles(ctx_admin, crear_usuario):
    for rol in (Rol.ADMIN, Rol.USUARIO):
        u = services.actualizar_usuario(ctx_admin, crear_usuario(rol=rol), es_aprobador=True)
        assert u.es_aprobador and "aprobador" in u.permisos


# ------------------------------------------------------------ gestión (HU-01)
def test_admin_crea_usuario_con_password_temporal(admin, cliente):
    r = cliente(admin).post(URL, {
        "email": "Nuevo@Ejemplo.cl", "nombre": "Nuevo", "rol": "USUARIO",
        "es_aprobador": True, "password_temporal": "Temporal-2026!x",
    }, format="json")
    assert r.status_code == 201, r.data
    assert r.data["email"] == "nuevo@ejemplo.cl"
    assert r.data["debe_cambiar_password"] is True
    assert "password" not in r.data and "password_temporal" not in r.data
    evento = EventoAuditoria.objects.get(accion=acciones.USUARIO_CREADO)
    assert evento.actor == admin and evento.objeto_id == str(r.data["id"])


def test_email_duplicado_sin_distinguir_mayusculas(admin, usuario, cliente):
    r = cliente(admin).post(URL, {
        "email": usuario.email.upper(), "nombre": "X", "password_temporal": "Temporal-2026!x",
    }, format="json")
    assert r.status_code == 409 and r.data["codigo"] == "email_duplicado"


def test_password_debil_rechazada_en_espanol(admin, cliente):
    r = cliente(admin).post(URL, {"email": "a@b.cl", "nombre": "A", "password_temporal": "123"}, format="json")
    assert r.status_code == 400
    assert r.data["codigo"] == "validacion"
    assert "password_temporal" in r.data["detalles"]


def test_usuarios_solo_para_administradores(usuario, cliente, api):
    assert api.get(URL).status_code == 401
    r = cliente(usuario).get(URL)
    assert r.status_code == 403 and r.data["codigo"] == "requiere_administrador"


def test_cambios_quedan_auditados_con_antes_y_despues(ctx_admin, usuario):
    services.actualizar_usuario(ctx_admin, usuario, es_aprobador=True, nombre="Ana María")
    evento = EventoAuditoria.objects.get(accion=acciones.USUARIO_ACTUALIZADO)
    assert evento.datos["cambios"] == {
        "es_aprobador": {"antes": False, "despues": True},
        "nombre": {"antes": "Ana", "despues": "Ana María"},
    }


def test_desactivar_corta_la_sesion_y_conserva_historial(admin, usuario, cliente, api):
    from conftest import PASSWORD

    sesion_usuario = cliente(usuario)
    assert sesion_usuario.get("/api/v1/carpetas/").status_code == 200

    r = cliente(admin).post(f"{URL}{usuario.pk}/desactivar/", {"motivo": "Dejó la empresa"}, format="json")
    assert r.status_code == 200 and r.data["activo"] is False
    assert sesion_usuario.get("/api/v1/carpetas/").status_code == 401
    r = api.post("/api/v1/auth/login/", {"email": usuario.email, "password": PASSWORD}, format="json")
    assert r.status_code == 401
    assert Usuario.objects.filter(pk=usuario.pk).exists()
    assert EventoAuditoria.objects.filter(accion=acciones.USUARIO_DESACTIVADO, objeto_id=str(usuario.pk)).exists()


def test_protege_al_ultimo_administrador(admin, ctx_admin, crear_usuario):
    with pytest.raises(ErrorNegocio) as exc:
        services.actualizar_usuario(ctx_admin, admin, rol=Rol.USUARIO)
    assert exc.value.codigo == "ultimo_administrador"
    with pytest.raises(ErrorNegocio) as exc:
        services.desactivar_usuario(ctx_admin, admin)
    assert exc.value.codigo == "autodesactivacion"

    otro = crear_usuario(rol=Rol.ADMIN)
    services.desactivar_usuario(Contexto(actor=otro), admin)
    with pytest.raises(ErrorNegocio) as exc:
        services.actualizar_usuario(Contexto(actor=otro), otro, rol=Rol.USUARIO)
    assert exc.value.codigo == "ultimo_administrador"


def test_un_usuario_no_puede_usar_servicios_de_admin(usuario, crear_usuario):
    with pytest.raises(SinPermiso):
        services.actualizar_usuario(Contexto(actor=usuario), crear_usuario(), es_aprobador=True)


# --------------------------------------------------- Firmante FEA único (RN-09)
def test_bd_impide_dos_firmantes_fea_vigentes(crear_usuario):
    DesignacionFirmanteFEA.objects.create(usuario=crear_usuario())
    with pytest.raises(IntegrityError), transaction.atomic():
        DesignacionFirmanteFEA.objects.create(usuario=crear_usuario())


def test_reasignar_firmante_fea_exige_confirmacion(ctx_admin, crear_usuario):
    primero, segundo = crear_usuario(nombre="Primero"), crear_usuario(nombre="Segundo")
    services.designar_firmante_fea(ctx_admin, primero)
    assert primero.es_firmante_fea

    with pytest.raises(Conflicto) as exc:
        services.designar_firmante_fea(ctx_admin, segundo)
    assert exc.value.codigo == "requiere_confirmar_reasignacion"
    assert exc.value.detalles["firmante_actual"]["id"] == primero.pk
    assert primero.es_firmante_fea and not segundo.es_firmante_fea

    services.designar_firmante_fea(ctx_admin, segundo, confirmar_reasignacion=True)
    primero.refresh_from_db()
    assert segundo.es_firmante_fea and not primero.es_firmante_fea and primero.rol == Rol.FIRMANTE_FES
    historial = list(DesignacionFirmanteFEA.objects.order_by("desde"))
    assert [d.usuario for d in historial] == [primero, segundo]
    assert historial[0].hasta is not None and historial[0].revocado_por == ctx_admin.actor
    assert EventoAuditoria.objects.filter(accion=acciones.FIRMANTE_FEA_REVOCADO).count() == 1
    assert EventoAuditoria.objects.filter(accion=acciones.FIRMANTE_FEA_DESIGNADO).count() == 2


def test_api_firmante_fea(admin, crear_usuario, cliente):
    primero, segundo = crear_usuario(), crear_usuario()
    c = cliente(admin)
    assert c.post("/api/v1/firmante-fea/", {"usuario": primero.pk}, format="json").status_code == 200
    r = c.post("/api/v1/firmante-fea/", {"usuario": segundo.pk}, format="json")
    assert r.status_code == 409
    assert r.data["codigo"] == "requiere_confirmar_reasignacion"
    assert primero.email in r.data["mensaje"]
    r = c.post("/api/v1/firmante-fea/", {"usuario": segundo.pk, "confirmar_reasignacion": True}, format="json")
    assert r.status_code == 200
    assert r.data["actual"]["usuario"]["id"] == segundo.pk
    assert len(r.data["historial"]) == 2

    r = c.delete("/api/v1/firmante-fea/", {"motivo": "Certificado vencido"}, format="json")
    assert r.status_code == 200 and r.data["actual"] is None


def test_no_se_designa_firmante_fea_inactivo(ctx_admin, crear_usuario):
    with pytest.raises(ErrorNegocio) as exc:
        services.designar_firmante_fea(ctx_admin, crear_usuario(is_active=False))
    assert exc.value.codigo == "usuario_inactivo"


def test_firmante_fea_desactivado_pierde_el_permiso_efectivo(ctx_admin, crear_usuario):
    firmante = crear_usuario()
    services.designar_firmante_fea(ctx_admin, firmante)
    services.desactivar_usuario(ctx_admin, firmante)
    firmante.refresh_from_db()
    assert firmante.es_firmante_fea is False



def test_cargo_del_usuario_se_crea_y_se_edita(ctx_admin):
    u = services.crear_usuario(ctx_admin, email="cargo@ejemplo.cl", nombre="Ana", password_temporal="Temporal-2026!x",
                               cargo="  Jefa de Finanzas ")
    assert u.cargo == "Jefa de Finanzas"
    u = services.actualizar_usuario(ctx_admin, u, cargo="Secretaria General")
    assert Usuario.objects.get(pk=u.pk).cargo == "Secretaria General"
