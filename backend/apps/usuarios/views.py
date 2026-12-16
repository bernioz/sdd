import django_filters
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.contexto import Contexto
from apps.core.permisos import AccesoCompleto, EsAdministrador
from apps.core.errores import SinPermiso

from . import services
from .models import Area, DesignacionFirmanteFEA, Usuario
from .serializers import (
    PendientesUsuarioSerializer,
    AreaEntradaSerializer,
    AreaSerializer,
    DesignarFirmanteFEASerializer,
    DirectorioSerializer,
    FirmanteFEAEstadoSerializer,
    MotivoSerializer,
    PasswordTemporalSerializer,
    UsuarioActualizarSerializer,
    UsuarioCrearSerializer,
    UsuarioSerializer,
)


def usuarios_anotados():
    return Usuario.objects.select_related("area__padre").prefetch_related("invitaciones")


class UsuarioFilter(django_filters.FilterSet):
    activo = django_filters.BooleanFilter(field_name="is_active")

    class Meta:
        model = Usuario
        fields = ["rol", "area", "es_aprobador", "activo"]


class UsuarioViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Gestión de usuarios (solo administradores). Los usuarios no se eliminan: se desactivan."""

    permission_classes = [EsAdministrador]
    serializer_class = UsuarioSerializer
    filterset_class = UsuarioFilter
    search_fields = ["email", "nombre", "apellidos"]
    ordering_fields = ["nombre", "apellidos", "email", "fecha_creacion", "last_login"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return usuarios_anotados()

    def _respuesta(self, usuario, status_code=status.HTTP_200_OK):
        usuario = self.get_queryset().get(pk=usuario.pk)
        return Response(UsuarioSerializer(usuario).data, status=status_code)

    @extend_schema(request=UsuarioCrearSerializer, responses={201: UsuarioSerializer})
    def create(self, request, *args, **kwargs):
        entrada = UsuarioCrearSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        usuario = services.crear_usuario(Contexto.desde_request(request), **entrada.validated_data)
        respuesta = self._respuesta(usuario, status.HTTP_201_CREATED)
        respuesta.data["invitacion_enviada"] = usuario.invitacion_enviada  # S-165: None si se dio contraseña
        return respuesta

    @extend_schema(request=None, responses=UsuarioSerializer, summary="Enviar o reenviar la invitación (S-165)")
    @action(detail=True, methods=["post"])
    def invitar(self, request, pk=None):
        from . import invitaciones

        usuario = self.get_object()
        enviada = invitaciones.invitar(Contexto.desde_request(request), usuario)
        respuesta = self._respuesta(usuario)
        respuesta.data["invitacion_enviada"] = enviada
        return respuesta

    @extend_schema(request=UsuarioActualizarSerializer, responses=UsuarioSerializer)
    def partial_update(self, request, *args, **kwargs):
        entrada = UsuarioActualizarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        usuario = services.actualizar_usuario(
            Contexto.desde_request(request), self.get_object(), **entrada.validated_data
        )
        return self._respuesta(usuario)

    @extend_schema(responses=PendientesUsuarioSerializer, summary="Documentos que esperan a este usuario (V-06)")
    @action(detail=True, methods=["get"])
    def pendientes(self, request, pk=None):
        return Response(PendientesUsuarioSerializer(services.pendientes_del_usuario(self.get_object())).data)

    @extend_schema(request=MotivoSerializer, responses=UsuarioSerializer)
    @action(detail=True, methods=["post"])
    def desactivar(self, request, pk=None):
        entrada = MotivoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        usuario = services.desactivar_usuario(Contexto.desde_request(request), self.get_object(), **entrada.validated_data)
        return self._respuesta(usuario)

    @extend_schema(request=MotivoSerializer, responses=UsuarioSerializer)
    @action(detail=True, methods=["post"])
    def activar(self, request, pk=None):
        entrada = MotivoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        usuario = services.activar_usuario(Contexto.desde_request(request), self.get_object(), **entrada.validated_data)
        return self._respuesta(usuario)

    @extend_schema(request=PasswordTemporalSerializer, responses=UsuarioSerializer)
    @action(detail=True, methods=["post"], url_path="restablecer-password")
    def restablecer_password(self, request, pk=None):
        usuario = self.get_object()
        entrada = PasswordTemporalSerializer(data=request.data, context={"usuario": usuario})
        entrada.is_valid(raise_exception=True)
        services.restablecer_password(
            Contexto.desde_request(request), usuario, entrada.validated_data["password_temporal"]
        )
        return self._respuesta(usuario)


class FirmanteFEAView(APIView):
    """Designación del único Firmante FEA (HU-04). Solo administradores."""

    permission_classes = [EsAdministrador]

    def _estado(self):
        historial = DesignacionFirmanteFEA.objects.select_related("usuario", "designado_por", "revocado_por")
        actual = next((d for d in historial if d.vigente), None)
        return FirmanteFEAEstadoSerializer({"actual": actual, "historial": list(historial)}).data

    @extend_schema(responses=FirmanteFEAEstadoSerializer, summary="Firmante FEA actual e historial")
    def get(self, request):
        return Response(self._estado())

    @extend_schema(
        request=DesignarFirmanteFEASerializer,
        responses={200: FirmanteFEAEstadoSerializer},
        summary="Designar o reasignar el Firmante FEA",
        description=(
            "Si otra persona ya es Firmante FEA, responde 409 con `codigo=requiere_confirmar_reasignacion` "
            "y los datos de quien lo tiene; reenvía con `confirmar_reasignacion=true` para reasignar."
        ),
    )
    def post(self, request):
        entrada = DesignarFirmanteFEASerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = entrada.validated_data
        services.designar_firmante_fea(
            Contexto.desde_request(request),
            datos["usuario"],
            confirmar_reasignacion=datos["confirmar_reasignacion"],
            motivo=datos["motivo"],
        )
        return Response(self._estado())

    @extend_schema(request=MotivoSerializer, responses=FirmanteFEAEstadoSerializer, summary="Revocar el Firmante FEA")
    def delete(self, request):
        entrada = MotivoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        services.revocar_firmante_fea(Contexto.desde_request(request), **entrada.validated_data)
        return Response(self._estado())



class AreaViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Áreas de la organización. Las ven el administrador y el Firmante FEA; solo el administrador las gestiona."""

    serializer_class = AreaSerializer
    search_fields = ["nombre"]
    ordering_fields = ["nombre"]
    filterset_fields = ["activa", "padre"]

    def get_permissions(self):
        return [EsAdministrador()] if self.action in ("create", "partial_update") else [PuedeVerDirectorio()]

    def get_queryset(self):
        return (
            Area.objects.select_related("padre")
            .annotate(
                total_usuarios=Count("usuarios", filter=Q(usuarios__is_active=True), distinct=True),
                total_subareas=Count("subareas", distinct=True),
            )
            .order_by("nombre")
        )

    def _respuesta(self, area, status_code=status.HTTP_200_OK):
        return Response(AreaSerializer(self.get_queryset().get(pk=area.pk)).data, status=status_code)

    @extend_schema(request=AreaEntradaSerializer, responses={201: AreaSerializer}, summary="Crear un área")
    def create(self, request, *args, **kwargs):
        entrada = AreaEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        area = services.crear_area(
            Contexto.desde_request(request), nombre=entrada.validated_data.get("nombre", ""),
            padre=entrada.validated_data.get("padre"),
        )
        return self._respuesta(area, status.HTTP_201_CREATED)

    @extend_schema(request=AreaEntradaSerializer, responses=AreaSerializer, summary="Renombrar o activar/desactivar un área")
    def partial_update(self, request, *args, **kwargs):
        entrada = AreaEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        area = services.actualizar_area(Contexto.desde_request(request), self.get_object(), **entrada.validated_data)
        return self._respuesta(area)

    http_method_names = ["get", "post", "patch", "head", "options"]


class PuedeVerDirectorio(AccesoCompleto):
    """Administrador o Firmante FEA."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if not request.user.puede_ver_directorio:
            raise SinPermiso("Solo el administrador y el Firmante FEA ven el directorio.", codigo="sin_permiso")
        return True


class DirectorioFilter(django_filters.FilterSet):
    activo = django_filters.BooleanFilter(field_name="is_active")

    class Meta:
        model = Usuario
        fields = ["rol", "area", "activo"]


class DirectorioViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Lista de usuarios con su perfil y área (consulta). Administrador y Firmante FEA."""

    permission_classes = [PuedeVerDirectorio]
    serializer_class = DirectorioSerializer
    filterset_class = DirectorioFilter
    search_fields = ["email", "nombre", "apellidos", "area__nombre"]
    ordering_fields = ["nombre", "apellidos", "email", "area__nombre"]

    def get_queryset(self):
        return Usuario.objects.select_related("area__padre").order_by("nombre", "apellidos", "pk")
