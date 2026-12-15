from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.carpetas.acceso import ResolutorAcceso

from apps.firmas.serializers import AvisoCertificadoFEASerializer

from .acceso import documentos_visibles
from .constantes import Estado
from .vencimientos import dias_por_vencer, q_por_vencer


class PanelSerializer(serializers.Serializer):
    por_vencer = serializers.IntegerField(help_text="Vigentes o firmados que vencen pronto (HU-35).")
    dias_por_vencer = serializers.IntegerField()
    vencidos = serializers.IntegerField()
    por_aprobar = serializers.IntegerField(allow_null=True, help_text="null si no es aprobador ni administrador.")
    por_firmar = serializers.IntegerField(allow_null=True, help_text="null si no es firmante.")
    cambios_flujo = serializers.IntegerField(
        allow_null=True, help_text="Cambios de flujo que debo aceptar o rechazar (S-155); null si no es firmante."
    )
    notificaciones_no_leidas = serializers.IntegerField()
    certificado_fea = AvisoCertificadoFEASerializer(
        allow_null=True, help_text="Estado del certificado FEA (HU-32). Solo Firmante FEA y administradores."
    )


class PanelView(APIView):
    """Métricas del panel inicial. Solo cuenta lo que el usuario puede ver (RN-11, RN-16)."""

    @extend_schema(responses=PanelSerializer, summary="Panel inicial: contadores")
    def get(self, request):
        from apps.firmas.certificados import resumen_panel
        from apps.firmas.reglas import pendientes_de_firma
        from apps.flujos.aprobaciones import bandeja
        from apps.flujos.cambios import por_resolver
        from apps.notificaciones.models import Notificacion

        usuario = request.user
        visibles = documentos_visibles(usuario, ResolutorAcceso(usuario))
        es_firmante = usuario.es_firmante_autorizado or usuario.es_firmante_fea
        datos = {
            "por_vencer": visibles.filter(q_por_vencer()).count(),
            "dias_por_vencer": dias_por_vencer(),
            "vencidos": visibles.filter(estado=Estado.VENCIDO).count(),
            "por_aprobar": bandeja(usuario).count() if (usuario.puede_aprobar or usuario.es_admin) else None,
            "por_firmar": pendientes_de_firma(usuario).count() if es_firmante else None,
            "cambios_flujo": len(por_resolver(usuario)) if es_firmante else None,
            "notificaciones_no_leidas": Notificacion.objects.filter(usuario=usuario, leida=False).count(),
            "certificado_fea": resumen_panel(usuario),
        }
        return Response(PanelSerializer(datos).data)
