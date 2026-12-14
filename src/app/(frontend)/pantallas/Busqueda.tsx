'use client'

import { FormEvent, ReactNode, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { colorTipo, ESTADOS, fecha } from '../lib/textos'
import type { Carpeta, Categoria, DocumentoLista, Estado, Paginado } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Button, Cargando, EmptyState, FileMark, Icon, PageTitle, Paginacion, Status, useCarga, useDesplegable } from '../ui'
import { rutaCarpeta } from './Documentos'

const POR_PAGINA = 20
const TIPOS = [['pdf', 'PDF'], ['docx', 'Word'], ['xlsx', 'Excel'], ['pptx', 'PowerPoint'], ['png', 'PNG'], ['jpg', 'JPG']]
const FIRMAS = [['firmado', 'Firmado'], ['pendiente', 'Por firmar'], ['no_requiere', 'No requiere firma']]

type Filtros = {
  tipo: string[]; estado: Estado[]; firma: string; carpeta: string; categoria: string; etiquetas: string
  modificado_desde: string; modificado_hasta: string; por_vencer: boolean; visibilidad: string; favoritos: boolean
}
const VACIO: Filtros = { tipo: [], estado: [], firma: '', carpeta: '', categoria: '', etiquetas: '', modificado_desde: '', modificado_hasta: '', por_vencer: false, visibilidad: '', favoritos: false }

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

export function Busqueda() {
  const { ruta, abrirDocumento } = useApp()
  const [entrada, setEntrada] = useState(ruta.texto ?? '')
  const [texto, setTexto] = useState(ruta.texto ?? '')
  const [f, setF] = useState<Filtros>(VACIO)
  const [orden, setOrden] = useState('')
  const [pagina, setPagina] = useState(1)
  const set = <K extends keyof Filtros>(k: K, v: Filtros[K]) => { setF(x => ({ ...x, [k]: v })); setPagina(1) }

  const carpetas = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  const categorias = useCarga(() => api<Paginado<Categoria>>('/categorias/', { query: { por_pagina: 100, orden: 'nombre' } }), [])
  const opcionesCarpeta = useMemo(() => (carpetas.datos ?? []).map(c => ({ id: c.id, nombre: rutaCarpeta(carpetas.datos ?? [], c.id) })).sort((a, b) => a.nombre.localeCompare(b.nombre)), [carpetas.datos])

  const resultados = useCarga(() => api<Paginado<DocumentoLista>>('/documentos/', { query: {
    buscar: texto || undefined, tipo: f.tipo, estado: f.estado, firma: f.firma, carpeta: f.carpeta, incluir_subcarpetas: f.carpeta ? true : undefined,
    categoria: f.categoria, etiquetas: f.etiquetas, modificado_desde: f.modificado_desde, modificado_hasta: f.modificado_hasta,
    por_vencer: f.por_vencer || undefined, visibilidad: f.visibilidad, favoritos: f.favoritos || undefined,
    orden: orden || (texto ? undefined : '-fecha_actualizacion'), pagina, por_pagina: POR_PAGINA,
  } }), [texto, JSON.stringify(f), orden, pagina])

  const masActivos = [f.etiquetas, f.visibilidad, f.por_vencer, f.favoritos].filter(Boolean).length
  const hayFiltros = JSON.stringify(f) !== JSON.stringify(VACIO)
  const buscar = (e: FormEvent) => { e.preventDefault(); setTexto(entrada.trim()); setPagina(1) }
  const filas = resultados.datos?.results ?? []

  return <div className="page search-page">
    <PageTitle title="Búsqueda avanzada" description="Busca en título, etiquetas y nombre del archivo. Entiende plurales y no distingue tildes."/>
    <form className="advanced-search" onSubmit={buscar}><Icon name="search"/><input value={entrada} onChange={e => setEntrada(e.target.value)} placeholder='Ej.: contrato arriendo  ·  "frase exacta"  ·  contrato -borrador  ·  bodega o local'/><Button type="submit">Buscar</Button></form>
    <div className="filtros-barra">
      <Icon name="filter" size={16} className="filtros-icono"/>
      <Filtro etiqueta="Tipo" valor={resumen(f.tipo, TIPOS)} activo={f.tipo.length > 0} onLimpiar={() => set('tipo', [])}><Casillas opciones={TIPOS} valor={f.tipo} onChange={v => set('tipo', v)}/></Filtro>
      <Filtro etiqueta="Estado" valor={resumen(f.estado, Object.entries(ESTADOS))} activo={f.estado.length > 0} onLimpiar={() => set('estado', [])}><Casillas opciones={Object.entries(ESTADOS)} valor={f.estado} onChange={v => set('estado', v as Estado[])}/></Filtro>
      <Filtro etiqueta="Firma" valor={FIRMAS.find(x => x[0] === f.firma)?.[1]} activo={!!f.firma} onLimpiar={() => set('firma', '')}><Unica opciones={[{ v: '', t: 'Cualquiera' }, ...FIRMAS.map(([v, t]) => ({ v, t }))]} valor={f.firma} onChange={v => set('firma', v)}/></Filtro>
      <Filtro etiqueta="Carpeta" valor={opcionesCarpeta.find(c => String(c.id) === f.carpeta)?.nombre} activo={!!f.carpeta} onLimpiar={() => set('carpeta', '')} ancho={320}>
        <p className="filtro-nota">Incluye las subcarpetas.</p>
        <Unica opciones={[{ v: '', t: 'Todas las carpetas' }, ...opcionesCarpeta.map(c => ({ v: String(c.id), t: c.nombre }))]} valor={f.carpeta} onChange={v => set('carpeta', v)}/>
      </Filtro>
      <Filtro etiqueta="Categoría" valor={categorias.datos?.results.find(c => String(c.id) === f.categoria)?.nombre} activo={!!f.categoria} onLimpiar={() => set('categoria', '')}>
        <Unica opciones={[{ v: '', t: 'Todas' }, ...(categorias.datos?.results ?? []).map(c => ({ v: String(c.id), t: c.nombre }))]} valor={f.categoria} onChange={v => set('categoria', v)}/>
      </Filtro>
      <Filtro etiqueta="Fecha" valor={f.modificado_desde || f.modificado_hasta ? `${f.modificado_desde ? fecha(f.modificado_desde) : '…'} – ${f.modificado_hasta ? fecha(f.modificado_hasta) : 'hoy'}` : undefined} activo={!!(f.modificado_desde || f.modificado_hasta)} onLimpiar={() => { set('modificado_desde', ''); set('modificado_hasta', '') }} ancho={300}>
        <p className="filtro-nota">Fecha de última modificación.</p>
        <label className="sdd-campo"><span>Desde</span><input type="date" value={f.modificado_desde} onChange={e => set('modificado_desde', e.target.value)}/></label>
        <label className="sdd-campo"><span>Hasta</span><input type="date" value={f.modificado_hasta} onChange={e => set('modificado_hasta', e.target.value)}/></label>
      </Filtro>
      <Filtro etiqueta="Más filtros" valor={masActivos ? String(masActivos) : undefined} activo={masActivos > 0} onLimpiar={() => setF(x => ({ ...x, etiquetas: '', visibilidad: '', por_vencer: false, favoritos: false }))} ancho={300}>
        <label className="sdd-campo"><span>Etiquetas (separadas por coma)</span><input value={f.etiquetas} onChange={e => set('etiquetas', e.target.value)} placeholder="arriendo, 2026"/></label>
        <label className="sdd-campo"><span>Visibilidad</span><select value={f.visibilidad} onChange={e => set('visibilidad', e.target.value)}><option value="">Cualquiera</option><option value="PUBLICO">Público</option><option value="RESTRINGIDO">Restringido</option></select></label>
        <label className="filtro-opcion"><input type="checkbox" checked={f.por_vencer} onChange={e => set('por_vencer', e.target.checked)}/><span>Por vencer (próximos 30 días)</span></label>
        <label className="filtro-opcion"><input type="checkbox" checked={f.favoritos} onChange={e => set('favoritos', e.target.checked)}/><span>Solo mis favoritos</span></label>
      </Filtro>
      {hayFiltros && <button className="filtros-limpiar" onClick={() => { setF(VACIO); setPagina(1) }}><Icon name="close" size={14}/>Quitar filtros</button>}
    </div>
    <div className="search-layout sdd-sin-lateral">
      <section className="search-results">
        <div className="results-head"><div><strong>{resultados.datos?.count ?? 0} resultado{resultados.datos?.count === 1 ? '' : 's'}</strong>{texto && <span> para «{texto}»</span>}</div>
          <select value={orden} onChange={e => { setOrden(e.target.value); setPagina(1) }}><option value="">{texto ? 'Más relevantes' : 'Más recientes'}</option><option value="-fecha_actualizacion">Última modificación</option><option value="titulo">Nombre (A-Z)</option><option value="fecha_vencimiento">Vencimiento</option></select></div>
        {resultados.cargando ? <Cargando texto="Buscando documentos..."/> : resultados.error ? <Alerta>{resultados.error}</Alerta> : filas.length === 0 ?
          <EmptyState icon="search" title="No encontramos resultados" text={resultados.datos?.sugerencias?.join(' ') || 'Prueba con otras palabras o quita algún filtro.'} action="Limpiar búsqueda" onAction={() => { setEntrada(''); setTexto(''); setF(VACIO) }}/> :
          <div className="result-list">{filas.map(d => <button key={d.id} onClick={() => abrirDocumento(d.id)}><FileMark type={d.tipo} color={colorTipo(d.tipo)}/><div>
            <div><strong>{d.resaltado ? <span dangerouslySetInnerHTML={{ __html: d.resaltado }}/> : d.titulo}</strong><Status>{d.estado}</Status></div>
            <p>{d.categoria.nombre}{d.etiquetas.length > 0 && ` · ${d.etiquetas.join(', ')}`}{d.fecha_vencimiento && ` · vence el ${fecha(d.fecha_vencimiento)}`}</p>
            <small><Icon name="folder" size={13}/> {d.carpeta.nombre} · {d.propietario.nombre_completo} · {fecha(d.fecha_actualizacion)}</small></div><Icon name="chevron"/></button>)}</div>}
        <Paginacion pagina={pagina} total={resultados.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina}/>
      </section>
    </div>
  </div>
}
