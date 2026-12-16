from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.usuarios.serializers import UsuarioResumenSerializer

from .models import Categoria, Plantilla, ReglaCarpeta, TipoFirma

Usuario = get_user_model()


class CategoriaSerializer(serializers.ModelSerializer):
    aprobador = UsuarioResumenSerializer(read_only=True)
    tiene_regla = serializers.BooleanField(read_only=True)

    class Meta:
        model = Categoria
        fields = [
            "id", "nombre", "descripcion", "tiene_regla", "requiere_aprobacion", "tipo_firma", "aprobador",
            "fea_opcional", "plantilla", "activa", "fecha_creacion", "fecha_actualizacion",
        ]
        read_only_fields = fields


class CategoriaRespuestaSerializer(serializers.Serializer):
    categoria = CategoriaSerializer()
    advertencias = serializers.ListField(child=serializers.CharField())


class CategoriaCrearSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=120)
    descripcion = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    requiere_aprobacion = serializers.BooleanField(
        allow_null=True, required=False, default=None,
        help_text="null junto con tipo_firma null = sin regla (se usa la regla de la carpeta).",
    )
    tipo_firma = serializers.ChoiceField(choices=TipoFirma.choices, allow_null=True, required=False, default=None)
    aprobador = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all(), allow_null=True, required=False, default=None)
    fea_opcional = serializers.BooleanField(default=False, help_text="S-159: con FES, quien sube puede elegir FEA.")
    plantilla = serializers.ChoiceField(choices=Plantilla.choices, default=Plantilla.SIN_FORMATO,
                                        help_text="S-159: diseño del PDF en «Crear archivo».")
    activa = serializers.BooleanField(default=True)


class CategoriaActualizarSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=120, required=False)
    descripcion = serializers.CharField(max_length=500, required=False, allow_blank=True)
    requiere_aprobacion = serializers.BooleanField(allow_null=True, required=False)
    tipo_firma = serializers.ChoiceField(choices=TipoFirma.choices, allow_null=True, required=False)
    aprobador = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all(), allow_null=True, required=False)
    fea_opcional = serializers.BooleanField(required=False)
    plantilla = serializers.ChoiceField(choices=Plantilla.choices, required=False)
    activa = serializers.BooleanField(required=False)


class ReglaCarpetaSerializer(serializers.ModelSerializer):
    aprobador = UsuarioResumenSerializer(read_only=True)

    class Meta:
        model = ReglaCarpeta
        fields = ["carpeta", "requiere_aprobacion", "tipo_firma", "aprobador", "fecha_actualizacion"]
        read_only_fields = fields


class ReglaCarpetaEntradaSerializer(serializers.Serializer):
    requiere_aprobacion = serializers.BooleanField()
    tipo_firma = serializers.ChoiceField(choices=TipoFirma.choices)
    aprobador = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all(), allow_null=True, required=False, default=None)


class ReglaCarpetaEstadoSerializer(serializers.Serializer):
    propia = ReglaCarpetaSerializer(allow_null=True)
    efectiva = ReglaCarpetaSerializer(allow_null=True, help_text="Propia o heredada del ancestro más cercano.")
    heredada_de = serializers.DictField(allow_null=True)
    nota = serializers.CharField()
    advertencias = serializers.ListField(child=serializers.CharField())


class PasoResumenSerializer(serializers.Serializer):
    estado = serializers.CharField()
    etiqueta = serializers.CharField()


class ResumenFlujoSerializer(serializers.Serializer):
    """HU-08: resumen de solo lectura de los pasos por los que pasará el documento."""

    requiere_aprobacion = serializers.BooleanField()
    tipo_firma = serializers.CharField()
    aprobador = UsuarioResumenSerializer(allow_null=True)
    origen = serializers.CharField()
    origen_nombre = serializers.CharField()
    descripcion = serializers.CharField()
    solo_pdf = serializers.BooleanField()
    fea_opcional = serializers.BooleanField(help_text="S-159: se puede elegir firmar con FEA en vez de FES.")
    plantilla = serializers.CharField(help_text="S-159: diseño del PDF de «Crear archivo» (de la categoría).")
    pasos = PasoResumenSerializer(many=True)
    nota = serializers.CharField()


# --------------------------------------------------------------- aprobación --
from .models import Aprobacion, Decision, SolicitudCambioFlujo  # noqa: E402

ACCIONES_DECISION = {"aprobar": Decision.APROBADO, "rechazar": Decision.RECHAZADO,
                     "solicitar_cambios": Decision.CAMBIOS_SOLICITADOS}


class DecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=list(ACCIONES_DECISION))
    comentario = serializers.CharField(
        max_length=4000, required=False, allow_blank=True, default="",
        help_text="Obligatorio para rechazar o solicitar cambios (RN-12).",
    )


class AprobacionSerializer(serializers.ModelSerializer):
    aprobador = UsuarioResumenSerializer(read_only=True)
    version = serializers.IntegerField(source="version.numero", read_only=True)
    decision_etiqueta = serializers.CharField(source="get_decision_display", read_only=True)

    class Meta:
        model = Aprobacion
        fields = ["id", "version", "aprobador", "decision", "decision_etiqueta", "comentario", "fecha"]
        read_only_fields = fields


class PendienteSerializer(serializers.Serializer):
    """Fila de la bandeja (HU-20): estado, autor, fecha de envío y categoría."""

    id = serializers.IntegerField()
    titulo = serializers.CharField()
    estado = serializers.CharField()
    autor = UsuarioResumenSerializer()
    categoria = serializers.CharField(source="categoria.nombre")
    carpeta = serializers.CharField(source="carpeta.nombre")
    numero_version = serializers.IntegerField(source="version_actual.numero")
    tipo_firma = serializers.CharField(source="version_actual.tipo_firma")
    aprobador = UsuarioResumenSerializer(source="version_actual.aprobador")
    fecha_envio = serializers.DateTimeField(source="fecha_estado")
    puede_decidir = serializers.SerializerMethodField()
    motivo_bloqueo = serializers.SerializerMethodField()
    cambio_flujo_pendiente = serializers.SerializerMethodField(
        help_text="Cambio de flujo pendiente (S-155): quién lo pidió, a quién se deriva y el motivo; o null."
    )
    es_firmante_previo = serializers.SerializerMethodField(
        help_text="S-156: me toca firmar como firmante previo (firmar, pedir cambios o rechazar)."
    )
    firmantes_previos = serializers.SerializerMethodField()

    def get_es_firmante_previo(self, obj) -> bool:
        from apps.firmas.previos import es_previo_pendiente

        return es_previo_pendiente(self.context["request"].user, obj)

    def get_firmantes_previos(self, obj) -> list[dict]:
        from apps.documentos.serializers import firmantes_previos

        return firmantes_previos(obj.version_actual)

    def get_cambio_flujo_pendiente(self, obj) -> dict | None:
        from apps.flujos.cambios import resumen_pendiente

        return resumen_pendiente(obj)

    def _bloqueo(self, obj):
        from .aprobaciones import bloqueo_para_decidir

        return bloqueo_para_decidir(self.context["request"].user, obj)

    def get_puede_decidir(self, obj) -> bool:
        return self._bloqueo(obj) is None

    def get_motivo_bloqueo(self, obj) -> str | None:
        bloqueo = self._bloqueo(obj)
        return bloqueo[1] if bloqueo else None


# ----------------------------------------------------- cambio de flujo (CU-07) --
class SolicitudCrearSerializer(serializers.Serializer):
    requiere_aprobacion = serializers.BooleanField()
    tipo_firma = serializers.ChoiceField(choices=TipoFirma.choices)
    aprobador = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all(), allow_null=True, required=False, default=None)
    firmante = serializers.PrimaryKeyRelatedField(
        queryset=Usuario.objects.all(), allow_null=True, required=False, default=None,
        help_text="Obligatorio si se propone FES y el flujo actual no la tiene. En FEA se asigna el designado.",
    )
    motivo = serializers.CharField(max_length=2000, allow_blank=True)


class ResolucionSerializer(serializers.Serializer):
    comentario = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")


class SolicitudSerializer(serializers.ModelSerializer):
    documento = serializers.SerializerMethodField()
    solicitante = UsuarioResumenSerializer(read_only=True)
    aprobador = UsuarioResumenSerializer(read_only=True)
    firmante = UsuarioResumenSerializer(read_only=True)
    resuelta_por = UsuarioResumenSerializer(read_only=True)
    estado_etiqueta = serializers.CharField(source="get_estado_display", read_only=True)
    puede_resolver = serializers.SerializerMethodField()

    class Meta:
        model = SolicitudCambioFlujo
        fields = [
            "id", "documento", "solicitante", "motivo", "requiere_aprobacion", "tipo_firma", "aprobador", "firmante",
            "flujo_anterior", "estado", "estado_etiqueta", "resuelta_por", "comentario_resolucion",
            "fecha_resolucion", "fecha_creacion", "puede_resolver",
        ]
        read_only_fields = fields

    def get_documento(self, obj) -> dict:
        return {"id": obj.documento_id, "titulo": obj.documento.titulo}

    def get_puede_resolver(self, obj) -> bool:
        from .cambios import bloqueo_para_resolver

        request = self.context.get("request")
        return bool(request) and obj.estado == "PENDIENTE" and bloqueo_para_resolver(request.user, obj) is None


class SolicitudRespuestaSerializer(serializers.Serializer):
    solicitud = SolicitudSerializer()
    advertencias = serializers.ListField(child=serializers.CharField())
