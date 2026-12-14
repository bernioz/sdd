'use client'

import { ReactNode } from 'react'
import { ESTADOS, fecha } from '../lib/textos'
import type { Categoria, Estado } from '../lib/tipos'
import { Button, Icon, useDesplegable } from '../ui'

const TIPOS = [['pdf', 'PDF'], ['docx', 'Word'], ['xlsx', 'Excel'], ['pptx', 'PowerPoint'], ['png', 'PNG'], ['jpg', 'JPG']]
const FIRMAS = [['firmado', 'Firmado'], ['pendiente', 'Por firmar'], ['no_requiere', 'No requiere firma']]

export type Filtros = {
  tipo: string[]; estado: Estado[]; firma: string; categoria: string; etiquetas: string
  modificado_desde: string; modificado_hasta: string; por_vencer: boolean; visibilidad: string
}
export const FILTROS_VACIOS: Filtros = { tipo: [], estado: [], firma: '', categoria: '', etiquetas: '', modificado_desde: '', modificado_hasta: '', por_vencer: false, visibilidad: '' }

export const hayFiltros = (f: Filtros) => JSON.stringify(f) !== JSON.stringify(FILTROS_VACIOS)

/** Parámetros de `/documentos/` que corresponden a los filtros. */
export const consultaFiltros = (f: Filtros) => ({
  tipo: f.tipo, estado: f.estado, firma: f.firma, categoria: f.categoria, etiquetas: f.etiquetas,
  modificado_desde: f.modificado_desde, modificado_hasta: f.modificado_hasta,
  por_vencer: f.por_vencer || undefined, visibilidad: f.visibilidad,
})

/** Botón de filtro con su panel desplegable. Se resalta cuando el filtro está activo. */
function Filtro({ etiqueta, valor, activo, onLimpiar, children, ancho }: { etiqueta: string; valor?: string; activo: boolean; onLimpiar: () => void; children: ReactNode; ancho?: number }) {
  const { abierto, setAbierto, caja } = useDesplegable()
  return <div className="filtro" ref={caja}>
    <button type="button" className={`filtro-boton ${activo ? 'activo' : ''}`} aria-expanded={abierto} onClick={() => setAbierto(!abierto)}>
      <span>{etiqueta}{valor && <b>: {valor}</b>}</span><Icon name="chevron" size={13} className="filtro-chev"/>
    </button>
    {abierto && <div className="filtro-panel" style={ancho ? { width: ancho } : undefined}>
      {children}
      <div className="filtro-pie"><button type="button" className="sdd-enlace" onClick={onLimpiar} disabled={!activo}>Limpiar</button><Button onClick={() => setAbierto(false)}>Listo</Button></div>
    </div>}
  </div>
}

function Casillas({ opciones, valor, onChange }: { opciones: string[][]; valor: string[]; onChange: (v: string[]) => void }) {
  return <div className="filtro-opciones">{opciones.map(([v, t]) => <label key={v} className="filtro-opcion"><input type="checkbox" checked={valor.includes(v)} onChange={() => onChange(valor.includes(v) ? valor.filter(x => x !== v) : [...valor, v])}/><span>{t}</span></label>)}</div>
}

function Unica({ opciones, valor, onChange }: { opciones: { v: string; t: string }[]; valor: string; onChange: (v: string) => void }) {
  return <div className="filtro-opciones filtro-lista">{opciones.map(o => <label key={o.v} className="filtro-opcion"><input type="radio" checked={valor === o.v} onChange={() => onChange(o.v)}/><span>{o.t}</span></label>)}</div>
}

/** Resume una selección múltiple: «PDF», «PDF y 2 más». */
const resumen = (sel: string[], opciones: string[][]) => !sel.length ? undefined : `${opciones.find(o => o[0] === sel[0])?.[1] ?? sel[0]}${sel.length > 1 ? ` y ${sel.length - 1} más` : ''}`

/** Fila de filtros desplegables (tipo, estado, firma, categoría, fecha y más). */
export function BarraFiltros({ f, onCambio, categorias }: { f: Filtros; onCambio: (f: Filtros) => void; categorias: Categoria[] }) {
  const set = <K extends keyof Filtros>(k: K, v: Filtros[K]) => onCambio({ ...f, [k]: v })
  const masActivos = [f.etiquetas, f.visibilidad, f.por_vencer].filter(Boolean).length
  return <div className="filtros-barra">
    <Icon name="filter" size={16} className="filtros-icono"/>
    <Filtro etiqueta="Tipo" valor={resumen(f.tipo, TIPOS)} activo={f.tipo.length > 0} onLimpiar={() => set('tipo', [])}><Casillas opciones={TIPOS} valor={f.tipo} onChange={v => set('tipo', v)}/></Filtro>
    <Filtro etiqueta="Estado" valor={resumen(f.estado, Object.entries(ESTADOS))} activo={f.estado.length > 0} onLimpiar={() => set('estado', [])}><Casillas opciones={Object.entries(ESTADOS)} valor={f.estado} onChange={v => set('estado', v as Estado[])}/></Filtro>
    <Filtro etiqueta="Firma" valor={FIRMAS.find(x => x[0] === f.firma)?.[1]} activo={!!f.firma} onLimpiar={() => set('firma', '')}><Unica opciones={[{ v: '', t: 'Cualquiera' }, ...FIRMAS.map(([v, t]) => ({ v, t }))]} valor={f.firma} onChange={v => set('firma', v)}/></Filtro>
    <Filtro etiqueta="Categoría" valor={categorias.find(c => String(c.id) === f.categoria)?.nombre} activo={!!f.categoria} onLimpiar={() => set('categoria', '')}>
      <Unica opciones={[{ v: '', t: 'Todas' }, ...categorias.map(c => ({ v: String(c.id), t: c.nombre }))]} valor={f.categoria} onChange={v => set('categoria', v)}/>
    </Filtro>
    <Filtro etiqueta="Fecha" valor={f.modificado_desde || f.modificado_hasta ? `${f.modificado_desde ? fecha(f.modificado_desde) : '…'} – ${f.modificado_hasta ? fecha(f.modificado_hasta) : 'hoy'}` : undefined} activo={!!(f.modificado_desde || f.modificado_hasta)} onLimpiar={() => onCambio({ ...f, modificado_desde: '', modificado_hasta: '' })} ancho={300}>
      <p className="filtro-nota">Fecha de última modificación.</p>
      <label className="sdd-campo"><span>Desde</span><input type="date" value={f.modificado_desde} onChange={e => set('modificado_desde', e.target.value)}/></label>
      <label className="sdd-campo"><span>Hasta</span><input type="date" value={f.modificado_hasta} onChange={e => set('modificado_hasta', e.target.value)}/></label>
    </Filtro>
    <Filtro etiqueta="Más filtros" valor={masActivos ? String(masActivos) : undefined} activo={masActivos > 0} onLimpiar={() => onCambio({ ...f, etiquetas: '', visibilidad: '', por_vencer: false })} ancho={300}>
      <label className="sdd-campo"><span>Etiquetas (separadas por coma)</span><input value={f.etiquetas} onChange={e => set('etiquetas', e.target.value)} placeholder="arriendo, 2026"/></label>
      <label className="sdd-campo"><span>Visibilidad</span><select value={f.visibilidad} onChange={e => set('visibilidad', e.target.value)}><option value="">Cualquiera</option><option value="PUBLICO">Público</option><option value="RESTRINGIDO">Restringido</option></select></label>
      <label className="filtro-opcion"><input type="checkbox" checked={f.por_vencer} onChange={e => set('por_vencer', e.target.checked)}/><span>Por vencer (próximos 30 días)</span></label>
    </Filtro>
    {hayFiltros(f) && <button className="filtros-limpiar" onClick={() => onCambio(FILTROS_VACIOS)}><Icon name="close" size={14}/>Quitar filtros</button>}
  </div>
}
