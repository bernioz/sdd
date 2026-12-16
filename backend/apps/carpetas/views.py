from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.contexto import Contexto
from apps.core.permisos import EsAdministrador

from . import services
from .acceso import ResolutorAcceso, acceso_de_carpeta
from .models import Carpeta
from .serializers import (
    AccesoCarpetaEntradaSerializer,
    AccesoCarpetaSerializer,
    CarpetaActualizarSerializer,
    CarpetaCrearSerializer,
    CarpetaDetalleSerializer,
    CarpetaSerializer,
)


class CarpetaViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    Carpetas visibles para el usuario actual (RN-11). Una carpeta sin acceso
    responde 404, como si no existiera.
    """

    serializer_class = CarpetaSerializer
    search_fields = ["nombre"]
    ordering_fields = ["nombre", "fecha_creacion", "fecha_actualizacion"]
    http_method_names = ["get", "post", "patch", "put", "delete", "head", "options"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.resolutor = ResolutorAcceso(request.user)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Carpeta.objects.none()
        return self.resolutor.carpetas_visibles()

    def get_serializer_context(self):
        contexto = super().get_serializer_context()
        contexto["resolutor"] = getattr(self, "resolutor", None)
        return contexto

    def get_serializer_class(self):
        return CarpetaDetalleSerializer if self.action == "retrieve" else CarpetaSerializer

    def _respuesta(self, carpeta, status_code=status.HTTP_200_OK):
        self.resolutor = ResolutorAcceso(self.request.user)
        datos = CarpetaDetalleSerializer(carpeta, context=self.get_serializer_context()).data
        return Response(datos, status=status_code)

    @extend_schema(parameters=[
        OpenApiParameter("padre", OpenApiTypes.INT, description="Solo las subcarpetas visibles de esta carpeta."),
        OpenApiParameter("raiz", OpenApiTypes.BOOL, description="Solo las carpetas de primer nivel para el usuario."),
    ])
    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        padre = request.query_params.get("padre")
        raiz = request.query_params.get("raiz") in ("true", "1")
        if padre or raiz:
            objetivo = int(padre) if padre and padre.isdigit() else None
            ids = [c.pk for c in qs if self.resolutor.padre_visible(c) == objetivo]
            qs = qs.filter(pk__in=ids)
        pagina = self.paginate_queryset(qs)
        datos = self.get_serializer(pagina, many=True).data
        return self.get_paginated_response(datos)

    @extend_schema(request=CarpetaCrearSerializer, responses={201: CarpetaDetalleSerializer})
    def create(self, request, *args, **kwargs):
        entrada = CarpetaCrearSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        carpeta = services.crear_carpeta(Contexto.desde_request(request), **entrada.validated_data)
        return self._respuesta(carpeta, status.HTTP_201_CREATED)

    @extend_schema(request=CarpetaActualizarSerializer, responses=CarpetaDetalleSerializer)
    def partial_update(self, request, *args, **kwargs):
        entrada = CarpetaActualizarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        carpeta = services.actualizar_carpeta(
            Contexto.desde_request(request), self.get_object(), **entrada.validated_data
        )
        return self._respuesta(carpeta)

    @extend_schema(exclude=True)
    def update(self, request, *args, **kwargs):
        if not kwargs.get("partial"):
            return self.http_method_not_allowed(request, *args, **kwargs)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        services.eliminar_carpeta(Contexto.desde_request(request), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses=CarpetaSerializer(many=True), summary="Árbol completo visible (sin paginar)")
    @action(detail=False, methods=["get"], pagination_class=None)
    def arbol(self, request):
        qs = self.get_queryset().order_by("profundidad", "nombre").prefetch_related("areas__padre")
        return Response(CarpetaSerializer(qs, many=True, context=self.get_serializer_context()).data)

    @extend_schema(
        methods=["get"], responses=AccesoCarpetaSerializer,
        summary="Áreas con acceso a la carpeta (solo administradores)",
    )
    @extend_schema(
        methods=["put"], request=AccesoCarpetaEntradaSerializer, responses=AccesoCarpetaSerializer,
        summary="Cambiar las áreas con acceso y si es compartida (solo administradores)",
    )
    @action(detail=True, methods=["get", "put"], permission_classes=[EsAdministrador], pagination_class=None)
    def acceso(self, request, pk=None):
        carpeta = self.get_object()
        if request.method == "PUT":
            entrada = AccesoCarpetaEntradaSerializer(data=request.data)
            entrada.is_valid(raise_exception=True)
            datos = entrada.validated_data
            carpeta = services.configurar_acceso(
                Contexto.desde_request(request), carpeta,
                areas=datos["areas"], compartida=datos["compartida"], motivo=datos["motivo"],
            )
        return Response(AccesoCarpetaSerializer(acceso_de_carpeta(carpeta)).data)
