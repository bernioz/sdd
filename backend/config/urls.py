from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.core import views_admin

api_v1 = [
    path("auth/", include("apps.usuarios.urls_auth")),
    path("", include("apps.usuarios.urls")),
    path("", include("apps.flujos.urls")),
    path("", include("apps.firmas.urls")),
    path("", include("apps.carpetas.urls")),
    path("", include("apps.documentos.urls")),
    path("", include("apps.notificaciones.urls")),
    path("", include("apps.redaccion.urls")),
    path("auditoria/", include("apps.auditoria.urls")),
    path("administracion/resumen/", views_admin.resumen, name="administracion-resumen"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]

urlpatterns = [
    path("api/v1/", include(api_v1)),
]
