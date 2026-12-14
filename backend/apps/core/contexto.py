"""Contexto de quién ejecuta una operación (para auditoría y evidencia)."""

import ipaddress
from dataclasses import dataclass

from django.conf import settings


def obtener_ip(request):
    """
    IP del cliente. Solo se confía en X-Forwarded-For si hay proxies inversos
    de confianza configurados (NUM_PROXIES_CONFIABLES); en ese caso se toma la
    dirección agregada por el proxy más externo de confianza, que no puede ser
    falsificada por el cliente.
    """
    remota = request.META.get("REMOTE_ADDR")
    n = settings.NUM_PROXIES_CONFIABLES
    if n > 0:
        cadena = [ip.strip() for ip in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if ip.strip()]
        if len(cadena) >= n:
            remota = cadena[-n]
    try:
        return str(ipaddress.ip_address(remota)) if remota else None
    except ValueError:
        return None


@dataclass(frozen=True)
class Contexto:
    actor: object | None  # Usuario o None (= Sistema)
    ip: str | None = None
    user_agent: str = ""

    @classmethod
    def desde_request(cls, request):
        usuario = request.user if getattr(request.user, "is_authenticated", False) else None
        return cls(
            actor=usuario,
            ip=obtener_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", "")[:300],
        )

    @classmethod
    def sistema(cls):
        return cls(actor=None)
