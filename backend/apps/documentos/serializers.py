from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import Carpeta
from apps.flujos.models import Categoria
from apps.usuarios.serializers import MotivoSerializer, UsuarioResumenSerializer  # noqa: F401 (reexportado)

from apps.usuarios.models import Usuario

from .constantes import Estado, Visibilidad, pasos_del_flujo
from .models import Documento, VersionDocumento


class RefSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class FirmantePrevioSerializer(serializers.Serializer):
    usuario = UsuarioResumenSerializer()
    orden = serializers.IntegerField()
    firmado = serializers.BooleanField()
    fecha = serializers.DateTimeField(allow_null=True)


def borrador_id(request, documento):
    from apps.redaccion.services import borrador_editable

    borrador = borrador_editable(getattr(request, "user", None), documento) if request else None
    return borrador.pk if borrador else None


def firmantes_previos(version) -> list[dict]:
    from apps.firmas.previos import resumen

    return FirmantePrevioSerializer(resumen(version), many=True).data


class FlujoVersionSerializer(serializers.Serializer):
    requiere_aprobacion = serializers.BooleanField()
    tipo_firma = serializers.CharField()
    aprobador = UsuarioResumenSerializer(allow_null=True)
    firmante = UsuarioResumenSerializer(allow_null=True)
    firmantes_previos = serializers.SerializerMethodField(
        help_text="S-156: firmantes FES que firman antes del Firmante FEA, con su estado."
    )
    origen = serializers.CharField(source="origen_flujo")
    origen_id = serializers.IntegerField(source="origen_flujo_id")

    @extend_schema_field(FirmantePrevioSerializer(many=True))
    def get_firmantes_previos(self, obj):
        return firmantes_previos(obj)


class VersionSerializer(serializers.ModelSerializer):
    creada_por = UsuarioResumenSerializer(read_only=True)
    flujo = FlujoVersionSerializer(source="*", read_only=True)
    es_actual = serializers.SerializerMethodField()

    class Meta:
        model = VersionDocumento
        fields = [
            "id", "numero", "nombre_original", "extension", "tipo_mime", "tamano", "sha256", "firmada", "sha256_sellado",
            "nota_cambios", "flujo", "creada_por", "fecha_creacion", "es_actual",
        ]
        read_only_fields = fields

    def get_es_actual(self, obj) -> bool:
        return obj.documento.version_actual_id == obj.pk


class PasoSerializer(serializers.Serializer):
    estado = serializers.CharField()
    etiqueta = serializers.CharField()
    situacion = serializers.ChoiceField(choices=["completado", "actual", "pendiente"])


def progreso(documento):
    """Pasos del flujo con el actual resaltado (HU-11)."""
    version = documento.version_actual
    pasos = pasos_del_flujo(version.requiere_aprobacion, version.requiere_firma)
    estado = Estado(documento.estado)
    if estado in (Estado.RECHAZADO, Estado.CAMBIOS_SOLICITADOS):
        pasos = pasos[: pasos.index(Estado.EN_REVISION) + 1] + [estado]
    elif estado == Estado.VENCIDO:
        pasos = pasos + [estado]
    actual = pasos.index(estado)
    return [
        {
            "estado": p,
            "etiqueta": Estado(p).label,
            "situacion": "completado" if i < actual else ("actual" if i == actual else "pendiente"),
        }
        for i, p in enumerate(pasos)
    ]


class DocumentoListaSerializer(serializers.ModelSerializer):
    """Columnas de HU-09: nombre, tipo, estado, propietario, última modificación, tamaño (+ candado)."""

    estado_etiqueta = serializers.CharField(source="get_estado_display", read_only=True)
    tipo = serializers.CharField(source="version_actual.extension", read_only=True)
    tamano = serializers.IntegerField(source="version_actual.tamano", read_only=True)
    numero_version = serializers.IntegerField(source="version_actual.numero", read_only=True)
    firmado = serializers.BooleanField(source="version_actual.firmada", read_only=True)
    tipo_firma = serializers.CharField(source="version_actual.tipo_firma", read_only=True)
    propietario = UsuarioResumenSerializer(source="autor", read_only=True)
    categoria = serializers.SerializerMethodField()
    carpeta = serializers.SerializerMethodField()
    resaltado = serializers.SerializerMethodField(
        help_text="Título con las coincidencias de la búsqueda en <mark> (HTML ya escapado)."
    )

    class Meta:
        model = Documento
        fields = [
            "id", "titulo", "resaltado", "tipo", "estado", "estado_etiqueta", "propietario", "fecha_actualizacion",
            "fecha_creacion", "tamano", "numero_version", "firmado", "tipo_firma", "categoria", "carpeta",
            "etiquetas", "fecha_vencimiento", "visibilidad", "en_papelera",
        ]
        read_only_fields = fields

    def get_categoria(self, obj) -> dict:
        return {"id": obj.categoria_id, "nombre": obj.categoria.nombre}

    def get_carpeta(self, obj) -> dict:
        return {"id": obj.carpeta_id, "nombre": obj.carpeta.nombre}

    def get_resaltado(self, obj) -> str | None:
        resaltador = self.context.get("resaltar")
        return resaltador(obj) if resaltador else None



class UltimaDecisionSerializer(serializers.Serializer):
    decision = serializers.CharField()
    decision_etiqueta = serializers.CharField(source="get_decision_display")
    comentario = serializers.CharField()
    aprobador = UsuarioResumenSerializer()
    fecha = serializers.DateTimeField()


class SeguimientoSerializer(DocumentoListaSerializer):
    """Seguimiento de los documentos propios (S-149): etapa, responsable y, al final, descarga."""

    progreso = serializers.SerializerMethodField()
    firmante = UsuarioResumenSerializer(source="version_actual.firmante", read_only=True, allow_null=True)
    fecha_estado = serializers.DateTimeField(read_only=True)
    ultima_decision = serializers.SerializerMethodField(
        help_text="Última decisión de revisión de la versión actual (con su comentario), si la hay."
    )

    class Meta(DocumentoListaSerializer.Meta):
        fields = DocumentoListaSerializer.Meta.fields + [
            "progreso", "firmante", "fecha_estado", "ultima_decision", "cambio_flujo_pendiente", "firmantes_previos",
            "borrador_id",
        ]
        read_only_fields = fields

    cambio_flujo_pendiente = serializers.SerializerMethodField(
        help_text="Cambio de flujo pendiente (S-155): quién lo pidió, a quién se deriva y el motivo; o null."
    )

    def get_cambio_flujo_pendiente(self, obj) -> dict | None:
        from apps.flujos.cambios import resumen_pendiente

        return resumen_pendiente(obj)

    firmantes_previos = serializers.SerializerMethodField(help_text="S-156: firmantes previos y quién ya firmó.")
    borrador_id = serializers.SerializerMethodField(
        help_text="S-157: borrador de «Crear archivo» del que salió (solo para su autor), para editar el texto."
    )

    def get_borrador_id(self, obj) -> int | None:
        return borrador_id(self.context.get("request"), obj)

    @extend_schema_field(FirmantePrevioSerializer(many=True))
    def get_firmantes_previos(self, obj):
        return firmantes_previos(obj.version_actual)

    def get_progreso(self, obj) -> list[dict]:
        return PasoSerializer(progreso(obj), many=True).data

    @extend_schema_field(UltimaDecisionSerializer(allow_null=True))
    def get_ultima_decision(self, obj):
        decision = obj.aprobaciones.filter(version_id=obj.version_actual_id).select_related("aprobador").first()
        return UltimaDecisionSerializer(decision).data if decision else None

class AccionFirmaSerializer(serializers.Serializer):
    visible = serializers.BooleanField(help_text="Mostrar el botón: el documento está Por firmar con este tipo de firma.")
    habilitado = serializers.BooleanField(help_text="Este usuario puede usarlo ahora.")
    codigo = serializers.CharField(allow_null=True)
    motivo = serializers.CharField(allow_null=True, help_text="Por qué está deshabilitado.")
    aviso = serializers.CharField(allow_null=True, required=False, help_text="Advertencia que no impide firmar (FEA: certificado).")


class AccionesFirmaSerializer(serializers.Serializer):
    fes = AccionFirmaSerializer(help_text="«Firmar con FES»")
    fea = AccionFirmaSerializer(help_text="«Firmar con FEA»")


class DocumentoDetalleSerializer(DocumentoListaSerializer):
    """Pestaña Información (HU-11)."""

    version_actual = VersionSerializer(read_only=True)
    progreso = serializers.SerializerMethodField()
    migas = serializers.SerializerMethodField()
    mi_nivel_acceso = serializers.SerializerMethodField()
    puede_editar = serializers.SerializerMethodField()
    tiene_versiones_firmadas = serializers.SerializerMethodField()
    numero_versiones = serializers.SerializerMethodField()
    resumen_flujo = serializers.SerializerMethodField(help_text="Texto de solo lectura del flujo (HU-08).")
    puede_decidir = serializers.SerializerMethodField()
    puede_firmar = serializers.SerializerMethodField(help_text="Algún botón de firma está habilitado.")
    motivo_no_puede_firmar = serializers.SerializerMethodField()
    acciones_firma = serializers.SerializerMethodField(
        help_text="Botones «Firmar con FES» y «Firmar con FEA»: visible, habilitado, codigo y motivo."
    )
    solicitud_flujo_pendiente = serializers.SerializerMethodField()
    cambio_flujo_pendiente = serializers.SerializerMethodField(
        help_text="Cambio de flujo pendiente (S-155): quién lo pidió, a quién se deriva y el motivo; o null."
    )
    puede_solicitar_cambio_flujo = serializers.SerializerMethodField()
    es_firmante_previo = serializers.SerializerMethodField(
        help_text="S-156: el documento espera mi firma como firmante previo (firmar, pedir cambios o rechazar)."
    )

    class Meta(DocumentoListaSerializer.Meta):
        fields = [f for f in DocumentoListaSerializer.Meta.fields if f != "resaltado"] + [
            "version_actual", "progreso", "migas", "mi_nivel_acceso", "puede_editar",
            "tiene_versiones_firmadas", "numero_versiones", "fecha_estado", "resumen_flujo",
            "puede_decidir", "puede_firmar", "motivo_no_puede_firmar", "acciones_firma", "solicitud_flujo_pendiente",
            "cambio_flujo_pendiente", "puede_solicitar_cambio_flujo", "es_firmante_previo", "borrador_id",
        ]
        read_only_fields = fields

    borrador_id = serializers.SerializerMethodField(
        help_text="S-157: borrador de «Crear archivo» del que salió (solo para su autor), para editar el texto."
    )

    def get_borrador_id(self, obj) -> int | None:
        return borrador_id(self.context.get("request"), obj)

    def get_es_firmante_previo(self, obj) -> bool:
        from apps.firmas.previos import es_previo_pendiente

        request = self.context.get("request")
        return bool(request) and es_previo_pendiente(request.user, obj)

    def get_progreso(self, obj) -> list[dict]:
        return PasoSerializer(progreso(obj), many=True).data

    def get_migas(self, obj) -> list[dict]:
        return self.context["resolutor"].migas(obj.carpeta)

    def get_mi_nivel_acceso(self, obj) -> str:
        from .acceso import nivel_documento

        request = self.context.get("request")
        return nivel_documento(request.user, obj, self.context.get("resolutor")) if request else "SIN_ACCESO"

    def get_puede_editar(self, obj) -> bool:
        return self.get_mi_nivel_acceso(obj) == "EDICION"

    def get_tiene_versiones_firmadas(self, obj) -> bool:
        return obj.versiones.filter(firmada=True).exists()

    def get_numero_versiones(self, obj) -> int:
        return obj.versiones.count()

    def get_resumen_flujo(self, obj) -> str:
        from apps.flujos.services import describir_flujo

        return describir_flujo(obj.version_actual.requiere_aprobacion, obj.version_actual.tipo_firma)

    def get_puede_decidir(self, obj) -> bool:
        from apps.flujos.aprobaciones import bloqueo_para_decidir

        request = self.context.get("request")
        return bool(request) and bloqueo_para_decidir(request.user, obj) is None

    def _acciones(self, obj):
        from apps.firmas.reglas import acciones_firma

        cache = self.context.setdefault("_acciones_firma", {})
        if obj.pk not in cache:
            request = self.context.get("request")
            cache[obj.pk] = acciones_firma(request.user, obj) if request else {
                t: {"visible": False, "habilitado": False, "codigo": None, "motivo": None} for t in ("fes", "fea")
            }
        return cache[obj.pk]

    @extend_schema_field(AccionesFirmaSerializer)
    def get_acciones_firma(self, obj):
        return self._acciones(obj)

    def get_puede_firmar(self, obj) -> bool:
        return any(a["habilitado"] for a in self._acciones(obj).values())

    def get_motivo_no_puede_firmar(self, obj) -> str | None:
        visibles = [a for a in self._acciones(obj).values() if a["visible"]]
        return visibles[0]["motivo"] if visibles else None

    def get_cambio_flujo_pendiente(self, obj) -> dict | None:
        from apps.flujos.cambios import resumen_pendiente

        return resumen_pendiente(obj)

    def get_puede_solicitar_cambio_flujo(self, obj) -> bool:
        """S-155: el autor (o un administrador) y quien lo revisa o firma ahora."""
        from apps.flujos.cambios import es_revisor_actual

        request = self.context.get("request")
        if request is None or obj.en_papelera or obj.estado == "FIRMADO":
            return False
        return self.get_puede_editar(obj) or es_revisor_actual(request.user, obj)

    def get_solicitud_flujo_pendiente(self, obj) -> int | None:
        return obj.solicitudes_flujo.filter(estado="PENDIENTE").values_list("pk", flat=True).first()


class DocumentoSubirSerializer(serializers.Serializer):
    """
    Formulario de HU-07. No existen campos de flujo (requiere aprobación,
    requiere firma, estado): los decide el sistema (RN-01, HU-08).
    """

    archivo = serializers.FileField(use_url=False)
    carpeta = serializers.PrimaryKeyRelatedField(queryset=Carpeta.objects.all())
    categoria = serializers.PrimaryKeyRelatedField(queryset=Categoria.objects.all())
    titulo = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    etiquetas = serializers.ListField(child=serializers.CharField(max_length=200), required=False, default=list)
    fecha_vencimiento = serializers.DateField(required=False, allow_null=True, default=None)
    visibilidad = serializers.ChoiceField(choices=Visibilidad.choices, default=Visibilidad.PUBLICO)
    firmante = serializers.PrimaryKeyRelatedField(
        queryset=Usuario.objects.all(), required=False, allow_null=True, default=None,
        help_text="«Enviar a firmar a»: obligatorio si la firma es FES (ver /firmantes-disponibles/). "
        "En FEA se asigna solo el Firmante FEA designado.",
    )
    firmantes_previos = serializers.ListField(
        child=serializers.CharField(allow_blank=True), required=False, default=None,
        help_text="S-156/S-158: ids de los Firmantes FES que firman antes del firmante final, en orden. Opcional.",
    )
    tipo_firma = serializers.CharField(
        max_length=10, required=False, allow_null=True, allow_blank=True, default=None,
        help_text="S-159: en categorías con «FEA opcional», FEA para firmar con firma avanzada. Si se omite, la de la regla.",
    )


class NuevaVersionSerializer(serializers.Serializer):
    archivo = serializers.FileField(use_url=False)
    nota_cambios = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    firmante = serializers.PrimaryKeyRelatedField(
        queryset=Usuario.objects.all(), required=False, allow_null=True, default=None,
        help_text="Si se omite, se mantiene el firmante de la versión anterior (FES).",
    )
    firmantes_previos = serializers.ListField(
        child=serializers.CharField(allow_blank=True), required=False, default=None,
        help_text="S-156/S-158: ids de los Firmantes FES que firman antes del firmante final, en orden. Si se omite, se mantienen los de la versión anterior; un valor vacío los quita.",
    )
    tipo_firma = serializers.CharField(
        max_length=10, required=False, allow_null=True, allow_blank=True, default=None,
        help_text="S-159: en categorías con «FEA opcional», FEA para firmar con firma avanzada. Si se omite, la de la regla (o FEA si la versión anterior la eligió).",
    )


class DocumentoActualizarSerializer(serializers.Serializer):
    titulo = serializers.CharField(max_length=255, required=False)
    etiquetas = serializers.ListField(child=serializers.CharField(max_length=200), required=False)
    fecha_vencimiento = serializers.DateField(required=False, allow_null=True)
    visibilidad = serializers.ChoiceField(choices=Visibilidad.choices, required=False)
    carpeta = serializers.PrimaryKeyRelatedField(queryset=Carpeta.objects.all(), required=False)


class IntegridadSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    sha256_registrado = serializers.CharField()
    sha256_actual = serializers.CharField(allow_null=True)
    integro = serializers.BooleanField()
    resultado = serializers.CharField()
    verificado_en = serializers.DateTimeField(default=timezone.now)


class ActividadSerializer(serializers.ModelSerializer):
    """Pestaña Actividad (HU-11). Sin IP ni hashes: eso es solo para la auditoría de administradores."""

    actor = serializers.CharField(source="actor_repr")

    class Meta:
        model = EventoAuditoria
        fields = ["secuencia", "fecha", "actor", "accion", "datos"]
        read_only_fields = fields
