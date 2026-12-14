"""
Resolución del acceso efectivo por carpeta (RN-11).

Regla: el nivel efectivo de un usuario sobre una carpeta es el del permiso
explícito más cercano subiendo por el árbol (la propia carpeta primero). Si no
hay ninguno, es Sin acceso. Los administradores tienen Edición en todas.
"""

from functools import reduce
from operator import or_

from django.db.models import Q
from rest_framework.exceptions import NotFound

from apps.core.errores import SinPermiso

from .models import ORDEN_NIVEL, Carpeta, NivelAcceso, PermisoCarpeta


def _ids_de_ruta(ruta):
    return [int(x) for x in ruta.strip("/").split("/") if x]


class ResolutorAcceso:
    """Carga UNA vez los permisos explícitos del usuario y resuelve sin más consultas."""

    def __init__(self, usuario):
        self.usuario = usuario
        self.es_admin = bool(usuario and usuario.is_authenticated and usuario.es_admin)
        self._explicitos = {}
        if usuario and usuario.is_authenticated and not self.es_admin:
            self._explicitos = dict(
                PermisoCarpeta.objects.filter(usuario=usuario).values_list("carpeta_id", "nivel")
            )
        self._visibles = None

    def nivel_y_origen(self, carpeta=None, *, ruta=None):
        """(nivel, id de la carpeta de donde se hereda o None)."""
        if self.es_admin:
            return NivelAcceso.EDICION, None
        if not (self.usuario and self.usuario.is_active):
            return NivelAcceso.SIN_ACCESO, None
        for cid in reversed(_ids_de_ruta(ruta if ruta is not None else carpeta.ruta)):
            if cid in self._explicitos:
                return self._explicitos[cid], cid
        return NivelAcceso.SIN_ACCESO, None

    def nivel(self, carpeta=None, *, ruta=None):
        return self.nivel_y_origen(carpeta, ruta=ruta)[0]

    def puede(self, carpeta, nivel_minimo):
        return ORDEN_NIVEL[self.nivel(carpeta)] >= ORDEN_NIVEL[nivel_minimo]

    def ids_visibles(self):
        """None = todas (administrador). Si no, el conjunto de ids con al menos Solo lectura."""
        if self.es_admin:
            return None
        if self._visibles is not None:
            return self._visibles
        concedidas = [cid for cid, nivel in self._explicitos.items() if nivel != NivelAcceso.SIN_ACCESO]
        visibles = set()
        if concedidas:
            rutas = Carpeta.objects.filter(id__in=concedidas).values_list("ruta", flat=True)
            filtro = reduce(or_, (Q(ruta__startswith=r) for r in rutas))
            for cid, ruta in Carpeta.objects.filter(filtro).values_list("id", "ruta"):
                if self.nivel(ruta=ruta) != NivelAcceso.SIN_ACCESO:
                    visibles.add(cid)
        self._visibles = visibles
        return visibles

    def carpetas_visibles(self):
        ids = self.ids_visibles()
        qs = Carpeta.objects.all()
        return qs if ids is None else qs.filter(id__in=ids)

    def padre_visible(self, carpeta):
        """Ancestro visible más cercano (para armar el árbol de quien no ve la raíz)."""
        ids = carpeta.ids_ruta[:-1]
        if not ids:
            return None
        visibles = self.ids_visibles()
        if visibles is None:
            return carpeta.padre_id
        return next((cid for cid in reversed(ids) if cid in visibles), None)

    def migas(self, carpeta):
        """Migas de pan: solo ancestros visibles, desde la raíz."""
        ids = carpeta.ids_ruta
        visibles = self.ids_visibles()
        if visibles is not None:
            ids = [cid for cid in ids if cid in visibles]
        por_id = Carpeta.objects.in_bulk(ids)
        return [{"id": cid, "nombre": por_id[cid].nombre} for cid in ids if cid in por_id]

    def exigir(self, carpeta, nivel_minimo):
        """
        Lanza 404 si el usuario no ve la carpeta (no se revela que existe) y 403
        si la ve pero no tiene el nivel necesario.
        """
        nivel = self.nivel(carpeta)
        if nivel == NivelAcceso.SIN_ACCESO:
            raise NotFound()
        if ORDEN_NIVEL[nivel] < ORDEN_NIVEL[nivel_minimo]:
            raise SinPermiso(
                "No tienes permiso de edición en esta carpeta.", codigo="requiere_edicion"
            )
        return nivel
