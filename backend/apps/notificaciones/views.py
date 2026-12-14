import django_filters
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Notificacion
from .serializers import MarcadasSerializer, NotificacionSerializer, ResumenNotificacionesSerializer


class NotificacionFilter(django_filters.FilterSet):
    class Meta:
        model = Notificacion
        fields = ["leida", "tipo"]


class NotificacionViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Avisos dentro del sistema del usuario conectado (HU-34). Cada uno ve solo los suyos."""

    serializer_class = NotificacionSerializer
    filterset_class = NotificacionFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notificacion.objects.none()
        return Notificacion.objects.filter(usuario=self.request.user).select_related(
            "documento", "documento__carpeta", "documento__version_actual"
        )

    @extend_schema(responses=ResumenNotificacionesSerializer, summary="Cantidad de avisos sin leer")
    @action(detail=False, methods=["get"])
    def resumen(self, request):
        return Response({"no_leidas": self.get_queryset().filter(leida=False).count()})

    @extend_schema(request=None, responses=NotificacionSerializer, summary="Marcar como leída")
    @action(detail=True, methods=["post"])
    def leer(self, request, pk=None):
        notificacion = self.get_object()
        if not notificacion.leida:
            notificacion.leida = True
            notificacion.fecha_lectura = timezone.now()
            notificacion.save(update_fields=["leida", "fecha_lectura"])
        return Response(self.get_serializer(notificacion).data)

    @extend_schema(request=None, responses=MarcadasSerializer, summary="Marcar todas como leídas")
    @action(detail=False, methods=["post"], url_path="leer-todas")
    def leer_todas(self, request):
        marcadas = self.get_queryset().filter(leida=False).update(leida=True, fecha_lectura=timezone.now())
        return Response({"marcadas": marcadas})
