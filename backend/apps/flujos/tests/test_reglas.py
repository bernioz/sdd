import pytest

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas import services as carpetas
from apps.usuarios.models import Area, Usuario

pytestmark = pytest.mark.django_db
URL = "/api/v1/categorias/"


@pytest.fixture
def aprobador(crear_usuario):
    return crear_usuario(nombre="Aprobador", es_aprobador=True)


def test_crear_categoria_y_auditar(admin, aprobador, cliente):
    r = cliente(admin).post(URL, {
        "nombre": "Contrato", "requiere_aprobacion": True, "tipo_firma": "FES", "aprobador": aprobador.pk,
    }, format="json")
    assert r.status_code == 201, r.data
    assert r.data["categoria"]["tiene_regla"] is True and r.data["advertencias"] == []
    evento = EventoAuditoria.objects.get(accion=acciones.CATEGORIA_CREADA)
    assert evento.datos["despues"]["tipo_firma"] == "FES" and evento.actor == admin


def test_aprobacion_exige_aprobador_con_permiso(admin, usuario, cliente):
    c = cliente(admin)
    r = c.post(URL, {"nombre": "A", "requiere_aprobacion": True, "tipo_firma": "SIN_FIRMA"}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "aprobador_requerido"
    r = c.post(URL, {"nombre": "A", "requiere_aprobacion": True, "tipo_firma": "SIN_FIRMA", "aprobador": usuario.pk},
               format="json")
    assert r.status_code == 400 and r.data["codigo"] == "aprobador_invalido"


def test_fea_sin_firmante_designado_advierte(admin, cliente):
    r = cliente(admin).post(URL, {"nombre": "Escritura", "requiere_aprobacion": False, "tipo_firma": "FEA"}, format="json")
    assert r.status_code == 201
    assert "Firmante FEA" in r.data["advertencias"][0]


def test_cambio_de_regla_registra_valor_anterior(admin, aprobador, cliente):
    c = cliente(admin)
    categoria = c.post(URL, {"nombre": "Memo", "requiere_aprobacion": False, "tipo_firma": "SIN_FIRMA"}, format="json")
    pk = categoria.data["categoria"]["id"]
    r = c.patch(f"{URL}{pk}/", {"requiere_aprobacion": True, "aprobador": aprobador.pk}, format="json")
    assert r.status_code == 200
    evento = EventoAuditoria.objects.get(accion=acciones.CATEGORIA_ACTUALIZADA)
    assert evento.datos["cambios"]["requiere_aprobacion"] == {"antes": False, "despues": True}


def test_regla_incompleta(admin, cliente):
    r = cliente(admin).post(URL, {"nombre": "X", "requiere_aprobacion": False}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "regla_incompleta"


def test_usuarios_ven_solo_activas_y_no_editan(admin, usuario, cliente):
    c = cliente(admin)
    c.post(URL, {"nombre": "Activa"}, format="json")
    inactiva = c.post(URL, {"nombre": "Inactiva", "activa": False}, format="json").data["categoria"]["id"]
    cu = cliente(usuario)
    assert [x["nombre"] for x in cu.get(URL).data["results"]] == ["Activa"]
    assert cu.get(f"{URL}{inactiva}/").status_code == 404
    assert cu.post(URL, {"nombre": "Mía"}, format="json").status_code == 403


def test_resumen_de_flujo(admin, usuario, aprobador, ctx_admin, cliente, dar_permiso=None):
    carpeta = carpetas.crear_carpeta(ctx_admin, nombre="Legal")
    area = Area.objects.create(nombre="Legal")
    Usuario.objects.filter(pk=usuario.pk).update(area=area)
    carpetas.configurar_acceso(ctx_admin, carpeta, areas=[area], compartida=False)
    c = cliente(admin)
    pk = c.post(URL, {"nombre": "Contrato", "requiere_aprobacion": True, "tipo_firma": "FES", "aprobador": aprobador.pk},
                format="json").data["categoria"]["id"]
    r = cliente(usuario).get(f"{URL}{pk}/resumen-flujo/", {"carpeta": carpeta.pk})
    assert r.status_code == 200
    assert r.data["descripcion"] == (
        "El firmante asignado lo revisará (aprobar, pedir cambios o rechazar) y luego lo firmará con "
        "firma electrónica simple (FES)."
    )
    assert [p["etiqueta"] for p in r.data["pasos"]] == ["Borrador", "En revisión", "Aprobado", "Por firmar", "Firmado"]
    assert r.data["nota"] == "Las reglas las define el administrador." and r.data["solo_pdf"] is True

    sin_regla = c.post(URL, {"nombre": "Varios"}, format="json").data["categoria"]["id"]
    r = cliente(usuario).get(f"{URL}{sin_regla}/resumen-flujo/", {"carpeta": carpeta.pk})
    assert r.status_code == 400 and r.data["codigo"] == "sin_regla_de_flujo"


def test_regla_de_carpeta(admin, usuario, aprobador, ctx_admin, cliente):
    padre = carpetas.crear_carpeta(ctx_admin, nombre="Legal")
    hija = carpetas.crear_carpeta(ctx_admin, nombre="2026", padre=padre)
    c = cliente(admin)
    r = c.put(f"/api/v1/carpetas/{padre.pk}/regla/", {"requiere_aprobacion": False, "tipo_firma": "FES"}, format="json")
    assert r.status_code == 200
    r = c.get(f"/api/v1/carpetas/{hija.pk}/regla/")
    assert r.data["propia"] is None and r.data["efectiva"]["tipo_firma"] == "FES"
    assert r.data["heredada_de"] == {"id": padre.pk, "nombre": "Legal"}
    assert "prevalece" in r.data["nota"]
    assert c.delete(f"/api/v1/carpetas/{padre.pk}/regla/").status_code == 204
    assert EventoAuditoria.objects.filter(accion=acciones.REGLA_CARPETA_CAMBIADA).count() == 2

    area = Area.objects.create(nombre="Legal")
    Usuario.objects.filter(pk=usuario.pk).update(area=area)
    carpetas.configurar_acceso(ctx_admin, padre, areas=[area], compartida=False)
    r = cliente(usuario).put(f"/api/v1/carpetas/{padre.pk}/regla/", {"requiere_aprobacion": False, "tipo_firma": "FES"},
                             format="json")
    assert r.status_code == 403
