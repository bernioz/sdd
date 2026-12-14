"""
Certificado del Firmante FEA (HU-04, HU-32, CU-04 A5).

- Se registran sus datos (proveedor, vencimiento y, opcionalmente, número de
  serie). El archivo del certificado no se carga (D-03 pendiente).
- Estado: Activo, Por vencer (dentro de FIRMA_FEA_DIAS_AVISO_CERTIFICADO días)
  o Vencido.
- El certificado pertenece a la designación vigente: si se reasigna el
  Firmante FEA, el certificado anterior deja de contar.
- Aviso a los administradores y al Firmante FEA 30 días antes y al vencer, una
  sola vez cada uno (tarea diaria `tasks.avisar_certificado_fea`).
"""

import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.errores import ErrorNegocio, SinPermiso
from apps.notificaciones import eventos

from .models import CertificadoFEA, EstadoCertificado

SIN_CERTIFICADO = "SIN_CERTIFICADO"


def dias_aviso():
    return getattr(settings, "FIRMA_FEA_DIAS_AVISO_CERTIFICADO", 30)


def certificado_vigente():
    """Certificado vigente del Firmante FEA designado actualmente, o None."""
    return (
        CertificadoFEA.objects.select_related("designacion__usuario")
        .filter(vigente=True, designacion__vigente=True).first()
    )


def estado(certificado, hoy=None):
    hoy = hoy or timezone.localdate()
    if certificado.fecha_vencimiento < hoy:
        return EstadoCertificado.VENCIDO
    if certificado.fecha_vencimiento <= hoy + datetime.timedelta(days=dias_aviso()):
        return EstadoCertificado.POR_VENCER
    return EstadoCertificado.ACTIVO


def dias_restantes(certificado, hoy=None):
    return (certificado.fecha_vencimiento - (hoy or timezone.localdate())).days


def bloqueo_certificado(hoy=None):
    """None si hay un certificado utilizable para firmar con FEA; si no, (código, mensaje)."""
    certificado = certificado_vigente()
    if certificado is None:
        return ("sin_certificado_fea",
                "No hay un certificado FEA activo registrado. Pide a un administrador que lo registre.")
    if estado(certificado, hoy) == EstadoCertificado.VENCIDO:
        return ("certificado_fea_vencido",
                "El certificado del Firmante FEA está vencido. Pide a un administrador que registre el nuevo.")
    return None


@transaction.atomic
def registrar_certificado(ctx, *, proveedor, fecha_vencimiento, numero_serie="", observaciones=""):
    from apps.usuarios.models import DesignacionFirmanteFEA

    if not (ctx.actor and ctx.actor.es_admin):
        raise SinPermiso("Solo un administrador puede registrar el certificado FEA.")
    designacion = DesignacionFirmanteFEA.objects.select_for_update().select_related("usuario").filter(
        vigente=True).first()
    if designacion is None:
        raise ErrorNegocio(
            "Primero designa al Firmante FEA; el certificado se registra a su nombre.", codigo="sin_firmante_fea"
        )
    if fecha_vencimiento < timezone.localdate():
        raise ErrorNegocio("La fecha de vencimiento ya pasó: registra un certificado vigente.",
                           codigo="certificado_vencido")
    proveedor = proveedor.strip()
    if not proveedor:
        raise ErrorNegocio("Indica el proveedor del certificado.", codigo="proveedor_requerido")

    anterior = designacion.certificados.select_for_update().filter(vigente=True).first()
    if anterior:
        anterior.vigente = False
        anterior.fecha_reemplazo = timezone.now()
        anterior.save(update_fields=["vigente", "fecha_reemplazo"])
    nuevo = CertificadoFEA.objects.create(
        designacion=designacion, proveedor=proveedor, fecha_vencimiento=fecha_vencimiento,
        numero_serie=numero_serie.strip(), observaciones=observaciones.strip(), registrado_por=ctx.actor,
    )
    registrar_evento(
        ctx, acciones.CERTIFICADO_FEA_REGISTRADO, designacion.usuario,
        {"certificado_id": nuevo.pk, "proveedor": nuevo.proveedor,
         "fecha_vencimiento": nuevo.fecha_vencimiento.isoformat(), "numero_serie": nuevo.numero_serie,
         "anterior_id": anterior.pk if anterior else None},
    )
    return nuevo


def _destinatarios(certificado):
    from apps.usuarios.models import Rol

    admins = list(get_user_model().objects.filter(rol=Rol.ADMIN, is_active=True))
    return admins + [certificado.designacion.usuario]


def avisar_vencimiento(hoy=None):
    """Tarea diaria: avisa una vez «por vencer» y una vez «vencido» (HU-32)."""
    hoy = hoy or timezone.localdate()
    avisados = 0
    with transaction.atomic():
        certificado = (
            CertificadoFEA.objects.select_for_update().select_related("designacion__usuario")
            .filter(vigente=True, designacion__vigente=True).first()
        )
        if certificado is None:
            return {"avisados": 0}
        actual = estado(certificado, hoy)
        datos = {"proveedor": certificado.proveedor, "fecha_vencimiento": certificado.fecha_vencimiento.isoformat(),
                 "dias": dias_restantes(certificado, hoy)}
        if actual == EstadoCertificado.VENCIDO and certificado.aviso_vencido_enviado is None:
            eventos.notificar(eventos.CERTIFICADO_FEA_VENCIDO, _destinatarios(certificado), datos=datos)
            certificado.aviso_vencido_enviado = timezone.now()
            avisados = 1
        elif actual == EstadoCertificado.POR_VENCER and certificado.aviso_por_vencer_enviado is None:
            eventos.notificar(eventos.CERTIFICADO_FEA_POR_VENCER, _destinatarios(certificado), datos=datos)
            certificado.aviso_por_vencer_enviado = timezone.now()
            avisados = 1
        if avisados:
            certificado.save(update_fields=["aviso_vencido_enviado", "aviso_por_vencer_enviado"])
    return {"avisados": avisados}


def resumen_panel(usuario, hoy=None):
    """Aviso destacado del panel (HU-32): para el Firmante FEA y los administradores; None para el resto."""
    if not (usuario.es_admin or usuario.es_firmante_fea):
        return None
    from apps.usuarios.services import firmante_fea_vigente

    if firmante_fea_vigente() is None:
        return None
    certificado = certificado_vigente()
    if certificado is None:
        return {"estado": SIN_CERTIFICADO, "destacado": True, "proveedor": None, "fecha_vencimiento": None,
                "dias_restantes": None,
                "mensaje": "No hay un certificado FEA registrado: no se pueden firmar documentos con FEA."}
    actual = estado(certificado, hoy)
    dias = dias_restantes(certificado, hoy)
    mensajes = {
        EstadoCertificado.ACTIVO: "El certificado FEA está activo.",
        EstadoCertificado.POR_VENCER: f"El certificado FEA vence en {dias} día{'s' if dias != 1 else ''}: renuévalo a tiempo.",
        EstadoCertificado.VENCIDO: "El certificado FEA está vencido: no se pueden firmar documentos con FEA.",
    }
    return {"estado": actual, "destacado": actual != EstadoCertificado.ACTIVO, "proveedor": certificado.proveedor,
            "fecha_vencimiento": certificado.fecha_vencimiento, "dias_restantes": dias, "mensaje": mensajes[actual]}
