"""
Almacenamiento privado de archivos.

Los archivos viven FUERA de cualquier carpeta servida por el servidor web y no
tienen URL pública: toda descarga pasa por la API, que valida el permiso y la
registra en la auditoría.
"""

import os
import stat

from django.conf import settings
from django.core.files.storage import FileSystemStorage


class AlmacenamientoPrivado(FileSystemStorage):
    def __init__(self):
        super().__init__(base_url=None)

    # Se leen en cada uso para respetar cambios de configuración (p. ej. en pruebas).
    @property
    def base_location(self):
        return str(settings.ALMACENAMIENTO_PRIVADO_DIR)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def url(self, name):
        raise NotImplementedError("Los archivos privados no tienen URL pública; se descargan a través de la API.")

    def proteger(self, name):
        """Deja el archivo en solo lectura (defensa adicional contra sobrescrituras)."""
        os.chmod(self.path(name), stat.S_IREAD | stat.S_IRGRP)

    def eliminar(self, name):
        """Solo para limpiar archivos huérfanos de una operación que se revirtió."""
        ruta = self.path(name)
        if os.path.exists(ruta):
            os.chmod(ruta, stat.S_IREAD | stat.S_IWRITE)
            os.remove(ruta)


_almacenamiento = AlmacenamientoPrivado()


def almacenamiento_privado():
    return _almacenamiento
