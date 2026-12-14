from rest_framework.routers import DefaultRouter

from .views import BorradorViewSet

router = DefaultRouter()
router.register("borradores", BorradorViewSet, basename="borrador")

urlpatterns = router.urls
