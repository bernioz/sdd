"""Archivos de prueba mínimos pero con firmas binarias reales."""

import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile

PDF = b"%PDF-1.4\n1 0 obj<< /Type /Catalog >>endobj\ntrailer<< /Root 1 0 R >>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def pdf(nombre="documento.pdf", contenido=PDF):
    return SimpleUploadedFile(nombre, contenido, content_type="application/pdf")


def png(nombre="imagen.png"):
    return SimpleUploadedFile(nombre, PNG, content_type="image/png")


def ooxml_bytes(carpeta="word/", macros=False):
    buffer = io.BytesIO()
    tipo = "application/vnd.ms-word.document.macroEnabled.main+xml" if macros else "application/vnd.openxmlformats"
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("[Content_Types].xml", f'<Types><Override ContentType="{tipo}"/></Types>')
        zf.writestr(f"{carpeta}document.xml", "<xml/>")
        if macros:
            zf.writestr(f"{carpeta}vbaProject.bin", b"\x00")
    return buffer.getvalue()


def docx(nombre="documento.docx", macros=False):
    return SimpleUploadedFile(nombre, ooxml_bytes("word/", macros), content_type="application/octet-stream")


def xlsx(nombre="planilla.xlsx"):
    return SimpleUploadedFile(nombre, ooxml_bytes("xl/"), content_type="application/octet-stream")


def archivo(nombre, contenido):
    return SimpleUploadedFile(nombre, contenido, content_type="application/octet-stream")


def pdf_real(nombre="contrato.pdf", paginas=2):
    """PDF válido con páginas (para sellar en las pruebas de firma)."""
    from reportlab.pdfgen import canvas

    salida = io.BytesIO()
    c = canvas.Canvas(salida)
    for n in range(1, paginas + 1):
        c.drawString(72, 720, f"Contrato de prueba - página {n}")
        c.showPage()
    c.save()
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type="application/pdf")
