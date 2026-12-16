'use client'

import { FormEvent, useEffect, useState } from 'react'
import { api, blob, mensajeDe, urlApi } from '../lib/api'
import { accion, APROBACION_VISIBLE, colorTipo, fecha, fechaHora, haceCuanto, hoyISO, tamano, TIPOS_FIRMA, TIPOS_FIRMA_CORTO } from '../lib/textos'
import type { Actividad, Aprobacion, Carpeta, DocumentoDetalle, Firma, Integridad, IntegridadFirma, Paginado, TipoFirma, UsuarioResumen, Version } from '../lib/tipos'
import { BANDEJAS, esAdmin, useApp } from '../contexto'
import { Alerta, Avatar, Button, Cargando, FileMark, Icon, Info, Modal, Status, useAccion, useCarga } from '../ui'
import { rutaCarpeta } from './Documentos'
import { ModalDecision, ModalSolicitudFlujo } from './Decision'
import { FirmaFEA, FirmaFES } from './Firmar'
import { Etiquetas, SelectorFirmante, SelectorFirmantesPrevios } from './Subir'

type Tab = 'Información' | 'Versiones' | 'Actividad' | 'Aprobaciones' | 'Firmas'

function VistaPrevia({ doc }: { doc: DocumentoDetalle }) {
  const v = doc.version_actual
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  const previsualizable = ['pdf', 'png', 'jpg', 'jpeg'].includes(v.extension.toLowerCase())
  useEffect(() => {
    if (!previsualizable) return
    let objeto = ''
    setUrl(''); setError('')
    blob(`/documentos/${doc.id}/versiones/${v.numero}/vista-previa/`).then(b => { objeto = URL.createObjectURL(b); setUrl(objeto) }).catch(e => setError(mensajeDe(e)))
    return () => { if (objeto) URL.revokeObjectURL(objeto) }
  }, [doc.id, v.numero, v.firmada, previsualizable])
  return <section className="preview-panel">
    <div className="preview-toolbar"><span>{v.nombre_original} · {tamano(v.tamano)}</span><div/>{url && <a href={url} target="_blank" rel="noreferrer" title="Abrir en otra pestaña"><Icon name="grid" size={16}/></a>}</div>
    {!previsualizable ? <div className="sdd-sin-vista"><FileMark type={v.extension} color={colorTipo(v.extension)} large/><strong>Vista previa no disponible para {v.extension.toUpperCase()}</strong><a className="button secondary" href={urlApi(`/documentos/${doc.id}/descargar/`)}><Icon name="download" size={17}/><span>Descargar</span></a></div>
      : error ? <div className="sdd-sin-vista"><Alerta>{error}</Alerta></div>
      : !url ? <Cargando texto="Cargando vista previa..."/>
      : v.extension.toLowerCase() === 'pdf' ? <iframe className="sdd-visor" src={url} title={`Vista previa de ${doc.titulo}`}/>
      : <div className="sdd-visor-img">{/* eslint-disable-next-line @next/next/no-img-element */}<img src={url} alt={doc.titulo}/></div>}
  </section>
}

function Tracker({ doc }: { doc: DocumentoDetalle }) {
  const actual = doc.progreso.find(p => p.situacion === 'actual')
  return <div className="workflow-tracker"><div className="tracker-label"><span>ESTADO DEL FLUJO</span><strong>{actual?.etiqueta}</strong></div>
    <div className="tracker-steps">{doc.progreso.map((p, i) => <div className={`${p.situacion === 'completado' ? 'done' : ''} ${p.situacion === 'actual' ? 'current' : ''}`} key={`${p.estado}-${i}`}><i>{p.situacion === 'completado' ? <Icon name="check" size={9}/> : i + 1}</i><span>{p.etiqueta}</span></div>)}</div>
    <small className="sdd-ayuda">{doc.resumen_flujo}</small></div>
}

function TabInfo({ doc, onEditar }: { doc: DocumentoDetalle; onEditar: () => void }) {
  const f = doc.version_actual.flujo
  const venceProx = doc.fecha_vencimiento && doc.fecha_vencimiento <= new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10)
  return <div className="tab-body">
    <div className="info-section"><div className="section-label"><h3>Detalles</h3><button disabled={!doc.puede_editar} onClick={onEditar} title={!doc.puede_editar ? 'Solo quien subió el documento puede editarlo' : 'Editar información'}>Editar</button></div>
      <Info label="Título" value={doc.titulo}/><Info label="Categoría" value={doc.categoria.nombre}/><Info label="Carpeta" value={doc.migas.map(m => m.nombre).join(' / ') || doc.carpeta.nombre}/>
      <Info label="Propietario" value={<><Avatar nombre={doc.propietario.nombre_completo} id={doc.propietario.id}/>{doc.propietario.nombre_completo}</>}/>
      <Info label="Creado" value={fechaHora(doc.fecha_creacion)}/><Info label="Última modificación" value={fechaHora(doc.fecha_actualizacion)}/>
      <Info label="Vencimiento" value={fecha(doc.fecha_vencimiento)} warning={!!venceProx}/><Info label="Tu acceso" value={doc.puede_editar ? 'Puedes modificarlo' : 'Solo lectura'}/></div>
    <div className="info-section"><h3>Flujo</h3>
      <Info label="Aprobación" value={f.requiere_aprobacion ? `Sí · ${f.aprobador?.nombre_completo ?? 'sin aprobador'}` : 'No requiere'}/>
      <Info label="Firma" value={TIPOS_FIRMA[f.tipo_firma]}/>{f.firmante && <Info label={f.firmantes_previos.length ? (f.tipo_firma === 'FEA' ? 'Firmante FEA (al final)' : 'Firmante final') : 'Firmante asignado'} value={f.firmante.nombre_completo}/>}
      {f.firmantes_previos.length > 0 && <div className="sdd-firmantes-previos"><small className="sdd-ayuda">Firman antes, en cualquier orden (FES):</small>
        <ul className="sdd-firmas-lista">{f.firmantes_previos.map(p => <li key={p.usuario.id} className={p.firmado ? 'ok' : ''}><Icon name={p.firmado ? 'check' : 'clock'} size={14}/><span>{p.usuario.nombre_completo}</span><small>{p.firmado ? `firmó ${fechaHora(p.fecha!)}` : 'pendiente'}</small></li>)}</ul></div>}
      <Info label="Regla aplicada" value={f.origen === 'categoria' ? 'Por categoría' : f.origen === 'carpeta' ? 'Por carpeta' : f.origen === 'solicitud' ? 'Cambio de flujo aceptado' : f.origen}/></div>
    <div className="info-section"><h3>Etiquetas</h3><div className="tags">{doc.etiquetas.length ? doc.etiquetas.map(t => <span key={t}>{t}</span>) : <small>Sin etiquetas</small>}</div></div>
    <div className="info-section"><h3>Visibilidad</h3><div className="confidential"><Icon name={doc.visibilidad === 'RESTRINGIDO' ? 'lock' : 'users'}/><span><strong>{doc.visibilidad === 'RESTRINGIDO' ? 'Restringido' : 'Público'}</strong><small>{doc.visibilidad === 'RESTRINGIDO' ? 'Solo el autor, los firmantes, el aprobador y los administradores' : 'Visible para quienes tienen acceso a la carpeta'}</small></span></div></div>
  </div>
}

function TabVersiones({ doc, onNueva }: { doc: DocumentoDetalle; onNueva: () => void }) {
  const versiones = useCarga(() => api<Version[]>(`/documentos/${doc.id}/versiones/`), [doc.id, doc.numero_version])
  const [integridad, setIntegridad] = useState<Record<number, Integridad | string>>({})
  const verificar = async (n: number) => {
    try { const r = await api<Integridad>(`/documentos/${doc.id}/versiones/${n}/integridad/`); setIntegridad(s => ({ ...s, [n]: r })) } catch (e) { setIntegridad(s => ({ ...s, [n]: mensajeDe(e) })) }
  }
  const { usuario, ir } = useApp()
  const lista = [...(versiones.datos ?? [])].sort((a, b) => b.numero - a.numero)
  // S-153: un documento firmado ya no se modifica; solo el administrador puede corregirlo.
  const firmado = doc.firmado || doc.tiene_versiones_firmadas
  return <div className="tab-body versions"><div className="section-label"><h3>Historial de versiones</h3><span className="sdd-acciones">
    {doc.borrador_id && doc.puede_editar && !firmado && <Button variant="secondary" icon="edit" onClick={() => ir('crear', { borradorId: doc.borrador_id!, desde: 'detalle' })} title="Edita el texto del oficio y guárdalo como una nueva versión">Editar texto</Button>}
    {doc.puede_editar && (!firmado || esAdmin(usuario)) && <Button variant="secondary" icon="upload" onClick={onNueva}>{firmado ? 'Corregir con nueva versión' : 'Subir nueva versión'}</Button>}</span></div>
    {versiones.cargando ? <Cargando/> : versiones.error ? <Alerta>{versiones.error}</Alerta> : lista.map(v => { const r = integridad[v.numero]; return <div className="version" key={v.id}><div className="version-dot"/><div>
      <div><strong>v{v.numero}</strong>{v.es_actual && <span>Versión actual</span>}{v.firmada && <span className="locked-version"><Icon name="lock" size={9}/> Firmada</span>}
        <a title={v.firmada ? 'Descargar PDF firmado' : 'Descargar versión'} href={urlApi(`/documentos/${doc.id}/versiones/${v.numero}/descargar/`)}><Icon name="download" size={16}/></a>
        {v.firmada && <a title="Descargar el original (sin sello)" href={urlApi(`/documentos/${doc.id}/versiones/${v.numero}/descargar/`, { original: true })} className="sdd-mini">original</a>}</div>
      <p>{v.nota_cambios || v.nombre_original}</p><small>{v.creada_por.nombre_completo} · {fechaHora(v.fecha_creacion)} · {tamano(v.tamano)} · {TIPOS_FIRMA_CORTO[v.flujo.tipo_firma]}</small>
      <small className="sdd-hash" title={v.sha256}>SHA-256: {v.sha256.slice(0, 16)}…</small>
      <button className="sdd-enlace" onClick={() => verificar(v.numero)}>Verificar integridad</button>
      {r && (typeof r === 'string' ? <small className="sdd-error-campo">{r}</small> : <small className={r.integro ? 'valid-text' : 'sdd-error-campo'}>{r.integro ? '✓ ' : '✗ '}{r.resultado}</small>)}
    </div></div> })}
  </div>
}

function TabActividad({ doc }: { doc: DocumentoDetalle }) {
  const act = useCarga(() => api<Paginado<Actividad>>(`/documentos/${doc.id}/actividad/`, { query: { por_pagina: 50 } }), [doc.id, doc.fecha_actualizacion])
  return <div className="tab-body"><h3 className="activity-title">Actividad del documento</h3>
    {act.cargando ? <Cargando/> : act.error ? <Alerta>{act.error}</Alerta> : act.datos?.results.map(a => <div className="activity" key={a.secuencia}><Avatar nombre={a.actor}/><div><p><strong>{a.actor || 'Sistema'}</strong> {accion(a.accion).toLowerCase()}</p>{detalleActividad(a) && <blockquote>{detalleActividad(a)}</blockquote>}<small>{fechaHora(a.fecha)}</small></div></div>)}
  </div>
}

function detalleActividad(a: Actividad) {
  const d = a.datos ?? {}
  if (a.accion === 'documento.estado_cambiado') return `${d.antes ?? ''} → ${d.despues ?? ''}${d.motivo ? ` · ${d.motivo}` : ''}`
  if (a.accion === 'flujo.aprobacion_decidida') return `${d.decision ?? ''}${d.comentario ? ` · «${d.comentario}»` : ''}`
  if (a.accion === 'documento.version_creada') return `Versión ${d.numero ?? ''}${d.nota_cambios ? ` · ${d.nota_cambios}` : ''}`
  if (typeof d.motivo === 'string' && d.motivo) return d.motivo
  return ''
}

function TabAprobaciones({ doc, onSolicitar }: { doc: DocumentoDetalle; onSolicitar: () => void }) {
  const ap = useCarga(() => api<Aprobacion[]>(`/documentos/${doc.id}/aprobaciones/`), [doc.id, doc.estado])
  return <div className="tab-body">
    <div className="section-label"><h3>Decisiones de aprobación</h3>{doc.puede_solicitar_cambio_flujo && !doc.solicitud_flujo_pendiente && !doc.tiene_versiones_firmadas && <Button variant="secondary" icon="refresh" onClick={onSolicitar}>Solicitar cambio de flujo</Button>}</div>
    {doc.solicitud_flujo_pendiente && <Alerta tipo="info">Hay una solicitud de cambio de flujo pendiente para este documento.</Alerta>}
    <p className="sdd-ayuda">Flujo actual: {doc.resumen_flujo} Si necesitas otro tipo de firma, solicita un cambio de flujo.</p>
    {ap.cargando ? <Cargando/> : ap.error ? <Alerta>{ap.error}</Alerta> : ap.datos?.length === 0 ? <p className="sdd-vacio">Sin decisiones registradas.</p> :
      ap.datos?.map(a => <div className="activity" key={a.id}><Avatar nombre={a.aprobador.nombre_completo} id={a.aprobador.id}/><div><p><strong>{a.aprobador.nombre_completo}</strong> · versión {a.version} · <Status>{a.decision_etiqueta}</Status></p>{a.comentario && <blockquote>«{a.comentario}»</blockquote>}<small>{fechaHora(a.fecha)}</small></div></div>)}
  </div>
}

function TabFirmas({ doc, onFirmarFES, onFirmarFEA }: { doc: DocumentoDetalle; onFirmarFES: () => void; onFirmarFEA: () => void }) {
  const firmas = useCarga(() => api<Firma[]>(`/documentos/${doc.id}/firmas/`), [doc.id, doc.estado])
  const [verif, setVerif] = useState<Record<number, IntegridadFirma | string>>({})
  const verificar = async (id: number) => {
    try { const r = await api<IntegridadFirma>(`/firmas/${id}/integridad/`); setVerif(s => ({ ...s, [id]: r })) } catch (e) { setVerif(s => ({ ...s, [id]: mensajeDe(e) })) }
  }
  if (firmas.cargando) return <div className="tab-body"><Cargando/></div>
  if (!firmas.datos?.length) return <div className="tab-body signature-empty"><span><Icon name="shield" size={26}/></span><h3>Este documento aún no tiene firmas</h3>
    <p>{doc.version_actual.flujo.tipo_firma === 'SIN_FIRMA' ? 'Su flujo no requiere firma.' : `Requiere ${TIPOS_FIRMA[doc.version_actual.flujo.tipo_firma]}${doc.version_actual.flujo.firmante ? `, asignada a ${doc.version_actual.flujo.firmante.nombre_completo}` : ''}.`}</p>
    <BotonesFirma doc={doc} onFES={onFirmarFES} onFEA={onFirmarFEA}/></div>
  return <div className="tab-body signatures-tab">
    {doc.firmado && <div className="signature-valid"><Icon name="check"/><div><strong>Documento firmado y bloqueado</strong><small>La versión firmada no puede modificarse.</small></div></div>}
    <div className="section-label"><h3>Firmas registradas</h3><span>{firmas.datos.length} firma{firmas.datos.length > 1 ? 's' : ''}</span></div>
    {firmas.datos.map(f => { const r = verif[f.id]; return <div className="signature-card" key={f.id}>
      <div className="signature-card-head"><Avatar nombre={f.firmante.nombre_completo} id={f.firmante.id}/><div><strong>{f.firmante.nombre_completo}</strong><small>{f.firmante.email}</small></div><Status>Firmado</Status></div>
      <Info label="Tipo de firma" value={TIPOS_FIRMA[f.tipo_firma]}/><Info label="Versión" value={`v${f.version}`}/><Info label="Fecha y hora" value={fechaHora(f.fecha)}/><Info label="Dirección IP" value={f.ip ?? '—'}/>
      <Info label="Método" value={f.metodo_etiqueta}/><Info label="Código" value={f.codigo_verificacion}/><Info label="Validez" value={f.estado_validez}/>
      {f.detalle_fea && <>
        <Info label="Firma digital detectada" value={f.detalle_fea.firmas_detectadas.map(x => [x.nombre || 'Sin nombre', x.formato].filter(Boolean).join(' · ')).join('; ') || '—'}/>
        {f.detalle_fea.archivo_subido && <Info label="Archivo subido" value={f.detalle_fea.archivo_subido}/>}
        {f.detalle_fea.proveedor && <Info label="Firmado con" value={`${f.detalle_fea.proveedor} · ${f.detalle_fea.ambiente ?? ''}${f.detalle_fea.id_solicitud ? ` · solicitud ${f.detalle_fea.id_solicitud}` : ''}`}/>}
        {!f.detalle_fea.proveedor && !f.detalle_fea.conserva_original && <small className="sdd-ayuda">El PDF firmado no conserva byte a byte el original (algunas herramientas reescriben el archivo al firmar). Revisa que su contenido sea el mismo.</small>}
        {f.detalle_fea.aviso_certificado && <small className="sdd-ayuda">Al firmar: {f.detalle_fea.aviso_certificado}</small>}
        <small className="sdd-ayuda">Se comprobó que el PDF trae una firma digital; el certificado no se validó en el sistema.</small>
      </>}
      {r && (typeof r === 'string' ? <Alerta>{r}</Alerta> : <Alerta tipo={r.integro ? 'ok' : 'error'}>{r.resultado}</Alerta>)}
      <div className="sdd-acciones"><a className="button secondary" href={urlApi(`/firmas/${f.id}/comprobante/`)}><Icon name="download" size={17}/><span>Comprobante</span></a><Button variant="ghost" icon="shield" onClick={() => verificar(f.id)}>Verificar integridad</Button></div>
    </div> })}
  </div>
}

function BotonesFirma({ doc, onFES, onFEA }: { doc: DocumentoDetalle; onFES: () => void; onFEA: () => void }) {
  const { fes, fea } = doc.acciones_firma
  return <>
    {fes.visible && (fes.habilitado ? <Button icon="shield" onClick={onFES}>Firmar con FES</Button> : <button className="button secondary disabled-sign" disabled title={fes.motivo ?? ''}><Icon name="lock" size={16}/>Firmar con FES</button>)}
    {fea.visible && (fea.habilitado || fea.codigo === 'fea_no_disponible' ? <Button icon="shield" onClick={onFEA} variant={fea.habilitado ? 'primary' : 'secondary'}>Firmar con FEA</Button> : <button className="button secondary disabled-sign" disabled title={fea.motivo ?? ''}><Icon name="lock" size={16}/>Firmar con FEA</button>)}
  </>
}

function ModalEditar({ doc, onClose, onListo }: { doc: DocumentoDetalle; onClose: () => void; onListo: (d: DocumentoDetalle) => void }) {
  const [titulo, setTitulo] = useState(doc.titulo)
  const [etiquetas, setEtiquetas] = useState(doc.etiquetas)
  const [vence, setVence] = useState(doc.fecha_vencimiento ?? '')
  const [visibilidad, setVisibilidad] = useState(doc.visibilidad)
  const [carpeta, setCarpeta] = useState(String(doc.carpeta.id))
  const carpetas = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  const { usuario } = useApp()
  const { ocupado, error, ejecutar } = useAccion()
  const guardar = async (e: FormEvent) => {
    e.preventDefault()
    const json: Record<string, unknown> = { titulo, etiquetas, fecha_vencimiento: vence || null, visibilidad }
    if (carpeta !== String(doc.carpeta.id)) json.carpeta = Number(carpeta)
    let d: DocumentoDetalle | null = null
    if (await ejecutar(async () => { d = await api<DocumentoDetalle>(`/documentos/${doc.id}/`, { method: 'PATCH', json }) })) onListo(d!)
  }
  const destinos = (carpetas.datos ?? []).filter(c => esAdmin(usuario) || c.nivel_acceso === 'EDICION')
  return <Modal titulo="Editar información" subtitulo={doc.titulo} onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" form="form-editar" icon="check" disabled={ocupado}>Guardar</Button></>}>
    <form id="form-editar" onSubmit={guardar} className="sdd-form">
      <Alerta>{error}</Alerta>
      <label className="sdd-campo"><span>Título</span><input value={titulo} onChange={e => setTitulo(e.target.value)} required maxLength={255}/></label>
      <label className="sdd-campo"><span>Carpeta</span><select value={carpeta} onChange={e => setCarpeta(e.target.value)}>{!destinos.some(c => String(c.id) === carpeta) && <option value={carpeta}>{doc.carpeta.nombre}</option>}{destinos.map(c => <option key={c.id} value={c.id}>{rutaCarpeta(carpetas.datos ?? [], c.id)}</option>)}</select></label>
      <div className="sdd-fila"><label className="sdd-campo"><span>Vencimiento</span><input type="date" value={vence} min={hoyISO()} onChange={e => setVence(e.target.value)}/></label>
        <label className="sdd-campo"><span>Visibilidad</span><select value={visibilidad} onChange={e => setVisibilidad(e.target.value as 'PUBLICO' | 'RESTRINGIDO')}><option value="PUBLICO">Público</option><option value="RESTRINGIDO">Restringido</option></select></label></div>
      <label className="sdd-campo"><span>Etiquetas</span><Etiquetas valor={etiquetas} onChange={setEtiquetas}/></label>
    </form>
  </Modal>
}

export function ModalNuevaVersion({ doc, onClose, onListo }: { doc: DocumentoDetalle; onClose: () => void; onListo: (d: DocumentoDetalle) => void }) {
  const { usuario } = useApp()
  const [archivo, setArchivo] = useState<File | null>(null)
  const [nota, setNota] = useState('')
  const [firmante, setFirmante] = useState(doc.version_actual.flujo.firmante ? String(doc.version_actual.flujo.firmante.id) : '')
  const [previos, setPrevios] = useState<number[]>(doc.version_actual.flujo.firmantes_previos.map(p => p.usuario.id))
  const { ocupado, error, ejecutar } = useAccion()
  const fes = doc.version_actual.flujo.tipo_firma === 'FES'
  const fea = doc.version_actual.flujo.tipo_firma === 'FEA'
  const guardar = async (e: FormEvent) => {
    e.preventDefault()
    if (!archivo) return
    const form = new FormData()
    form.append('archivo', archivo)
    if (nota) form.append('nota_cambios', nota)
    if (fes && firmante) form.append('firmante', firmante)
    // S-156/S-158: se envía siempre la lista (vacía = sin firmantes previos).
    const elegidos = previos.filter(id => fea || String(id) !== firmante)
    if (fes || fea) (elegidos.length ? elegidos.map(String) : ['']).forEach(v => form.append('firmantes_previos', v))
    let d: DocumentoDetalle | null = null
    if (await ejecutar(async () => { d = await api<DocumentoDetalle>(`/documentos/${doc.id}/versiones/`, { form }) })) onListo(d!)
  }
  return <Modal titulo={doc.firmado || doc.tiene_versiones_firmadas ? 'Corregir documento firmado' : 'Subir nueva versión'} subtitulo="La versión anterior se conserva. El flujo de aprobación y firma se reinicia." onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" form="form-version" icon="upload" disabled={ocupado || !archivo}>{ocupado ? 'Subiendo...' : 'Subir versión'}</Button></>}>
    <form id="form-version" onSubmit={guardar} className="sdd-form">
      <Alerta>{error}</Alerta>
      {(doc.firmado || doc.tiene_versiones_firmadas) && <Alerta tipo="aviso">Este documento ya está firmado. Como administrador puedes subir una versión corregida: la firmada se conserva intacta, el flujo de revisión y firma vuelve a empezar y la corrección queda registrada en el registro de actividad. Úsalo solo para arreglar errores.</Alerta>}
      <label className="sdd-campo"><span>Archivo</span><input type="file" accept=".pdf,.docx,.xlsx,.pptx,.png,.jpg,.jpeg" onChange={e => setArchivo(e.target.files?.[0] ?? null)} required/></label>
      <label className="sdd-campo"><span>Nota de cambios (opcional)</span><textarea value={nota} onChange={e => setNota(e.target.value)} maxLength={500}/></label>
      {fes && <label className="sdd-campo"><span>Enviar a firmar a</span><SelectorFirmante valor={firmante} onChange={v => { setFirmante(v); setPrevios(ps => ps.filter(id => String(id) !== v)) }} excluir={usuario.id}/></label>}
      {(fes || fea) && <div className="sdd-campo"><span>{fea ? 'Firmantes FES previos' : 'Otros firmantes FES (firman antes)'}</span><SelectorFirmantesPrevios tipo={fea ? 'FEA' : 'FES'} valor={previos} onChange={setPrevios} excluir={fes && firmante ? [doc.propietario.id, usuario.id, Number(firmante)] : [doc.propietario.id, usuario.id]}/></div>}
    </form>
  </Modal>
}


export function Detalle() {
  const { ruta, ir, avisar, refrescarPanel, usuario } = useApp()
  const id = ruta.documentoId!
  const doc = useCarga(() => api<DocumentoDetalle>(`/documentos/${id}/`), [id])
  const [tab, setTab] = useState<Tab>('Información')
  const [modal, setModal] = useState<null | 'editar' | 'version' | 'decision' | 'solicitud' | 'fes' | 'fea'>(null)
  const accionDoc = useAccion()
  useEffect(() => { if (doc.datos?.firmado) setTab(t => t === 'Información' ? 'Firmas' : t) }, [doc.datos?.firmado])

  if (doc.cargando && !doc.datos) return <div className="page"><Cargando/></div>
  if (doc.error || !doc.datos) return <div className="page"><Alerta>{doc.error || (doc.error === '' ? 'Documento no encontrado.' : '')}</Alerta><Button variant="secondary" onClick={() => ir('documentos')}>Volver a documentos</Button></div>
  const d = doc.datos
  const actualizar = (nuevo: DocumentoDetalle, texto: string) => { doc.setDatos(nuevo); setModal(null); avisar(texto); refrescarPanel() }

  const papelera = async () => {
    if (!d.en_papelera && !window.confirm(`¿Enviar «${d.titulo}» a la papelera?`)) return
    let nuevo: DocumentoDetalle | null = null
    const ok = await accionDoc.ejecutar(async () => { nuevo = await api<DocumentoDetalle>(`/documentos/${d.id}/${d.en_papelera ? 'restaurar' : 'papelera'}/`, { method: 'POST', json: d.en_papelera ? undefined : {} }) })
    if (ok) actualizar(nuevo!, d.en_papelera ? 'Documento restaurado.' : 'Documento enviado a la papelera.')
  }
  const tabs: Tab[] = ['Información', 'Versiones', 'Actividad', 'Aprobaciones', 'Firmas']
  const etiquetaTab = (t: Tab) => t
  // En la revisión (abierto desde «Por revisar y firmar» o mientras decide) no se ofrece enviar a la papelera.
  const enRevision = ruta.desde === 'por-firmar' || ruta.desde === 'aprobaciones' || d.puede_decidir

  return <div className="detail-page">
    <div className="detail-header">
      {ruta.desde && BANDEJAS[ruta.desde]
        ? <button type="button" className="sdd-volver" onClick={() => ir(ruta.desde!)}><Icon name="arrow" size={16}/>Volver a {BANDEJAS[ruta.desde]}</button>
        : <button type="button" className="sdd-volver" onClick={() => ir('documentos', { carpetaId: d.carpeta.id })}><Icon name="arrow" size={16}/>Volver a documentos</button>}
      <div className="detail-doc-title"><FileMark type={d.tipo} color={colorTipo(d.tipo)}/><div><h1>{d.titulo} {d.firmado && <Icon name="lock" size={14}/>}</h1><span>Versión {d.numero_version} · {d.firmado ? `Firmado ${haceCuanto(d.fecha_estado)}` : `Modificado ${haceCuanto(d.fecha_actualizacion)}`}{d.en_papelera ? ' · En la papelera' : ''}</span></div><Status>{d.estado}</Status></div>
      <div className="detail-actions">
        <a className="button secondary" href={urlApi(`/documentos/${d.id}/descargar/`)}><Icon name="download" size={17}/><span>Descargar</span></a>

        {d.puede_decidir && <Button icon="check" onClick={() => setModal('decision')}>Revisar documento</Button>}
        <BotonesFirma doc={d} onFES={() => setModal('fes')} onFEA={() => setModal('fea')}/>
        {d.puede_editar && !enRevision && <button className="icon-button" title={d.en_papelera ? 'Restaurar' : 'Enviar a la papelera'} onClick={papelera}><Icon name={d.en_papelera ? 'refresh' : 'trash'}/></button>}
      </div>
    </div>
    {(accionDoc.error || (d.acciones_firma.fes.visible && !d.acciones_firma.fes.habilitado && d.version_actual.flujo.firmante?.id === usuario.id)) && <div className="sdd-franja"><Alerta onClose={() => accionDoc.setError('')}>{accionDoc.error || d.acciones_firma.fes.motivo}</Alerta></div>}
    {d.cambio_flujo_pendiente && <div className="sdd-franja"><Alerta tipo="aviso">
      <strong>Cambio de flujo solicitado</strong> por {d.cambio_flujo_pendiente.solicitante.nombre_completo}: se deriva a {d.cambio_flujo_pendiente.destino?.nombre_completo ?? 'un administrador'} ({TIPOS_FIRMA_CORTO[d.cambio_flujo_pendiente.tipo_firma]}). «{d.cambio_flujo_pendiente.motivo}»
      {d.cambio_flujo_pendiente.destino?.id === usuario.id ? <div className="sdd-acciones sdd-alerta-acciones"><Button icon="refresh" onClick={() => ir('solicitudes')}>Aceptar o rechazar</Button></div> : ' Hasta que se resuelva, no se puede aprobar ni firmar.'}
    </Alerta></div>}
    <div className="detail-content">
      <VistaPrevia doc={d}/>
      <aside className="inspector">
        <Tracker doc={d}/>
        <div className="tabs">{tabs.map(x => <button key={x} className={tab === x ? 'active' : ''} onClick={() => setTab(x)}>{etiquetaTab(x)}</button>)}</div>
        {tab === 'Información' && <TabInfo doc={d} onEditar={() => setModal('editar')}/>}
        {tab === 'Versiones' && <TabVersiones doc={d} onNueva={() => setModal('version')}/>}
        {tab === 'Actividad' && <TabActividad doc={d}/>}
        {tab === 'Aprobaciones' && <TabAprobaciones doc={d} onSolicitar={() => setModal('solicitud')}/>}
        {tab === 'Firmas' && <TabFirmas doc={d} onFirmarFES={() => setModal('fes')} onFirmarFEA={() => setModal('fea')}/>}
      </aside>
    </div>
    {modal === 'editar' && <ModalEditar doc={d} onClose={() => setModal(null)} onListo={n => actualizar(n, 'Información actualizada.')}/>}
    {modal === 'version' && <ModalNuevaVersion doc={d} onClose={() => setModal(null)} onListo={n => actualizar(n, 'Nueva versión subida.')}/>}
    {modal === 'decision' && <ModalDecision documentoId={d.id} titulo={d.titulo} tipoFirma={d.version_actual.flujo.tipo_firma} onClose={() => setModal(null)}
      firmantePrevio={d.es_firmante_previo} onFirmar={() => setModal('fes')}
      onCambioSolicitado={() => { setModal(null); avisar('Cambio de flujo solicitado.'); doc.recargar(); refrescarPanel() }}
      onListo={(n, firmar) => {
        actualizar(n, n.estado === 'POR_FIRMAR' ? 'Documento aprobado: quedó listo para tu firma.' : 'Decisión registrada.')
        if (firmar && n.estado === 'POR_FIRMAR') setModal(n.version_actual.flujo.tipo_firma === 'FEA' ? 'fea' : 'fes')
      }}/>}
    {modal === 'solicitud' && <ModalSolicitudFlujo doc={d} onClose={() => setModal(null)} onListo={() => { setModal(null); avisar('Solicitud enviada.'); doc.recargar() }}/>}
    {modal === 'fes' && <FirmaFES documentoId={d.id} titulo={d.titulo} onClose={() => { setModal(null); doc.recargar() }} onFirmado={() => refrescarPanel()}/>}
    {modal === 'fea' && <FirmaFEA documentoId={d.id} titulo={d.titulo} onClose={() => { setModal(null); doc.recargar() }} onFirmado={() => refrescarPanel()}/>}
  </div>
}
