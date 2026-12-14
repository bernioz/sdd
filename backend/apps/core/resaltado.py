"""Resaltado seguro de coincidencias de búsqueda (HU-10)."""

import html
import unicodedata


def _plegar(caracter):
    """Minúscula y sin tilde, conservando 1 carácter por carácter (para mapear posiciones)."""
    base = unicodedata.normalize("NFD", caracter)[:1] or caracter
    return base.lower() if len(base.lower()) == 1 else caracter


def plegar(texto):
    return "".join(_plegar(c) for c in texto)


def resaltar(texto, terminos, inicio="<mark>", fin="</mark>"):
    """
    Devuelve `texto` escapado como HTML, con las coincidencias de `terminos`
    (sin distinguir mayúsculas ni tildes) envueltas en <mark>. Como todo el
    texto se escapa, es seguro insertarlo como HTML en el frontend.
    """
    if not texto:
        return ""
    plegado = plegar(texto)
    marcas = [False] * len(texto)
    for termino in terminos:
        t = plegar(termino.strip())
        if not t:
            continue
        desde = plegado.find(t)
        while desde != -1:
            for i in range(desde, desde + len(t)):
                marcas[i] = True
            desde = plegado.find(t, desde + len(t))

    partes, i = [], 0
    while i < len(texto):
        j = i
        while j < len(texto) and marcas[j] == marcas[i]:
            j += 1
        segmento = html.escape(texto[i:j])
        partes.append(f"{inicio}{segmento}{fin}" if marcas[i] else segmento)
        i = j
    return "".join(partes)
