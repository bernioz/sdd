from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.contexto import Contexto
from apps.core.permisos import EsAdministrador
from apps.core.resumen_admin import recordar_verificacion

from . import acciones
from .filters import EventoAuditoriaFilter
from .models import EventoAuditoria
from .serializers import EventoAuditoriaSerializer, ResultadoVerificacionSerializer
from .services import registrar_evento, verificar_cadena


class EventoAuditoriaViewSet(viewsets.ReadOnlyModelViewSet):
    """Registro de actividad (solo lectura, solo administradores)."""

    queryset = EventoAuditoria.objects.all()
    serializer_class = EventoAuditoriaSerializer
    permission_classes = [EsAdministrador]
    filterset_class = EventoAuditoriaFilter
    search_fields = ["actor_repr", "objeto_repr", "accion"]
    ordering_fields = ["secuencia", "fecha"]

    @extend_schema(responses=ResultadoVerificacionSerializer, summary="Verificar la integridad de la cadena")
    @action(detail=False, methods=["get"])
    def verificar(self, request):
        resultado = verificar_cadena()
        recordar_verificacion(resultado)
        with transaction.atomic():
            registrar_evento(
                Contexto.desde_request(request),
                acciones.AUDITORIA_VERIFICADA,
                datos={"integra": resultado["integra"], "eventos_verificados": resultado["eventos_verificados"]},
            )
        return Response(ResultadoVerificacionSerializer(resultado).data)
