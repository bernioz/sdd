"""Fase 5: botones de firma, punto de entrada FEA y certificado del Firmante FEA (HU-04, HU-29 a HU-32, CU-04)."""

import datetime
import io

import pikepdf
import pytest
from django.core import mail
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.documentos.tests.archivos import pdf_real
from apps.firmas import certificados
from apps.firmas import pdf as modulo_pdf
from apps.firmas.models import CertificadoFEA
from apps.notificaciones import eventos
from apps.notificaciones.models import Notificacion

pytestmark = pytest.mark.django_db
DOC = "/api/v1/documentos/"
CERT = "/api/v1/firmante-fea/certificado/"
HOY = timezone.localdate


def _en(dias):
    return HOY() + datetime.timedelta(days=dias)


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


@pytest.fixture
def registrar(ctx_admin, firmante_fea):
    def _registrar(dias=365, **extra):
        return certificados.registrar_certificado(
            ctx_admin, proveedor=extra.pop("proveedor", "Proveedor Acreditado S.A."),
            fecha_vencimiento=_en(dias), **extra,
        )

    return _registrar


def _vence_en(certificado, dias):
    CertificadoFEA.objects.filter(pk=certificado.pk).update(fecha_vencimiento=_en(dias))


@pytest.fixture
def doc_fea(subir, autor, ctx_de, firmante_fea):
    return subir("fea", ctx=ctx_de(autor), archivo=pdf_real())


@pytest.fixture
def c_fea(firmante_fea, cliente_verificado):
    return cliente_verificado(firmante_fea)


def _acciones(c, documento):
    r = c.get(f"{DOC}{documento.pk}/")
    assert r.status_code == 200, r.data
    return r.data["acciones_firma"]


# ------------------------------------------------------------ FES sin QR --
def _texto_paginas(contenido):
    """Todos los streams del PDF (el sello va en una capa/XObject, no en el contenido de la página)."""
    with pikepdf.open(io.BytesIO(contenido)) as pdf:
        return b"".join(o.read_bytes() for o in pdf.objects if isinstance(o, pikepdf.Stream))


def test_fes_sin_qr_en_el_pdf_sellado_ni_en_el_comprobante():
    datos = modulo_pdf.DatosFirma(
        titulo="Contrato", numero_version=1, nombre_original="c.pdf", firmante_nombre="Ana", firmante_correo="a@b.cl",
        fecha=timezone.now(), ip="1.2.3.4", metodo="Código", tipo_firma="FES", sha256_original="a" * 64,
        codigo_verificacion="SDD-AAAA-BBBB-CCCC-DDDD", sha256_sellado="b" * 64,
    )
    for contenido in (modulo_pdf.comprobante(datos), modulo_pdf.sellar(pdf_real().read(), datos)):
        texto = _texto_paginas(contenido)
        assert b"SDD-AAAA-BBBB-CCCC-DDDD" in texto and b"QR" not in texto and b"http" not in texto
    assert not hasattr(modulo_pdf, "_qr") and "url_verificacion" not in modulo_pdf.DatosFirma.__dataclass_fields__


# --------------------------------------------------------------- botones --
def test_botones_documento_fes(subir, autor, ctx_de, firmante, cliente, cliente_verificado):
    d = subir("fes", ctx=ctx_de(autor), archivo=pdf_real())
    del_firmante = _acciones(cliente_verificado(firmante), d)
    assert del_firmante["fes"] == {"visible": True, "habilitado": True, "codigo": None, "motivo": None, "aviso": None}
    assert del_firmante["fea"]["visible"] is False

    del_autor = _acciones(cliente(autor), d)
    assert del_autor["fes"]["visible"] and not del_autor["fes"]["habilitado"]
    assert del_autor["fes"]["codigo"] == "no_es_firmante_asignado"
    r = cliente(autor).get(f"{DOC}{d.pk}/")
    assert r.data["puede_firmar"] is False and r.data["motivo_no_puede_firmar"] == del_autor["fes"]["motivo"]


def test_sin_firma_pendiente_no_hay_botones(subir, admin, cliente):
    acciones_doc = _acciones(cliente(admin), subir("libre"))
    assert not acciones_doc["fes"]["visible"] and not acciones_doc["fea"]["visible"]


def test_boton_fea_habilitado_y_el_certificado_solo_avisa(doc_fea, c_fea, registrar, admin, cliente):
    """S-152: la FEA es manual; sin certificado registrado (o vencido) se puede firmar, con aviso."""
    fea = _acciones(c_fea, doc_fea)["fea"]
    assert fea["visible"] and fea["habilitado"] and "certificado" in fea["aviso"].lower()
    assert _acciones(c_fea, doc_fea)["fes"]["visible"] is False

    registrar()
    fea = _acciones(c_fea, doc_fea)["fea"]
    assert fea["habilitado"] and fea["aviso"] is None

    del_admin = _acciones(cliente(admin), doc_fea)["fea"]  # HU-29: lo ve, sin poder firmar
    assert del_admin["visible"] and del_admin["codigo"] == "no_es_firmante_asignado" and del_admin["aviso"] is None


# ------------------------------------------------------ «Firmar con FEA» (manual, S-152) --
def _iniciar_fea(c, documento):
    return c.post(f"{DOC}{documento.pk}/firma-fea/iniciar/")


def _pdf_firmado(base=None, nombre="Firmante FEA"):
    """PDF con un campo de firma digital (simulado: no es una firma criptográfica real)."""
    with pikepdf.open(io.BytesIO(base or pdf_real().read())) as documento:
        firma = documento.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Sig, Filter=pikepdf.Name("/Adobe.PPKLite"), SubFilter=pikepdf.Name("/ETSI.CAdES.detached"),
            ByteRange=pikepdf.Array([0, 10, 20, 30]), Contents=pikepdf.String(b"\x00" * 16), Name=nombre,
            M="D:20261215120000-03'00'",
        ))
        campo = documento.make_indirect(pikepdf.Dictionary(FT=pikepdf.Name.Sig, T="Firma1", V=firma))
        documento.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([campo]), SigFlags=3)
        salida = io.BytesIO()
        documento.save(salida)
    return salida.getvalue()


def _subir_fea(c, documento, contenido, nombre="firmado.pdf"):
    from django.core.files.uploadedfile import SimpleUploadedFile

    archivo = SimpleUploadedFile(nombre, contenido, content_type="application/pdf")
    return c.post(f"{DOC}{documento.pk}/firma-fea/subir/", {"archivo": archivo}, format="multipart")


def test_iniciar_fea_valida_y_avisa_sin_bloquear(doc_fea, c_fea, registrar):
    r = _iniciar_fea(c_fea, doc_fea)
    assert r.status_code == 200 and r.data["metodo"] == "manual" and r.data["aviso_certificado"]
    certificado = registrar()
    _vence_en(certificado, -1)
    assert "venci" in _iniciar_fea(c_fea, doc_fea).data["aviso_certificado"].lower()
    _vence_en(certificado, 100)
    assert _iniciar_fea(c_fea, doc_fea).data["aviso_certificado"] is None


def test_flujo_manual_completo(doc_fea, c_fea, firmante_fea, autor, cliente, django_capture_on_commit_callbacks):
    assert c_fea.get(f"{DOC}{doc_fea.pk}/descargar/").status_code == 200  # 1. descarga el pendiente
    firmado = _pdf_firmado()
    with django_capture_on_commit_callbacks(execute=True):
        r = _subir_fea(c_fea, doc_fea, firmado)  # 2-3. lo firmó fuera y lo sube
    assert r.status_code == 201, r.data
    assert r.data["metodo"] == "FEA_MANUAL" and r.data["tipo_firma"] == "FEA"
    detalle = r.data["detalle_fea"]
    assert detalle["firmas_detectadas"][0]["nombre"] == "Firmante FEA" and detalle["conserva_original"] is False
    assert detalle["aviso_certificado"]  # sin certificado registrado: quedó anotado

    doc_fea.refresh_from_db()
    assert doc_fea.estado == "FIRMADO" and doc_fea.version_actual.firmada
    # Lo que se descarga ahora es exactamente el PDF firmado subido (sin re-sellar).
    descarga = cliente(autor).get(f"{DOC}{doc_fea.pk}/descargar/")
    assert b"".join(descarga.streaming_content) == firmado and "(firmado)" in descarga["Content-Disposition"]
    evento = EventoAuditoria.objects.get(accion=acciones.DOCUMENTO_FIRMADO)
    assert evento.actor == firmante_fea and evento.datos["metodo"] == "FEA_MANUAL"
    assert Notificacion.objects.filter(usuario=autor, tipo=eventos.DOCUMENTO_FIRMADO).exists()
    # Ya firmado: no se puede volver a subir (el firmante ya no participa: ni siquiera lo ve).
    assert _subir_fea(c_fea, doc_fea, firmado).status_code in (404, 409)


def test_pdf_sin_firma_digital_se_rechaza(doc_fea, c_fea):
    r = _subir_fea(c_fea, doc_fea, pdf_real().read())
    assert r.status_code == 400 and r.data["codigo"] == "pdf_sin_firma_digital"
    r = _subir_fea(c_fea, doc_fea, b"no es un pdf", nombre="x.pdf")
    assert r.status_code == 400
    doc_fea.refresh_from_db()
    assert doc_fea.estado == "POR_FIRMAR" and not doc_fea.version_actual.firmada


def test_solo_el_firmante_fea_asignado(doc_fea, admin, autor, firmante, dar_permiso, carpeta, cliente, cliente_verificado):
    dar_permiso(firmante, carpeta, NivelAcceso.LECTURA)
    firmado = _pdf_firmado()
    assert _iniciar_fea(cliente(admin), doc_fea).data["codigo"] == "no_es_firmante_asignado"
    assert _iniciar_fea(cliente_verificado(firmante), doc_fea).status_code == 403
    assert _iniciar_fea(cliente(autor), doc_fea).status_code == 403
    for c in (cliente(admin), cliente_verificado(firmante), cliente(autor)):
        assert _subir_fea(c, doc_fea, firmado).status_code in (403, 409)
    doc_fea.refresh_from_db()
    assert doc_fea.estado == "POR_FIRMAR"


def test_documento_fes_no_se_firma_con_fea(subir, autor, ctx_de, firmante, cliente_verificado):
    d = subir("fes", ctx=ctx_de(autor), archivo=pdf_real())
    r = _iniciar_fea(cliente_verificado(firmante), d)
    assert r.status_code == 409 and r.data["codigo"] == "requiere_fes"


def test_firmar_con_fea_sin_acceso_responde_404(doc_fea, crear_usuario, cliente):
    assert _iniciar_fea(cliente(crear_usuario()), doc_fea).status_code == 404


# ------------------------------------------------------------ certificado --
def test_registrar_y_renovar_certificado(firmante_fea, admin, cliente, c_fea):
    c = cliente(admin)
    r = c.post(CERT, {"proveedor": "Acreditadora Uno", "fecha_vencimiento": _en(200).isoformat(),
                      "numero_serie": "AB12"}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["estado"] == "ACTIVO" and r.data["titular"]["id"] == firmante_fea.pk and r.data["dias_restantes"] == 200
    primero = r.data["id"]
    evento = EventoAuditoria.objects.get(accion=acciones.CERTIFICADO_FEA_REGISTRADO)
    assert evento.actor == admin and evento.datos["proveedor"] == "Acreditadora Uno"

    r = c.post(CERT, {"proveedor": "Acreditadora Dos", "fecha_vencimiento": _en(700).isoformat()}, format="json")
    estado = c_fea.get(CERT).data  # el Firmante FEA ve su certificado
    assert estado["actual"]["id"] == r.data["id"] and estado["dias_aviso"] == 30
    anterior = next(x for x in estado["historial"] if x["id"] == primero)
    assert anterior["vigente"] is False and anterior["fecha_reemplazo"]


def test_permisos_del_certificado(firmante_fea, c_fea, crear_usuario, cliente):
    datos = {"proveedor": "X", "fecha_vencimiento": _en(10).isoformat()}
    assert c_fea.post(CERT, datos, format="json").status_code == 403  # solo administradores registran
    assert cliente(crear_usuario()).get(CERT).status_code == 403


def test_validaciones_del_registro(admin, cliente, ctx_admin):
    c = cliente(admin)
    r = c.post(CERT, {"proveedor": "X", "fecha_vencimiento": _en(10).isoformat()}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "sin_firmante_fea"


def test_no_se_registra_un_certificado_vencido(firmante_fea, admin, cliente):
    r = cliente(admin).post(CERT, {"proveedor": "X", "fecha_vencimiento": _en(-1).isoformat()}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "certificado_vencido"


def test_estados_del_certificado(registrar):
    certificado = registrar(dias=31)
    assert certificados.estado(certificado) == "ACTIVO"
    for dias, esperado in ((30, "POR_VENCER"), (0, "POR_VENCER"), (-1, "VENCIDO")):
        _vence_en(certificado, dias)
        certificado.refresh_from_db()
        assert certificados.estado(certificado) == esperado


def test_al_reasignar_el_firmante_fea_el_certificado_deja_de_contar(registrar, crear_usuario, ctx_admin):
    from apps.usuarios.services import designar_firmante_fea

    registrar()
    designar_firmante_fea(ctx_admin, crear_usuario(), confirmar_reasignacion=True)
    assert certificados.certificado_vigente() is None
    assert certificados.bloqueo_certificado()[0] == "sin_certificado_fea"


# ----------------------------------------------------- aviso de vencimiento --
def test_aviso_30_dias_antes_y_al_vencer_una_sola_vez(registrar, admin, firmante_fea, django_capture_on_commit_callbacks):
    certificado = registrar(dias=45)
    assert certificados.avisar_vencimiento() == {"avisados": 0}

    _vence_en(certificado, 30)
    with django_capture_on_commit_callbacks(execute=True):
        assert certificados.avisar_vencimiento() == {"avisados": 1}
    assert certificados.avisar_vencimiento() == {"avisados": 0}
    avisos = Notificacion.objects.filter(tipo=eventos.CERTIFICADO_FEA_POR_VENCER)
    assert {n.usuario_id for n in avisos} == {admin.pk, firmante_fea.pk}
    correo = next(m for m in mail.outbox if m.to == [firmante_fea.email])
    assert correo.subject == "El certificado del Firmante FEA vence pronto" and "Proveedor Acreditado" in correo.body

    _vence_en(certificado, -1)
    assert certificados.avisar_vencimiento() == {"avisados": 1}
    assert certificados.avisar_vencimiento() == {"avisados": 0}
    assert Notificacion.objects.filter(tipo=eventos.CERTIFICADO_FEA_VENCIDO).count() == 2


def test_un_certificado_nuevo_vuelve_a_avisar(registrar):
    registrar(dias=10)
    assert certificados.avisar_vencimiento() == {"avisados": 1}
    registrar(dias=20)
    assert certificados.avisar_vencimiento() == {"avisados": 1}


def test_tarea_programada(registrar, settings):
    from apps.firmas.tasks import avisar_certificado_fea

    assert settings.CELERY_BEAT_SCHEDULE["avisar-certificado-fea"]["task"] == "apps.firmas.tasks.avisar_certificado_fea"
    registrar(dias=5)
    assert avisar_certificado_fea.delay().get() == {"avisados": 1}


# ------------------------------------------------------------------- panel --
def test_aviso_destacado_en_el_panel(registrar, c_fea, admin, cliente, crear_usuario):
    assert cliente(admin).get("/api/v1/panel/").data["certificado_fea"]["estado"] == "SIN_CERTIFICADO"
    certificado = registrar(dias=200)
    aviso = c_fea.get("/api/v1/panel/").data["certificado_fea"]
    assert aviso["estado"] == "ACTIVO" and aviso["destacado"] is False

    _vence_en(certificado, 12)
    aviso = c_fea.get("/api/v1/panel/").data["certificado_fea"]
    assert aviso["estado"] == "POR_VENCER" and aviso["destacado"] and aviso["dias_restantes"] == 12
    assert "12 días" in aviso["mensaje"]
    assert cliente(crear_usuario()).get("/api/v1/panel/").data["certificado_fea"] is None


def test_comando_simular_firma_fea_conserva_el_original(doc_fea, c_fea, tmp_path, settings):
    """El comando de desarrollo produce un PDF que el flujo manual acepta y que conserva el original."""
    from django.core.management import call_command

    settings.DEBUG = True
    descargado = b"".join(c_fea.get(f"{DOC}{doc_fea.pk}/descargar/").streaming_content)
    (tmp_path / "pendiente.pdf").write_bytes(descargado)
    call_command("simular_firma_fea", str(tmp_path / "pendiente.pdf"), str(tmp_path / "firmado.pdf"), nombre="Ana FEA")
    r = _subir_fea(c_fea, doc_fea, (tmp_path / "firmado.pdf").read_bytes())
    assert r.status_code == 201, r.data
    assert r.data["detalle_fea"]["conserva_original"] is True
    assert r.data["detalle_fea"]["firmas_detectadas"][0]["nombre"] == "Ana FEA"
