"""Fase 3: firma electrónica simple (HU-25 a HU-28, CU-03, CU-10)."""

import io
import os
import re
import stat
import uuid
from datetime import timedelta

import pikepdf
import pytest
from django.core import mail
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.usuarios.models import Usuario
from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.core.almacenamiento import almacenamiento_privado
from apps.documentos.constantes import Estado, Visibilidad
from apps.documentos.models import Documento, VersionDocumento
from apps.documentos.tests.archivos import pdf_real
from apps.documentos.validacion import sha256_de_ruta
from apps.firmas import pdf as modulo_pdf
from apps.firmas.models import EstadoSolicitudFirma, Firma, FirmaInmutable, SolicitudFirma
from apps.notificaciones import eventos

pytestmark = pytest.mark.django_db
E = Estado
DOC = "/api/v1/documentos/"
SOL = "/api/v1/firmas/solicitudes/"
TITULO = "Contrato reservado Pérez"


@pytest.fixture(autouse=True)
def _sin_espera(settings):
    settings.FIRMA_CODIGO_REENVIO_SEG = 0
    settings.FIRMA_CODIGO_MAX_INTENTOS = 5


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


@pytest.fixture
def documento(subir, autor, ctx_de):
    return subir("fes", ctx=ctx_de(autor), titulo=TITULO, archivo=pdf_real())


@pytest.fixture
def c_firmante(firmante, cliente_verificado):
    return cliente_verificado(firmante)


def _iniciar(c, documento):
    return c.post(f"{DOC}{documento.pk}/firma/iniciar/", REMOTE_ADDR="190.20.30.40")


def _codigo():
    return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)


def _otro_codigo(codigo):
    return f"{(int(codigo) + 1) % 10**6:06d}"


def _verificar(c, sid, codigo):
    return c.post(f"{SOL}{sid}/verificar/", {"codigo": codigo}, format="json")


def _confirmar(c, sid, token, confirmo=True):
    return c.post(f"{SOL}{sid}/confirmar/", {"token_confirmacion": token, "confirmo": confirmo}, format="json",
                  REMOTE_ADDR="190.20.30.40", HTTP_USER_AGENT="Navegador de prueba")


def _hasta_confirmar(c, documento):
    sid = _iniciar(c, documento).data["solicitud_id"]
    token = _verificar(c, sid, _codigo()).data["token_confirmacion"]
    return sid, token


def _firmar_todo(c, documento):
    sid, token = _hasta_confirmar(c, documento)
    r = _confirmar(c, sid, token)
    assert r.status_code == 201, r.data
    return r


def _sigue_por_firmar(documento):
    documento.refresh_from_db()
    version = VersionDocumento.objects.get(pk=documento.version_actual_id)
    return documento.estado == E.POR_FIRMAR and not version.firmada and not Firma.objects.exists()


# ------------------------------------------------------------ camino feliz --
def test_firma_completa_con_evidencia_sello_y_bloqueo(documento, firmante, autor, c_firmante, monkeypatch):
    avisos = []
    monkeypatch.setattr(eventos, "notificar", lambda tipo, dest, **kw: avisos.append((tipo, {u.pk for u in dest if u})))

    r = _iniciar(c_firmante, documento)
    assert r.status_code == 201, r.data
    assert r.data["resumen"] == {
        "documento_id": documento.pk, "titulo": TITULO, "version": 1, "nombre_archivo": "contrato.pdf",
        "tipo_firma": "FES", "firmante": firmante.nombre_completo,
    }
    correo = mail.outbox[-1]
    assert correo.to == [firmante.email] and TITULO not in correo.subject + correo.body  # RN-18: correo neutro

    sid = r.data["solicitud_id"]
    r = _verificar(c_firmante, sid, _codigo())
    assert r.status_code == 200 and r.data["pregunta"] == "¿Estás seguro de que quieres firmar este documento?"
    token = r.data["token_confirmacion"]

    r = _confirmar(c_firmante, sid, token)
    assert r.status_code == 201, r.data

    # Evidencia (HU-27)
    firma = Firma.objects.get()
    version = VersionDocumento.objects.get(pk=documento.version_actual_id)
    assert firma.firmante == firmante and firma.ip == "190.20.30.40" and firma.user_agent == "Navegador de prueba"
    assert firma.sha256_original == version.sha256 and firma.metodo == "CODIGO_CORREO"
    assert firma.correo_verificacion == firmante.email and abs(firma.fecha - timezone.now()) < timedelta(minutes=1)

    # Bloqueo: documento Firmado y versión firmada e inmutable
    documento.refresh_from_db()
    assert documento.estado == E.FIRMADO and version.firmada
    with pytest.raises(DatabaseError, match="firmada y es inmutable"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE documentos_versiondocumento SET nota_cambios = 'x' WHERE id = %s", [version.pk])

    # PDF sellado: las mismas páginas del original (sin página de firma al final), con el código
    almacen = almacenamiento_privado()
    assert sha256_de_ruta(almacen.path(version.archivo_sellado.name)) == firma.sha256_sellado == version.sha256_sellado
    with pikepdf.open(almacen.path(version.archivo_sellado.name)) as sellado:
        assert len(sellado.pages) == 2  # pdf_real() tiene 2 páginas
        assert str(sellado.docinfo["/SDDCodigoVerificacion"]) == firma.codigo_verificacion

    # Auditoría y aviso al autor
    acciones_doc = list(EventoAuditoria.objects.filter(objeto_id=str(documento.pk)).values_list("accion", flat=True))
    for accion in (acciones.FIRMA_CODIGO_ENVIADO, acciones.FIRMA_CODIGO_VERIFICADO, acciones.DOCUMENTO_FIRMADO):
        assert accion in acciones_doc
    assert (eventos.DOCUMENTO_FIRMADO, {autor.pk}) in avisos


def test_descargas_comprobante_e_integridad(documento, c_firmante, cliente, autor):
    _firmar_todo(c_firmante, documento)
    firma = Firma.objects.get()
    c = cliente(autor)

    r = c.get(f"{DOC}{documento.pk}/descargar/")
    assert r["X-Documento-SHA256"] == firma.sha256_sellado and "(firmado)" in r["Content-Disposition"]
    r = c.get(f"{DOC}{documento.pk}/descargar/", {"original": "true"})
    assert r["X-Documento-SHA256"] == firma.sha256_original

    r = c.get(f"/api/v1/firmas/{firma.pk}/comprobante/")
    assert r.status_code == 200 and b"".join(r.streaming_content).startswith(b"%PDF")
    assert EventoAuditoria.objects.filter(accion=acciones.COMPROBANTE_DESCARGADO, actor=autor).exists()

    filas = c.get(f"{DOC}{documento.pk}/firmas/").data
    assert len(filas) == 1 and filas[0]["estado_validez"] == "Válida" and filas[0]["ip"] == "190.20.30.40"

    r = c.get(f"/api/v1/firmas/{firma.pk}/integridad/")
    assert r.data["integro"] is True and r.data["resultado"] == "Íntegro"
    # Verificar por código: solo administradores (S-141).
    assert c.get(f"/api/v1/firmas/verificar/{firma.codigo_verificacion}/").status_code == 403


def test_integridad_detecta_alteracion(documento, c_firmante, cliente, autor):
    _firmar_todo(c_firmante, documento)
    firma = Firma.objects.get()
    ruta = almacenamiento_privado().path(firma.version.archivo_sellado.name)
    os.chmod(ruta, stat.S_IREAD | stat.S_IWRITE)
    with open(ruta, "ab") as f:
        f.write(b"% alterado")
    r = cliente(autor).get(f"/api/v1/firmas/{firma.pk}/integridad/")
    assert r.data["integro"] is False and r.data["resultado"] == "Alterado"
    assert cliente(autor).get(f"{DOC}{documento.pk}/firmas/").data[0]["estado_validez"] == "Alterada"


# ---------------------------------------------------- código incorrecto o vencido --
def test_codigo_incorrecto_permite_reintentar(documento, c_firmante):
    sid = _iniciar(c_firmante, documento).data["solicitud_id"]
    codigo = _codigo()
    r = _verificar(c_firmante, sid, _otro_codigo(codigo))
    assert r.status_code == 400 and r.data["codigo"] == "codigo_incorrecto"
    assert r.data["detalles"]["intentos_restantes"] == 4
    assert SolicitudFirma.objects.get().intentos == 1  # el intento fallido queda guardado
    assert EventoAuditoria.objects.filter(accion=acciones.FIRMA_CODIGO_FALLIDO).count() == 1
    assert _verificar(c_firmante, sid, codigo).status_code == 200


def test_codigo_vencido(documento, c_firmante):
    sid = _iniciar(c_firmante, documento).data["solicitud_id"]
    SolicitudFirma.objects.filter(pk=sid).update(codigo_expira=timezone.now() - timedelta(seconds=1))
    r = _verificar(c_firmante, sid, _codigo())
    assert r.status_code == 400 and r.data["codigo"] == "codigo_vencido"
    # se puede pedir un código nuevo y firmar
    _firmar_todo(c_firmante, documento)


def test_codigo_con_formato_invalido(documento, c_firmante):
    sid = _iniciar(c_firmante, documento).data["solicitud_id"]
    assert _verificar(c_firmante, sid, "12ab56").status_code == 400
    assert SolicitudFirma.objects.get().intentos == 0


def test_codigo_nunca_se_guarda_en_claro(documento, c_firmante):
    _iniciar(c_firmante, documento)
    codigo = _codigo()
    solicitud = SolicitudFirma.objects.get()
    assert codigo not in solicitud.codigo_hash
    assert not EventoAuditoria.objects.filter(datos__icontains=codigo).exists()


# ------------------------------------------------------------- intentos máximos --
def test_intentos_maximos_bloquean_la_solicitud(documento, c_firmante):
    sid = _iniciar(c_firmante, documento).data["solicitud_id"]
    codigo = _codigo()
    for _ in range(4):
        assert _verificar(c_firmante, sid, _otro_codigo(codigo)).data["codigo"] == "codigo_incorrecto"
    r = _verificar(c_firmante, sid, _otro_codigo(codigo))
    assert r.status_code == 429 and r.data["codigo"] == "intentos_agotados"

    r = _verificar(c_firmante, sid, codigo)  # ni con el código correcto
    assert r.status_code == 429 and r.data["codigo"] == "intentos_agotados"
    solicitud = SolicitudFirma.objects.get()
    assert solicitud.estado == EstadoSolicitudFirma.BLOQUEADA and solicitud.intentos == 5
    assert EventoAuditoria.objects.filter(accion=acciones.FIRMA_CODIGO_BLOQUEADO).count() == 1
    assert _sigue_por_firmar(documento)

    _firmar_todo(c_firmante, documento)  # con un código nuevo sí puede firmar


def test_espera_entre_codigos_y_el_nuevo_anula_el_anterior(documento, c_firmante, settings):
    settings.FIRMA_CODIGO_REENVIO_SEG = 60
    sid = _iniciar(c_firmante, documento).data["solicitud_id"]
    r = _iniciar(c_firmante, documento)
    assert r.status_code == 429 and r.data["codigo"] == "espera_reenvio"

    settings.FIRMA_CODIGO_REENVIO_SEG = 0
    viejo = _codigo()
    nuevo_sid = _iniciar(c_firmante, documento).data["solicitud_id"]
    r = _verificar(c_firmante, sid, viejo)
    assert r.status_code == 409 and r.data["codigo"] == "solicitud_cerrada"
    assert _verificar(c_firmante, nuevo_sid, _codigo()).status_code == 200


def test_tope_de_codigos_por_hora(documento, c_firmante, settings):
    settings.FIRMA_CODIGOS_POR_HORA = 2
    _iniciar(c_firmante, documento)
    _iniciar(c_firmante, documento)
    r = _iniciar(c_firmante, documento)
    assert r.status_code == 429 and r.data["codigo"] == "demasiados_codigos"


# ---------------------------------------------------------- no se firma sin confirmar --
@pytest.mark.parametrize("confirmo", [False, None])
def test_sin_confirmacion_explicita_no_se_firma(documento, c_firmante, confirmo):
    sid, token = _hasta_confirmar(c_firmante, documento)
    cuerpo = {"token_confirmacion": token} if confirmo is None else {"token_confirmacion": token, "confirmo": False}
    r = c_firmante.post(f"{SOL}{sid}/confirmar/", cuerpo, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "confirmacion_requerida"
    assert _sigue_por_firmar(documento)
    assert _confirmar(c_firmante, sid, token).status_code == 201  # el token sigue sirviendo


def test_sin_token_no_se_firma(documento, c_firmante):
    sid, _ = _hasta_confirmar(c_firmante, documento)
    r = c_firmante.post(f"{SOL}{sid}/confirmar/", {"confirmo": True}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "confirmacion_requerida"
    assert _sigue_por_firmar(documento)


def test_no_se_confirma_sin_haber_verificado_el_codigo(documento, c_firmante):
    sid = _iniciar(c_firmante, documento).data["solicitud_id"]
    r = _confirmar(c_firmante, sid, "token-inventado")
    assert r.status_code == 409 and r.data["codigo"] == "codigo_no_verificado"
    assert _sigue_por_firmar(documento)


def test_token_equivocado_anula_la_solicitud(documento, c_firmante):
    sid, token = _hasta_confirmar(c_firmante, documento)
    r = _confirmar(c_firmante, sid, token + "x")
    assert r.status_code == 400 and r.data["codigo"] == "confirmacion_invalida"
    assert _confirmar(c_firmante, sid, token).data["codigo"] == "solicitud_cerrada"
    assert _sigue_por_firmar(documento)


def test_confirmacion_vencida(documento, c_firmante):
    sid, token = _hasta_confirmar(c_firmante, documento)
    SolicitudFirma.objects.filter(pk=sid).update(token_expira=timezone.now() - timedelta(seconds=1))
    r = _confirmar(c_firmante, sid, token)
    assert r.status_code == 400 and r.data["codigo"] == "confirmacion_vencida"
    assert _sigue_por_firmar(documento)


def test_el_token_es_de_un_solo_uso(documento, c_firmante):
    sid, token = _hasta_confirmar(c_firmante, documento)
    assert _confirmar(c_firmante, sid, token).status_code == 201
    assert _confirmar(c_firmante, sid, token).status_code == 409
    assert Firma.objects.count() == 1


def test_cancelar(documento, c_firmante):
    sid, token = _hasta_confirmar(c_firmante, documento)
    assert c_firmante.post(f"{SOL}{sid}/cancelar/").status_code == 204
    assert SolicitudFirma.objects.get().estado == EstadoSolicitudFirma.CANCELADA
    assert _confirmar(c_firmante, sid, token).data["codigo"] == "solicitud_cerrada"
    assert _sigue_por_firmar(documento)


# --------------------------------------------------------------------- permisos --
@pytest.fixture
def otro_firmante(crear_usuario):
    return crear_usuario(rol="FIRMANTE_FES", email="otro.firmante@ejemplo.cl", nombre="Otro")


def test_otro_firmante_autorizado_no_puede_firmar(documento, otro_firmante, dar_permiso, carpeta, cliente_verificado):
    dar_permiso(otro_firmante, carpeta, NivelAcceso.LECTURA)  # ve el documento, pero no es el asignado
    c = cliente_verificado(otro_firmante)
    mail.outbox.clear()  # el correo del código de inicio de sesión
    r = _iniciar(c, documento)
    assert r.status_code == 403 and r.data["codigo"] == "no_es_firmante_asignado"
    assert not mail.outbox and not SolicitudFirma.objects.exists()


def test_un_administrador_no_asignado_no_puede_firmar(documento, admin, cliente):
    r = _iniciar(cliente(admin), documento)
    assert r.status_code == 403 and r.data["codigo"] == "no_es_firmante_asignado"


def test_el_autor_no_puede_firmar(documento, autor, cliente):
    r = _iniciar(cliente(autor), documento)
    assert r.status_code == 403 and r.data["codigo"] == "no_es_firmante_asignado"


def test_el_autor_no_firma_aunque_figure_como_firmante(subir, ctx_admin, admin, cliente_verificado, settings):
    settings.SEPARACION_FUNCIONES = False  # en la firma no depende de este ajuste
    d = subir("fes", archivo=pdf_real())  # autor: admin
    VersionDocumento.objects.filter(pk=d.version_actual_id).update(firmante=admin)
    r = _iniciar(cliente_verificado(admin), d)
    assert r.status_code == 403 and r.data["codigo"] == "autor_no_firma"


def test_firmante_sin_permiso_no_recibe_codigo(documento, firmante, c_firmante):
    firmante.rol = "USUARIO"
    firmante.save()
    r = _iniciar(c_firmante, documento)
    assert r.status_code == 403 and r.data["codigo"] == "firmante_sin_permiso"


def test_perder_el_permiso_entre_pasos_impide_firmar(documento, firmante, c_firmante):
    sid, token = _hasta_confirmar(c_firmante, documento)
    firmante.rol = "USUARIO"
    firmante.save()
    r = _confirmar(c_firmante, sid, token)
    assert r.status_code == 403 and r.data["codigo"] == "firmante_sin_permiso"
    assert _sigue_por_firmar(documento)


def test_nadie_usa_la_solicitud_de_otro(documento, c_firmante, otro_firmante, cliente_verificado):
    sid, token = _hasta_confirmar(c_firmante, documento)
    c = cliente_verificado(otro_firmante)
    assert _confirmar(c, sid, token).status_code == 404
    assert _verificar(c, uuid.uuid4(), "123456").status_code == 404
    assert _sigue_por_firmar(documento)


def test_sin_acceso_al_documento_responde_404(subir, autor, ctx_de, crear_usuario, cliente):
    d = subir("fes", ctx=ctx_de(autor), visibilidad=Visibilidad.RESTRINGIDO, archivo=pdf_real())
    extrano = crear_usuario()
    assert _iniciar(cliente(extrano), d).status_code == 404
    assert cliente(extrano).get(f"{DOC}{d.pk}/firmas/").status_code == 404


def test_documento_fea_no_se_firma_con_fes(subir, autor, ctx_de, firmante_fea, cliente_verificado):
    d = subir("fea", ctx=ctx_de(autor), archivo=pdf_real())
    r = _iniciar(cliente_verificado(firmante_fea), d)
    assert r.status_code == 409 and r.data["codigo"] == "requiere_fea"


def test_documento_que_no_esta_por_firmar(subir, autor, ctx_de, firmante, dar_permiso, carpeta, c_firmante):
    dar_permiso(firmante, carpeta, NivelAcceso.LECTURA)
    d = subir("libre", ctx=ctx_de(autor), archivo=pdf_real())
    assert _iniciar(c_firmante, d).status_code == 409


def test_comprobante_e_integridad_requieren_acceso(documento, c_firmante, crear_usuario, cliente):
    _firmar_todo(c_firmante, documento)
    firma = Firma.objects.get()
    extrano = crear_usuario()
    assert cliente(extrano).get(f"/api/v1/firmas/{firma.pk}/comprobante/").status_code == 404
    assert cliente(extrano).get(f"/api/v1/firmas/{firma.pk}/integridad/").status_code == 404
    assert cliente(extrano).get(f"/api/v1/firmas/verificar/{firma.codigo_verificacion}/").status_code == 403


def test_acceso_de_admin_a_firmas_de_restringido_queda_auditado(subir, autor, ctx_de, c_firmante, admin, cliente):
    d = subir("fes", ctx=ctx_de(autor), visibilidad=Visibilidad.RESTRINGIDO, archivo=pdf_real())
    _firmar_todo(c_firmante, d)
    firma = Firma.objects.get()
    cliente(admin).get(f"/api/v1/firmas/{firma.pk}/comprobante/")
    vias = list(EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_RESTRINGIDO_ACCESO_ADMIN)
                .values_list("datos__via", flat=True))
    assert vias == ["firma_comprobante"]


# ------------------------------------------------------ errores técnicos (A4) --
def test_error_tecnico_no_firma_y_permite_reintentar(documento, c_firmante, monkeypatch):
    sid, token = _hasta_confirmar(c_firmante, documento)
    original = modulo_pdf.sellar
    monkeypatch.setattr(modulo_pdf, "sellar", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("falla")))
    r = _confirmar(c_firmante, sid, token)
    assert r.status_code == 503 and r.data["codigo"] == "error_tecnico_firma"
    assert _sigue_por_firmar(documento)
    monkeypatch.setattr(modulo_pdf, "sellar", original)
    assert _confirmar(c_firmante, sid, token).status_code == 201


def test_falla_al_guardar_no_deja_archivos_huerfanos(documento, c_firmante, monkeypatch, settings):
    from pathlib import Path

    sid, token = _hasta_confirmar(c_firmante, documento)
    antes = {p for p in Path(settings.ALMACENAMIENTO_PRIVADO_DIR).rglob("*") if p.is_file()}
    monkeypatch.setattr(Firma.objects, "create", lambda **kw: (_ for _ in ()).throw(RuntimeError("bd caída")))
    with pytest.raises(RuntimeError):
        _confirmar(c_firmante, sid, token)
    despues = {p for p in Path(settings.ALMACENAMIENTO_PRIVADO_DIR).rglob("*") if p.is_file()}
    assert despues == antes
    assert _sigue_por_firmar(documento)


def test_pdf_que_no_se_puede_sellar(subir, autor, ctx_de, c_firmante):
    d = subir("fes", ctx=ctx_de(autor))  # PDF mínimo sin páginas
    sid, token = _hasta_confirmar(c_firmante, d)
    r = _confirmar(c_firmante, sid, token)
    assert r.status_code == 422 and r.data["codigo"] == "pdf_no_sellable"
    assert _sigue_por_firmar(d)


def test_correo_que_falla_no_deja_solicitud(documento, c_firmante, monkeypatch):
    from apps.firmas import services

    monkeypatch.setattr(services, "send_mail", lambda **kw: (_ for _ in ()).throw(OSError("smtp caído")))
    r = _iniciar(c_firmante, documento)
    assert r.status_code == 503 and r.data["codigo"] == "correo_no_enviado"
    assert not SolicitudFirma.objects.exists()


# ------------------------------------------------------------- inmutabilidad --
def test_evidencia_inmutable(documento, c_firmante):
    _firmar_todo(c_firmante, documento)
    firma = Firma.objects.get()
    firma.ip = "1.1.1.1"
    with pytest.raises(FirmaInmutable):
        firma.save()
    with pytest.raises(FirmaInmutable):
        Firma.objects.update(ip="1.1.1.1")
    with pytest.raises(DatabaseError, match="solo inserción"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE firmas_firma SET ip = '1.1.1.1'")


def test_un_firmado_no_admite_nueva_version(documento, c_firmante, autor, ctx_de):
    from apps.core.errores import ErrorNegocio
    from apps.documentos import services as documentos

    _firmar_todo(c_firmante, documento)
    documento.refresh_from_db()
    with pytest.raises(ErrorNegocio) as exc:  # S-153
        documentos.subir_nueva_version(ctx_de(autor), documento, archivo=pdf_real())
    assert exc.value.codigo == "documento_firmado"
    assert VersionDocumento.objects.get(documento=documento, numero=1).firmada


# --------------------------------------------------------------- «Por firmar» --
def test_por_firmar_filtra_por_tipo_de_firma(documento, c_firmante):
    assert len(c_firmante.get("/api/v1/firmas/pendientes/", {"tipo_firma": "FES"}).data["results"]) == 1
    assert c_firmante.get("/api/v1/firmas/pendientes/", {"tipo_firma": "FEA"}).data["results"] == []
    _firmar_todo(c_firmante, documento)
    assert c_firmante.get("/api/v1/firmas/pendientes/").data["results"] == []


def test_verificar_por_codigo_solo_admin_con_datos_de_la_firma(documento, c_firmante, firmante, admin, cliente):
    Usuario.objects.filter(pk=firmante.pk).update(cargo="Secretario General")
    firmante.refresh_from_db()
    _firmar_todo(c_firmante, documento)
    firma = Firma.objects.get()
    assert firma.cargo_firmante == "Secretario General"
    r = cliente(admin).get(f"/api/v1/firmas/verificar/{firma.codigo_verificacion.lower()}/")
    assert r.status_code == 200, r.data
    assert r.data["resultado"] == "Íntegro" and r.data["documento"]["id"] == documento.pk
    assert r.data["firmante"] == firmante.nombre_completo and r.data["cargo_firmante"] == "Secretario General"
    assert cliente(admin).get("/api/v1/firmas/verificar/SDD-NOEX-ISTE/").status_code == 404


# --------------------------------------------------- ubicación del timbre (S-147) --
def _textos_por_pagina(ruta):
    """Texto de las capas (XObject) de cada página del PDF sellado."""
    with pikepdf.open(ruta) as pdf:
        return [
            b"".join(xobjs[k].read_bytes() for k in xobjs.keys() if isinstance(xobjs[k], pikepdf.Stream))
            for xobjs in (pagina.obj.Resources.get("/XObject", pikepdf.Dictionary()) for pagina in pdf.pages)
        ]


def _ruta_sellado(documento):
    version = VersionDocumento.objects.get(pk=documento.version_actual_id)
    return almacenamiento_privado().path(version.archivo_sellado.name)


def test_timbre_por_defecto_en_pdf_subido_y_vista_previa_solo_para_el_firmante(documento, c_firmante, cliente, autor):
    r = c_firmante.get(f"{DOC}{documento.pk}/firma/timbre/")
    assert r.status_code == 200, r.data
    assert len(r.data["paginas"]) == 2
    ancho_hoja = r.data["paginas"][1]["ancho"]
    zona = r.data["zona"]
    # Última página, abajo a la derecha, sobre la leyenda
    assert zona["pagina"] == 1
    assert zona["x"] == pytest.approx(ancho_hoja - modulo_pdf.MARGEN_DERECHO_TIMBRE - modulo_pdf.ANCHO_TIMBRE)
    assert zona["y"] == pytest.approx(modulo_pdf.ALTURA_TIMBRE_POR_DEFECTO)
    assert zona["ancho"] == pytest.approx(modulo_pdf.ANCHO_TIMBRE)

    r = c_firmante.get(f"{DOC}{documento.pk}/firma/timbre/paginas/0/")
    assert r.status_code == 200 and r["Content-Type"] == "image/png" and r.content.startswith(b"\x89PNG")
    assert c_firmante.get(f"{DOC}{documento.pk}/firma/timbre/paginas/9/").status_code == 404

    # Quien no es el firmante designado no ve la vista previa de firma
    c_autor = cliente(autor)
    assert c_autor.get(f"{DOC}{documento.pk}/firma/timbre/").status_code == 403
    assert c_autor.get(f"{DOC}{documento.pk}/firma/timbre/paginas/0/").status_code == 403


def test_sin_mover_el_timbre_queda_en_la_posicion_por_defecto(documento, c_firmante):
    _firmar_todo(c_firmante, documento)
    firma = Firma.objects.get()
    assert firma.zona_timbre["pagina"] == 1
    textos = _textos_por_pagina(_ruta_sellado(documento))
    assert b"FIRMADO ELECTR" not in textos[0] and b"FIRMADO ELECTR" in textos[1]


def test_el_firmante_puede_mover_el_timbre(documento, c_firmante):
    sid, token = _hasta_confirmar(c_firmante, documento)
    r = c_firmante.post(f"{SOL}{sid}/confirmar/", {"token_confirmacion": token, "confirmo": True,
                                                   "timbre": {"pagina": 0, "x": 50, "y": 300}}, format="json")
    assert r.status_code == 201, r.data
    firma = Firma.objects.get()
    assert firma.zona_timbre == {"pagina": 0, "x": 50.0, "y": 300.0,
                                 "ancho": pytest.approx(modulo_pdf.ANCHO_TIMBRE), "alto": pytest.approx(modulo_pdf.ALTO_TIMBRE)}
    textos = _textos_por_pagina(_ruta_sellado(documento))
    assert b"FIRMADO ELECTR" in textos[0] and b"FIRMADO ELECTR" not in textos[1]
    evento = EventoAuditoria.objects.get(accion=acciones.DOCUMENTO_FIRMADO)
    assert evento.datos["timbre"]["movido"] is True and evento.datos["timbre"]["pagina"] == 0


@pytest.mark.parametrize("timbre", [{"pagina": 0, "x": 5000, "y": 10}, {"pagina": 7, "x": 10, "y": 10},
                                    {"pagina": 0, "x": -40, "y": 10}])
def test_timbre_fuera_de_la_hoja_no_firma_y_se_puede_reintentar(documento, c_firmante, timbre):
    sid, token = _hasta_confirmar(c_firmante, documento)
    r = c_firmante.post(f"{SOL}{sid}/confirmar/", {"token_confirmacion": token, "confirmo": True, "timbre": timbre},
                        format="json")
    assert r.status_code == 400 and r.data["codigo"] == "timbre_invalido", r.data
    assert _sigue_por_firmar(documento)
    # La solicitud sigue vigente: se corrige la posición y se firma
    r = c_firmante.post(f"{SOL}{sid}/confirmar/", {"token_confirmacion": token, "confirmo": True,
                                                   "timbre": {"pagina": 0, "x": 40, "y": 40}}, format="json")
    assert r.status_code == 201, r.data
