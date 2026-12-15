import pytest
from django.db import transaction

from apps.carpetas import services as carpetas
from apps.core.contexto import Contexto
from apps.documentos import services
from apps.documentos.constantes import Estado
from apps.documentos.estados import transicionar
from apps.documentos.models import Documento, VersionDocumento
from apps.flujos import services as flujos
from apps.flujos.models import Categoria, TipoFirma
from apps.usuarios.models import Area, Usuario

from .archivos import pdf


@pytest.fixture
def aprobador(crear_usuario):
    return crear_usuario(email="aprobador@ejemplo.cl", nombre="Aprobador", es_aprobador=True)


@pytest.fixture
def firmante(crear_usuario):
    """Firmante autorizado (FES): siempre administrador, distinto del autor por defecto (admin)."""
    return crear_usuario(rol="FIRMANTE_FES", email="firmante@ejemplo.cl", nombre="Firmante")


@pytest.fixture
def firmante_fea(crear_usuario, ctx_admin):
    from apps.usuarios.services import designar_firmante_fea

    usuario = crear_usuario(email="fea@ejemplo.cl", nombre="Firmante FEA")
    designar_firmante_fea(ctx_admin, usuario)
    usuario.refresh_from_db()
    return usuario


@pytest.fixture
def categorias(ctx_admin, aprobador):
    def crear(nombre, **regla):
        return flujos.crear_categoria(ctx_admin, nombre=nombre, **regla)[0]

    return {
        "libre": crear("Circular", requiere_aprobacion=False, tipo_firma=TipoFirma.SIN_FIRMA),
        "aprobacion": crear("Procedimiento", requiere_aprobacion=True, tipo_firma=TipoFirma.SIN_FIRMA, aprobador=aprobador),
        "fes": crear("Certificado", requiere_aprobacion=False, tipo_firma=TipoFirma.FES),
        "aprobacion_fes": crear("Contrato", requiere_aprobacion=True, tipo_firma=TipoFirma.FES, aprobador=aprobador),
        "fea": crear("Escritura", requiere_aprobacion=False, tipo_firma=TipoFirma.FEA),
        "sin_regla": crear("Varios"),
    }


@pytest.fixture
def carpeta(ctx_admin):
    return carpetas.crear_carpeta(ctx_admin, nombre="Legal")


@pytest.fixture
def dar_permiso(ctx_admin):
    """
    dar_permiso(usuario, carpeta, nivel). Con el acceso por áreas (S-153) da
    acceso a la carpeta al ÁREA del usuario (si no tiene, se le crea una
    propia). nivel None o "SIN_ACCESO" se lo quita. LECTURA y EDICION dan lo
    mismo: el área ve y sube; editar documentos ajenos ya no depende del nivel.
    """

    def _dar(usuario, carpeta, nivel):
        if usuario.area_id is None:
            area = Area.objects.create(nombre=f"Área de {usuario.email}")
            Usuario.objects.filter(pk=usuario.pk).update(area=area)
            usuario.area = area
        carpeta.refresh_from_db()
        actuales = list(carpeta.areas.all())
        if nivel in (None, "SIN_ACCESO"):
            nuevas = [a for a in actuales if a.pk != usuario.area_id]
        else:
            nuevas = [*actuales, usuario.area]
        carpetas.configurar_acceso(ctx_admin, carpeta, areas=nuevas, compartida=carpeta.compartida)

    return _dar


@pytest.fixture
def subir(ctx_admin, carpeta, categorias, firmante):
    """
    subir(categoria="libre", ctx=None, carpeta=None, archivo=None, aprobar=True, **metadatos) -> Documento.
    Si la regla exige FES y no se indica, el firmante es el fixture `firmante`.
    Con firma, el documento queda En revisión hasta que su firmante lo aprueba
    (S-148); con `aprobar=True` (por defecto) se aprueba aquí y queda Por firmar.
    """

    def _subir(categoria="libre", ctx=None, carpeta_destino=None, archivo=None, aprobar=True, **extra):
        cat = Categoria.objects.get(pk=(categorias[categoria] if isinstance(categoria, str) else categoria).pk)
        destino = carpeta_destino or carpeta
        if flujos.resolver_flujo(cat, destino, validar=False).tipo_firma == TipoFirma.FES and "firmante" not in extra:
            extra["firmante"] = firmante
        doc = services.subir_documento(
            ctx or ctx_admin,
            archivo=archivo or pdf(),
            carpeta=carpeta_destino or carpeta,
            # Siempre desde la BD: la vista también la obtiene así.
            categoria=cat,
            **extra,
        )
        return aprobar_por_firmante(doc) if aprobar else doc

    return _subir


def aprobar_por_firmante(documento):
    """Si el documento con firma espera la aprobación de su firmante (S-148), la da y queda Por firmar."""
    from apps.flujos.aprobaciones import decidir

    documento = Documento.objects.select_related("version_actual").get(pk=documento.pk)
    version = documento.version_actual
    if documento.estado == Estado.EN_REVISION and version.requiere_firma and version.aprobador_id == version.firmante_id:
        documento, _ = decidir(Contexto(actor=version.firmante, ip="10.2.2.3"), documento, "APROBADO")
    return documento


@pytest.fixture
def firmar():
    """
    Simula la firma (la fase de firmas la hará con su servicio): marca la versión
    y pasa a Firmado actuando como `por` (por defecto, el firmante asignado).
    """

    def _firmar(documento, por=None):
        documento.refresh_from_db()
        assert documento.estado == Estado.POR_FIRMAR
        actor = por or documento.version_actual.firmante
        with transaction.atomic():
            VersionDocumento.objects.filter(pk=documento.version_actual_id).update(firmada=True)
            return transicionar(Contexto(actor=actor, ip="10.2.2.2"), documento, Estado.FIRMADO, motivo="Firma de prueba")

    return _firmar


@pytest.fixture
def forzar_estado():
    """Solo para preparar escenarios de prueba: salta la máquina de estados."""

    def _forzar(documento, estado):
        doc = Documento.objects.get(pk=documento.pk)
        doc.estado = estado
        doc._transicion_autorizada = True
        doc.save()
        return doc

    return _forzar


@pytest.fixture
def ctx_de():
    return lambda usuario: Contexto(actor=usuario, ip="10.1.1.1")
