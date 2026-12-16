from django.db.models import F
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.auditoria.models import EventoAuditoria
from apps.carpetas.acceso import ResolutorAcceso
from apps.core.contexto import Contexto

from . import busqueda, services
from .acceso import auditar_acceso_admin, documentos_visibles, exigir_acceso
from .filters import DocumentoFilter
from .constantes import Estado
from .models import Documento, VersionDocumento
from .serializers import (
    ActividadSerializer,
    DocumentoActualizarSerializer,
    DocumentoDetalleSerializer,
    DocumentoListaSerializer,
    DocumentoSubirSerializer,
    SeguimientoSerializer,
    IntegridadSerializer,
    MotivoSerializer,
    NuevaVersionSerializer,
    VersionSerializer,
)

PARAM_BUSCAR = OpenApiParameter(
    "buscar", OpenApiTypes.STR,
    description=(
        "Búsqueda de texto en español en título, etiquetas y nombre de archivo, sin distinguir mayúsculas ni "
        'tildes y reconociendo plurales y conjugaciones. Admite "frase exacta", -excluir y «o». Sin `orden`, '
        "los resultados vienen por relevancia. Si no hay resultados, la respuesta incluye `sugerencias`."
    ),
)
PARAM_PAPELERA = OpenApiParameter(
    "papelera", OpenApiTypes.BOOL, description="Muestra la papelera (solo carpetas con Edición)."
)
PARAM_ORIGINAL = OpenApiParameter(
    "original", OpenApiTypes.BOOL,
    description="En una versión firmada, entrega el original en vez del PDF sellado.",
)
DESCARGA = OpenApiResponse(response=OpenApiTypes.BINARY, description="Contenido del archivo.")


ETAPAS_SEGUIMIENTO = {
    "en_curso": [Estado.BORRADOR, Estado.EN_REVISION, Estado.APROBADO, Estado.POR_FIRMAR],
    "devueltos": [Estado.RECHAZADO, Estado.CAMBIOS_SOLICITADOS],
    "terminados": [Estado.FIRMADO, Estado.VIGENTE, Estado.VENCIDO],
}
NOMBRES_ETAPAS = list(ETAPAS_SEGUIMIENTO)


class DocumentoViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    Documentos visibles según la matriz de permisos por carpeta (RN-11).
    Un documento sin acceso responde 404.
    """

    serializer_class = DocumentoListaSerializer
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_class = DocumentoFilter
    ordering_fields = ["titulo", "fecha_creacion", "fecha_actualizacion", "estado", "tamano", "tipo", "propietario",
                       "fecha_vencimiento"]
    ordering = ["-fecha_actualizacion"]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.resolutor = ResolutorAcceso(request.user)
        self.ctx = Contexto.desde_request(request)

    # ------------------------------------------------------------ consultas --
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Documento.objects.none()
        papelera = self.action == "list" and self.request.query_params.get("papelera") in ("true", "1")
        qs = documentos_visibles(self.request.user, self.resolutor, papelera=papelera)
        qs = qs.select_related("version_actual", "categoria", "carpeta", "autor").annotate(
            tamano=F("version_actual__tamano"),
            tipo=F("version_actual__extension"),
            propietario=F("autor__nombre"),
        )
        texto = busqueda.limpiar(self.request.query_params.get("buscar")) if self.action == "list" else ""
        if texto:
            qs = busqueda.aplicar(qs, texto)
            self.ordering = ["-relevancia", "-fecha_actualizacion"]  # salvo que se pida `orden`
        return qs

    def get_object(self):
        # Se busca entre TODOS los documentos y luego se valida el acceso, para
        # responder 404 tanto si no existe como si no hay acceso.
        documento = get_object_or_404(
            Documento.objects.select_related("version_actual", "categoria", "carpeta", "autor"), pk=self.kwargs["pk"]
        )
        exigir_acceso(self.request.user, documento, resolutor=self.resolutor)
        auditar_acceso_admin(self.ctx, documento, self.action)
        return documento

    def get_serializer_context(self):
        contexto = super().get_serializer_context()
        contexto["resolutor"] = getattr(self, "resolutor", None)
        texto = busqueda.limpiar(self.request.query_params.get("buscar"))
        if texto:
            contexto["resaltar"] = lambda documento: busqueda.resaltar_titulo(documento, texto)
        return contexto

    def _detalle(self, documento, status_code=status.HTTP_200_OK):
        documento = Documento.objects.select_related("version_actual", "categoria", "carpeta", "autor").get(
            pk=documento.pk
        )
        return Response(DocumentoDetalleSerializer(documento, context=self.get_serializer_context()).data, status=status_code)

    @extend_schema(parameters=[PARAM_BUSCAR, PARAM_PAPELERA], summary="Listar y buscar documentos (HU-09, HU-10)")
    def list(self, request, *args, **kwargs):
        respuesta = super().list(request, *args, **kwargs)
        if respuesta.data.get("count") == 0 and len(request.query_params):
            respuesta.data["sugerencias"] = busqueda.sugerencias(request.query_params)  # CU-08 A1
        return respuesta

    @extend_schema(
        parameters=[OpenApiParameter(
            "etapa", OpenApiTypes.STR, enum=NOMBRES_ETAPAS,
            description="en_curso: en revisión o por firmar; devueltos: rechazados o con cambios solicitados; "
                        "terminados: firmados o vigentes.",
        )],
        responses=SeguimientoSerializer(many=True), summary="Seguimiento de mis documentos (S-149)",
    )
    @action(detail=False, methods=["get"], filterset_class=None)
    def seguimiento(self, request):
        """Documentos que subió el usuario, con su etapa y quién los tiene; descargables al quedar firmados."""
        qs = self.get_queryset().filter(autor=request.user, en_papelera=False).select_related(
            "version_actual__firmante"
        ).order_by("-fecha_estado")
        etapa = request.query_params.get("etapa")
        if etapa in ETAPAS_SEGUIMIENTO:
            qs = qs.filter(estado__in=ETAPAS_SEGUIMIENTO[etapa])
        pagina = self.paginate_queryset(qs)
        return self.get_paginated_response(
            SeguimientoSerializer(pagina, many=True, context=self.get_serializer_context()).data
        )

    @extend_schema(responses=DocumentoDetalleSerializer, summary="Detalle del documento (HU-11)")
    def retrieve(self, request, *args, **kwargs):
        return self._detalle(self.get_object())

    # ------------------------------------------------------------- escritura --
    @extend_schema(
        request={"multipart/form-data": DocumentoSubirSerializer},
        responses={201: DocumentoDetalleSerializer},
        summary="Subir documento (CU-01)",
    )
    def create(self, request, *args, **kwargs):
        entrada = DocumentoSubirSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        documento = services.subir_documento(self.ctx, **entrada.validated_data)
        return self._detalle(documento, status.HTTP_201_CREATED)

    @extend_schema(request=DocumentoActualizarSerializer, responses=DocumentoDetalleSerializer,
                   summary="Editar metadatos o mover de carpeta")
    def partial_update(self, request, *args, **kwargs):
        entrada = DocumentoActualizarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        documento = services.actualizar_documento(self.ctx, self.get_object(), **entrada.validated_data)
        return self._detalle(documento)

    @extend_schema(exclude=True)
    def update(self, request, *args, **kwargs):
        if not kwargs.get("partial"):
            return self.http_method_not_allowed(request, *args, **kwargs)
        return super().update(request, *args, **kwargs)

    # -------------------------------------------------------------- versiones --
    @extend_schema(methods=["get"], responses=VersionSerializer(many=True), summary="Versiones (HU-11, HU-12)")
    @extend_schema(
        methods=["post"],
        request={"multipart/form-data": NuevaVersionSerializer},
        responses={201: DocumentoDetalleSerializer},
        summary="Subir nueva versión (CU-05)",
    )
    @action(detail=True, methods=["get", "post"], pagination_class=None)
    def versiones(self, request, pk=None):
        documento = self.get_object()
        if request.method == "POST":
            entrada = NuevaVersionSerializer(data=request.data)
            entrada.is_valid(raise_exception=True)
            documento = services.subir_nueva_version(self.ctx, documento, **entrada.validated_data)
            return self._detalle(documento, status.HTTP_201_CREATED)
        versiones = documento.versiones.select_related("creada_por", "aprobador", "firmante", "documento")
        return Response(VersionSerializer(versiones, many=True).data)

    def _version(self, documento, numero):
        if numero is None:
            return documento.version_actual
        return get_object_or_404(VersionDocumento, documento=documento, numero=numero)

    def _archivo(self, request, pk, numero, modo):
        documento = self.get_object()
        version = self._version(documento, numero)
        original = request.query_params.get("original") in ("true", "1")
        archivo = services.abrir_para_descarga(self.ctx, documento, version, modo, original=original)
        sellado = bool(version.archivo_sellado) and not original  # S-156: también con firmas previas
        nombre = version.nombre_original
        if sellado:
            nombre = nombre.rsplit(".", 1)[0] + (" (firmado).pdf" if version.firmada else " (con firmas previas).pdf")
        respuesta = FileResponse(
            archivo,
            as_attachment=(modo == services.MODO_DESCARGA),
            filename=nombre,
            content_type=version.tipo_mime,
        )
        respuesta["X-Content-Type-Options"] = "nosniff"
        respuesta["Content-Security-Policy"] = "default-src 'none'"
        respuesta["Cache-Control"] = "private, no-store"
        respuesta["X-Documento-SHA256"] = version.sha256_sellado if sellado else version.sha256
        return respuesta

    @extend_schema(parameters=[PARAM_ORIGINAL], responses={200: DESCARGA}, summary="Descargar la versión actual")
    @action(detail=True, methods=["get"])
    def descargar(self, request, pk=None):
        return self._archivo(request, pk, None, services.MODO_DESCARGA)

    @extend_schema(parameters=[PARAM_ORIGINAL], responses={200: DESCARGA}, summary="Descargar una versión")
    @action(detail=True, methods=["get"], url_path=r"versiones/(?P<numero>\d+)/descargar")
    def descargar_version(self, request, pk=None, numero=None):
        return self._archivo(request, pk, int(numero), services.MODO_DESCARGA)

    @extend_schema(responses={200: DESCARGA}, summary="Vista previa en línea (PDF e imágenes)")
    @action(detail=True, methods=["get"], url_path=r"versiones/(?P<numero>\d+)/vista-previa")
    def vista_previa(self, request, pk=None, numero=None):
        return self._archivo(request, pk, int(numero), services.MODO_VISTA_PREVIA)

    @extend_schema(responses=IntegridadSerializer, summary="Verificar integridad (recalcula el hash)")
    @action(detail=True, methods=["get"], url_path=r"versiones/(?P<numero>\d+)/integridad")
    def integridad(self, request, pk=None, numero=None):
        documento = self.get_object()
        resultado = services.verificar_integridad(self.ctx, documento, self._version(documento, int(numero)))
        return Response(IntegridadSerializer(resultado).data)

    # --------------------------------------------------------------- papelera --
    @extend_schema(request=MotivoSerializer, responses=DocumentoDetalleSerializer, summary="Enviar a la papelera")
    @action(detail=True, methods=["post"])
    def papelera(self, request, pk=None):
        entrada = MotivoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        documento = services.enviar_a_papelera(self.ctx, self.get_object(), **entrada.validated_data)
        return self._detalle(documento)

    @extend_schema(request=None, responses=DocumentoDetalleSerializer, summary="Restaurar desde la papelera")
    @action(detail=True, methods=["post"])
    def restaurar(self, request, pk=None):
        documento = services.restaurar_documento(self.ctx, self.get_object())
        return self._detalle(documento)

    @extend_schema(responses=ActividadSerializer(many=True), summary="Actividad del documento (HU-11)")
    @action(detail=True, methods=["get"])
    def actividad(self, request, pk=None):
        documento = self.get_object()
        eventos = EventoAuditoria.objects.filter(objeto_tipo="documentos.documento", objeto_id=str(documento.pk))
        pagina = self.paginate_queryset(eventos.order_by("-secuencia"))
        return self.get_paginated_response(ActividadSerializer(pagina, many=True).data)
