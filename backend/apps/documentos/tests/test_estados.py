import datetime

import pytest
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.core.errores import Conflicto
from apps.documentos.constantes import TRANSICIONES, Estado
from apps.documentos.estados import transicionar
from apps.documentos.models import Documento, EstadoProtegido

pytestmark = pytest.mark.django_db
E = Estado


def test_tabla_de_transiciones_es_la_de_la_seccion_4():
    assert TRANSICIONES == {
        E.BORRADOR: {E.EN_REVISION, E.POR_FIRMAR, E.VIGENTE},
        E.EN_REVISION: {E.APROBADO, E.RECHAZADO, E.CAMBIOS_SOLICITADOS},
        E.CAMBIOS_SOLICITADOS: {E.BORRADOR},
        E.RECHAZADO: {E.BORRADOR},
        E.APROBADO: {E.VIGENTE, E.POR_FIRMAR},
        E.VIGENTE: {E.VENCIDO, E.BORRADOR},
        E.POR_FIRMAR: {E.FIRMADO},
        E.FIRMADO: {E.VENCIDO, E.BORRADOR},
        E.VENCIDO: {E.BORRADOR},
    }


@pytest.mark.parametrize(
    "categoria, esperado",
    [("libre", E.VIGENTE), ("aprobacion", E.EN_REVISION), ("fes", E.EN_REVISION), ("aprobacion_fes", E.EN_REVISION)],
)
def test_al_subir_el_sistema_aplica_el_flujo(subir, categoria, esperado):
    documento = subir(categoria, aprobar=False)  # S-148: con firma, primero la aprobación del firmante
    assert documento.estado == esperado
    evento = EventoAuditoria.objects.get(accion=acciones.DOCUMENTO_ESTADO_CAMBIADO, objeto_id=str(documento.pk))
    assert evento.datos["antes"] == E.BORRADOR and evento.datos["despues"] == esperado


def test_camino_completo_con_aprobacion_y_firma(subir, ctx_admin, firmar):
    d = subir("aprobacion_fes", aprobar=False)
    d = transicionar(ctx_admin, d, E.APROBADO)
    with pytest.raises(Conflicto, match="requiere firma"):
        transicionar(ctx_admin, d, E.VIGENTE)
    d = transicionar(ctx_admin, d, E.POR_FIRMAR)
    d = firmar(d)
    assert d.estado == E.FIRMADO
    recorrido = list(
        EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_ESTADO_CAMBIADO).order_by("secuencia")
        .values_list("datos__antes", "datos__despues")
    )
    assert recorrido == [
        (E.BORRADOR, E.EN_REVISION), (E.EN_REVISION, E.APROBADO), (E.APROBADO, E.POR_FIRMAR),
        (E.POR_FIRMAR, E.FIRMADO),
    ]


@pytest.mark.parametrize(
    "origen, destino",
    [(o, d) for o in E for d in E if d not in TRANSICIONES[o]],
)
def test_transiciones_no_permitidas(subir, ctx_admin, forzar_estado, origen, destino):
    documento = forzar_estado(subir("libre"), origen)
    with pytest.raises(Conflicto) as exc:
        transicionar(ctx_admin, documento, destino)
    assert exc.value.codigo == "transicion_invalida"
    assert Documento.objects.get(pk=documento.pk).estado == origen


@pytest.mark.parametrize(
    "categoria, destino",
    [("aprobacion", E.VIGENTE), ("aprobacion", E.POR_FIRMAR), ("libre", E.EN_REVISION), ("fes", E.VIGENTE),
     ("libre", E.POR_FIRMAR)],
)
def test_el_flujo_de_la_categoria_no_se_puede_saltar(subir, ctx_admin, forzar_estado, categoria, destino):
    documento = forzar_estado(subir(categoria), E.BORRADOR)
    with pytest.raises(Conflicto):
        transicionar(ctx_admin, documento, destino)


@pytest.mark.parametrize("destino", [E.RECHAZADO, E.CAMBIOS_SOLICITADOS])
def test_rechazo_y_cambios_exigen_comentario(subir, ctx_admin, destino):
    documento = subir("aprobacion")
    with pytest.raises(Conflicto, match="comentario"):
        transicionar(ctx_admin, documento, destino, motivo="   ")
    documento = transicionar(ctx_admin, documento, destino, motivo="Falta el anexo 2")
    assert documento.estado == destino


def test_firmado_exige_version_firmada(subir, firmante, ctx_de):
    with pytest.raises(Conflicto, match="no está firmada"):
        transicionar(ctx_de(firmante), subir("fes"), E.FIRMADO)


def test_volver_a_borrador_solo_con_nueva_version(subir, ctx_admin):
    with pytest.raises(Conflicto, match="nueva versión"):
        transicionar(ctx_admin, subir("libre"), E.BORRADOR)


def test_vencido_solo_al_cumplirse_la_fecha(subir, ctx_admin):
    manana = timezone.localdate() + datetime.timedelta(days=1)
    documento = subir("libre", fecha_vencimiento=manana)
    with pytest.raises(Conflicto, match="vencimiento"):
        transicionar(ctx_admin, documento, E.VENCIDO)
    Documento.objects.filter(pk=documento.pk).update(fecha_vencimiento=timezone.localdate())
    assert transicionar(ctx_admin, documento, E.VENCIDO).estado == E.VENCIDO


# --------------------------------------- el estado no cambia por otros caminos --
def test_estado_no_se_cambia_con_save(subir):
    documento = subir("aprobacion")
    documento.estado = E.VIGENTE
    with pytest.raises(EstadoProtegido):
        documento.save()


def test_estado_no_se_cambia_con_update(subir):
    documento = subir("aprobacion")
    with pytest.raises(EstadoProtegido):
        Documento.objects.filter(pk=documento.pk).update(estado=E.VIGENTE)


def test_documento_nuevo_nace_en_borrador(carpeta, categorias, admin):
    with pytest.raises(EstadoProtegido):
        Documento(titulo="x", carpeta=carpeta, categoria=categorias["libre"], autor=admin, estado=E.VIGENTE).save()


def test_la_api_ignora_estado_y_flujo_enviados_por_el_usuario(admin, cliente, carpeta, categorias):
    from .archivos import pdf

    r = cliente(admin).post("/api/v1/documentos/", {
        "archivo": pdf(), "carpeta": carpeta.pk, "categoria": categorias["aprobacion"].pk,
        "estado": "VIGENTE", "requiere_aprobacion": "false", "tipo_firma": "SIN_FIRMA",
    }, format="multipart")
    assert r.status_code == 201, r.data
    assert r.data["estado"] == "EN_REVISION"
    assert r.data["version_actual"]["flujo"]["requiere_aprobacion"] is True

    r = cliente(admin).patch(f"/api/v1/documentos/{r.data['id']}/", {"estado": "VIGENTE"}, format="json")
    assert Documento.objects.get().estado == E.EN_REVISION
