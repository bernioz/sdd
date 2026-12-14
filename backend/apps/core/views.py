from django.http import JsonResponse


def fallo_csrf(request, reason=""):
    """Respuesta JSON (en español) cuando falla la protección CSRF."""
    return JsonResponse(
        {
            "codigo": "csrf_invalido",
            "mensaje": "La solicitud no incluye un token CSRF válido. Recarga la página e inténtalo de nuevo.",
            "detalles": {},
        },
        status=403,
    )
