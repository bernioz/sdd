from rest_framework.routers import SimpleRouter

from .views import EventoAuditoriaViewSet

router = SimpleRouter()
router.register("eventos", EventoAuditoriaViewSet, basename="auditoria-evento")

urlpatterns = router.urls
