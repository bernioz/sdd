"""Portada de Administración: cifras y alertas (S-154)."""

import datetime

import pytest
from django.utils import timezone

from apps.carpetas import services as carpetas
from apps.documentos.models import Documento
from apps.firmas import certificados
from apps.usuarios.models import Area

pytestmark = pytest.mark.django_db
URL = "/api/v1/administracion/resumen/"


def _codigos(r):
    return {a["codigo"]: a for a in r.data["alertas"]}


def test_solo_administradores(usuario, cliente):
    assert cliente(usuario).get(URL).status_code == 403


def test_cifras_y_alertas(admin, ctx_admin, crear_usuario, carpeta, subir, firmante, cliente):
    area = Area.objects.create(nombre="Legal")
    Area.objects.create(nombre="Vacía")
    crear_usuario(area=area)
    crear_usuario()  # sin área
    sub = carpetas.crear_carpeta(ctx_admin, nombre="2026", padre=carpeta)
    otra = carpetas.crear_carpeta(ctx_admin, nombre="Reglamentos")
    carpetas.configurar_acceso(ctx_admin, carpeta, areas=[area], compartida=False)
    carpetas.configurar_acceso(ctx_admin, otra, areas=[], compartida=True)
    huerfana = carpetas.crear_carpeta(ctx_admin, nombre="Sin nadie")

    viejo = subir("fes", aprobar=False)
    Documento.objects.filter(pk=viejo.pk).update(fecha_estado=timezone.now() - datetime.timedelta(days=9))
    subir("fes", aprobar=False)  # reciente: no está estancado

    r = cliente(admin).get(URL)
    assert r.status_code == 200, r.data
    assert r.data["usuarios"]["sin_area"] == 3  # el creado sin área, `firmante` y `aprobador`
    assert r.data["areas"] == {"activas": 2, "sin_integrantes": 1}
    assert r.data["carpetas"] == {"total": 4, "compartidas": 1, "sin_acceso": 1}
    assert sub.pk and huerfana.pk
    assert r.data["categorias"]["sin_regla"] == 1
    assert r.data["documentos"]["estancados"] == 1
    assert r.data["documentos"]["lista_estancados"][0]["id"] == viejo.pk
    assert r.data["documentos"]["lista_estancados"][0]["responsable"] == firmante.nombre_completo
    alertas = _codigos(r)
    assert {"usuarios_sin_area", "carpetas_sin_acceso", "categorias_sin_regla", "documentos_estancados",
            "sin_firmante_fea"} <= set(alertas)
    assert alertas["carpetas_sin_acceso"]["mensaje"].startswith("1 carpeta no tiene")


@pytest.mark.parametrize("dias, nivel", [(20, "aviso"), (5, "critica")])
def test_certificado_por_vencer(admin, ctx_admin, firmante_fea, cliente, dias, nivel):
    certificados.registrar_certificado(
        ctx_admin, proveedor="Proveedor", fecha_vencimiento=timezone.localdate() + datetime.timedelta(days=dias),
    )
    r = cliente(admin).get(URL)
    alerta = _codigos(r)["certificado_por_vencer"]
    assert alerta["nivel"] == nivel and f"en {dias} días" in alerta["mensaje"]
    assert r.data["firmante_fea"]["certificado"]["dias_restantes"] == dias
    assert r.data["alertas"][0]["nivel"] == nivel or nivel == "aviso"


def test_verificacion_del_registro(admin, cliente):
    c = cliente(admin)
    assert c.get(URL).data["registro"]["integra"] is None
    c.get("/api/v1/auditoria/eventos/verificar/")
    registro = c.get(URL).data["registro"]
    assert registro["integra"] is True and registro["fecha_verificacion"]
    assert "registro_alterado" not in _codigos(c.get(URL))
