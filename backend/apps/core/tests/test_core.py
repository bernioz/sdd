import pytest
from django.test import RequestFactory

from apps.core.contexto import obtener_ip


@pytest.mark.parametrize(
    "proxies, remota, xff, esperada",
    [
        (0, "10.0.0.5", "1.2.3.4", "10.0.0.5"),           # sin proxies: se ignora X-Forwarded-For
        (1, "10.0.0.5", "6.6.6.6, 1.2.3.4", "1.2.3.4"),   # un proxy: el cliente no puede falsear su IP
        (1, "10.0.0.5", "", "10.0.0.5"),
        (0, "no-es-ip", "", None),
    ],
)
def test_obtener_ip(settings, proxies, remota, xff, esperada):
    settings.NUM_PROXIES_CONFIABLES = proxies
    request = RequestFactory().get("/", REMOTE_ADDR=remota, HTTP_X_FORWARDED_FOR=xff)
    assert obtener_ip(request) == esperada


@pytest.mark.django_db
def test_formato_uniforme_de_errores(api):
    r = api.get("/api/v1/usuarios/")
    assert r.status_code == 401
    assert r.data == {"codigo": "no_autenticado", "mensaje": "Debes iniciar sesión.", "detalles": {}}


@pytest.mark.django_db
def test_esquema_openapi(api, settings):
    from drf_spectacular.generators import SchemaGenerator

    esquema = SchemaGenerator().get_schema(request=None, public=True)
    assert "/api/v1/auth/login/" in esquema["paths"]
    assert "/api/v1/carpetas/{id}/permisos/" in esquema["paths"]
