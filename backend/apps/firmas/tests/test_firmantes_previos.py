"""S-156/S-158: varios Firmantes FES antes del firmante final (sin orden; al final, el FEA o el FES asignado)."""

import hashlib
import io
import re

import pikepdf
import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.core.almacenamiento import almacenamiento_privado
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso
from apps.documentos import services as documentos
from apps.documentos.constantes import Estado, Visibilidad
from apps.documentos.models import Documento, VersionDocumento
from apps.documentos.tests.archivos import pdf_real
from apps.firmas import pdf as modulo_pdf
from apps.firmas.models import Firma
from apps.firmas.services import estado_integridad
from apps.flujos import aprobaciones, cambios
from apps.flujos.models import TipoFirma
from apps.notificaciones import eventos
from apps.notificaciones.models import Notificacion

pytestmark = pytest.mark.django_db
E = Estado
DOC = "/api/v1/documentos/"
SOL = "/api/v1/firmas/solicitudes/"


@pytest.fixture(autouse=True)
def _sin_espera(settings):
    settings.FIRMA_CODIGO_REENVIO_SEG = 0


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


@pytest.fixture
def previos(crear_usuario):
    return [
        crear_usuario(rol="FIRMANTE_FES", email="jefe1@ejemplo.cl", nombre="Jefa Uno"),
        crear_usuario(rol="FIRMANTE_FES", email="jefe2@ejemplo.cl", nombre="Jefe Dos"),
    ]


@pytest.fixture
def doc(subir, autor, ctx_de, firmante_fea, previos):
    return subir("fea", ctx=ctx_de(autor), archivo=pdf_real(), aprobar=False, firmantes_previos=[p.pk for p in previos])


def _recargar(documento):
    return Documento.objects.select_related("version_actual").get(pk=documento.pk)


def _codigo():
    return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)


def _firmar_fes(c, documento):
    r = c.post(f"{DOC}{documento.pk}/firma/iniciar/")
    assert r.status_code == 201, r.data
    sid = r.data["solicitud_id"]
    token = c.post(f"{SOL}{sid}/verificar/", {"codigo": _codigo()}, format="json").data["token_confirmacion"]
    r = c.post(f"{SOL}{sid}/confirmar/", {"token_confirmacion": token, "confirmo": True}, format="json")
    assert r.status_code == 201, r.data
    return r


def _pdf_firmado(base):
    with pikepdf.open(io.BytesIO(base)) as pdf:
        firma = pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Sig, Filter=pikepdf.Name("/Adobe.PPKLite"), SubFilter=pikepdf.Name("/ETSI.CAdES.detached"),
            ByteRange=pikepdf.Array([0, 10, 20, 30]), Contents=pikepdf.String(b"\x00" * 16), Name="Firmante FEA",
        ))
        campo = pdf.make_indirect(pikepdf.Dictionary(FT=pikepdf.Name.Sig, T="Firma1", V=firma))
        pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([campo]), SigFlags=3)
        salida = io.BytesIO()
        pdf.save(salida)
    return salida.getvalue()


# ------------------------------------------------------------ al subir --
def test_al_subir_lo_reciben_los_previos_y_no_el_fea(doc, previos, firmante_fea):
    doc = _recargar(doc)
    assert doc.estado == E.EN_REVISION
    assert [p.usuario_id for p in doc.version_actual.firmantes_previos.all()] == [p.pk for p in previos]
    for p in previos:
        assert doc in aprobaciones.bandeja(p)
        assert Notificacion.objects.filter(usuario=p, tipo=eventos.DOCUMENTO_POR_FIRMAR).exists()
    assert doc not in aprobaciones.bandeja(firmante_fea)
    assert not Notificacion.objects.filter(usuario=firmante_fea).exists()
    codigo, mensaje = aprobaciones.bloqueo_para_decidir(firmante_fea, doc)
    assert codigo == "firmas_previas_pendientes" and "Jefa Uno" in mensaje and "Jefe Dos" in mensaje


@pytest.mark.parametrize("caso,codigo", [
    ("categoria_sin_firma", "previos_sin_firma"),
    ("autor", "firmante_es_autor"),
    ("fea", "previo_es_firmante_final"),
    ("fes_final", "previo_es_firmante_final"),
    ("sin_perfil", "firmante_previo_invalido"),
])
def test_validaciones_al_elegir_previos(caso, codigo, subir, autor, ctx_de, firmante_fea, firmante, previos,
                                       crear_usuario):
    categoria, elegidos = "fea", [previos[0]]
    if caso == "categoria_sin_firma":
        categoria = "libre"
    elif caso == "fes_final":
        categoria, elegidos = "fes", [firmante]
    elif caso == "autor":
        elegidos = [autor]
    elif caso == "fea":
        elegidos = [firmante_fea]
    else:
        elegidos = [crear_usuario(email="comun@ejemplo.cl")]
    with pytest.raises(ErrorNegocio) as exc:
        subir(categoria, ctx=ctx_de(autor), archivo=pdf_real(), aprobar=False, firmantes_previos=[u.pk for u in elegidos])
    assert exc.value.codigo == codigo


# ---------------------------------------------------------- camino feliz --
def test_firman_en_cualquier_orden_y_al_final_el_fea(doc, previos, firmante_fea, autor, cliente_verificado, cliente,
                                                     django_capture_on_commit_callbacks):
    c1, c2 = (cliente_verificado(p) for p in previos)
    # El detalle le muestra al previo su botón FES (aunque el documento sea FEA).
    detalle = c2.get(f"{DOC}{doc.pk}/").data
    assert detalle["es_firmante_previo"] and detalle["acciones_firma"]["fes"]["habilitado"]
    assert detalle["puede_decidir"]  # puede rechazar o pedir cambios

    with django_capture_on_commit_callbacks(execute=True):
        _firmar_fes(c2, doc)  # primero el segundo: no hay orden
    doc = _recargar(doc)
    assert doc.estado == E.EN_REVISION and not doc.version_actual.firmada
    assert doc not in aprobaciones.bandeja(previos[1]) and doc in aprobaciones.bandeja(previos[0])
    assert doc not in aprobaciones.bandeja(firmante_fea)
    assert Notificacion.objects.filter(usuario=autor, tipo=eventos.FIRMA_PREVIA).exists()

    with django_capture_on_commit_callbacks(execute=True):
        _firmar_fes(c1, doc)
    doc = _recargar(doc)
    assert doc.estado == E.EN_REVISION
    assert doc in aprobaciones.bandeja(firmante_fea)
    assert Notificacion.objects.filter(usuario=firmante_fea, tipo=eventos.DOCUMENTO_POR_APROBAR).exists()

    # Las firmas quedan encadenadas: la segunda se hizo sobre el PDF que dejó la primera.
    f2, f1 = Firma.objects.filter(version=doc.version_actual).order_by("fecha")
    assert f2.firmante == previos[1] and f1.firmante == previos[0] and {f1.tipo_firma, f2.tipo_firma} == {"FES"}
    assert f2.sha256_entrada == doc.version_actual.sha256 and f1.sha256_entrada == f2.sha256_sellado
    assert doc.version_actual.sha256_sellado == f1.sha256_sellado
    assert all(estado_integridad(f)[0] for f in (f1, f2))
    assert EventoAuditoria.objects.filter(accion=acciones.FIRMA_PREVIA).count() == 2

    # El Firmante FEA revisa y firma el PDF que ya trae los dos timbres.
    c_fea = cliente_verificado(firmante_fea)
    r = c_fea.post(f"{DOC}{doc.pk}/decision/", {"decision": "aprobar"}, format="json")
    assert r.status_code in (200, 201), r.data
    descarga = c_fea.get(f"{DOC}{doc.pk}/descargar/")
    base = b"".join(descarga.streaming_content)
    assert hashlib.sha256(base).hexdigest() == f1.sha256_sellado and "con firmas previas" in descarga["Content-Disposition"]
    firmado = _pdf_firmado(base)
    r = c_fea.post(f"{DOC}{doc.pk}/firma-fea/subir/",
                   {"archivo": SimpleUploadedFile("f.pdf", firmado, content_type="application/pdf")}, format="multipart")
    assert r.status_code == 201, r.data
    doc = _recargar(doc)
    assert doc.estado == E.FIRMADO and doc.version_actual.firmada
    assert Firma.objects.filter(version=doc.version_actual).count() == 3
    final = Firma.objects.get(version=doc.version_actual, tipo_firma=TipoFirma.FEA)
    assert final.sha256_entrada == f1.sha256_sellado and estado_integridad(final)[0]


def test_el_previo_aprueba_firmando_y_puede_rechazar(doc, previos, ctx_de, autor, cliente_verificado):
    with pytest.raises(SinPermiso) as exc:
        aprobaciones.decidir(ctx_de(previos[0]), doc, "APROBADO")
    assert exc.value.codigo == "previo_aprueba_firmando"

    _firmar_fes(cliente_verificado(previos[0]), doc)
    doc, _ = aprobaciones.decidir(ctx_de(previos[1]), doc, "RECHAZADO", "No corresponde a mi área")
    assert doc.estado == E.RECHAZADO

    # Vuelve al autor: la nueva versión conserva los previos y la firman todos de nuevo.
    doc = documentos.subir_nueva_version(ctx_de(autor), _recargar(doc), archivo=pdf_real())
    doc = _recargar(doc)
    assert doc.estado == E.EN_REVISION and doc.version_actual.numero == 2
    assert [p.usuario_id for p in doc.version_actual.firmantes_previos.all()] == [p.pk for p in previos]
    assert not Firma.objects.filter(version=doc.version_actual).exists()
    assert Firma.objects.filter(version__numero=1).count() == 1  # la firma de la versión anterior se conserva
    assert all(doc in aprobaciones.bandeja(p) for p in previos)


def test_nueva_version_puede_quitar_los_previos(doc, previos, ctx_de, autor, firmante_fea):
    doc, _ = aprobaciones.decidir(ctx_de(previos[0]), doc, "CAMBIOS_SOLICITADOS", "Corrige la fecha")
    doc = documentos.subir_nueva_version(ctx_de(autor), _recargar(doc), archivo=pdf_real(), firmantes_previos=[""])
    doc = _recargar(doc)
    assert not doc.version_actual.firmantes_previos.exists()
    assert doc in aprobaciones.bandeja(firmante_fea)


def test_sin_cambio_de_flujo_despues_de_una_firma_previa(doc, previos, ctx_de, autor, firmante, cliente_verificado):
    _firmar_fes(cliente_verificado(previos[0]), doc)
    with pytest.raises(Conflicto) as exc:
        cambios.crear_solicitud(ctx_de(autor), _recargar(doc), requiere_aprobacion=False, tipo_firma=TipoFirma.FES,
                                motivo="Mejor solo FES", firmante=firmante)
    assert exc.value.codigo == "con_firmas_previas"


def test_cambio_a_fes_conserva_los_previos_salvo_el_nuevo_firmante(doc, previos, ctx_de, autor):
    # S-158: con FES también hay firmantes previos; el nuevo firmante final deja de ser previo.
    solicitud, _ = cambios.crear_solicitud(ctx_de(autor), _recargar(doc), requiere_aprobacion=False,
                                           tipo_firma=TipoFirma.FES, motivo="Basta con FES", firmante=previos[0])
    cambios.aceptar_solicitud(ctx_de(previos[0]), solicitud)
    version = VersionDocumento.objects.get(pk=_recargar(doc).version_actual_id)
    assert version.tipo_firma == TipoFirma.FES and version.firmante == previos[0]
    assert [p.usuario_id for p in version.firmantes_previos.all()] == [previos[1].pk]


# --------------------------------------------------------- S-158: con FES --
def test_documento_fes_con_varios_firmantes(subir, autor, ctx_de, firmante, previos, cliente_verificado,
                                            django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        doc = subir("fes", ctx=ctx_de(autor), archivo=pdf_real(), aprobar=False, firmante=firmante,
                    firmantes_previos=[p.pk for p in previos])
    assert all(doc in aprobaciones.bandeja(p) for p in previos)
    assert doc not in aprobaciones.bandeja(firmante)
    assert aprobaciones.bloqueo_para_decidir(firmante, doc)[0] == "firmas_previas_pendientes"

    for p in reversed(previos):  # sin orden
        with django_capture_on_commit_callbacks(execute=True):
            _firmar_fes(cliente_verificado(p), _recargar(doc))
    doc = _recargar(doc)
    assert doc.estado == E.EN_REVISION and not doc.version_actual.firmada
    assert doc in aprobaciones.bandeja(firmante)

    # El firmante FES asignado revisa y firma al final, sobre el PDF con los dos timbres.
    c = cliente_verificado(firmante)
    r = c.post(f"{DOC}{doc.pk}/decision/", {"decision": "aprobar"}, format="json")
    assert r.status_code in (200, 201), r.data
    assert _recargar(doc).estado == E.POR_FIRMAR
    _firmar_fes(c, doc)
    doc = _recargar(doc)
    assert doc.estado == E.FIRMADO and doc.version_actual.firmada
    firmas = list(Firma.objects.filter(version=doc.version_actual).order_by("fecha"))
    assert [f.firmante for f in firmas] == [previos[1], previos[0], firmante]
    assert firmas[2].sha256_entrada == firmas[1].sha256_sellado
    assert doc.version_actual.sha256_sellado == firmas[2].sha256_sellado
    assert all(estado_integridad(f)[0] for f in firmas)
    # Ningún timbre se superpone con otro ni queda bajo las 3 leyendas.
    zonas = [f.zona_timbre for f in firmas]
    franja = modulo_pdf.franja_leyendas(3)
    assert all(z["y"] >= franja for z in zonas)
    for i, a in enumerate(zonas):
        for b in zonas[i + 1:]:
            assert (a["x"] + a["ancho"] <= b["x"] or b["x"] + b["ancho"] <= a["x"]
                    or a["y"] + a["alto"] <= b["y"] or b["y"] + b["alto"] <= a["y"])


def test_el_previo_ve_el_documento_restringido(subir, autor, ctx_de, firmante_fea, previos, cliente):
    doc = subir("fea", ctx=ctx_de(autor), archivo=pdf_real(), aprobar=False, visibilidad=Visibilidad.RESTRINGIDO,
                firmantes_previos=[previos[0].pk])
    assert cliente(previos[0]).get(f"{DOC}{doc.pk}/").status_code == 200
    assert cliente(previos[1]).get(f"{DOC}{doc.pk}/").status_code == 404


def test_api_subida_con_previos(autor, previos, firmante_fea, carpeta, categorias, cliente):
    r = cliente(autor).post(DOC, {
        "archivo": SimpleUploadedFile("oficio.pdf", pdf_real().read(), content_type="application/pdf"),
        "carpeta": carpeta.pk, "categoria": categorias["fea"].pk,
        "firmantes_previos": [previos[1].pk, previos[0].pk],
    }, format="multipart")
    assert r.status_code == 201, r.data
    previos_resp = r.data["version_actual"]["flujo"]["firmantes_previos"]
    assert [p["usuario"]["id"] for p in previos_resp] == [previos[1].pk, previos[0].pk]
    assert not any(p["firmado"] for p in previos_resp)


def test_timbres_previos_no_se_superponen():
    base = pdf_real().read()
    z0, z1, z2 = (modulo_pdf.zona_timbre_previo(base, i, 3) for i in range(3))
    # Ninguna leyenda (apiladas al pie, una por firma) puede tapar un timbre.
    assert all(z["y"] >= modulo_pdf.franja_leyendas(3) for z in (z0, z1, z2))
    assert z0["pagina"] == z1["pagina"] == z2["pagina"]
    assert z1["x"] > z0["x"] + z0["ancho"] - 1  # al lado
    assert z2["y"] > z0["y"] + z0["alto"] - 1  # fila de arriba


def test_timbre_movido_no_puede_ir_sobre_las_leyendas(doc, previos, cliente_verificado):
    c = cliente_verificado(previos[0])
    vista = c.get(f"{DOC}{doc.pk}/firma/timbre/").data
    assert vista["y_minima"] == modulo_pdf.franja_leyendas(2) and vista["zona"]["y"] >= vista["y_minima"]
    r = c.post(f"{DOC}{doc.pk}/firma/iniciar/")
    sid = r.data["solicitud_id"]
    token = c.post(f"{SOL}{sid}/verificar/", {"codigo": _codigo()}, format="json").data["token_confirmacion"]
    r = c.post(f"{SOL}{sid}/confirmar/", {"token_confirmacion": token, "confirmo": True,
                                           "timbre": {"pagina": 0, "x": 50, "y": 10}}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "timbre_invalido"
