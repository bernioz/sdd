from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import AreaViewSet, DirectorioViewSet, FirmanteFEAView, UsuarioViewSet

router = SimpleRouter()
router.register("usuarios", UsuarioViewSet, basename="usuario")
router.register("areas", AreaViewSet, basename="area")
router.register("directorio", DirectorioViewSet, basename="directorio")

urlpatterns = [
    path("firmante-fea/", FirmanteFEAView.as_view(), name="firmante-fea"),
    *router.urls,
]
