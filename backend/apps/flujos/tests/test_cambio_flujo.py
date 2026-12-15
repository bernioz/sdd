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
    # S-155: se avisa a quien se deriva el documento (el firmante propuesto), no a los administradores.
    assert avisados == {Usuario.objects.get(email="firmante@ejemplo.cl").pk}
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


def test_se_puede_derivar_a_otro_firmante(subir, editor, cliente, crear_usuario):
    """S-155: el cambio de flujo puede reasignar el firmante; lo resuelve la persona a quien se deriva."""
    otro = crear_usuario(rol="FIRMANTE_FES")
    d = subir("fes")
    r = _solicitar(cliente(editor), d, requiere_aprobacion=False, firmante=otro.pk)
    assert r.status_code == 201, r.data
    sid = r.data["solicitud"]["id"]
    actual = Usuario.objects.get(email="firmante@ejemplo.cl")
    assert cliente(actual).post(f"{URL}{sid}/aceptar/", {}, format="json").status_code == 403
    assert cliente(otro).post(f"{URL}{sid}/aceptar/", {}, format="json").status_code == 200
    d.refresh_from_db()
    assert d.estado == E.EN_REVISION and d.version_actual.firmante == d.version_actual.aprobador == otro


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


def test_no_se_firma_mientras_hay_un_cambio_pendiente(subir, firmar, editor, cliente):
    """S-155: el documento sigue en la bandeja del firmante, pero no se firma hasta resolver el cambio."""
    d = subir("fes")
    _solicitar(cliente(editor), d, tipo_firma=TipoFirma.SIN_FIRMA)
    with pytest.raises(Exception) as exc:
        firmar(d)
    assert getattr(exc.value, "codigo", "") == "solicitud_flujo_pendiente"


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


# ------------------------------------------------- desde la revisión (S-155) --
def _decidir(c, documento, decision="aprobar", comentario=""):
    return c.post(f"/api/v1/documentos/{documento.pk}/decision/", {"decision": decision, "comentario": comentario},
                  format="json")


def test_quien_revisa_deriva_a_fea_y_decide_el_firmante_fea(subir, cliente, firmante, firmante_fea, notificaciones):
    d = subir("fes", aprobar=False)  # En revisión, esperando al firmante FES
    c = cliente(firmante)
    assert c.get(f"/api/v1/documentos/{d.pk}/").data["puede_solicitar_cambio_flujo"] is True
    r = _solicitar(c, d, tipo_firma=TipoFirma.FEA, motivo="Este contrato exige firma avanzada.")
    assert r.status_code == 201, r.data
    sid = r.data["solicitud"]["id"]
    avisados = next(n[1] for n in notificaciones if n[0] == eventos.SOLICITUD_CAMBIO_FLUJO)
    assert avisados == {firmante_fea.pk}

    # Sigue en su bandeja, marcado, pero no puede decidir hasta que se resuelva.
    fila = next(x for x in c.get("/api/v1/aprobaciones/pendientes/").data["results"] if x["id"] == d.pk)
    assert fila["puede_decidir"] is False and fila["cambio_flujo_pendiente"]["destino"]["id"] == firmante_fea.pk
    r = _decidir(c, d)
    assert r.status_code in (403, 409) and r.data["codigo"] == "solicitud_flujo_pendiente"

    # Quien lo pidió no lo resuelve; lo resuelve el Firmante FEA, que lo ve en sus pendientes.
    assert cliente(firmante).post(f"{URL}{sid}/aceptar/", {}, format="json").status_code == 403
    c_fea = cliente(firmante_fea)
    assert c_fea.get("/api/v1/panel/").data["cambios_flujo"] == 1
    assert [s["id"] for s in c_fea.get(URL).data["results"]] == [sid]
    r = c_fea.post(f"{URL}{sid}/aceptar/", {"comentario": "Corresponde."}, format="json")
    assert r.status_code == 200, r.data
    d.refresh_from_db()
    v = d.version_actual
    assert d.estado == E.EN_REVISION and v.tipo_firma == TipoFirma.FEA and v.firmante == v.aprobador == firmante_fea


def test_rechazado_el_cambio_quien_revisa_sigue_decidiendo(subir, cliente, firmante, firmante_fea):
    d = subir("fes", aprobar=False)
    sid = _solicitar(cliente(firmante), d, tipo_firma=TipoFirma.FEA).data["solicitud"]["id"]
    assert cliente(firmante_fea).post(f"{URL}{sid}/rechazar/", {"comentario": "No aplica."}, format="json").status_code == 200
    assert _decidir(cliente(firmante), d).status_code == 200


def test_desde_la_revision_no_se_quita_la_firma(subir, cliente, firmante):
    d = subir("fes", aprobar=False)
    r = _solicitar(cliente(firmante), d, tipo_firma=TipoFirma.SIN_FIRMA)
    assert r.status_code == 400 and r.data["codigo"] == "revision_requiere_firma"


def test_si_se_deriva_a_si_mismo_se_aplica_de_inmediato(subir, cliente, firmante_fea, carpeta, dar_permiso):
    d = subir("fes", firmante=firmante_fea, aprobar=False)  # el Firmante FEA también firma FES
    r = _solicitar(cliente(firmante_fea), d, tipo_firma=TipoFirma.FEA, motivo="Debe ir con FEA.")
    assert r.status_code == 201 and r.data["solicitud"]["estado"] == EstadoSolicitud.ACEPTADA
    d.refresh_from_db()
    assert d.version_actual.tipo_firma == TipoFirma.FEA and d.estado == E.EN_REVISION


def test_solo_el_autor_o_quien_revisa_pueden_pedirlo(subir, cliente, crear_usuario):
    d = subir("fes", aprobar=False)
    otro = crear_usuario(rol="FIRMANTE_FES")  # ve lo público, pero no tiene el documento
    r = _solicitar(cliente(otro), d, tipo_firma=TipoFirma.FEA)
    assert r.status_code == 403


def test_el_destino_puede_leer_un_restringido_mientras_decide(subir, cliente, firmante, crear_usuario):
    otro = crear_usuario(rol="FIRMANTE_FES")
    d = subir("fes", aprobar=False, visibilidad="RESTRINGIDO")
    assert cliente(otro).get(f"/api/v1/documentos/{d.pk}/").status_code == 404
    _solicitar(cliente(firmante), d, firmante=otro.pk, motivo="Lo firma el jefe del área.")
    assert cliente(otro).get(f"/api/v1/documentos/{d.pk}/").status_code == 200


def test_firmante_fes_deriva_aunque_el_flujo_actual_muestre_su_aprobacion(subir, cliente, firmante, crear_usuario):
    """Regresión: el flujo actual dice «con aprobación de <firmante>» (S-148) y el firmante FES no tiene el
    permiso Aprobador; al reenviarlo en la propuesta no debe exigírselo."""
    otro = crear_usuario(rol="FIRMANTE_FES")
    d = subir("fes", aprobar=False)
    r = _solicitar(cliente(firmante), d, requiere_aprobacion=True, aprobador=firmante.pk, firmante=otro.pk)
    assert r.status_code == 201, r.data
    assert cliente(otro).post(f"{URL}{r.data['solicitud']['id']}/aceptar/", {}, format="json").status_code == 200
