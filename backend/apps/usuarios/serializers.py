from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Area, DesignacionFirmanteFEA, Rol, Usuario


def _validar_password(valor, usuario=None):
    try:
        validate_password(valor, usuario)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages)) from exc
    return valor


class UsuarioResumenSerializer(serializers.ModelSerializer):
    nombre_completo = serializers.CharField(read_only=True)

    class Meta:
        model = Usuario
        fields = ["id", "email", "nombre_completo"]
        read_only_fields = fields


class AreaSerializer(serializers.ModelSerializer):
    usuarios = serializers.IntegerField(source="total_usuarios", read_only=True, required=False, help_text="Usuarios activos del área.")
    subareas = serializers.IntegerField(source="total_subareas", read_only=True, required=False, help_text="Subáreas (S-162).")
    nombre_completo = serializers.CharField(read_only=True, help_text="«Área › Subárea» para las subáreas.")

    class Meta:
        model = Area
        fields = ["id", "nombre", "nombre_completo", "padre", "activa", "usuarios", "subareas", "fecha_creacion", "fecha_actualizacion"]
        read_only_fields = ["id", "padre", "usuarios", "subareas", "fecha_creacion", "fecha_actualizacion"]


class AreaResumenSerializer(serializers.ModelSerializer):
    nombre_completo = serializers.CharField(read_only=True)

    class Meta:
        model = Area
        fields = ["id", "nombre", "nombre_completo"]
        read_only_fields = fields


class AreaEntradaSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=100, required=False)
    activa = serializers.BooleanField(required=False)
    padre = serializers.PrimaryKeyRelatedField(
        queryset=Area.objects.all(), allow_null=True, required=False,
        help_text="Área principal (S-162). null = área principal.",
    )


class UsuarioSerializer(serializers.ModelSerializer):
    nombre_completo = serializers.CharField(read_only=True)
    rol_etiqueta = serializers.CharField(source="get_rol_display", read_only=True)
    area = AreaResumenSerializer(read_only=True)
    es_firmante_autorizado = serializers.BooleanField(read_only=True, help_text="Puede firmar con FES.")
    activo = serializers.BooleanField(source="is_active", read_only=True)
    es_firmante_fea = serializers.BooleanField(read_only=True)
    tiene_2fa = serializers.BooleanField(read_only=True)
    requiere_2fa = serializers.BooleanField(read_only=True)
    permisos = serializers.ListField(child=serializers.CharField(), read_only=True)
    ultimo_acceso = serializers.DateTimeField(source="last_login", read_only=True)
    invitacion = serializers.SerializerMethodField(
        help_text="S-165: «PENDIENTE» (aún no crea su contraseña), «VENCIDA» (venció el enlace) o null."
    )
    invitacion_expira = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = [
            "id", "email", "nombre", "apellidos", "cargo", "rut", "nombre_completo", "rol", "rol_etiqueta", "area", "es_aprobador",
            "es_firmante_autorizado", "es_firmante_fea", "permisos", "activo", "tiene_2fa",
            "requiere_2fa", "debe_cambiar_password", "ultimo_acceso", "fecha_creacion",
            "fecha_actualizacion", "invitacion", "invitacion_expira",
        ]
        read_only_fields = fields

    def _estado_invitacion(self, obj):
        from .invitaciones import estado

        if not hasattr(obj, "_estado_invitacion"):
            obj._estado_invitacion = estado(obj)
        return obj._estado_invitacion

    def get_invitacion(self, obj) -> str | None:
        return self._estado_invitacion(obj)[0]

    def get_invitacion_expira(self, obj) -> str | None:
        expira = self._estado_invitacion(obj)[1]
        return expira.isoformat() if expira else None


class UsuarioCrearSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    nombre = serializers.CharField(max_length=100)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    cargo = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    rut = serializers.CharField(max_length=14, required=False, allow_blank=True, default="",
                                help_text="S-161: RUT del usuario (lo usa FirmaGob para firmar con FEA).")
    rol = serializers.ChoiceField(choices=Rol.choices, default=Rol.USUARIO)
    area = serializers.PrimaryKeyRelatedField(queryset=Area.objects.all(), required=False, allow_null=True, default=None)
    es_aprobador = serializers.BooleanField(default=False)
    confirmar_reasignacion = serializers.BooleanField(default=False, help_text="Para el perfil Firmante FEA, si ya hay otro.")
    password_temporal = serializers.CharField(
        write_only=True, trim_whitespace=False, required=False, allow_blank=True, default="",
        help_text="Opcional. Vacío (lo normal, S-165): se envía una invitación al correo para que cree su contraseña.",
    )

    def validate(self, attrs):
        if not attrs.get("password_temporal"):
            attrs["password_temporal"] = None
            return attrs
        provisional = Usuario(email=attrs["email"], nombre=attrs["nombre"], apellidos=attrs.get("apellidos", ""))
        try:
            _validar_password(attrs["password_temporal"], provisional)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"password_temporal": exc.detail}) from exc
        return attrs


class UsuarioActualizarSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254, required=False)
    nombre = serializers.CharField(max_length=100, required=False)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True)
    cargo = serializers.CharField(max_length=160, required=False, allow_blank=True)
    rut = serializers.CharField(max_length=14, required=False, allow_blank=True)
    rol = serializers.ChoiceField(choices=Rol.choices, required=False)
    area = serializers.PrimaryKeyRelatedField(queryset=Area.objects.all(), required=False, allow_null=True)
    es_aprobador = serializers.BooleanField(required=False)
    confirmar_reasignacion = serializers.BooleanField(required=False, default=False)


class MotivoSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PasswordTemporalSerializer(serializers.Serializer):
    password_temporal = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_password_temporal(self, valor):
        return _validar_password(valor, self.context.get("usuario"))


class DesignacionFirmanteFEASerializer(serializers.ModelSerializer):
    usuario = UsuarioResumenSerializer(read_only=True)
    designado_por = UsuarioResumenSerializer(read_only=True)
    revocado_por = UsuarioResumenSerializer(read_only=True)

    class Meta:
        model = DesignacionFirmanteFEA
        fields = ["id", "usuario", "vigente", "desde", "hasta", "designado_por", "revocado_por", "motivo_revocacion"]
        read_only_fields = fields


class FirmanteFEAEstadoSerializer(serializers.Serializer):
    actual = DesignacionFirmanteFEASerializer(allow_null=True)
    historial = DesignacionFirmanteFEASerializer(many=True)


class DesignarFirmanteFEASerializer(serializers.Serializer):
    usuario = serializers.PrimaryKeyRelatedField(queryset=Usuario.objects.all())
    confirmar_reasignacion = serializers.BooleanField(default=False)
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


# ------------------------------------------------------------ autenticación --
class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)


class CodigoSerializer(serializers.Serializer):
    codigo = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "El código debe tener 6 dígitos."})


class CambiarPasswordSerializer(serializers.Serializer):
    actual = serializers.CharField(trim_whitespace=False)
    nueva = serializers.CharField(trim_whitespace=False)

    def validate_nueva(self, valor):
        return _validar_password(valor, self.context["request"].user)


class RecuperarSolicitudSerializer(serializers.Serializer):
    email = serializers.EmailField()


class RecuperarConfirmarSerializer(serializers.Serializer):
    codigo = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "El código tiene 6 dígitos."})
    nueva = serializers.CharField(trim_whitespace=False)


class MensajeSerializer(serializers.Serializer):
    mensaje = serializers.CharField()


class InvitacionTokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)


class InvitacionAceptarSerializer(InvitacionTokenSerializer):
    password = serializers.CharField(trim_whitespace=False)


class InvitacionDatosSerializer(serializers.Serializer):
    email = serializers.EmailField()
    nombre = serializers.CharField()
    expira = serializers.DateTimeField()


class EstadoLoginSerializer(serializers.Serializer):
    estado = serializers.ChoiceField(choices=["autenticado", "requiere_2fa"])
    usuario = UsuarioSerializer(required=False, allow_null=True)
    correo = serializers.CharField(required=False, help_text="Correo (enmascarado) al que se envió el código.")


class SesionSerializer(serializers.Serializer):
    autenticado = serializers.BooleanField()
    mfa_verificado = serializers.BooleanField()
    usuario = UsuarioSerializer(allow_null=True)


class DirectorioSerializer(serializers.ModelSerializer):
    """Ficha pública del directorio (admin y Firmante FEA): sin datos de seguridad."""

    nombre_completo = serializers.CharField(read_only=True)
    rol_etiqueta = serializers.CharField(source="get_rol_display", read_only=True)
    area = AreaResumenSerializer(read_only=True)
    activo = serializers.BooleanField(source="is_active", read_only=True)

    class Meta:
        model = Usuario
        fields = ["id", "nombre_completo", "email", "rol", "rol_etiqueta", "area", "activo"]
        read_only_fields = fields


class CodigoEnviadoSerializer(serializers.Serializer):
    correo = serializers.CharField()


class PendienteUsuarioSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    titulo = serializers.CharField()
    estado = serializers.CharField()
    estado_etiqueta = serializers.CharField()
    espera = serializers.CharField(help_text="Qué falta de esta persona: su firma, su revisión o su firma previa.")


class PendientesUsuarioSerializer(serializers.Serializer):
    """V-06: lo que queda detenido si se desactiva a esta persona."""

    total = serializers.IntegerField()
    documentos = PendienteUsuarioSerializer(many=True)
