"""Servicios de carpetas y de la matriz de permisos por carpeta."""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import F, Value
from django.db.models.functions import Concat, Substr

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso

from .acceso import ResolutorAcceso
from .models import Carpeta, NivelAcceso, PermisoCarpeta

Usuario = get_user_model()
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
    """
    En la raíz solo crean los administradores; dentro de una carpeta, quien
    tenga Edición en ella.
    """
    nombre = _limpiar_nombre(nombre)
    if padre is None:
        _exigir_admin(ctx, "Solo un administrador puede crear carpetas en la raíz.")
    else:
        ResolutorAcceso(ctx.actor).exigir(padre, NivelAcceso.EDICION)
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
    carpeta = Carpeta.objects.select_for_update().get(pk=carpeta.pk)
    resolutor = ResolutorAcceso(ctx.actor)
    resolutor.exigir(carpeta, NivelAcceso.EDICION)
    antes = _foto(carpeta)

    nuevo_nombre = carpeta.nombre if nombre is SIN_CAMBIO else _limpiar_nombre(nombre)
    nuevo_padre = carpeta.padre if padre is SIN_CAMBIO else padre
    mueve = nuevo_padre != carpeta.padre

    if mueve:
        if nuevo_padre is None:
            _exigir_admin(ctx, "Solo un administrador puede mover carpetas a la raíz.")
        else:
            resolutor.exigir(nuevo_padre, NivelAcceso.EDICION)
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
    permisos = list(carpeta.permisos.values("usuario_id", "nivel"))
    registrar_evento(ctx, acciones.CARPETA_ELIMINADA, carpeta, {"antes": _foto(carpeta), "permisos": permisos})
    carpeta.delete()


# --------------------------------------------------------------------------- #
# Matriz de permisos
# --------------------------------------------------------------------------- #
@transaction.atomic
def asignar_permisos(ctx, carpeta, cambios, motivo=""):
    """
    Aplica cambios a la matriz de permisos de una carpeta.

    cambios: lista de {"usuario": Usuario, "nivel": NivelAcceso | None}.
             nivel=None elimina el permiso explícito (vuelve a heredar).
    Cada cambio efectivo queda en la auditoría con valor anterior y nuevo.
    """
    _exigir_admin(ctx, "Solo un administrador puede cambiar los permisos de una carpeta.")
    vistos = set()
    for cambio in cambios:
        usuario = cambio["usuario"]
        if usuario.pk in vistos:
            raise ErrorNegocio("Un usuario aparece más de una vez en los cambios.", codigo="usuario_repetido")
        vistos.add(usuario.pk)
        if usuario.es_admin:
            raise ErrorNegocio(
                f"{usuario.email} es administrador y ya tiene acceso a todas las carpetas.",
                codigo="usuario_es_admin",
            )

    aplicados = []
    for cambio in cambios:
        usuario, nivel = cambio["usuario"], cambio["nivel"]
        actual = PermisoCarpeta.objects.select_for_update().filter(carpeta=carpeta, usuario=usuario).first()
        antes = actual.nivel if actual else None
        if antes == nivel:
            continue
        if nivel is None:
            actual.delete()
        elif actual:
            actual.nivel = nivel
            actual.asignado_por = ctx.actor
            actual.save()
        else:
            PermisoCarpeta.objects.create(carpeta=carpeta, usuario=usuario, nivel=nivel, asignado_por=ctx.actor)
        registrar_evento(
            ctx,
            acciones.PERMISO_CARPETA_CAMBIADO,
            carpeta,
            {"usuario_id": usuario.pk, "usuario_email": usuario.email, "antes": antes, "despues": nivel, "motivo": motivo},
        )
        aplicados.append({"usuario_id": usuario.pk, "antes": antes, "despues": nivel})
    return aplicados


def matriz_permisos(carpeta, incluir_inactivos=False):
    """
    Para cada usuario: nivel explícito en esta carpeta, nivel efectivo y de
    qué carpeta se hereda. Los administradores aparecen con Edición por rol.
    """
    ids = carpeta.ids_ruta
    explicitos = {}  # usuario_id -> {carpeta_id: nivel}
    for usuario_id, carpeta_id, nivel in PermisoCarpeta.objects.filter(carpeta_id__in=ids).values_list(
        "usuario_id", "carpeta_id", "nivel"
    ):
        explicitos.setdefault(usuario_id, {})[carpeta_id] = nivel
    nombres = dict(Carpeta.objects.filter(id__in=ids).values_list("id", "nombre"))

    usuarios = Usuario.objects.all().order_by("nombre", "apellidos")
    if not incluir_inactivos:
        usuarios = usuarios.filter(is_active=True)

    filas = []
    for usuario in usuarios:
        propios = explicitos.get(usuario.pk, {})
        if usuario.es_admin:
            efectivo, origen, por_rol = NivelAcceso.EDICION, None, True
        else:
            por_rol = False
            efectivo, origen = NivelAcceso.SIN_ACCESO, None
            for cid in reversed(ids):
                if cid in propios:
                    efectivo, origen = propios[cid], cid
                    break
        filas.append({
            "usuario": usuario,
            "nivel_explicito": propios.get(carpeta.pk),
            "nivel_efectivo": efectivo,
            "por_rol_administrador": por_rol,
            "heredado_de": (
                {"id": origen, "nombre": nombres.get(origen)} if origen and origen != carpeta.pk else None
            ),
        })
    return filas
