"""
Búsqueda global y avanzada (HU-10, CU-08) con la búsqueda de texto de
PostgreSQL en español (configuración `es_sdd`: español + sin tildes).

- Sintaxis de buscador web: "frase exacta", -excluir, «o» / «or» entre términos.
- Ordena por relevancia (título > etiquetas > nombre del archivo).
- Si la consulta no tiene operadores, también vale la coincidencia por partes
  de palabra (p. ej., «arrien» o «OC-2026»), que la búsqueda de texto no cubre
  (supuesto S-100). Esas coincidencias van después en el orden.
- El resaltado usa ts_headline (entiende raíces: «contratos» marca «Contrato»)
  y se devuelve escapado como HTML.

La búsqueda dentro del contenido de los archivos (OCR) no está implementada:
ver docs/busqueda_contenido.md.
"""

import html
import re

from django.contrib.postgres.search import SearchHeadline, SearchQuery, SearchRank
from django.db.models import CharField, F, Func, Q, Value

from apps.core.resaltado import resaltar

CONFIG = "es_sdd"
MAX_TERMINOS = 10
MAX_LARGO = 200
INICIO, FIN = "\x02", "\x03"  # marcadores que no aparecen en un título

_OPERADORES = re.compile(r'"|(^|\s)-\S|\s(o|or)\s', re.IGNORECASE)
_O_ESPANOL = re.compile(r"(?<=\s)o(?=\s)", re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def limpiar(texto):
    return _CONTROL.sub(" ", texto or "").strip()[:MAX_LARGO]


def terminos(texto):
    """Términos sueltos, sin operadores (para la coincidencia por partes y el resaltado)."""
    resultado = []
    for t in limpiar(texto).replace('"', " ").split():
        if t.lower() in ("o", "or") or t.startswith("-"):
            continue
        resultado.append(t[:100])
    return resultado[:MAX_TERMINOS]


def tiene_operadores(texto):
    return bool(_OPERADORES.search(f" {limpiar(texto)} "))


def consulta(texto):
    # «o» en español equivale al OR de websearch_to_tsquery.
    return SearchQuery(_O_ESPANOL.sub("or", limpiar(texto)), search_type="websearch", config=CONFIG)


def aplicar(qs, texto):
    """Filtra y anota relevancia y título resaltado. Devuelve el queryset."""
    texto = limpiar(texto)
    if not texto:
        return qs
    q = consulta(texto)
    filtro = Q(busqueda=q)
    sueltos = terminos(texto)
    if sueltos and not tiene_operadores(texto):
        qs = qs.annotate(
            etiquetas_texto=Func(F("etiquetas"), Value(" "), function="array_to_string", output_field=CharField())
        )
        por_partes = Q()
        for termino in sueltos:
            por_partes &= (
                Q(titulo__unaccent__icontains=termino)
                | Q(etiquetas_texto__unaccent__icontains=termino)
                | Q(version_actual__nombre_original__unaccent__icontains=termino)
            )
        filtro |= por_partes
    return qs.filter(filtro).annotate(
        relevancia=SearchRank(F("busqueda"), q),
        titulo_resaltado=SearchHeadline(
            "titulo", q, config=CONFIG, start_sel=INICIO, stop_sel=FIN, highlight_all=True
        ),
    )


def resaltar_titulo(documento, texto):
    """HTML seguro con <mark> en las coincidencias del título."""
    titulo = documento.titulo or ""
    marcado = getattr(documento, "titulo_resaltado", None)
    if marcado and INICIO in marcado and marcado.replace(INICIO, "").replace(FIN, "") == titulo:
        return html.escape(marcado).replace(INICIO, "<mark>").replace(FIN, "</mark>")
    return resaltar(titulo, terminos(texto))  # coincidencia por partes de palabra


def sugerencias(parametros):
    """CU-08 A1: ideas para ajustar una búsqueda sin resultados."""
    ideas = []
    texto = limpiar(parametros.get("buscar"))
    if texto:
        ideas.append("Revisa la ortografía o usa menos palabras.")
        if tiene_operadores(texto):
            ideas.append("Quita las comillas o las exclusiones (-palabra) para ampliar la búsqueda.")
        else:
            ideas.append("Prueba con palabras más generales o con «o» entre alternativas.")
    filtros = [k for k in parametros if k not in ("buscar", "pagina", "por_pagina", "orden")]
    if filtros:
        ideas.append("Quita algunos filtros (estado, tipo, fechas, etiquetas, carpeta o firma).")
    if "carpeta" in parametros and "incluir_subcarpetas" not in parametros:
        ideas.append("Incluye las subcarpetas en la búsqueda.")
    ideas.append("Solo se muestran los documentos a los que tienes acceso.")
    return ideas
