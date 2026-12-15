"""
Simula la firma FEA de un PDF para probar el flujo manual (S-152) sin el
certificado real. SOLO DESARROLLO.

    python manage.py simular_firma_fea entrada.pdf [salida.pdf] [--nombre "Ana Pérez"]

Agrega al final del PDF (actualización incremental, como hacen las
herramientas de firma) un campo de firma digital con su diccionario /Sig. NO es
una firma criptográfica: el sistema la reconoce porque solo comprueba que el
PDF traiga una firma incrustada, pero Adobe la mostrará como inválida.
"""

import io
import re
from pathlib import Path

import pikepdf
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.firmas.pdf import firmas_digitales


def _texto_pdf(valor):
    return "(" + valor.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def _incremental(original: bytes, nombre: str) -> bytes:
    """Agrega la firma simulada al final sin tocar los bytes del original."""
    with pikepdf.open(io.BytesIO(original)) as pdf:
        raiz = pdf.Root
        num_raiz, gen_raiz = raiz.objgen
        siguiente = int(pdf.trailer.get("/Size", len(pdf.objects) + 1))
        claves = {k: v for k, v in raiz.items() if k != "/AcroForm"}
        cuerpo_raiz = b" ".join(pikepdf.Name(k).unparse() + b" " + v.unparse() for k, v in claves.items())
    inicio = re.findall(rb"startxref\s+(\d+)", original)
    if not inicio:
        raise CommandError("No se encontró el índice (startxref) del PDF.")
    prev = int(inicio[-1])

    sig, campo = siguiente, siguiente + 1
    fecha = timezone.localtime().strftime("D:%Y%m%d%H%M%S")
    salida = bytearray(original if original.endswith(b"\n") else original + b"\n")
    offsets = {}

    def objeto(num, gen, contenido):
        offsets[num] = (len(salida), gen)
        salida.extend(f"{num} {gen} obj\n".encode() + contenido + b"\nendobj\n")

    objeto(sig, 0, (
        "<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /ETSI.CAdES.detached "
        f"/ByteRange [0 0 0 0] /Contents <{'0' * 64}> /Name {_texto_pdf(nombre)} "
        f"/Reason (Firma simulada para pruebas) /M ({fecha}) >>"
    ).encode("latin-1"))
    objeto(campo, 0, f"<< /FT /Sig /T (FirmaSimulada) /V {sig} 0 R >>".encode())
    objeto(num_raiz, gen_raiz, b"<< " + cuerpo_raiz + f" /AcroForm << /Fields [{campo} 0 R] /SigFlags 3 >> >>".encode())

    xref = len(salida)
    lineas = ["xref"]
    for num in sorted(offsets):
        off, gen = offsets[num]
        lineas += [f"{num} 1", f"{off:010d} {gen:05d} n "]
    salida.extend(("\n".join(lineas) + "\n").encode())
    salida.extend(
        f"trailer\n<< /Size {campo + 1} /Root {num_raiz} {gen_raiz} R /Prev {prev} >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(salida)


def _reescrito(original: bytes, nombre: str) -> bytes:
    """Plan B (PDF con índice comprimido): reescribe el archivo con la firma simulada."""
    with pikepdf.open(io.BytesIO(original)) as pdf:
        sig = pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Sig, Filter=pikepdf.Name("/Adobe.PPKLite"), SubFilter=pikepdf.Name("/ETSI.CAdES.detached"),
            ByteRange=pikepdf.Array([0, 0, 0, 0]), Contents=pikepdf.String(bytes(32)), Name=nombre,
            Reason="Firma simulada para pruebas", M=timezone.localtime().strftime("D:%Y%m%d%H%M%S"),
        ))
        campo = pdf.make_indirect(pikepdf.Dictionary(FT=pikepdf.Name.Sig, T="FirmaSimulada", V=sig))
        pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([campo]), SigFlags=3)
        salida = io.BytesIO()
        pdf.save(salida)
    return salida.getvalue()


class Command(BaseCommand):
    help = "SOLO DESARROLLO: agrega una firma digital simulada a un PDF para probar la FEA manual (S-152)."

    def add_arguments(self, parser):
        parser.add_argument("entrada", help="PDF descargado del sistema (el pendiente de firma).")
        parser.add_argument("salida", nargs="?", help="Dónde guardar el PDF «firmado» (por defecto: <entrada> (firmado FEA simulado).pdf).")
        parser.add_argument("--nombre", default="Firmante FEA (simulado)", help="Nombre que figura en la firma.")

    def handle(self, *args, **opciones):
        if not settings.DEBUG:
            raise CommandError("Este comando es solo para desarrollo (DJANGO_DEBUG=true).")
        entrada = Path(opciones["entrada"])
        if not entrada.is_file():
            raise CommandError(f"No existe el archivo {entrada}.")
        salida = Path(opciones["salida"] or entrada.with_name(f"{entrada.stem} (firmado FEA simulado).pdf"))
        original = entrada.read_bytes()

        modo = "incremental (conserva el original)"
        try:
            resultado = _incremental(original, opciones["nombre"])
            if not firmas_digitales(resultado):
                raise ValueError("sin firma")
        except Exception:  # noqa: BLE001 - p. ej., PDF con índice comprimido: se reescribe
            resultado = _reescrito(original, opciones["nombre"])
            modo = "reescrito (no conserva el original byte a byte)"
        salida.write_bytes(resultado)
        self.stdout.write(self.style.SUCCESS(f"Listo ({modo}): {salida}"))
