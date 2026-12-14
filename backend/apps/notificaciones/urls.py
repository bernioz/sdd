from rest_framework.routers import DefaultRouter

from .views import NotificacionViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("notificaciones", NotificacionViewSet, basename="notificacion")

urlpatterns = router.urls
