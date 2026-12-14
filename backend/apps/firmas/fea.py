"""
Firma electrónica avanzada (FEA): punto de entrada (HU-29 a HU-31, CU-04).

El método de firma con FEA está por definir con el cliente (D-03): manual
asistido (descargar, firmar fuera del sistema, subir y validar con pyHanko) o
integración por API con el proveedor del certificado. Mientras tanto, el botón
«Firmar con FEA» valida las precondiciones de CU-04 y responde que la firma con
FEA aún no está disponible. Ver docs/fea.md.
"""

from django.conf import settings

from apps.core.errores import Conflicto, ErrorNegocio
from apps.flujos.models import TipoFirma

from . import certificados
from .reglas import exigir_puede_firmar

METODOS_IMPLEMENTADOS = ()  # «manual» y «api» se agregarán cuando se definan (FIRMA_FEA_METODO)

MENSAJE_NO_DISPONIBLE = (
    "La firma con FEA aún no está disponible: el método de firma (manual asistido o integración con el "
    "proveedor del certificado) está por definir."
)


def metodo():
    return (getattr(settings, "FIRMA_FEA_METODO", "") or "").strip().lower()


def bloqueo_metodo():
    if metodo() not in METODOS_IMPLEMENTADOS:
        return ("fea_no_disponible", MENSAJE_NO_DISPONIBLE)
    return None


def bloqueo_fea():
    """Precondiciones propias de la FEA (además de bloqueo_para_firmar): certificado y método."""
    return certificados.bloqueo_certificado() or bloqueo_metodo()


def iniciar_firma_fea(ctx, documento):
    """«Firmar con FEA» (CU-04 paso 1). Valida todo en el servidor; aún no firma."""
    exigir_puede_firmar(ctx.actor, documento)  # Por firmar, Firmante FEA asignado, no autor, con permiso
    if documento.version_actual.tipo_firma != TipoFirma.FEA:
        raise Conflicto("Este documento se firma con FES: usa «Firmar con FES».", codigo="requiere_fes")
    bloqueo = certificados.bloqueo_certificado()
    if bloqueo:  # CU-04 A5
        raise Conflicto(bloqueo[1], codigo=bloqueo[0])
    bloqueo = bloqueo_metodo()
    if bloqueo:
        error = ErrorNegocio(bloqueo[1], codigo=bloqueo[0])
        error.status_code = 503
        raise error
    raise NotImplementedError  # pragma: no cover - ningún método implementado todavía
