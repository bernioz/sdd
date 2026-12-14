import django_filters
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.contexto import Contexto
from apps.documentos.acceso import auditar_acceso_admin, exigir_acceso
from apps.documentos.models import Documento
from apps.documentos.serializers import DocumentoDetalleSerializer
from apps.carpetas.acceso import ResolutorAcceso

from . import aprobaciones, cambios
from .models import Aprobacion, SolicitudCambioFlujo
from .serializers import (
    ACCIONES_DECISION,
    AprobacionSerializer,
    DecisionSerializer,
    PendienteSerializer,
    ResolucionSerializer,
    SolicitudCrearSerializer,
    SolicitudRespuestaSerializer,
    SolicitudSerializer,
)


def _documento(request, pk, via):
    documento = get_object_or_404(Documento.objects.select_related("version_actual", "carpeta"), pk=pk)
    exigir_acceso(request.user, documento)
    auditar_acceso_admin(Contexto.desde_request(request), documento, via)
    return documento


def _detalle(request, documento, view):
    documento = Documento.objects.select_related("version_actual", "categoria", "carpeta", "autor").get(pk=documento.pk)
    contexto = {"request": request, "view": view, "resolutor": ResolutorAcceso(request.user)}
    return DocumentoDetalleSerializer(documento, context=contexto).data


class BandejaAprobacionesView(ListAPIView):
    """Bandeja de pendientes de revisión, en orden de llegada (HU-20)."""

    serializer_class = PendienteSerializer
    filterset_fields = ["categoria", "autor"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Documento.objects.none()
        return aprobaciones.bandeja(self.request.user)


class DecisionView(APIView):
    @extend_schema(
        request=DecisionSerializer, responses=DocumentoDetalleSerializer,
        summary="Aprobar, rechazar o solicitar cambios (CU-02)",
    )
    def post(self, request, pk):
        documento = _documento(request, pk, "decision")
        entrada = DecisionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        documento, _ = aprobaciones.decidir(
            Contexto.desde_request(request), documento, ACCIONES_DECISION[entrada.validated_data["decision"]],
            entrada.validated_data["comentario"],
        )
        return Response(_detalle(request, documento, self))


class AprobacionesDocumentoView(ListAPIView):
    """Historial de decisiones del documento, con sus comentarios (HU-23)."""

    serializer_class = AprobacionSerializer
    pagination_class = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Aprobacion.objects.none()
        documento = _documento(self.request, self.kwargs["pk"], "aprobaciones")
        return documento.aprobaciones.select_related("aprobador", "version")


class CrearSolicitudView(APIView):
    @extend_schema(
        request=SolicitudCrearSerializer, responses={201: SolicitudRespuestaSerializer},
        summary="Solicitar un cambio de flujo (HU-18, CU-07)",
    )
    def post(self, request, pk):
        documento = _documento(request, pk, "solicitud_cambio_flujo")
        entrada = SolicitudCrearSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        solicitud, avisos = cambios.crear_solicitud(Contexto.desde_request(request), documento, **entrada.validated_data)
        return Response(
            {"solicitud": SolicitudSerializer(solicitud, context={"request": request}).data, "advertencias": avisos},
            status=201,
        )


class SolicitudFilter(django_filters.FilterSet):
    class Meta:
        model = SolicitudCambioFlujo
        fields = ["estado", "documento", "solicitante"]


class SolicitudViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """
    Solicitudes de cambio de flujo. Un administrador ve todas; un aprobador, las
    de sus documentos; cada usuario, las propias.
    """

    serializer_class = SolicitudSerializer
    filterset_class = SolicitudFilter
    ordering_fields = ["fecha_creacion", "fecha_resolucion"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SolicitudCambioFlujo.objects.none()
        return cambios.solicitudes_visibles(self.request.user)

    def retrieve(self, request, *args, **kwargs):
        solicitud = self.get_object()
        auditar_acceso_admin(Contexto.desde_request(request), solicitud.documento, "solicitud_detalle")
        return Response(self.get_serializer(solicitud).data)

    def _resolver(self, request, funcion):
        entrada = ResolucionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        solicitud = self.get_object()
        auditar_acceso_admin(Contexto.desde_request(request), solicitud.documento, f"solicitud_{funcion.__name__}")
        resultado = funcion(Contexto.desde_request(request), solicitud, entrada.validated_data["comentario"])
        solicitud = resultado[0] if isinstance(resultado, tuple) else resultado
        # Quien la resolvió puede dejar de "verla" (p. ej., el aprobador reasignado), pero recibe el resultado.
        solicitud = SolicitudCambioFlujo.objects.select_related(
            "documento", "solicitante", "aprobador", "resuelta_por"
        ).get(pk=solicitud.pk)
        return Response(SolicitudSerializer(solicitud, context={"request": request}).data)

    @extend_schema(request=ResolucionSerializer, responses=SolicitudSerializer, summary="Aceptar la solicitud (HU-19)")
    @action(detail=True, methods=["post"])
    def aceptar(self, request, pk=None):
        return self._resolver(request, cambios.aceptar_solicitud)

    @extend_schema(request=ResolucionSerializer, responses=SolicitudSerializer, summary="Rechazar la solicitud (HU-19)")
    @action(detail=True, methods=["post"])
    def rechazar(self, request, pk=None):
        return self._resolver(request, cambios.rechazar_solicitud)
