"""Recuperar la contraseña olvidada (S-151)."""

import re

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from conftest import PASSWORD

pytestmark = pytest.mark.django_db
SOLICITAR = "/api/v1/auth/recuperar/solicitar/"
REENVIAR = "/api/v1/auth/recuperar/reenviar/"
CONFIRMAR = "/api/v1/auth/recuperar/confirmar/"
NUEVA = "Otra-Clave-Segura-2026"


def _codigo():
    return re.search(r"contraseña .* es: (\d{6})", mail.outbox[-1].body).group(1)


def _confirmar(c, codigo, nueva=NUEVA):
    return c.post(CONFIRMAR, {"codigo": codigo, "nueva": nueva}, format="json")


def test_flujo_completo_y_cierra_las_sesiones_abiertas(usuario, api, cliente):
    abierta = cliente(usuario)
    assert abierta.get("/api/v1/carpetas/").status_code == 200

    r = api.post(SOLICITAR, {"email": "USUARIO@ejemplo.cl"}, format="json")
    assert r.status_code == 200 and "Si el correo corresponde" in r.data["mensaje"]
    assert mail.outbox[-1].to == [usuario.email]
    r = _confirmar(api, _codigo())
    assert r.status_code == 200, r.data

    usuario.refresh_from_db()
    assert usuario.check_password(NUEVA) and not usuario.debe_cambiar_password
    assert abierta.get("/api/v1/carpetas/").status_code == 401  # la sesión vieja quedó invalidada
    assert api.get("/api/v1/auth/sesion/").data["autenticado"] is False  # no inicia sesión solo
    assert mail.outbox[-1].subject == "Tu contraseña fue cambiada"
    assert EventoAuditoria.objects.filter(accion=acciones.PASSWORD_RECUPERADA, actor=usuario).exists()
    # El código sirve una sola vez.
    assert _confirmar(api, "123456").data["codigo"] == "recuperacion_expirada"
    # Y con la contraseña nueva se entra normalmente (sigue pidiendo el código 2FA).
    assert APIClient().post("/api/v1/auth/login/", {"email": usuario.email, "password": NUEVA}, format="json").data["estado"] == "requiere_2fa"


@pytest.mark.parametrize("email", ["nadie@ejemplo.cl", "inactivo@ejemplo.cl"])
def test_no_revela_si_la_cuenta_existe(crear_usuario, usuario, api, email):
    crear_usuario(email="inactivo@ejemplo.cl", is_active=False)
    real = APIClient().post(SOLICITAR, {"email": usuario.email}, format="json")
    mail.outbox.clear()
    r = api.post(SOLICITAR, {"email": email}, format="json")
    assert r.status_code == 200 and r.data == real.data
    assert not mail.outbox
    r = _confirmar(api, "000000")
    assert r.status_code == 400 and r.data["codigo"] == "codigo_invalido"


def test_intentos_limitados_y_codigo_reenviado_reemplaza_al_anterior(usuario, api, settings):
    settings.MFA_MAX_INTENTOS = 3
    api.post(SOLICITAR, {"email": usuario.email}, format="json")
    anterior = _codigo()
    api.post(REENVIAR, format="json")
    nuevo = _codigo()
    if anterior != nuevo:
        assert _confirmar(api, anterior).data["codigo"] == "codigo_invalido"
    else:
        assert _confirmar(api, "999999" if nuevo != "999999" else "888888").data["codigo"] == "codigo_invalido"
    assert _confirmar(api, "000001" if nuevo != "000001" else "000002").data["codigo"] == "codigo_invalido"
    r = _confirmar(api, "000003" if nuevo != "000003" else "000004")
    assert r.status_code == 401 and r.data["codigo"] == "recuperacion_bloqueada"
    assert _confirmar(api, nuevo).data["codigo"] == "recuperacion_expirada"
    usuario.refresh_from_db()
    assert usuario.check_password(PASSWORD)


def test_codigo_vencido_y_contrasena_debil(usuario, api, settings):
    api.post(SOLICITAR, {"email": usuario.email}, format="json")
    codigo = _codigo()
    r = _confirmar(api, codigo, nueva="123")
    assert r.status_code == 400 and r.data["codigo"] == "password_invalida"

    settings.MFA_CODIGO_SEGUNDOS = -1  # el siguiente código nace vencido
    api.post(REENVIAR, format="json")
    assert _confirmar(api, _codigo()).data["codigo"] == "codigo_invalido"
    usuario.refresh_from_db()
    assert usuario.check_password(PASSWORD)


def test_en_el_correo_y_la_sesion_nunca_queda_el_codigo_en_claro(usuario, api):
    api.post(SOLICITAR, {"email": usuario.email}, format="json")
    codigo = _codigo()
    datos = api.session["_sdd_recuperar"]
    assert codigo not in str(datos) and len(datos["huella"]) == 64
