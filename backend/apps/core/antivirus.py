"""
Punto de extensión para antivirus.

Configura ANTIVIRUS_BACKEND con la ruta de una clase que implemente
`escanear(archivo) -> ResultadoEscaneo`. El archivo es un UploadedFile de Django
(posicionado al inicio; el escáner debe dejarlo igual). Por ejemplo, un backend
de ClamAV (clamd por socket) se agrega sin tocar los servicios.
"""

import logging
from dataclasses import dataclass

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResultadoEscaneo:
    limpio: bool
    detalle: str = ""


class SinAntivirus:
    """No escanea. Solo para desarrollo: en producción configura un antivirus real."""

    _avisado = False

    def escanear(self, archivo):
        if not SinAntivirus._avisado:
            logger.warning("No hay antivirus configurado (ANTIVIRUS_BACKEND); los archivos no se escanean.")
            SinAntivirus._avisado = True
        return ResultadoEscaneo(limpio=True, detalle="sin antivirus configurado")


def obtener_antivirus():
    return import_string(settings.ANTIVIRUS_BACKEND)()
