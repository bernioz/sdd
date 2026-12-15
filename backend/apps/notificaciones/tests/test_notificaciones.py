"""Notificaciones dentro del sistema y por correo (HU-34)."""

from datetime import timedelta

import pytest
from django.core import mail
from django.db import transaction
from django.utils import timezone

from apps.carpetas.models import NivelAcceso
from apps.notificaciones import eventos, tasks
from apps.notificaciones.models import EstadoCorreo, Notificacion

pytestmark = pytest.mark.django_db
URL = "/api/v1/notificaciones/"
TITULO = "Finiquito Pérez"


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


@pytest.fixture
def subir_y_avisar(subir, autor, ctx_de, django_capture_on_commit_callbacks):
    def _subir(categoria="fes", **extra):
        extra.setdefault("titulo", TITULO)
        with django_capture_on_commit_callbacks(execute=True):
            return subir(categoria, ctx=ctx_de(autor), aprobar=False, **extra)  # queda En revisión (S-148)

    return _subir


def test_aviso_en_el_sistema_y_por_correo(subir_y_avisar, firmante):
    documento = subir_y_avisar()
    n = Notificacion.objects.get(usuario=firmante)
    assert n.tipo == eventos.DOCUMENTO_POR_APROBAR and n.asunto == f"Tienes «{TITULO}» por aprobar"
    assert n.documento == documento and n.correo_estado == EstadoCorreo.ENVIADO and n.correo_intentos == 1
    correo = mail.outbox[-1]
    assert correo.to == [firmante.email] and correo.subject == n.asunto
    assert f"/documentos/{documento.pk}" in correo.body and "Hola Firmante" in correo.body


def test_documento_restringido_aviso_y_correo_neutros(subir_y_avisar, firmante):
    subir_y_avisar(visibilidad="RESTRINGIDO")
    n = Notificacion.objects.get(usuario=firmante)
    assert n.asunto == "Tienes un documento por aprobar" and n.restringida
    correo = mail.outbox[-1]
    assert TITULO not in correo.subject + correo.body and "Pérez" not in correo.body


def test_decision_lleva_el_comentario_salvo_en_restringidos(subir, autor, aprobador, ctx_de, cliente,
                                                            django_capture_on_commit_callbacks):
    publico = subir("aprobacion", ctx=ctx_de(autor), titulo="Público")
    restringido = subir("aprobacion", ctx=ctx_de(autor), titulo="Secreto", visibilidad="RESTRINGIDO")
    with django_capture_on_commit_callbacks(execute=True):
        for d in (publico, restringido):
            cliente(aprobador).post(f"/api/v1/documentos/{d.pk}/decision/",
                                    {"decision": "rechazar", "comentario": "Falta la cláusula 4"}, format="json")
    cuerpos = {c.subject: c.body for c in mail.outbox if c.to == [autor.email]}
    assert "Comentario: Falta la cláusula 4" in cuerpos["Hay una decisión sobre «Público»"]
    neutro = cuerpos["Hay una decisión sobre uno de tus documentos"]
    assert "cláusula" not in neutro and "Secreto" not in neutro and "Decisión: Rechazado." in neutro


def test_si_la_operacion_se_revierte_no_hay_aviso(subir, autor, ctx_de, firmante):
    class Falla(Exception):
        pass

    with pytest.raises(Falla), transaction.atomic():
        subir("fes", ctx=ctx_de(autor), aprobar=False)
        raise Falla
    assert not Notificacion.objects.exists() and not mail.outbox


def test_api_lista_solo_las_propias_y_marca_leidas(subir_y_avisar, firmante, autor, cliente, cliente_verificado):
    subir_y_avisar()
    subir_y_avisar(titulo="Otro")
    c = cliente_verificado(firmante)
    r = c.get(URL)
    assert r.data["count"] == 2 and r.data["results"][0]["asunto"] == "Tienes «Otro» por aprobar"
    assert c.get(f"{URL}resumen/").data == {"no_leidas": 2}

    primera = r.data["results"][0]["id"]
    assert cliente(autor).get(f"{URL}{primera}/").status_code == 404  # no es suya
    assert cliente(autor).post(f"{URL}{primera}/leer/").status_code == 404
    assert c.post(f"{URL}{primera}/leer/").data["leida"] is True
    assert c.get(URL, {"leida": "false"}).data["count"] == 1
    assert c.post(f"{URL}leer-todas/").data == {"marcadas": 1}
    assert c.get(f"{URL}resumen/").data == {"no_leidas": 0}


def test_si_se_pierde_el_acceso_el_aviso_se_neutraliza(subir, autor, ctx_de, crear_usuario, carpeta, dar_permiso,
                                                     cliente):
    lector = crear_usuario()
    dar_permiso(lector, carpeta, NivelAcceso.LECTURA)
    d = subir("libre", ctx=ctx_de(autor), titulo=TITULO)
    with transaction.atomic():
        eventos.notificar(eventos.DOCUMENTO_POR_VENCER, [lector], documento=d,
                          datos={"fecha_vencimiento": "2027-01-31"})
    assert cliente(lector).get(URL).data["results"][0]["asunto"] == f"«{TITULO}» vence pronto"

    cliente(autor).patch(f"/api/v1/documentos/{d.pk}/", {"visibilidad": "RESTRINGIDO"}, format="json")
    fila = cliente(lector).get(URL).data["results"][0]
    assert fila["asunto"] == "Tienes un documento por vencer"
    assert fila["documento"] is None and fila["datos"] == {} and fila["detalle"] == []


def test_correo_fallido_se_reintenta(subir, autor, ctx_de, firmante, monkeypatch, django_capture_on_commit_callbacks):
    def falla(**kwargs):
        raise OSError("SMTP caído")

    monkeypatch.setattr(tasks, "send_mail", falla)
    with django_capture_on_commit_callbacks(execute=True):
        subir("fes", ctx=ctx_de(autor), aprobar=False)
    n = Notificacion.objects.get()
    assert n.correo_estado == EstadoCorreo.PENDIENTE and n.correo_intentos == 1 and "SMTP" in n.correo_error

    monkeypatch.undo()
    Notificacion.objects.filter(pk=n.pk).update(fecha_creacion=timezone.now() - timedelta(minutes=5))
    assert tasks.reenviar_correos_pendientes() == 1
    n.refresh_from_db()
    assert n.correo_estado == EstadoCorreo.ENVIADO and n.correo_intentos == 2 and len(mail.outbox) == 1


def test_tras_el_maximo_de_intentos_queda_en_error(subir, autor, ctx_de, firmante, monkeypatch, settings,
                                                  django_capture_on_commit_callbacks):
    settings.NOTIFICACIONES_CORREO_MAX_INTENTOS = 2
    monkeypatch.setattr(tasks, "send_mail", lambda **kw: (_ for _ in ()).throw(OSError("caído")))
    with django_capture_on_commit_callbacks(execute=True):
        subir("fes", ctx=ctx_de(autor), aprobar=False)
    n = Notificacion.objects.get()
    tasks.enviar_correo_notificacion(n.pk)
    n.refresh_from_db()
    assert n.correo_estado == EstadoCorreo.ERROR and n.correo_intentos == 2
    assert tasks.enviar_correo_notificacion(n.pk) == "omitida"


def test_si_la_cola_no_responde_el_aviso_queda_pendiente(subir, autor, ctx_de, firmante, monkeypatch,
                                                         django_capture_on_commit_callbacks):
    monkeypatch.setattr(tasks.enviar_correo_notificacion, "delay",
                        lambda *a: (_ for _ in ()).throw(ConnectionError("redis caído")))
    with django_capture_on_commit_callbacks(execute=True):
        documento = subir("fes", ctx=ctx_de(autor), aprobar=False)  # la operación no falla
    assert documento.pk and Notificacion.objects.get().correo_estado == EstadoCorreo.PENDIENTE


def test_usuario_desactivado_no_recibe_correo(subir, autor, ctx_de, firmante, django_capture_on_commit_callbacks,
                                              monkeypatch):
    monkeypatch.setattr(tasks.enviar_correo_notificacion, "delay", lambda *a: None)
    with django_capture_on_commit_callbacks(execute=True):
        subir("fes", ctx=ctx_de(autor), aprobar=False)
    firmante.is_active = False
    firmante.save()
    n = Notificacion.objects.get()
    assert tasks.enviar_correo_notificacion(n.pk) == "no_aplica" and not mail.outbox


def test_cadena_de_auditoria_alterada_avisa_a_los_administradores(admin, monkeypatch,
                                                                  django_capture_on_commit_callbacks):
    from apps.auditoria import tasks as tareas_auditoria

    monkeypatch.setattr(tareas_auditoria, "verificar_cadena",
                        lambda: {"integra": False, "primer_error": {"secuencia": 7}, "eventos_verificados": 9})
    with django_capture_on_commit_callbacks(execute=True):
        tareas_auditoria.verificar_cadena_auditoria()
    n = Notificacion.objects.get(usuario=admin)
    assert n.tipo == eventos.AUDITORIA_ALTERADA and "auditoría" in n.asunto
