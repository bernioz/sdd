"""S-161: FEA con FirmaGob (la red se simula; nunca se llama a FirmaGob de verdad)."""

import base64
import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.core.errores import ErrorNegocio
from apps.documentos.constantes import Estado
from apps.documentos.models import Documento
from apps.documentos.tests.archivos import pdf_real
from apps.firmas import fea, firmagob
from apps.firmas.models import Firma, MetodoVerificacion
from apps.firmas.tests.test_firmantes_previos import _pdf_firmado
from apps.usuarios.services import normalizar_rut

pytestmark = pytest.mark.django_db
# Datos genéricos de prueba publicados en el manual de integración de FirmaGob.
SECRET_PRUEBAS = "27a216342c744f89b7b82fa290519ba0"
ENTIDAD_PRUEBAS = "Subsecretaría General de la Presidencia"


@pytest.fixture
def config(settings):
    settings.FIRMAGOB_ACTIVO = True
    settings.FIRMAGOB_URL = firmagob.URL_PRUEBAS
    settings.FIRMAGOB_API_TOKEN_KEY = "sandbox"
    settings.FIRMAGOB_SECRET = SECRET_PRUEBAS
    settings.FIRMAGOB_ENTIDAD = ENTIDAD_PRUEBAS
    settings.FIRMAGOB_PROPOSITO = firmagob.PROPOSITO_ATENDIDO
    settings.FIRMAGOB_RUN_PRUEBA = ""
    return settings


@pytest.fixture
def doc(subir, firmante_fea):
    firmante_fea.rut = "11.111.111-1"
    firmante_fea.save(update_fields=["rut"])
    return subir("fea", archivo=pdf_real())  # aprobado por su firmante: Por firmar


def _ctx(usuario):
    from apps.core.contexto import Contexto

    return Contexto(actor=usuario, ip="127.0.0.1")


class Red:
    """Simula FirmaGob: firma (marca) el PDF recibido y guarda lo que se envió."""

    def __init__(self, estado=200, cuerpo=None):
        self.estado, self.cuerpo, self.enviado = estado, cuerpo, None

    def __call__(self, url, cuerpo, cabeceras, timeout):
        self.enviado = {"url": url, "cuerpo": json.loads(cuerpo), "cabeceras": cabeceras}
        if self.cuerpo is not None:
            return self.estado, self.cuerpo
        archivo = self.enviado["cuerpo"]["files"][0]
        firmado = _pdf_firmado(base64.b64decode(archivo["content"]))
        return 200, json.dumps({
            "files": [{"content": base64.b64encode(firmado).decode(), "status": "OK", "documentStatus": "FIRMADO",
                       "checksum_original": archivo["checksum"], "checksum_signed": hashlib.sha256(firmado).hexdigest()}],
            "metadata": {"otpExpired": False, "filesSigned": 1, "signedFailed": 0, "objectsReceived": 1},
        })[:-1] + ', "idSolicitud": 570880299954241865}'


def test_token_igual_al_ejemplo_del_manual(config):
    config.FIRMAGOB_PROPOSITO = firmagob.PROPOSITO_DESATENDIDO
    ahora = datetime(2021, 11, 15, 17, 26, tzinfo=ZoneInfo("America/Santiago"))
    token = firmagob.construir_token(firmagob.configuracion(), "22222222", ahora=ahora)
    assert token.endswith(".EqcNFArqasx_hlZSYTO2Tnuqa36dMn_qnmk90XEyhTA")


@pytest.mark.parametrize("entrada,salida", [("12345678-5", "12.345.678-5"), ("7.654.321-6", "7.654.321-6"),
                                            ("", ""), ("11111111-1", "11.111.111-1")])
def test_normalizar_rut(entrada, salida):
    assert normalizar_rut(entrada) == salida


def test_rut_con_digito_incorrecto():
    with pytest.raises(ErrorNegocio) as exc:
        normalizar_rut("12345678-9")
    assert exc.value.codigo == "rut_invalido"


def test_firma_con_firmagob(config, doc, firmante_fea, django_capture_on_commit_callbacks):
    red = Red()
    assert fea.iniciar_firma_fea(_ctx(firmante_fea), doc)["metodo"] == "firmagob"
    with django_capture_on_commit_callbacks(execute=True):
        firma = fea.firmar_fea_firmagob(_ctx(firmante_fea), doc, "123456", enviar=red)

    # Lo enviado: credenciales, JWT con el RUN sin DV, OTP en la cabecera y la firma visible.
    enviado = red.enviado
    assert enviado["cuerpo"]["api_token_key"] == "sandbox" and enviado["cabeceras"]["OTP"] == "123456"
    payload = json.loads(base64.urlsafe_b64decode(enviado["cuerpo"]["token"].split(".")[1] + "=="))
    assert payload["run"] == "11111111" and payload["entity"] == ENTIDAD_PRUEBAS
    assert payload["purpose"] == "Propósito General"
    assert "<AgileSignerConfig>" in enviado["cuerpo"]["files"][0]["layout"]

    doc = Documento.objects.select_related("version_actual").get(pk=doc.pk)
    assert doc.estado == Estado.FIRMADO and doc.version_actual.firmada
    assert firma.metodo == MetodoVerificacion.FIRMAGOB and firma.detalle_fea["id_solicitud"] == "570880299954241865"
    assert firma.sha256_entrada == enviado["cuerpo"]["files"][0]["checksum"]
    assert EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_FIRMADO, objeto_id=str(doc.pk)).exists()


def test_sin_otp_no_se_envia_nada(config, doc, firmante_fea):
    red = Red()
    with pytest.raises(ErrorNegocio) as exc:
        fea.firmar_fea_firmagob(_ctx(firmante_fea), doc, None, enviar=red)
    assert exc.value.codigo == "firmagob_otp_requerido" and red.enviado is None


@pytest.mark.parametrize("estado,codigo", [(412, "firmagob_otp_invalido"), (404, "firmagob_sin_certificado"),
                                           (500, "firmagob_error")])
def test_errores_de_firmagob_no_firman(config, doc, firmante_fea, estado, codigo):
    red = Red(estado, json.dumps({"status": estado, "error": "x"}))
    with pytest.raises(ErrorNegocio) as exc:
        fea.firmar_fea_firmagob(_ctx(firmante_fea), doc, "123456", enviar=red)
    assert exc.value.codigo == codigo
    assert Documento.objects.get(pk=doc.pk).estado == Estado.POR_FIRMAR and not Firma.objects.exists()


def test_huella_alterada_se_rechaza(config, doc, firmante_fea):
    class Alterada(Red):
        def __call__(self, *a):
            estado, texto = super().__call__(*a)
            return estado, texto.replace('"checksum_signed": "', '"checksum_signed": "00')

    with pytest.raises(ErrorNegocio) as exc:
        fea.firmar_fea_firmagob(_ctx(firmante_fea), doc, "123456", enviar=Alterada())
    assert exc.value.codigo == "firmagob_checksum" and not Firma.objects.exists()


def test_sin_rut_avisa(config, doc, firmante_fea):
    firmante_fea.rut = ""
    firmante_fea.save(update_fields=["rut"])
    assert fea.iniciar_firma_fea(_ctx(firmante_fea), doc)["falta_rut"]
    with pytest.raises(ErrorNegocio) as exc:
        fea.firmar_fea_firmagob(_ctx(firmante_fea), doc, "123456", enviar=Red())
    assert exc.value.codigo == "firmagob_sin_rut"


def test_ambiente_de_pruebas_desatendido_con_run_fijo(config, doc, firmante_fea):
    config.FIRMAGOB_PROPOSITO = firmagob.PROPOSITO_DESATENDIDO
    config.FIRMAGOB_RUN_PRUEBA = "22222222"
    red = Red()
    firma = fea.firmar_fea_firmagob(_ctx(firmante_fea), doc, None, enviar=red)
    payload = json.loads(base64.urlsafe_b64decode(red.enviado["cuerpo"]["token"].split(".")[1] + "=="))
    assert payload["run"] == "22222222" and "OTP" not in red.enviado["cabeceras"]
    assert "pruebas" in firma.detalle_fea["ambiente"]


def test_inactivo_sigue_manual(doc, firmante_fea):
    assert fea.iniciar_firma_fea(_ctx(firmante_fea), doc)["metodo"] == "manual"
    with pytest.raises(ErrorNegocio) as exc:
        fea.firmar_fea_firmagob(_ctx(firmante_fea), doc, "123456", enviar=Red())
    assert exc.value.codigo == "firmagob_inactivo"


def test_cabe_en_solicitud_considera_base64():
    """S-163: el tope de 5 MB es de la solicitud (PDF en base64 + JSON), no del PDF."""
    assert firmagob.cabe_en_solicitud(b"x" * (3 * 1024 * 1024))
    assert not firmagob.cabe_en_solicitud(b"x" * (4 * 1024 * 1024))
