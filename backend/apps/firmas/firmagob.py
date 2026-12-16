"""
Cliente de FirmaGob, la firma electrónica avanzada del Estado (S-161).

API: `POST {FIRMAGOB_URL}` (…/firma/v2/files/tickets) con
`{"api_token_key", "token", "files": [...]}`. `token` es un JWT HS256 firmado
con el `secret` de la aplicación registrada, con `entity` (nombre exacto de la
institución en FirmaGob), `run` (RUN del firmante sin dígito verificador),
`expiration` (hora de Chile, `YYYY-MM-DDTHH:MM:SS`) y `purpose`:
- "Propósito General": firma atendida, exige el OTP del firmante en la cabecera `OTP`;
- "Desatendido": sin OTP (requiere una habilitación especial de la aplicación).

Ambiente de pruebas: https://api.firma.cert.digital.gob.cl/… (las firmas no
son válidas). Los datos genéricos de prueba del manual (api_token_key
«sandbox», su secret, la entidad de prueba y los RUN 11111111 / 22222222) van
en `.env`, nunca en el código. Fuente de los nombres de campos: el manual de
integración de Gobierno Digital (wikiguias.digital.gob.cl) a través de un
cliente open source; confirmar contra el manual oficial antes de producción.
"""

import base64
import hashlib
import hmac
import io
import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from apps.core.errores import ErrorNegocio

logger = logging.getLogger(__name__)

URL_PRUEBAS = "https://api.firma.cert.digital.gob.cl/firma/v2/files/tickets"
URL_PRODUCCION = "https://api.firma.digital.gob.cl/firma/v2/files/tickets"
PROPOSITO_ATENDIDO = "Propósito General"
PROPOSITO_DESATENDIDO = "Desatendido"
MAX_BYTES_SOLICITUD = 5 * 1024 * 1024
# Margen para el JSON, el token y la firma visible (layout con imagen PNG) que van junto al PDF.
MARGEN_SOLICITUD = 96 * 1024


def cabe_en_solicitud(contenido):
    """S-163: el PDF, codificado en base64 (+33 %), cabe en una solicitud de FirmaGob."""
    return -(-len(contenido) // 3) * 4 + MARGEN_SOLICITUD <= MAX_BYTES_SOLICITUD
CHILE = ZoneInfo("America/Santiago")
_OTP = re.compile(r"^\d{6,8}$")

# Mensajes que devuelve FirmaGob según el código HTTP (se muestran en español claro).
MENSAJES_HTTP = {
    400: ("firmagob_token_vencido", "FirmaGob rechazó la solicitud (token vencido o datos inválidos). Inténtalo de nuevo."),
    401: ("firmagob_credenciales", "FirmaGob rechazó las credenciales de la aplicación. Avisa al administrador."),
    404: ("firmagob_sin_certificado", "Tu certificado de FirmaGob no es válido, expiró o no existe. Revísalo en FirmaGob."),
    412: ("firmagob_otp_invalido", "El código OTP no es válido. Escribe el código que muestra tu app de FirmaGob."),
    429: ("firmagob_demasiados_intentos", "Superaste el máximo de intentos de OTP en FirmaGob. Espera un momento e inténtalo de nuevo."),
}


@dataclass(frozen=True)
class Configuracion:
    url: str
    api_token_key: str
    secret: str
    entidad: str
    proposito: str
    run_prueba: str
    timeout: int

    @property
    def atendida(self):
        return self.proposito != PROPOSITO_DESATENDIDO

    @property
    def es_pruebas(self):
        return ".cert." in self.url


def configuracion():
    return Configuracion(
        url=settings.FIRMAGOB_URL, api_token_key=settings.FIRMAGOB_API_TOKEN_KEY, secret=settings.FIRMAGOB_SECRET,
        entidad=settings.FIRMAGOB_ENTIDAD, proposito=settings.FIRMAGOB_PROPOSITO,
        run_prueba=settings.FIRMAGOB_RUN_PRUEBA, timeout=settings.FIRMAGOB_TIMEOUT_SEG,
    )


def activo():
    """FirmaGob está configurado (si no, la FEA sigue siendo manual)."""
    c = configuracion()
    return bool(settings.FIRMAGOB_ACTIVO and c.url and c.api_token_key and c.secret and c.entidad)


@dataclass
class Resultado:
    contenido: bytes
    estado_documento: str
    checksum_original: str
    checksum_firmado: str
    id_solicitud: str
    metadata: dict


class ErrorFirmaGob(ErrorNegocio):
    pass


# ---------------------------------------------------------------- token --
def _b64url(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def fecha_chile(momento: datetime) -> str:
    return momento.astimezone(CHILE).strftime("%Y-%m-%dT%H:%M:%S")


def run_sin_dv(rut: str) -> str:
    """«12.345.678-9» → «12345678» (FirmaGob pide el RUN sin dígito verificador)."""
    limpio = re.sub(r"[^0-9kK]", "", rut or "")
    return limpio[:-1] if len(limpio) > 1 else ""


def construir_token(c: Configuracion, run: str, *, minutos=5, ahora=None) -> str:
    """JWT HS256 con el orden de campos del manual: entity, run, expiration, purpose."""
    vence = (ahora or timezone.now()) + timedelta(minutes=minutos)
    cabecera = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    cuerpo = _b64url(json.dumps(
        {"entity": c.entidad, "run": run, "expiration": fecha_chile(vence), "purpose": c.proposito},
        separators=(",", ":"), ensure_ascii=False,
    ).encode())
    firma = hmac.new(c.secret.encode(), f"{cabecera}.{cuerpo}".encode(), hashlib.sha256).digest()
    return f"{cabecera}.{cuerpo}.{_b64url(firma)}"


# ------------------------------------------------------- firma visible --
def imagen_firma(nombre: str, cargo: str) -> str:
    """PNG (base64) que FirmaGob dibuja en el recuadro de la firma visible."""
    from PIL import Image, ImageDraw, ImageFont

    ancho, alto = 820, 270
    img = Image.new("RGB", (ancho, alto), "white")
    d = ImageDraw.Draw(img)
    try:
        grande = ImageFont.truetype("arialbd.ttf", 34)
        normal = ImageFont.truetype("arial.ttf", 28)
    except OSError:  # sin fuentes TrueType: la por defecto
        grande = normal = ImageFont.load_default()
    d.rectangle([2, 2, ancho - 3, alto - 3], outline="#0b6e86", width=4)
    d.text((24, 22), "Firma Electrónica Avanzada", fill="#0b6e86", font=grande)
    d.text((24, 92), (nombre or "")[:48], fill="black", font=grande)
    d.text((24, 148), (cargo or "")[:56], fill="#333333", font=normal)
    d.text((24, 206), "FirmaGob · Gobierno de Chile", fill="#555555", font=normal)
    salida = io.BytesIO()
    img.save(salida, format="PNG", optimize=True)
    return base64.b64encode(salida.getvalue()).decode()


def layout_xml(zona: dict, imagen_b64: str) -> str:
    """Firma visible (Anexo B del manual: AgileSignerConfig); coordenadas en puntos PDF, página desde 1."""
    llx, lly = int(round(zona["x"])), int(round(zona["y"]))
    urx, ury = int(round(zona["x"] + zona["ancho"])), int(round(zona["y"] + zona["alto"]))
    pagina = int(zona.get("pagina", 0)) + 1
    return (
        '<AgileSignerConfig><Application id="THIS-CONFIG"><pdfPassword/><Signature>'
        '<Visible active="true" layer2="false" label="true" pos="1">'
        f"<llx>{llx}</llx><lly>{lly}</lly><urx>{urx}</urx><ury>{ury}</ury>"
        f"<page>{pagina}</page><image>BASE64</image><BASE64VALUE>{imagen_b64}</BASE64VALUE>"
        "</Visible></Signature></Application></AgileSignerConfig>"
    )


# ---------------------------------------------------------------- firma --
def firmar_pdf(contenido: bytes, *, run: str, otp: str | None = None, descripcion="Documento", layout=None,
               c: Configuracion | None = None, enviar=None) -> Resultado:
    """
    Envía el PDF a FirmaGob y devuelve el PDF firmado. `enviar(url, cuerpo, cabeceras, timeout)`
    permite simular la red en las pruebas. Lanza ErrorFirmaGob con un mensaje para el usuario.
    """
    c = c or configuracion()
    if c.atendida and not _OTP.match(otp or ""):
        raise ErrorFirmaGob("Escribe el código OTP de 6 dígitos de tu app de FirmaGob.", codigo="firmagob_otp_requerido")
    if not run:
        raise ErrorFirmaGob(
            "Tu perfil no tiene RUT: FirmaGob lo necesita para firmar. Pide al administrador que lo registre.",
            codigo="firmagob_sin_rut",
        )
    checksum = hashlib.sha256(contenido).hexdigest()
    archivo = {"content-type": "application/pdf", "content": base64.b64encode(contenido).decode(),
               "description": descripcion[:120], "checksum": checksum}
    if layout:
        archivo["layout"] = layout
    cuerpo = json.dumps({"api_token_key": c.api_token_key, "token": construir_token(c, run), "files": [archivo]},
                        ensure_ascii=False).encode()
    if len(cuerpo) > MAX_BYTES_SOLICITUD:
        raise ErrorFirmaGob("El PDF es demasiado grande para FirmaGob (máximo 5 MB por solicitud).",
                            codigo="firmagob_muy_grande")
    cabeceras = {"Content-Type": "application/json", "Accept": "application/json"}
    if c.atendida:
        cabeceras["OTP"] = otp
    estado, texto = (enviar or _enviar)(c.url, cuerpo, cabeceras, c.timeout)
    return _leer_respuesta(estado, texto, checksum)


def _enviar(url, cuerpo, cabeceras, timeout):
    peticion = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method="POST")
    try:
        with urllib.request.urlopen(peticion, timeout=timeout) as r:  # noqa: S310 - URL fija de configuración
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("FirmaGob no respondió: %s", exc)
        raise ErrorFirmaGob("FirmaGob no responde en este momento. No se firmó nada; inténtalo más tarde.",
                            codigo="firmagob_no_disponible", status_code=503) from exc


def _leer_respuesta(estado, texto, checksum_enviado) -> Resultado:
    try:
        datos = json.loads(texto) if texto else {}
    except ValueError:
        datos = {}
    if not 200 <= estado < 300:
        codigo, mensaje = MENSAJES_HTTP.get(estado, ("firmagob_error", "FirmaGob no pudo firmar el documento."))
        detalle = datos.get("error") if isinstance(datos, dict) else None
        logger.warning("FirmaGob respondió %s: %s", estado, (detalle or texto)[:300])
        raise ErrorFirmaGob(mensaje, codigo=codigo, status_code=502 if codigo == "firmagob_error" else 400,
                            detalles={"http": estado, "firmagob": (detalle or "")[:300]})
    archivos = datos.get("files") if isinstance(datos, dict) else None
    if not archivos:
        raise ErrorFirmaGob("FirmaGob respondió sin el documento firmado.", codigo="firmagob_error", status_code=502)
    f = archivos[0]
    meta = datos.get("metadata") or {}
    if str(f.get("status", "")).upper() != "OK" or not f.get("content"):
        if meta.get("otpExpired") or meta.get("OTP_expired"):
            raise ErrorFirmaGob("El código OTP venció. Escribe el código nuevo de tu app de FirmaGob.",
                                codigo="firmagob_otp_vencido")
        raise ErrorFirmaGob(f"FirmaGob no firmó el documento ({f.get('status') or 'sin estado'}).",
                            codigo="firmagob_no_firmado", status_code=502)
    contenido = base64.b64decode(f["content"])
    checksum_firmado = hashlib.sha256(contenido).hexdigest()
    esperado = (f.get("checksum_signed") or f.get("checksum") or "").lower()
    if esperado and esperado != checksum_firmado:
        raise ErrorFirmaGob("El documento firmado llegó dañado (no coincide su huella). Inténtalo de nuevo.",
                            codigo="firmagob_checksum", status_code=502)
    original = (f.get("checksum_original") or "").lower()
    if original and original != checksum_enviado:
        raise ErrorFirmaGob("FirmaGob firmó un documento distinto del enviado.", codigo="firmagob_checksum",
                            status_code=502)
    if not contenido.startswith(b"%PDF-"):
        raise ErrorFirmaGob("FirmaGob no devolvió un PDF.", codigo="firmagob_no_firmado", status_code=502)
    id_solicitud = re.search(r'"idSolicitud"\s*:\s*"?(\d+)', texto or "")
    return Resultado(
        contenido=contenido, estado_documento=str(f.get("documentStatus") or ""), checksum_original=original,
        checksum_firmado=checksum_firmado, id_solicitud=id_solicitud.group(1) if id_solicitud else "",
        metadata={k: v for k, v in meta.items() if isinstance(v, (int, str, bool))},
    )
