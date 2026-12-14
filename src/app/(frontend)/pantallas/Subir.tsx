'use client'

import { FormEvent, KeyboardEvent, useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError, mensajeDe } from '../lib/api'
import { APROBACION_VISIBLE, colorTipo, hoyISO, tamano } from '../lib/textos'
import type { Carpeta, Categoria, DocumentoDetalle, Paginado, ResumenFlujo, UsuarioResumen } from '../lib/tipos'
import { esAdmin, useApp } from '../contexto'
import { Alerta, Button, FileMark, Icon, PageTitle, useCarga } from '../ui'
import { rutaCarpeta } from './Documentos'

const ACEPTADOS = '.pdf,.docx,.xlsx,.pptx,.png,.jpg,.jpeg'

export function Etiquetas({ valor, onChange }: { valor: string[]; onChange: (v: string[]) => void }) {
  const [texto, setTexto] = useState('')
  const agregar = () => { const t = texto.trim().replace(/,$/, ''); if (t && !valor.includes(t)) onChange([...valor, t]); setTexto('') }
  const tecla = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); agregar() }
    if (e.key === 'Backspace' && !texto && valor.length) onChange(valor.slice(0, -1))
  }
  return <div className="tag-input">{valor.map(t => <span key={t}>{t} <button type="button" onClick={() => onChange(valor.filter(x => x !== t))} aria-label={`Quitar ${t}`}>×</button></span>)}<input value={texto} onChange={e => setTexto(e.target.value)} onKeyDown={tecla} onBlur={agregar} placeholder="Escribe y pulsa Enter..."/></div>
}

export function SelectorFirmante({ valor, onChange, excluir }: { valor: string; onChange: (v: string) => void; excluir?: number }) {
  const firmantes = useCarga(() => api<UsuarioResumen[]>('/firmantes-disponibles/'), [])
  const opciones = (firmantes.datos ?? []).filter(f => f.id !== excluir)
  return <select value={valor} onChange={e => onChange(e.target.value)} required>
    <option value="">{firmantes.cargando ? 'Cargando...' : opciones.length ? 'Elige a quién enviar a firmar' : 'No hay firmantes autorizados disponibles'}</option>
    {opciones.map(f => <option key={f.id} value={f.id}>{f.nombre_completo} · {f.email}</option>)}
  </select>
}

export function Subir() {
  const { usuario, ruta, abrirDocumento, ir, refrescarPanel } = useApp()
  const [archivo, setArchivo] = useState<File | null>(null)
  const [titulo, setTitulo] = useState('')
  const [carpeta, setCarpeta] = useState(ruta.carpetaId ? String(ruta.carpetaId) : '')
  const [categoria, setCategoria] = useState('')
  const [firmante, setFirmante] = useState('')
  const [visibilidad, setVisibilidad] = useState<'PUBLICO' | 'RESTRINGIDO'>('PUBLICO')
  const [etiquetas, setEtiquetas] = useState<string[]>([])
  const [vence, setVence] = useState('')
  const [errores, setErrores] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [subiendo, setSubiendo] = useState(false)
  const [creado, setCreado] = useState<DocumentoDetalle | null>(null)
  const [arrastrando, setArrastrando] = useState(false)
  const entrada = useRef<HTMLInputElement>(null)

  const carpetas = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  const categorias = useCarga(() => api<Paginado<Categoria>>('/categorias/', { query: { activa: true, por_pagina: 100, orden: 'nombre' } }), [])
  const editables = useMemo(() => (carpetas.datos ?? []).filter(c => esAdmin(usuario) || c.nivel_acceso === 'EDICION')
    .map(c => ({ id: c.id, nombre: rutaCarpeta(carpetas.datos ?? [], c.id) })).sort((a, b) => a.nombre.localeCompare(b.nombre)), [carpetas.datos, usuario])

  const [flujo, setFlujo] = useState<ResumenFlujo | null>(null)
  const [errorFlujo, setErrorFlujo] = useState('')
  useEffect(() => {
    setFlujo(null); setErrorFlujo('')
    if (!categoria || !carpeta) return
    api<ResumenFlujo>(`/categorias/${categoria}/resumen-flujo/`, { query: { carpeta } }).then(setFlujo).catch(e => setErrorFlujo(mensajeDe(e)))
  }, [categoria, carpeta])

  const elegirArchivo = (f?: File | null) => {
    if (!f) return
    setArchivo(f)
    setErrores(e => ({ ...e, archivo: '' }))
    if (!titulo) setTitulo(f.name.replace(/\.[^.]+$/, ''))
  }

  const subir = async (e: FormEvent) => {
    e.preventDefault()
    setError(''); setErrores({})
    if (!archivo) return setErrores({ archivo: 'Selecciona un archivo.' })
    const form = new FormData()
    form.append('archivo', archivo)
    form.append('carpeta', carpeta)
    form.append('categoria', categoria)
    if (titulo.trim()) form.append('titulo', titulo.trim())
    etiquetas.forEach(t => form.append('etiquetas', t))
    if (vence) form.append('fecha_vencimiento', vence)
    form.append('visibilidad', visibilidad)
    if (flujo?.tipo_firma === 'FES' && firmante) form.append('firmante', firmante)
    setSubiendo(true)
    try {
      const doc = await api<DocumentoDetalle>('/documentos/', { form })
      setCreado(doc)
      refrescarPanel()
    } catch (err) {
      setError(mensajeDe(err))
      if (err instanceof ApiError) setErrores(err.campos)
    } finally {
      setSubiendo(false)
    }
  }

  const reiniciar = () => { setCreado(null); setArchivo(null); setTitulo(''); setEtiquetas([]); setVence(''); setFirmante('') }

  if (creado) return <div className="page upload-page"><PageTitle onVolver={() => ir('documentos', { carpetaId: ruta.carpetaId })} title="Subir documento" description="Añade contenido al espacio documental."/>
    <section className="panel upload-success-page"><span><Icon name="check" size={30}/></span><h2>Documento subido correctamente</h2>
      <p>«{creado.titulo}» quedó en {creado.carpeta.nombre} con estado <strong>{creado.estado_etiqueta}</strong>. {creado.resumen_flujo}</p>
      <div><Button variant="secondary" onClick={reiniciar} icon="upload">Subir otro documento</Button><Button onClick={() => abrirDocumento(creado.id)}>Ver documento</Button></div></section></div>

  const err = (campo: string) => errores[campo] ? <small className="sdd-error-campo">{errores[campo]}</small> : null

  return <div className="page upload-page">
    <PageTitle onVolver={() => ir('documentos', { carpetaId: ruta.carpetaId })} title="Subir documento" description="Añade un archivo y completa sus datos. El tipo de firma lo decide la categoría."/>
    <form className="panel upload-workspace" onSubmit={subir}>
      <div className="upload-page-head"><div><span><Icon name="upload"/></span><div><h2>Nuevo documento</h2><p>Los campos marcados con * son obligatorios.</p></div></div></div>
      <div className="upload-body">
        <Alerta onClose={() => setError('')}>{error}</Alerta>
        <div className={`dropzone ${arrastrando ? 'sdd-arrastrando' : ''}`} onClick={() => entrada.current?.click()} onDragOver={e => { e.preventDefault(); setArrastrando(true) }} onDragLeave={() => setArrastrando(false)} onDrop={e => { e.preventDefault(); setArrastrando(false); elegirArchivo(e.dataTransfer.files?.[0]) }}>
          <input ref={entrada} type="file" hidden accept={ACEPTADOS} onChange={e => elegirArchivo(e.target.files?.[0])}/>
          {archivo ? <><FileMark type={archivo.name.split('.').pop() ?? ''} color={colorTipo(archivo.name.split('.').pop())}/><strong>{archivo.name}</strong><small>{tamano(archivo.size)} · Haz clic para cambiarlo</small></> :
            <><span><Icon name="upload" size={24}/></span><strong>Arrastra un archivo aquí o <u>selecciónalo</u></strong><small>PDF, DOCX, XLSX, PPTX, PNG o JPG · Máximo 50 MB</small></>}
        </div>
        {err('archivo')}
        <div className="form-grid">
          <label className="full"><span>Título</span><input value={titulo} onChange={e => setTitulo(e.target.value)} placeholder="Si lo dejas vacío, se usa el nombre del archivo" maxLength={255}/>{err('titulo')}</label>
          <label><span>Carpeta de destino <b>*</b></span><select value={carpeta} onChange={e => setCarpeta(e.target.value)} required><option value="">{carpetas.cargando ? 'Cargando...' : editables.length ? 'Elige una carpeta' : 'No tienes carpetas con permiso de Edición'}</option>{editables.map(c => <option key={c.id} value={c.id}>{c.nombre}</option>)}</select>{err('carpeta')}</label>
          <label><span>Categoría <b>*</b></span><select value={categoria} onChange={e => setCategoria(e.target.value)} required><option value="">{categorias.cargando ? 'Cargando...' : 'Elige una categoría'}</option>{categorias.datos?.results.map(c => <option key={c.id} value={c.id}>{c.nombre}</option>)}</select>{err('categoria')}</label>
          {(flujo || errorFlujo) && <div className="flow-auto-summary full"><Icon name="shield" size={18}/><div>
            <span>FLUJO AUTOMÁTICO{flujo ? ` · SEGÚN ${flujo.origen === 'categoria' ? 'LA CATEGORÍA' : flujo.origen.toUpperCase()} ${flujo.origen_nombre.toUpperCase()}` : ''}</span>
            <strong>{flujo ? flujo.descripcion : errorFlujo}</strong>
            {flujo && <small>{flujo.pasos.map(p => p.etiqueta).join(' → ')}{flujo.solo_pdf && ' · Solo se aceptan PDF porque requiere firma'}</small>}
            {APROBACION_VISIBLE && flujo?.aprobador && <small>Aprobador: {flujo.aprobador.nombre_completo}</small>}
          </div></div>}
          {flujo?.tipo_firma === 'FES' && <label className="full"><span>Enviar a firmar a <b>*</b></span><SelectorFirmante valor={firmante} onChange={setFirmante} excluir={usuario.id}/>{err('firmante')}</label>}
          {flujo?.tipo_firma === 'FEA' && <div className="full sdd-nota"><Icon name="lock" size={14}/> La firma avanzada la realiza siempre el Firmante FEA designado; se asigna automáticamente.</div>}
          <label><span>Visibilidad</span><select value={visibilidad} onChange={e => setVisibilidad(e.target.value as 'PUBLICO' | 'RESTRINGIDO')}><option value="PUBLICO">Público (según permisos de la carpeta)</option><option value="RESTRINGIDO">Restringido (solo participantes)</option></select>{err('visibilidad')}</label>
          <label><span>Fecha de vencimiento</span><input type="date" min={hoyISO()} value={vence} onChange={e => setVence(e.target.value)}/>{err('fecha_vencimiento')}</label>
          <label className="full"><span>Etiquetas</span><Etiquetas valor={etiquetas} onChange={setEtiquetas}/>{err('etiquetas')}</label>
        </div>
      </div>
      <div className="modal-footer"><Button variant="ghost" onClick={() => ir('documentos')}>Cancelar</Button><Button type="submit" icon="upload" disabled={subiendo}>{subiendo ? 'Subiendo...' : 'Subir documento'}</Button></div>
    </form>
  </div>
}
