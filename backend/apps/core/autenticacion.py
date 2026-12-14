from rest_framework.authentication import SessionAuthentication


class AutenticacionSesion(SessionAuthentication):
    """
    Sesión de Django (cookie HttpOnly) con CSRF obligatorio.

    Se declara un encabezado WWW-Authenticate para que DRF responda 401 (y no
    403) cuando no hay sesión, y el frontend distinga "inicia sesión" de "no
    tienes permiso".
    """

    def authenticate_header(self, request):
        return 'Session realm="api"'
