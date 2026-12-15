"""Firmante asignado por el autor y flujo sin aprobación (ajuste de requerimientos, 09/12/2026)."""

import pytest
from django.db import transaction

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.core.contexto import Contexto
from apps.core.errores import SinPermiso
from apps.documentos import services as documentos
from apps.documentos.constantes import Estado
from apps.documentos.estados import transicionar
from apps.documentos.models import VersionDocumento
from apps.documentos.tests.archivos import pdf
from apps.flujos.models import Aprobacion, TipoFirma
from apps.notificaciones import eventos

pytestmark = pytest.mark.django_db
E = Estado
URL = "/api/v1/documentos/"


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    autor = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(autor, carpeta, NivelAcceso.EDICION)
    return autor


@pytest.fixture
def otro_firmante(crear_usuario):
    return crear_usuario(rol="FIRMANTE_FES", email="otro.firmante@ejemplo.cl", nombre="Otro")


def _subir_api(c, carpeta, categoria, **extra):
    datos = {"archivo": pdf("acta.pdf"), "carpeta": carpeta.pk, "categoria": categoria.pk, **extra}
    return c.post(URL, datos, format="multipart")


def _recorrido(documento):
    return list(
        EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_ESTADO_CAMBIADO, objeto_id=str(documento.pk))
        .order_by("secuencia").values_list("datos__antes", "datos__despues")
    )


def _intentar_firmar(documento, usuario):
    with transaction.atomic():
        VersionDocumento.objects.filter(pk=documento.version_actual_id).update(firmada=True)
        return transicionar(Contexto(actor=usuario, ip="10.3.3.3"), documento, E.FIRMADO)


# ------------------------------------------------------- «Enviar a firmar a» --
def test_lista_de_firmantes_excluye_al_propio_usuario(firmante, otro_firmante, aprobador, cliente_verificado):
    r = cliente_verificado(firmante).get("/api/v1/firmantes-disponibles/")
    assert [u["id"] for u in r.data] == [otro_firmante.pk]  # ni él mismo ni quien no es Firmante autorizado


def test_fes_exige_elegir_firmante(autor, cliente, carpeta, categorias):
    r = _subir_api(cliente(autor), carpeta, categorias["fes"])
    assert r.status_code == 400 and r.data["codigo"] == "firmante_requerido"


def test_el_autor_no_puede_asignarse_como_firmante(firmante, dar_permiso, cliente_verificado, carpeta, categorias):
    dar_permiso(firmante, carpeta, NivelAcceso.EDICION)
    r = _subir_api(cliente_verificado(firmante), carpeta, categorias["fes"], firmante=firmante.pk)
    assert r.status_code == 400 and r.data["codigo"] == "firmante_es_autor"


def test_solo_firmantes_autorizados(autor, aprobador, cliente, carpeta, categorias):
    r = _subir_api(cliente(autor), carpeta, categorias["fes"], firmante=aprobador.pk)
    assert r.status_code == 400 and r.data["codigo"] == "firmante_invalido"


def test_sin_firma_no_lleva_firmante(autor, firmante, cliente, carpeta, categorias):
    r = _subir_api(cliente(autor), carpeta, categorias["libre"], firmante=firmante.pk)
    assert r.status_code == 400 and r.data["codigo"] == "firmante_no_corresponde"


def test_firmante_elegido_queda_en_la_version(autor, firmante, cliente, carpeta, categorias):
    r = _subir_api(cliente(autor), carpeta, categorias["fes"], firmante=firmante.pk)
    assert r.status_code == 201, r.data
    assert r.data["version_actual"]["flujo"]["firmante"]["id"] == firmante.pk


# ------------------------------------------------------------------- FEA --
def test_fea_asigna_automaticamente_al_designado(autor, firmante_fea, cliente, carpeta, categorias):
    r = _subir_api(cliente(autor), carpeta, categorias["fea"])
    assert r.status_code == 201, r.data
    assert r.data["estado"] == E.EN_REVISION  # S-148: primero lo aprueba el firmante
    assert r.data["version_actual"]["flujo"]["firmante"]["id"] == firmante_fea.pk
    assert r.data["version_actual"]["flujo"]["aprobador"]["id"] == firmante_fea.pk


def test_fea_no_admite_elegir_otro_firmante(autor, firmante_fea, firmante, cliente, carpeta, categorias):
    r = _subir_api(cliente(autor), carpeta, categorias["fea"], firmante=firmante.pk)
    assert r.status_code == 400 and r.data["codigo"] == "firmante_fea_automatico"


def test_fea_sin_designado_no_se_sube(autor, cliente, carpeta, categorias):
    r = _subir_api(cliente(autor), carpeta, categorias["fea"])
    assert r.status_code == 400 and r.data["codigo"] == "sin_firmante_fea"


def test_el_firmante_fea_no_firma_lo_suyo(firmante_fea, subir, ctx_de, carpeta, dar_permiso):
    dar_permiso(firmante_fea, carpeta, NivelAcceso.EDICION)
    with pytest.raises(Exception) as exc:
        subir("fea", ctx=ctx_de(firmante_fea))
    assert exc.value.codigo == "firmante_es_autor"


# ------------------------------------------------------- quién puede firmar --
def test_solo_el_firmante_asignado_puede_firmar(subir, autor, ctx_de, firmante, otro_firmante, admin):
    d = subir("fes", ctx=ctx_de(autor))
    for intruso in (otro_firmante, admin):
        with pytest.raises(SinPermiso) as exc:
            _intentar_firmar(d, intruso)
        assert exc.value.codigo == "no_es_firmante_asignado"
    d.refresh_from_db()
    assert d.estado == E.POR_FIRMAR and not d.version_actual.firmada
    assert _intentar_firmar(d, firmante).estado == E.FIRMADO


@pytest.mark.parametrize("separacion", [True, False])
def test_el_autor_nunca_firma_aunque_se_desactive_la_separacion(subir, ctx_admin, settings, separacion):
    settings.SEPARACION_FUNCIONES = separacion  # en la firma es una regla fija
    d = subir("fes")  # autor: admin (aunque figure como firmante)
    VersionDocumento.objects.filter(pk=d.version_actual_id).update(firmante=ctx_admin.actor)
    with pytest.raises(SinPermiso) as exc:
        _intentar_firmar(d, ctx_admin.actor)
    assert exc.value.codigo == "autor_no_firma"


def test_firmante_que_pierde_el_permiso_no_firma(subir, autor, ctx_de, firmante):
    d = subir("fes", ctx=ctx_de(autor))
    firmante.rol = "USUARIO"
    firmante.save()
    with pytest.raises(SinPermiso) as exc:
        _intentar_firmar(d, firmante)
    assert exc.value.codigo == "firmante_sin_permiso"


def test_detalle_indica_quien_puede_firmar(subir, autor, ctx_de, firmante, otro_firmante, dar_permiso, carpeta, cliente_verificado):
    dar_permiso(otro_firmante, carpeta, NivelAcceso.LECTURA)
    d = subir("fes", ctx=ctx_de(autor))
    assert cliente_verificado(firmante).get(f"{URL}{d.pk}/").data["puede_firmar"] is True
    r = cliente_verificado(otro_firmante).get(f"{URL}{d.pk}/")
    assert r.data["puede_firmar"] is False and "asignado" in r.data["motivo_no_puede_firmar"]


def test_por_firmar_muestra_solo_lo_asignado(subir, autor, ctx_de, firmante, otro_firmante, cliente_verificado):
    mio = subir("fes", ctx=ctx_de(autor))
    subir("fes", ctx=ctx_de(autor), firmante=otro_firmante)
    r = cliente_verificado(firmante).get("/api/v1/firmas/pendientes/")
    assert [d["id"] for d in r.data["results"]] == [mio.pk]


def test_aviso_por_firmar_solo_al_asignado(subir, autor, ctx_de, firmante, otro_firmante, monkeypatch):
    avisados = []
    monkeypatch.setattr(eventos, "notificar", lambda tipo, dest, **kw: avisados.append((tipo, {u.pk for u in dest if u})))
    subir("fes", ctx=ctx_de(autor), aprobar=False)
    assert avisados == [(eventos.DOCUMENTO_POR_APROBAR, {firmante.pk})]  # S-148: primero lo aprueba


def test_nueva_version_conserva_el_firmante(subir, autor, ctx_de, firmante):
    from apps.flujos.aprobaciones import decidir

    d = subir("fes", ctx=ctx_de(autor), aprobar=False)
    d, _ = decidir(ctx_de(firmante), d, "CAMBIOS_SOLICITADOS", "Corrige la fecha.")
    d = documentos.subir_nueva_version(ctx_de(autor), d, archivo=pdf())
    assert d.estado == E.EN_REVISION and d.version_actual.firmante == d.version_actual.aprobador == firmante


def test_el_firmante_no_sube_versiones_de_documentos_ajenos(subir, autor, ctx_de, firmante, dar_permiso, carpeta):
    """S-153: solo el autor sube nuevas versiones, así que el firmante nunca firma una versión que él subió."""
    from apps.flujos.aprobaciones import decidir

    dar_permiso(firmante, carpeta, NivelAcceso.EDICION)  # su área tiene acceso a la carpeta
    d = subir("fes", ctx=ctx_de(autor), aprobar=False)
    d, _ = decidir(ctx_de(firmante), d, "CAMBIOS_SOLICITADOS", "Corrige la fecha.")
    with pytest.raises(Exception) as exc:
        documentos.subir_nueva_version(ctx_de(firmante), d, archivo=pdf())
    assert exc.value.codigo == "requiere_edicion"


# ---------------------------------------------------------- aprobación opcional --
def test_categoria_con_firma_sin_indicar_aprobacion_no_la_exige(admin, cliente):
    r = cliente(admin).post("/api/v1/categorias/", {"nombre": "Acta", "tipo_firma": "FES"}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["categoria"]["requiere_aprobacion"] is False


@pytest.mark.parametrize("clave", ["fes", "fea"])
def test_flujo_con_firma_de_punta_a_punta(clave, autor, firmante, firmante_fea, cliente, cliente_verificado,
                                          carpeta, categorias):
    """S-148: aunque la regla no pida aprobación, el firmante asignado aprueba antes de firmar."""
    asignado = firmante if clave == "fes" else firmante_fea
    extra = {"firmante": firmante.pk} if clave == "fes" else {}
    r = _subir_api(cliente(autor), carpeta, categorias[clave], **extra)
    assert r.status_code == 201, r.data
    assert r.data["estado"] == E.EN_REVISION
    assert [p["estado"] for p in r.data["progreso"]] == [E.BORRADOR, E.EN_REVISION, E.APROBADO, E.POR_FIRMAR, E.FIRMADO]

    c = cliente_verificado(asignado)
    assert [p["id"] for p in c.get("/api/v1/aprobaciones/pendientes/").data["results"]] == [r.data["id"]]
    assert c.post(f"/api/v1/documentos/{r.data['id']}/decision/", {"decision": "aprobar"}, format="json").data["estado"] == E.POR_FIRMAR

    pendientes = cliente_verificado(asignado).get("/api/v1/firmas/pendientes/").data["results"]
    assert [p["id"] for p in pendientes] == [r.data["id"]]

    from apps.documentos.models import Documento

    d = _intentar_firmar(Documento.objects.get(pk=r.data["id"]), asignado)  # la firma real llega en la Fase 3
    assert d.estado == E.FIRMADO
    assert _recorrido(d) == [
        (E.BORRADOR, E.EN_REVISION), (E.EN_REVISION, E.APROBADO), (E.APROBADO, E.POR_FIRMAR), (E.POR_FIRMAR, E.FIRMADO),
    ]
    assert Aprobacion.objects.get().aprobador == asignado
