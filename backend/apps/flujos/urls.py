from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import AprobadoresDisponiblesView, CategoriaViewSet, ReglaCarpetaView
from .views_aprobacion import (
    AprobacionesDocumentoView,
    BandejaAprobacionesView,
    CrearSolicitudView,
    DecisionView,
    SolicitudViewSet,
)

router = SimpleRouter()
router.register("categorias", CategoriaViewSet, basename="categoria")
router.register("solicitudes-cambio-flujo", SolicitudViewSet, basename="solicitud-cambio-flujo")

urlpatterns = [
    path("carpetas/<int:pk>/regla/", ReglaCarpetaView.as_view(), name="carpeta-regla"),
    path("aprobadores-disponibles/", AprobadoresDisponiblesView.as_view(), name="aprobadores-disponibles"),
    path("aprobaciones/pendientes/", BandejaAprobacionesView.as_view(), name="aprobaciones-pendientes"),
    path("documentos/<int:pk>/decision/", DecisionView.as_view(), name="documento-decision"),
    path("documentos/<int:pk>/aprobaciones/", AprobacionesDocumentoView.as_view(), name="documento-aprobaciones"),
    path(
        "documentos/<int:pk>/solicitudes-cambio-flujo/", CrearSolicitudView.as_view(), name="documento-solicitud-flujo"
    ),
    *router.urls,
]
