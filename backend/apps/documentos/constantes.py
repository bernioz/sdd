"""Estados del documento y tabla de transiciones (sección 4 de los requerimientos)."""

from django.db import models


class Estado(models.TextChoices):
    BORRADOR = "BORRADOR", "Borrador"
    EN_REVISION = "EN_REVISION", "En revisión"
    CAMBIOS_SOLICITADOS = "CAMBIOS_SOLICITADOS", "Cambios solicitados"
    RECHAZADO = "RECHAZADO", "Rechazado"
    APROBADO = "APROBADO", "Aprobado"
    VIGENTE = "VIGENTE", "Vigente"
    POR_FIRMAR = "POR_FIRMAR", "Por firmar"
    FIRMADO = "FIRMADO", "Firmado"
    VENCIDO = "VENCIDO", "Vencido"


E = Estado

# Única fuente de verdad de las transiciones permitidas.
# "Nueva versión (vuelve a Borrador)" se modela como transición a BORRADOR.
TRANSICIONES = {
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

# Supuesto S-60: al ACEPTAR una solicitud de cambio de flujo (CU-07) se
# reinicia el flujo de la versión actual volviendo a Borrador. La sección 4 no
# contempla estas transiciones, por eso NO forman parte de TRANSICIONES: solo
# las habilita transicionar(..., por_cambio_flujo=True).
ORIGENES_CAMBIO_FLUJO = frozenset({
    E.EN_REVISION, E.POR_FIRMAR, E.CAMBIOS_SOLICITADOS, E.RECHAZADO, E.VIGENTE, E.VENCIDO,
})

# Estados en los que se puede subir una nueva versión (los que pueden volver a Borrador).
ESTADOS_ADMITEN_NUEVA_VERSION = frozenset(o for o, destinos in TRANSICIONES.items() if E.BORRADOR in destinos)

# Estados en los que se pueden editar los metadatos del documento.
ESTADOS_METADATOS_EDITABLES = frozenset({E.VIGENTE, E.CAMBIOS_SOLICITADOS, E.RECHAZADO, E.VENCIDO})

# Estados con tareas pendientes de otras personas: no se envían a la papelera.
ESTADOS_EN_CURSO = frozenset({E.EN_REVISION, E.POR_FIRMAR, E.APROBADO, E.BORRADOR})


def pasos_del_flujo(requiere_aprobacion, requiere_firma):
    """Camino completo según la regla (sección 4, "Caminos posibles")."""
    pasos = [E.BORRADOR]
    if requiere_aprobacion:
        pasos += [E.EN_REVISION, E.APROBADO]
    pasos += [E.POR_FIRMAR, E.FIRMADO] if requiere_firma else [E.VIGENTE]
    return pasos


class Visibilidad(models.TextChoices):
    """
    Público: lo ve quien tiene acceso a la carpeta según la matriz.
    Restringido: solo los participantes (autor, firmante, aprobador) y los
    administradores; la matriz de la carpeta no lo habilita para nadie más.
    """

    PUBLICO = "PUBLICO", "Público"
    RESTRINGIDO = "RESTRINGIDO", "Restringido"
