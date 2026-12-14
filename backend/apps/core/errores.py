"""
Errores de la API con formato uniforme y mensajes en español:

    {"codigo": "sin_permiso", "mensaje": "No tienes permiso ...", "detalles": {...}}
"""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response


class ErrorNegocio(exceptions.APIException):
    """Violación de una regla de negocio. Lánzala desde los servicios."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "regla_de_negocio"
    default_detail = "La operación no está permitida."

    def __init__(self, mensaje=None, codigo=None, detalles=None, status_code=None):
        self.mensaje = mensaje or self.default_detail
        self.codigo = codigo or self.default_code
        self.detalles = detalles or {}
        if status_code:
            self.status_code = status_code
        super().__init__(detail=self.mensaje, code=self.codigo)


class Conflicto(ErrorNegocio):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflicto"


class SinPermiso(ErrorNegocio):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "sin_permiso"
    default_detail = "No tienes permiso para realizar esta acción."


MENSAJES = {
    exceptions.NotAuthenticated: ("no_autenticado", "Debes iniciar sesión."),
    exceptions.AuthenticationFailed: ("autenticacion_fallida", "No se pudo autenticar."),
    exceptions.PermissionDenied: ("sin_permiso", "No tienes permiso para realizar esta acción."),
    exceptions.NotFound: ("no_encontrado", "El recurso solicitado no existe o no tienes acceso a él."),
    exceptions.MethodNotAllowed: ("metodo_no_permitido", "Método no permitido."),
    exceptions.ParseError: ("solicitud_invalida", "La solicitud tiene un formato inválido."),
    exceptions.UnsupportedMediaType: ("tipo_no_soportado", "Tipo de contenido no soportado."),
    exceptions.Throttled: ("demasiados_intentos", "Demasiados intentos. Espera un momento e inténtalo de nuevo."),
}


def _cuerpo(codigo, mensaje, detalles=None):
    return {"codigo": codigo, "mensaje": mensaje, "detalles": detalles or {}}


def manejador_excepciones(exc, context):
    if isinstance(exc, DjangoValidationError):
        detalles = exc.message_dict if hasattr(exc, "error_dict") else {"no_field_errors": exc.messages}
        exc = exceptions.ValidationError(detail=detalles)
    elif isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    from rest_framework.views import exception_handler  # diferido: evita import circular

    response = exception_handler(exc, context)
    if response is None:
        return None  # error no controlado: 500 y traza en el log

    if isinstance(exc, ErrorNegocio):
        response.data = _cuerpo(exc.codigo, exc.mensaje, exc.detalles)
        return response

    if isinstance(exc, exceptions.ValidationError):
        response.data = _cuerpo("validacion", "Los datos enviados no son válidos.", exc.detail)
        return response

    for clase, (codigo, mensaje) in MENSAJES.items():
        if isinstance(exc, clase):
            detalles = {}
            # Si la vista o el permiso dio un mensaje propio, se respeta.
            texto = str(exc.detail) if isinstance(exc.detail, str) else None
            if texto and texto != str(clase.default_detail):
                mensaje = texto
            if isinstance(exc.detail, str) and getattr(exc.detail, "code", None) not in (None, clase.default_code):
                codigo = exc.detail.code
            if isinstance(exc, exceptions.Throttled) and exc.wait:
                detalles["reintentar_en_segundos"] = int(exc.wait)
                mensaje = MENSAJES[exceptions.Throttled][1]
            response.data = _cuerpo(codigo, mensaje, detalles)
            return response

    response.data = _cuerpo("error", str(exc.detail) if hasattr(exc, "detail") else "Error.")
    return response


class RespuestaError(Response):
    def __init__(self, codigo, mensaje, detalles=None, status=400):
        super().__init__(_cuerpo(codigo, mensaje, detalles), status=status)
