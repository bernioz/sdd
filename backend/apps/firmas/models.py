"""
Firma electrónica simple (FES): solicitudes de firma con código de verificación
y evidencia de cada firma (HU-26, HU-27, CU-03).
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.almacenamiento import almacenamiento_privado
from apps.documentos.models import ruta_version
from apps.flujos.models import TipoFirma


class EstadoSolicitudFirma(models.TextChoices):
    PENDIENTE = "PENDIENTE", "Código enviado"
    VERIFICADA = "VERIFICADA", "Código verificado, falta confirmar"
    FIRMADA = "FIRMADA", "Firmada"
    CANCELADA = "CANCELADA", "Cancelada por el firmante"
    BLOQUEADA = "BLOQUEADA", "Bloqueada por intentos fallidos"
    ANULADA = "ANULADA", "Anulada"


ESTADOS_ABIERTOS = (EstadoSolicitudFirma.PENDIENTE, EstadoSolicitudFirma.VERIFICADA)


class SolicitudFirma(models.Model):
    """
    Un intento de firma: código de 6 dígitos enviado al correo del firmante y,
    tras verificarlo, un token de confirmación de un solo uso (RN-07). Ni el
    código ni el token se guardan en claro: solo su HMAC/hash.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    documento = models.ForeignKey("documentos.Documento", on_delete=models.PROTECT, related_name="solicitudes_firma")
    version = models.ForeignKey("documentos.VersionDocumento", on_delete=models.PROTECT, related_name="+")
    firmante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    correo = models.EmailField(help_text="Correo al que se envió el código (evidencia del método).")
    codigo_hash = models.CharField(max_length=64)
    codigo_expira = models.DateTimeField()
    intentos = models.PositiveSmallIntegerField(default=0)
    max_intentos = models.PositiveSmallIntegerField()
    token_hash = models.CharField(max_length=64, blank=True)
    token_expira = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(
        max_length=12, choices=EstadoSolicitudFirma.choices, default=EstadoSolicitudFirma.PENDIENTE, db_index=True
    )
    ip = models.GenericIPAddressField(null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True, db_index=True)
    fecha_verificacion = models.DateTimeField(null=True, blank=True)
    fecha_cierre = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-fecha_creacion"]
        verbose_name = "solicitud de firma"
        verbose_name_plural = "solicitudes de firma"
        constraints = [
            models.UniqueConstraint(
                fields=["documento", "firmante"],
                condition=models.Q(estado__in=["PENDIENTE", "VERIFICADA"]),
                name="una_solicitud_firma_abierta",
            ),
        ]


class MetodoVerificacion(models.TextChoices):
    CODIGO_CORREO = "CODIGO_CORREO", "Código de verificación enviado al correo del firmante"
    FEA_MANUAL = "FEA_MANUAL", "PDF firmado fuera del sistema con el certificado FEA y subido por el firmante"
    FIRMAGOB = "FIRMAGOB", "Firma electrónica avanzada de FirmaGob (API del Estado)"


class FirmaInmutable(Exception):
    """La evidencia de una firma no se modifica ni se elimina."""


class FirmaQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise FirmaInmutable("La evidencia de una firma no se modifica.")

    def delete(self):
        raise FirmaInmutable("La evidencia de una firma no se elimina.")


def ruta_firma(instancia, nombre):
    return ruta_version(instancia, nombre).replace("versiones/", "comprobantes/", 1)


class Firma(models.Model):
    """
    Evidencia de la firma de una versión (HU-27): quién, cuándo, desde dónde,
    qué se firmó (hash) y con qué método. Solo inserción (aplicación + trigger).
    """

    documento = models.ForeignKey("documentos.Documento", on_delete=models.PROTECT, related_name="firmas")
    # S-156: una versión FEA puede llevar antes las firmas de sus firmantes previos (FES).
    version = models.ForeignKey("documentos.VersionDocumento", on_delete=models.PROTECT, related_name="firmas")
    firmante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cargo_firmante = models.CharField(max_length=160, blank=True, help_text="Cargo al momento de firmar (el impreso en el timbre).")
    # FES: la solicitud con el código de verificación. FEA manual (S-152): no hay solicitud.
    solicitud = models.OneToOneField(SolicitudFirma, on_delete=models.PROTECT, related_name="firma", null=True, blank=True)
    tipo_firma = models.CharField(max_length=10, choices=TipoFirma.choices)
    metodo = models.CharField(max_length=20, choices=MetodoVerificacion.choices)
    correo_verificacion = models.EmailField()
    fecha = models.DateTimeField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    sha256_original = models.CharField(max_length=64)
    sha256_sellado = models.CharField(max_length=64)
    # S-156: PDF que resultó de ESTA firma y huella del PDF sobre el que se firmó
    # (el original, o el que ya traía las firmas anteriores). Vacíos en firmas antiguas.
    archivo_sellado = models.FileField(
        storage=almacenamiento_privado, upload_to=ruta_firma, max_length=255, null=True, blank=True
    )
    sha256_entrada = models.CharField(max_length=64, blank=True)
    codigo_verificacion = models.CharField(max_length=32, unique=True)
    comprobante = models.FileField(storage=almacenamiento_privado, upload_to=ruta_firma, max_length=255)
    sha256_comprobante = models.CharField(max_length=64)
    zona_timbre = models.JSONField(
        null=True, blank=True,
        help_text="Dónde quedó el timbre: {pagina, x, y, ancho, alto} en puntos PDF (S-147).",
    )
    detalle_fea = models.JSONField(
        null=True, blank=True,
        help_text="FEA manual (S-152): archivo subido, firmas digitales detectadas, si conserva el original y "
                  "el estado del certificado registrado al firmar.",
    )

    objects = FirmaQuerySet.as_manager()

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "firma"
        verbose_name_plural = "firmas"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise FirmaInmutable("La evidencia de una firma no se modifica.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise FirmaInmutable("La evidencia de una firma no se elimina.")


class EstadoCertificado(models.TextChoices):
    ACTIVO = "ACTIVO", "Activo"
    POR_VENCER = "POR_VENCER", "Por vencer"
    VENCIDO = "VENCIDO", "Vencido"


class CertificadoFEA(models.Model):
    """
    Datos del certificado del Firmante FEA (HU-04, HU-32).

    Solo se registran sus datos (proveedor y vencimiento); el archivo del
    certificado no se carga mientras no se defina cómo se firmará con FEA
    (D-03). Cada designación tiene a lo más un certificado vigente; al
    registrar uno nuevo, el anterior queda en el historial.
    """

    designacion = models.ForeignKey(
        "usuarios.DesignacionFirmanteFEA", on_delete=models.PROTECT, related_name="certificados"
    )
    proveedor = models.CharField(max_length=200)
    fecha_vencimiento = models.DateField()
    numero_serie = models.CharField(max_length=128, blank=True)
    observaciones = models.CharField(max_length=500, blank=True)
    vigente = models.BooleanField(default=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    fecha_registro = models.DateTimeField(auto_now_add=True)
    fecha_reemplazo = models.DateTimeField(null=True, blank=True)
    aviso_por_vencer_enviado = models.DateTimeField(null=True, blank=True)
    aviso_vencido_enviado = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "certificado FEA"
        verbose_name_plural = "certificados FEA"
        ordering = ["-fecha_registro", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["designacion"], condition=Q(vigente=True), name="un_certificado_fea_vigente",
                violation_error_message="El Firmante FEA ya tiene un certificado vigente.",
            ),
            models.CheckConstraint(
                condition=Q(vigente=True, fecha_reemplazo__isnull=True) | Q(vigente=False, fecha_reemplazo__isnull=False),
                name="certificado_fea_reemplazo_coherente",
            ),
        ]

    def __str__(self):
        return f"Certificado FEA de {self.designacion.usuario} ({self.proveedor}, vence {self.fecha_vencimiento})"
