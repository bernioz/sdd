"""
Resumen de la portada de Administración (supuesto S-154): cifras por sección y
alertas de lo que requiere atención. Solo lectura: no registra auditoría.
"""

import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import Count, Q
from django.utils import timezone

CLAVE_ULTIMA_VERIFICACION = "auditoria:ultima_verificacion"

CRITICA = "critica"
AVISO = "aviso"


def dias_estancado():
    return getattr(settings, "ADMIN_DIAS_DOCUMENTO_ESTANCADO", 7)


def dias_critico_certificado():
    return getattr(settings, "FIRMA_FEA_DIAS_CRITICO_CERTIFICADO", 7)


def recordar_verificacion(resultado):
    """La guardan la tarea nocturna y la verificación manual, para mostrarla en el resumen."""
    cache.set(
        CLAVE_ULTIMA_VERIFICACION,
        {"integra": resultado["integra"], "fecha": timezone.now().isoformat()},
        None,
    )


def _plural(n, singular, plural):
    return f"{n} {singular if n == 1 else plural}"


def _usuarios():
    Usuario = get_user_model()
    activos = Usuario.objects.filter(is_active=True)
    sin_area = activos.exclude(rol="ADMIN").filter(Q(area__isnull=True) | Q(area__activa=False))
    return {
        "activos": activos.count(),
        "inactivos": Usuario.objects.filter(is_active=False).count(),
        "sin_area": sin_area.count(),
    }


def _areas():
    from apps.usuarios.models import Area

    activas = Area.objects.filter(activa=True).annotate(
        integrantes=Count("usuarios", filter=Q(usuarios__is_active=True))
    )
    return {"activas": activas.count(), "sin_integrantes": activas.filter(integrantes=0).count()}


def _carpetas():
    from apps.carpetas.models import Carpeta

    filas = list(Carpeta.objects.values_list("id", "ruta", "compartida"))
    con_areas = set(Carpeta.areas.through.objects.values_list("carpeta_id", flat=True))
    compartidas = {cid for cid, _, comp in filas if comp}
    sin_acceso = 0
    for _cid, ruta, _ in filas:
        ids = [int(x) for x in ruta.strip("/").split("/") if x]
        if not any(i in con_areas or i in compartidas for i in ids):
            sin_acceso += 1
    return {
        "total": len(filas),
        "compartidas": len(compartidas),
        "sin_acceso": sin_acceso,
    }


def _categorias():
    from apps.flujos.models import Categoria

    activas = Categoria.objects.filter(activa=True)
    return {"activas": activas.count(), "sin_regla": activas.filter(requiere_aprobacion__isnull=True).count()}


def _firmante_fea(hoy):
    from apps.firmas import certificados
    from apps.usuarios.models import DesignacionFirmanteFEA

    designacion = DesignacionFirmanteFEA.objects.select_related("usuario").filter(vigente=True).first()
    if designacion is None:
        return None
    certificado = certificados.certificado_vigente()
    datos_cert = None
    if certificado is not None:
        datos_cert = {
            "fecha_vencimiento": certificado.fecha_vencimiento,
            "dias_restantes": certificados.dias_restantes(certificado, hoy),
            "estado": certificados.estado(certificado, hoy),
        }
    return {
        "usuario": {"id": designacion.usuario_id, "nombre_completo": designacion.usuario.nombre_completo},
        "certificado": datos_cert,
    }


def _documentos(ahora):
    from apps.documentos.constantes import Estado
    from apps.documentos.models import Documento

    limite = ahora - datetime.timedelta(days=dias_estancado())
    qs = (
        Documento.objects.filter(
            en_papelera=False,
            estado__in=[Estado.EN_REVISION, Estado.APROBADO, Estado.POR_FIRMAR],
            fecha_estado__lt=limite,
        )
        .select_related("version_actual__firmante", "version_actual__aprobador")
        .order_by("fecha_estado")
    )
    lista = []
    for doc in qs[:10]:
        version = doc.version_actual
        responsable = None
        if version is not None:
            persona = version.aprobador if doc.estado == Estado.EN_REVISION else version.firmante
            responsable = persona.nombre_completo if persona else None
        lista.append({
            "id": doc.pk,
            "titulo": doc.titulo,
            "estado": doc.estado,
            "estado_etiqueta": Estado(doc.estado).label,
            "dias": (ahora - doc.fecha_estado).days,
            "responsable": responsable,
        })
    return {"dias_estancado": dias_estancado(), "estancados": qs.count(), "lista_estancados": lista}


def _registro(ahora):
    from apps.auditoria import acciones
    from apps.auditoria.models import EventoAuditoria

    inicio_dia = timezone.localtime(ahora).replace(hour=0, minute=0, second=0, microsecond=0)
    ultimo = EventoAuditoria.objects.order_by("-secuencia").values("fecha").first()
    verificacion = cache.get(CLAVE_ULTIMA_VERIFICACION)
    if verificacion is None:
        evento = (
            EventoAuditoria.objects.filter(accion=acciones.AUDITORIA_VERIFICADA)
            .order_by("-secuencia").values("fecha", "datos").first()
        )
        if evento:
            verificacion = {"integra": bool(evento["datos"].get("integra")), "fecha": evento["fecha"].isoformat()}
    return {
        "eventos_hoy": EventoAuditoria.objects.filter(fecha__gte=inicio_dia).count(),
        "ultimo_evento": ultimo["fecha"] if ultimo else None,
        "integra": verificacion["integra"] if verificacion else None,
        "fecha_verificacion": verificacion["fecha"] if verificacion else None,
    }


def _alertas(r):
    alertas = []

    def agregar(codigo, nivel, mensaje, seccion):
        alertas.append({"codigo": codigo, "nivel": nivel, "mensaje": mensaje, "seccion": seccion})

    if r["registro"]["integra"] is False:
        agregar("registro_alterado", CRITICA,
                "La última verificación detectó que el registro de actividad fue alterado.", "registro")

    fea = r["firmante_fea"]
    if fea is None:
        agregar("sin_firmante_fea", AVISO,
                "No hay un Firmante FEA designado: no se pueden subir documentos que exigen FEA.", "firma-fea")
    elif fea["certificado"] is None:
        agregar("sin_certificado_fea", AVISO, "El Firmante FEA no tiene un certificado registrado.", "firma-fea")
    else:
        cert = fea["certificado"]
        dias = cert["dias_restantes"]
        vence = cert["fecha_vencimiento"].strftime("%d/%m/%Y")
        if dias < 0:
            agregar("certificado_vencido", CRITICA, f"El certificado FEA venció el {vence}.", "firma-fea")
        elif cert["estado"] == "POR_VENCER":
            nivel = CRITICA if dias <= dias_critico_certificado() else AVISO
            texto = "hoy" if dias == 0 else f"en {_plural(dias, 'día', 'días')}"
            agregar("certificado_por_vencer", nivel, f"El certificado FEA vence {texto} ({vence}).", "firma-fea")

    n = r["documentos"]["estancados"]
    if n:
        agregar("documentos_estancados", AVISO,
                f"{_plural(n, 'documento lleva', 'documentos llevan')} más de "
                f"{r['documentos']['dias_estancado']} días esperando revisión o firma.", "documentos")
    n = r["carpetas"]["sin_acceso"]
    if n:
        agregar("carpetas_sin_acceso", AVISO,
                f"{_plural(n, 'carpeta no tiene', 'carpetas no tienen')} ningún área con acceso "
                "(solo la ven los administradores y los firmantes).", "carpetas")
    n = r["usuarios"]["sin_area"]
    if n:
        agregar("usuarios_sin_area", AVISO,
                f"{_plural(n, 'usuario no tiene', 'usuarios no tienen')} área: no ven ninguna carpeta.", "usuarios")
    n = r["categorias"]["sin_regla"]
    if n:
        agregar("categorias_sin_regla", AVISO,
                f"{_plural(n, 'categoría no tiene', 'categorías no tienen')} regla de firma propia "
                "(usan la de la carpeta).", "categorias")
    alertas.sort(key=lambda a: a["nivel"] != CRITICA)
    return alertas


def resumen_administracion():
    ahora = timezone.now()
    r = {
        "usuarios": _usuarios(),
        "areas": _areas(),
        "carpetas": _carpetas(),
        "categorias": _categorias(),
        "firmante_fea": _firmante_fea(timezone.localdate()),
        "documentos": _documentos(ahora),
        "registro": _registro(ahora),
    }
    r["alertas"] = _alertas(r)
    return r
