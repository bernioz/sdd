from rest_framework import serializers

from apps.usuarios.serializers import UsuarioResumenSerializer

from .models import CertificadoFEA, Firma


class FirmanteDisponibleSerializer(UsuarioResumenSerializer):
    """Opción del campo «Enviar a firmar a»."""


class PorFirmarSerializer(serializers.Serializer):
    """Fila de la sección «Por firmar» de un firmante."""

    id = serializers.IntegerField()
    titulo = serializers.CharField()
    estado = serializers.CharField()
    autor = UsuarioResumenSerializer()
    categoria = serializers.CharField(source="categoria.nombre")
    carpeta = serializers.CharField(source="carpeta.nombre")
    numero_version = serializers.IntegerField(source="version_actual.numero")
    tipo_firma = serializers.CharField(source="version_actual.tipo_firma")
    visibilidad = serializers.CharField()
    fecha_envio = serializers.DateTimeField(source="fecha_estado")
    cambio_flujo_pendiente = serializers.SerializerMethodField(
        help_text="Cambio de flujo pendiente (S-155): quién lo pidió, a quién se deriva y el motivo; o null."
    )

    def get_cambio_flujo_pendiente(self, obj) -> dict | None:
        from apps.flujos.cambios import resumen_pendiente

        return resumen_pendiente(obj)


class ResumenFirmaSerializer(serializers.Serializer):
    documento_id = serializers.IntegerField()
    titulo = serializers.CharField()
    version = serializers.IntegerField()
    nombre_archivo = serializers.CharField()
    tipo_firma = serializers.CharField()
    firmante = serializers.CharField(allow_null=True)


class InicioFirmaSerializer(serializers.Serializer):
    solicitud_id = serializers.UUIDField()
    correo = serializers.CharField(help_text="Correo enmascarado al que se envió el código.")
    expira = serializers.DateTimeField()
    intentos_permitidos = serializers.IntegerField()
    resumen = ResumenFirmaSerializer()


class CodigoFirmaSerializer(serializers.Serializer):
    codigo = serializers.RegexField(r"^\s*\d{6}\s*$", error_messages={"invalid": "El código tiene 6 dígitos."})


class VerificacionSerializer(serializers.Serializer):
    token_confirmacion = serializers.CharField()
    expira = serializers.DateTimeField()
    pregunta = serializers.CharField()
    resumen = ResumenFirmaSerializer()


class ZonaTimbreSerializer(serializers.Serializer):
    pagina = serializers.IntegerField(help_text="Índice de la página, desde 0.")
    x = serializers.FloatField(help_text="Esquina inferior izquierda, en puntos PDF desde el borde izquierdo.")
    y = serializers.FloatField(help_text="Esquina inferior izquierda, en puntos PDF desde el borde inferior.")
    ancho = serializers.FloatField(read_only=True)
    alto = serializers.FloatField(read_only=True)


class PaginaPDFSerializer(serializers.Serializer):
    ancho = serializers.FloatField()
    alto = serializers.FloatField()


class VistaTimbreSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    paginas = PaginaPDFSerializer(many=True)
    zona = ZonaTimbreSerializer(help_text="Posición por defecto del timbre.")
    y_minima = serializers.FloatField(
        default=0, help_text="S-156: el timbre no puede bajar de esta altura (pie reservado a las leyendas)."
    )


class ConfirmacionSerializer(serializers.Serializer):
    timbre = ZonaTimbreSerializer(
        required=False, allow_null=True, default=None,
        help_text="Posición elegida por el firmante. Si no viene, el timbre va en la posición por defecto.",
    )
    token_confirmacion = serializers.CharField(required=False, allow_blank=True, default="")
    confirmo = serializers.BooleanField(
        required=False, default=False,
        help_text="true solo si la persona respondió «Sí, firmar» a «¿Estás seguro de que quieres firmar este documento?».",
    )


class FirmaSerializer(serializers.ModelSerializer):
    """Fila de la pestaña «Firmas» (HU-28)."""

    firmante = UsuarioResumenSerializer(read_only=True)
    version = serializers.IntegerField(source="version.numero", read_only=True)
    metodo_etiqueta = serializers.CharField(source="get_metodo_display", read_only=True)
    estado_validez = serializers.SerializerMethodField()
    es_firma_previa = serializers.SerializerMethodField(
        help_text="S-156: firma FES de un firmante previo en un documento FEA (no cierra el documento)."
    )

    class Meta:
        model = Firma
        fields = [
            "id", "version", "firmante", "tipo_firma", "metodo", "metodo_etiqueta", "fecha", "ip",
            "codigo_verificacion", "sha256_original", "sha256_sellado", "estado_validez", "detalle_fea",
            "es_firma_previa",
        ]
        read_only_fields = fields

    def get_es_firma_previa(self, obj) -> bool:
        return obj.tipo_firma != obj.version.tipo_firma

    def get_estado_validez(self, obj) -> str:
        from .services import estado_integridad

        return "Válida" if estado_integridad(obj)[0] else "Alterada"


class IntegridadFirmaSerializer(serializers.Serializer):
    firma_id = serializers.IntegerField()
    version = serializers.IntegerField()
    codigo_verificacion = serializers.CharField()
    integro = serializers.BooleanField()
    resultado = serializers.CharField()
    detalle = serializers.DictField()
    verificado_en = serializers.DateTimeField()



class VerificacionFirmaSerializer(IntegridadFirmaSerializer):
    """Verificación por código (pantalla «Verificar firma» del administrador)."""

    documento = serializers.DictField(help_text="{id, titulo, carpeta}")
    firmante = serializers.CharField()
    cargo_firmante = serializers.CharField()
    tipo_firma = serializers.CharField()
    fecha_firma = serializers.DateTimeField()


# ------------------------------------------------------------- certificado FEA --
class CertificadoFEASerializer(serializers.ModelSerializer):
    titular = UsuarioResumenSerializer(source="designacion.usuario", read_only=True)
    registrado_por = UsuarioResumenSerializer(read_only=True)
    estado = serializers.SerializerMethodField(help_text="ACTIVO, POR_VENCER o VENCIDO (HU-04).")
    dias_restantes = serializers.SerializerMethodField()

    class Meta:
        model = CertificadoFEA
        fields = ["id", "titular", "proveedor", "fecha_vencimiento", "numero_serie", "observaciones", "vigente",
                  "estado", "dias_restantes", "registrado_por", "fecha_registro", "fecha_reemplazo"]
        read_only_fields = fields

    def get_estado(self, obj) -> str:
        from .certificados import estado

        return estado(obj)

    def get_dias_restantes(self, obj) -> int:
        from .certificados import dias_restantes

        return dias_restantes(obj)


class CertificadoFEAEstadoSerializer(serializers.Serializer):
    actual = CertificadoFEASerializer(allow_null=True, help_text="Certificado vigente del Firmante FEA actual.")
    dias_aviso = serializers.IntegerField()
    historial = CertificadoFEASerializer(many=True)


class RegistrarCertificadoFEASerializer(serializers.Serializer):
    proveedor = serializers.CharField(max_length=200, help_text="Entidad acreditada que emitió el certificado.")
    fecha_vencimiento = serializers.DateField()
    numero_serie = serializers.CharField(max_length=128, required=False, allow_blank=True, default="")
    observaciones = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class AvisoCertificadoFEASerializer(serializers.Serializer):
    estado = serializers.CharField(help_text="ACTIVO, POR_VENCER, VENCIDO o SIN_CERTIFICADO.")
    destacado = serializers.BooleanField(help_text="Mostrar como aviso destacado (HU-32).")
    proveedor = serializers.CharField(allow_null=True)
    fecha_vencimiento = serializers.DateField(allow_null=True)
    dias_restantes = serializers.IntegerField(allow_null=True)
    mensaje = serializers.CharField()


class InicioFEASerializer(serializers.Serializer):
    metodo = serializers.CharField(help_text="«firmagob» (S-161: firma con la API de FirmaGob) o «manual» (S-152).")
    requiere_otp = serializers.BooleanField(help_text="FirmaGob atendida: pide el OTP de la app del firmante.")
    ambiente_pruebas = serializers.BooleanField(help_text="FirmaGob en ambiente de pruebas: la firma NO es válida.")
    falta_rut = serializers.BooleanField(help_text="El firmante no tiene RUT registrado (FirmaGob no puede firmar).")
    muy_grande_firmagob = serializers.BooleanField(help_text="S-163: el PDF supera el tope de 5 MB por solicitud de FirmaGob.")
    aviso_certificado = serializers.CharField(allow_null=True, help_text="Advertencia si el certificado registrado falta o venció.")


class FirmaGobSerializer(serializers.Serializer):
    otp = serializers.CharField(max_length=8, required=False, allow_blank=True, default="",
                                help_text="Código OTP de la app FirmaGob del firmante (firma atendida).")


class SubirFEASerializer(serializers.Serializer):
    archivo = serializers.FileField(help_text="PDF firmado con el certificado FEA.")
