from django.urls import path

from . import views

urlpatterns = [
    path("firmantes-disponibles/", views.FirmantesDisponiblesView.as_view(), name="firmantes-disponibles"),
    path("firmas/pendientes/", views.PorFirmarView.as_view(), name="firmas-pendientes"),
    path("documentos/<int:pk>/firma/iniciar/", views.IniciarFirmaView.as_view(), name="firma-iniciar"),
    path("documentos/<int:pk>/firma/timbre/", views.VistaTimbreView.as_view(), name="firma-timbre"),
    path("documentos/<int:pk>/firma/timbre/paginas/<int:indice>/", views.PaginaTimbreView.as_view(),
         name="firma-timbre-pagina"),
    path("documentos/<int:pk>/firmas/", views.FirmasDocumentoView.as_view(), name="documento-firmas"),
    path("firmas/solicitudes/<uuid:solicitud_id>/verificar/", views.VerificarCodigoView.as_view(),
         name="firma-verificar"),
    path("firmas/solicitudes/<uuid:solicitud_id>/confirmar/", views.ConfirmarFirmaView.as_view(),
         name="firma-confirmar"),
    path("firmas/solicitudes/<uuid:solicitud_id>/cancelar/", views.CancelarFirmaView.as_view(),
         name="firma-cancelar"),
    path("documentos/<int:pk>/firma-fea/iniciar/", views.IniciarFirmaFEAView.as_view(), name="firma-fea-iniciar"),
    path("documentos/<int:pk>/firma-fea/subir/", views.SubirFirmaFEAView.as_view(), name="firma-fea-subir"),
    path("documentos/<int:pk>/firma-fea/firmagob/", views.FirmaGobFEAView.as_view(), name="firma-fea-firmagob"),
    path("firmante-fea/certificado/", views.CertificadoFEAView.as_view(), name="certificado-fea"),
    path("firmas/<int:pk>/comprobante/", views.ComprobanteView.as_view(), name="firma-comprobante"),
    path("firmas/<int:pk>/integridad/", views.IntegridadFirmaView.as_view(), name="firma-integridad"),
    path("firmas/verificar/<str:codigo>/", views.VerificarPorCodigoView.as_view(), name="firma-verificar-codigo"),
]
