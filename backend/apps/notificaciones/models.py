from django.conf import settings
from django.db import models


class EstadoCorreo(models.TextChoices):
    PENDIENTE = "PENDIENTE", "Pendiente"
    ENVIADO = "ENVIADO", "Enviado"
    ERROR = "ERROR", "No se pudo enviar"
    NO_APLICA = "NO_APLICA", "No corresponde enviar"


class Notificacion(models.Model):
    """
    Aviso dentro del sistema (HU-34). Se crea en la misma transacción que el
    evento que lo origina; el correo se envía después, con Celery.
    """

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notificaciones")
    tipo = models.CharField(max_length=40, db_index=True)
    asunto = models.CharField(max_length=200)
    documento = models.ForeignKey(
        "documentos.Documento", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    datos = models.JSONField(default=dict, blank=True)
    restringida = models.BooleanField(
        default=False, help_text="El documento era restringido: el texto es neutro (RN-18)."
    )
    leida = models.BooleanField(default=False)
    fecha_lectura = models.DateTimeField(null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    correo_estado = models.CharField(max_length=10, choices=EstadoCorreo.choices, default=EstadoCorreo.PENDIENTE)
    correo_intentos = models.PositiveSmallIntegerField(default=0)
    correo_fecha_envio = models.DateTimeField(null=True, blank=True)
    correo_error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-fecha_creacion", "-id"]
        verbose_name = "notificación"
        verbose_name_plural = "notificaciones"
        indexes = [
            models.Index(fields=["usuario", "leida", "-fecha_creacion"], name="notif_usuario_leida"),
            models.Index(fields=["correo_estado", "fecha_creacion"], name="notif_correo_pendiente"),
        ]

    def __str__(self):
        return f"{self.usuario_id}: {self.asunto}"
