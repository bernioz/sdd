"""
Resolución del acceso efectivo por carpeta (supuesto S-153, reemplaza RN-11 por persona).

El acceso se da por ÁREAS, no por persona:
- Una carpeta puede tener varias áreas. Sus usuarios ven la carpeta (y sus
  subcarpetas) y pueden subir archivos en ella (nivel Edición).
- Una carpeta compartida (o dentro de una compartida), como Reglamentos o
  Circulares, la ven todos los usuarios con área (Solo lectura); suben ahí los
  firmantes (FES y FEA) y los administradores.
- Los firmantes ven todas las carpetas (Solo lectura donde su área no tiene
  acceso): así consultan los documentos públicos de todas las áreas.
- Un usuario sin área (o con el área desactivada) no ve ninguna carpeta.
- Los administradores tienen Edición en todas.

Qué puede hacer cada uno con los DOCUMENTOS de la carpeta (editar solo lo
propio, etc.) lo decide `apps.documentos.acceso`.
"""

from functools import reduce
from operator import or_

from django.db.models import Q
from rest_framework.exceptions import NotFound

from apps.core.errores import SinPermiso
from apps.usuarios.models import Area

from .models import ORDEN_NIVEL, Carpeta, NivelAcceso


def _ids_de_ruta(ruta):
    return [int(x) for x in ruta.strip("/").split("/") if x]


def area_efectiva_id(usuario):
    """Id del área del usuario si existe y está activa; si no, None."""
    area_id = getattr(usuario, "area_id", None)
    if area_id is None:
        return None
    area = usuario.area
    return area_id if area.activa else None


class ResolutorAcceso:
    """Carga UNA vez las carpetas de su área y las compartidas, y resuelve sin más consultas."""

    def __init__(self, usuario):
        self.usuario = usuario
        autenticado = bool(usuario and usuario.is_authenticated)
        self.es_admin = autenticado and usuario.es_admin
        self.activo = autenticado and usuario.is_active
        self.es_firmante = self.activo and usuario.es_firmante_autorizado
        self.area_id = area_efectiva_id(usuario) if self.activo else None
        self._de_area = set()
        self._compartidas = set()
        if self.activo and not self.es_admin and (self.area_id or self.es_firmante):
            if self.area_id:
                # S-162: el área principal ve también las carpetas de sus subáreas activas.
                areas = [self.area_id, *Area.objects.filter(padre_id=self.area_id, activa=True).values_list("id", flat=True)]
                self._de_area = set(
                    Carpeta.areas.through.objects.filter(area_id__in=areas).values_list("carpeta_id", flat=True)
                )
            self._compartidas = set(Carpeta.objects.filter(compartida=True).values_list("id", flat=True))
        self._visibles = None

    def nivel_y_origen(self, carpeta=None, *, ruta=None):
        """(nivel, id de la carpeta de donde viene el acceso o None)."""
        if self.es_admin:
            return NivelAcceso.EDICION, None
        if not self.activo:
            return NivelAcceso.SIN_ACCESO, None
        ids = _ids_de_ruta(ruta if ruta is not None else carpeta.ruta)
        for cid in reversed(ids):
            if cid in self._de_area:
                return NivelAcceso.EDICION, cid
        for cid in reversed(ids):
            if cid in self._compartidas:
                return (NivelAcceso.EDICION if self.es_firmante else NivelAcceso.LECTURA), cid
        if self.es_firmante:
            return NivelAcceso.LECTURA, None
        return NivelAcceso.SIN_ACCESO, None

    def nivel(self, carpeta=None, *, ruta=None):
        return self.nivel_y_origen(carpeta, ruta=ruta)[0]

    def puede(self, carpeta, nivel_minimo):
        return ORDEN_NIVEL[self.nivel(carpeta)] >= ORDEN_NIVEL[nivel_minimo]

    def ids_visibles(self):
        """None = todas sin restricciones (administrador). Si no, el conjunto de ids con al menos Solo lectura."""
        if self.es_admin:
            return None
        if self._visibles is not None:
            return self._visibles
        if not self.activo:
            self._visibles = set()
        elif self.es_firmante:
            self._visibles = set(Carpeta.objects.values_list("id", flat=True))
        else:
            raices = self._de_area | self._compartidas
            visibles = set()
            if raices:
                rutas = Carpeta.objects.filter(id__in=raices).values_list("ruta", flat=True)
                filtro = reduce(or_, (Q(ruta__startswith=r) for r in rutas))
                visibles = set(Carpeta.objects.filter(filtro).values_list("id", flat=True))
            self._visibles = visibles
        return self._visibles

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
                "No puedes subir archivos en esta carpeta: tu área no tiene acceso a ella.",
                codigo="requiere_edicion",
            )
        return nivel


def acceso_de_carpeta(carpeta):
    """
    Configuración de acceso de una carpeta para el administrador: áreas y
    «compartida» propias, y lo que hereda de sus carpetas superiores.
    """
    ancestros = carpeta.ids_ruta[:-1]
    nombres = dict(Carpeta.objects.filter(id__in=ancestros).values_list("id", "nombre"))
    heredadas = []
    vistos = set()
    for cid in reversed(ancestros):
        for area in Carpeta.objects.get(pk=cid).areas.select_related("padre"):
            if area.pk not in vistos:
                vistos.add(area.pk)
                heredadas.append({"area": area, "desde": {"id": cid, "nombre": nombres.get(cid)}})
    compartida_desde = next(
        (cid for cid in reversed(ancestros) if Carpeta.objects.filter(pk=cid, compartida=True).exists()), None
    )
    return {
        "carpeta": carpeta,
        "compartida": carpeta.compartida,
        "compartida_heredada_de": (
            {"id": compartida_desde, "nombre": nombres.get(compartida_desde)} if compartida_desde else None
        ),
        "areas": list(carpeta.areas.select_related("padre")),
        "areas_heredadas": heredadas,
    }
