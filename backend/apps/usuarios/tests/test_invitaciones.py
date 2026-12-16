"""Creación de cuentas por invitación al correo (S-165)."""

import re
from datetime import timedelta
from unittest import mock

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.usuarios.models import Invitacion, Usuario

pytestmark = pytest.mark.django_db
USUARIOS = "/api/v1/usuarios/"
CONSULTAR = "/api/v1/auth/invitacion/consultar/"
ACEPTAR = "/api/v1/auth/invitacion/aceptar/"
CLAVE = "Mi-Clave-Propia-2026"


def _token():
    return re.search(r"\?invitacion=(\S+)", mail.outbox[-1].body).group(1)


def _crear(c, email="nueva@ejemplo.cl", **extra):
    return c.post(USUARIOS, {"email": email, "nombre": "Nueva", "apellidos": "Persona", **extra}, format="json")


def test_crear_sin_contrasena_envia_la_invitacion_y_la_persona_activa_su_cuenta(admin, cliente, api):
    r = _crear(cliente(admin))
    assert r.status_code == 201, r.data
    assert r.data["invitacion_enviada"] is True and r.data["invitacion"] == "PENDIENTE"
    nueva = Usuario.objects.get(email="nueva@ejemplo.cl")
    assert not nueva.has_usable_password() and not nueva.debe_cambiar_password
    assert mail.outbox[-1].to == ["nueva@ejemplo.cl"]
    assert EventoAuditoria.objects.filter(accion=acciones.USUARIO_INVITADO, actor=admin).exists()
    token = _token()
    assert not Invitacion.objects.filter(huella=token).exists()  # solo se guarda la huella

    # Sin contraseña no se puede entrar.
    assert APIClient().post("/api/v1/auth/login/", {"email": nueva.email, "password": ""}, format="json").status_code == 400

    datos = api.post(CONSULTAR, {"token": token}, format="json")
    assert datos.status_code == 200 and datos.data["email"] == "nueva@ejemplo.cl"
    assert datos.data["nombre"] == "Nueva Persona"
    r = api.post(ACEPTAR, {"token": token, "password": CLAVE}, format="json")
    assert r.status_code == 200, r.data
    nueva.refresh_from_db()
    assert nueva.check_password(CLAVE) and not nueva.debe_cambiar_password
    assert EventoAuditoria.objects.filter(accion=acciones.INVITACION_ACEPTADA, actor=nueva).exists()
    assert api.get("/api/v1/auth/sesion/").data["autenticado"] is False  # no inicia sesión sola
    login = APIClient().post("/api/v1/auth/login/", {"email": nueva.email, "password": CLAVE}, format="json")
    assert login.data["estado"] == "requiere_2fa"
    # El enlace sirve una sola vez y el admin ya no ve la invitación pendiente.
    assert api.post(ACEPTAR, {"token": token, "password": CLAVE}, format="json").data["codigo"] == "invitacion_invalida"
    assert cliente(admin).get(f"{USUARIOS}{nueva.pk}/").data["invitacion"] is None


def test_reenviar_anula_el_enlace_anterior(admin, cliente, api):
    c = cliente(admin)
    pk = _crear(c).data["id"]
    viejo = _token()
    r = c.post(f"{USUARIOS}{pk}/invitar/", format="json")
    assert r.status_code == 200 and r.data["invitacion_enviada"] is True
    nuevo = _token()
    assert viejo != nuevo
    r = api.post(CONSULTAR, {"token": viejo}, format="json")
    assert r.status_code == 404 and r.data["codigo"] == "invitacion_invalida"
    assert api.post(CONSULTAR, {"token": nuevo}, format="json").status_code == 200


def test_enlace_vencido(admin, cliente, api):
    c = cliente(admin)
    pk = _crear(c).data["id"]
    token = _token()
    Invitacion.objects.filter(usuario_id=pk).update(expira=timezone.now() - timedelta(minutes=1))
    r = api.post(ACEPTAR, {"token": token, "password": CLAVE}, format="json")
    assert r.status_code == 410 and r.data["codigo"] == "invitacion_vencida"
    assert c.get(f"{USUARIOS}{pk}/").data["invitacion"] == "VENCIDA"
    assert not Usuario.objects.get(pk=pk).has_usable_password()


def test_contrasena_debil_no_gasta_el_enlace(admin, cliente, api):
    _crear(cliente(admin))
    token = _token()
    r = api.post(ACEPTAR, {"token": token, "password": "123"}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "password_invalida"
    assert api.post(ACEPTAR, {"token": token, "password": CLAVE}, format="json").status_code == 200


def test_token_desconocido_y_cuenta_desactivada(admin, cliente, api):
    c = cliente(admin)
    pk = _crear(c).data["id"]
    token = _token()
    assert api.post(CONSULTAR, {"token": "inventado"}, format="json").status_code == 404
    Usuario.objects.filter(pk=pk).update(is_active=False)
    assert api.post(ACEPTAR, {"token": token, "password": CLAVE}, format="json").status_code == 404
    r = c.post(f"{USUARIOS}{pk}/invitar/", format="json")
    assert r.status_code == 400 and r.data["codigo"] == "usuario_inactivo"


def test_no_se_invita_a_quien_ya_tiene_contrasena(admin, usuario, cliente):
    r = cliente(admin).post(f"{USUARIOS}{usuario.pk}/invitar/", format="json")
    assert r.status_code == 409 and r.data["codigo"] == "invitacion_innecesaria"
    assert cliente(admin).get(f"{USUARIOS}{usuario.pk}/").data["invitacion"] is None


def test_solo_el_admin_invita(admin, usuario, cliente):
    pk = _crear(cliente(admin)).data["id"]
    assert cliente(usuario).post(f"{USUARIOS}{pk}/invitar/", format="json").status_code == 403


def test_si_el_correo_falla_la_cuenta_queda_creada_y_se_puede_reenviar(admin, cliente):
    c = cliente(admin)
    with mock.patch("apps.usuarios.invitaciones.send_mail", side_effect=OSError("smtp caído")):
        r = _crear(c)
    assert r.status_code == 201 and r.data["invitacion_enviada"] is False
    assert r.data["invitacion"] == "PENDIENTE"
    assert c.post(f"{USUARIOS}{r.data['id']}/invitar/", format="json").data["invitacion_enviada"] is True


def test_con_contrasena_temporal_no_hay_invitacion(admin, cliente):
    r = _crear(cliente(admin), password_temporal="Temporal-2026!x")
    assert r.status_code == 201 and r.data["invitacion_enviada"] is None and r.data["invitacion"] is None
    assert not mail.outbox
