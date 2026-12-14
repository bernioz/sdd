import hashlib

import pytest

from apps.core.errores import ErrorNegocio
from apps.documentos.validacion import limpiar_nombre, validar_archivo

from .archivos import JPG, PDF, PNG, archivo, docx, pdf, png, xlsx


def _codigo(f, **kw):
    with pytest.raises(ErrorNegocio) as exc:
        validar_archivo(f, **kw)
    return exc.value.codigo


def test_pdf_valido_y_hash():
    v = validar_archivo(pdf("Informe Final.PDF"))
    assert (v.extension, v.tipo_mime, v.tamano) == ("pdf", "application/pdf", len(PDF))
    assert v.sha256 == hashlib.sha256(PDF).hexdigest()
    assert v.nombre_original == "Informe Final.PDF"


@pytest.mark.parametrize("f, ext", [(png(), "png"), (archivo("foto.jpeg", JPG), "jpg"), (docx(), "docx"), (xlsx(), "xlsx")])
def test_formatos_permitidos(f, ext):
    assert validar_archivo(f).extension == ext


def test_extension_no_permitida():
    assert _codigo(archivo("programa.exe", b"MZ\x90\x00")) == "tipo_no_permitido"


@pytest.mark.parametrize(
    "f",
    [
        archivo("factura.pdf", b"MZ\x90\x00 ejecutable disfrazado"),  # ejecutable con extensión .pdf
        archivo("imagen.pdf", PNG),  # PNG con extensión .pdf
        archivo("documento.docx", PDF),  # PDF con extensión .docx
        archivo("planilla.xlsx", docx().read()),  # Word con extensión .xlsx
        archivo("roto.docx", b"PK\x03\x04 no es un zip"),
    ],
)
def test_contenido_debe_coincidir_con_extension(f):
    assert _codigo(f) == "tipo_no_coincide"


def test_rechaza_office_con_macros():
    assert _codigo(docx(macros=True)) == "archivo_con_macros"


def test_archivo_vacio():
    assert _codigo(archivo("vacio.pdf", b"")) == "archivo_vacio"


def test_tamano_maximo(settings):
    settings.DOCUMENTOS_TAMANO_MAXIMO_MB = 1
    assert _codigo(pdf(contenido=PDF + b"0" * (1024 * 1024))) == "archivo_demasiado_grande"


def test_categoria_con_firma_exige_pdf():
    assert _codigo(docx(), solo_pdf=True) == "requiere_pdf"
    assert validar_archivo(pdf(), solo_pdf=True).extension == "pdf"


def test_extensiones_configurables(settings):
    settings.DOCUMENTOS_EXTENSIONES_PERMITIDAS = ["pdf"]
    assert _codigo(png()) == "tipo_no_permitido"


@pytest.mark.parametrize(
    "entrada, salida",
    [("../../etc/passwd.pdf", "passwd.pdf"), ("C:\\Users\\x\\informe.pdf", "informe.pdf"), ("a\x00b\n.pdf", "ab.pdf"), ("", "archivo")],
)
def test_limpiar_nombre(entrada, salida):
    assert limpiar_nombre(entrada) == salida
