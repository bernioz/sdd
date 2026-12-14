import time

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.usuarios.autenticacion import CLAVE_PREAUTH
from apps.usuarios.models import Rol
from conftest import PASSWORD, codigo_enviado

pytestmark = pytest.mark.django_db
LOGIN = "/api/v1/auth/login/"
SESION = "/api/v1/auth/sesion/"
VERIFICAR = "/api/v1/auth/2fa/verificar/"
REENVIAR = "/api/v1/auth/2fa/reenviar/"


def _login(c, usuario, password=PASSWORD):
    return c.post(LOGIN, {"email": usuario.email, "password": password}, format="json")


def _verificar(c, codigo):
    return c.post(VERIFICAR, {"codigo": codigo}, format="json")


# ------------------------------------------------- 2FA por correo para todos --
@pytest.mark.parametrize("rol", [Rol.ADMIN, Rol.FIRMANTE_FEA, Rol.FIRMANTE_FES, Rol.USUARIO])
def test_todos_los_perfiles_reciben_codigo_por_correo(crear_usuario, api, rol):
    u = crear_usuario(rol=rol, email="persona@ejemplo.cl")
    r = _login(api, u)
    assert r.status_code == 200
    assert r.data["estado"] == "requiere_2fa" and r.data["usuario"] is None
    assert r.data["correo"] == "pe•••••@ejemplo.cl"
    # La contraseña sola NO inicia sesión.
    assert api.get(SESION).data["autenticado"] is False
    assert api.get("/api/v1/carpetas/").status_code == 401
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [u.email]
    assert codigo_enviado(u) in mail.outbox[0].body
    assert EventoAuditoria.objects.filter(accion=acciones.MFA_CODIGO_ENVIADO, actor=u).exists()

    r = _verificar(api, codigo_enviado(u))
    assert r.status_code == 200 and r.data["estado"] == "autenticado"
    assert api.get(SESION).data["usuario"]["email"] == u.email
    assert api.get("/api/v1/carpetas/").status_code == 200
    assert EventoAuditoria.objects.filter(accion=acciones.LOGIN_EXITOSO, actor=u).exists()


def test_el_codigo_sirve_una_sola_vez(usuario, api):
    _login(api, usuario)
    codigo = codigo_enviado(usuario)
    assert _verificar(api, codigo).status_code == 200
    from django_otp.plugins.otp_email.models import EmailDevice
    assert not EmailDevice.objects.get(user=usuario).verify_token(codigo)


def test_reenviar_codigo_invalida_el_anterior(usuario, api, settings):
    _login(api, usuario)
    anterior = codigo_enviado(usuario)
    r = api.post(REENVIAR)
    assert r.status_code == 200 and r.data["correo"]
    assert len(mail.outbox) == 2
    nuevo = codigo_enviado(usuario)
    if nuevo != anterior:  # muy improbable que coincidan
        assert _verificar(api, anterior).status_code == 400
    assert _verificar(api, nuevo).status_code == 200


def test_reenviar_exige_esperar(usuario, api, settings):
    settings.MFA_ESPERA_REENVIO_SEGUNDOS = 30
    _login(api, usuario)
    r = api.post(REENVIAR)
    assert r.status_code == 429 and r.data["codigo"] == "espera_reenvio"
    assert len(mail.outbox) == 1


def test_reenviar_sin_login_previo(api):
    r = api.post(REENVIAR)
    assert r.status_code == 401 and r.data["codigo"] == "preautenticacion_expirada"


def test_codigo_incorrecto_y_bloqueo_por_intentos(usuario, api, settings):
    settings.MFA_MAX_INTENTOS = 3
    _login(api, usuario)
    codigo = codigo_enviado(usuario)
    malo = "000000" if codigo != "000000" else "999999"
    for restantes in (2, 1):
        r = _verificar(api, malo)
        assert r.status_code == 400 and r.data["codigo"] == "codigo_invalido"
        assert r.data["detalles"]["intentos_restantes"] == restantes
    r = _verificar(api, malo)
    assert r.status_code == 401 and r.data["codigo"] == "mfa_bloqueado"
    # Ni siquiera el código correcto sirve: hay que volver a empezar.
    r = _verificar(api, codigo)
    assert r.status_code == 401 and r.data["codigo"] == "preautenticacion_expirada"
    assert EventoAuditoria.objects.filter(accion=acciones.MFA_FALLIDO).count() == 3


def test_preautenticacion_vence(usuario, api):
    _login(api, usuario)
    sesion = api.session
    datos = sesion[CLAVE_PREAUTH]
    datos["exp"] = time.time() - 1
    sesion[CLAVE_PREAUTH] = datos
    sesion.save()
    r = _verificar(api, codigo_enviado(usuario))
    assert r.data["codigo"] == "preautenticacion_expirada"


def test_codigo_con_formato_invalido(usuario, api):
    _login(api, usuario)
    r = _verificar(api, "12ab")
    assert r.status_code == 400 and r.data["detalles"]["codigo"] == ["El código debe tener 6 dígitos."]


def test_sesion_sin_verificar_es_rechazada(usuario, cliente_sin_verificar):
    r = cliente_sin_verificar(usuario).get("/api/v1/carpetas/")
    assert r.status_code == 403 and r.data["codigo"] == "mfa_requerido"


def test_password_temporal_obliga_a_cambiarla(admin, cliente):
    r = cliente(admin).post("/api/v1/usuarios/", {
        "email": "temporal@ejemplo.cl", "nombre": "T", "password_temporal": "Temporal-2026!x",
    }, format="json")
    assert r.status_code == 201
    c = APIClient()
    assert c.post(LOGIN, {"email": "temporal@ejemplo.cl", "password": "Temporal-2026!x"}, format="json").status_code == 200
    from apps.usuarios.models import Usuario
    assert _verificar(c, codigo_enviado(Usuario.objects.get(email="temporal@ejemplo.cl"))).status_code == 200
    r = c.get("/api/v1/carpetas/")
    assert r.status_code == 403 and r.data["codigo"] == "debe_cambiar_password"
    r = c.post("/api/v1/auth/cambiar-password/", {"actual": "Temporal-2026!x", "nueva": "Otra-Clave#2026"}, format="json")
    assert r.status_code == 200 and r.data["debe_cambiar_password"] is False
    assert c.get("/api/v1/carpetas/").status_code == 200  # la sesión sigue válida


def test_login_fallido_mensaje_generico_y_auditado(usuario, api):
    r = _login(api, usuario, "incorrecta")
    assert r.status_code == 401
    assert r.data == {"codigo": "autenticacion_fallida", "mensaje": "Correo o contraseña incorrectos.", "detalles": {}}
    r2 = api.post(LOGIN, {"email": "noexiste@ejemplo.cl", "password": "x"}, format="json")
    assert r2.data["mensaje"] == r.data["mensaje"]
    assert EventoAuditoria.objects.filter(accion=acciones.LOGIN_FALLIDO).count() == 2


def test_limite_de_intentos_de_login(usuario, api):
    for _ in range(10):
        _login(api, usuario, "incorrecta")
    r = _login(api, usuario)
    assert r.status_code == 429
    assert r.data["codigo"] == "demasiados_intentos"


def test_restablecer_password_cierra_sesiones(admin, usuario, cliente):
    c = cliente(usuario)
    r = cliente(admin).post(
        f"/api/v1/usuarios/{usuario.pk}/restablecer-password/", {"password_temporal": "Nueva-Temporal#26"}, format="json"
    )
    assert r.status_code == 200
    assert c.get("/api/v1/carpetas/").status_code == 401


def test_logout(usuario, cliente_verificado):
    api = cliente_verificado(usuario)
    assert api.get(SESION).data["autenticado"] is True
    assert api.post("/api/v1/auth/logout/").status_code == 204
    assert api.get(SESION).data["autenticado"] is False


def test_login_exige_csrf(usuario):
    c = APIClient(enforce_csrf_checks=True)
    r = _login(c, usuario)
    assert r.status_code == 403 and r.json()["codigo"] == "csrf_invalido"
    c.get(SESION)  # entrega la cookie CSRF
    token = c.cookies["sdd_csrftoken"].value
    r = c.post(LOGIN, {"email": usuario.email, "password": PASSWORD}, format="json", HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 200


# ---------------------------------------------------- código fijo de desarrollo --
def test_codigo_fijo_dev_funciona_solo_con_debug(usuario, api, settings):
    settings.MFA_CODIGO_FIJO_DEV = "111111"
    settings.DEBUG = True
    _login(api, usuario)
    assert "111111" in mail.outbox[0].body
    r = _verificar(api, "111111")
    assert r.status_code == 200 and r.data["estado"] == "autenticado"


def test_codigo_fijo_dev_se_ignora_sin_debug(usuario, api, settings):
    settings.MFA_CODIGO_FIJO_DEV = "111111"
    settings.DEBUG = False
    _login(api, usuario)
    if codigo_enviado(usuario) == "111111":  # coincidencia aleatoria (1 en un millón)
        pytest.skip("El código aleatorio coincidió con el fijo.")
    r = _verificar(api, "111111")
    assert r.status_code == 400 and r.data["codigo"] == "codigo_invalido"
