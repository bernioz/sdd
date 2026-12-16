import django_filters
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.auditoria.models import EventoAuditoria
from apps.carpetas.acceso import ResolutorAcceso
from apps.carpetas.models import Carpeta, NivelAcceso
from apps.core.contexto import Contexto
from apps.core.errores import ErrorNegocio
from apps.core.permisos import EsAdministrador
from apps.documentos.constantes import Estado, pasos_del_flujo
from apps.documentos.serializers import ActividadSerializer
from apps.usuarios.serializers import UsuarioResumenSerializer

from . import services
from .models import Categoria, ReglaCarpeta
from .serializers import (
    CategoriaActualizarSerializer,
    CategoriaCrearSerializer,
    CategoriaRespuestaSerializer,
    CategoriaSerializer,
    ReglaCarpetaEntradaSerializer,
    ReglaCarpetaEstadoSerializer,
    ResumenFlujoSerializer,
)


class CategoriaFilter(django_filters.FilterSet):
    class Meta:
        model = Categoria
        fields = ["activa", "tipo_firma", "requiere_aprobacion", "aprobador"]


class CategoriaViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    Categorías y sus reglas de flujo (HU-15, CU-06). Todos las consultan (para
    elegir al subir); solo los administradores las crean o modifican. No se
    eliminan: se desactivan.
    """

    serializer_class = CategoriaSerializer
    filterset_class = CategoriaFilter
    search_fields = ["nombre", "descripcion"]
    ordering_fields = ["nombre", "fecha_creacion"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = Categoria.objects.select_related("aprobador")
        if getattr(self, "swagger_fake_view", False) or self.request.user.es_admin:
            return qs
        return qs.filter(activa=True)

    def get_permissions(self):
        if self.action in ("create", "partial_update", "update"):
            return [EsAdministrador()]
        return super().get_permissions()

    @extend_schema(request=CategoriaCrearSerializer, responses={201: CategoriaRespuestaSerializer})
    def create(self, request, *args, **kwargs):
        entrada = CategoriaCrearSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        categoria, avisos = services.crear_categoria(Contexto.desde_request(request), **entrada.validated_data)
        return Response({"categoria": CategoriaSerializer(categoria).data, "advertencias": avisos}, status=201)

    @extend_schema(request=CategoriaActualizarSerializer, responses=CategoriaRespuestaSerializer)
    def partial_update(self, request, *args, **kwargs):
        entrada = CategoriaActualizarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        categoria, avisos = services.actualizar_categoria(
            Contexto.desde_request(request), self.get_object(), **entrada.validated_data
        )
        return Response({"categoria": CategoriaSerializer(categoria).data, "advertencias": avisos})

    @extend_schema(exclude=True)
    def update(self, request, *args, **kwargs):
        if not kwargs.get("partial"):
            return self.http_method_not_allowed(request, *args, **kwargs)
        return super().update(request, *args, **kwargs)

    @extend_schema(responses=ActividadSerializer(many=True), summary="Historial de cambios de la regla (HU-15)")
    @action(detail=True, methods=["get"], permission_classes=[EsAdministrador])
    def historial(self, request, pk=None):
        categoria = self.get_object()
        eventos = EventoAuditoria.objects.filter(objeto_tipo="flujos.categoria", objeto_id=str(categoria.pk))
        pagina = self.paginate_queryset(eventos.order_by("-secuencia"))
        return self.get_paginated_response(ActividadSerializer(pagina, many=True).data)

    @extend_schema(
        parameters=[
            OpenApiParameter("carpeta", OpenApiTypes.INT, required=True, description="Carpeta destino."),
            OpenApiParameter("firma", OpenApiTypes.STR, required=False,
                             description="S-159: FEA si se elige en una categoría con «FEA opcional»."),
        ],
        responses=ResumenFlujoSerializer,
        summary="Resumen del flujo que tendrá un documento (HU-08)",
    )
    @action(detail=True, methods=["get"], url_path="resumen-flujo")
    def resumen_flujo(self, request, pk=None):
        categoria = self.get_object()
        carpeta_id = request.query_params.get("carpeta")
        if not (carpeta_id and carpeta_id.isdigit()):
            raise ErrorNegocio("Indica la carpeta destino (parámetro `carpeta`).", codigo="carpeta_requerida")
        carpeta = get_object_or_404(Carpeta, pk=int(carpeta_id))
        ResolutorAcceso(request.user).exigir(carpeta, NivelAcceso.LECTURA)
        base = services.resolver_flujo(categoria, carpeta, validar=False)
        flujo = services.elegir_firma(base, request.query_params.get("firma") or None)
        pasos = pasos_del_flujo(flujo.requiere_aprobacion, flujo.requiere_firma)
        return Response(ResumenFlujoSerializer({
            "requiere_aprobacion": flujo.requiere_aprobacion,
            "tipo_firma": flujo.tipo_firma,
            "aprobador": flujo.aprobador,
            "origen": flujo.origen,
            "origen_nombre": flujo.origen_nombre,
            "descripcion": flujo.descripcion(),
            "solo_pdf": flujo.solo_pdf,
            "fea_opcional": base.fea_opcional,
            "plantilla": categoria.plantilla,
            "pasos": [{"estado": p, "etiqueta": Estado(p).label} for p in pasos],
            "nota": services.NOTA_REGLAS,
        }).data)


class ReglaCarpetaView(APIView):
    """Regla de flujo por defecto de una carpeta (HU-16)."""

    def get_permissions(self):
        if self.request.method in ("PUT", "DELETE"):
            return [EsAdministrador()]
        return super().get_permissions()

    def _carpeta(self, request, pk):
        carpeta = get_object_or_404(Carpeta, pk=pk)
        ResolutorAcceso(request.user).exigir(carpeta, NivelAcceso.LECTURA)
        return carpeta

    def _estado(self, carpeta, avisos=()):
        propia = ReglaCarpeta.objects.select_related("aprobador").filter(carpeta=carpeta).first()
        efectiva = services.regla_carpeta_efectiva(carpeta)
        heredada = None
        if efectiva is not None and efectiva.carpeta_id != carpeta.pk:
            heredada = {"id": efectiva.carpeta_id, "nombre": efectiva.carpeta.nombre}
        return ReglaCarpetaEstadoSerializer({
            "propia": propia,
            "efectiva": efectiva,
            "heredada_de": heredada,
            "nota": "La regla de la categoría prevalece sobre la de la carpeta. "
                    "La regla de la carpeta solo se aplica a documentos cuya categoría no tiene reglas.",
            "advertencias": list(avisos),
        }).data

    @extend_schema(responses=ReglaCarpetaEstadoSerializer, summary="Regla por defecto de la carpeta")
    def get(self, request, pk):
        return Response(self._estado(self._carpeta(request, pk)))

    @extend_schema(request=ReglaCarpetaEntradaSerializer, responses=ReglaCarpetaEstadoSerializer,
                   summary="Definir la regla por defecto de la carpeta (administrador)")
    def put(self, request, pk):
        carpeta = self._carpeta(request, pk)
        entrada = ReglaCarpetaEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        _, avisos = services.definir_regla_carpeta(Contexto.desde_request(request), carpeta, **entrada.validated_data)
        return Response(self._estado(carpeta, avisos))

    @extend_schema(request=None, responses={204: None}, summary="Quitar la regla propia (vuelve a heredar)")
    def delete(self, request, pk):
        services.eliminar_regla_carpeta(Contexto.desde_request(request), self._carpeta(request, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class AprobadoresDisponiblesView(APIView):
    """
    Opciones de «Aprobador» al proponer un cambio de flujo (CU-07): usuarios
    activos con el permiso Aprobador. Solo lectura; no cambia ninguna regla.
    """

    @extend_schema(responses=UsuarioResumenSerializer(many=True), summary="Aprobadores disponibles")
    def get(self, request):
        from apps.usuarios.models import Usuario

        qs = Usuario.objects.filter(es_aprobador=True, is_active=True).order_by("nombre", "apellidos")
        return Response(UsuarioResumenSerializer(qs, many=True).data)
