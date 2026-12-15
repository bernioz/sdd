import pytest
from django.db import DatabaseError, connection, transaction

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.core.errores import ErrorNegocio
from apps.documentos import services
from apps.documentos.constantes import Estado
from apps.documentos.models import VersionDocumento, VersionInmutable
from apps.flujos import services as flujos
from apps.flujos.models import TipoFirma

from .archivos import PDF, docx, pdf

pytestmark = pytest.mark.django_db
E = Estado


def _sql(sentencia, params=None):
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute(sentencia, params or [])


@pytest.fixture
def firmado(subir, firmar):
    documento = firmar(subir("fes"))
    return documento, VersionDocumento.objects.get(pk=documento.version_actual_id)


# ------------------------------------------------- trigger de PostgreSQL (RN-06)
@pytest.mark.parametrize(
    "sentencia",
    [
        "UPDATE documentos_versiondocumento SET nota_cambios = 'manipulada' WHERE id = %s",
        "UPDATE documentos_versiondocumento SET sha256 = repeat('0', 64) WHERE id = %s",
        "UPDATE documentos_versiondocumento SET firmada = false WHERE id = %s",
    ],
)
def test_trigger_impide_modificar_version_firmada(firmado, sentencia):
    _, version = firmado
    with pytest.raises(DatabaseError, match="firmada y es inmutable"):
        _sql(sentencia, [version.pk])
    version.refresh_from_db()
    assert version.firmada and version.nota_cambios == ""


def test_trigger_impide_eliminar_version_firmada(firmado):
    _, version = firmado
    _sql("UPDATE documentos_documento SET version_actual_id = NULL")  # quita la FK que lo impediría de todos modos
    with pytest.raises(DatabaseError, match="no se puede eliminar"):
        _sql("DELETE FROM documentos_versiondocumento WHERE id = %s", [version.pk])
    assert VersionDocumento.objects.filter(pk=version.pk).exists()


def test_trigger_impide_vaciar_tabla_con_versiones_firmadas(firmado):
    with pytest.raises(DatabaseError, match="versiones firmadas"):
        _sql("TRUNCATE documentos_versiondocumento CASCADE")


def test_trigger_impide_cambiar_contenido_de_version_no_firmada(subir):
    version = subir("libre").version_actual
    with pytest.raises(DatabaseError, match="contenido de una versión"):
        _sql("UPDATE documentos_versiondocumento SET archivo = 'otro' WHERE id = %s", [version.pk])


def test_trigger_permite_firmar_una_version(subir):
    version = subir("fes").version_actual
    _sql("UPDATE documentos_versiondocumento SET firmada = true, sha256_sellado = 'abc' WHERE id = %s", [version.pk])
    version.refresh_from_db()
    assert version.firmada


# ------------------------------------------------------- bloqueo en la aplicación
def test_aplicacion_impide_modificar_o_eliminar_version_firmada(firmado):
    _, version = firmado
    version.nota_cambios = "cambio"
    with pytest.raises(VersionInmutable):
        version.save()
    with pytest.raises(VersionInmutable):
        version.delete()
    with pytest.raises(VersionInmutable):
        VersionDocumento.objects.filter(pk=version.pk).update(nota_cambios="x")
    with pytest.raises(VersionInmutable):
        VersionDocumento.objects.filter(pk=version.pk).delete()


def test_aplicacion_impide_cambiar_contenido(subir):
    version = VersionDocumento.objects.get(pk=subir("libre").version_actual_id)
    version.sha256 = "0" * 64
    with pytest.raises(VersionInmutable):
        version.save()
    with pytest.raises(VersionInmutable):
        VersionDocumento.objects.filter(pk=version.pk).update(archivo="otro")


# ------------------------------------------------------------- nuevas versiones
def test_nueva_version_de_firmado_conserva_la_firmada_y_reinicia_el_flujo(firmado, ctx_admin, admin, cliente):
    documento, v1 = firmado
    documento = services.subir_nueva_version(ctx_admin, documento, archivo=pdf(contenido=PDF + b"v2"), nota_cambios="Corrección")
    assert documento.estado == E.EN_REVISION  # RN-05: el flujo se reinicia (S-148: primero la aprobación)
    assert documento.version_actual.numero == 2 and not documento.version_actual.firmada
    v1.refresh_from_db()
    assert v1.firmada and v1.sha256 == VersionDocumento.objects.get(pk=v1.pk).sha256

    recorrido = list(
        EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_ESTADO_CAMBIADO).order_by("-secuencia")[:2]
        .values_list("datos__antes", "datos__despues")
    )
    assert recorrido == [(E.BORRADOR, E.EN_REVISION), (E.FIRMADO, E.BORRADOR)]

    # La versión firmada sigue disponible y con su contenido original.
    r = cliente(admin).get(f"/api/v1/documentos/{documento.pk}/versiones/1/descargar/")
    assert r.status_code == 200 and b"".join(r.streaming_content) == PDF
    versiones = cliente(admin).get(f"/api/v1/documentos/{documento.pk}/versiones/").data
    assert [(v["numero"], v["firmada"], v["es_actual"]) for v in versiones] == [(2, False, True), (1, True, False)]


def test_nueva_version_reinicia_aprobacion(subir, ctx_admin):
    from apps.documentos.estados import transicionar

    documento = subir("aprobacion")
    documento = transicionar(ctx_admin, documento, E.CAMBIOS_SOLICITADOS, motivo="Corrige la sección 3")
    documento = services.subir_nueva_version(ctx_admin, documento, archivo=pdf())
    assert documento.estado == E.EN_REVISION
    assert documento.version_actual.numero == 2


@pytest.mark.parametrize("categoria", ["aprobacion", "fes"])
def test_no_hay_nueva_version_en_revision_ni_por_firmar(subir, ctx_admin, categoria):
    documento = subir(categoria)
    with pytest.raises(ErrorNegocio) as exc:
        services.subir_nueva_version(ctx_admin, documento, archivo=pdf())
    assert exc.value.codigo == "nueva_version_no_permitida" and exc.value.status_code == 409
    assert documento.versiones.count() == 1


def test_nueva_version_toma_las_reglas_vigentes(subir, ctx_admin, categorias, aprobador):
    documento = subir("libre")
    flujos.actualizar_categoria(ctx_admin, categorias["libre"], requiere_aprobacion=True, aprobador=aprobador)
    documento.refresh_from_db()
    assert documento.estado == E.VIGENTE  # el cambio de regla no afecta lo ya subido
    assert documento.version_actual.requiere_aprobacion is False

    documento = services.subir_nueva_version(ctx_admin, documento, archivo=pdf())
    assert documento.estado == E.EN_REVISION
    assert documento.version_actual.requiere_aprobacion is True
    assert documento.versiones.get(numero=1).requiere_aprobacion is False


def test_nueva_version_de_categoria_con_firma_exige_pdf(subir, ctx_admin, firmar):
    documento = firmar(subir("fes"))
    with pytest.raises(ErrorNegocio) as exc:
        services.subir_nueva_version(ctx_admin, documento, archivo=docx())
    assert exc.value.codigo == "requiere_pdf"


def test_categoria_sin_firma_acepta_otros_formatos(subir):
    documento = subir("libre", archivo=docx())
    assert documento.version_actual.extension == "docx"


def test_tipo_de_firma_es_un_campo_preparado_para_fea(subir, categorias, ctx_admin, firmante_fea):
    flujos.actualizar_categoria(ctx_admin, categorias["fes"], tipo_firma=TipoFirma.FEA)
    documento = subir("fes", firmante=None)
    assert documento.estado == E.POR_FIRMAR and documento.version_actual.tipo_firma == TipoFirma.FEA
    assert documento.version_actual.firmante == firmante_fea
