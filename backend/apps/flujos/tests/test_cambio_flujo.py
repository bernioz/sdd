import pytest

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.core.errores import Conflicto
from apps.documentos import services as documentos
from apps.documentos.constantes import Estado
from apps.documentos.models import VersionDocumento
from apps.documentos.tests.archivos import docx, pdf
from apps.flujos import cambios
from apps.flujos.models import EstadoSolicitud, SolicitudCambioFlujo, TipoFirma
from apps.notificaciones import eventos
from apps.usuarios.models import Usuario

pytestmark = pytest.mark.django_db
E = Estado
URL = "/api/v1/solicitudes-cambio-flujo/"


@pytest.fixture
def notificaciones(monkeypatch):
    enviadas = []

    def registrar(tipo, destinatarios, *, documento=None, datos=None):
        enviadas.append((tipo, {u.pk for u in destinatarios if u}))

    monkeypatch.setattr(eventos, "notificar", registrar)
    return enviadas


@pytest.fixture
def editor(usuario, carpeta, dar_permiso):
    dar_permiso(usuario, carpeta, NivelAcceso.EDICION)
    return usuario


@pytest.fixture(autouse=True)
def _firmante(firmante):
    return firmante


@pytest.fixture
def subir(subir, editor, ctx_de):
    """S-153: solo el autor pide cambios de flujo, así que aquí los documentos los sube el editor."""

    def _subir(*args, **kwargs):
        kwargs.setdefault("ctx", ctx_de(editor))
        return subir(*args, **kwargs)

    return _subir


def _solicitar(c, documento, **cambios_):
    cuerpo = {"requiere_aprobacion": False, "tipo_firma": TipoFirma.FES, "motivo": "Lo exige el cliente."} | cambios_
    if cuerpo["tipo_firma"] == TipoFirma.FES and "firmante" not in cuerpo:
        cuerpo["firmante"] = Usuario.objects.get(email="firmante@ejemplo.cl").pk
    return c.post(f"/api/v1/documentos/{documento.pk}/solicitudes-cambio-flujo/", cuerpo, format="json")


def _recorrido(documento):
    return list(
        EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_ESTADO_CAMBIADO, objeto_id=str(documento.pk))
        .order_by("secuencia").values_list("datos__antes", "datos__despues")
    )


# --------------------------------------------------------------- creación --
def test_crear_solicitud(subir, editor, cliente, admin, notificaciones):
    d = subir("libre")
    r = _solicitar(cliente(editor), d)
    assert r.status_code == 201, r.data
    s = r.data["solicitud"]
    assert s["estado"] == EstadoSolicitud.PENDIENTE and s["solicitante"]["id"] == editor.pk
    assert s["flujo_anterior"]["tipo_firma"] == TipoFirma.SIN_FIRMA
    assert s["puede_resolver"] is False
    d.refresh_from_db()
    assert d.estado == E.VIGENTE  # no cambia nada hasta que se acepte
    avisados = next(n[1] for n in notificaciones if n[0] == eventos.SOLICITUD_CAMBIO_FLUJO)
    assert admin.pk in avisados and editor.pk not in avisados
    assert EventoAuditoria.objects.filter(accion=acciones.SOLICITUD_FLUJO_CREADA, actor=editor).exists()
    assert cliente(editor).get(f"/api/v1/documentos/{d.pk}/").data["solicitud_flujo_pendiente"] == s["id"]


@pytest.mark.parametrize("motivo", ["", "   "])
def test_motivo_obligatorio(subir, editor, cliente, motivo):
    r = _solicitar(cliente(editor), subir("libre"), motivo=motivo)
    assert r.status_code == 400 and r.data["codigo"] == "motivo_requerido"
    assert not SolicitudCambioFlujo.objects.exists()


def test_solo_el_autor_pide_cambio_de_flujo(subir, ctx_admin, usuario, carpeta, dar_permiso, cliente):
    d = subir("libre", ctx=ctx_admin)  # S-153: su área ve el documento, pero no es suyo
    dar_permiso(usuario, carpeta, NivelAcceso.EDICION)
    r = _solicitar(cliente(usuario), d)
    assert r.status_code == 403 and r.data["codigo"] == "requiere_edicion"
    dar_permiso(usuario, carpeta, NivelAcceso.SIN_ACCESO)
    assert _solicitar(cliente(usuario), d).status_code == 404


def test_documento_firmado_no_admite_cambio(subir, firmar, editor, cliente):
    r = _solicitar(cliente(editor), firmar(subir("fes")), tipo_firma=TipoFirma.SIN_FIRMA)
    assert r.status_code == 409 and r.data["codigo"] == "documento_firmado"


def test_flujo_igual_al_actual(subir, editor, cliente):
    r = _solicitar(cliente(editor), subir("libre"), tipo_firma=TipoFirma.SIN_FIRMA)
    assert r.status_code == 400 and r.data["codigo"] == "sin_cambios"


def test_firma_solo_para_pdf(subir, editor, cliente):
    r = _solicitar(cliente(editor), subir("libre", archivo=docx()))
    assert r.status_code == 400 and r.data["codigo"] == "requiere_pdf"


def test_aprobacion_exige_aprobador_valido(subir, editor, cliente, usuario):
    d = subir("libre")
    r = _solicitar(cliente(editor), d, requiere_aprobacion=True, tipo_firma=TipoFirma.SIN_FIRMA)
    assert r.data["codigo"] == "aprobador_requerido"
    r = _solicitar(cliente(editor), d, requiere_aprobacion=True, tipo_firma=TipoFirma.SIN_FIRMA, aprobador=usuario.pk)
    assert r.data["codigo"] == "aprobador_invalido"


def test_una_sola_solicitud_pendiente(subir, editor, cliente, firmante_fea):
    d = subir("libre")
    _solicitar(cliente(editor), d)
    r = _solicitar(cliente(editor), d, tipo_firma=TipoFirma.FEA)
    assert r.status_code == 409 and r.data["codigo"] == "solicitud_pendiente"


def test_fea_asigna_al_designado(subir, editor, cliente, firmante_fea):
    r = _solicitar(cliente(editor), subir("libre"), tipo_firma=TipoFirma.FEA)
    assert r.status_code == 201 and r.data["solicitud"]["firmante"]["id"] == firmante_fea.pk


def test_fea_sin_designado_no_se_puede_proponer(subir, editor, cliente):
    r = _solicitar(cliente(editor), subir("libre"), tipo_firma=TipoFirma.FEA)
    assert r.status_code == 400 and r.data["codigo"] == "sin_firmante_fea"


def test_no_se_reasigna_firmante_por_cambio_de_flujo(subir, editor, cliente, crear_usuario):
    otro = crear_usuario(rol="FIRMANTE_FES")
    d = subir("fes")
    r = _solicitar(cliente(editor), d, requiere_aprobacion=False, firmante=otro.pk)
    assert r.status_code == 400 and r.data["codigo"] == "reasignacion_no_disponible"


# -------------------------------------------------------------- resolución --
def test_aceptar_reinicia_el_flujo_desde_vigente(subir, editor, cliente, admin, notificaciones):
    d = subir("libre")
    sid = _solicitar(cliente(editor), d).data["solicitud"]["id"]
    r = cliente(admin).post(f"{URL}{sid}/aceptar/", {"comentario": "Procede."}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["estado"] == EstadoSolicitud.ACEPTADA and r.data["resuelta_por"]["id"] == admin.pk
    d.refresh_from_db()
    assert d.estado == E.EN_REVISION  # S-148: con firma, primero aprueba el firmante
    assert _recorrido(d) == [(E.BORRADOR, E.VIGENTE), (E.VIGENTE, E.BORRADOR), (E.BORRADOR, E.EN_REVISION)]
    version = VersionDocumento.objects.get(pk=d.version_actual_id)
    assert version.requiere_aprobacion and version.aprobador_id == version.firmante_id
    assert (version.tipo_firma, version.origen_flujo, version.origen_flujo_id) == (TipoFirma.FES, "solicitud", sid)
    cambio = EventoAuditoria.objects.get(accion=acciones.FLUJO_DOCUMENTO_CAMBIADO)
    assert cambio.actor == admin and cambio.datos["motivo"] == "Lo exige el cliente."
    assert cambio.datos["antes"]["tipo_firma"] == TipoFirma.SIN_FIRMA and cambio.datos["despues"]["tipo_firma"] == "FES"
    assert (eventos.SOLICITUD_CAMBIO_FLUJO_RESUELTA, {editor.pk}) in notificaciones


def test_aceptar_quitando_la_aprobacion_lleva_a_vigente(subir, editor, cliente, aprobador):
    d = subir("aprobacion")
    sid = _solicitar(cliente(editor), d, tipo_firma=TipoFirma.SIN_FIRMA).data["solicitud"]["id"]
    r = cliente(aprobador).post(f"{URL}{sid}/aceptar/", {}, format="json")  # lo resuelve el aprobador asignado
    assert r.status_code == 200, r.data
    d.refresh_from_db()
    assert d.estado == E.VIGENTE
    assert _recorrido(d)[-2:] == [(E.EN_REVISION, E.BORRADOR), (E.BORRADOR, E.VIGENTE)]


def test_aceptar_reasignando_aprobador(subir, editor, cliente, admin, crear_usuario):
    nuevo = crear_usuario(es_aprobador=True)
    d = subir("aprobacion")
    sid = _solicitar(
        cliente(editor), d, requiere_aprobacion=True, tipo_firma=TipoFirma.SIN_FIRMA, aprobador=nuevo.pk
    ).data["solicitud"]["id"]
    cliente(admin).post(f"{URL}{sid}/aceptar/", {}, format="json")
    d.refresh_from_db()
    assert d.estado == E.EN_REVISION and d.version_actual.aprobador == nuevo


def test_rechazar_no_cambia_el_documento(subir, editor, cliente, admin, notificaciones):
    d = subir("libre")
    sid = _solicitar(cliente(editor), d).data["solicitud"]["id"]
    r = cliente(admin).post(f"{URL}{sid}/rechazar/", {"comentario": "No aplica."}, format="json")
    assert r.status_code == 200 and r.data["estado"] == EstadoSolicitud.RECHAZADA
    assert r.data["comentario_resolucion"] == "No aplica."
    d.refresh_from_db()
    assert d.estado == E.VIGENTE and d.version_actual.tipo_firma == TipoFirma.SIN_FIRMA
    assert (eventos.SOLICITUD_CAMBIO_FLUJO_RESUELTA, {editor.pk}) in notificaciones
    assert _solicitar(cliente(editor), d).status_code == 201  # puede volver a solicitar


def test_no_se_resuelve_dos_veces(subir, editor, cliente, admin):
    sid = _solicitar(cliente(editor), subir("libre")).data["solicitud"]["id"]
    cliente(admin).post(f"{URL}{sid}/rechazar/", {}, format="json")
    r = cliente(admin).post(f"{URL}{sid}/aceptar/", {}, format="json")
    assert r.status_code == 409 and r.data["codigo"] == "solicitud_resuelta"


def test_quien_puede_resolver(subir, editor, cliente, crear_usuario):
    d = subir("aprobacion")
    sid = _solicitar(cliente(editor), d, tipo_firma=TipoFirma.SIN_FIRMA).data["solicitud"]["id"]
    r = cliente(editor).post(f"{URL}{sid}/aceptar/", {}, format="json")
    assert r.status_code == 403
    otro_aprobador = crear_usuario(es_aprobador=True)
    assert cliente(otro_aprobador).post(f"{URL}{sid}/aceptar/", {}, format="json").status_code == 404


def test_admin_no_resuelve_su_propia_solicitud(subir, admin, cliente, ctx_admin, crear_usuario, settings):
    settings.SEPARACION_FUNCIONES = True
    d = subir("libre")
    s, _ = cambios.crear_solicitud(
        ctx_admin, d, requiere_aprobacion=False, tipo_firma=TipoFirma.FES, motivo="Ajuste",
        firmante=Usuario.objects.get(email="firmante@ejemplo.cl"),
    )
    r = cliente(admin).post(f"{URL}{s.pk}/aceptar/", {}, format="json")
    assert r.status_code == 403 and r.data["codigo"] == "separacion_de_funciones"
    otro_admin = crear_usuario(rol="ADMIN")
    assert cliente(otro_admin).post(f"{URL}{s.pk}/aceptar/", {}, format="json").status_code == 200


def test_version_nueva_invalida_la_solicitud(subir, editor, cliente, admin, ctx_admin):
    d = subir("libre")
    sid = _solicitar(cliente(editor), d).data["solicitud"]["id"]
    documentos.subir_nueva_version(ctx_admin, d, archivo=pdf())
    r = cliente(admin).post(f"{URL}{sid}/aceptar/", {}, format="json")
    assert r.status_code == 409 and r.data["codigo"] == "version_cambiada"


def test_firmado_mientras_estaba_pendiente(subir, firmar, editor, cliente, admin):
    d = subir("fes")
    sid = _solicitar(cliente(editor), d, tipo_firma=TipoFirma.SIN_FIRMA).data["solicitud"]["id"]
    firmar(d)
    r = cliente(admin).post(f"{URL}{sid}/aceptar/", {}, format="json")
    assert r.status_code == 409 and r.data["codigo"] == "documento_firmado"
    assert SolicitudCambioFlujo.objects.get(pk=sid).estado == EstadoSolicitud.PENDIENTE


def test_cambio_de_flujo_sin_pasar_por_solicitud_no_es_posible(subir, ctx_admin):
    from apps.documentos.estados import transicionar

    with pytest.raises(Conflicto):
        transicionar(ctx_admin, subir("libre"), E.BORRADOR)


# --------------------------------------------------------------- listado --
def test_visibilidad_de_solicitudes(subir, editor, cliente, admin, aprobador, crear_usuario):
    libre, con_aprobacion = subir("libre"), subir("aprobacion")
    _solicitar(cliente(editor), libre)
    _solicitar(cliente(editor), con_aprobacion, tipo_firma=TipoFirma.SIN_FIRMA)

    assert len(cliente(admin).get(URL).data["results"]) == 2
    assert len(cliente(editor).get(URL).data["results"]) == 2
    vistas = cliente(aprobador).get(URL).data["results"]
    assert [s["documento"]["id"] for s in vistas] == [con_aprobacion.pk] and vistas[0]["puede_resolver"] is True
    assert cliente(crear_usuario()).get(URL).data["results"] == []
    assert len(cliente(admin).get(URL, {"estado": "PENDIENTE", "documento": libre.pk}).data["results"]) == 1
