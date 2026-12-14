from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import CarpetaViewSet, PermisosDeUsuarioView

router = SimpleRouter()
router.register("carpetas", CarpetaViewSet, basename="carpeta")

urlpatterns = [
    path("usuarios/<int:pk>/permisos-carpetas/", PermisosDeUsuarioView.as_view(), name="usuario-permisos-carpetas"),
    *router.urls,
]
