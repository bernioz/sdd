from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.usuarios.models import Area
from apps.usuarios.serializers import AreaResumenSerializer

from .models import Carpeta

Usuario = get_user_model()


class MigaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class CarpetaSerializer(serializers.ModelSerializer):
    """El contexto debe traer `resolutor` (ResolutorAcceso del usuario actual)."""

    nivel_acceso = serializers.SerializerMethodField()
    padre_visible = serializers.SerializerMethodField()

    class Meta:
        model = Carpeta
        fields = [
            "id", "nombre", "padre", "padre_visible", "profundidad", "nivel_acceso", "compartida",
            "creada_por", "fecha_creacion", "fecha_actualizacion",
        ]
        read_only_fields = fields

    def get_nivel_acceso(self, obj) -> str:
        return self.context["resolutor"].nivel(obj)

    def get_padre_visible(self, obj) -> int | None:
        return self.context["resolutor"].padre_visible(obj)

    def to_representation(self, obj):
        datos = super().to_representation(obj)
        # Quien no ve la carpeta padre no debe conocer su id.
        if datos["padre"] is not None and datos["padre"] != datos["padre_visible"]:
            datos["padre"] = None
        # El administrador ve además qué áreas tienen acceso propio (S-153), para el árbol de Administración.
        if getattr(self.context.get("resolutor"), "es_admin", False):
            datos["areas"] = [{"id": a.pk, "nombre": a.nombre, "nombre_completo": a.nombre_completo} for a in obj.areas.all()]
        return datos


class CarpetaDetalleSerializer(CarpetaSerializer):
    migas = serializers.SerializerMethodField()

    class Meta(CarpetaSerializer.Meta):
        fields = CarpetaSerializer.Meta.fields + ["migas"]
        read_only_fields = fields

    def get_migas(self, obj) -> list[dict]:
        return MigaSerializer(self.context["resolutor"].migas(obj), many=True).data


class CarpetaCrearSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=200)
    padre = serializers.PrimaryKeyRelatedField(queryset=Carpeta.objects.all(), allow_null=True, required=False, default=None)


class CarpetaActualizarSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=200, required=False)
    padre = serializers.PrimaryKeyRelatedField(
        queryset=Carpeta.objects.all(), allow_null=True, required=False,
        help_text="Nueva carpeta padre (null = raíz). Omítelo para no mover.",
    )


class AreaHeredadaSerializer(serializers.Serializer):
    area = AreaResumenSerializer()
    desde = MigaSerializer()


class AccesoCarpetaSerializer(serializers.Serializer):
    """Acceso por áreas de una carpeta (S-153)."""

    compartida = serializers.BooleanField()
    compartida_heredada_de = MigaSerializer(allow_null=True)
    areas = AreaResumenSerializer(many=True)
    areas_heredadas = AreaHeredadaSerializer(many=True)


class AccesoCarpetaEntradaSerializer(serializers.Serializer):
    areas = serializers.PrimaryKeyRelatedField(queryset=Area.objects.all(), many=True)
    compartida = serializers.BooleanField()
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
