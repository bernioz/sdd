from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.usuarios.serializers import UsuarioResumenSerializer

from .models import Carpeta, NivelAcceso, PermisoCarpeta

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
            "id", "nombre", "padre", "padre_visible", "profundidad", "nivel_acceso",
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


class CambioPermisoSerializer(serializers.Serializer):
    usuario = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all())
    nivel = serializers.ChoiceField(
        choices=NivelAcceso.choices, allow_null=True,
        help_text="null elimina el permiso explícito (la carpeta vuelve a heredar).",
    )


class AsignarPermisosSerializer(serializers.Serializer):
    cambios = CambioPermisoSerializer(many=True, allow_empty=False)
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class FilaMatrizSerializer(serializers.Serializer):
    usuario = UsuarioResumenSerializer()
    nivel_explicito = serializers.ChoiceField(choices=NivelAcceso.choices, allow_null=True)
    nivel_efectivo = serializers.ChoiceField(choices=NivelAcceso.choices)
    por_rol_administrador = serializers.BooleanField()
    heredado_de = MigaSerializer(allow_null=True)


class PermisoCarpetaSerializer(serializers.ModelSerializer):
    carpeta_nombre = serializers.CharField(source="carpeta.nombre", read_only=True)
    asignado_por = UsuarioResumenSerializer(read_only=True)

    class Meta:
        model = PermisoCarpeta
        fields = ["id", "carpeta", "carpeta_nombre", "nivel", "asignado_por", "fecha_asignacion"]
        read_only_fields = fields
