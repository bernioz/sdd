import pytest
from django.db import DatabaseError, connection, transaction

from apps.auditoria.models import AuditoriaInmutable, EventoAuditoria
from apps.auditoria.services import registrar_evento, verificar_cadena
from apps.core.contexto import Contexto

pytestmark = pytest.mark.django_db


def _sql(sentencia, params=None):
    with transaction.atomic(), connection.cursor() as cursor:
        # Las FK de Django son diferidas; con eventos pendientes PostgreSQL no
        # permite ALTER/TRUNCATE dentro de la transacción de la prueba.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute(sentencia, params or [])


@pytest.fixture
def tres_eventos(ctx_admin):
    with transaction.atomic():
        return [
            registrar_evento(ctx_admin, "prueba.uno", datos={"n": 1}),
            registrar_evento(ctx_admin, "prueba.dos", datos={"n": 2, "texto": "ñandú"}),
            registrar_evento(Contexto.sistema(), "prueba.tres"),
        ]


def test_eventos_encadenados_y_cadena_integra(tres_eventos, admin):
    e1, e2, e3 = tres_eventos
    assert [e.secuencia for e in tres_eventos] == [1, 2, 3]
    assert e1.hash_anterior == EventoAuditoria.HASH_GENESIS
    assert e2.hash_anterior == e1.hash
    assert e3.hash_anterior == e2.hash
    assert e1.actor == admin and e1.ip == "10.0.0.1"
    assert e3.actor is None
    assert verificar_cadena() == {"integra": True, "eventos_verificados": 3, "primer_error": None}


def test_la_aplicacion_no_permite_modificar_ni_borrar(tres_eventos):
    evento = tres_eventos[0]
    evento.accion = "otra"
    with pytest.raises(AuditoriaInmutable):
        evento.save()
    with pytest.raises(AuditoriaInmutable):
        evento.delete()
    with pytest.raises(AuditoriaInmutable):
        EventoAuditoria.objects.filter(pk=evento.pk).update(accion="otra")
    with pytest.raises(AuditoriaInmutable):
        EventoAuditoria.objects.all().delete()


@pytest.mark.parametrize(
    "sentencia",
    [
        "UPDATE auditoria_eventoauditoria SET accion = 'manipulada'",
        "DELETE FROM auditoria_eventoauditoria",
        "TRUNCATE auditoria_eventoauditoria",
    ],
)
def test_trigger_de_postgres_bloquea_sql_directo(tres_eventos, sentencia):
    with pytest.raises(DatabaseError, match="solo inserción"):
        _sql(sentencia)
    assert EventoAuditoria.objects.count() == 3


def _sin_trigger(sentencia, params=None):
    """Simula a un atacante con privilegios de dueño de la tabla."""
    _sql("ALTER TABLE auditoria_eventoauditoria DISABLE TRIGGER auditoria_evento_sin_update_delete")
    _sql(sentencia, params)
    _sql("ALTER TABLE auditoria_eventoauditoria ENABLE TRIGGER auditoria_evento_sin_update_delete")


def test_detecta_contenido_alterado(tres_eventos):
    _sin_trigger("UPDATE auditoria_eventoauditoria SET datos = '{\"n\": 99}' WHERE secuencia = 2")
    resultado = verificar_cadena()
    assert resultado["integra"] is False
    assert resultado["primer_error"]["secuencia"] == 2
    assert "alterado" in resultado["primer_error"]["problema"]


def test_detecta_evento_borrado(tres_eventos):
    _sin_trigger("DELETE FROM auditoria_eventoauditoria WHERE secuencia = 2")
    resultado = verificar_cadena()
    assert resultado["integra"] is False
    assert resultado["primer_error"]["secuencia"] == 3
    assert "huecos" in resultado["primer_error"]["problema"]


def test_detecta_hash_recalculado_sin_reencadenar(tres_eventos):
    # Un atacante altera el evento 2 y recalcula SU hash, pero no el del 3.
    from apps.auditoria.services import _hash_de

    e2 = EventoAuditoria.objects.get(secuencia=2)
    e2.accion = "prueba.falsa"
    nuevo_hash = _hash_de(e2)
    _sin_trigger(
        "UPDATE auditoria_eventoauditoria SET accion = %s, hash = %s WHERE secuencia = 2",
        ["prueba.falsa", nuevo_hash],
    )
    resultado = verificar_cadena()
    assert resultado["integra"] is False
    assert resultado["primer_error"]["secuencia"] == 3


def test_evento_se_revierte_con_la_transaccion(ctx_admin):
    with pytest.raises(RuntimeError), transaction.atomic():
        registrar_evento(ctx_admin, "prueba.revertida")
        raise RuntimeError("falla la operación auditada")
    assert not EventoAuditoria.objects.filter(accion="prueba.revertida").exists()


def test_api_auditoria_solo_administradores(tres_eventos, admin, usuario, cliente, api):
    assert api.get("/api/v1/auditoria/eventos/").status_code == 401
    r = cliente(usuario).get("/api/v1/auditoria/eventos/")
    assert r.status_code == 403
    assert r.data["codigo"] == "requiere_administrador"

    c = cliente(admin)
    r = c.get("/api/v1/auditoria/eventos/", {"accion": "prueba."})
    assert r.status_code == 200
    assert r.data["count"] == 3
    r = c.get("/api/v1/auditoria/eventos/verificar/")
    assert r.status_code == 200 and r.data["integra"] is True


def test_api_auditoria_es_de_solo_lectura(tres_eventos, admin, cliente):
    c = cliente(admin)
    evento = tres_eventos[0]
    assert c.delete(f"/api/v1/auditoria/eventos/{evento.pk}/").status_code == 405
    assert c.patch(f"/api/v1/auditoria/eventos/{evento.pk}/", {"accion": "x"}, format="json").status_code == 405
    assert c.post("/api/v1/auditoria/eventos/", {"accion": "x"}, format="json").status_code == 405
