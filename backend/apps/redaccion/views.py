from django.db.models import Count
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.carpetas.acceso import ResolutorAcceso
from apps.core.contexto import Contexto
from apps.core.permisos import AccesoCompleto
from apps.documentos.models import Documento
from apps.documentos.serializers import DocumentoDetalleSerializer

from . import services
from .models import AnexoBorrador, Borrador
from .serializers import (
    AnexoBorradorSerializer, AnexoEntradaSerializer, BorradorEntradaSerializer, BorradorListaSerializer,
    BorradorSerializer, CrearDocumentoSerializer, NuevaVersionBorradorSerializer,
)


@extend_schema(tags=["Crear archivo"])
class BorradorViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Borradores de oficios y memorándums. Cada persona ve SOLO los suyos."""

    permission_classes = [AccesoCompleto]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    search_fields = ["titulo", "materia"]
    ordering_fields = ["fecha_actualizacion", "titulo"]

    queryset = Borrador.objects.none()  # para el esquema; el real es get_queryset()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Borrador.objects.none()
        qs = Borrador.objects.filter(propietario=self.request.user)
        if self.action == "list":  # S-157: los ya convertidos en documento no se listan
            return qs.filter(documento__isnull=True).select_related("carpeta", "categoria").annotate(total_anexos=Count("anexos")).order_by(
                "-fecha_actualizacion")
        return qs.prefetch_related("anexos")

    def get_serializer_class(self):
        return BorradorListaSerializer if self.action == "list" else BorradorSerializer

    @property
    def ctx(self):
        return Contexto.desde_request(self.request)

    def _respuesta(self, borrador, status_code=status.HTTP_200_OK):
        return Response(BorradorSerializer(self.get_queryset().get(pk=borrador.pk)).data, status=status_code)

    @extend_schema(request=BorradorEntradaSerializer, responses={201: BorradorSerializer}, summary="Crear borrador")
    def create(self, request):
        entrada = BorradorEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        return self._respuesta(services.crear_borrador(self.ctx, **entrada.validated_data), status.HTTP_201_CREATED)

    @extend_schema(request=BorradorEntradaSerializer, responses=BorradorSerializer, summary="Guardar borrador")
    def partial_update(self, request, pk=None):
        entrada = BorradorEntradaSerializer(data=request.data, partial=True)
        entrada.is_valid(raise_exception=True)
        return self._respuesta(services.actualizar_borrador(self.ctx, self.get_object(), **entrada.validated_data))

    @extend_schema(responses={204: None}, summary="Eliminar borrador")
    def destroy(self, request, pk=None):
        services.eliminar_borrador(self.ctx, self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request={"multipart/form-data": AnexoEntradaSerializer}, responses={201: AnexoBorradorSerializer},
                   summary="Agregar anexo PDF")
    @action(detail=True, methods=["post"], url_path="anexos")
    def anexos(self, request, pk=None):
        entrada = AnexoEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        anexo = services.agregar_anexo(self.ctx, self.get_object(), entrada.validated_data["archivo"])
        return Response(AnexoBorradorSerializer(anexo).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={204: None}, summary="Quitar anexo")
    @action(detail=True, methods=["delete"], url_path=r"anexos/(?P<anexo_id>\d+)")
    def quitar_anexo(self, request, pk=None, anexo_id=None):
        borrador = self.get_object()
        anexo = AnexoBorrador.objects.filter(borrador=borrador, pk=anexo_id).first()
        if anexo is None:
            return Response({"codigo": "no_encontrado", "mensaje": "El anexo no existe.", "detalles": {}},
                            status=status.HTTP_404_NOT_FOUND)
        services.quitar_anexo(self.ctx, anexo)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=NuevaVersionBorradorSerializer, responses={201: DocumentoDetalleSerializer},
                   summary="Guardar el texto editado como una nueva versión del documento (S-157)")
    @action(detail=True, methods=["post"], url_path="nueva-version")
    def nueva_version(self, request, pk=None):
        entrada = NuevaVersionBorradorSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        documento = services.crear_version(self.ctx, self.get_object(), **entrada.validated_data)
        return self._documento(request, documento)

    def _documento(self, request, documento):
        documento = Documento.objects.select_related("version_actual", "categoria", "carpeta", "autor").get(
            pk=documento.pk)
        contexto = {**self.get_serializer_context(), "resolutor": ResolutorAcceso(request.user)}
        return Response(DocumentoDetalleSerializer(documento, context=contexto).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=CrearDocumentoSerializer, responses={201: DocumentoDetalleSerializer},
                   summary="Crear el archivo: genera el PDF y lo sube a la carpeta elegida")
    @action(detail=True, methods=["post"], url_path="crear-documento")
    def crear_documento(self, request, pk=None):
        entrada = CrearDocumentoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        documento = services.crear_documento(self.ctx, self.get_object(), **entrada.validated_data)
        documento = Documento.objects.select_related("version_actual", "categoria", "carpeta", "autor").get(
            pk=documento.pk)
        contexto = {**self.get_serializer_context(), "resolutor": ResolutorAcceso(request.user)}
        return Response(DocumentoDetalleSerializer(documento, context=contexto).data, status=status.HTTP_201_CREATED)
