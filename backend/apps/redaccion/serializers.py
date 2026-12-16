from rest_framework import serializers

from apps.carpetas.models import Carpeta
from apps.documentos.constantes import Visibilidad
from apps.flujos.models import Categoria
from apps.usuarios.models import Usuario

from .models import AnexoBorrador, Borrador


class AnexoBorradorSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnexoBorrador
        fields = ["id", "nombre_original", "tamano", "orden", "fecha_creacion"]
        read_only_fields = fields


class _Referencia(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class BorradorListaSerializer(serializers.ModelSerializer):
    carpeta = _Referencia(read_only=True, allow_null=True)
    categoria = _Referencia(read_only=True, allow_null=True)
    anexos = serializers.IntegerField(source="total_anexos", read_only=True)

    class Meta:
        model = Borrador
        fields = ["id", "titulo", "materia", "carpeta", "categoria", "anexos",
                  "fecha_creacion", "fecha_actualizacion"]
        read_only_fields = fields


class DocumentoDelBorradorSerializer(serializers.Serializer):
    """S-157: el documento que salió del borrador y si hoy admite una nueva versión."""

    id = serializers.IntegerField()
    titulo = serializers.CharField()
    estado = serializers.CharField()
    estado_etiqueta = serializers.CharField(source="get_estado_display")
    numero_version = serializers.IntegerField(source="version_actual.numero")
    admite_nueva_version = serializers.SerializerMethodField()
    motivo = serializers.SerializerMethodField(help_text="Por qué hoy no admite una nueva versión.")

    def _motivo(self, doc):
        from apps.documentos.constantes import ESTADOS_ADMITEN_NUEVA_VERSION

        if doc.en_papelera:
            return "El documento está en la papelera."
        if doc.versiones.filter(firmada=True).exists():
            return "El documento ya está firmado: no se puede modificar."
        if doc.estado not in ESTADOS_ADMITEN_NUEVA_VERSION:
            return f"El documento está «{doc.get_estado_display()}»: espera a que termine su revisión o firma."
        return None

    def get_admite_nueva_version(self, doc) -> bool:
        return self._motivo(doc) is None

    def get_motivo(self, doc) -> str | None:
        return self._motivo(doc)


class BorradorSerializer(serializers.ModelSerializer):
    anexos = AnexoBorradorSerializer(many=True, read_only=True)
    documento = DocumentoDelBorradorSerializer(read_only=True, allow_null=True)

    class Meta:
        model = Borrador
        fields = [
            "id", "titulo", "materia", "fecha", "destinatario", "destinatario_cargo",
            "remitente_nombre", "remitente_cargo", "remitente_organizacion", "distribucion", "cuerpo", "vistos", "considerando",
            "carpeta", "categoria", "firmante", "firmantes_previos", "tipo_firma", "visibilidad", "anexos", "fecha_creacion", "fecha_actualizacion",
            "documento",
        ]
        read_only_fields = fields


class BorradorEntradaSerializer(serializers.Serializer):
    """Todos los campos son opcionales: un borrador se puede guardar a medias."""

    titulo = serializers.CharField(max_length=255, required=False, allow_blank=True)
    materia = serializers.CharField(max_length=300, required=False, allow_blank=True)
    fecha = serializers.DateField(required=False, allow_null=True)
    destinatario = serializers.CharField(max_length=300, required=False, allow_blank=True)
    destinatario_cargo = serializers.CharField(max_length=500, required=False, allow_blank=True)
    remitente_nombre = serializers.CharField(max_length=160, required=False, allow_blank=True)
    remitente_cargo = serializers.CharField(max_length=160, required=False, allow_blank=True)
    remitente_organizacion = serializers.CharField(max_length=240, required=False, allow_blank=True)
    distribucion = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    cuerpo = serializers.JSONField(required=False, help_text="Documento del editor (JSON TipTap). Se valida en el servidor. En una resolución, el RESUELVO.")
    vistos = serializers.JSONField(required=False, help_text="S-160: VISTOS de una resolución (JSON TipTap).")
    considerando = serializers.JSONField(required=False, help_text="S-160: CONSIDERANDO de una resolución (JSON TipTap).")
    carpeta = serializers.PrimaryKeyRelatedField(queryset=Carpeta.objects.all(), required=False, allow_null=True)
    categoria = serializers.PrimaryKeyRelatedField(queryset=Categoria.objects.all(), required=False, allow_null=True)
    firmante = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all(), required=False, allow_null=True)
    firmantes_previos = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, max_length=10,
        help_text="S-156/S-158: Firmantes FES que firman antes del firmante final, en orden.",
    )
    tipo_firma = serializers.ChoiceField(
        choices=[("", "La de la categoría"), ("FEA", "FEA")], required=False, allow_blank=True,
        help_text="S-159: FEA si la categoría tiene «FEA opcional» y se elige firmar con FEA.",
    )
    visibilidad = serializers.ChoiceField(choices=Visibilidad.choices, required=False)


class AnexoEntradaSerializer(serializers.Serializer):
    archivo = serializers.FileField(use_url=False)


class NuevaVersionBorradorSerializer(serializers.Serializer):
    nota_cambios = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class CrearDocumentoSerializer(serializers.Serializer):
    etiquetas = serializers.ListField(child=serializers.CharField(max_length=200), required=False, default=list)
    fecha_vencimiento = serializers.DateField(required=False, allow_null=True, default=None)
