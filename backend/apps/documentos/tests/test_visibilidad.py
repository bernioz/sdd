"""Visibilidad Público / Restringido (ajuste de requerimientos, 09/12/2026)."""

import pytest

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.documentos.constantes import Visibilidad
from apps.notificaciones import eventos

from .archivos import pdf

pytestmark = pytest.mark.django_db
URL = "/api/v1/documentos/"
TITULO = "Finiquito Pérez"


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


@pytest.fixture
def extrano(crear_usuario, carpeta, dar_permiso):
    """Tiene Edición en la carpeta, pero no participa en el documento."""
    usuario = crear_usuario(email="extrano@ejemplo.cl", nombre="Extraño", es_aprobador=True)
    dar_permiso(usuario, carpeta, NivelAcceso.EDICION)
    return usuario


@pytest.fixture
def emitidas(monkeypatch):
    registro = []
    monkeypatch.setattr(eventos, "_emitir", lambda tipo, dest, msg, *_: registro.append((tipo, {u.pk for u in dest}, msg)))
    return registro


@pytest.fixture
def restringido(subir, autor, ctx_de, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        return subir("fes", ctx=ctx_de(autor), titulo=TITULO, visibilidad=Visibilidad.RESTRINGIDO,
                     archivo=pdf("finiquito-perez.pdf"))


# ------------------------------------------------- el extraño no lo ve por ningún medio --
def test_listado_busqueda_y_contadores(restringido, extrano, cliente, carpeta):
    c = cliente(extrano)
    for params in ({}, {"buscar": "finiquito"}, {"buscar": "perez"}, {"carpeta": carpeta.pk},
                   {"estado": "POR_FIRMAR"}, {"firma": "pendiente"}, {"visibilidad": "RESTRINGIDO"},
                   {"papelera": "true"}):
        r = c.get(URL, params)
        assert r.status_code == 200
        assert r.data["count"] == 0, params
        assert TITULO not in str(r.content, "utf-8")


@pytest.mark.parametrize(
    "metodo, ruta",
    [
        ("get", ""), ("get", "versiones/"), ("get", "descargar/"), ("get", "versiones/1/descargar/"),
        ("get", "versiones/1/vista-previa/"), ("get", "versiones/1/integridad/"), ("get", "actividad/"),
        ("get", "aprobaciones/"), ("patch", ""), ("post", "papelera/"),
        ("post", "solicitudes-cambio-flujo/"), ("post", "decision/"),
    ],
)
def test_detalle_descarga_y_acciones_responden_404(restringido, extrano, cliente, metodo, ruta):
    r = getattr(cliente(extrano), metodo)(f"{URL}{restringido.pk}/{ruta}", {}, format="json")
    assert r.status_code == 404  # igual que un documento inexistente
    assert TITULO not in str(r.content, "utf-8")


def test_bandejas_y_solicitudes(restringido, extrano, cliente):
    c = cliente(extrano)
    assert c.get("/api/v1/aprobaciones/pendientes/").data["count"] == 0
    assert c.get("/api/v1/solicitudes-cambio-flujo/").data["count"] == 0


def test_notificaciones_no_llegan_a_quien_no_lo_ve(restringido, extrano, firmante, emitidas,
                                                   django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        eventos.notificar(eventos.DOCUMENTO_POR_FIRMAR, [extrano, firmante], documento=restringido)
    (tipo, destinatarios, _), = emitidas
    assert destinatarios == {firmante.pk}


def test_aviso_de_documento_restringido_es_neutro(restringido):
    from apps.notificaciones.mensajes import construir

    mensaje = construir(eventos.DECISION_APROBACION, restringido, {"decision": "RECHAZADO", "comentario": "cláusula 4"})
    assert mensaje["asunto"] == "Hay una decisión sobre uno de tus documentos"
    assert mensaje["datos"] == {"decision": "RECHAZADO"}  # sin comentario: podría revelar el contenido
    assert TITULO not in str(mensaje)


def test_aviso_al_subir_restringido_es_neutro(subir, autor, ctx_de, firmante, emitidas,
                                              django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        subir("fes", ctx=ctx_de(autor), titulo=TITULO, visibilidad=Visibilidad.RESTRINGIDO, aprobar=False)
    (tipo, destinatarios, mensaje), = emitidas
    assert tipo == eventos.DOCUMENTO_POR_APROBAR and destinatarios == {firmante.pk}  # S-148: aprueba el firmante
    assert mensaje["asunto"] == "Tienes un documento por aprobar" and TITULO not in str(mensaje)


def test_aviso_de_documento_publico_lleva_el_titulo(subir, autor, ctx_de, emitidas,
                                                    django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        subir("fes", ctx=ctx_de(autor), titulo=TITULO, aprobar=False)
    assert emitidas[0][2]["asunto"] == f"Tienes «{TITULO}» por aprobar"


# ------------------------------------------------------------- quién sí lo ve --
def test_participantes_lo_ven_aunque_la_carpeta_no_se_lo_permita(subir, autor, ctx_de, firmante,
                                                                 cliente, cliente_verificado, carpeta, dar_permiso):
    # S-148: con firma, el aprobador es el firmante asignado.
    d = subir("aprobacion_fes", ctx=ctx_de(autor), titulo=TITULO, visibilidad=Visibilidad.RESTRINGIDO, aprobar=False)
    dar_permiso(autor, carpeta, NivelAcceso.SIN_ACCESO)
    for c in (cliente(autor), cliente_verificado(firmante)):
        assert c.get(f"{URL}{d.pk}/").status_code == 200
        assert [x["id"] for x in c.get(URL).data["results"]] == [d.pk]
        assert c.get(f"{URL}{d.pk}/descargar/").status_code == 200


def test_el_aprobador_no_participa_si_el_flujo_no_tiene_aprobacion(restringido, aprobador, cliente):
    assert cliente(aprobador).get(f"{URL}{restringido.pk}/").status_code == 404


def test_publico_sigue_la_matriz(subir, autor, ctx_de, extrano, cliente, carpeta, dar_permiso):
    d = subir("libre", ctx=ctx_de(autor), titulo=TITULO)
    assert cliente(extrano).get(f"{URL}{d.pk}/").status_code == 200
    dar_permiso(extrano, carpeta, NivelAcceso.SIN_ACCESO)
    assert cliente(extrano).get(f"{URL}{d.pk}/").status_code == 404
    assert cliente(extrano).get(URL, {"buscar": "finiquito"}).data["count"] == 0


def test_pasar_a_restringido_oculta_el_documento(subir, autor, ctx_de, extrano, cliente):
    d = subir("libre", ctx=ctx_de(autor), titulo=TITULO)
    r = cliente(autor).patch(f"{URL}{d.pk}/", {"visibilidad": "RESTRINGIDO"}, format="json")
    assert r.status_code == 200 and r.data["visibilidad"] == "RESTRINGIDO"
    assert cliente(extrano).get(f"{URL}{d.pk}/").status_code == 404


def test_solo_el_autor_o_un_admin_cambia_la_visibilidad(subir, autor, ctx_de, extrano, cliente):
    d = subir("libre", ctx=ctx_de(autor))
    r = cliente(extrano).patch(f"{URL}{d.pk}/", {"visibilidad": "RESTRINGIDO"}, format="json")
    assert r.status_code == 403 and r.data["codigo"] == "requiere_edicion"  # S-153: nada de lo ajeno se edita


# ----------------------------------------------------- auditoría del administrador --
def _accesos_admin(documento):
    return list(
        EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_RESTRINGIDO_ACCESO_ADMIN, objeto_id=str(documento.pk))
        .order_by("secuencia").values_list("actor_id", "datos__via")
    )


def test_acceso_de_admin_a_restringido_queda_auditado(restringido, admin, cliente):
    c = cliente(admin)
    assert c.get(f"{URL}{restringido.pk}/").status_code == 200
    assert c.get(f"{URL}{restringido.pk}/descargar/").status_code == 200
    assert c.get(f"{URL}{restringido.pk}/versiones/").status_code == 200
    assert c.get(f"{URL}{restringido.pk}/actividad/").status_code == 200
    assert c.get(f"{URL}{restringido.pk}/aprobaciones/").status_code == 200
    assert _accesos_admin(restringido) == [
        (admin.pk, "retrieve"), (admin.pk, "descargar"), (admin.pk, "versiones"), (admin.pk, "actividad"),
        (admin.pk, "aprobaciones"),
    ]
    evento = EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_RESTRINGIDO_ACCESO_ADMIN).first()
    assert evento.ip  # quién, cuándo, qué e IP


def test_admin_ve_todo_en_el_listado(restringido, admin, cliente):
    assert cliente(admin).get(URL).data["count"] == 1
    assert _accesos_admin(restringido) == []  # S-78: el listado no se audita fila por fila


def test_no_se_audita_si_el_admin_participa_o_es_publico(subir, admin, firmante, cliente_verificado, cliente,
                                                        restringido):
    assert cliente_verificado(firmante).get(f"{URL}{restringido.pk}/").status_code == 200  # firmante asignado
    propio = subir("libre", visibilidad=Visibilidad.RESTRINGIDO)  # el autor es el admin
    publico = subir("libre")
    cliente(admin).get(f"{URL}{propio.pk}/")
    cliente(admin).get(f"{URL}{publico.pk}/")
    assert not EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_RESTRINGIDO_ACCESO_ADMIN).exists()
