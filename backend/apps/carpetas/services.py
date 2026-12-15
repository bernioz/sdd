"""Servicios de carpetas y de su acceso por áreas (S-153)."""

from django.db import IntegrityError, transaction
from django.db.models import F, Value
from django.db.models.functions import Concat, Substr

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso

from .models import Carpeta

SIN_CAMBIO = object()


def _exigir_admin(ctx, mensaje="Esta acción es exclusiva de administradores."):
    if not (ctx.actor and ctx.actor.es_admin):
        raise SinPermiso(mensaje, codigo="requiere_administrador")


def _limpiar_nombre(nombre):
    nombre = (nombre or "").strip()
    if not nombre:
        raise ErrorNegocio("El nombre de la carpeta es obligatorio.", codigo="nombre_vacio")
    if "/" in nombre:
        raise ErrorNegocio("El nombre de la carpeta no puede contener «/».", codigo="nombre_invalido")
    return nombre


def _validar_nombre_libre(nombre, padre, excluir_pk=None):
    qs = Carpeta.objects.filter(nombre__iexact=nombre, padre=padre)
    if excluir_pk:
        qs = qs.exclude(pk=excluir_pk)
    if qs.exists():
        raise Conflicto("Ya existe una carpeta con ese nombre en esta ubicación.", codigo="carpeta_duplicada")


def _guardar(carpeta, **kwargs):
    try:
        with transaction.atomic():
            carpeta.save(**kwargs)
    except IntegrityError as exc:
        raise Conflicto(
            "Ya existe una carpeta con ese nombre en esta ubicación.", codigo="carpeta_duplicada"
        ) from exc


def _foto(carpeta):
    return {"nombre": carpeta.nombre, "padre_id": carpeta.padre_id, "ruta": carpeta.ruta}


@transaction.atomic
def crear_carpeta(ctx, *, nombre, padre=None):
    """La estructura de carpetas la mantienen solo los administradores (supuesto S-153)."""
    nombre = _limpiar_nombre(nombre)
    _exigir_admin(ctx, "Solo un administrador puede crear carpetas.")
    _validar_nombre_libre(nombre, padre)

    carpeta = Carpeta(
        nombre=nombre,
        padre=padre,
        ruta="",
        profundidad=(padre.profundidad + 1) if padre else 0,
        creada_por=ctx.actor,
    )
    _guardar(carpeta)
    carpeta.ruta = f"{padre.ruta if padre else '/'}{carpeta.pk}/"
    carpeta.save(update_fields=["ruta"])
    registrar_evento(ctx, acciones.CARPETA_CREADA, carpeta, {"despues": _foto(carpeta)})
    return carpeta


@transaction.atomic
def actualizar_carpeta(ctx, carpeta, *, nombre=SIN_CAMBIO, padre=SIN_CAMBIO):
    """Renombra y/o mueve una carpeta (con todo su subárbol)."""
    _exigir_admin(ctx, "Solo un administrador puede renombrar o mover carpetas.")
    carpeta = Carpeta.objects.select_for_update().get(pk=carpeta.pk)
    antes = _foto(carpeta)

    nuevo_nombre = carpeta.nombre if nombre is SIN_CAMBIO else _limpiar_nombre(nombre)
    nuevo_padre = carpeta.padre if padre is SIN_CAMBIO else padre
    mueve = nuevo_padre != carpeta.padre

    if mueve:
        if nuevo_padre is not None:
            if nuevo_padre.ruta.startswith(carpeta.ruta):
                raise ErrorNegocio(
                    "No se puede mover una carpeta dentro de sí misma o de una de sus subcarpetas.",
                    codigo="movimiento_circular",
                )
    if nuevo_nombre.lower() != carpeta.nombre.lower() or mueve:
        _validar_nombre_libre(nuevo_nombre, nuevo_padre, excluir_pk=carpeta.pk)

    carpeta.nombre = nuevo_nombre
    if mueve:
        ruta_vieja = carpeta.ruta
        ruta_nueva = f"{nuevo_padre.ruta if nuevo_padre else '/'}{carpeta.pk}/"
        delta = ((nuevo_padre.profundidad + 1) if nuevo_padre else 0) - carpeta.profundidad
        carpeta.padre = nuevo_padre
        _guardar(carpeta)
        # Reescribe la ruta de la carpeta y de todo su subárbol.
        Carpeta.objects.filter(ruta__startswith=ruta_vieja).update(
            ruta=Concat(Value(ruta_nueva), Substr("ruta", len(ruta_vieja) + 1)),
            profundidad=F("profundidad") + delta,
        )
        carpeta.refresh_from_db()
    else:
        _guardar(carpeta)

    despues = _foto(carpeta)
    if despues != antes:
        accion = acciones.CARPETA_MOVIDA if mueve else acciones.CARPETA_ACTUALIZADA
        registrar_evento(ctx, accion, carpeta, {"antes": antes, "despues": despues})
    return carpeta


@transaction.atomic
def eliminar_carpeta(ctx, carpeta):
    """Solo administradores y solo carpetas vacías."""
    _exigir_admin(ctx)
    carpeta = Carpeta.objects.select_for_update().get(pk=carpeta.pk)
    if carpeta.hijas.exists():
        raise Conflicto("La carpeta no está vacía: tiene subcarpetas.", codigo="carpeta_no_vacia")
    if carpeta.documentos.exists():  # incluye los que están en la papelera
        raise Conflicto("La carpeta no está vacía: contiene documentos.", codigo="carpeta_no_vacia")
    areas = list(carpeta.areas.values_list("id", flat=True))
    registrar_evento(
        ctx, acciones.CARPETA_ELIMINADA, carpeta,
        {"antes": _foto(carpeta), "areas": areas, "compartida": carpeta.compartida},
    )
    carpeta.delete()


# --------------------------------------------------------------------------- #
# Acceso por áreas (S-153)
# --------------------------------------------------------------------------- #
@transaction.atomic
def configurar_acceso(ctx, carpeta, *, areas, compartida, motivo=""):
    """
    Define qué áreas tienen acceso a la carpeta y si es compartida. Las
    subcarpetas lo heredan. El cambio queda en la auditoría con antes y después.
    """
    from apps.usuarios.models import Area

    _exigir_admin(ctx, "Solo un administrador puede cambiar el acceso de una carpeta.")
    carpeta = Carpeta.objects.select_for_update().get(pk=carpeta.pk)
    ids = sorted({a.pk for a in areas})
    inactivas = [a.nombre for a in Area.objects.filter(pk__in=ids, activa=False)]
    if inactivas:
        raise ErrorNegocio(
            f"Estas áreas están desactivadas: {', '.join(inactivas)}.", codigo="area_inactiva"
        )
    antes = {"areas": sorted(carpeta.areas.values_list("id", flat=True)), "compartida": carpeta.compartida}
    despues = {"areas": ids, "compartida": bool(compartida)}
    if antes == despues:
        return carpeta
    carpeta.areas.set(ids)
    if carpeta.compartida != despues["compartida"]:
        carpeta.compartida = despues["compartida"]
        carpeta.save(update_fields=["compartida", "fecha_actualizacion"])
    nombres = dict(Area.objects.filter(pk__in=set(antes["areas"]) | set(ids)).values_list("id", "nombre"))
    registrar_evento(
        ctx,
        acciones.ACCESO_CARPETA_CAMBIADO,
        carpeta,
        {
            "antes": {**antes, "areas_nombres": [nombres.get(i) for i in antes["areas"]]},
            "despues": {**despues, "areas_nombres": [nombres.get(i) for i in ids]},
            "motivo": motivo,
        },
    )
    return carpeta
