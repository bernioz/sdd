// Genera src/app/(frontend)/tema-oscuro.css a partir de styles.css.
//
// styles.css tiene los colores escritos a mano (no usa variables), así que en
// vez de duplicar cada regla a mano, este script recorre todas las reglas y
// emite, bajo html[data-tema="oscuro"], solo las declaraciones con color,
// con el color convertido a su equivalente oscuro:
//   - fondos y bordes claros  → superficies oscuras (mismo tono, menos saturación);
//   - textos oscuros          → textos claros;
//   - colores de marca (saturados, luminosidad media) y transparencias se mantienen.
// La hoja del oficio (vista previa del documento) se deja igual: es papel.
//
// Uso: corepack pnpm tema:oscuro   (ejecutarlo cada vez que cambie styles.css)

import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import postcss from 'postcss'

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const ENTRADA = path.join(raiz, 'src/app/(frontend)/styles.css')
const SALIDA = path.join(raiz, 'src/app/(frontend)/tema-oscuro.css')
const PREFIJO = 'html[data-tema="oscuro"]'

// Selectores que pertenecen a la hoja de papel del oficio: no se oscurecen.
const PAPEL = /\.(office-(paper|body|body-blocks|data-table|date|distribution|letterhead|parties|reference|signature)|attachment-[a-z-]+)(?![-\w])/

const PROPS_TEXTO = new Set(['color', 'caret-color', 'fill', 'stroke', '-webkit-text-fill-color', 'text-decoration-color'])
// Propiedades de color: se copian aunque no cambien, para que entre las reglas
// oscuras se mantenga la misma cascada que en claro (si no, una regla genérica
// oscurecida le ganaría a una específica con «transparent» o una variable).
const PROPS_COLOR = /^(color|background(-color|-image)?|border(-(top|right|bottom|left|block|inline))?(-color)?|outline(-color)?|box-shadow|fill|stroke|caret-color|accent-color|text-decoration-color|-webkit-text-fill-color)$/

const COLOR = /#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)|\b(white|black)\b/g

// Variables de marca oscuras que se usan como color de texto: en oscuro se aclaran.
// (Cuando se usan como fondo, p. ej. un botón, se mantienen.)
const VARIABLES_TEXTO = {
  '--sm-profundo': '#7fd3e6',
  '--sm-celeste-osc': '#5cc8e0',
  '--corp-deep': '#7fd3e6',
}

const limitar = (v, a, b) => Math.min(b, Math.max(a, v))

function leer(token) {
  const t = token.toLowerCase()
  if (t === 'white') return { r: 255, g: 255, b: 255, a: 1 }
  if (t === 'black') return { r: 0, g: 0, b: 0, a: 1 }
  if (t.startsWith('#')) {
    let h = t.slice(1)
    if (h.length === 3 || h.length === 4) h = [...h].map(c => c + c).join('')
    if (h.length !== 6 && h.length !== 8) return null
    const n = i => parseInt(h.slice(i, i + 2), 16)
    return { r: n(0), g: n(2), b: n(4), a: h.length === 8 ? n(6) / 255 : 1 }
  }
  const partes = t.replace(/rgba?\(|\)/g, '').split(/[\s,/]+/).filter(Boolean)
  if (partes.length < 3) return null
  const [r, g, b] = partes.slice(0, 3).map(Number)
  const a = partes[3] === undefined ? 1 : partes[3].endsWith('%') ? parseFloat(partes[3]) / 100 : Number(partes[3])
  return [r, g, b, a].some(Number.isNaN) ? null : { r, g, b, a }
}

function aHsl({ r, g, b }) {
  r /= 255; g /= 255; b /= 255
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2
  if (max === min) return { h: 0, s: 0, l }
  const d = max - min
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
  const h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return { h: h * 60, s, l }
}

function aHex({ h, s, l }) {
  const k = n => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = n => Math.round(255 * (l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)))))
  return '#' + [f(0), f(8), f(4)].map(v => v.toString(16).padStart(2, '0')).join('')
}

function conAlfa(hex, a) {
  if (a >= 1) return hex
  const n = i => parseInt(hex.slice(i, i + 2), 16)
  return `rgba(${n(1)},${n(3)},${n(5)},${a})`
}

function oscurecer(token, esTexto) {
  const c = leer(token)
  if (!c || c.a < 0.85) return token // transparencias y sombras: se mantienen
  let { h, s, l } = aHsl(c)
  // Grises puros → gris azulado, a juego con la paleta de la aplicación.
  if (s < 0.08) { h = 215; s = esTexto ? 0.15 : 0.2 }
  if (esTexto) {
    if (l >= 0.6) return token // ya es claro (p. ej. texto blanco sobre botón de marca)
    return conAlfa(aHex({ h, s: Math.min(s, 0.7), l: limitar(0.95 - l * 0.75, 0.5, 0.93) }), c.a)
  }
  if (l <= 0.5) return token // fondos ya oscuros o de marca
  if (s > 0.45 && l < 0.7) return token // color de marca
  return conAlfa(aHex({ h, s: Math.min(s, 0.4), l: limitar(0.13 + (1 - l) * 0.9, 0.13, 0.5) }), c.a)
}

function prefijar(selector) {
  return selector.split(',').map(s => {
    s = s.trim()
    if (s.startsWith(':root')) return PREFIJO + s.slice(5)
    if (/^html\b/.test(s)) return PREFIJO + s.slice(4)
    return `${PREFIJO} ${s}`
  }).join(',\n')
}

function convertirRegla(regla) {
  const selectores = regla.selectors.filter(s => !PAPEL.test(s))
  if (!selectores.length) return null
  const nueva = postcss.rule({ selector: prefijar(selectores.join(',')) })
  regla.each(nodo => {
    if (nodo.type !== 'decl') return
    const prop = nodo.prop.toLowerCase()
    const esTexto = PROPS_TEXTO.has(prop) || /^--.*(tinta|texto)/.test(prop)
    let valor = nodo.value.replace(COLOR, t => oscurecer(t, esTexto))
    if (esTexto) valor = valor.replace(/var\((--[\w-]+)\)/g, (v, nombre) => VARIABLES_TEXTO[nombre] ?? v)
    if (valor !== nodo.value || PROPS_COLOR.test(prop)) nueva.append({ prop: nodo.prop, value: valor, important: nodo.important })
  })
  return nueva.nodes.length ? nueva : null
}

function convertir(contenedor, destino) {
  contenedor.each(nodo => {
    if (nodo.type === 'rule') {
      const r = convertirRegla(nodo)
      if (r) destino.append(r)
    } else if (nodo.type === 'atrule' && ['media', 'supports', 'layer'].includes(nodo.name) && nodo.nodes) {
      // @layer base se aplana: las reglas sin capa ganan a Tailwind y a la base.
      if (nodo.name === 'layer') return convertir(nodo, destino)
      const copia = postcss.atRule({ name: nodo.name, params: nodo.params, nodes: [] })
      convertir(nodo, copia)
      if (copia.nodes?.length) destino.append(copia)
    }
  })
}

const entrada = postcss.parse(readFileSync(ENTRADA, 'utf8'), { from: ENTRADA })
const salida = postcss.root()
convertir(entrada, salida)

const cabecera = `/* ARCHIVO GENERADO por scripts/generar-tema-oscuro.mjs a partir de styles.css.
   No editar a mano: los ajustes van en tema-oscuro-extra.css. */
`
writeFileSync(SALIDA, cabecera + salida.toString() + '\n')
console.log(`tema-oscuro.css: ${salida.nodes.length} bloques generados.`)
