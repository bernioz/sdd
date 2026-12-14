from rest_framework import permissions

from .errores import SinPermiso


class EstaAutenticado(permissions.IsAuthenticated):
    message = "Debes iniciar sesión."


class AccesoCompleto(permissions.BasePermission):
    """
    Permiso por defecto de toda la API:
    - sesión iniciada;
    - si el usuario debe cambiar su contraseña temporal, primero debe hacerlo;
    - la sesión debe estar verificada con el código enviado al correo (2FA
      obligatorio para todos los perfiles).
    """

    def has_permission(self, request, view):
        usuario = request.user
        if not (usuario and usuario.is_authenticated):
            return False
        if usuario.debe_cambiar_password:
            raise SinPermiso(
                "Debes cambiar tu contraseña temporal antes de continuar.",
                codigo="debe_cambiar_password",
            )
        if usuario.requiere_2fa and not usuario.is_verified():
            raise SinPermiso("Debes verificar el código enviado a tu correo para continuar.", codigo="mfa_requerido")
        return True


class EsAdministrador(AccesoCompleto):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if not request.user.es_admin:
            raise SinPermiso("Esta acción es exclusiva de administradores.", codigo="requiere_administrador")
        return True
