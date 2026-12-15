"""Vencimientos (HU-35, RN-13)."""

import datetime

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.documentos import services, vencimientos
from apps.documentos.constantes import Estado
from apps.documentos.models import Documento
from apps.notificaciones import eventos
from apps.notificaciones.models import Notificacion

from .archivos import pdf

pytestmark = pytest.mark.django_db
E = Estado
HOY = timezone.localdate


def _vence(documento, dias):
    Documento.objects.filter(pk=documento.pk).update(fecha_vencimiento=HOY() + datetime.timedelta(days=dias))
    documento.refresh_from_db()
    return documento


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


def test_vigente_y_firmado_vencen_al_cumplirse_la_fecha(subir, firmar, autor, ctx_de):
    vigente = _vence(subir("libre", ctx=ctx_de(autor)), 0)
    firmado = _vence(firmar(subir("fes", ctx=ctx_de(autor))), -3)  # atrasado: el proceso no corrió
    futuro = _vence(subir("libre", ctx=ctx_de(autor)), 1)

    assert vencimientos.procesar_vencidos() == {"vencidos": 2, "errores": 0}
    for d, esperado in ((vigente, E.VENCIDO), (firmado, E.VENCIDO), (futuro, E.VIGENTE)):
        d.refresh_from_db()
        assert d.estado == esperado

    evento = EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_ESTADO_CAMBIADO,
                                            objeto_id=str(vigente.pk), datos__despues=E.VENCIDO).get()
    assert evento.actor is None and "vencimiento" in evento.datos["motivo"]
    avisos = Notificacion.objects.filter(tipo=eventos.DOCUMENTO_VENCIDO, usuario=autor)
    assert avisos.count() == 2


def test_es_idempotente(subir, autor, ctx_de):
    _vence(subir("libre", ctx=ctx_de(autor)), -1)
    vencimientos.procesar_vencidos()
    assert vencimientos.procesar_vencidos() == {"vencidos": 0, "errores": 0}
    assert Notificacion.objects.filter(tipo=eventos.DOCUMENTO_VENCIDO).count() == 1


def test_no_vencen_los_documentos_en_curso_ni_en_papelera(subir, autor, ctx_de):
    en_revision = _vence(subir("aprobacion", ctx=ctx_de(autor)), -1)
    por_firmar = _vence(subir("fes", ctx=ctx_de(autor)), -1)
    papelera = services.enviar_a_papelera(ctx_de(autor), _vence(subir("libre", ctx=ctx_de(autor)), -1))
    vencimientos.procesar_vencidos()
    for d, estado in ((en_revision, E.EN_REVISION), (por_firmar, E.POR_FIRMAR), (papelera, E.VIGENTE)):
        d.refresh_from_db()
        assert d.estado == estado


def test_un_error_no_detiene_a_los_demas(subir, autor, ctx_de, monkeypatch):
    primero = _vence(subir("libre", ctx=ctx_de(autor)), -2)
    segundo = _vence(subir("libre", ctx=ctx_de(autor)), -1)
    original = vencimientos.transicionar

    def falla_con_el_primero(ctx, doc, *a, **k):
        if doc.pk == primero.pk:
            raise RuntimeError("falla")
        return original(ctx, doc, *a, **k)

    monkeypatch.setattr(vencimientos, "transicionar", falla_con_el_primero)
    assert vencimientos.procesar_vencidos() == {"vencidos": 1, "errores": 1}
    segundo.refresh_from_db()
    assert segundo.estado == E.VENCIDO


def test_vencido_se_renueva_con_una_nueva_version(subir, autor, ctx_de):
    d = _vence(subir("libre", ctx=ctx_de(autor)), -1)
    vencimientos.procesar_vencidos()
    d.refresh_from_db()
    d = services.subir_nueva_version(ctx_de(autor), d, archivo=pdf())
    assert d.estado == E.VIGENTE and d.version_actual.numero == 2


def test_aviso_por_vencer_una_sola_vez(subir, autor, ctx_de, django_capture_on_commit_callbacks):
    from django.core import mail

    d = _vence(subir("libre", ctx=ctx_de(autor), titulo="Póliza"), 10)
    _vence(subir("libre", ctx=ctx_de(autor)), 45)  # fuera de la ventana de 30 días
    with django_capture_on_commit_callbacks(execute=True):
        assert vencimientos.avisar_por_vencer() == {"avisados": 1}
    assert vencimientos.avisar_por_vencer() == {"avisados": 0}
    n = Notificacion.objects.get()
    assert n.usuario == autor and n.asunto == "«Póliza» vence pronto" and n.datos["dias"] == 10
    assert "Vence el" in mail.outbox[-1].body

    _vence(d, 20)  # cambió la fecha: se vuelve a avisar
    assert vencimientos.avisar_por_vencer() == {"avisados": 1}


def test_restringido_aviso_neutro_y_solo_a_participantes(subir, autor, ctx_de, crear_usuario, carpeta, dar_permiso):
    lector = crear_usuario()
    dar_permiso(lector, carpeta, NivelAcceso.LECTURA)
    _vence(subir("libre", ctx=ctx_de(autor), titulo="Sumario", visibilidad="RESTRINGIDO"), -1)
    vencimientos.procesar_vencidos()
    n = Notificacion.objects.get()
    assert n.usuario == autor and n.asunto == "Uno de tus documentos venció"


def test_tarea_programada_y_comando(subir, autor, ctx_de, settings, capsys):
    from apps.documentos.tasks import procesar_vencimientos_diarios

    assert settings.CELERY_BEAT_SCHEDULE["procesar-vencimientos"]["task"] == \
        "apps.documentos.tasks.procesar_vencimientos_diarios"
    _vence(subir("libre", ctx=ctx_de(autor)), -1)
    _vence(subir("libre", ctx=ctx_de(autor)), 3)
    assert procesar_vencimientos_diarios.delay().get() == {"vencidos": 1, "errores": 0, "avisados": 1}
    call_command("procesar_vencimientos")
    assert "Vencidos: 0" in capsys.readouterr().out


# ---------------------------------------------------------------------- panel --
def test_panel_cuenta_solo_lo_visible(subir, autor, ctx_de, crear_usuario, carpeta, dar_permiso, cliente,
                                     firmante, cliente_verificado):
    lector = crear_usuario()
    dar_permiso(lector, carpeta, NivelAcceso.LECTURA)
    _vence(subir("libre", ctx=ctx_de(autor)), 5)
    _vence(subir("libre", ctx=ctx_de(autor), visibilidad="RESTRINGIDO"), 5)
    vencido = _vence(subir("libre", ctx=ctx_de(autor)), -1)
    vencimientos.procesar_vencidos()
    subir("fes", ctx=ctx_de(autor), aprobar=False)  # espera la aprobación del firmante (S-148)

    del_autor = cliente(autor).get("/api/v1/panel/").data
    assert del_autor["por_vencer"] == 2 and del_autor["vencidos"] == 1 and del_autor["dias_por_vencer"] == 30
    assert del_autor["por_aprobar"] is None and del_autor["por_firmar"] is None
    assert del_autor["notificaciones_no_leidas"] == 1  # el aviso de vencido

    del_lector = cliente(lector).get("/api/v1/panel/").data
    assert del_lector["por_vencer"] == 1 and del_lector["vencidos"] == 1  # el restringido no se cuenta
    del_firmante = cliente_verificado(firmante).get("/api/v1/panel/").data
    assert del_firmante["por_aprobar"] == 1 and del_firmante["por_firmar"] == 0
    assert vencido.pk
