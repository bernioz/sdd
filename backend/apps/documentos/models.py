import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.utils import timezone

from apps.core.almacenamiento import almacenamiento_privado
from apps.flujos.models import TipoFirma

from .constantes import Estado, Visibilidad


class EstadoProtegido(Exception):
    """El estado solo cambia mediante apps.documentos.estados.transicionar()."""


class VersionInmutable(Exception):
    """Se intentó modificar o eliminar una versión firmada, o el contenido de una versión."""


# --------------------------------------------------------------------------- #
# Documento
# --------------------------------------------------------------------------- #
class DocumentoQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if "estado" in kwargs:
            raise EstadoProtegido("El estado solo se cambia con transicionar().")
        return super().update(**kwargs)


class Documento(models.Model):
    titulo = models.CharField(max_length=255)
    carpeta = models.ForeignKey("carpetas.Carpeta", on_delete=models.PROTECT, related_name="documentos")
    # La categoría no cambia después de subir el documento (un cambio de flujo
    # cambia la regla de la versión, no la categoría).
    categoria = models.ForeignKey("flujos.Categoria", on_delete=models.PROTECT, related_name="documentos")
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="documentos")
    etiquetas = ArrayField(models.CharField(max_length=50), default=list, blank=True)
    fecha_vencimiento = models.DateField(null=True, blank=True)
    visibilidad = models.CharField(
        max_length=12, choices=Visibilidad.choices, default=Visibilidad.PUBLICO, db_index=True
    )
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.BORRADOR, db_index=True)
    fecha_estado = models.DateTimeField(default=timezone.now)
    version_actual = models.ForeignKey(
        "VersionDocumento", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    en_papelera = models.BooleanField(default=False, db_index=True)
    fecha_papelera = models.DateTimeField(null=True, blank=True)
    enviado_a_papelera_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)
    # Vector de búsqueda en español (título A, etiquetas B, nombre de archivo C).
    # Lo mantiene un trigger de PostgreSQL (migración 0005): no se escribe desde Django.
    busqueda = SearchVectorField(null=True, editable=False)

    objects = DocumentoQuerySet.as_manager()

    class Meta:
        ordering = ["-fecha_actualizacion"]
        verbose_name = "documento"
        verbose_name_plural = "documentos"
        indexes = [
            GinIndex(fields=["etiquetas"], name="documento_etiquetas_gin"),
            models.Index(fields=["carpeta", "en_papelera"], name="documento_carpeta_papelera"),
            GinIndex(fields=["busqueda"], name="documento_busqueda_gin"),
            models.Index(fields=["estado", "fecha_vencimiento"], name="documento_estado_vence"),
        ]

    def __str__(self):
        return self.titulo

    # --- protección del estado -------------------------------------------
    @classmethod
    def from_db(cls, db, field_names, values):
        instancia = super().from_db(db, field_names, values)
        instancia._estado_guardado = instancia.__dict__.get("estado")
        return instancia

    def refresh_from_db(self, *args, **kwargs):
        super().refresh_from_db(*args, **kwargs)
        self._estado_guardado = self.estado

    def save(self, *args, **kwargs):
        autorizado = getattr(self, "_transicion_autorizada", False)
        if self._state.adding:
            if self.estado != Estado.BORRADOR:
                raise EstadoProtegido("Un documento nuevo siempre nace en Borrador.")
        elif self.estado != getattr(self, "_estado_guardado", self.estado) and not autorizado:
            raise EstadoProtegido("El estado solo se cambia con transicionar().")
        super().save(*args, **kwargs)
        self._estado_guardado = self.estado
        self._transicion_autorizada = False


# --------------------------------------------------------------------------- #
# Versiones
# --------------------------------------------------------------------------- #
# Campos que definen el contenido de una versión: nunca cambian, esté o no firmada.
CAMPOS_CONTENIDO = ("documento_id", "numero", "archivo", "nombre_original", "extension", "tipo_mime", "tamano", "sha256")


_NOMBRES_CONTENIDO = {c.removesuffix("_id") for c in CAMPOS_CONTENIDO} | set(CAMPOS_CONTENIDO)


def ruta_version(instancia, nombre):
    # Nombre aleatorio y sin extensión: no se adivina ni se ejecuta.
    ahora = timezone.now()
    return f"versiones/{ahora:%Y}/{ahora:%m}/{uuid.uuid4().hex}"


class VersionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if self.filter(firmada=True).exists():
            raise VersionInmutable("Una versión firmada es inmutable.")
        if set(kwargs) & _NOMBRES_CONTENIDO:
            raise VersionInmutable("El contenido de una versión no se modifica: sube una nueva versión.")
        return super().update(**kwargs)

    def delete(self):
        if self.filter(firmada=True).exists():
            raise VersionInmutable("Una versión firmada no se puede eliminar.")
        return super().delete()


class VersionDocumento(models.Model):
    """
    Versión de un documento. Su archivo y su hash nunca cambian. Si está
    firmada, la fila completa es inmutable (RN-06), lo que además se refuerza
    con un trigger de PostgreSQL (migración 0002).

    El flujo (aprobación y firma) se congela en cada versión al subirla, según
    las reglas vigentes en ese momento (RN-01, RN-05, CU-05).
    """

    documento = models.ForeignKey(Documento, on_delete=models.PROTECT, related_name="versiones")
    numero = models.PositiveIntegerField()
    archivo = models.FileField(storage=almacenamiento_privado, upload_to=ruta_version, max_length=255)
    nombre_original = models.CharField(max_length=255)
    extension = models.CharField(max_length=10)
    tipo_mime = models.CharField(max_length=120)
    tamano = models.PositiveBigIntegerField(help_text="Bytes.")
    sha256 = models.CharField(max_length=64, db_index=True)
    nota_cambios = models.CharField(max_length=1000, blank=True)

    # Flujo congelado
    requiere_aprobacion = models.BooleanField()
    tipo_firma = models.CharField(max_length=10, choices=TipoFirma.choices)
    aprobador = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # Firmante único elegido por el autor (FES) o asignado automáticamente
    # (el Firmante FEA designado). Solo él puede firmar esta versión. La
    # reasignación está prevista (se haría cambiando este campo antes de la
    # firma, con auditoría), pero aún no se implementa.
    firmante = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    origen_flujo = models.CharField(max_length=10, help_text="categoria | carpeta | solicitud")
    origen_flujo_id = models.PositiveIntegerField()

    # Firma (se completa en la fase de firmas). Al marcarse firmada, la fila queda bloqueada.
    # Dónde va el timbre de firma (solo PDFs generados con «Crear archivo»):
    # {"pagina": índice desde 0, "x", "y", "ancho", "alto": puntos PDF}. null = sin timbre.
    zona_firma = models.JSONField(null=True, blank=True)
    firmada = models.BooleanField(default=False)
    archivo_sellado = models.FileField(
        storage=almacenamiento_privado, upload_to=ruta_version, max_length=255, null=True, blank=True
    )
    sha256_sellado = models.CharField(max_length=64, blank=True)

    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    objects = VersionQuerySet.as_manager()

    class Meta:
        ordering = ["-numero"]
        verbose_name = "versión de documento"
        verbose_name_plural = "versiones de documento"
        constraints = [
            models.UniqueConstraint(fields=["documento", "numero"], name="version_numero_unico"),
            models.CheckConstraint(condition=models.Q(numero__gte=1), name="version_numero_positivo"),
            models.CheckConstraint(
                condition=models.Q(tipo_firma=TipoFirma.SIN_FIRMA, firmante__isnull=True)
                | (~models.Q(tipo_firma=TipoFirma.SIN_FIRMA) & models.Q(firmante__isnull=False)),
                name="version_firmante_si_requiere_firma",
                violation_error_message="Una versión con firma debe tener firmante asignado (y solo ella).",
            ),
        ]

    def __str__(self):
        return f"{self.documento} v{self.numero}"

    @property
    def requiere_firma(self):
        return self.tipo_firma != TipoFirma.SIN_FIRMA

    @classmethod
    def from_db(cls, db, field_names, values):
        instancia = super().from_db(db, field_names, values)
        instancia._guardado = {c: instancia.__dict__.get(c) for c in (*CAMPOS_CONTENIDO, "firmada")}
        return instancia

    def save(self, *args, **kwargs):
        guardado = getattr(self, "_guardado", None)
        if not self._state.adding and guardado is not None:
            if guardado["firmada"]:
                raise VersionInmutable("Una versión firmada es inmutable: crea una nueva versión.")
            for campo in CAMPOS_CONTENIDO:
                actual = getattr(self, campo)
                actual = actual.name if hasattr(actual, "name") else actual
                if actual != guardado[campo]:
                    raise VersionInmutable("El contenido de una versión no se modifica: sube una nueva versión.")
        super().save(*args, **kwargs)
        self._guardado = {
            c: (getattr(self, c).name if c == "archivo" else getattr(self, c)) for c in (*CAMPOS_CONTENIDO, "firmada")
        }

    def delete(self, *args, **kwargs):
        if self.firmada:
            raise VersionInmutable("Una versión firmada no se puede eliminar.")
        return super().delete(*args, **kwargs)


class FirmantePrevio(models.Model):
    """
    Firmante FES que firma ANTES del Firmante FEA (S-156). Solo en versiones con
    firma FEA: los firmantes previos firman en cualquier orden y, cuando firmaron
    todos, el documento llega al Firmante FEA (`VersionDocumento.firmante`).
    `orden` guarda la posición elegida por el autor (hoy no se exige el orden).
    """

    version = models.ForeignKey(VersionDocumento, on_delete=models.PROTECT, related_name="firmantes_previos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    orden = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["orden"]
        verbose_name = "firmante previo"
        verbose_name_plural = "firmantes previos"
        constraints = [
            models.UniqueConstraint(fields=["version", "usuario"], name="firmante_previo_unico"),
            models.UniqueConstraint(fields=["version", "orden"], name="firmante_previo_orden_unico"),
        ]

    def __str__(self):
        return f"{self.version} · {self.usuario} ({self.orden})"
