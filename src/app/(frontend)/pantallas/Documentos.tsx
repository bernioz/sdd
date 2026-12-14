'use client'

import { FormEvent, useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { colorTipo, fecha, tamano } from '../lib/textos'
import type { Carpeta, Categoria, DocumentoLista, Paginado } from '../lib/tipos'
import { esAdmin, useApp } from '../contexto'
import { Alerta, Avatar, Button, Cargando, EmptyState, FileMark, Icon, Modal, PageTitle, Paginacion, Status, useAccion, useCarga } from '../ui'
import { BarraFiltros, consultaFiltros, FILTROS_VACIOS, hayFiltros, type Filtros } from './Filtros'

const POR_PAGINA = 20
const ORDENES: [string, string][] = [
  ['-fecha_actualizacion', 'Última modificación'], ['titulo', 'Nombre (A-Z)'], ['-titulo', 'Nombre (Z-A)'],
  ['-fecha_creacion', 'Más recientes'], ['fecha_vencimiento', 'Vencimiento'], ['estado', 'Estado'], ['-tamano', 'Tamaño'],
]

export type NodoCarpeta = Carpeta & { hijos: NodoCarpeta[] }

export function arbolDe(carpetas: Carpeta[]): NodoCarpeta[] {
  const nodos = new Map<number, NodoCarpeta>(carpetas.map(c => [c.id, { ...c, hijos: [] }]))
  const raices: NodoCarpeta[] = []
  for (const nodo of nodos.values()) {
    const padre = nodo.padre_visible ? nodos.get(nodo.padre_visible) : undefined
    if (padre) padre.hijos.push(nodo)
    else raices.push(nodo)
  }
  return raices
}

export function rutaCarpeta(carpetas: Carpeta[], id?: number | null): string {
  const porId = new Map(carpetas.map(c => [c.id, c]))
  const partes: string[] = []
  let actual = id ? porId.get(id) : undefined
  while (actual) { partes.unshift(actual.nombre); actual = actual.padre_visible ? porId.get(actual.padre_visible) : undefined }
  return partes.join(' / ')
}

function Arbol({ nodos, activa, abiertas, onAbrir, onElegir }: { nodos: NodoCarpeta[]; activa?: number; abiertas: Set<number>; onAbrir: (id: number) => void; onElegir: (id: number) => void }) {
  return <>{nodos.map(n => <div key={n.id}>
    <div className={`tree-item ${activa === n.id ? 'active' : ''}`} title={n.nivel_acceso === 'LECTURA' ? 'Solo lectura' : undefined}>
      <button className="sdd-tree-toggle" onClick={() => onAbrir(n.id)} disabled={!n.hijos.length} aria-label={abiertas.has(n.id) ? 'Contraer' : 'Expandir'}><Icon name="chevron" size={13} className={abiertas.has(n.id) ? 'rotated' : ''}/></button>
      <button className="sdd-tree-name" onClick={() => onElegir(n.id)}><Icon name="folder" size={17}/><span>{n.nombre}</span>{n.nivel_acceso === 'LECTURA' && <Icon name="eye" size={13}/>}</button>
    </div>
    {abiertas.has(n.id) && n.hijos.length > 0 && <div className="tree-children"><Arbol nodos={n.hijos} activa={activa} abiertas={abiertas} onAbrir={onAbrir} onElegir={onElegir}/></div>}
  </div>)}</>
}

/** Carpetas en orden de árbol con su nivel, para listarlas sangradas en un <select>. */
function aplanar(nodos: NodoCarpeta[], nivel = 0): [NodoCarpeta, number][] {
  return [...nodos].sort((a, b) => a.nombre.localeCompare(b.nombre, 'es')).flatMap(n => [[n, nivel] as [NodoCarpeta, number], ...aplanar(n.hijos, nivel + 1)])
}

function ModalCarpeta({ carpeta, padre, carpetas, admin, onClose, onListo }: { carpeta?: Carpeta; padre?: Carpeta; carpetas: Carpeta[]; admin: boolean; onClose: () => void; onListo: (creada?: Carpeta) => void }) {
  // Dónde se puede crear: en la raíz solo un administrador; dentro, donde se tenga Edición (lo valida también el backend).
  const destinos = useMemo(() => aplanar(arbolDe(carpetas)).filter(([c]) => admin || c.nivel_acceso === 'EDICION'), [carpetas, admin])
  const inicial = padre && destinos.some(([c]) => c.id === padre.id) ? String(padre.id) : admin ? '' : String(destinos[0]?.[0].id ?? '')
  const [nombre, setNombre] = useState(carpeta?.nombre ?? '')
  const [ubicacion, setUbicacion] = useState(inicial)
  const { ocupado, error, ejecutar } = useAccion()
  const sinDestino = !carpeta && !admin && destinos.length === 0
  const guardar = async (e: FormEvent) => {
    e.preventDefault()
    let creada: Carpeta | undefined
    const ok = await ejecutar(async () => {
      if (carpeta) await api(`/carpetas/${carpeta.id}/`, { method: 'PATCH', json: { nombre } })
      else creada = await api<Carpeta>('/carpetas/', { json: { nombre, padre: ubicacion ? Number(ubicacion) : null } })
    })
    if (ok) onListo(creada)
  }
  const ruta = ubicacion ? rutaCarpeta(carpetas, Number(ubicacion)) : ''
  return <Modal titulo={carpeta ? 'Renombrar carpeta' : 'Nueva carpeta'} subtitulo={carpeta ? carpeta.nombre : ruta ? `Dentro de ${ruta}` : 'Carpeta principal'} onClose={onClose}
    footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" form="form-carpeta" icon="check" disabled={ocupado || !nombre.trim() || sinDestino}>Guardar</Button></>}>
    <form id="form-carpeta" onSubmit={guardar} className="sdd-form">
      <Alerta>{error}</Alerta>
      <label className="sdd-campo"><span>Nombre</span><input autoFocus value={nombre} onChange={e => setNombre(e.target.value)} maxLength={120}/></label>
      {!carpeta && <label className="sdd-campo"><span>Crear dentro de</span>
        <select value={ubicacion} onChange={e => setUbicacion(e.target.value)} disabled={sinDestino}>
          {admin && <option value="">Ninguna: carpeta principal</option>}
          {destinos.map(([c, nivel]) => <option key={c.id} value={c.id}>{'    '.repeat(nivel)}{c.nombre}</option>)}
        </select>
      </label>}
      {!carpeta && <small className="sdd-ayuda">{sinDestino ? 'No tienes permiso de edición en ninguna carpeta. Pide acceso a un administrador.'
        : ubicacion ? 'La subcarpeta hereda los permisos de su carpeta padre.' : 'Una carpeta principal parte sin acceso para los demás: asigna permisos en Administración › Permisos.'}</small>}
    </form>
  </Modal>
}

export type Modo = 'explorar' | 'papelera'

export function Documentos({ modo = 'explorar' }: { modo?: Modo }) {
  const { usuario, ruta, abrirDocumento, ir, avisar } = useApp()
  const [carpetaId, setCarpetaId] = useState<number | undefined>(ruta.carpetaId)
  const [abiertas, setAbiertas] = useState<Set<number>>(new Set())
  const [grid, setGrid] = useState(false)
  const [buscar, setBuscar] = useState(ruta.texto ?? '')
  const [texto, setTexto] = useState(ruta.texto ?? '')
  const [filtros, setFiltros] = useState<Filtros>(ruta.seccion === 'por-vencer' ? { ...FILTROS_VACIOS, por_vencer: true } : FILTROS_VACIOS)
  const [orden, setOrden] = useState('')
  const [pagina, setPagina] = useState(1)
  const [seleccion, setSeleccion] = useState<number[]>([])
  const [modal, setModal] = useState<null | 'nueva' | 'renombrar'>(null)
  // «Crear carpeta» desde la barra superior abre directamente el formulario.
  useEffect(() => { if (modo === 'explorar' && ruta.seccion === 'nueva-carpeta') setModal('nueva') }, [ruta, modo])
  const accion = useAccion()

  const carpetas = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  const categorias = useCarga(() => api<Paginado<Categoria>>('/categorias/', { query: { por_pagina: 100, orden: 'nombre' } }), [])
  const lista = useCarga(() => api<Paginado<DocumentoLista>>('/documentos/', {
    query: {
      carpeta: modo === 'explorar' ? carpetaId : undefined, incluir_subcarpetas: modo === 'explorar' && carpetaId ? true : undefined,
      buscar: texto || undefined, ...consultaFiltros(filtros),
      // Con texto, por defecto se ordena por relevancia.
      orden: orden || (texto ? undefined : '-fecha_actualizacion'), pagina, por_pagina: POR_PAGINA,
      papelera: modo === 'papelera' ? true : undefined,
    },
  }), [carpetaId, texto, JSON.stringify(filtros), orden, pagina, modo])
  const buscando = !!texto || hayFiltros(filtros)
  const limpiarBusqueda = () => { setTexto(''); setBuscar(''); setFiltros(FILTROS_VACIOS); setPagina(1) }

  const arbol = useMemo(() => arbolDe(carpetas.datos ?? []), [carpetas.datos])
  const carpeta = carpetas.datos?.find(c => c.id === carpetaId)
  const migas = carpeta ? rutaCarpeta(carpetas.datos ?? [], carpeta.id).split(' / ') : []
  const puedeEditarCarpeta = esAdmin(usuario) || carpeta?.nivel_acceso === 'EDICION'
  // Crear carpetas: un admin siempre (también en la raíz); el resto, si tiene Edición en alguna.
  const puedeCrearCarpeta = esAdmin(usuario) || (carpetas.datos ?? []).some(c => c.nivel_acceso === 'EDICION')
  const filas = lista.datos?.results ?? []

  const elegir = (id?: number) => { setCarpetaId(id); setPagina(1); setSeleccion([]); if (id) setAbiertas(a => new Set(a).add(id)) }
  const alternar = (id: number) => setAbiertas(a => { const n = new Set(a); n.has(id) ? n.delete(id) : n.add(id); return n })
  const marcar = (id: number) => setSeleccion(s => s.includes(id) ? s.filter(x => x !== id) : [...s, id])

  const masivo = async (tipo: 'papelera' | 'restaurar') => {
    const ok = await accion.ejecutar(async () => {
      for (const id of seleccion) {
        if (tipo === 'papelera') await api(`/documentos/${id}/papelera/`, { method: 'POST', json: {} })
        if (tipo === 'restaurar') await api(`/documentos/${id}/restaurar/`, { method: 'POST' })
      }
    })
    if (ok) avisar(tipo === 'papelera' ? 'Enviado a la papelera.' : 'Documentos restaurados.')
    setSeleccion([])
    lista.recargar()
  }

  const eliminarCarpeta = async () => {
    if (!carpeta || !window.confirm(`¿Eliminar la carpeta «${carpeta.nombre}»? Solo se puede si está vacía.`)) return
    const ok = await accion.ejecutar(() => api(`/carpetas/${carpeta.id}/`, { method: 'DELETE' }))
    if (ok) { avisar('Carpeta eliminada.'); elegir(carpeta.padre_visible ?? undefined); carpetas.recargar() }
  }

  const titulos: Record<Modo, [string, string]> = {
    explorar: ['Documentos', 'Explora las carpetas o busca por título, etiquetas y nombre del archivo (entiende plurales y no distingue tildes).'],
    papelera: ['Papelera', 'Documentos enviados a la papelera. Puedes restaurarlos.'],
  }

  const tabla = <section className="file-area panel">
    <div className="sdd-doc-busqueda">
      <form className="advanced-search" onSubmit={e => { e.preventDefault(); setTexto(buscar.trim()); setPagina(1) }} role="search">
        <Icon name="search"/>
        <input value={buscar} onChange={e => setBuscar(e.target.value)} placeholder={carpeta && modo === 'explorar' ? `Buscar en ${carpeta.nombre} y sus subcarpetas` : 'Buscar por título, etiquetas o nombre del archivo  ·  "frase exacta"  ·  contrato -borrador'}/>
        {buscar && <button type="button" className="sdd-limpiar-busqueda" onClick={() => { setBuscar(''); setTexto(''); setPagina(1) }} aria-label="Borrar búsqueda"><Icon name="close" size={15}/></button>}
        <Button type="submit">Buscar</Button>
      </form>
      <BarraFiltros f={filtros} onCambio={v => { setFiltros(v); setPagina(1) }} categorias={categorias.datos?.results ?? []}/>
    </div>
    {seleccion.length > 0 ? <div className="bulkbar"><strong>{seleccion.length} seleccionado{seleccion.length > 1 ? 's' : ''}</strong><span/>
      {modo === 'papelera' ? <Button variant="ghost" icon="refresh" onClick={() => masivo('restaurar')} disabled={accion.ocupado}>Restaurar</Button> : <>
        <Button variant="ghost" icon="trash" onClick={() => masivo('papelera')} disabled={accion.ocupado}>Enviar a papelera</Button></>}
      <button onClick={() => setSeleccion([])} aria-label="Cancelar selección"><Icon name="close"/></button></div> :
      <div className="file-toolbar">
        <div className="sdd-conteo"><strong>{lista.datos?.count ?? 0} documento{lista.datos?.count === 1 ? '' : 's'}</strong>{texto && <span> para «{texto}»</span>}{buscando && <button className="sdd-enlace" onClick={limpiarBusqueda}>Limpiar búsqueda</button>}</div>
        <span className="sdd-espacio"/>
        <label className="sdd-select-inline"><Icon name="sort" size={15}/><select value={orden} onChange={e => { setOrden(e.target.value); setPagina(1) }}><option value="">{texto ? 'Más relevantes' : 'Última modificación'}</option>{ORDENES.filter(([v]) => texto || v !== '-fecha_actualizacion').map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>
        <div className="view-toggle"><button className={!grid ? 'active' : ''} onClick={() => setGrid(false)} title="Vista de lista"><Icon name="list" size={17}/></button><button className={grid ? 'active' : ''} onClick={() => setGrid(true)} title="Vista de cuadrícula"><Icon name="grid" size={17}/></button></div>
      </div>}
    <Alerta onClose={() => accion.setError('')}>{accion.error}</Alerta>
    {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : filas.length === 0 ?
      buscando ? <EmptyState icon="search" title="No encontramos resultados" text={lista.datos?.sugerencias?.join(' ') || 'Prueba con otras palabras, quita algún filtro o elige otra carpeta.'} action="Limpiar búsqueda" onAction={limpiarBusqueda}/> :
      <EmptyState icon={modo === 'papelera' ? 'trash' : 'file'} title={modo === 'papelera' ? 'La papelera está vacía' : 'No hay documentos aquí'} text={modo === 'explorar' ? 'Sube un documento o elige otra carpeta.' : 'Los documentos que envíes a la papelera aparecerán aquí.'} action={modo === 'explorar' ? 'Subir documento' : undefined} onAction={() => ir('subir', { carpetaId })}/> :
      !grid ? <div className="doc-table">
        <div className="table-row table-head"><input type="checkbox" aria-label="Seleccionar todos" checked={seleccion.length === filas.length} onChange={() => setSeleccion(seleccion.length === filas.length ? [] : filas.map(d => d.id))}/><span>Nombre</span><span>Tipo</span><span>Estado</span><span>Propietario</span><span>Última modificación</span><span>Tamaño</span><i/></div>
        {filas.map(d => <div className={`table-row ${seleccion.includes(d.id) ? 'selected' : ''}`} key={d.id}>
          <input type="checkbox" checked={seleccion.includes(d.id)} onChange={() => marcar(d.id)} aria-label={`Seleccionar ${d.titulo}`}/>
          <button className="table-name" onClick={() => abrirDocumento(d.id)}><FileMark type={d.tipo} color={colorTipo(d.tipo)}/><span><strong>{d.resaltado ? <span dangerouslySetInnerHTML={{ __html: d.resaltado }}/> : d.titulo}{d.firmado && <Icon name="lock" size={12} className="signed-lock"/>}{d.visibilidad === 'RESTRINGIDO' && <em className="sdd-restringido" title="Restringido">Restringido</em>}</strong><small>{d.carpeta.nombre} · {d.categoria.nombre}{d.etiquetas.length > 0 && ` · ${d.etiquetas.join(', ')}`}{d.fecha_vencimiento && ` · vence el ${fecha(d.fecha_vencimiento)}`}</small></span></button>
          <span>{d.tipo.toUpperCase()}</span><Status>{d.estado}</Status><span className="table-owner"><Avatar nombre={d.propietario.nombre_completo} id={d.propietario.id}/>{d.propietario.nombre_completo}</span><span>{fecha(d.fecha_actualizacion)}</span><span>{tamano(d.tamano)}</span><button title="Abrir" onClick={() => abrirDocumento(d.id)}><Icon name="chevron"/></button>
        </div>)}
      </div> : <div className="doc-grid">{filas.map(d => <button key={d.id} onClick={() => abrirDocumento(d.id)}><div className="grid-preview"><FileMark type={d.tipo} color={colorTipo(d.tipo)} large/>{d.firmado && <span className="grid-signed-lock" title="Los documentos firmados no se pueden modificar"><Icon name="lock" size={13}/></span>}</div><strong>{d.titulo}</strong><div><Status>{d.estado}</Status><small>{tamano(d.tamano)}</small></div></button>)}</div>}
    <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina}/>
  </section>

  const pestanas = <div className="admin-tabs sdd-doc-tabs">{([['explorar', 'documentos', 'Todos'], ['borradores', 'borradores', 'Mis borradores'], ['papelera', 'papelera', 'Papelera']] as const).map(([m, pantalla, t]) => <button key={m} className={modo === m ? 'active' : ''} onClick={() => ir(pantalla)}>{t}</button>)}</div>

  if (modo !== 'explorar') return <div className="page document-page"><PageTitle title="Documentos" description={titulos[modo][1]}/>{pestanas}{tabla}</div>

  return <div className="page document-page">
    <PageTitle title="Documentos" description={titulos.explorar[1]} action={<div className="sdd-acciones">
      {carpeta && puedeEditarCarpeta && <><Button variant="ghost" icon="edit" onClick={() => setModal('renombrar')}>Renombrar</Button><Button variant="ghost" icon="trash" onClick={eliminarCarpeta}>Eliminar carpeta</Button></>}
      {puedeCrearCarpeta && <Button variant="secondary" icon="folder" onClick={() => setModal('nueva')}>Nueva carpeta</Button>}
      <Button icon="upload" onClick={() => ir('subir', { carpetaId })}>Subir aquí</Button>
    </div>}/>
    {pestanas}
    <div className="breadcrumbs"><span><button onClick={() => elegir(undefined)}>Todos los documentos</button></span>{migas.map((m, i) => <span key={`${m}-${i}`}><Icon name="chevron" size={13}/><button>{m}</button></span>)}</div>
    <div className="explorer-layout">
      <aside className="folder-tree panel">
        <div className="tree-head"><span>CARPETAS</span>{puedeCrearCarpeta && <button title="Nueva carpeta" onClick={() => setModal('nueva')}><Icon name="plus" size={17}/></button>}</div>
        <div className={`tree-item sdd-tree-raiz ${!carpetaId ? 'active' : ''}`}><button className="sdd-tree-name" onClick={() => elegir(undefined)}><Icon name="folder" size={17}/><span>Todos los documentos</span></button></div>
        {carpetas.cargando ? <Cargando/> : carpetas.error ? <Alerta>{carpetas.error}</Alerta> : <div className="tree-children"><Arbol nodos={arbol} activa={carpetaId} abiertas={abiertas} onAbrir={alternar} onElegir={elegir}/></div>}
        {carpetas.datos?.length === 0 && <p className="sdd-vacio">No tienes acceso a ninguna carpeta todavía. Pide permisos a un administrador.</p>}
      </aside>
      {tabla}
    </div>
    {modal && <ModalCarpeta carpeta={modal === 'renombrar' ? carpeta : undefined} padre={modal === 'nueva' ? carpeta : undefined} carpetas={carpetas.datos ?? []} admin={esAdmin(usuario)} onClose={() => setModal(null)} onListo={creada => {
      setModal(null); avisar(modal === 'nueva' ? 'Carpeta creada.' : 'Carpeta actualizada.'); carpetas.recargar()
      // Se entra a la carpeta nueva y se despliega su padre en el árbol.
      if (creada) { if (creada.padre) setAbiertas(a => new Set(a).add(creada.padre!)); elegir(creada.id) }
    }}/>}
  </div>
}
