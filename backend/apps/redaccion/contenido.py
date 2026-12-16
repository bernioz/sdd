"""
Validación del cuerpo del documento (JSON del editor TipTap/ProseMirror).

Se acepta SOLO una lista blanca de nodos y marcas; todo lo demás se rechaza.
El resultado se reconstruye desde cero (no se copian claves desconocidas), así
que lo que se guarda y lo que se dibuja en el PDF es exactamente lo validado.
"""

from apps.core.errores import ErrorNegocio

MARCAS = {"bold", "italic", "underline"}
BLOQUES = {"paragraph", "bulletList", "orderedList", "table"}
MAX_TEXTO = 100_000
MAX_CUADROS = 20
MAX_FILAS = 60
MAX_COLUMNAS = 10
MAX_PROFUNDIDAD = 12


class _Contador:
    def __init__(self):
        self.texto = 0
        self.cuadros = 0


def _error(mensaje="El cuerpo del documento tiene un formato no válido."):
    return ErrorNegocio(mensaje, codigo="cuerpo_invalido", detalles={"cuerpo": [mensaje]})


def _hijos(nodo):
    hijos = nodo.get("content", [])
    if not isinstance(hijos, list):
        raise _error()
    return hijos


def _inline(nodo, contador):
    tipo = nodo.get("type")
    if tipo == "hardBreak":
        return {"type": "hardBreak"}
    if tipo != "text":
        raise _error()
    texto = nodo.get("text")
    if not isinstance(texto, str) or not texto:
        raise _error()
    contador.texto += len(texto)
    marcas = []
    for marca in nodo.get("marks", []) or []:
        if not isinstance(marca, dict) or marca.get("type") not in MARCAS:
            raise _error("El cuerpo solo admite negrita, cursiva y subrayado.")
        if marca["type"] not in [m["type"] for m in marcas]:
            marcas.append({"type": marca["type"]})
    limpio = {"type": "text", "text": texto}
    if marcas:
        limpio["marks"] = marcas
    return limpio


def _parrafo(nodo, contador):
    limpio = {"type": "paragraph"}
    if (nodo.get("attrs") or {}).get("sinNumero") is True:  # S-163: párrafo de continuación en la resolución
        limpio["attrs"] = {"sinNumero": True}
    contenido = [_inline(h, contador) for h in _hijos(nodo) if isinstance(h, dict)]
    if contenido:
        limpio["content"] = contenido
    return limpio


def _lista(nodo, contador, profundidad):
    items = []
    for item in _hijos(nodo):
        if not isinstance(item, dict) or item.get("type") != "listItem":
            raise _error()
        bloques = [_bloque(b, contador, profundidad + 1, en_cuadro=True) for b in _hijos(item)]
        items.append({"type": "listItem", "content": bloques or [{"type": "paragraph"}]})
    if not items:
        raise _error()
    limpio = {"type": nodo["type"], "content": items}
    if nodo["type"] == "orderedList":
        inicio = (nodo.get("attrs") or {}).get("start", 1)
        limpio["attrs"] = {"start": inicio if isinstance(inicio, int) and 0 < inicio < 10_000 else 1}
    return limpio


def _cuadro(nodo, contador, profundidad):
    contador.cuadros += 1
    if contador.cuadros > MAX_CUADROS:
        raise _error(f"El documento admite como máximo {MAX_CUADROS} cuadros.")
    filas = []
    for fila in _hijos(nodo):
        if not isinstance(fila, dict) or fila.get("type") != "tableRow":
            raise _error()
        celdas = []
        for celda in _hijos(fila):
            if not isinstance(celda, dict) or celda.get("type") not in ("tableCell", "tableHeader"):
                raise _error()
            attrs = celda.get("attrs") or {}
            if (attrs.get("colspan") or 1) != 1 or (attrs.get("rowspan") or 1) != 1:
                raise _error("Los cuadros no admiten celdas combinadas.")
            bloques = [_bloque(b, contador, profundidad + 1, en_cuadro=True) for b in _hijos(celda)]
            celdas.append({"type": celda["type"], "content": bloques or [{"type": "paragraph"}]})
        if not celdas or len(celdas) > MAX_COLUMNAS:
            raise _error(f"Cada cuadro admite entre 1 y {MAX_COLUMNAS} columnas.")
        filas.append({"type": "tableRow", "content": celdas})
    if not filas or len(filas) > MAX_FILAS:
        raise _error(f"Cada cuadro admite entre 1 y {MAX_FILAS} filas.")
    return {"type": "table", "content": filas}


def _bloque(nodo, contador, profundidad, en_cuadro=False):
    if profundidad > MAX_PROFUNDIDAD or not isinstance(nodo, dict):
        raise _error()
    tipo = nodo.get("type")
    if tipo not in BLOQUES:
        raise _error()
    if tipo == "paragraph":
        return _parrafo(nodo, contador)
    if tipo in ("bulletList", "orderedList"):
        return _lista(nodo, contador, profundidad)
    if en_cuadro:
        raise _error("No se puede insertar un cuadro dentro de otro cuadro o de una lista.")
    return _cuadro(nodo, contador, profundidad)


def validar_cuerpo(cuerpo):
    """Devuelve el cuerpo limpio o lanza ErrorNegocio (código cuerpo_invalido)."""
    if not isinstance(cuerpo, dict) or cuerpo.get("type") != "doc":
        raise _error()
    contador = _Contador()
    bloques = [_bloque(b, contador, 1) for b in _hijos(cuerpo)]
    if contador.texto > MAX_TEXTO:
        raise _error(f"El cuerpo no puede superar {MAX_TEXTO:,} caracteres.".replace(",", "."))
    return {"type": "doc", "content": bloques or [{"type": "paragraph"}]}


def texto_plano(nodo):
    """Texto del cuerpo, sin formato (para saber si está vacío)."""
    if nodo.get("type") == "text":
        return nodo.get("text", "")
    return " ".join(texto_plano(h) for h in nodo.get("content", []) if isinstance(h, dict)).strip()


def tiene_contenido(cuerpo):
    """True si hay texto o algún cuadro."""
    def _hay_cuadro(n):
        return n.get("type") == "table" or any(_hay_cuadro(h) for h in n.get("content", []) if isinstance(h, dict))

    return bool(texto_plano(cuerpo)) or _hay_cuadro(cuerpo)
