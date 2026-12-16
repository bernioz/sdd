"""
Reglas de flujo: categorías, regla por defecto de carpeta y resolución del
flujo que corresponde a un documento (RN-01, RN-02).
"""

from dataclasses import dataclass, replace

from django.db import IntegrityError, transaction

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso

from .models import Categoria, Plantilla, ReglaCarpeta, TipoFirma

ORIGEN_CATEGORIA = "categoria"
ORIGEN_CARPETA = "carpeta"
NOTA_REGLAS = "Las reglas las define el administrador."


@dataclass(frozen=True)
class FlujoResuelto:
    requiere_aprobacion: bool
    tipo_firma: str
    aprobador: object  # Usuario | None
    origen: str  # "categoria" | "carpeta"
    origen_id: int
    origen_nombre: str
    fea_opcional: bool = False  # S-159: FES por defecto; quien sube puede elegir FEA

    @property
    def requiere_firma(self):
        return self.tipo_firma != TipoFirma.SIN_FIRMA

    @property
    def solo_pdf(self):
        # Decisión C-01: las firmas se aplican solo sobre PDF.
        return self.requiere_firma

    def descripcion(self):
        return describir_flujo(self.requiere_aprobacion, self.tipo_firma)


def describir_flujo(requiere_aprobacion, tipo_firma):
    """Texto de solo lectura para el resumen del flujo (HU-08)."""
    firma = {
        TipoFirma.SIN_FIRMA: None,
        TipoFirma.FES: "firma electrónica simple (FES)",
        TipoFirma.FEA: "firma electrónica avanzada (FEA)",
    }[tipo_firma]
    if firma and requiere_aprobacion:  # S-148: con firma, siempre la revisa antes el firmante asignado
        return f"El firmante asignado lo revisará (aprobar, pedir cambios o rechazar) y luego lo firmará con {firma}."
    if firma:  # solo versiones subidas antes de S-148
        return f"No requiere aprobación. Requerirá {firma}."
    if requiere_aprobacion:
        return "Requerirá aprobación. No requiere firma."
    return "No requiere aprobación ni firma: quedará Vigente al subirlo."


def _exigir_admin(ctx):
    if not (ctx.actor and ctx.actor.es_admin):
        raise SinPermiso("Solo un administrador puede configurar las reglas de flujo.", codigo="requiere_administrador")


def validar_aprobador(aprobador):
    if aprobador is None:
        raise ErrorNegocio(
            "Si se exige aprobación, debe haber un aprobador asignado.", codigo="aprobador_requerido"
        )
    if not aprobador.is_active:
        raise ErrorNegocio(f"{aprobador.email} está desactivado y no puede ser aprobador.", codigo="aprobador_invalido")
    if not aprobador.es_aprobador:
        raise ErrorNegocio(
            f"{aprobador.email} no tiene el permiso Aprobador.", codigo="aprobador_invalido"
        )


def _validar_regla(requiere_aprobacion, tipo_firma, aprobador):
    if requiere_aprobacion:
        validar_aprobador(aprobador)
    elif aprobador is not None:
        raise ErrorNegocio(
            "Solo se asigna un aprobador cuando la regla exige aprobación.", codigo="aprobador_sin_aprobacion"
        )
    if tipo_firma not in TipoFirma.values:
        raise ErrorNegocio("Tipo de firma inválido.", codigo="tipo_firma_invalido")


def validar_regla(requiere_aprobacion, tipo_firma, aprobador):
    _validar_regla(requiere_aprobacion, tipo_firma, aprobador)


def advertencias_regla(tipo_firma):
    """Avisos que no impiden guardar (CU-06 A1)."""
    from apps.usuarios.services import firmante_fea_vigente

    avisos = []
    if tipo_firma == TipoFirma.FEA:
        actual = firmante_fea_vigente()
        if actual is None or not actual.usuario.is_active:
            avisos.append(
                "No hay un Firmante FEA designado: no se podrán subir documentos con esta regla "
                "hasta que se designe uno."
            )
    return avisos


# --------------------------------------------------------------- categorías --
def _foto_categoria(c):
    return {
        "nombre": c.nombre,
        "descripcion": c.descripcion,
        "requiere_aprobacion": c.requiere_aprobacion,
        "tipo_firma": c.tipo_firma,
        "aprobador_id": c.aprobador_id,
        "fea_opcional": c.fea_opcional,
        "plantilla": c.plantilla,
        "activa": c.activa,
    }


def _guardar_categoria(categoria):
    if Categoria.objects.filter(nombre__iexact=categoria.nombre).exclude(pk=categoria.pk).exists():
        raise Conflicto("Ya existe una categoría con ese nombre.", codigo="categoria_duplicada")
    try:
        with transaction.atomic():
            categoria.save()
    except IntegrityError as exc:
        raise Conflicto("Ya existe una categoría con ese nombre.", codigo="categoria_duplicada") from exc


def _normalizar_regla_categoria(categoria):
    if categoria.tipo_firma is not None and categoria.requiere_aprobacion is None:
        categoria.requiere_aprobacion = False  # la aprobación nunca se activa por defecto
    if (categoria.requiere_aprobacion is None) != (categoria.tipo_firma is None):
        raise ErrorNegocio(
            "Indica tanto si requiere aprobación como el tipo de firma, o ninguno de los dos "
            "(sin regla: se usará la regla de la carpeta).",
            codigo="regla_incompleta",
        )
    if categoria.fea_opcional and categoria.tipo_firma != TipoFirma.FES:
        raise ErrorNegocio(
            "La FEA opcional solo se aplica a categorías con firma electrónica simple (FES).",
            codigo="fea_opcional_sin_fes",
        )
    if categoria.tiene_regla:
        _validar_regla(categoria.requiere_aprobacion, categoria.tipo_firma, categoria.aprobador)
    elif categoria.aprobador_id:
        raise ErrorNegocio("Una categoría sin regla no lleva aprobador.", codigo="aprobador_sin_aprobacion")


@transaction.atomic
def crear_categoria(ctx, *, nombre, descripcion="", requiere_aprobacion=None, tipo_firma=None, aprobador=None,
                    activa=True, fea_opcional=False, plantilla=Plantilla.SIN_FORMATO):
    _exigir_admin(ctx)
    categoria = Categoria(
        nombre=nombre.strip(),
        descripcion=descripcion,
        requiere_aprobacion=requiere_aprobacion,
        tipo_firma=tipo_firma,
        aprobador=aprobador,
        fea_opcional=fea_opcional,
        plantilla=plantilla,
        activa=activa,
        creada_por=ctx.actor,
    )
    _normalizar_regla_categoria(categoria)
    _guardar_categoria(categoria)
    registrar_evento(ctx, acciones.CATEGORIA_CREADA, categoria, {"despues": _foto_categoria(categoria)})
    return categoria, advertencias_regla(categoria.tipo_firma)


@transaction.atomic
def actualizar_categoria(ctx, categoria, **cambios):
    """
    Los cambios de regla aplican solo a documentos y versiones NUEVOS: el
    flujo queda congelado en cada versión al subirla (CU-06 A3).
    """
    _exigir_admin(ctx)
    categoria = Categoria.objects.select_for_update().get(pk=categoria.pk)
    antes = _foto_categoria(categoria)
    for campo, valor in cambios.items():
        setattr(categoria, campo, valor.strip() if campo == "nombre" else valor)
    _normalizar_regla_categoria(categoria)
    _guardar_categoria(categoria)
    despues = _foto_categoria(categoria)
    diferencias = {k: {"antes": antes[k], "despues": despues[k]} for k in despues if antes[k] != despues[k]}
    if diferencias:
        registrar_evento(ctx, acciones.CATEGORIA_ACTUALIZADA, categoria, {"cambios": diferencias})
    return categoria, advertencias_regla(categoria.tipo_firma)


# ---------------------------------------------------------- regla carpeta --
def _foto_regla(regla):
    if regla is None:
        return None
    return {
        "requiere_aprobacion": regla.requiere_aprobacion,
        "tipo_firma": regla.tipo_firma,
        "aprobador_id": regla.aprobador_id,
    }


@transaction.atomic
def definir_regla_carpeta(ctx, carpeta, *, requiere_aprobacion, tipo_firma, aprobador=None):
    _exigir_admin(ctx)
    _validar_regla(requiere_aprobacion, tipo_firma, aprobador)
    regla = ReglaCarpeta.objects.select_for_update().filter(carpeta=carpeta).first()
    antes = _foto_regla(regla)
    regla = regla or ReglaCarpeta(carpeta=carpeta)
    regla.requiere_aprobacion = requiere_aprobacion
    regla.tipo_firma = tipo_firma
    regla.aprobador = aprobador
    regla.actualizada_por = ctx.actor
    regla.save()
    if antes != _foto_regla(regla):
        registrar_evento(ctx, acciones.REGLA_CARPETA_CAMBIADA, carpeta, {"antes": antes, "despues": _foto_regla(regla)})
    return regla, advertencias_regla(tipo_firma)


@transaction.atomic
def eliminar_regla_carpeta(ctx, carpeta):
    _exigir_admin(ctx)
    regla = ReglaCarpeta.objects.select_for_update().filter(carpeta=carpeta).first()
    if regla is None:
        raise ErrorNegocio("La carpeta no tiene una regla propia.", codigo="sin_regla_carpeta", status_code=404)
    registrar_evento(ctx, acciones.REGLA_CARPETA_CAMBIADA, carpeta, {"antes": _foto_regla(regla), "despues": None})
    regla.delete()


def regla_carpeta_efectiva(carpeta):
    """Regla propia de la carpeta o, si no tiene, la del ancestro más cercano."""
    ids = carpeta.ids_ruta
    reglas = {r.carpeta_id: r for r in ReglaCarpeta.objects.select_related("aprobador", "carpeta").filter(carpeta_id__in=ids)}
    for cid in reversed(ids):
        if cid in reglas:
            return reglas[cid]
    return None


# --------------------------------------------------------------- resolución --
def aprobacion_efectiva(requiere_aprobacion, tipo_firma, aprobador, firmante):
    """
    Supuesto S-148: todo documento con firma pasa antes por la aprobación de
    su firmante asignado (aprueba, pide cambios o rechaza; al aprobar sigue a
    firma). Sin firma, manda la regla (aprobación con su aprobador, o nada).
    Devuelve (requiere_aprobacion, aprobador).
    """
    if tipo_firma != TipoFirma.SIN_FIRMA:
        return True, firmante
    return bool(requiere_aprobacion), (aprobador if requiere_aprobacion else None)


def _flujo(requiere_aprobacion, tipo_firma, aprobador, **origen):
    con_firma = tipo_firma != TipoFirma.SIN_FIRMA
    return FlujoResuelto(
        requiere_aprobacion=bool(requiere_aprobacion) or con_firma,
        tipo_firma=tipo_firma,
        aprobador=None if con_firma else aprobador,  # con firma, aprueba el firmante (se asigna al subir)
        **origen,
    )


def elegir_firma(flujo, tipo_firma=None):
    """
    S-159: en categorías con «FEA opcional», quien crea o sube el documento
    elige FES (por defecto) o FEA. En las demás categorías el flujo lo decide
    la regla y lo enviado se ignora (RN-01).
    """
    if not flujo.fea_opcional or not tipo_firma or tipo_firma == flujo.tipo_firma:
        return flujo
    if tipo_firma == TipoFirma.FEA:
        return replace(flujo, tipo_firma=TipoFirma.FEA)
    raise ErrorNegocio(
        "Esta categoría no permite elegir el tipo de firma.", codigo="firma_no_elegible",
        detalles={"tipo_firma": tipo_firma},
    )


def resolver_flujo(categoria, carpeta, *, validar=True):
    """
    Decide el flujo de un documento (RN-01): primero la regla de la categoría;
    si no tiene, la regla de la carpeta (propia o heredada) (RN-02). Si no hay
    ninguna, no se puede subir (supuesto S-02).
    """
    if categoria.tiene_regla:
        flujo = _flujo(
            categoria.requiere_aprobacion,
            categoria.tipo_firma,
            categoria.aprobador,
            origen=ORIGEN_CATEGORIA,
            origen_id=categoria.pk,
            origen_nombre=categoria.nombre,
            fea_opcional=categoria.fea_opcional and categoria.tipo_firma == TipoFirma.FES,
        )
    else:
        regla = regla_carpeta_efectiva(carpeta)
        if regla is None:
            raise ErrorNegocio(
                f"La categoría «{categoria.nombre}» no tiene reglas de flujo y la carpeta tampoco tiene una "
                "regla por defecto. Pide a un administrador que configure una.",
                codigo="sin_regla_de_flujo",
            )
        flujo = _flujo(
            regla.requiere_aprobacion,
            regla.tipo_firma,
            regla.aprobador,
            origen=ORIGEN_CARPETA,
            origen_id=regla.carpeta_id,
            origen_nombre=regla.carpeta.nombre,
        )
    if validar and flujo.requiere_aprobacion and not flujo.requiere_firma:
        try:
            validar_aprobador(flujo.aprobador)
        except ErrorNegocio as exc:
            raise ErrorNegocio(
                "El aprobador asignado a esta regla ya no está disponible. Pide a un administrador que lo actualice.",
                codigo="aprobador_no_disponible",
                detalles={"motivo": exc.mensaje},
            ) from exc
    return flujo
