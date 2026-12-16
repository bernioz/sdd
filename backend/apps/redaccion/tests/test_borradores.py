import io

import pikepdf
import pytest

from apps.auditoria import acciones
from apps.auditoria.models import EventoAuditoria
from apps.carpetas.models import NivelAcceso
from apps.core.almacenamiento import almacenamiento_privado
from apps.core.errores import ErrorNegocio
from apps.documentos.constantes import Estado
from apps.documentos.models import Documento
from apps.documentos.tests.archivos import pdf_real, png
from apps.documentos.tests.conftest import *  # noqa: F401,F403
from apps.redaccion.contenido import validar_cuerpo
from apps.redaccion.models import AnexoBorrador, Borrador
from apps.redaccion.pdf import generar_pdf, generar_pdf_principal

pytestmark = pytest.mark.django_db
URL = "/api/v1/borradores/"


def texto(t, *marcas):
    nodo = {"type": "text", "text": t}
    if marcas:
        nodo["marks"] = [{"type": m} for m in marcas]
    return nodo


def parrafo(*hijos):
    return {"type": "paragraph", "content": list(hijos)}


def cuadro(filas):
    return {"type": "table", "content": [
        {"type": "tableRow", "content": [
            {"type": "tableHeader" if r == 0 else "tableCell", "content": [parrafo(texto(c))] if c else [{"type": "paragraph"}]}
            for c in fila]}
        for r, fila in enumerate(filas)]}


CUERPO = {"type": "doc", "content": [
    parrafo(texto("Junto con saludar, "), texto("informo", "bold"), texto(" lo siguiente:", "italic")),
    cuadro([["Ítem", "Monto"], ["Arriendo", "$ 1.000"], ["Mantención <b>x</b>", ""]]),
    parrafo(texto("Y el texto continúa bajo el cuadro, en el mismo cuerpo.")),
    {"type": "bulletList", "content": [{"type": "listItem", "content": [parrafo(texto("Primer punto"))]}]},
    {"type": "orderedList", "attrs": {"start": 3}, "content": [{"type": "listItem", "content": [parrafo(texto("Tres"))]}]},
]}


@pytest.fixture
def autor(crear_usuario, carpeta, dar_permiso):
    u = crear_usuario(email="autor@ejemplo.cl", nombre="Autora")
    dar_permiso(u, carpeta, NivelAcceso.EDICION)
    return u


@pytest.fixture
def completo(carpeta, categorias):
    return {
        "titulo": "Oficio de prueba", "materia": "Respuesta a solicitud", "fecha": "2026-12-14",
        "destinatario": "Juan Pérez", "destinatario_cargo": "Director\nDepartamento X",
        "remitente_nombre": "Ana Morales", "remitente_cargo": "Secretaria General",
        "remitente_organizacion": "Corporación Municipal de San Miguel", "distribucion": "Archivo\nOficina de partes",
        "cuerpo": CUERPO, "carpeta": carpeta.pk, "categoria": categorias["libre"].pk,
    }


# ------------------------------------------------------------- privacidad --
def test_borrador_es_privado_incluso_para_el_administrador(autor, admin, cliente, completo):
    r = cliente(autor).post(URL, completo, format="json")
    assert r.status_code == 201, r.data
    bid = r.data["id"]
    assert [b["id"] for b in cliente(autor).get(URL).data["results"]] == [bid]

    c_admin = cliente(admin)
    assert c_admin.get(URL).data["results"] == []
    assert c_admin.get(f"{URL}{bid}/").status_code == 404
    assert c_admin.patch(f"{URL}{bid}/", {"titulo": "X"}, format="json").status_code == 404
    assert c_admin.delete(f"{URL}{bid}/").status_code == 404
    assert c_admin.post(f"{URL}{bid}/crear-documento/", {}, format="json").status_code == 404


def test_la_auditoria_no_guarda_el_contenido(autor, cliente, completo):
    c = cliente(autor)
    bid = c.post(URL, completo, format="json").data["id"]
    c.patch(f"{URL}{bid}/", {"titulo": "Título secreto", "materia": "Materia secreta"}, format="json")
    eventos = EventoAuditoria.objects.filter(accion__startswith="redaccion.")
    assert eventos.count() == 2
    volcado = str(list(eventos.values("datos", "objeto_repr")))
    assert "secret" not in volcado and "Oficio de prueba" not in volcado


def test_borrador_a_medias_se_puede_guardar(autor, cliente):
    r = cliente(autor).post(URL, {"titulo": ""}, format="json")
    assert r.status_code == 201
    assert r.data["cuerpo"] == {"type": "doc", "content": [{"type": "paragraph"}]}


def test_no_se_elige_una_carpeta_sin_permiso_de_edicion(crear_usuario, carpeta, cliente):
    sin_permiso = crear_usuario()
    r = cliente(sin_permiso).post(URL, {"carpeta": carpeta.pk}, format="json")
    assert r.status_code in (403, 404)
    assert not Borrador.objects.exists()


# ---------------------------------------------------------- contenido --
def test_el_cuerpo_se_limpia_y_conserva_el_formato():
    sucio = {"type": "doc", "content": [{"type": "paragraph", "attrs": {"onclick": "x"}, "content": [
        {"type": "text", "text": "Hola", "marks": [{"type": "bold", "attrs": {"evil": 1}}], "extra": 1}]}]}
    assert validar_cuerpo(sucio) == {"type": "doc", "content": [parrafo(texto("Hola", "bold"))]}
    assert validar_cuerpo(CUERPO)["content"][1]["type"] == "table"


@pytest.mark.parametrize("cuerpo", [
    {"type": "doc", "content": [{"type": "image", "attrs": {"src": "http://x"}}]},
    {"type": "doc", "content": [parrafo({"type": "text", "text": "a", "marks": [{"type": "link"}]})]},
    {"type": "doc", "content": [{"type": "bulletList", "content": [{"type": "listItem", "content": [cuadro([["a"]])]}]}]},
    {"type": "doc", "content": [cuadro([["a"] * 11])]},
    {"type": "nodoc"},
    "texto",
])
def test_cuerpo_invalido_se_rechaza(cuerpo):
    with pytest.raises(ErrorNegocio) as exc:
        validar_cuerpo(cuerpo)
    assert exc.value.codigo == "cuerpo_invalido"


def test_api_rechaza_cuerpo_invalido(autor, cliente):
    r = cliente(autor).post(URL, {"cuerpo": {"type": "doc", "content": [{"type": "script"}]}}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "cuerpo_invalido"


# ------------------------------------------------------------- anexos --
def test_anexos_solo_pdf_y_con_limite(autor, cliente, settings):
    settings.REDACCION_MAX_ANEXOS = 2
    c = cliente(autor)
    bid = c.post(URL, {}, format="json").data["id"]
    assert c.post(f"{URL}{bid}/anexos/", {"archivo": png()}, format="multipart").status_code == 400
    for _ in range(2):
        assert c.post(f"{URL}{bid}/anexos/", {"archivo": pdf_real()}, format="multipart").status_code == 201
    r = c.post(f"{URL}{bid}/anexos/", {"archivo": pdf_real()}, format="multipart")
    assert r.status_code == 400 and r.data["codigo"] == "demasiados_anexos"
    assert len(c.get(f"{URL}{bid}/").data["anexos"]) == 2


def test_quitar_anexo_y_eliminar_borrador_borran_los_archivos(autor, cliente, django_capture_on_commit_callbacks):
    c = cliente(autor)
    bid = c.post(URL, {}, format="json").data["id"]
    with django_capture_on_commit_callbacks(execute=True):
        a1 = c.post(f"{URL}{bid}/anexos/", {"archivo": pdf_real()}, format="multipart").data["id"]
        c.post(f"{URL}{bid}/anexos/", {"archivo": pdf_real()}, format="multipart")
    rutas = [almacenamiento_privado().path(a.archivo.name) for a in AnexoBorrador.objects.all()]
    with django_capture_on_commit_callbacks(execute=True):
        assert c.delete(f"{URL}{bid}/anexos/{a1}/").status_code == 204
    assert not (rutas[0] and __import__("os").path.exists(rutas[0]))
    with django_capture_on_commit_callbacks(execute=True):
        assert c.delete(f"{URL}{bid}/").status_code == 204
    assert not __import__("os").path.exists(rutas[1])
    assert not Borrador.objects.exists()


# ------------------------------------------------------------------ PDF --
def test_pdf_tiene_formato_oficio_y_anexos_al_final(autor, ctx_de, carpeta, categorias):
    from apps.redaccion import services

    b = services.crear_borrador(ctx_de(autor), titulo="T", materia="M", cuerpo=CUERPO)
    services.agregar_anexo(ctx_de(autor), b, pdf_real(paginas=3))
    contenido = generar_pdf(b)
    with pikepdf.open(io.BytesIO(contenido)) as doc:
        assert len(doc.pages) >= 4  # principal + 3 del anexo
        ancho, alto = float(doc.pages[0].mediabox[2]), float(doc.pages[0].mediabox[3])
    assert round(ancho / 72 * 25.4) == 216 and round(alto / 72 * 25.4) == 330


def test_texto_del_usuario_no_se_interpreta_como_formato(autor, ctx_de):
    from apps.redaccion import services

    peligroso = {"type": "doc", "content": [parrafo(texto('<font size="99">x</font> & <b>no</b> <unclosed'))]}
    b = services.crear_borrador(ctx_de(autor), titulo="T", materia='<b>M</b> & "', destinatario="<i>", cuerpo=peligroso)
    assert generar_pdf(b).startswith(b"%PDF-")


# ---------------------------------------------------- crear el documento --
def test_crear_documento_desde_borrador(autor, cliente, completo, carpeta, django_capture_on_commit_callbacks):
    c = cliente(autor)
    bid = c.post(URL, completo, format="json").data["id"]
    with django_capture_on_commit_callbacks(execute=True):
        c.post(f"{URL}{bid}/anexos/", {"archivo": pdf_real()}, format="multipart")
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post(f"{URL}{bid}/crear-documento/", {"etiquetas": ["oficio"]}, format="json")
    assert r.status_code == 201, r.data
    doc = Documento.objects.get(pk=r.data["id"])
    assert doc.titulo == "Oficio de prueba" and doc.carpeta == carpeta and doc.autor == autor
    assert doc.version_actual.extension == "pdf" and doc.etiquetas == ["oficio"]
    assert doc.estado == Estado.VIGENTE
    # S-157: el borrador queda vinculado al documento (con sus anexos) y sale de la lista de borradores.
    assert Borrador.objects.get(pk=bid).documento == doc and AnexoBorrador.objects.filter(borrador_id=bid).exists()
    assert c.get(URL).data["count"] == 0
    assert EventoAuditoria.objects.filter(accion=acciones.BORRADOR_CONVERTIDO, objeto_id=str(bid)).exists()
    assert EventoAuditoria.objects.filter(accion=acciones.DOCUMENTO_CREADO, objeto_id=str(doc.pk)).exists()
    # No se puede volver a «crear el archivo» con el mismo borrador.
    assert c.post(f"{URL}{bid}/crear-documento/", {}, format="json").status_code == 409


def test_editar_el_texto_y_guardarlo_como_nueva_version(autor, firmante, cliente, crear_usuario, completo, categorias,
                                                        carpeta, dar_permiso):
    from apps.core.contexto import Contexto
    from apps.flujos.aprobaciones import decidir

    c = cliente(autor)
    bid = c.post(URL, {**completo, "categoria": categorias["fes"].pk, "firmante": firmante.pk}, format="json").data["id"]
    doc = Documento.objects.get(pk=c.post(f"{URL}{bid}/crear-documento/", {}, format="json").data["id"])
    detalle = c.get(f"/api/v1/documentos/{doc.pk}/").data
    assert detalle["borrador_id"] == bid
    seguimiento = c.get("/api/v1/documentos/seguimiento/").data["results"]
    assert seguimiento[0]["borrador_id"] == bid

    # Mientras está en revisión no se puede crear otra versión.
    r = c.post(f"{URL}{bid}/nueva-version/", {}, format="json")
    assert r.status_code == 409 and c.get(f"{URL}{bid}/").data["documento"]["admite_nueva_version"] is False

    decidir(Contexto(actor=firmante, ip="10.0.0.9"), doc, "CAMBIOS_SOLICITADOS", "Corrige la materia")
    assert c.get(f"{URL}{bid}/").data["documento"]["admite_nueva_version"] is True
    # Carpeta y categoría son del documento: no se cambian desde el borrador.
    otra = categorias["libre"]
    c.patch(f"{URL}{bid}/", {"materia": "Materia corregida", "categoria": otra.pk}, format="json")
    borrador = Borrador.objects.get(pk=bid)
    assert borrador.materia == "Materia corregida" and borrador.categoria_id == categorias["fes"].pk

    r = c.post(f"{URL}{bid}/nueva-version/", {"nota_cambios": "Materia corregida"}, format="json")
    assert r.status_code == 201, r.data
    doc.refresh_from_db()
    assert doc.version_actual.numero == 2 and doc.estado == Estado.EN_REVISION
    assert doc.version_actual.nota_cambios == "Materia corregida" and doc.version_actual.zona_firma
    assert doc.version_actual.firmante == firmante

    # Nadie más ve ni usa el borrador (tampoco el firmante).
    assert cliente(firmante).post(f"{URL}{bid}/nueva-version/", {}, format="json").status_code == 404
    assert cliente(firmante).get(f"/api/v1/documentos/{doc.pk}/").data["borrador_id"] is None


def test_crear_documento_fes_va_al_firmante_elegido(autor, firmante, cliente, completo, categorias):
    c = cliente(autor)
    bid = c.post(URL, {**completo, "categoria": categorias["fes"].pk, "firmante": firmante.pk}, format="json").data["id"]
    r = c.post(f"{URL}{bid}/crear-documento/", {}, format="json")
    assert r.status_code == 201, r.data
    doc = Documento.objects.get(pk=r.data["id"])
    assert doc.estado == Estado.EN_REVISION and doc.version_actual.firmante == doc.version_actual.aprobador == firmante
    # La versión guarda dónde va el timbre: página 1, dentro de la hoja oficio, sobre la firma.
    zona = doc.version_actual.zona_firma
    assert zona["pagina"] == 0 and zona["alto"] > 60 and 0 < zona["y"] < 935 - zona["alto"]


def _streams(contenido):
    with pikepdf.open(io.BytesIO(contenido)) as pdf:
        return b"".join(o.read_bytes() for o in pdf.objects if isinstance(o, pikepdf.Stream)), len(pdf.pages)


def _datos_firma(**extra):
    from django.utils import timezone

    from apps.firmas import pdf as fpdf

    return fpdf.DatosFirma(
        titulo="Oficio", numero_version=1, nombre_original="o.pdf", firmante_nombre="Camilo Sanchez",
        firmante_correo="c@b.cl", fecha=timezone.now(), ip="1.2.3.4", metodo="Codigo", tipo_firma="FES",
        sha256_original="a" * 64, codigo_verificacion="SDD-AAAA-BBBB-CCCC", firmante_cargo="Secretario General", **extra,
    )


def test_timbre_sobre_la_firma_con_nombre_y_cargo_sin_pagina_extra(autor):
    from apps.firmas import pdf as fpdf

    zona = {}
    original = generar_pdf_principal(Borrador(propietario=autor, titulo="T", materia="M", remitente_nombre="Camilo Sanchez",
                                    cuerpo=CUERPO), zona)
    _, paginas = _streams(original)
    texto, paginas_selladas = _streams(fpdf.sellar(original, _datos_firma(zona_firma=zona)))
    assert paginas_selladas == paginas  # ya no se agrega la página de firma
    assert b"FIRMADO ELECTR" in texto and b"Secretario General" in texto and b"SDD-AAAA-BBBB-CCCC" in texto


def test_pdf_subido_lleva_solo_la_leyenda_y_zona_invalida_se_ignora():
    from apps.firmas import pdf as fpdf

    for zona in (None, {"pagina": 9, "x": 0, "y": 0, "ancho": 10, "alto": 10},
                 {"pagina": 0, "x": 0, "y": 0, "ancho": 99999, "alto": 10}, {"pagina": "x"}):
        texto, paginas = _streams(fpdf.sellar(pdf_real().read(), _datos_firma(zona_firma=zona)))
        assert paginas == 2 and b"FIRMADO ELECTR" not in texto
        assert b"Firmado electr" in texto and b"SDD-AAAA-BBBB-CCCC" in texto


def test_crear_documento_exige_los_datos_minimos(autor, cliente):
    c = cliente(autor)
    bid = c.post(URL, {"titulo": "Solo título"}, format="json").data["id"]
    r = c.post(f"{URL}{bid}/crear-documento/", {}, format="json")
    assert r.status_code == 400 and r.data["codigo"] == "validacion"
    assert {"cuerpo", "carpeta", "categoria"} <= set(r.data["detalles"])
    assert "materia" not in r.data["detalles"]  # S-159: la materia solo la piden oficio y memorándum
    assert Borrador.objects.filter(pk=bid).exists()


def test_si_falla_la_subida_el_borrador_se_conserva(autor, cliente, completo, carpeta, dar_permiso):
    c = cliente(autor)
    bid = c.post(URL, completo, format="json").data["id"]
    dar_permiso(autor, carpeta, NivelAcceso.SIN_ACCESO)  # le quitan el acceso a su área antes de crear
    r = c.post(f"{URL}{bid}/crear-documento/", {}, format="json")
    assert r.status_code in (403, 404)
    assert Borrador.objects.filter(pk=bid).exists() and not Documento.objects.exists()
