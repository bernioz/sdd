import hashlib
import os
import stat
from pathlib import Path

import pytest
from django.conf import settings

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas import services as carpetas
from apps.core.almacenamiento import almacenamiento_privado
from apps.core.antivirus import ResultadoEscaneo
from apps.documentos import services
from apps.documentos.estados import transicionar
from apps.documentos.constantes import Estado
from apps.documentos.models import Documento, VersionDocumento
from apps.flujos import services as flujos
from apps.flujos.models import TipoFirma

from .archivos import PDF, archivo, docx, pdf

pytestmark = pytest.mark.django_db
URL = "/api/v1/documentos/"


def _archivos_guardados():
    raiz = Path(settings.ALMACENAMIENTO_PRIVADO_DIR)
    return [p for p in raiz.rglob("*") if p.is_file()] if raiz.exists() else []


def _subir_api(c, carpeta, categoria, f=None, **extra):
    datos = {"archivo": f or pdf("Contrato arriendo.pdf"), "carpeta": carpeta.pk, "categoria": categoria.pk, **extra}
    return c.post(URL, datos, format="multipart")


# ----------------------------------------------------------------- subida (CU-01)
def test_subida_completa(admin, cliente, carpeta, categorias):
    r = _subir_api(cliente(admin), carpeta, categorias["aprobacion"], etiquetas=["Legal", " arriendo ", "legal"],
                   visibilidad="RESTRINGIDO")
    assert r.status_code == 201, r.data
    d = r.data
    assert d["titulo"] == "Contrato arriendo"  # por defecto, el nombre del archivo
    assert d["etiquetas"] == ["legal", "arriendo"]
    assert d["estado"] == "EN_REVISION" and d["numero_version"] == 1
    assert d["version_actual"]["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert d["version_actual"]["flujo"]["origen"] == "categoria"
    assert [p["situacion"] for p in d["progreso"]] == ["completado", "actual", "pendiente", "pendiente"]
    assert d["mi_nivel_acceso"] == "EDICION"

    acciones_doc = list(
        EventoAuditoria.objects.filter(objeto_id=str(d["id"]), objeto_tipo="documentos.documento")
        .order_by("secuencia").values_list("accion", flat=True)
    )
    assert acciones_doc == [acciones.DOCUMENTO_CREADO, acciones.DOCUMENTO_ESTADO_CAMBIADO]


def test_archivo_se_guarda_fuera_de_lo_publico_y_sin_url(subir, admin, cliente):
    version = subir("libre").version_actual
    ruta = Path(almacenamiento_privado().path(version.archivo.name))
    assert ruta.is_file() and ruta.read_bytes() == PDF
    assert Path(settings.ALMACENAMIENTO_PRIVADO_DIR) in ruta.parents
    assert not ruta.suffix and "documento" not in ruta.name  # nombre aleatorio, sin extensión
    assert not os.stat(ruta).st_mode & stat.S_IWRITE  # solo lectura
    with pytest.raises(NotImplementedError):
        almacenamiento_privado().url(version.archivo.name)
    # Ninguna ruta del servidor expone el almacenamiento privado.
    c = cliente(admin)
    for intento in (f"/{version.archivo.name}", f"/media/{version.archivo.name}", f"/almacenamiento_privado/{version.archivo.name}"):
        assert c.get(intento).status_code == 404


def test_archivo_invalido_no_deja_rastro(admin, cliente, carpeta, categorias):
    r = _subir_api(cliente(admin), carpeta, categorias["libre"], archivo("factura.pdf", b"MZ ejecutable"))
    assert r.status_code == 400 and r.data["codigo"] == "tipo_no_coincide"
    assert "no corresponde" in r.data["mensaje"]
    assert not Documento.objects.exists() and _archivos_guardados() == []


def test_si_la_operacion_falla_no_quedan_archivos_huerfanos(subir, monkeypatch):
    def falla(*args, **kwargs):
        raise RuntimeError("falla simulada")

    monkeypatch.setattr(services, "aplicar_flujo", falla)
    with pytest.raises(RuntimeError):
        subir("libre")
    assert not Documento.objects.exists() and _archivos_guardados() == []


class AntivirusQueDetecta:
    def escanear(self, archivo):
        return ResultadoEscaneo(limpio=False, detalle="EICAR-Test-Signature")


def test_antivirus_bloquea_y_se_audita(settings, subir):
    settings.ANTIVIRUS_BACKEND = f"{__name__}.AntivirusQueDetecta"
    with pytest.raises(services.ErrorNegocio) as exc:
        subir("libre")
    assert exc.value.codigo == "archivo_infectado"
    assert not Documento.objects.exists()
    assert EventoAuditoria.objects.get(accion=acciones.ARCHIVO_RECHAZADO).datos["detalle"] == "EICAR-Test-Signature"


def test_categoria_con_firma_rechaza_no_pdf(admin, cliente, carpeta, categorias):
    r = _subir_api(cliente(admin), carpeta, categorias["fes"], docx())
    assert r.status_code == 400 and r.data["codigo"] == "requiere_pdf"


def test_categoria_inactiva(ctx_admin, subir, categorias):
    flujos.actualizar_categoria(ctx_admin, categorias["libre"], activa=False)
    with pytest.raises(services.ErrorNegocio) as exc:
        subir("libre")
    assert exc.value.codigo == "categoria_inactiva"


def test_vencimiento_debe_ser_futuro(subir):
    import datetime

    with pytest.raises(services.ErrorNegocio) as exc:
        subir("libre", fecha_vencimiento=datetime.date(2020, 1, 1))
    assert exc.value.codigo == "vencimiento_invalido"


# ------------------------------------------- reglas de categoría vs carpeta (RN-02)
def test_sin_regla_en_categoria_ni_carpeta_se_rechaza(subir):
    with pytest.raises(services.ErrorNegocio) as exc:
        subir("sin_regla")
    assert exc.value.codigo == "sin_regla_de_flujo"


def test_regla_de_carpeta_se_hereda(subir, ctx_admin, carpeta):
    sub = carpetas.crear_carpeta(ctx_admin, nombre="2026", padre=carpeta)
    flujos.definir_regla_carpeta(ctx_admin, carpeta, requiere_aprobacion=False, tipo_firma=TipoFirma.FES)
    documento = subir("sin_regla", carpeta_destino=sub)
    assert documento.estado == Estado.POR_FIRMAR
    assert (documento.version_actual.origen_flujo, documento.version_actual.origen_flujo_id) == ("carpeta", carpeta.pk)


def test_regla_de_categoria_prevalece_sobre_la_de_carpeta(subir, ctx_admin, carpeta):
    flujos.definir_regla_carpeta(ctx_admin, carpeta, requiere_aprobacion=False, tipo_firma=TipoFirma.FES)
    documento = subir("libre")
    assert documento.estado == Estado.VIGENTE and documento.version_actual.origen_flujo == "categoria"


def test_aprobador_desactivado_impide_subir(subir, ctx_admin, aprobador):
    from apps.usuarios import services as usuarios

    usuarios.desactivar_usuario(ctx_admin, aprobador)
    with pytest.raises(services.ErrorNegocio) as exc:
        subir("aprobacion")
    assert exc.value.codigo == "aprobador_no_disponible"


# ------------------------------------------------------------- descarga (regla 8)
def test_descarga_controlada_y_registrada(admin, cliente, subir):
    documento = subir("libre")
    r = cliente(admin).get(f"{URL}{documento.pk}/descargar/", REMOTE_ADDR="192.168.1.50")
    assert r.status_code == 200
    assert b"".join(r.streaming_content) == PDF
    assert r["Content-Type"] == "application/pdf"
    assert r["Content-Disposition"].startswith("attachment") and "documento.pdf" in r["Content-Disposition"]
    assert r["X-Content-Type-Options"] == "nosniff"
    assert r["Cache-Control"] == "private, no-store"
    evento = EventoAuditoria.objects.get(accion=acciones.DOCUMENTO_DESCARGADO)
    assert (evento.actor, evento.ip, evento.datos["version"], evento.datos["modo"]) == (admin, "192.168.1.50", 1, "descarga")


def test_vista_previa_solo_pdf_e_imagenes(admin, cliente, subir):
    documento = subir("libre")
    r = cliente(admin).get(f"{URL}{documento.pk}/versiones/1/vista-previa/")
    assert r.status_code == 200 and r["Content-Disposition"].startswith("inline")
    otro = subir("libre", archivo=docx())
    r = cliente(admin).get(f"{URL}{otro.pk}/versiones/1/vista-previa/")
    assert r.status_code == 400 and r.data["codigo"] == "vista_previa_no_disponible"


def test_version_inexistente(admin, cliente, subir):
    documento = subir("libre")
    assert cliente(admin).get(f"{URL}{documento.pk}/versiones/9/descargar/").status_code == 404


def test_verificar_integridad_detecta_archivo_alterado(admin, cliente, subir):
    documento = subir("libre")
    c = cliente(admin)
    r = c.get(f"{URL}{documento.pk}/versiones/1/integridad/")
    assert r.data["integro"] is True and r.data["resultado"] == "Íntegro"

    ruta = almacenamiento_privado().path(documento.version_actual.archivo.name)
    os.chmod(ruta, stat.S_IREAD | stat.S_IWRITE)
    Path(ruta).write_bytes(PDF + b"alterado")
    r = c.get(f"{URL}{documento.pk}/versiones/1/integridad/")
    assert r.data["integro"] is False and r.data["resultado"] == "Alterado"


# ------------------------------------------------------- edición de metadatos
def test_editar_metadatos_y_auditar(admin, cliente, subir):
    documento = subir("libre")
    r = cliente(admin).patch(f"{URL}{documento.pk}/", {"titulo": "Nuevo título", "etiquetas": ["RRHH"]}, format="json")
    assert r.status_code == 200 and r.data["titulo"] == "Nuevo título" and r.data["etiquetas"] == ["rrhh"]
    evento = EventoAuditoria.objects.get(accion=acciones.DOCUMENTO_ACTUALIZADO)
    assert evento.datos["cambios"]["titulo"] == {"antes": "documento", "despues": "Nuevo título"}


@pytest.mark.parametrize("categoria", ["aprobacion", "fes"])
def test_metadatos_bloqueados_en_curso(admin, cliente, subir, categoria):
    documento = subir(categoria)
    r = cliente(admin).patch(f"{URL}{documento.pk}/", {"titulo": "x"}, format="json")
    assert r.status_code == 409 and r.data["codigo"] == "documento_bloqueado"


def test_firmado_no_se_edita_pero_se_puede_mover(admin, cliente, subir, firmar, ctx_admin):
    documento = firmar(subir("fes"))
    otra = carpetas.crear_carpeta(ctx_admin, nombre="Archivo")
    c = cliente(admin)
    assert c.patch(f"{URL}{documento.pk}/", {"titulo": "x"}, format="json").status_code == 409
    r = c.patch(f"{URL}{documento.pk}/", {"carpeta": otra.pk}, format="json")
    assert r.status_code == 200 and r.data["carpeta"]["id"] == otra.pk
    assert EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_MOVIDO).exists()


# ----------------------------------------------------- papelera y favoritos (HU-13)
def test_papelera_y_restaurar(admin, cliente, subir):
    documento = subir("libre")
    c = cliente(admin)
    assert c.post(f"{URL}{documento.pk}/papelera/", {"motivo": "Duplicado"}, format="json").status_code == 200
    assert c.get(URL).data["count"] == 0
    assert [d["id"] for d in c.get(URL, {"papelera": "true"}).data["results"]] == [documento.pk]
    assert c.post(f"{URL}{documento.pk}/restaurar/").status_code == 200
    assert c.get(URL).data["count"] == 1
    assert EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_A_PAPELERA).get().datos["motivo"] == "Duplicado"


def test_no_se_envia_a_papelera_un_documento_con_version_firmada(admin, cliente, subir, firmar, ctx_admin, categorias):
    documento = firmar(subir("fes"))
    # La categoría deja de exigir firma: la v2 queda Vigente, pero la v1 sigue firmada.
    flujos.actualizar_categoria(ctx_admin, categorias["fes"], tipo_firma=TipoFirma.SIN_FIRMA)
    documento = services.subir_nueva_version(ctx_admin, documento, archivo=pdf())
    assert documento.estado == Estado.VIGENTE
    r = cliente(admin).post(f"{URL}{documento.pk}/papelera/", {}, format="json")
    assert r.status_code == 409 and r.data["codigo"] == "documento_firmado"


def test_no_se_envia_a_papelera_un_documento_en_curso(admin, cliente, subir):
    documento = subir("aprobacion")
    r = cliente(admin).post(f"{URL}{documento.pk}/papelera/", {}, format="json")
    assert r.status_code == 409 and r.data["codigo"] == "documento_en_curso"


def test_favoritos(usuario, cliente, subir, carpeta, dar_permiso):
    dar_permiso(usuario, carpeta, "LECTURA")
    uno, dos = subir("libre"), subir("libre")
    c = cliente(usuario)
    assert c.post(f"{URL}{uno.pk}/favorito/").status_code == 204
    r = c.get(URL, {"favoritos": "true"})
    assert [d["id"] for d in r.data["results"]] == [uno.pk] and r.data["results"][0]["es_favorito"] is True
    assert c.delete(f"{URL}{uno.pk}/favorito/").status_code == 204
    assert c.get(URL, {"favoritos": "true"}).data["count"] == 0


# ----------------------------------------------------------- detalle y actividad
def test_actividad_del_documento_sin_datos_sensibles(admin, cliente, subir):
    documento = subir("libre")
    c = cliente(admin)
    c.get(f"{URL}{documento.pk}/descargar/")
    r = c.get(f"{URL}{documento.pk}/actividad/")
    assert r.status_code == 200
    assert [e["accion"] for e in r.data["results"]] == [
        acciones.DOCUMENTO_DESCARGADO, acciones.DOCUMENTO_ESTADO_CAMBIADO, acciones.DOCUMENTO_CREADO,
    ]
    assert "ip" not in r.data["results"][0] and "hash" not in r.data["results"][0]


def test_no_se_elimina_carpeta_con_documentos(admin, cliente, subir, carpeta):
    subir("libre")
    r = cliente(admin).delete(f"/api/v1/carpetas/{carpeta.pk}/")
    assert r.status_code == 409 and r.data["codigo"] == "carpeta_no_vacia"


def test_progreso_de_documento_rechazado(admin, cliente, subir, ctx_admin):
    documento = transicionar(ctx_admin, subir("aprobacion_fes"), Estado.RECHAZADO, motivo="No corresponde")
    r = cliente(admin).get(f"{URL}{documento.pk}/")
    assert [(p["estado"], p["situacion"]) for p in r.data["progreso"]] == [
        ("BORRADOR", "completado"), ("EN_REVISION", "completado"), ("RECHAZADO", "actual"),
    ]
    assert VersionDocumento.objects.count() == 1
