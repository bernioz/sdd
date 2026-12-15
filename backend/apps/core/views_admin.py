from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .permisos import EsAdministrador
from .resumen_admin import resumen_administracion


@extend_schema(responses=OpenApiTypes.OBJECT, summary="Resumen y alertas de la portada de Administración")
@api_view(["GET"])
@permission_classes([EsAdministrador])
def resumen(request):
    return Response(resumen_administracion())
