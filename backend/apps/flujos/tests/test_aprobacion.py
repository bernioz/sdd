import pytest
from django.db import DatabaseError, connection, transaction

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.documentos import services as documentos
from apps.documentos.constantes import Estado
from apps.documentos.tests.archivos import pdf
from apps.flujos.models import Aprobacion, AprobacionInmutable, Decision
from apps.notificaciones import eventos

pytestmark = pytest.mark.django_db
E = Estado
URL = "/api/v1/documentos/"


@pytest.fixture
def notificaciones(monkeypatch):
    enviadas = []

    def registrar(tipo, destinatarios, *, documento=None, datos=None):
        enviadas.append((tipo, {u.pk for u in destinatarios if u}, getattr(documento, "pk", None), datos))

    monkeypatch.setattr(eventos, "notificar", registrar)
    return enviadas


def _decidir(c, documento, decision, comentario=""):
    return c.post(f"{URL}{documento.pk}/decision/", {"decision": decision, "comentario": comentario}, format="json")


def _recorrido(documento):
    return list(
        EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_ESTADO_CAMBIADO, objeto_id=str(documento.pk))
        .order_by("secuencia").values_list("datos__antes", "datos__despues")
    )


# ------------------------------------------------- los cuatro caminos (sección 4) --
def test_camino_sin_aprobacion_ni_firma(subir):
    d = subir("libre")
    assert d.estado == E.VIGENTE
    assert _recorrido(d) == [(E.BORRADOR, E.VIGENTE)]


def test_camino_solo_aprobacion(subir, aprobador, cliente):
    d = subir("aprobacion")
    r = _decidir(cliente(aprobador), d, "aprobar")
    assert r.status_code == 200, r.data
    assert r.data["estado"] == E.VIGENTE
    assert _recorrido(d) == [(E.BORRADOR, E.EN_REVISION), (E.EN_REVISION, E.APROBADO), (E.APROBADO, E.VIGENTE)]


def test_camino_solo_firma(subir, firmar):
    """S-148: con firma siempre hay aprobación previa del firmante asignado."""
    d = firmar(subir("fes"))
    assert d.estado == E.FIRMADO
    assert _recorrido(d) == [
        (E.BORRADOR, E.EN_REVISION), (E.EN_REVISION, E.APROBADO), (E.APROBADO, E.POR_FIRMAR),
        (E.POR_FIRMAR, E.FIRMADO),
    ]


def test_camino_aprobacion_y_firma(subir, aprobador, firmante, cliente, cliente_verificado, firmar, notificaciones):
    d = subir("aprobacion_fes", aprobar=False)
    assert d.version_actual.aprobador == firmante  # S-148: el aprobador de la regla no aplica si hay firma
    r = _decidir(cliente(aprobador), d, "aprobar")
    assert r.status_code == 404  # ni siquiera participa del documento
    r = _decidir(cliente_verificado(firmante), d, "aprobar", "Conforme.")
    assert r.data["estado"] == E.POR_FIRMAR
    # Quien aprobó es quien firma: no recibe además el aviso «por firmar».
    assert not any(n[0] == eventos.DOCUMENTO_POR_FIRMAR for n in notificaciones)
    d = firmar(d)
    assert _recorrido(d) == [
        (E.BORRADOR, E.EN_REVISION), (E.EN_REVISION, E.APROBADO), (E.APROBADO, E.POR_FIRMAR),
        (E.POR_FIRMAR, E.FIRMADO),
    ]


@pytest.mark.parametrize("accion, estado", [("rechazar", E.RECHAZADO), ("solicitar_cambios", E.CAMBIOS_SOLICITADOS)])
def test_rechazo_o_cambios_y_nueva_version_reinicia(subir, aprobador, cliente, ctx_admin, accion, estado):
    d = subir("aprobacion")
    r = _decidir(cliente(aprobador), d, accion, "Falta la cláusula 4.")
    assert r.status_code == 200 and r.data["estado"] == estado
    d.refresh_from_db()
    d = documentos.subir_nueva_version(ctx_admin, d, archivo=pdf(), nota_cambios="Corregido")
    assert d.estado == E.EN_REVISION
    assert _recorrido(d)[-2:] == [(estado, E.BORRADOR), (E.BORRADOR, E.EN_REVISION)]


# ----------------------------------------------------------------- reglas --
@pytest.mark.parametrize("accion", ["rechazar", "solicitar_cambios"])
@pytest.mark.parametrize("comentario", ["", "   "])
def test_comentario_obligatorio(subir, aprobador, cliente, accion, comentario):
    d = subir("aprobacion")
    r = _decidir(cliente(aprobador), d, accion, comentario)
    assert r.status_code == 400
    assert r.data["codigo"] == "comentario_requerido"
    assert "comentario" in r.data["mensaje"]
    d.refresh_from_db()
    assert d.estado == E.EN_REVISION and not Aprobacion.objects.exists()


def test_aprobar_sin_comentario_es_valido(subir, aprobador, cliente):
    r = _decidir(cliente(aprobador), subir("aprobacion"), "aprobar")
    assert r.status_code == 200
    assert Aprobacion.objects.get().comentario == ""


def test_decision_queda_registrada_y_auditada(subir, aprobador, cliente, notificaciones, admin):
    d = subir("aprobacion")
    _decidir(cliente(aprobador), d, "rechazar", "No corresponde.")
    a = Aprobacion.objects.get()
    assert (a.aprobador, a.decision, a.comentario, a.version_id) == (
        aprobador, Decision.RECHAZADO, "No corresponde.", d.version_actual_id
    )
    evento = EventoAuditoria.objects.get(accion=acciones.APROBACION_DECIDIDA)
    assert evento.actor == aprobador and evento.datos["comentario"] == "No corresponde."
    decision = [n for n in notificaciones if n[0] == eventos.DECISION_APROBACION]
    assert decision and admin.pk in decision[0][1] and decision[0][3]["comentario"] == "No corresponde."


def test_solo_el_aprobador_asignado_decide(subir, crear_usuario, cliente):
    otro = crear_usuario(es_aprobador=True)
    r = _decidir(cliente(otro), subir("aprobacion"), "aprobar")
    assert r.status_code in (403, 404)
    assert not Aprobacion.objects.exists()


def test_administrador_no_decide(subir, admin, cliente):
    r = _decidir(cliente(admin), subir("aprobacion"), "aprobar")
    assert r.status_code == 403
    assert r.data["codigo"] == "requiere_aprobador"


def test_no_se_decide_fuera_de_revision(subir, aprobador, cliente):
    d = subir("aprobacion")
    _decidir(cliente(aprobador), d, "aprobar")
    r = _decidir(cliente(aprobador), d, "rechazar", "Tarde")
    assert r.status_code in (404, 409)  # ya no está en revisión: pierde el acceso implícito
    assert Aprobacion.objects.count() == 1


def test_no_se_decide_si_el_aprobador_perdio_el_permiso(subir, aprobador, cliente):
    d = subir("aprobacion")
    aprobador.es_aprobador = False
    aprobador.save()
    r = _decidir(cliente(aprobador), d, "aprobar")
    assert r.status_code == 403 and r.data["codigo"] == "requiere_aprobador"


@pytest.fixture
def doc_del_aprobador(subir, aprobador, carpeta, dar_permiso, ctx_de):
    dar_permiso(aprobador, carpeta, NivelAcceso.EDICION)
    return subir("aprobacion", ctx=ctx_de(aprobador))


def test_separacion_de_funciones(doc_del_aprobador, aprobador, cliente, settings):
    settings.SEPARACION_FUNCIONES = True
    r = _decidir(cliente(aprobador), doc_del_aprobador, "aprobar")
    assert r.status_code == 403 and r.data["codigo"] == "separacion_de_funciones"
    detalle = cliente(aprobador).get(f"{URL}{doc_del_aprobador.pk}/")
    assert detalle.data["puede_decidir"] is False


def test_separacion_de_funciones_desactivable(doc_del_aprobador, aprobador, cliente, settings):
    settings.SEPARACION_FUNCIONES = False
    r = _decidir(cliente(aprobador), doc_del_aprobador, "aprobar")
    assert r.status_code == 200 and r.data["estado"] == E.VIGENTE


def test_separacion_alcanza_a_quien_subio_la_version(subir, aprobador, ctx_admin, carpeta, dar_permiso, ctx_de,
                                                     cliente, settings):
    settings.SEPARACION_FUNCIONES = True
    d = subir("aprobacion")
    _decidir(cliente(aprobador), d, "solicitar_cambios", "Ajustar")
    dar_permiso(aprobador, carpeta, NivelAcceso.EDICION)
    d.refresh_from_db()
    documentos.subir_nueva_version(ctx_de(aprobador), d, archivo=pdf())
    r = _decidir(cliente(aprobador), d, "aprobar")
    assert r.data["codigo"] == "separacion_de_funciones"


def test_decision_invalida(subir, aprobador, cliente):
    r = _decidir(cliente(aprobador), subir("aprobacion"), "firmar")
    assert r.status_code == 400


# ------------------------------------------------- bandeja y acceso implícito --
def test_bandeja(subir, aprobador, admin, crear_usuario, cliente, cliente_verificado, firmante):
    primero, segundo = subir("aprobacion"), subir("aprobacion", titulo="Segundo")
    con_firma = subir("aprobacion_fes", aprobar=False)
    subir("libre")
    otro = crear_usuario(es_aprobador=True)

    r = cliente(aprobador).get("/api/v1/aprobaciones/pendientes/")
    assert [f["id"] for f in r.data["results"]] == [primero.pk, segundo.pk]  # orden de llegada
    # S-148: el documento con firma lo aprueba su firmante, aunque no tenga marcado «Aprobador».
    r_firmante = cliente_verificado(firmante).get("/api/v1/aprobaciones/pendientes/")
    assert [f["id"] for f in r_firmante.data["results"]] == [con_firma.pk]
    assert r_firmante.data["results"][0]["puede_decidir"] is True
    assert r.data["results"][0]["puede_decidir"] is True

    r = cliente(admin).get("/api/v1/aprobaciones/pendientes/")
    assert len(r.data["results"]) == 3
    assert r.data["results"][0]["puede_decidir"] is False  # el admin ve, pero no decide (C-02)

    assert cliente(otro).get("/api/v1/aprobaciones/pendientes/").data["results"] == []
    assert cliente(crear_usuario()).get("/api/v1/aprobaciones/pendientes/").status_code == 403


def test_aprobador_lee_el_documento_pendiente_sin_permiso_de_carpeta(subir, aprobador, cliente):
    d = subir("aprobacion")
    c = cliente(aprobador)
    r = c.get(f"{URL}{d.pk}/")
    assert r.status_code == 200
    assert r.data["mi_nivel_acceso"] == NivelAcceso.LECTURA and r.data["puede_decidir"] is True
    assert c.get(f"{URL}{d.pk}/descargar/").status_code == 200
    _decidir(c, d, "aprobar")
    assert c.get(f"{URL}{d.pk}/").status_code == 404  # el acceso implícito termina con la decisión


def test_historial_de_decisiones(subir, aprobador, cliente, ctx_admin, admin):
    d = subir("aprobacion")
    _decidir(cliente(aprobador), d, "solicitar_cambios", "Ajustar fechas")
    d.refresh_from_db()
    d = documentos.subir_nueva_version(ctx_admin, d, archivo=pdf())
    _decidir(cliente(aprobador), d, "aprobar", "Ok")
    r = cliente(admin).get(f"{URL}{d.pk}/aprobaciones/")
    assert [(a["version"], a["decision"], a["comentario"], a["aprobador"]["id"]) for a in r.data] == [
        (2, Decision.APROBADO, "Ok", aprobador.pk), (1, Decision.CAMBIOS_SOLICITADOS, "Ajustar fechas", aprobador.pk)
    ]  # la más reciente primero


def test_resumen_del_flujo_en_el_detalle(subir, admin, cliente):
    r = cliente(admin).get(f"{URL}{subir('aprobacion_fes').pk}/")
    assert "revisará" in r.data["resumen_flujo"].lower()  # S-148: lo revisa (aprueba) el firmante
    assert "fes" in r.data["resumen_flujo"].lower() or "simple" in r.data["resumen_flujo"].lower()


# --------------------------------------------------------------- inmutabilidad --
def test_aprobacion_inmutable_en_la_aplicacion(subir, aprobador, cliente):
    _decidir(cliente(aprobador), subir("aprobacion"), "rechazar", "No")
    a = Aprobacion.objects.get()
    a.comentario = "Sí"
    with pytest.raises(AprobacionInmutable):
        a.save()
    with pytest.raises(AprobacionInmutable):
        a.delete()
    with pytest.raises(AprobacionInmutable):
        Aprobacion.objects.update(comentario="x")


@pytest.mark.parametrize("sentencia", ["UPDATE flujos_aprobacion SET comentario = 'x'", "DELETE FROM flujos_aprobacion"])
def test_aprobacion_inmutable_en_la_base(subir, aprobador, cliente, sentencia):
    _decidir(cliente(aprobador), subir("aprobacion"), "rechazar", "No")
    with pytest.raises(DatabaseError, match="solo inserción"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sentencia)
    assert Aprobacion.objects.get().comentario == "No"
