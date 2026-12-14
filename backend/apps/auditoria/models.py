from django.conf import settings
from django.db import models


class AuditoriaInmutable(Exception):
    pass


class EventoQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AuditoriaInmutable("Los eventos de auditoría no se pueden modificar.")

    def delete(self):
        raise AuditoriaInmutable("Los eventos de auditoría no se pueden eliminar.")


class EventoAuditoria(models.Model):
    """
    Registro de actividad de solo inserción (HU-33, RN-04).

    Cada evento guarda el hash del anterior (`hash_anterior`) y su propio hash
    calculado sobre su contenido + `hash_anterior`. Alterar, borrar o reordenar
    cualquier evento rompe la cadena y `verificar_cadena()` lo detecta.
    `secuencia` es correlativa y sin huecos: un hueco delata un borrado.

    En PostgreSQL un trigger bloquea UPDATE, DELETE y TRUNCATE (migración 0002).
    """

    HASH_GENESIS = "0" * 64

    secuencia = models.BigIntegerField(unique=True, editable=False)
    fecha = models.DateTimeField(db_index=True, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Nulo cuando el actor es el Sistema o un intento anónimo.",
    )
    # Copia del identificador del actor al momento del evento (no cambia si el
    # usuario cambia luego su correo).
    actor_repr = models.CharField(max_length=254, blank=True)
    accion = models.CharField(max_length=64, db_index=True)
    objeto_tipo = models.CharField(max_length=64, blank=True, db_index=True)
    objeto_id = models.CharField(max_length=64, blank=True, db_index=True)
    objeto_repr = models.CharField(max_length=255, blank=True)
    datos = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    hash_anterior = models.CharField(max_length=64)
    hash = models.CharField(max_length=64, unique=True)

    objects = EventoQuerySet.as_manager()

    class Meta:
        ordering = ["-secuencia"]
        verbose_name = "evento de auditoría"
        verbose_name_plural = "eventos de auditoría"
        indexes = [models.Index(fields=["objeto_tipo", "objeto_id", "-secuencia"])]

    def __str__(self):
        return f"#{self.secuencia} {self.accion} por {self.actor_repr or 'Sistema'}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise AuditoriaInmutable("Los eventos de auditoría no se pueden modificar.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditoriaInmutable("Los eventos de auditoría no se pueden eliminar.")
