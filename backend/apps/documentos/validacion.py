"""
Validación de archivos subidos.

- El tipo se determina por el CONTENIDO (firma binaria / estructura), no por la
  extensión; además ambos deben coincidir.
- Se rechazan documentos de Office con macros.
- Límite de tamaño configurable.
- Se calcula el SHA-256 en el mismo recorrido.
"""

import hashlib
import os
import re
import unicodedata
import zipfile
from dataclasses import dataclass

from django.conf import settings

from apps.core.errores import ErrorNegocio

MIME = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
ALIAS = {"jpeg": "jpg"}
PREVISUALIZABLES = {"pdf", "png", "jpg"}
_OOXML_CARPETA = {"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}


@dataclass(frozen=True)
class ArchivoValidado:
    nombre_original: str
    extension: str
    tipo_mime: str
    tamano: int
    sha256: str


def limpiar_nombre(nombre):
    """Solo el nombre base, sin rutas ni caracteres de control, máx. 255."""
    nombre = os.path.basename((nombre or "").replace("\\", "/"))
    nombre = "".join(c for c in unicodedata.normalize("NFC", nombre) if unicodedata.category(c)[0] != "C")
    nombre = re.sub(r"\s+", " ", nombre).strip(" .")
    if len(nombre) > 255:
        base, ext = os.path.splitext(nombre)
        nombre = base[: 255 - len(ext)] + ext
    return nombre or "archivo"


def _extension(nombre):
    ext = os.path.splitext(nombre)[1].lower().lstrip(".")
    return ALIAS.get(ext, ext)


def _leer_inicio(archivo, n=2048):
    archivo.seek(0)
    datos = archivo.read(n)
    archivo.seek(0)
    return datos


def _detectar_ooxml(archivo):
    """Devuelve 'docx'/'xlsx'/'pptx', 'macros' o None."""
    try:
        with zipfile.ZipFile(archivo) as zf:
            nombres = zf.namelist()
            if "[Content_Types].xml" not in nombres:
                return None
            info = zf.getinfo("[Content_Types].xml")
            if info.file_size > 1_000_000:
                return None
            tipos = zf.read("[Content_Types].xml")
    except (zipfile.BadZipFile, KeyError, OSError, RuntimeError):
        return None
    finally:
        archivo.seek(0)
    if b"macroEnabled" in tipos or any(n.lower().endswith("vbaproject.bin") for n in nombres):
        return "macros"
    for ext, carpeta in _OOXML_CARPETA.items():
        if any(n.startswith(carpeta) for n in nombres):
            return ext
    return None


def detectar_tipo(archivo):
    inicio = _leer_inicio(archivo)
    if b"%PDF-" in inicio[:1024]:
        return "pdf"
    if inicio.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if inicio.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if inicio.startswith(b"PK\x03\x04"):
        return _detectar_ooxml(archivo)
    return None


def _sha256(archivo):
    h = hashlib.sha256()
    archivo.seek(0)
    for bloque in iter(lambda: archivo.read(1024 * 1024), b""):
        h.update(bloque)
    archivo.seek(0)
    return h.hexdigest()


def validar_archivo(archivo, *, solo_pdf=False):
    """Valida un UploadedFile. Lanza ErrorNegocio con un mensaje claro si no es aceptable."""
    if archivo is None:
        raise ErrorNegocio("Debes adjuntar un archivo.", codigo="archivo_requerido")

    nombre = limpiar_nombre(getattr(archivo, "name", ""))
    extension = _extension(nombre)
    permitidas = {ALIAS.get(e.lower(), e.lower()) for e in settings.DOCUMENTOS_EXTENSIONES_PERMITIDAS}
    permitidas &= set(MIME)
    if extension not in permitidas:
        raise ErrorNegocio(
            f"Formato no permitido. Se aceptan: {', '.join(sorted(permitidas))}.",
            codigo="tipo_no_permitido",
            detalles={"extension": extension, "permitidas": sorted(permitidas)},
        )

    tamano = archivo.size
    maximo = settings.DOCUMENTOS_TAMANO_MAXIMO_MB * 1024 * 1024
    if not tamano:
        raise ErrorNegocio("El archivo está vacío.", codigo="archivo_vacio")
    if tamano > maximo:
        raise ErrorNegocio(
            f"El archivo supera el tamaño máximo de {settings.DOCUMENTOS_TAMANO_MAXIMO_MB} MB.",
            codigo="archivo_demasiado_grande",
            detalles={"tamano": tamano, "maximo": maximo},
        )

    real = detectar_tipo(archivo)
    if real == "macros":
        raise ErrorNegocio("No se aceptan documentos de Office con macros.", codigo="archivo_con_macros")
    if real != extension:
        raise ErrorNegocio(
            f"El contenido del archivo no corresponde a un archivo .{extension} válido.",
            codigo="tipo_no_coincide",
            detalles={"extension": extension, "detectado": real},
        )
    if solo_pdf and extension != "pdf":
        raise ErrorNegocio(
            "Esta categoría requiere firma y las firmas solo se aplican a PDF. Sube el documento en PDF.",
            codigo="requiere_pdf",
        )

    return ArchivoValidado(
        nombre_original=nombre,
        extension=extension,
        tipo_mime=MIME[extension],
        tamano=tamano,
        sha256=_sha256(archivo),
    )


def sha256_de_ruta(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()
