from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import DocumentoViewSet
from .views_panel import PanelView

router = SimpleRouter()
router.register("documentos", DocumentoViewSet, basename="documento")

urlpatterns = [path("panel/", PanelView.as_view(), name="panel"), *router.urls]
