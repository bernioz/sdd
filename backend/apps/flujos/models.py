from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class TipoFirma(models.TextChoices):
    SIN_FIRMA = "SIN_FIRMA", "Sin firma"
    FES = "FES", "Firma electrónica simple"
    FEA = "FEA", "Firma electrónica avanzada"


class Plantilla(models.TextChoices):
    """S-159: diseño del PDF que genera «Crear archivo» para la categoría."""

    OFICIO = "OFICIO", "Oficio"
    MEMORANDUM = "MEMORANDUM", "Memorándum"
    CONTRATO = "CONTRATO", "Contrato"
    RESOLUCION = "RESOLUCION", "Resolución"
    SIN_FORMATO = "SIN_FORMATO", "Sin formato"


class Categoria(models.Model):
    """
    Categoría documental con su regla de flujo (HU-15, RN-01).

    Si `requiere_aprobacion` y `tipo_firma` son nulos, la categoría NO tiene
    regla configurada y se aplica la regla por defecto de la carpeta (HU-16,
    CU-01 A3). Si tiene regla, esta prevalece sobre la de la carpeta (RN-02).
    """

    nombre = models.CharField(max_length=120)
    descripcion = models.CharField(max_length=500, blank=True)
    requiere_aprobacion = models.BooleanField(null=True, blank=True)
    tipo_firma = models.CharField(max_length=10, choices=TipoFirma.choices, null=True, blank=True)
    aprobador = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="categorias_a_aprobar"
    )
    # S-159: con firma FES, quien crea o sube el documento puede elegir firmarlo con FEA.
    fea_opcional = models.BooleanField(default=False)
    plantilla = models.CharField(max_length=12, choices=Plantilla.choices, default=Plantilla.SIN_FORMATO)
    activa = models.BooleanField(default=True)
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        constraints = [
            models.UniqueConstraint(Lower("nombre"), name="categoria_nombre_unico"),
            models.CheckConstraint(
                condition=Q(requiere_aprobacion__isnull=True, tipo_firma__isnull=True)
                | Q(requiere_aprobacion__isnull=False, tipo_firma__isnull=False),
                name="categoria_regla_completa_o_vacia",
            ),
            models.CheckConstraint(
                condition=~Q(requiere_aprobacion=True) | Q(aprobador__isnull=False),
                name="categoria_aprobacion_con_aprobador",
                violation_error_message="Si la categoría requiere aprobación, debe tener un aprobador asignado.",
            ),
        ]

    def __str__(self):
        return self.nombre

    @property
    def tiene_regla(self):
        return self.requiere_aprobacion is not None


class ReglaCarpeta(models.Model):
    """
    Regla de flujo por defecto de una carpeta (HU-16). Cubre los documentos
    cuya categoría no tiene regla. Se hereda a las subcarpetas que no tengan
    una propia.
    """

    carpeta = models.OneToOneField("carpetas.Carpeta", on_delete=models.CASCADE, related_name="regla")
    requiere_aprobacion = models.BooleanField()
    tipo_firma = models.CharField(max_length=10, choices=TipoFirma.choices)
    aprobador = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    actualizada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "regla de carpeta"
        verbose_name_plural = "reglas de carpeta"
        constraints = [
            models.CheckConstraint(
                condition=Q(requiere_aprobacion=False) | Q(aprobador__isnull=False),
                name="regla_carpeta_aprobacion_con_aprobador",
                violation_error_message="Si la regla requiere aprobación, debe tener un aprobador asignado.",
            ),
        ]

    def __str__(self):
        return f"Regla de {self.carpeta}"


# --------------------------------------------------------------------------- #
# Aprobación (CU-02)
# --------------------------------------------------------------------------- #
class Decision(models.TextChoices):
    APROBADO = "APROBADO", "Aprobado"
    RECHAZADO = "RECHAZADO", "Rechazado"
    CAMBIOS_SOLICITADOS = "CAMBIOS_SOLICITADOS", "Cambios solicitados"


class AprobacionInmutable(Exception):
    pass


class AprobacionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AprobacionInmutable("Las decisiones de aprobación no se modifican.")

    def delete(self):
        raise AprobacionInmutable("Las decisiones de aprobación no se eliminan.")


class Aprobacion(models.Model):
    """
    Decisión del aprobador sobre una versión (evidencia de solo inserción;
    reforzada con trigger en PostgreSQL). RN-12: rechazar o pedir cambios
    exige comentario (también como CHECK en la base de datos).
    """

    documento = models.ForeignKey("documentos.Documento", on_delete=models.PROTECT, related_name="aprobaciones")
    version = models.ForeignKey("documentos.VersionDocumento", on_delete=models.PROTECT, related_name="aprobaciones")
    aprobador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=20, choices=Decision.choices)
    comentario = models.TextField(blank=True, max_length=4000)
    fecha = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    objects = AprobacionQuerySet.as_manager()

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "aprobación"
        verbose_name_plural = "aprobaciones"
        constraints = [
            models.CheckConstraint(
                condition=Q(decision="APROBADO") | ~Q(comentario=""),
                name="aprobacion_comentario_obligatorio",
                violation_error_message="Rechazar o solicitar cambios exige un comentario.",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AprobacionInmutable("Las decisiones de aprobación no se modifican.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AprobacionInmutable("Las decisiones de aprobación no se eliminan.")


# --------------------------------------------------------------------------- #
# Solicitudes de cambio de flujo (CU-07, RN-03)
# --------------------------------------------------------------------------- #
class EstadoSolicitud(models.TextChoices):
    PENDIENTE = "PENDIENTE", "Pendiente"
    ACEPTADA = "ACEPTADA", "Aceptada"
    RECHAZADA = "RECHAZADA", "Rechazada"


class SolicitudCambioFlujo(models.Model):
    documento = models.ForeignKey("documentos.Documento", on_delete=models.PROTECT, related_name="solicitudes_flujo")
    version = models.ForeignKey("documentos.VersionDocumento", on_delete=models.PROTECT, related_name="+")
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    motivo = models.TextField(max_length=2000)

    # Flujo propuesto
    requiere_aprobacion = models.BooleanField()
    tipo_firma = models.CharField(max_length=10, choices=TipoFirma.choices)
    aprobador = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    firmante = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    flujo_anterior = models.JSONField(default=dict)

    estado = models.CharField(max_length=10, choices=EstadoSolicitud.choices, default=EstadoSolicitud.PENDIENTE)
    resuelta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    comentario_resolucion = models.TextField(blank=True, max_length=2000)
    fecha_resolucion = models.DateTimeField(null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_creacion"]
        verbose_name = "solicitud de cambio de flujo"
        verbose_name_plural = "solicitudes de cambio de flujo"
        constraints = [
            models.UniqueConstraint(
                fields=["documento"],
                condition=Q(estado="PENDIENTE"),
                name="una_solicitud_pendiente_por_documento",
                violation_error_message="El documento ya tiene una solicitud de cambio de flujo pendiente.",
            ),
            models.CheckConstraint(condition=~Q(motivo=""), name="solicitud_motivo_obligatorio"),
            models.CheckConstraint(
                condition=Q(requiere_aprobacion=False) | Q(aprobador__isnull=False),
                name="solicitud_aprobacion_con_aprobador",
            ),
            models.CheckConstraint(
                condition=Q(tipo_firma="SIN_FIRMA", firmante__isnull=True)
                | (~Q(tipo_firma="SIN_FIRMA") & Q(firmante__isnull=False)),
                name="solicitud_firmante_si_requiere_firma",
            ),
        ]

    def __str__(self):
        return f"Solicitud de cambio de flujo #{self.pk} ({self.get_estado_display()})"
