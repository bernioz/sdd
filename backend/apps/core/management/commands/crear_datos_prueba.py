"""
Datos de prueba para revisar el sistema a mano (SOLO desarrollo).

Crea un usuario por perfil (Administrador, Firmante FEA, Firmante FES y Usuario)
con claves simples, áreas, carpetas con permisos, categorías (ninguna con
aprobación, S-127) y documentos de ejemplo pendientes de firma. Es idempotente:
si los usuarios ya existen, no vuelve a crear nada.
"""

import datetime
import io

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from apps.carpetas import services as carpetas
from apps.core.contexto import Contexto
from apps.documentos import services as documentos
from apps.firmas import certificados
from apps.flujos import services as flujos
from apps.flujos.models import TipoFirma
from apps.usuarios import services as usuarios
from apps.usuarios.models import Rol, Usuario

# Claves simples a pedido del usuario: SOLO para desarrollo (riesgo R-26).
USUARIOS = [
    {"email": "admin@sdd.cl", "password": "Admin2026", "nombre": "Ana", "apellidos": "Morales",
     "rol": Rol.ADMIN, "area": "Administración"},
    {"email": "fea@sdd.cl", "password": "Fea2026", "nombre": "Felipe", "apellidos": "Araya",
     "rol": Rol.FIRMANTE_FEA, "area": "Legal"},
    {"email": "fes@sdd.cl", "password": "Fes2026", "nombre": "Sofía", "apellidos": "Fuentes",
     "rol": Rol.FIRMANTE_FES, "area": "Finanzas"},
    {"email": "usuario@sdd.cl", "password": "Usuario2026", "nombre": "Pablo", "apellidos": "Soto",
     "rol": Rol.USUARIO, "area": "Operaciones"},
]


def _pdf(nombre, titulo, lineas):
    salida = io.BytesIO()
    c = canvas.Canvas(salida, pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, 760, titulo)
    c.setFont("Helvetica", 11)
    for i, linea in enumerate(lineas):
        c.drawString(72, 720 - i * 18, linea)
    c.showPage()
    c.save()
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type="application/pdf")


class Command(BaseCommand):
    help = "Crea un usuario por perfil y datos de ejemplo (solo para desarrollo)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Este comando es solo para desarrollo (DJANGO_DEBUG=true).")
        if Usuario.objects.filter(email__in=[u["email"] for u in USUARIOS]).exists():
            self.stdout.write(self.style.WARNING("Los usuarios de prueba ya existen; no se creó nada."))
        else:
            with transaction.atomic():
                self._crear()
            self.stdout.write(self.style.SUCCESS("Datos de prueba creados."))
        self.stdout.write("\nUsuarios (todos piden el código de 2FA enviado al correo):")
        for u in USUARIOS:
            self.stdout.write(f"  {Rol(u['rol']).label:<14} {u['email']:<16} / {u['password']}")

    def _crear(self):
        datos_admin = USUARIOS[0]
        admin = Usuario.objects.create_user(
            email=datos_admin["email"], password=datos_admin["password"], nombre=datos_admin["nombre"],
            apellidos=datos_admin["apellidos"], rol=Rol.ADMIN,
        )
        ctx = Contexto(actor=admin, ip="127.0.0.1")

        areas = {}
        for nombre in ("Administración", "Legal", "Finanzas", "Operaciones"):
            areas[nombre] = usuarios.crear_area(ctx, nombre=nombre)
        usuarios.actualizar_usuario(ctx, admin, area=areas[datos_admin["area"]])

        creados = {Rol.ADMIN: admin}
        for datos in USUARIOS[1:]:
            u = usuarios.crear_usuario(
                ctx, email=datos["email"], nombre=datos["nombre"], apellidos=datos["apellidos"],
                password_temporal=datos["password"], rol=datos["rol"], area=areas[datos["area"]],
            )
            Usuario.objects.filter(pk=u.pk).update(debe_cambiar_password=False)
            u.refresh_from_db()
            creados[datos["rol"]] = u
        fea, fes, usuario = creados[Rol.FIRMANTE_FEA], creados[Rol.FIRMANTE_FES], creados[Rol.USUARIO]

        certificados.registrar_certificado(
            ctx, proveedor="Proveedor acreditado (prueba)",
            fecha_vencimiento=timezone.localdate() + datetime.timedelta(days=365), numero_serie="PRUEBA-0001",
        )

        legal = carpetas.crear_carpeta(ctx, nombre="Legal")
        contratos = carpetas.crear_carpeta(ctx, nombre="Contratos", padre=legal)
        finanzas = carpetas.crear_carpeta(ctx, nombre="Finanzas")
        operaciones = carpetas.crear_carpeta(ctx, nombre="Operaciones")
        proveedores = carpetas.crear_carpeta(ctx, nombre="Proveedores", padre=operaciones)
        compartidas = carpetas.crear_carpeta(ctx, nombre="Circulares y reglamentos")
        # S-153: acceso por áreas; los firmantes ven además todo lo público.
        carpetas.configurar_acceso(ctx, legal, areas=[areas["Legal"]], compartida=False)
        carpetas.configurar_acceso(ctx, finanzas, areas=[areas["Finanzas"]], compartida=False)
        carpetas.configurar_acceso(ctx, operaciones, areas=[areas["Operaciones"], areas["Finanzas"]], compartida=False)
        carpetas.configurar_acceso(ctx, compartidas, areas=[], compartida=True)

        def categoria(nombre, tipo_firma, descripcion):
            return flujos.crear_categoria(ctx, nombre=nombre, descripcion=descripcion, requiere_aprobacion=False,
                                          tipo_firma=tipo_firma)[0]

        circular = categoria("Circular", TipoFirma.SIN_FIRMA, "Comunicaciones internas, sin firma.")
        categoria("Procedimiento", TipoFirma.SIN_FIRMA, "Manuales y procedimientos, sin firma.")
        contrato = categoria("Contrato", TipoFirma.FES, "Requiere firma electrónica simple.")
        escritura = categoria("Escritura", TipoFirma.FEA, "Requiere firma electrónica avanzada.")

        hoy = timezone.localdate()
        como_usuario = Contexto(actor=usuario, ip="127.0.0.1")
        como_fea = Contexto(actor=fea, ip="127.0.0.1")
        documentos.subir_documento(
            como_usuario, archivo=_pdf("circular-01.pdf", "Circular 01/2026", ["Horario de atención de verano."]),
            carpeta=operaciones, categoria=circular, titulo="Circular de horario de verano",
            etiquetas=["circular", "horario"], fecha_vencimiento=hoy + datetime.timedelta(days=20),
        )
        documentos.subir_documento(
            como_usuario,
            archivo=_pdf("contrato-mantencion.pdf", "Contrato de mantención", ["Servicio de mantención anual."]),
            carpeta=proveedores, categoria=contrato, titulo="Contrato de mantención de ascensores",
            etiquetas=["mantención"], fecha_vencimiento=hoy + datetime.timedelta(days=365), firmante=fes,
        )
        documentos.subir_documento(
            como_fea,
            archivo=_pdf("contrato-arriendo.pdf", "Contrato de arriendo", ["Entre las partes...", "Cláusula 1."]),
            carpeta=contratos, categoria=contrato, titulo="Contrato de arriendo bodega", etiquetas=["arriendo"],
            fecha_vencimiento=hoy + datetime.timedelta(days=180), firmante=fes,
        )
        documentos.subir_documento(
            como_usuario,
            archivo=_pdf("orden-compra.pdf", "Orden de compra 2026-118", ["Compra de insumos de oficina."]),
            carpeta=operaciones, categoria=contrato, titulo="Orden de compra 2026-118", etiquetas=["compras"],
            firmante=fea,
        )
        documentos.subir_documento(
            como_usuario,
            archivo=_pdf("escritura-terreno.pdf", "Escritura de compraventa", ["Escritura pública de terreno."]),
            carpeta=operaciones, categoria=escritura, titulo="Escritura de compraventa de terreno",
            etiquetas=["escritura"],
        )
