'use client'

// «Crear archivo»: redacta un documento; el diseño del PDF lo da la categoría (S-159:
// oficio, memorándum, contrato con cabecera o sin formato). Se guarda como BORRADOR privado
// (/borradores/, solo lo ve quien lo crea) y, al «Crear archivo», el backend genera
// el PDF (con los anexos al final) y lo sube a la carpeta elegida como un documento más.
import { ChangeEvent, FormEvent, Fragment, useEffect, useMemo, useRef, useState } from 'react'
import Image from 'next/image'
import { api, ApiError, mensajeDe } from '../lib/api'
import { haceCuanto, tamano } from '../lib/textos'
import type { AnexoBorrador, Borrador, Carpeta, Categoria, DatosBorrador, DocumentoDelBorrador, DocumentoDetalle, NodoCuerpo, Paginado, Plantilla, ResumenFlujo } from '../lib/tipos'
import { esAdmin, useApp } from '../contexto'
import { Alerta, Button, Cargando, FileMark, Icon, PageTitle, useCarga } from '../ui'
import { rutaCarpeta } from './Documentos'
import { CUERPO_VACIO, CuerpoVista, EditorCuerpo, textoDe } from './EditorCuerpo'
import { HojasPaginadas } from './HojasPaginadas'
import { EleccionFirma, SelectorFirmante, SelectorFirmantesPrevios } from './Subir'

const MAX_ANEXOS = 5
const MAX_MB_ANEXO = 10
const hoy = () => new Date().toISOString().slice(0, 10)

function fechaLarga(valor: string | null) {
  if (!valor) return 'fecha por definir'
  return new Intl.DateTimeFormat('es-CL', { day: 'numeric', month: 'long', timeZone: 'UTC', year: 'numeric' }).format(new Date(`${valor}T00:00:00Z`))
}

/** Oficio y memorándum llevan N°, MAT., A: y DE: (S-159). */
const conReferencia = (p: Plantilla) => p === 'OFICIO' || p === 'MEMORANDUM'
const NOMBRE_PLANTILLA: Record<Plantilla, string> = { OFICIO: 'oficio', MEMORANDUM: 'memorándum', CONTRATO: 'contrato', RESOLUCION: 'resolución', SIN_FORMATO: 'documento' }
/** Oficio, memorándum y resolución llevan materia y distribución (S-160). */
const conMateria = (p: Plantilla) => conReferencia(p) || p === 'RESOLUCION'

/** S-160: en la vista previa, cada párrafo de una sección de la resolución lleva su número. */
function SeccionNumerada({ titulo, cuerpo, vacio }: { titulo: string; cuerpo: NodoCuerpo; vacio: string }) {
  const parrafos = (cuerpo.content ?? []).filter(n => n.type !== 'paragraph' || textoDe({ type: 'doc', content: [n] }).trim())
  // S-163: los párrafos «sin número» continúan el punto anterior y no consumen número.
  let numero = 0
  const items = parrafos.map(n => {
    const sin = n.type !== 'paragraph' || !!n.attrs?.sinNumero
    if (!sin) numero += 1
    return { n, sin, numero }
  })
  return <section className="office-res-seccion"><h4>{titulo}</h4>
    {items.length ? <ol>{items.map(({ n, sin, numero }, i) => <li key={i} value={sin ? undefined : numero} className={sin ? 'sin-numero' : undefined}><CuerpoVista cuerpo={{ type: 'doc', content: [n] }} vacio=""/></li>)}</ol> : <p className="office-res-vacio">{vacio}</p>}
  </section>
}

function VistaPrevia({ d, anexos, plantilla }: { d: DatosBorrador; anexos: AnexoBorrador[]; plantilla: Plantilla }) {
  const distribucion = d.distribucion.split('\n').filter(Boolean)
  const nombre = plantilla === 'MEMORANDUM' ? 'MEMORANDUM' : 'OFICIO'
  const remitente = [d.remitente_nombre || 'NOMBRE DEL REMITENTE', d.remitente_cargo || 'CARGO DEL REMITENTE', d.remitente_organizacion || 'ORGANIZACIÓN']
  const logoResolucion = <header className="office-res-logo"><Image src="/logo-resolucion.png" alt="Corporación Municipal de San Miguel" width={294} height={160}/></header>
  const cabeceraContrato = <header className="office-cabecera-contrato"><Image src="/cabecera-contrato.png" alt="Corporación Municipal de San Miguel · Reglamento interno" width={990} height={152}/></header>
  const repetido = plantilla === 'RESOLUCION' ? logoResolucion : plantilla === 'CONTRATO' ? cabeceraContrato : undefined
  return <div className="office-preview-shell">
    <div className="office-preview-toolbar"><span><Icon name="file" size={14}/>Vista previa del documento</span><small>Hoja oficio · 216 × 330 mm</small></div>
    <div className="office-paper-scroll">
      <HojasPaginadas repetido={repetido}>
        {conReferencia(plantilla) ? <>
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
        </> : plantilla === 'RESOLUCION' ? <>
          {logoResolucion}
          <section className="office-res-bloque">
            <strong>{(d.materia || 'Materia de la resolución').toUpperCase()}</strong>
            <strong>RESOLUCIÓN N° S/N / {d.fecha ? d.fecha.slice(0, 4) : new Date().getFullYear()}</strong>
            <strong>San Miguel, {fechaLarga(d.fecha)}</strong>
          </section>
          <SeccionNumerada titulo="VISTOS:" cuerpo={d.vistos} vacio="Escribe los vistos: cada párrafo se numera."/>
          {textoDe(d.considerando).trim() && <SeccionNumerada titulo="CONSIDERANDO:" cuerpo={d.considerando} vacio=""/>}
          <SeccionNumerada titulo="RESUELVO:" cuerpo={d.cuerpo} vacio="Escribe lo que se resuelve: cada párrafo se numera."/>
          <p className="office-res-cierre">ANÓTESE, COMUNÍQUESE Y ARCHÍVESE.</p>
        </> : <>
          {plantilla === 'CONTRATO' && cabeceraContrato}
          <h3 className="office-titulo">{d.titulo || 'TÍTULO DEL DOCUMENTO'}</h3>
          {d.fecha && <p className="office-lugar-fecha">San Miguel, {fechaLarga(d.fecha)}</p>}
        </>}
        {plantilla !== 'RESOLUCION' && <div className="office-body-blocks"><CuerpoVista cuerpo={d.cuerpo} vacio="Escribe el cuerpo del documento en el panel de edición. Aquí verás el texto justificado, con su formato y sus cuadros."/></div>}
        <section className="office-signature">{remitente.map((l, i) => <strong key={i}>{l}</strong>)}</section>
        {conMateria(plantilla) && <footer className="office-distribution"><strong>DISTRIBUCIÓN:</strong>{distribucion.length ? distribucion.map((l, i) => <span key={i}>{l}</span>) : <span>Indica las personas o unidades que recibirán copia.</span>}</footer>}
      </HojasPaginadas>
      {anexos.map((a, i) => <article className="office-paper attachment-page" key={a.id}>
        <div className="attachment-page-heading"><span>ANEXO {i + 1}</span><strong>{a.nombre_original}</strong><small>Archivo PDF · {tamano(a.tamano)}</small></div>
        <div className="attachment-pdf-placeholder"><FileMark type="PDF" color="red" large/><strong>Documento anexo</strong><p>Sus páginas se agregarán después del documento principal.</p></div>
      </article>)}
    </div>
  </div>
}

/** Crear archivo en tres pasos: Datos → Redactar → Revisar. */
type Paso = 'datos' | 'redactar' | 'revisar'
const PASOS: { id: Paso; titulo: string; ayuda: string }[] = [
  { id: 'datos', titulo: 'Datos', ayuda: 'Carpeta, categoría, firmas, destinatario y anexos' },
  { id: 'redactar', titulo: 'Redactar', ayuda: 'El texto del documento, a todo el ancho' },
  { id: 'revisar', titulo: 'Revisar', ayuda: 'Las hojas tal como quedarán en el PDF' },
]
const CAMPOS_REDACCION = ['cuerpo', 'vistos', 'considerando']
const pasoDeCampo = (campo: string): Paso => CAMPOS_REDACCION.includes(campo) ? 'redactar' : 'datos'

function Campo({ etiqueta, error, children, obligatorio, className }: { etiqueta: string; error?: string; children: React.ReactNode; obligatorio?: boolean; className?: string }) {
  return <label className={`${className ?? ''} ${error ? 'field-error' : ''}`}><span>{etiqueta}{obligatorio && <b> *</b>}</span>{children}{error && <small>{error}</small>}</label>
}

export function CreateFilePage() {
  const { usuario, ruta, ir, abrirDocumento, avisar, refrescarPanel } = useApp()
  const inicial = (): DatosBorrador => ({
    titulo: '', materia: '', fecha: hoy(), destinatario: '', destinatario_cargo: '',
    remitente_nombre: usuario.nombre_completo, remitente_cargo: usuario.cargo ?? '', remitente_organizacion: 'Corporación Municipal de San Miguel',
    distribucion: '', cuerpo: CUERPO_VACIO, vistos: CUERPO_VACIO, considerando: CUERPO_VACIO, carpeta: ruta.carpetaId ?? null, categoria: null, firmante: null, firmantes_previos: [], visibilidad: 'PUBLICO', tipo_firma: '',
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
  // S-157: el borrador ya es un documento; al guardar se crea su siguiente versión.
  const [vinculado, setVinculado] = useState<DocumentoDelBorrador | null>(null)
  const [nota, setNota] = useState('')
  const entradaAnexos = useRef<HTMLInputElement>(null)
  const [paso, setPaso] = useState<Paso>('datos')
  const [verHoja, setVerHoja] = useState(false)
  const irAPaso = (p: Paso) => { setPaso(p); window.scrollTo({ top: 0 }) }

  const carpetas = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  const categorias = useCarga(() => api<Paginado<Categoria>>('/categorias/', { query: { activa: true, por_pagina: 100, orden: 'nombre' } }), [])
  const editables = useMemo(() => (carpetas.datos ?? []).filter(c => esAdmin(usuario) || c.nivel_acceso === 'EDICION')
    .map(c => ({ id: c.id, nombre: rutaCarpeta(carpetas.datos ?? [], c.id) })).sort((a, b) => a.nombre.localeCompare(b.nombre)), [carpetas.datos, usuario])
  const destino = editables.find(c => c.id === d.carpeta)?.nombre

  // Cargar un borrador existente.
  useEffect(() => {
    if (!ruta.borradorId) return
    api<Borrador>(`/borradores/${ruta.borradorId}/`).then(b => {
      const { id: _i, anexos: lista, fecha_creacion: _c, fecha_actualizacion, documento, ...datos } = b
      setD({ ...datos, cuerpo: datos.cuerpo ?? CUERPO_VACIO, vistos: datos.vistos ?? CUERPO_VACIO, considerando: datos.considerando ?? CUERPO_VACIO }); setVinculado(documento)
      setAnexos(lista); setGuardadoEn(fecha_actualizacion); setVersion(v => v + 1)
    }).catch(e => setError(mensajeDe(e))).finally(() => setCargando(false))
  }, [ruta.borradorId])

  // Flujo de firma según categoría y carpeta (igual que al subir).
  const [flujo, setFlujo] = useState<ResumenFlujo | null>(null)
  const [errorFlujo, setErrorFlujo] = useState('')
  useEffect(() => {
    setErrorFlujo('')
    if (!d.categoria || !d.carpeta) return setFlujo(null)
    api<ResumenFlujo>(`/categorias/${d.categoria}/resumen-flujo/`, { query: { carpeta: d.carpeta, firma: d.tipo_firma || undefined } })
      .then(setFlujo).catch(e => { setFlujo(null); setErrorFlujo(mensajeDe(e)) })
  }, [d.categoria, d.carpeta, d.tipo_firma])
  // S-159: el diseño lo da la categoría (también si ya está desactivada, vía el flujo).
  const plantilla: Plantilla = categorias.datos?.results.find(c => c.id === d.categoria)?.plantilla ?? flujo?.plantilla ?? 'SIN_FORMATO'
  const referencia = conReferencia(plantilla)
  const resolucion = plantilla === 'RESOLUCION'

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
    const datos = { ...d, tipo_firma: flujo?.fea_opcional ? d.tipo_firma : '', firmante: flujo?.tipo_firma === 'FES' ? d.firmante : null, firmantes_previos: flujo && flujo.tipo_firma !== 'SIN_FIRMA' ? (d.firmantes_previos ?? []).filter(id => flujo.tipo_firma === 'FEA' || id !== d.firmante) : [] }
    const b = id ? await api<Borrador>(`/borradores/${id}/`, { method: 'PATCH', json: datos }) : await api<Borrador>('/borradores/', { json: datos })
    setId(b.id); setGuardadoEn(b.fecha_actualizacion); setSucio(false)
    return b.id
  }

  const manejarError = (err: unknown) => {
    setError(mensajeDe(err))
    if (err instanceof ApiError) {
      setErrores(err.campos)
      // Lleva al paso donde está el primer campo con error.
      const conError = Object.keys(err.campos).filter(k => err.campos[k])
      if (conError.length) irAPaso(conError.some(k => pasoDeCampo(k) === 'datos') ? 'datos' : 'redactar')
    }
  }

  const guardarBorrador = async () => {
    setError(''); setOcupado('guardar')
    try { await guardar(); avisar(vinculado ? 'Cambios guardados. Solo tú puedes verlos hasta que crees la nueva versión.' : 'Borrador guardado. Solo tú puedes verlo.') } catch (err) { manejarError(err) } finally { setOcupado('') }
  }

  const crear = async (e: FormEvent) => {
    e.preventDefault()
    if (paso !== 'revisar') return  // Enter en un campo no crea el archivo antes de revisarlo
    setError(''); setErrores({}); setOcupado('crear')
    try {
      const bid = await guardar()
      const doc = vinculado
        ? await api<DocumentoDetalle>(`/borradores/${bid}/nueva-version/`, { json: { nota_cambios: nota.trim() } })
        : await api<DocumentoDetalle>(`/borradores/${bid}/crear-documento/`, { json: {} })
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

  const siguiente = vinculado ? vinculado.numero_version + 1 : 0
  const volver = () => vinculado && ruta.desde === 'detalle' ? abrirDocumento(vinculado.id) : ir('seguimiento')
  if (creado && vinculado) return <div className="page create-file-page"><PageTitle onVolver={volver} title="Editar documento" description="Corrige el texto y guárdalo como una nueva versión."/>
    <section className="panel upload-success-page"><span><Icon name="check" size={30}/></span><h2>Versión {creado.numero_version} creada</h2>
      <p>«{creado.titulo}» quedó con estado <strong>{creado.estado_etiqueta}</strong>: el flujo de revisión y firma volvió a empezar. La versión anterior se conserva en el historial.</p>
      <div><Button variant="secondary" icon="clock" onClick={() => ir('seguimiento')}>Ir a Seguimiento</Button><Button onClick={() => abrirDocumento(creado.id)}>Ver documento</Button></div></section></div>

  if (creado) return <div className="page create-file-page"><PageTitle onVolver={() => ir('documentos', { carpetaId: ruta.carpetaId })} title="Crear archivo" description="Redacta un documento institucional."/>
    <section className="panel upload-success-page"><span><Icon name="check" size={30}/></span><h2>Archivo creado correctamente</h2>
      <p>«{creado.titulo}» se guardó como PDF en <strong>{rutaCarpeta(carpetas.datos ?? [], creado.carpeta.id) || creado.carpeta.nombre}</strong> con estado <strong>{creado.estado_etiqueta}</strong>. {creado.resumen_flujo}</p>
      <div><Button variant="secondary" onClick={nuevo} icon="file">Crear otro</Button><Button variant="secondary" icon="folder" onClick={() => ir('documentos', { carpetaId: creado.carpeta.id })}>Ir a la carpeta</Button><Button onClick={() => abrirDocumento(creado.id)}>Ver documento</Button></div></section></div>

  if (cargando) return <div className="page create-file-page"><PageTitle onVolver={() => ir('documentos', { carpetaId: ruta.carpetaId })} title="Crear archivo"/><Cargando texto="Abriendo el borrador..."/></div>

  const etiqueta = NOMBRE_PLANTILLA[plantilla]
  const e = errores
  return <div className="page create-file-page corporation-create-page">
    {vinculado
      ? <PageTitle onVolver={volver} title="Editar documento" description={`Corrige el texto de «${vinculado.titulo}». Al guardarlo se crea la versión ${siguiente} y el flujo de revisión y firma vuelve a empezar; la versión ${vinculado.numero_version} se conserva.`}/>
      : <PageTitle onVolver={() => ir('documentos', { carpetaId: ruta.carpetaId })} title="Crear archivo" description="Redacta un documento: su diseño depende de la categoría (oficio, memorándum, contrato o sin formato). Guárdalo como borrador (solo tú lo ves) o créalo para que quede en la carpeta elegida."
        action={<Button variant="ghost" icon="clock" onClick={() => ir('borradores')}>Mis borradores</Button>}/>}
    <form className="panel document-editor" onSubmit={crear}>
      <div className="editor-head">
        <div><span><Icon name="file"/></span><div><h2>{vinculado ? `Versión ${siguiente} de ${etiqueta}` : id ? `Borrador de ${etiqueta}` : `Nuevo ${etiqueta}`}</h2>
          <p className="sdd-destino">{destino ? <><Icon name="folder" size={13}/>Se guardará en <strong>{destino}</strong></> : <><Icon name="warning" size={13}/>Aún no eliges dónde se guardará</>}</p></div></div>
        <span className={`sdd-guardado ${!guardadoEn ? 'nuevo' : sucio ? 'pendiente' : 'ok'}`} role="status">
          <i/>{!guardadoEn ? 'Borrador sin guardar' : sucio ? 'Cambios sin guardar' : `${vinculado ? 'Cambios guardados' : 'Borrador guardado'} ${haceCuanto(guardadoEn)}`}</span>
      </div>
      {error && <div className="sdd-franja"><Alerta onClose={() => setError('')}>{error}</Alerta></div>}
      {vinculado && !vinculado.admite_nueva_version && <div className="sdd-franja"><Alerta tipo="aviso">{vinculado.motivo} Puedes guardar tus cambios y crear la versión cuando se pueda.</Alerta></div>}
      <nav className="sdd-pasos" aria-label="Pasos para crear el archivo">
        {PASOS.map((p, i) => <button type="button" key={p.id} onClick={() => irAPaso(p.id)} aria-current={paso === p.id ? 'step' : undefined}
          className={`${paso === p.id ? 'activo' : ''} ${Object.entries(e).some(([k, v]) => v && pasoDeCampo(k) === p.id) ? 'con-error' : ''}`}>
          <b>{i + 1}</b><span><strong>{p.titulo}</strong><small>{p.ayuda}</small></span></button>)}
      </nav>
      <div className="editor-fields">
        {paso === 'datos' && <>
        <section className="sdd-destino-card">
          <header><span><Icon name="folder" size={16}/></span><div><strong>{vinculado ? 'Documento' : 'Dónde se guardará'}</strong><small>{vinculado ? 'La carpeta, la categoría y la visibilidad son las del documento (se cambian desde su ficha).' : 'Al crear el archivo se genera un PDF que queda en esta carpeta y sigue el flujo de firma de la categoría.'}</small></div></header>
          <div className="sdd-destino-campos">
            <Campo etiqueta="Carpeta" obligatorio error={e.carpeta}><select value={d.carpeta ?? ''} disabled={!!vinculado} onChange={x => set('carpeta', x.target.value ? Number(x.target.value) : null)}><option value="">{carpetas.cargando ? 'Cargando...' : editables.length ? 'Elige una carpeta' : 'No tienes carpetas con permiso de Edición'}</option>{editables.map(c => <option key={c.id} value={c.id}>{c.nombre}</option>)}</select></Campo>
            <Campo etiqueta="Categoría" obligatorio error={e.categoria}><select value={d.categoria ?? ''} disabled={!!vinculado} onChange={x => { set('categoria', x.target.value ? Number(x.target.value) : null); set('tipo_firma', '') }}><option value="">{categorias.cargando ? 'Cargando...' : 'Elige una categoría'}</option>{categorias.datos?.results.map(c => <option key={c.id} value={c.id}>{c.nombre}</option>)}</select></Campo>
            <Campo etiqueta="Visibilidad"><select value={d.visibilidad} disabled={!!vinculado} onChange={cambiar('visibilidad')}><option value="PUBLICO">Público (según permisos de la carpeta)</option><option value="RESTRINGIDO">Restringido (solo participantes)</option></select></Campo>
            {flujo?.fea_opcional && <div className="sdd-campo-previos-borrador"><span>Tipo de firma</span><EleccionFirma fea={d.tipo_firma === 'FEA'} onChange={fea => set('tipo_firma', fea ? 'FEA' : '')}/></div>}
            {flujo?.tipo_firma === 'FES' && <Campo etiqueta="Enviar a firmar a" obligatorio error={e.firmante}><SelectorFirmante valor={d.firmante ? String(d.firmante) : ''} onChange={v => { set('firmante', v ? Number(v) : null); set('firmantes_previos', (d.firmantes_previos ?? []).filter(id => id !== Number(v))) }} excluir={usuario.id}/></Campo>}
            {flujo && flujo.tipo_firma !== 'SIN_FIRMA' && <div className="sdd-campo-previos-borrador"><span>{flujo.tipo_firma === 'FEA' ? 'Firmantes FES previos' : 'Otros firmantes FES (firman antes)'}</span><SelectorFirmantesPrevios tipo={flujo.tipo_firma} valor={d.firmantes_previos ?? []} onChange={v => set('firmantes_previos', v)} excluir={flujo.tipo_firma === 'FES' && d.firmante ? [usuario.id, d.firmante] : [usuario.id]}/>{e.firmantes_previos && <small className="sdd-error-campo">{e.firmantes_previos}</small>}</div>}
            {vinculado && <Campo etiqueta="Nota de cambios (opcional)" className="sdd-campo-previos-borrador"><input value={nota} onChange={x => setNota(x.target.value)} maxLength={1000} placeholder="Qué corregiste, para quien lo revisa"/></Campo>}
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
          <Campo etiqueta="Título" obligatorio error={e.titulo} className="sdd-titulo-ancho"><input value={d.titulo} onChange={cambiar('titulo')} maxLength={255} placeholder={plantilla === 'CONTRATO' ? 'Ej.: Contrato de prestación de servicios' : plantilla === 'RESOLUCION' ? 'Ej.: Resolución que autoriza llamado a licitación' : plantilla === 'SIN_FORMATO' ? 'Ej.: Circular sobre horario de atención' : `Ej.: ${plantilla === 'MEMORANDUM' ? 'Memorándum' : 'Oficio'} respuesta solicitud de antecedentes`}/></Campo>
          <Campo etiqueta="Fecha" error={e.fecha}><input type="date" value={d.fecha ?? ''} onChange={x => set('fecha', x.target.value || null)}/></Campo>
        </div>
        <div className="office-input-panel sdd-datos-doc">
            {resolucion && <div className="office-form-section single-field"><div><strong>Materia de la resolución</strong><small>Va en mayúsculas arriba a la derecha, sobre «RESOLUCIÓN N° S/N» y la fecha.</small></div>
              <Campo etiqueta="Materia" obligatorio error={e.materia}><textarea value={d.materia} onChange={cambiar('materia')} maxLength={300} placeholder="Ej.: Autoriza llamado a licitación pública y aprueba bases que indica"/></Campo></div>}
            {referencia && <><div className="office-form-section single-field"><div><strong>Identificación del documento</strong><small>La numeración del {etiqueta} aún no está definida: el PDF dirá «N° S/N».</small></div>
              <Campo etiqueta="Materia" obligatorio error={e.materia}><input value={d.materia} onChange={cambiar('materia')} maxLength={300} placeholder="Resume el propósito del documento"/></Campo></div>
            <div className="office-form-section"><div><strong>Destinatario</strong><small>Persona, cargo o institución receptora.</small></div>
              <Campo etiqueta="Nombre" error={e.destinatario}><input value={d.destinatario} onChange={cambiar('destinatario')} maxLength={300} placeholder="Nombre del destinatario"/></Campo>
              <Campo etiqueta="Cargo o institución" error={e.destinatario_cargo}><textarea value={d.destinatario_cargo} onChange={cambiar('destinatario_cargo')} maxLength={500} placeholder={'Cargo\nInstitución'}/></Campo></div></>}
            <div className="office-form-section"><div><strong>Remitente y firma</strong><small>Estos datos se repiten en la firma institucional.</small></div>
              <Campo etiqueta="Nombre" error={e.remitente_nombre}><input value={d.remitente_nombre} onChange={cambiar('remitente_nombre')} maxLength={160}/></Campo>
              <Campo etiqueta="Cargo" error={e.remitente_cargo}><input value={d.remitente_cargo} onChange={cambiar('remitente_cargo')} maxLength={160} placeholder="Ej.: Secretario General"/></Campo>
              <Campo etiqueta="Organización" error={e.remitente_organizacion}><input value={d.remitente_organizacion} onChange={cambiar('remitente_organizacion')} maxLength={240}/></Campo></div>
            {conMateria(plantilla) && <Campo etiqueta="Distribución" className="editor-content" error={e.distribucion}><textarea className="distribution-input" value={d.distribucion} onChange={cambiar('distribucion')} maxLength={2000} placeholder="Una persona o unidad por línea"/></Campo>}
            <section className="attachment-editor">
              <div><span><Icon name="file" size={16}/></span><div><strong>Anexos PDF</strong><small>Se agregan como páginas al final del documento. Quedan guardados con el borrador.</small></div></div>
              <label className={e.archivo ? 'field-error' : ''}><input ref={entradaAnexos} type="file" accept="application/pdf,.pdf" multiple onChange={x => subirAnexos(x.target.files)} disabled={!!ocupado || anexos.length >= MAX_ANEXOS}/><span><Icon name="upload" size={16}/>{ocupado === 'anexo' ? 'Subiendo...' : 'Seleccionar PDF'}</span><small>Hasta {MAX_ANEXOS} archivos · Máximo {MAX_MB_ANEXO} MB cada uno</small></label>
              {anexos.length > 0 && <div className="attachment-list">{anexos.map((a, i) => <div key={a.id}><FileMark type="PDF" color="red"/><span><strong>{a.nombre_original}</strong><small>{tamano(a.tamano)} · Anexo {i + 1}</small></span><button type="button" onClick={() => quitarAnexo(a)} aria-label={`Quitar ${a.nombre_original}`}><Icon name="close" size={15}/></button></div>)}</div>}
              {e.archivo && <small className="table-error">{e.archivo}</small>}
            </section>
          </div>
        </>}
        {paso === 'redactar' && <div className={`sdd-redactar ${verHoja ? 'con-hoja' : ''}`}>
          <div className="sdd-redactar-editores">
            <div className="sdd-redactar-cabeza">
              <div><strong>{d.titulo || `Sin título`}</strong><small>Escribe con todo el espacio: el cuadro crece con el texto y la barra de formato te acompaña al bajar.</small></div>
              <Button type="button" variant="secondary" icon="file" onClick={() => setVerHoja(v => !v)}>{verHoja ? 'Ocultar hoja' : 'Ver hoja'}</Button>
            </div>
            {resolucion && <>
              <div className="body-block-editor">
                <div className="body-block-heading"><span>VISTOS <b>*</b></span><small>Un párrafo por cada norma o antecedente: el PDF los numera (1., 2., ...). Usa «Sin n°» para un párrafo que continúa el anterior.</small></div>
                <EditorCuerpo key={`v${version}`} valor={d.vistos} onChange={(v: NodoCuerpo) => set('vistos', v)} error={e.vistos} numerado/>
              </div>
              <div className="body-block-editor">
                <div className="body-block-heading"><span>CONSIDERANDO</span><small>Opcional. Un párrafo por cada considerando («Que, ...»): el PDF los numera. «Sin n°» deja un párrafo sin número.</small></div>
                <EditorCuerpo key={`c${version}`} valor={d.considerando} onChange={(v: NodoCuerpo) => set('considerando', v)} error={e.considerando} numerado/>
              </div>
            </>}
            <div className="body-block-editor">
              <div className="body-block-heading"><span>{resolucion ? 'RESUELVO' : 'Cuerpo del documento'} <b>*</b></span><small>{resolucion ? 'Un párrafo por cada punto resolutivo (AUTORÍZASE, APRUÉBASE...): el PDF los numera («Sin n°» para un párrafo de continuación). Al final se agrega «ANÓTESE, COMUNÍQUESE Y ARCHÍVESE».' : 'Selecciona texto para darle formato. «Insertar cuadro» lo agrega donde está el cursor y puedes seguir escribiendo debajo.'}</small></div>
              <EditorCuerpo key={version} valor={d.cuerpo} onChange={(v: NodoCuerpo) => set('cuerpo', v)} error={e.cuerpo} numerado={resolucion}/>
            </div>
          </div>
          {verHoja && <aside className="sdd-redactar-hoja"><VistaPrevia d={d} anexos={anexos} plantilla={plantilla}/></aside>}
        </div>}
        {paso === 'revisar' && <div className="sdd-revisar">
          <div className="sdd-revisar-resumen">
            <span><Icon name="folder" size={14}/>{destino ?? 'Sin carpeta elegida'}</span>
            <span><Icon name="shield" size={14}/>{flujo?.descripcion ?? (errorFlujo || 'Sin flujo de firma: elige carpeta y categoría')}</span>
            {anexos.length > 0 && <span><Icon name="file" size={14}/>{anexos.length} anexo{anexos.length === 1 ? '' : 's'} al final</span>}
          </div>
          <VistaPrevia d={d} anexos={anexos} plantilla={plantilla}/>
        </div>}
      </div>
      <div className="editor-footer">
        <span><Icon name="lock" size={14}/>{vinculado ? `Tus cambios son privados hasta que crees la versión ${siguiente}.` : textoDe(d.cuerpo).length ? 'El borrador es privado hasta que crees el archivo.' : 'Los borradores son privados: solo tú los ves.'}</span>
        <span className="sdd-acciones">
          <Button type="button" variant="secondary" icon="clock" onClick={guardarBorrador} disabled={!!ocupado}>{ocupado === 'guardar' ? 'Guardando...' : vinculado ? 'Guardar cambios' : 'Guardar borrador'}</Button>
          {paso !== 'datos' && <Button type="button" variant="secondary" onClick={() => irAPaso(paso === 'revisar' ? 'redactar' : 'datos')}>Anterior</Button>}
          {paso !== 'revisar'
            ? <Button type="button" onClick={() => irAPaso(paso === 'datos' ? 'redactar' : 'revisar')}>{paso === 'datos' ? 'Siguiente: redactar' : 'Siguiente: revisar'}</Button>
            : <Button type="submit" icon="file" disabled={!!ocupado || (!!vinculado && !vinculado.admite_nueva_version)}>{ocupado === 'crear' ? 'Creando PDF...' : vinculado ? `Crear versión ${siguiente}` : 'Crear archivo'}</Button>}
        </span>
      </div>
    </form>
  </div>
}
