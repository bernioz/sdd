'use client'

// Vista previa paginada: el contenido se mide una vez (oculto) y se reparte en hojas oficio
// (216 × 330 mm). Cada hoja muestra una «ventana» del mismo flujo, cortada siempre entre
// líneas (nunca a media línea) y sin partir imágenes, filas de tablas ni el bloque de firma.
// `repetido` (cabecera del contrato, logo de la resolución) se repite arriba desde la hoja 2,
// como en el PDF.
import { ReactNode, useCallback, useLayoutEffect, useRef, useState } from 'react'

const PROPORCION = 330 / 216
const INDIVISIBLES = 'img, tr, h3, h4, .office-signature, .office-res-cierre'
const MAX_HOJAS = 200

type Medidas = { alto: number; pad: [number, number, number, number]; repetido: number; cortes: number[]; total: number }

// `escala`: zoom CSS de algún contenedor (getBoundingClientRect mide ya escalado; transform y
// clip-path usan píxeles sin escalar).
function calcularCortes(flujo: HTMLElement, capacidad: number, capacidadSiguientes: number, escala: number) {
  const caja = flujo.getBoundingClientRect()
  const total = caja.height / escala
  const bloques: [number, number][] = []
  const anadir = (r: DOMRect) => { if (r.height > 0) bloques.push([(r.top - caja.top) / escala, (r.bottom - caja.top) / escala]) }
  const rango = document.createRange()
  const caminante = document.createTreeWalker(flujo, NodeFilter.SHOW_TEXT)
  for (let n = caminante.nextNode(); n; n = caminante.nextNode()) {
    if (!n.textContent?.trim()) continue
    rango.selectNodeContents(n)
    for (const r of Array.from(rango.getClientRects())) anadir(r)
  }
  flujo.querySelectorAll(INDIVISIBLES).forEach(el => {
    const r = el.getBoundingClientRect()
    if (r.height / escala <= capacidadSiguientes) anadir(r)
  })
  const candidatos = [...new Set(bloques.flat().map(v => Math.round(v * 10) / 10))].sort((a, b) => b - a)
  const valido = (c: number) => !bloques.some(([a, b]) => a < c - 0.5 && b > c + 0.5)

  const cortes = [0]
  let inicio = 0
  while (cortes.length < MAX_HOJAS) {
    const cabe = cortes.length === 1 ? capacidad : capacidadSiguientes
    if (total - inicio <= cabe + 0.5) break
    const limite = inicio + cabe
    const corte = candidatos.find(c => c > inicio + 1 && c <= limite && valido(c)) ?? limite
    cortes.push(corte)
    inicio = corte
  }
  return { cortes, total }
}

export function HojasPaginadas({ children, repetido }: { children: ReactNode; repetido?: ReactNode }) {
  const hoja = useRef<HTMLElement>(null)
  const flujo = useRef<HTMLDivElement>(null)
  const flujoRepetido = useRef<HTMLDivElement>(null)
  const [m, setM] = useState<Medidas | null>(null)

  const medir = useCallback(() => {
    const h = hoja.current, f = flujo.current
    if (!h || !f) return
    const estilo = getComputedStyle(h)
    const pad = [estilo.paddingTop, estilo.paddingRight, estilo.paddingBottom, estilo.paddingLeft].map(v => parseFloat(v) || 0) as Medidas['pad']
    const ancho = h.getBoundingClientRect().width
    const escala = h.offsetWidth ? ancho / h.offsetWidth : 1
    const alto = (ancho / escala) * PROPORCION
    const capacidad = alto - pad[0] - pad[2]
    const rep = (flujoRepetido.current?.getBoundingClientRect().height ?? 0) / escala
    const { cortes, total } = calcularCortes(f, capacidad, Math.max(capacidad - rep, 40), escala)
    const nuevo: Medidas = { alto, pad, repetido: rep, cortes, total }
    setM(previo => previo && JSON.stringify(previo) === JSON.stringify(nuevo) ? previo : nuevo)
  }, [])

  // Se vuelve a medir tras cada cambio del contenido y cuando cambia el ancho o cargan imágenes.
  useLayoutEffect(medir)
  useLayoutEffect(() => {
    const observador = new ResizeObserver(() => medir())
    for (const r of [hoja, flujo, flujoRepetido]) if (r.current) observador.observe(r.current)
    return () => observador.disconnect()
  }, [medir])

  const paginas = m ? m.cortes.map((inicio, i) => ({ inicio, fin: m.cortes[i + 1] ?? m.total })) : []
  const padding = m ? m.pad.map(v => `${v}px`).join(' ') : undefined

  return <div className="office-paginas">
    <article className="office-paper office-medidor" aria-hidden ref={hoja}>
      <div className="office-flujo" ref={flujo}>{children}</div>
      {repetido && <div className="office-flujo" ref={flujoRepetido}>{repetido}</div>}
    </article>
    {m && paginas.map((p, i) => {
      const desplazamiento = i > 0 && repetido ? m.repetido : 0
      const altoInterior = m.pad[0] + m.total + m.pad[2]
      const arriba = i === 0 ? 0 : m.pad[0] + p.inicio
      const abajo = i === paginas.length - 1 ? 0 : Math.max(0, altoInterior - m.pad[0] - p.fin)
      return <article className="office-paper office-pagina" key={i} style={{ height: m.alto }}>
        {i > 0 && repetido && <div className="office-hoja-interior" style={{ padding }}><div className="office-flujo">{repetido}</div></div>}
        <div className="office-hoja-interior" style={{ padding, transform: `translateY(${desplazamiento - p.inicio}px)`, clipPath: `inset(${arriba}px 0 ${abajo}px 0)` }}>
          <div className="office-flujo">{children}</div>
        </div>
        <span className="office-num-pagina" style={{ right: m.pad[1] }}>Página {i + 1} de {paginas.length}</span>
      </article>
    })}
  </div>
}
