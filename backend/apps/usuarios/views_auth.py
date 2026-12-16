from django.contrib.auth import update_session_auth_hash
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.contexto import Contexto
from apps.core.permisos import EstaAutenticado

from . import autenticacion, invitaciones, recuperacion, services
from .serializers import (
    InvitacionAceptarSerializer,
    InvitacionDatosSerializer,
    InvitacionTokenSerializer,
    CambiarPasswordSerializer,
    MensajeSerializer,
    RecuperarConfirmarSerializer,
    RecuperarSolicitudSerializer,
    CodigoEnviadoSerializer,
    CodigoSerializer,
    EstadoLoginSerializer,
    LoginSerializer,
    SesionSerializer,
    UsuarioSerializer,
)
from .views import usuarios_anotados


def _usuario_actual(request):
    return usuarios_anotados().get(pk=request.user.pk)


@method_decorator(csrf_protect, name="dispatch")
class VistaAnonimaProtegida(APIView):
    """
    Vistas que se usan sin sesión iniciada. DRF solo exige CSRF a usuarios
    autenticados; aquí se exige siempre (evita el "login CSRF") y se limita la
    tasa de intentos.
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "autenticacion"


class LoginView(VistaAnonimaProtegida):
    @extend_schema(
        request=LoginSerializer,
        responses=EstadoLoginSerializer,
        summary="Iniciar sesión",
        description=(
            "Valida correo y contraseña y envía un código de 6 dígitos al correo. Responde "
            "`estado=requiere_2fa` y el correo enmascarado; continúa en `/auth/2fa/verificar/`."
        ),
    )
    def post(self, request):
        entrada = LoginSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        correo = autenticacion.iniciar_sesion(request, **entrada.validated_data)
        return Response({"estado": autenticacion.REQUIERE_2FA, "usuario": None, "correo": correo})


class Verificar2FAView(VistaAnonimaProtegida):
    @extend_schema(request=CodigoSerializer, responses=EstadoLoginSerializer, summary="Verificar el código enviado al correo")
    def post(self, request):
        entrada = CodigoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        autenticacion.verificar_segundo_factor(request, entrada.validated_data["codigo"])
        return Response({"estado": autenticacion.AUTENTICADO, "usuario": UsuarioSerializer(_usuario_actual(request)).data})


class Reenviar2FAView(VistaAnonimaProtegida):
    @extend_schema(request=None, responses=CodigoEnviadoSerializer, summary="Reenviar el código al correo")
    def post(self, request):
        return Response({"correo": autenticacion.reenviar_codigo(request)})


class LogoutView(APIView):
    permission_classes = [EstaAutenticado]

    @extend_schema(request=None, responses={204: None}, summary="Cerrar sesión")
    def post(self, request):
        autenticacion.cerrar_sesion(request)
        return Response(status=204)


@method_decorator(ensure_csrf_cookie, name="dispatch")
class SesionView(APIView):
    """Estado de la sesión actual. También entrega la cookie CSRF al frontend."""

    permission_classes = [AllowAny]

    @extend_schema(responses=SesionSerializer, summary="Estado de la sesión (y cookie CSRF)")
    def get(self, request):
        if not request.user.is_authenticated:
            return Response({"autenticado": False, "mfa_verificado": False, "usuario": None})
        return Response({
            "autenticado": True,
            "mfa_verificado": request.user.is_verified(),
            "usuario": UsuarioSerializer(_usuario_actual(request)).data,
        })


class CambiarPasswordView(APIView):
    # Permitido aunque falte cambiar la contraseña temporal o verificar el 2FA:
    # es justamente el paso que desbloquea la cuenta.
    permission_classes = [EstaAutenticado]

    @extend_schema(request=CambiarPasswordSerializer, responses=UsuarioSerializer, summary="Cambiar mi contraseña")
    def post(self, request):
        entrada = CambiarPasswordSerializer(data=request.data, context={"request": request})
        entrada.is_valid(raise_exception=True)
        usuario = services.cambiar_password_propia(
            Contexto.desde_request(request), request.user, **entrada.validated_data
        )
        update_session_auth_hash(request, usuario)
        return Response(UsuarioSerializer(_usuario_actual(request)).data)


# ------------------------------------------------- recuperar contraseña (S-151) --
class RecuperarSolicitarView(VistaAnonimaProtegida):
    @extend_schema(
        request=RecuperarSolicitudSerializer, responses=MensajeSerializer, summary="Olvidé mi contraseña: pedir código",
        description="Responde lo mismo exista o no la cuenta. Si existe y está activa, envía un código al correo.",
    )
    def post(self, request):
        entrada = RecuperarSolicitudSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        return Response({"mensaje": recuperacion.solicitar(request, entrada.validated_data["email"])})


class RecuperarReenviarView(VistaAnonimaProtegida):
    @extend_schema(request=None, responses=MensajeSerializer, summary="Olvidé mi contraseña: reenviar código")
    def post(self, request):
        return Response({"mensaje": recuperacion.reenviar(request)})


class RecuperarConfirmarView(VistaAnonimaProtegida):
    @extend_schema(
        request=RecuperarConfirmarSerializer, responses=MensajeSerializer,
        summary="Olvidé mi contraseña: código y contraseña nueva",
        description="Fija la contraseña nueva y cierra las sesiones abiertas. No inicia sesión.",
    )
    def post(self, request):
        entrada = RecuperarConfirmarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        recuperacion.confirmar(request, **entrada.validated_data)
        return Response({"mensaje": "Tu contraseña se restableció. Ya puedes iniciar sesión con la nueva."})


class InvitacionConsultarView(VistaAnonimaProtegida):
    @extend_schema(request=InvitacionTokenSerializer, responses=InvitacionDatosSerializer,
                   summary="Invitación: datos de la cuenta por activar (S-165)")
    def post(self, request):
        entrada = InvitacionTokenSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        return Response(InvitacionDatosSerializer(invitaciones.consultar(entrada.validated_data["token"])).data)


class InvitacionAceptarView(VistaAnonimaProtegida):
    @extend_schema(request=InvitacionAceptarSerializer, responses=MensajeSerializer,
                   summary="Invitación: crear la contraseña (S-165)",
                   description="Fija la contraseña y deja el enlace usado. No inicia sesión.")
    def post(self, request):
        entrada = InvitacionAceptarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        invitaciones.aceptar(request, **entrada.validated_data)
        return Response({"mensaje": "Tu cuenta quedó activa. Ingresa con tu correo y la contraseña que creaste."})
