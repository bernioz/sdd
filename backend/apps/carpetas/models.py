from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class NivelAcceso(models.TextChoices):
    SIN_ACCESO = "SIN_ACCESO", "Sin acceso"
    LECTURA = "LECTURA", "Solo lectura"
    EDICION = "EDICION", "Edición"


ORDEN_NIVEL = {NivelAcceso.SIN_ACCESO: 0, NivelAcceso.LECTURA: 1, NivelAcceso.EDICION: 2}


class Carpeta(models.Model):
    """
    Carpeta del árbol documental.

    `ruta` es un camino materializado con los ids desde la raíz, p. ej.
    "/3/17/42/". Permite obtener ancestros sin consultas recursivas y
    descendientes con un `LIKE '/3/17/%'` indexado.
    """

    nombre = models.CharField(max_length=200)
    padre = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="hijas")
    ruta = models.CharField(max_length=2000, editable=False)
    profundidad = models.PositiveSmallIntegerField(default=0, editable=False)
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "carpeta"
        verbose_name_plural = "carpetas"
        constraints = [
            models.UniqueConstraint(
                Lower("nombre"),
                "padre",
                name="carpeta_nombre_unico_en_padre",
                nulls_distinct=False,
                violation_error_message="Ya existe una carpeta con ese nombre en esta ubicación.",
            ),
        ]
        indexes = [models.Index(fields=["ruta"], name="carpeta_ruta_idx", opclasses=["varchar_pattern_ops"])]

    def __str__(self):
        return self.nombre

    @property
    def ids_ruta(self):
        """Ids desde la raíz hasta esta carpeta (inclusive)."""
        return [int(x) for x in self.ruta.strip("/").split("/") if x]


class PermisoCarpeta(models.Model):
    """
    Nivel de acceso EXPLÍCITO de un usuario sobre una carpeta (HU-05).

    El nivel efectivo se hereda del ancestro más cercano con un permiso
    explícito; sin ninguno, es Sin acceso. Un "Sin acceso" explícito en una
    subcarpeta corta la herencia. Los administradores ven todas las carpetas.
    """

    carpeta = models.ForeignKey(Carpeta, on_delete=models.CASCADE, related_name="permisos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="permisos_carpeta")
    nivel = models.CharField(max_length=10, choices=NivelAcceso.choices)
    asignado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    fecha_asignacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "permiso de carpeta"
        verbose_name_plural = "permisos de carpeta"
        constraints = [
            models.UniqueConstraint(fields=["carpeta", "usuario"], name="permiso_carpeta_unico"),
        ]

    def __str__(self):
        return f"{self.usuario} → {self.carpeta}: {self.get_nivel_display()}"
