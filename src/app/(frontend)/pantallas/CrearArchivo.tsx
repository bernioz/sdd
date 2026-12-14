'use client'

// «Crear archivo»: redacta un oficio o memorándum. Se guarda como BORRADOR privado
// (/borradores/, solo lo ve quien lo crea) y, al «Crear archivo», el backend genera
// el PDF (con los anexos al final) y lo sube a la carpeta elegida como un documento más.
import { ChangeEvent, FormEvent, Fragment, useEffect, useMemo, useRef, useState } from 'react'
import Image from 'next/image'
import { api, ApiError, mensajeDe } from '../lib/api'
import { haceCuanto, tamano } from '../lib/textos'
import type { AnexoBorrador, Borrador, Carpeta, Categoria, DatosBorrador, DocumentoDetalle, NodoCuerpo, Paginado, ResumenFlujo } from '../lib/tipos'
import { esAdmin, useApp } from '../contexto'
import { Alerta, Button, Cargando, FileMark, Icon, PageTitle, useCarga } from '../ui'
import { rutaCarpeta } from './Documentos'
import { CUERPO_VACIO, CuerpoVista, EditorCuerpo, textoDe } from './EditorCuerpo'
import { SelectorFirmante } from './Subir'

const MAX_ANEXOS = 5
const MAX_MB_ANEXO = 10
const hoy = () => new Date().toISOString().slice(0, 10)

function fechaLarga(valor: string | null) {
  if (!valor) return 'fecha por definir'
  return new Intl.DateTimeFormat('es-CL', { day: 'numeric', month: 'long', timeZone: 'UTC', year: 'numeric' }).format(new Date(`${valor}T00:00:00Z`))
}

function VistaPrevia({ d, anexos }: { d: DatosBorrador; anexos: AnexoBorrador[] }) {
  const distribucion = d.distribucion.split('\n').filter(Boolean)
  const nombre = d.formato === 'MEMORANDUM' ? 'MEMORANDUM' : 'OFICIO'
  const remitente = [d.remitente_nombre || 'NOMBRE DEL REMITENTE', d.remitente_cargo || 'CARGO DEL REMITENTE', d.remitente_organizacion || 'ORGANIZACIÓN']
  return <div className="office-preview-shell">
    <div className="office-preview-toolbar"><span><Icon name="file" size={14}/>Vista previa del documento</span><small>Formato oficio · 216 × 330 mm</small></div>
    <div className="office-paper-scroll">
      <article className="office-paper">
        <header className="office-letterhead"><Image src="/oficio-logo.png" alt="Corporación Municipal de San Miguel" width={475} height={645}/></header>
        <section className="office-reference">
          <strong>{nombre} N° S/N / {d.fecha ? d.fecha.slice(0, 4) : new Date().getFullYear()}</strong>
          <strong>MAT.: {d.materia || 'Materia del documento'}</strong>
        </section>
        <p className="office-date">San Miguel, {fechaLarga(d.fecha)}</p>
        <section className="office-parties">
          <div><b>A:</b><span><strong>{d.destinatario || 'NOMBRE DEL DESTINATARIO'}</strong>{(d.destinatario_cargo || 'Cargo o institución').split('\n').map((l, i) => <em key={i}>{l}</em>)}</span></div>
          <div><b>DE:</b><span>{remitente.map((l, i) => <strong key={i}>{l}</strong>)}</span></div>
        </section>
        <div className="office-body-blocks"><CuerpoVista cuerpo={d.cuerpo} vacio="Escribe el cuerpo del documento en el panel de edición. Aquí verás el texto justificado, con su formato y sus cuadros."/></div>
        <section className="office-signature">{remitente.map((l, i) => <strong key={i}>{l}</strong>)}</section>
        <footer className="office-distribution"><strong>DISTRIBUCIÓN:</strong>{distribucion.length ? distribucion.map((l, i) => <span key={i}>{l}</span>) : <span>Indica las personas o unidades que recibirán copia.</span>}</footer>
      </article>
      {anexos.map((a, i) => <article className="office-paper attachment-page" key={a.id}>
        <div className="attachment-page-heading"><span>ANEXO {i + 1}</span><strong>{a.nombre_original}</strong><small>Archivo PDF · {tamano(a.tamano)}</small></div>
        <div className="attachment-pdf-placeholder"><FileMark type="PDF" color="red" large/><strong>Documento anexo</strong><p>Sus páginas se agregarán después del documento principal.</p></div>
      </article>)}
    </div>
  </div>
}

function Campo({ etiqueta, error, children, obligatorio, className }: { etiqueta: string; error?: string; children: React.ReactNode; obligatorio?: boolean; className?: string }) {
  return <label className={`${className ?? ''} ${error ? 'field-error' : ''}`}><span>{etiqueta}{obligatorio && <b> *</b>}</span>{children}{error && <small>{error}</small>}</label>
}

export function CreateFilePage() {
  const { usuario, ruta, ir, abrirDocumento, avisar, refrescarPanel } = useApp()
  const inicial = (): DatosBorrador => ({
    formato: 'OFICIO', titulo: '', materia: '', fecha: hoy(), destinatario: '', destinatario_cargo: '',
    remitente_nombre: usuario.nombre_completo, remitente_cargo: usuario.cargo ?? '', remitente_organizacion: 'Corporación Municipal de San Miguel',
    distribucion: '', cuerpo: CUERPO_VACIO, carpeta: ruta.carpetaId ?? null, categoria: null, firmante: null, visibilidad: 'PUBLICO',
  })
  const [id, setId] = useState<number | null>(ruta.borradorId ?? null)
  const [d, setD] = useState<DatosBorrador>(inicial)
  const [anexos, setAnexos] = useState<AnexoBorrador[]>([])
  const [guardadoEn, setGuardadoEn] = useState<string | null>(null)
  const [sucio, setSucio] = useState(false)
  const [cargando, setCargando] = useState(!!ruta.borradorId)
  const [ocupado, setOcupado] = useState<'' | 'guardar' | 'crear' | 'anexo'>('')
  const [error, setError] = useState('')
  const [errores, setErrores] = useState<Record<string, string>>({})
  const [creado, setCreado] = useState<DocumentoDetalle | null>(null)
  const [version, setVersion] = useState(0)  // remonta el editor al cargar un borrador
  const entradaAnexos = useRef<HTMLInputElement>(null)

  const carpetas = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  const categorias = useCarga(() => api<Paginado<Categoria>>('/categorias/', { query: { activa: true, por_pagina: 100, orden: 'nombre' } }), [])
  const editables = useMemo(() => (carpetas.datos ?? []).filter(c => esAdmin(usuario) || c.nivel_acceso === 'EDICION')
    .map(c => ({ id: c.id, nombre: rutaCarpeta(carpetas.datos ?? [], c.id) })).sort((a, b) => a.nombre.localeCompare(b.nombre)), [carpetas.datos, usuario])
  const destino = editables.find(c => c.id === d.carpeta)?.nombre

  // Cargar un borrador existente.
  useEffect(() => {
    if (!ruta.borradorId) return
    api<Borrador>(`/borradores/${ruta.borradorId}/`).then(b => {
      const { id: _i, formato_etiqueta: _f, anexos: lista, fecha_creacion: _c, fecha_actualizacion, ...datos } = b
      setD({ ...datos, cuerpo: datos.cuerpo ?? CUERPO_VACIO })
      setAnexos(lista); setGuardadoEn(fecha_actualizacion); setVersion(v => v + 1)
    }).catch(e => setError(mensajeDe(e))).finally(() => setCargando(false))
  }, [ruta.borradorId])

  // Flujo de firma según categoría y carpeta (igual que al subir).
  const [flujo, setFlujo] = useState<ResumenFlujo | null>(null)
  const [errorFlujo, setErrorFlujo] = useState('')
  useEffect(() => {
    setFlujo(null); setErrorFlujo('')
    if (!d.categoria || !d.carpeta) return
    api<ResumenFlujo>(`/categorias/${d.categoria}/resumen-flujo/`, { query: { carpeta: d.carpeta } }).then(setFlujo).catch(e => setErrorFlujo(mensajeDe(e)))
  }, [d.categoria, d.carpeta])

  // Aviso del navegador si se cierra la pestaña con cambios sin guardar.
  useEffect(() => {
    if (!sucio) return
    const aviso = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', aviso)
    return () => window.removeEventListener('beforeunload', aviso)
  }, [sucio])

  const set = <K extends keyof DatosBorrador>(k: K, v: DatosBorrador[K]) => {
    setD(x => ({ ...x, [k]: v })); setSucio(true); setErrores(e => ({ ...e, [k]: '' }))
  }
  const cambiar = (k: keyof DatosBorrador) => (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => set(k, e.target.value as never)

  /** Guarda el borrador (lo crea si aún no existe). Devuelve su id. */
  const guardar = async (): Promise<number> => {
    const datos = { ...d, firmante: flujo?.tipo_firma === 'FES' ? d.firmante : null }
    const b = id ? await api<Borrador>(`/borradores/${id}/`, { method: 'PATCH', json: datos }) : await api<Borrador>('/borradores/', { json: datos })
    setId(b.id); setGuardadoEn(b.fecha_actualizacion); setSucio(false)
    return b.id
  }

  const manejarError = (err: unknown) => {
    setError(mensajeDe(err))
    if (err instanceof ApiError) setErrores(err.campos)
  }

  const guardarBorrador = async () => {
    setError(''); setOcupado('guardar')
    try { await guardar(); avisar('Borrador guardado. Solo tú puedes verlo.') } catch (err) { manejarError(err) } finally { setOcupado('') }
  }

  const crear = async (e: FormEvent) => {
    e.preventDefault()
    setError(''); setErrores({}); setOcupado('crear')
    try {
      const bid = await guardar()
      const doc = await api<DocumentoDetalle>(`/borradores/${bid}/crear-documento/`, { json: {} })
      setCreado(doc); setSucio(false); refrescarPanel()
    } catch (err) { manejarError(err) } finally { setOcupado('') }
  }

  const subirAnexos = async (archivos: FileList | null) => {
    const lista = Array.from(archivos ?? [])
    if (entradaAnexos.current) entradaAnexos.current.value = ''
    if (!lista.length) return
    if (anexos.length + lista.length > MAX_ANEXOS) return setErrores(e => ({ ...e, archivo: `Puedes adjuntar hasta ${MAX_ANEXOS} anexos.` }))
    const malo = lista.find(f => !f.name.toLowerCase().endsWith('.pdf') || f.size > MAX_MB_ANEXO * 1024 * 1024)
    if (malo) return setErrores(e => ({ ...e, archivo: `«${malo.name}»: solo PDF de hasta ${MAX_MB_ANEXO} MB.` }))
    setError(''); setErrores(e => ({ ...e, archivo: '' })); setOcupado('anexo')
    try {
      const bid = id ?? await guardar()  // los anexos se guardan con el borrador
      for (const archivo of lista) {
        const form = new FormData(); form.append('archivo', archivo)
        const anexo = await api<AnexoBorrador>(`/borradores/${bid}/anexos/`, { form })
        setAnexos(a => [...a, anexo])
      }
    } catch (err) { manejarError(err) } finally { setOcupado('') }
  }

  const quitarAnexo = async (anexo: AnexoBorrador) => {
    if (!id) return
    try { await api(`/borradores/${id}/anexos/${anexo.id}/`, { method: 'DELETE' }); setAnexos(a => a.filter(x => x.id !== anexo.id)) } catch (err) { manejarError(err) }
  }

  const nuevo = () => { setCreado(null); setId(null); setD(inicial()); setAnexos([]); setGuardadoEn(null); setVersion(v => v + 1); ir('crear') }

  if (creado) return <div className="page create-file-page"><PageTitle onVolver={() => ir('documentos', { carpetaId: ruta.carpetaId })} title="Crear archivo" description="Redacta un oficio o memorándum institucional."/>
    <section className="panel upload-success-page"><span><Icon name="check" size={30}/></span><h2>Archivo creado correctamente</h2>
      <p>«{creado.titulo}» se guardó como PDF en <strong>{rutaCarpeta(carpetas.datos ?? [], creado.carpeta.id) || creado.carpeta.nombre}</strong> con estado <strong>{creado.estado_etiqueta}</strong>. {creado.resumen_flujo}</p>
      <div><Button variant="secondary" onClick={nuevo} icon="file">Crear otro</Button><Button variant="secondary" icon="folder" onClick={() => ir('documentos', { carpetaId: creado.carpeta.id })}>Ir a la carpeta</Button><Button onClick={() => abrirDocumento(creado.id)}>Ver documento</Button></div></section></div>

  if (cargando) return <div className="page create-file-page"><PageTitle onVolver={() => ir('documentos', { carpetaId: ruta.carpetaId })} title="Crear archivo"/><Cargando texto="Abriendo el borrador..."/></div>

  const etiqueta = d.formato === 'MEMORANDUM' ? 'memorándum' : 'oficio'
  const e = errores
  return <div className="page create-file-page corporation-create-page">
    <PageTitle onVolver={() => ir('documentos', { carpetaId: ruta.carpetaId })} title="Crear archivo" description="Redacta un oficio o memorándum institucional. Guárdalo como borrador (solo tú lo ves) o créalo para que quede en la carpeta elegida."
      action={<Button variant="ghost" icon="clock" onClick={() => ir('borradores')}>Mis borradores</Button>}/>
    <form className="panel document-editor" onSubmit={crear}>
      <div className="editor-head">
        <div><span><Icon name="file"/></span><div><h2>{id ? `Borrador de ${etiqueta}` : `Nuevo ${etiqueta} institucional`}</h2>
          <p className="sdd-destino">{destino ? <><Icon name="folder" size={13}/>Se guardará en <strong>{destino}</strong></> : <><Icon name="warning" size={13}/>Aún no eliges dónde se guardará</>}</p></div></div>
        <span className={`sdd-guardado ${!guardadoEn ? 'nuevo' : sucio ? 'pendiente' : 'ok'}`} role="status">
          <i/>{!guardadoEn ? 'Borrador sin guardar' : sucio ? 'Cambios sin guardar' : `Borrador guardado ${haceCuanto(guardadoEn)}`}</span>
      </div>
      {error && <div className="sdd-franja"><Alerta onClose={() => setError('')}>{error}</Alerta></div>}
      <div className="editor-fields">
        <section className="sdd-destino-card">
          <header><span><Icon name="folder" size={16}/></span><div><strong>Dónde se guardará</strong><small>Al crear el archivo se genera un PDF que queda en esta carpeta y sigue el flujo de firma de la categoría.</small></div></header>
          <div className="sdd-destino-campos">
            <Campo etiqueta="Carpeta" obligatorio error={e.carpeta}><select value={d.carpeta ?? ''} onChange={x => set('carpeta', x.target.value ? Number(x.target.value) : null)}><option value="">{carpetas.cargando ? 'Cargando...' : editables.length ? 'Elige una carpeta' : 'No tienes carpetas con permiso de Edición'}</option>{editables.map(c => <option key={c.id} value={c.id}>{c.nombre}</option>)}</select></Campo>
            <Campo etiqueta="Categoría" obligatorio error={e.categoria}><select value={d.categoria ?? ''} onChange={x => set('categoria', x.target.value ? Number(x.target.value) : null)}><option value="">{categorias.cargando ? 'Cargando...' : 'Elige una categoría'}</option>{categorias.datos?.results.map(c => <option key={c.id} value={c.id}>{c.nombre}</option>)}</select></Campo>
            <Campo etiqueta="Visibilidad"><select value={d.visibilidad} onChange={cambiar('visibilidad')}><option value="PUBLICO">Público (según permisos de la carpeta)</option><option value="RESTRINGIDO">Restringido (solo participantes)</option></select></Campo>
            {flujo?.tipo_firma === 'FES' && <Campo etiqueta="Enviar a firmar a" obligatorio error={e.firmante}><SelectorFirmante valor={d.firmante ? String(d.firmante) : ''} onChange={v => set('firmante', v ? Number(v) : null)} excluir={usuario.id}/></Campo>}
          </div>
          <footer className="sdd-destino-resumen">
            <div className={`ruta ${destino ? '' : 'pendiente'}`}><Icon name="folder" size={14}/><span>{destino ?? 'Elige la carpeta de destino'}</span></div>
            <div className={`flujo ${errorFlujo ? 'con-error' : ''}`}>
              <Icon name={errorFlujo ? 'warning' : 'shield'} size={14}/>
              {flujo ? <><span>{flujo.descripcion}</span><ol aria-label="Pasos del flujo">{flujo.pasos.map((p, i) => <Fragment key={i}>{i > 0 && <li className="sep" aria-hidden>›</li>}<li>{p.etiqueta}</li></Fragment>)}</ol></>
                : <span>{errorFlujo || 'Elige carpeta y categoría para ver el flujo de firma.'}</span>}
            </div>
            {flujo?.tipo_firma === 'FEA' && <small><Icon name="lock" size={12}/>La firma avanzada la realiza siempre el Firmante FEA designado.</small>}
          </footer>
        </section>
        <div className="sdd-datos-fila">
          <Campo etiqueta="Título" obligatorio error={e.titulo}><input value={d.titulo} onChange={cambiar('titulo')} maxLength={255} placeholder={`Ej.: ${d.formato === 'MEMORANDUM' ? 'Memorándum' : 'Oficio'} respuesta solicitud de antecedentes`}/></Campo>
          <Campo etiqueta="Formato"><select value={d.formato} onChange={cambiar('formato')}><option value="OFICIO">Oficio institucional</option><option value="MEMORANDUM">Memorándum</option></select></Campo>
          <Campo etiqueta="Fecha" error={e.fecha}><input type="date" value={d.fecha ?? ''} onChange={x => set('fecha', x.target.value || null)}/></Campo>
        </div>
        <div className="office-editor-workspace">
          <div className="office-input-panel">
            <div className="office-form-section single-field"><div><strong>Identificación del documento</strong><small>La numeración del oficio aún no está definida: el PDF dirá «N° S/N».</small></div>
              <Campo etiqueta="Materia" obligatorio error={e.materia}><input value={d.materia} onChange={cambiar('materia')} maxLength={300} placeholder="Resume el propósito del documento"/></Campo></div>
            <div className="office-form-section"><div><strong>Destinatario</strong><small>Persona, cargo o institución receptora.</small></div>
              <Campo etiqueta="Nombre" error={e.destinatario}><input value={d.destinatario} onChange={cambiar('destinatario')} maxLength={300} placeholder="Nombre del destinatario"/></Campo>
              <Campo etiqueta="Cargo o institución" error={e.destinatario_cargo}><textarea value={d.destinatario_cargo} onChange={cambiar('destinatario_cargo')} maxLength={500} placeholder={'Cargo\nInstitución'}/></Campo></div>
            <div className="office-form-section"><div><strong>Remitente y firma</strong><small>Estos datos se repiten en la firma institucional.</small></div>
              <Campo etiqueta="Nombre" error={e.remitente_nombre}><input value={d.remitente_nombre} onChange={cambiar('remitente_nombre')} maxLength={160}/></Campo>
              <Campo etiqueta="Cargo" error={e.remitente_cargo}><input value={d.remitente_cargo} onChange={cambiar('remitente_cargo')} maxLength={160} placeholder="Ej.: Secretario General"/></Campo>
              <Campo etiqueta="Organización" error={e.remitente_organizacion}><input value={d.remitente_organizacion} onChange={cambiar('remitente_organizacion')} maxLength={240}/></Campo></div>
            <div className="body-block-editor">
              <div className="body-block-heading"><span>Cuerpo del documento <b>*</b></span><small>Selecciona texto para darle formato. «Insertar cuadro» lo agrega donde está el cursor y puedes seguir escribiendo debajo.</small></div>
              <EditorCuerpo key={version} valor={d.cuerpo} onChange={(v: NodoCuerpo) => set('cuerpo', v)} error={e.cuerpo}/>
            </div>
            <section className="attachment-editor">
              <div><span><Icon name="file" size={16}/></span><div><strong>Anexos PDF</strong><small>Se agregan como páginas al final del documento. Quedan guardados con el borrador.</small></div></div>
              <label className={e.archivo ? 'field-error' : ''}><input ref={entradaAnexos} type="file" accept="application/pdf,.pdf" multiple onChange={x => subirAnexos(x.target.files)} disabled={!!ocupado || anexos.length >= MAX_ANEXOS}/><span><Icon name="upload" size={16}/>{ocupado === 'anexo' ? 'Subiendo...' : 'Seleccionar PDF'}</span><small>Hasta {MAX_ANEXOS} archivos · Máximo {MAX_MB_ANEXO} MB cada uno</small></label>
              {anexos.length > 0 && <div className="attachment-list">{anexos.map((a, i) => <div key={a.id}><FileMark type="PDF" color="red"/><span><strong>{a.nombre_original}</strong><small>{tamano(a.tamano)} · Anexo {i + 1}</small></span><button type="button" onClick={() => quitarAnexo(a)} aria-label={`Quitar ${a.nombre_original}`}><Icon name="close" size={15}/></button></div>)}</div>}
              {e.archivo && <small className="table-error">{e.archivo}</small>}
            </section>
            <Campo etiqueta="Distribución" className="editor-content" error={e.distribucion}><textarea className="distribution-input" value={d.distribucion} onChange={cambiar('distribucion')} maxLength={2000} placeholder="Una persona o unidad por línea"/></Campo>
          </div>
          <VistaPrevia d={d} anexos={anexos}/>
        </div>
      </div>
      <div className="editor-footer">
        <span><Icon name="lock" size={14}/>{textoDe(d.cuerpo).length ? 'El borrador es privado hasta que crees el archivo.' : 'Los borradores son privados: solo tú los ves.'}</span>
        <span className="sdd-acciones">
          <Button type="button" variant="secondary" icon="clock" onClick={guardarBorrador} disabled={!!ocupado}>{ocupado === 'guardar' ? 'Guardando...' : 'Guardar borrador'}</Button>
          <Button type="submit" icon="file" disabled={!!ocupado}>{ocupado === 'crear' ? 'Creando PDF...' : 'Crear archivo'}</Button>
        </span>
      </div>
    </form>
  </div>
}
