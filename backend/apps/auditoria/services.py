"""
Servicio de auditoría encadenada por hash.

`registrar_evento` es la ÚNICA forma de escribir en la auditoría. Debe
ejecutarse dentro de la misma transacción que la operación auditada: si la
operación falla, el evento tampoco queda; si el evento falla, la operación se
revierte.
"""

import hashlib
import json
from datetime import timezone as dt_timezone

from django.db import connection, transaction
from django.utils import timezone

from .models import EventoAuditoria

# Clave del advisory lock de PostgreSQL que serializa las inserciones, para que
# dos transacciones concurrentes no encadenen sobre el mismo evento anterior.
_LOCK_AUDITORIA = 7_301_734_401


def _normalizar(datos):
    """Fuerza un JSON estable (lo que se guarda es exactamente lo que se hashea)."""
    return json.loads(json.dumps(datos or {}, default=str, ensure_ascii=False))


def calcular_hash(*, secuencia, fecha, actor_id, actor_repr, accion, objeto_tipo, objeto_id,
                  objeto_repr, datos, ip, user_agent, hash_anterior):
    contenido = {
        "secuencia": secuencia,
        "fecha": fecha.astimezone(dt_timezone.utc).isoformat(),
        "actor_id": actor_id,
        "actor_repr": actor_repr,
        "accion": accion,
        "objeto_tipo": objeto_tipo,
        "objeto_id": objeto_id,
        "objeto_repr": objeto_repr,
        "datos": datos,
        "ip": ip,
        "user_agent": user_agent,
        "hash_anterior": hash_anterior,
    }
    canonico = json.dumps(contenido, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _hash_de(evento):
    return calcular_hash(
        secuencia=evento.secuencia,
        fecha=evento.fecha,
        actor_id=evento.actor_id,
        actor_repr=evento.actor_repr,
        accion=evento.accion,
        objeto_tipo=evento.objeto_tipo,
        objeto_id=evento.objeto_id,
        objeto_repr=evento.objeto_repr,
        datos=evento.datos,
        ip=evento.ip,
        user_agent=evento.user_agent,
        hash_anterior=evento.hash_anterior,
    )


def registrar_evento(ctx, accion, objeto=None, datos=None, *, objeto_tipo=None, objeto_id=None,
                     objeto_repr=None):
    """
    Registra un evento de auditoría.

    ctx: apps.core.contexto.Contexto (quién y desde qué IP).
    objeto: instancia de modelo afectada (opcional); también se puede indicar
            objeto_tipo / objeto_id / objeto_repr a mano.
    datos: dict con el detalle (p. ej. {"antes": {...}, "despues": {...}, "motivo": "..."}).
    """
    if objeto is not None:
        objeto_tipo = objeto_tipo or objeto._meta.label_lower
        objeto_id = objeto_id or str(objeto.pk)
        objeto_repr = objeto_repr or str(objeto)[:255]

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK_AUDITORIA])
        ultimo = EventoAuditoria.objects.order_by("-secuencia").values("secuencia", "hash").first()
        secuencia = (ultimo["secuencia"] + 1) if ultimo else 1
        hash_anterior = ultimo["hash"] if ultimo else EventoAuditoria.HASH_GENESIS

        actor = ctx.actor
        evento = EventoAuditoria(
            secuencia=secuencia,
            fecha=timezone.now(),
            actor=actor,
            actor_repr=(actor.email if actor else ""),
            accion=accion,
            objeto_tipo=objeto_tipo or "",
            objeto_id=str(objeto_id) if objeto_id is not None else "",
            objeto_repr=(objeto_repr or "")[:255],
            datos=_normalizar(datos),
            ip=ctx.ip,
            user_agent=(ctx.user_agent or "")[:300],
            hash_anterior=hash_anterior,
        )
        evento.hash = _hash_de(evento)
        evento.save()
        return evento


def verificar_cadena(desde_secuencia=1):
    """
    Recorre la auditoría en orden y comprueba: secuencia sin huecos, enlace con
    el hash anterior y hash propio. Devuelve un dict con el resultado y, si la
    cadena está rota, el primer evento con problemas.
    """
    esperado_anterior = None
    esperada_secuencia = desde_secuencia
    verificados = 0
    if desde_secuencia > 1:
        previo = EventoAuditoria.objects.filter(secuencia=desde_secuencia - 1).values("hash").first()
        esperado_anterior = previo["hash"] if previo else None
    else:
        esperado_anterior = EventoAuditoria.HASH_GENESIS

    qs = EventoAuditoria.objects.filter(secuencia__gte=desde_secuencia).order_by("secuencia")
    for evento in qs.iterator(chunk_size=2000):
        problema = None
        if evento.secuencia != esperada_secuencia:
            problema = f"Falta el evento #{esperada_secuencia} (secuencia con huecos)."
        elif esperado_anterior is not None and evento.hash_anterior != esperado_anterior:
            problema = "El enlace con el evento anterior no coincide."
        elif _hash_de(evento) != evento.hash:
            problema = "El contenido del evento fue alterado (el hash no coincide)."
        if problema:
            return {
                "integra": False,
                "eventos_verificados": verificados,
                "primer_error": {"secuencia": evento.secuencia, "id": evento.pk, "problema": problema},
            }
        esperado_anterior = evento.hash
        esperada_secuencia += 1
        verificados += 1

    return {"integra": True, "eventos_verificados": verificados, "primer_error": None}


def ancla_actual():
    """Último eslabón de la cadena, para guardarlo fuera de la base de datos."""
    ultimo = EventoAuditoria.objects.order_by("-secuencia").first()
    if not ultimo:
        return None
    return {"secuencia": ultimo.secuencia, "hash": ultimo.hash, "fecha": ultimo.fecha.isoformat()}
