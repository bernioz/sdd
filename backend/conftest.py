import itertools

import pytest
from django.core.cache import cache
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_email.models import EmailDevice
from rest_framework.test import APIClient

from apps.core.contexto import Contexto
from apps.usuarios.models import Rol, Usuario

PASSWORD = "Clave-Segura#2026"
_contador = itertools.count(1)


@pytest.fixture(autouse=True)
def _ajustes_de_prueba(settings, tmp_path):
    settings.ALMACENAMIENTO_PRIVADO_DIR = tmp_path / "privado"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.FIRMAGOB_ACTIVO = False  # S-161: las pruebas nunca llaman a FirmaGob de verdad
    settings.OTP_EMAIL_THROTTLE_FACTOR = 0
    settings.MFA_ESPERA_REENVIO_SEGUNDOS = 0
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()


@pytest.fixture
def crear_usuario(db):
    def _crear(rol=Rol.USUARIO, **extra):
        n = next(_contador)
        extra.setdefault("email", f"usuario{n}@ejemplo.cl")
        extra.setdefault("nombre", f"Usuario {n}")
        return Usuario.objects.create_user(password=PASSWORD, rol=rol, **extra)

    return _crear


@pytest.fixture
def admin(crear_usuario):
    return crear_usuario(rol=Rol.ADMIN, email="admin@ejemplo.cl", nombre="Admin")


@pytest.fixture
def usuario(crear_usuario):
    return crear_usuario(email="usuario@ejemplo.cl", nombre="Ana")


@pytest.fixture
def ctx_admin(admin):
    return Contexto(actor=admin, ip="10.0.0.1")


@pytest.fixture
def api():
    return APIClient()


def dispositivo_correo(usuario):
    return EmailDevice.objects.get_or_create(user=usuario, defaults={"name": "Correo", "confirmed": True})[0]


@pytest.fixture
def cliente():
    """cliente(usuario) -> APIClient con sesión iniciada y 2FA verificado (atajo sin pasar por el login)."""

    def _cliente(usuario):
        c = APIClient()
        c.force_login(usuario)
        sesion = c.session
        sesion[DEVICE_ID_SESSION_KEY] = dispositivo_correo(usuario).persistent_id
        sesion.save()
        return c

    return _cliente


@pytest.fixture
def cliente_sin_verificar():
    """Sesión iniciada pero SIN completar el código del correo."""

    def _cliente(usuario):
        c = APIClient()
        c.force_login(usuario)
        return c

    return _cliente


def codigo_enviado(usuario):
    """El último código de 2FA enviado al correo del usuario."""
    return EmailDevice.objects.get(user=usuario).token


@pytest.fixture
def cliente_verificado():
    """Inicia sesión por la API completando el código enviado al correo."""

    def _cliente(usuario):
        c = APIClient()
        r = c.post("/api/v1/auth/login/", {"email": usuario.email, "password": PASSWORD}, format="json")
        assert r.data["estado"] == "requiere_2fa", r.data
        r = c.post("/api/v1/auth/2fa/verificar/", {"codigo": codigo_enviado(usuario)}, format="json")
        assert r.status_code == 200, r.data
        return c

    return _cliente
