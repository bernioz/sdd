"""
Borradores de «Crear archivo». El diseño del PDF lo da la plantilla de la
categoría elegida (S-159: Oficio, Memorándum, Contrato o Sin formato).

Un borrador es PRIVADO de quien lo crea: ningún otro usuario (ni un
administrador) lo ve por la API. Al «crear el archivo» se genera el PDF y se
sube como un documento normal. S-157: el borrador NO se elimina: queda
vinculado al documento para que su autor pueda editar el texto y guardarlo
como una nueva versión (ya no aparece en la lista de borradores).
"""

import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone

from apps.core.almacenamiento import almacenamiento_privado


def cuerpo_vacio():
    return {"type": "doc", "content": [{"type": "paragraph"}]}


class Borrador(models.Model):
    propietario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="borradores")
    titulo = models.CharField(max_length=255, blank=True)
    materia = models.CharField(max_length=300, blank=True)
    fecha = models.DateField(null=True, blank=True)
    destinatario = models.CharField(max_length=300, blank=True)
    destinatario_cargo = models.CharField(max_length=500, blank=True)
    remitente_nombre = models.CharField(max_length=160, blank=True)
    remitente_cargo = models.CharField(max_length=160, blank=True)
    remitente_organizacion = models.CharField(max_length=240, blank=True)
    distribucion = models.CharField(max_length=2000, blank=True)
    # Documento del editor (formato JSON de TipTap/ProseMirror), validado en contenido.py.
    # En una resolución (S-160), `cuerpo` es la parte RESUELVO.
    cuerpo = models.JSONField(default=cuerpo_vacio)
    # S-160: secciones VISTOS y CONSIDERANDO de una resolución (mismo formato que el cuerpo).
    vistos = models.JSONField(default=cuerpo_vacio)
    considerando = models.JSONField(default=cuerpo_vacio)

    # Destino elegido (se puede dejar para el final).
    carpeta = models.ForeignKey("carpetas.Carpeta", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    categoria = models.ForeignKey("flujos.Categoria", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    firmante = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # S-156 (solo FEA): ids de los Firmantes FES que firman antes del Firmante FEA, en orden.
    firmantes_previos = ArrayField(models.PositiveIntegerField(), default=list, blank=True)
    # S-159: "" = la firma de la categoría; "FEA" si la categoría tiene «FEA opcional» y se eligió.
    tipo_firma = models.CharField(max_length=3, blank=True, default="")
    visibilidad = models.CharField(max_length=12, default="PUBLICO")
    # S-157: documento que se generó desde este borrador (su texto editable).
    documento = models.OneToOneField(
        "documentos.Documento", null=True, blank=True, on_delete=models.SET_NULL, related_name="borrador_origen"
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha_actualizacion"]
        verbose_name = "borrador"
        verbose_name_plural = "borradores"

    def __str__(self):
        return self.titulo or f"Borrador {self.pk}"


def ruta_anexo(instancia, nombre):
    ahora = timezone.now()
    return f"borradores/{ahora:%Y}/{ahora:%m}/{uuid.uuid4().hex}"


class AnexoBorrador(models.Model):
    borrador = models.ForeignKey(Borrador, on_delete=models.CASCADE, related_name="anexos")
    archivo = models.FileField(storage=almacenamiento_privado, upload_to=ruta_anexo, max_length=255)
    nombre_original = models.CharField(max_length=255)
    tamano = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    orden = models.PositiveSmallIntegerField(default=0)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["orden", "pk"]

    def __str__(self):
        return self.nombre_original
