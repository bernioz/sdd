from drf_spectacular.extensions import OpenApiAuthenticationExtension


class AutenticacionSesionEsquema(OpenApiAuthenticationExtension):
    target_class = "apps.core.autenticacion.AutenticacionSesion"
    name = "cookieSesion"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "cookie",
            "name": "sdd_sesion",
            "description": "Cookie de sesión. Las peticiones de escritura deben enviar X-CSRFToken.",
        }
