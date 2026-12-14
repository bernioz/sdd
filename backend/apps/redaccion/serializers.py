from rest_framework import serializers

from apps.carpetas.models import Carpeta
from apps.documentos.constantes import Visibilidad
from apps.flujos.models import Categoria
from apps.usuarios.models import Usuario

from .models import AnexoBorrador, Borrador, Formato


class AnexoBorradorSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnexoBorrador
        fields = ["id", "nombre_original", "tamano", "orden", "fecha_creacion"]
        read_only_fields = fields


class _Referencia(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class BorradorListaSerializer(serializers.ModelSerializer):
    formato_etiqueta = serializers.CharField(source="get_formato_display", read_only=True)
    carpeta = _Referencia(read_only=True, allow_null=True)
    categoria = _Referencia(read_only=True, allow_null=True)
    anexos = serializers.IntegerField(source="total_anexos", read_only=True)

    class Meta:
        model = Borrador
        fields = ["id", "titulo", "materia", "formato", "formato_etiqueta", "carpeta", "categoria", "anexos",
                  "fecha_creacion", "fecha_actualizacion"]
        read_only_fields = fields


class BorradorSerializer(serializers.ModelSerializer):
    formato_etiqueta = serializers.CharField(source="get_formato_display", read_only=True)
    anexos = AnexoBorradorSerializer(many=True, read_only=True)

    class Meta:
        model = Borrador
        fields = [
            "id", "formato", "formato_etiqueta", "titulo", "materia", "fecha", "destinatario", "destinatario_cargo",
            "remitente_nombre", "remitente_cargo", "remitente_organizacion", "distribucion", "cuerpo",
            "carpeta", "categoria", "firmante", "visibilidad", "anexos", "fecha_creacion", "fecha_actualizacion",
        ]
        read_only_fields = fields


class BorradorEntradaSerializer(serializers.Serializer):
    """Todos los campos son opcionales: un borrador se puede guardar a medias."""

    formato = serializers.ChoiceField(choices=Formato.choices, required=False)
    titulo = serializers.CharField(max_length=255, required=False, allow_blank=True)
    materia = serializers.CharField(max_length=300, required=False, allow_blank=True)
    fecha = serializers.DateField(required=False, allow_null=True)
    destinatario = serializers.CharField(max_length=300, required=False, allow_blank=True)
    destinatario_cargo = serializers.CharField(max_length=500, required=False, allow_blank=True)
    remitente_nombre = serializers.CharField(max_length=160, required=False, allow_blank=True)
    remitente_cargo = serializers.CharField(max_length=160, required=False, allow_blank=True)
    remitente_organizacion = serializers.CharField(max_length=240, required=False, allow_blank=True)
    distribucion = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    cuerpo = serializers.JSONField(required=False, help_text="Documento del editor (JSON TipTap). Se valida en el servidor.")
    carpeta = serializers.PrimaryKeyRelatedField(queryset=Carpeta.objects.all(), required=False, allow_null=True)
    categoria = serializers.PrimaryKeyRelatedField(queryset=Categoria.objects.all(), required=False, allow_null=True)
    firmante = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all(), required=False, allow_null=True)
    visibilidad = serializers.ChoiceField(choices=Visibilidad.choices, required=False)


class AnexoEntradaSerializer(serializers.Serializer):
    archivo = serializers.FileField(use_url=False)


class CrearDocumentoSerializer(serializers.Serializer):
    etiquetas = serializers.ListField(child=serializers.CharField(max_length=200), required=False, default=list)
    fecha_vencimiento = serializers.DateField(required=False, allow_null=True, default=None)
