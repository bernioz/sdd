"""
Textos de las notificaciones (en el sistema y por correo).

Si el documento es RESTRINGIDO, el texto es neutro: no lleva el título ni el
nombre del archivo, ni datos que permitan identificarlo (comentarios, motivo).
"""

from datetime import date

from django.conf import settings

from apps.documentos.constantes import Visibilidad

# tipo -> (texto con título, texto neutro)
TEXTOS = {
    "documento_por_aprobar": ("Tienes «{titulo}» por aprobar", "Tienes un documento por aprobar"),
    "documento_por_firmar": ("Tienes «{titulo}» por firmar", "Tienes un documento por firmar"),
    "decision_aprobacion": ("Hay una decisión sobre «{titulo}»", "Hay una decisión sobre uno de tus documentos"),
    "solicitud_cambio_flujo": (
        "Te derivaron «{titulo}» con un cambio de flujo: acéptalo o recházalo", "Te derivaron un documento con un cambio de flujo"
    ),
    "documento_firmado": ("«{titulo}» fue firmado", "Uno de tus documentos fue firmado"),
    "firma_previa": ("Firmaron «{titulo}»: sigue su camino al firmante final", "Firmaron uno de tus documentos"),
    "solicitud_cambio_flujo_resuelta": (
        "Tu solicitud de cambio de flujo para «{titulo}» fue resuelta", "Tu solicitud de cambio de flujo fue resuelta"
    ),
    "documento_por_vencer": ("«{titulo}» vence pronto", "Tienes un documento por vencer"),
    "documento_vencido": ("«{titulo}» venció y requiere una nueva revisión", "Uno de tus documentos venció"),
}
TEXTOS["auditoria_alterada"] = (
    "La verificación nocturna detectó alteraciones en el registro de auditoría",
    "La verificación nocturna detectó alteraciones en el registro de auditoría",
)
TEXTOS["certificado_fea_por_vencer"] = ("El certificado del Firmante FEA vence pronto",) * 2
TEXTOS["certificado_fea_vencido"] = ("El certificado del Firmante FEA venció",) * 2
GENERICO = ("Tienes una notificación", "Tienes una notificación")

# Datos que pueden revelar el contenido y no se incluyen en avisos neutros.
DATOS_SENSIBLES = {"comentario", "motivo", "titulo", "nombre_original"}

DECISIONES = {"APROBADO": "Aprobado", "RECHAZADO": "Rechazado", "CAMBIOS_SOLICITADOS": "Cambios solicitados"}
ESTADOS_SOLICITUD = {"ACEPTADA": "aceptada", "RECHAZADA": "rechazada"}


def es_restringido(documento):
    return documento is not None and documento.visibilidad == Visibilidad.RESTRINGIDO


def neutro(tipo):
    return TEXTOS.get(tipo, GENERICO)[1]


def construir(tipo, documento=None, datos=None):
    """Devuelve {"asunto", "documento_id", "datos", "restringida"} listo para guardar y enviar."""
    con_titulo, texto_neutro = TEXTOS.get(tipo, GENERICO)
    datos = dict(datos or {})
    if documento is None:
        return {"asunto": texto_neutro, "documento_id": None, "datos": datos, "restringida": False}
    if es_restringido(documento):
        datos = {k: v for k, v in datos.items() if k not in DATOS_SENSIBLES}
        return {"asunto": texto_neutro, "documento_id": documento.pk, "datos": datos, "restringida": True}
    asunto = con_titulo.format(titulo=documento.titulo)
    if len(asunto) > 200:
        asunto = con_titulo.format(titulo=documento.titulo[: 200 - len(con_titulo)] + "…")
    return {"asunto": asunto, "documento_id": documento.pk, "datos": datos, "restringida": False}


def _fecha(valor):
    try:
        return date.fromisoformat(valor).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return valor


def detalle(tipo, datos):
    """Líneas adicionales del cuerpo (ya sin datos sensibles si el documento es restringido)."""
    lineas = []
    if tipo == "decision_aprobacion" and datos.get("decision"):
        lineas.append(f"Decisión: {DECISIONES.get(datos['decision'], datos['decision'])}.")
        if datos.get("comentario"):
            lineas.append(f"Comentario: {datos['comentario']}")
    if tipo == "solicitud_cambio_flujo_resuelta" and datos.get("estado"):
        lineas.append(f"La solicitud fue {ESTADOS_SOLICITUD.get(datos['estado'], datos['estado'])}.")
    if tipo == "firma_previa" and datos.get("firmante"):
        faltan = datos.get("faltan") or 0
        lineas.append(f"Firmó {datos['firmante']}.")
        lineas.append(
            f"Faltan {faltan} firma(s) antes del firmante final." if faltan
            else "Ya firmaron todos: ahora lo revisa y firma el firmante final."
        )
    if tipo == "documento_por_vencer" and datos.get("fecha_vencimiento"):
        lineas.append(f"Vence el {_fecha(datos['fecha_vencimiento'])}.")
    if tipo == "documento_vencido" and datos.get("fecha_vencimiento"):
        lineas.append(
            f"Venció el {_fecha(datos['fecha_vencimiento'])}. Para renovarlo, sube una nueva versión."
        )
    if tipo.startswith("certificado_fea_") and datos.get("fecha_vencimiento"):
        verbo = "Venció" if tipo == "certificado_fea_vencido" else "Vence"
        lineas.append(f"{verbo} el {_fecha(datos['fecha_vencimiento'])} (proveedor: {datos.get('proveedor', '')}).")
        lineas.append("Mientras no se registre un certificado vigente, no se pueden firmar documentos con FEA.")
    return lineas


def enlace(notificacion):
    base = getattr(settings, "FRONTEND_URL", "http://localhost:5173").rstrip("/")
    if notificacion.documento_id:
        return f"{base}/documentos/{notificacion.documento_id}"
    return f"{base}/notificaciones"


def cuerpo_correo(notificacion):
    usuario = notificacion.usuario
    partes = [f"Hola {usuario.nombre}:", "", f"{notificacion.asunto}."]
    extra = detalle(notificacion.tipo, notificacion.datos or {})
    if extra:
        partes += [""] + extra
    partes += [
        "",
        f"Ingresa al sistema para verlo: {enlace(notificacion)}",
        "",
        "Este es un mensaje automático del sistema de gestión documental; no respondas a este correo.",
    ]
    return "\n".join(partes)
