from rest_framework.routers import SimpleRouter

from .views import CarpetaViewSet

router = SimpleRouter()
router.register("carpetas", CarpetaViewSet, basename="carpeta")

urlpatterns = router.urls
