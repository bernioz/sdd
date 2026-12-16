import django_filters
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.contexto import Contexto
from apps.documentos.acceso import auditar_acceso_admin, exigir_acceso
from apps.documentos.models import Documento
from apps.flujos.models import TipoFirma
from apps.usuarios.models import Usuario

from apps.core.permisos import EsAdministrador
from apps.core.errores import SinPermiso

from . import certificados, fea, reglas, services
from .models import CertificadoFEA, Firma
from .serializers import (
    VerificacionFirmaSerializer,
    CertificadoFEAEstadoSerializer,
    CertificadoFEASerializer,
    RegistrarCertificadoFEASerializer,
    CodigoFirmaSerializer,
    ConfirmacionSerializer,
    FirmanteDisponibleSerializer,
    FirmaSerializer,
    InicioFEASerializer,
    InicioFirmaSerializer,
    FirmaGobSerializer,
    SubirFEASerializer,
    IntegridadFirmaSerializer,
    PorFirmarSerializer,
    VerificacionSerializer,
    VistaTimbreSerializer,
)


class FirmantesDisponiblesView(ListAPIView):
    """
    Opciones del campo «Enviar a firmar a» (FES): Firmantes autorizados activos,
    sin el propio usuario. En FEA no se elige: se asigna el Firmante FEA designado.
    Con `?previos=1` (S-156), las opciones de «Firmantes FES previos»: sin el
    Firmante FEA designado, que firma al final.
    """

    serializer_class = FirmanteDisponibleSerializer
    pagination_class = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Usuario.objects.none()
        excluir = [self.request.user]
        if self.request.query_params.get("previos") in ("1", "true"):
            excluir.append(reglas._firmante_fea())
        return reglas.firmantes_disponibles(excluir=excluir)


class PorFirmarFilter(django_filters.FilterSet):
    tipo_firma = django_filters.ChoiceFilter(
        field_name="version_actual__tipo_firma",
        choices=[(TipoFirma.FES, "FES"), (TipoFirma.FEA, "FEA")],
        help_text="HU-25: filtro por tipo de firma.",
    )

    class Meta:
        model = Documento
        fields = []


@extend_schema(summary="Sección «Por firmar»: documentos asignados a mí (HU-25)")
class PorFirmarView(ListAPIView):
    serializer_class = PorFirmarSerializer
    filterset_class = PorFirmarFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Documento.objects.none()
        return reglas.pendientes_de_firma(self.request.user)


def _documento(request, pk, via):
    documento = get_object_or_404(Documento.objects.select_related("version_actual", "carpeta"), pk=pk)
    exigir_acceso(request.user, documento)
    auditar_acceso_admin(Contexto.desde_request(request), documento, via)
    return documento


def _firma(request, pk, via):
    firma = get_object_or_404(Firma.objects.select_related("documento", "documento__carpeta", "version"), pk=pk)
    exigir_acceso(request.user, firma.documento)
    auditar_acceso_admin(Contexto.desde_request(request), firma.documento, via)
    return firma


class IniciarFirmaView(APIView):
    @extend_schema(request=None, responses={201: InicioFirmaSerializer},
                   summary="Firmar: enviar el código de verificación al correo (CU-03 pasos 2-3)")
    def post(self, request, pk):
        documento = _documento(request, pk, "firma_iniciar")
        solicitud, resumen = services.iniciar_firma(Contexto.desde_request(request), documento)
        return Response(
            {
                "solicitud_id": solicitud.pk,
                "correo": services.enmascarar(solicitud.correo),
                "expira": solicitud.codigo_expira,
                "intentos_permitidos": solicitud.max_intentos,
                "resumen": resumen,
            },
            status=status.HTTP_201_CREATED,
        )


class VistaTimbreView(APIView):
    @extend_schema(responses=VistaTimbreSerializer,
                   summary="Firmar: páginas del PDF y posición por defecto del timbre (solo el firmante)")
    def get(self, request, pk):
        documento = _documento(request, pk, "firma_timbre")
        return Response(VistaTimbreSerializer(services.vista_timbre(Contexto.desde_request(request), documento)).data)


class PaginaTimbreView(APIView):
    @extend_schema(responses={(200, "image/png"): OpenApiTypes.BINARY},
                   summary="Firmar: imagen de una página para ubicar el timbre (solo el firmante)")
    def get(self, request, pk, indice):
        documento = _documento(request, pk, "firma_timbre")
        png = services.imagen_pagina(Contexto.desde_request(request), documento, indice)
        respuesta = HttpResponse(png, content_type="image/png")
        respuesta["Cache-Control"] = "private, no-store"
        return respuesta


class VerificarCodigoView(APIView):
    @extend_schema(request=CodigoFirmaSerializer, responses=VerificacionSerializer,
                   summary="Firmar: verificar el código (CU-03 paso 4)")
    def post(self, request, solicitud_id):
        entrada = CodigoFirmaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        resultado = services.verificar_codigo(Contexto.desde_request(request), solicitud_id, entrada.validated_data["codigo"])
        return Response(VerificacionSerializer(resultado).data)


class ConfirmarFirmaView(APIView):
    @extend_schema(request=ConfirmacionSerializer, responses={201: FirmaSerializer},
                   summary="Firmar: «Sí, firmar» (CU-03 pasos 6-10)")
    def post(self, request, solicitud_id):
        entrada = ConfirmacionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        firma = services.confirmar_firma(
            Contexto.desde_request(request), solicitud_id,
            entrada.validated_data["token_confirmacion"], entrada.validated_data["confirmo"],
            timbre=entrada.validated_data["timbre"],
        )
        return Response(FirmaSerializer(firma).data, status=status.HTTP_201_CREATED)


class CancelarFirmaView(APIView):
    @extend_schema(request=None, responses={204: None}, summary="Firmar: cancelar (CU-03 A2)")
    def post(self, request, solicitud_id):
        services.cancelar_firma(Contexto.desde_request(request), solicitud_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class FirmasDocumentoView(ListAPIView):
    """Pestaña «Firmas» del documento (HU-28)."""

    serializer_class = FirmaSerializer
    pagination_class = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Firma.objects.none()
        documento = _documento(self.request, self.kwargs["pk"], "firmas")
        return documento.firmas.select_related("firmante", "version")


class IntegridadFirmaView(APIView):
    @extend_schema(responses=IntegridadFirmaSerializer, summary="Verificar integridad de una firma (CU-10)")
    def get(self, request, pk):
        firma = _firma(request, pk, "firma_integridad")
        return Response(IntegridadFirmaSerializer(
            services.verificar_integridad_firma(Contexto.desde_request(request), firma)
        ).data)


class VerificarPorCodigoView(APIView):
    """
    Busca una firma por el código impreso en el PDF. Por ahora SOLO administradores
    (pedido del usuario, 14/12/2026; supuesto S-141). Queda auditado.
    """

    permission_classes = [EsAdministrador]

    @extend_schema(responses=VerificacionFirmaSerializer, summary="Verificar una firma por su código (administrador)")
    def get(self, request, codigo):
        firma = Firma.objects.select_related("documento", "documento__carpeta", "version", "firmante").filter(
            codigo_verificacion=codigo.strip().upper()
        ).first()
        if firma is None:
            return Response(
                {"codigo": "no_encontrado", "mensaje": "No existe una firma con ese código.", "detalles": {}},
                status=status.HTTP_404_NOT_FOUND,
            )
        ctx = Contexto.desde_request(request)
        auditar_acceso_admin(ctx, firma.documento, "firma_verificar_codigo")
        datos = services.verificar_integridad_firma(ctx, firma)
        datos.update(
            documento={"id": firma.documento_id, "titulo": firma.documento.titulo,
                       "carpeta": firma.documento.carpeta.nombre},
            firmante=firma.firmante.nombre_completo, cargo_firmante=firma.cargo_firmante,
            tipo_firma=firma.get_tipo_firma_display(), fecha_firma=firma.fecha,
        )
        return Response(VerificacionFirmaSerializer(datos).data)


class ComprobanteView(APIView):
    @extend_schema(responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description="Comprobante PDF.")},
                   summary="Descargar el comprobante de firma (HU-28)")
    def get(self, request, pk):
        firma = _firma(request, pk, "firma_comprobante")
        archivo = services.abrir_comprobante(Contexto.desde_request(request), firma)
        respuesta = FileResponse(
            archivo, as_attachment=True, filename=f"comprobante-{firma.codigo_verificacion}.pdf",
            content_type="application/pdf",
        )
        respuesta["X-Content-Type-Options"] = "nosniff"
        respuesta["Cache-Control"] = "private, no-store"
        return respuesta


# ----------------------------------------------------------------------- FEA --
class IniciarFirmaFEAView(APIView):
    @extend_schema(
        request=None,
        responses={200: InicioFEASerializer, 409: OpenApiResponse(description="Precondición no cumplida")},
        summary="«Firmar con FEA» (S-152): valida que puedas firmar y entrega las advertencias",
        description=(
            "Comprueba que el documento esté Por firmar con FEA, sea PDF y que el usuario sea el Firmante FEA "
            "asignado (no el autor). Si el certificado registrado falta o venció, lo informa en "
            "`aviso_certificado` sin impedir la firma."
        ),
    )
    def post(self, request, pk):
        documento = _documento(request, pk, "firma_fea_iniciar")
        return Response(InicioFEASerializer(fea.iniciar_firma_fea(Contexto.desde_request(request), documento)).data)


class SubirFirmaFEAView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={"multipart/form-data": SubirFEASerializer},
        responses={201: FirmaSerializer},
        summary="Subir el PDF firmado con FEA fuera del sistema (S-152)",
        description=(
            "El Firmante FEA asignado sube el PDF que firmó con su certificado. Debe ser un PDF con al menos una "
            "firma digital incrustada (`pdf_sin_firma_digital`); no se valida el certificado. El documento pasa a "
            "Firmado y el PDF subido queda como el archivo firmado de la versión."
        ),
    )
    def post(self, request, pk):
        documento = _documento(request, pk, "firma_fea_subir")
        entrada = SubirFEASerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        firma = fea.firmar_fea_manual(Contexto.desde_request(request), documento, entrada.validated_data["archivo"])
        return Response(FirmaSerializer(firma, context={"request": request}).data, status=201)


class FirmaGobFEAView(APIView):
    @extend_schema(
        request=FirmaGobSerializer,
        responses={201: FirmaSerializer},
        summary="Firmar con FEA a través de FirmaGob (S-161)",
        description=(
            "El Firmante FEA asignado firma con su certificado de FirmaGob: el sistema envía el PDF pendiente "
            "(con los timbres previos) y el OTP de su app; el PDF firmado que devuelve FirmaGob queda como el "
            "archivo firmado de la versión y el documento pasa a Firmado. Errores de FirmaGob con códigos "
            "`firmagob_*` (OTP inválido, certificado, no disponible)."
        ),
    )
    def post(self, request, pk):
        documento = _documento(request, pk, "firma_fea_firmagob")
        entrada = FirmaGobSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        firma = fea.firmar_fea_firmagob(Contexto.desde_request(request), documento, entrada.validated_data["otp"] or None)
        return Response(FirmaSerializer(firma, context={"request": request}).data, status=201)


class CertificadoFEAView(APIView):
    """Certificado del Firmante FEA (HU-04, HU-32). Lo ven los administradores y el propio Firmante FEA."""

    def get_permissions(self):
        return [EsAdministrador()] if self.request.method == "POST" else super().get_permissions()

    def _estado(self):
        historial = list(CertificadoFEA.objects.select_related("designacion__usuario", "registrado_por"))
        return CertificadoFEAEstadoSerializer({
            "actual": certificados.certificado_vigente(),
            "dias_aviso": certificados.dias_aviso(),
            "historial": historial,
        }).data

    @extend_schema(responses=CertificadoFEAEstadoSerializer, summary="Certificado FEA vigente e historial")
    def get(self, request):
        if not (request.user.es_admin or request.user.es_firmante_fea):
            raise SinPermiso("Solo los administradores y el Firmante FEA ven el certificado FEA.")
        return Response(self._estado())

    @extend_schema(request=RegistrarCertificadoFEASerializer, responses={201: CertificadoFEASerializer},
                   summary="Registrar (o renovar) el certificado del Firmante FEA")
    def post(self, request):
        entrada = RegistrarCertificadoFEASerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        certificado = certificados.registrar_certificado(Contexto.desde_request(request), **entrada.validated_data)
        return Response(CertificadoFEASerializer(certificado).data, status=status.HTTP_201_CREATED)
