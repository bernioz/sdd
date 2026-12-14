'use client'

import { useState } from 'react'
import { api } from '../lib/api'
import { fechaHora, haceCuanto, TIPOS_FIRMA, TIPOS_FIRMA_CORTO } from '../lib/textos'
import type { Paginado, Pendiente, PorFirmar, Solicitud, TipoFirma } from '../lib/tipos'
import { esAdmin, useApp } from '../contexto'
import { Alerta, Avatar, Button, Cargando, EmptyState, FileMark, Icon, Modal, PageTitle, Paginacion, Status, useAccion, useCarga } from '../ui'
import { FirmaFEA, FirmaFES } from './Firmar'

const POR_PAGINA = 20

export function Aprobaciones() {
  const { abrirDocumento, avisar, refrescarPanel, usuario } = useApp()
  const [pagina, setPagina] = useState(1)
  const [sel, setSel] = useState(0)
  const [comentario, setComentario] = useState('')
  const lista = useCarga(() => api<Paginado<Pendiente>>('/aprobaciones/pendientes/', { query: { pagina, por_pagina: POR_PAGINA } }), [pagina])
  const { ocupado, error, setError, ejecutar } = useAccion()
  const filas = lista.datos?.results ?? []
  const actual = filas[Math.min(sel, filas.length - 1)]

  const decidir = async (decision: 'aprobar' | 'rechazar' | 'solicitar_cambios') => {
    if (!actual) return
    if (decision !== 'aprobar' && !comentario.trim()) return setError('Añade un comentario para explicar esta decisión.')
    const ok = await ejecutar(() => api(`/documentos/${actual.id}/decision/`, { json: { decision, comentario } }))
    if (ok) { avisar(decision === 'aprobar' ? 'Documento aprobado.' : decision === 'rechazar' ? 'Documento rechazado.' : 'Cambios solicitados.'); setComentario(''); setSel(0); lista.recargar(); refrescarPanel() }
  }

  return <div className="page approvals-page">
    <PageTitle title="Aprobaciones" description={esAdmin(usuario) && !usuario.es_aprobador ? 'Documentos en revisión (como administrador los ves en modo lectura).' : 'Revisa y decide los documentos pendientes de tu aprobación.'}/>
    <div className="approval-stats"><button className="active"><strong>{lista.datos?.count ?? '—'}</strong><span>Pendientes</span></button></div>
    {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : !actual ? <section className="panel simple-empty"><EmptyState icon="check" title="No hay documentos pendientes" text="Cuando un documento requiera tu aprobación, aparecerá aquí."/></section> :
      <div className="approval-layout">
        <section className="approval-inbox panel"><div className="approval-filter"><strong>Pendientes</strong></div>
          {filas.map((x, i) => <button key={x.id} className={actual.id === x.id ? 'active' : ''} onClick={() => { setSel(i); setError(''); setComentario('') }}><FileMark type="DOC"/><span><strong>{x.titulo}</strong><small>{x.autor.nombre_completo} · {haceCuanto(x.fecha_envio)}</small><Status>{x.estado}</Status></span><Icon name="chevron" size={16}/></button>)}
          <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina}/>
        </section>
        <section className="approval-detail panel">
          <div className="approval-doc-head"><div><FileMark type="DOC"/><span><h2>{actual.titulo}</h2><p>Enviado por {actual.autor.nombre_completo} · {fechaHora(actual.fecha_envio)}</p></span></div><button onClick={() => abrirDocumento(actual.id)}>Ver documento completo <Icon name="arrow" size={15}/></button></div>
          <div className="approval-summary"><div><span>Categoría</span><strong>{actual.categoria}</strong></div><div><span>Carpeta</span><strong>{actual.carpeta}</strong></div><div><span>Versión</span><strong>v{actual.numero_version}</strong></div><div><span>Firma después</span><strong>{TIPOS_FIRMA_CORTO[actual.tipo_firma as TipoFirma] ?? actual.tipo_firma}</strong></div><div><span>Aprobador</span><strong>{actual.aprobador?.nombre_completo ?? '—'}</strong></div></div>
          {!actual.puede_decidir ? <Alerta tipo="info">{actual.motivo_bloqueo ?? 'No puedes decidir sobre este documento.'}</Alerta> : <>
            <Alerta onClose={() => setError('')}>{error}</Alerta>
            <div className={`approval-comment ${error ? 'has-error' : ''}`}><label htmlFor="comentario-aprobacion">Comentario para el autor</label><textarea id="comentario-aprobacion" value={comentario} onChange={e => { setComentario(e.target.value); setError('') }} placeholder="Obligatorio para rechazar o solicitar cambios..."/></div>
            <div className="approval-buttons"><Button variant="danger" onClick={() => decidir('rechazar')} disabled={ocupado}>Rechazar</Button><Button variant="secondary" onClick={() => decidir('solicitar_cambios')} disabled={ocupado}>Solicitar cambios</Button><Button icon="check" onClick={() => decidir('aprobar')} disabled={ocupado}>Aprobar documento</Button></div>
          </>}
        </section>
      </div>}
  </div>
}

export function PorFirmarPantalla() {
  const { abrirDocumento, usuario, refrescarPanel } = useApp()
  const [tipo, setTipo] = useState<'' | 'FES' | 'FEA'>('')
  const [pagina, setPagina] = useState(1)
  const [firmando, setFirmando] = useState<PorFirmar | null>(null)
  const lista = useCarga(() => api<Paginado<PorFirmar>>('/firmas/pendientes/', { query: { tipo_firma: tipo, pagina, por_pagina: POR_PAGINA } }), [tipo, pagina])
  const cerrar = () => { setFirmando(null); lista.recargar(); refrescarPanel() }
  return <div className="page signing-queue">
    <PageTitle title="Por firmar" description="Documentos que te asignaron para firmar." action={<span className="authorized-badge"><Icon name="shield" size={15}/>{[usuario.es_firmante_autorizado && 'Firmante autorizado', usuario.es_firmante_fea && 'Firmante FEA'].filter(Boolean).join(' · ')}</span>}/>
    <div className="signing-info"><Icon name="lock"/><div><strong>Firma electrónica</strong><p>FES: tu identidad se verifica con un código enviado a tu correo antes de cada firma. FEA: se realiza con el certificado del Firmante FEA (método por definir). Los documentos firmados quedan bloqueados.</p></div></div>
    <section className="panel signing-list">
      <div className="signing-list-head"><div><strong>{lista.datos?.count ?? 0} documento{lista.datos?.count === 1 ? '' : 's'} pendiente{lista.datos?.count === 1 ? '' : 's'}</strong><span>Ordenados por fecha de envío</span></div>
        <div className="view-toggle sdd-segmentos">{([['', 'Todos'], ['FES', 'FES'], ['FEA', 'FEA']] as const).map(([v, t]) => <button key={v} className={tipo === v ? 'active' : ''} onClick={() => { setTipo(v); setPagina(1) }}>{t}</button>)}</div></div>
      {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.length === 0 ? <EmptyState icon="shield" title="No tienes documentos por firmar" text="Cuando alguien te envíe un documento a firmar, aparecerá aquí."/> :
        lista.datos?.results.map(item => <div className="signing-row" key={item.id}>
          <FileMark type="PDF" color="red"/>
          <div className="signing-document"><strong>{item.titulo}{item.visibilidad === 'RESTRINGIDO' && <em className="sdd-restringido">Restringido</em>}</strong><small>{item.autor.nombre_completo} · {item.carpeta} · {item.categoria}</small></div>
          <div className="signing-meta">
            <span className={`signing-tipo ${item.tipo_firma.toLowerCase()}`}>{TIPOS_FIRMA_CORTO[item.tipo_firma]}</span>
            <span><Icon name="clock" size={14}/>{haceCuanto(item.fecha_envio)}</span>
            <span><Icon name="file" size={14}/>Versión {item.numero_version}</span>
          </div>
          <div className="signing-actions"><Button variant="secondary" icon="eye" onClick={() => abrirDocumento(item.id)}>Revisar</Button><Button icon="shield" onClick={() => setFirmando(item)}>Firmar con {item.tipo_firma}</Button></div>
        </div>)}
      <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina}/>
    </section>
    {firmando?.tipo_firma === 'FES' && <FirmaFES documentoId={firmando.id} titulo={firmando.titulo} onClose={cerrar} onFirmado={refrescarPanel}/>}
    {firmando?.tipo_firma === 'FEA' && <FirmaFEA documentoId={firmando.id} titulo={firmando.titulo} onClose={cerrar}/>}
  </div>
}

function ModalResolver({ s, aceptar, onClose, onListo }: { s: Solicitud; aceptar: boolean; onClose: () => void; onListo: () => void }) {
  const [comentario, setComentario] = useState('')
  const { ocupado, error, ejecutar } = useAccion()
  const enviar = async () => { if (await ejecutar(() => api(`/solicitudes-cambio-flujo/${s.id}/${aceptar ? 'aceptar' : 'rechazar'}/`, { json: { comentario } }))) onListo() }
  return <Modal titulo={aceptar ? 'Aceptar cambio de flujo' : 'Rechazar cambio de flujo'} subtitulo={s.documento.titulo} onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button variant={aceptar ? 'primary' : 'danger'} onClick={enviar} disabled={ocupado}>{aceptar ? 'Aceptar' : 'Rechazar'}</Button></>}>
    <div className="sdd-form"><Alerta>{error}</Alerta>
      {aceptar && <Alerta tipo="aviso">Al aceptar, el flujo del documento se reinicia con la configuración propuesta.</Alerta>}
      <label className="sdd-campo"><span>Comentario {aceptar ? '(opcional)' : ''}</span><textarea value={comentario} onChange={e => setComentario(e.target.value)}/></label></div>
  </Modal>
}

const describir = (requiere: boolean, tipo: TipoFirma) => `${requiere ? 'Con aprobación' : 'Sin aprobación'} · ${TIPOS_FIRMA[tipo]}`

export function Solicitudes() {
  const { abrirDocumento, avisar } = useApp()
  const [estado, setEstado] = useState('PENDIENTE')
  const [pagina, setPagina] = useState(1)
  const [resolver, setResolver] = useState<{ s: Solicitud; aceptar: boolean } | null>(null)
  const lista = useCarga(() => api<Paginado<Solicitud>>('/solicitudes-cambio-flujo/', { query: { estado, pagina, por_pagina: POR_PAGINA, orden: '-fecha_creacion' } }), [estado, pagina])
  return <div className="page">
    <PageTitle title="Cambios de flujo" description="Solicitudes para cambiar la aprobación o la firma de un documento (CU-07)."/>
    <div className="admin-tabs">{[['PENDIENTE', 'Pendientes'], ['ACEPTADA', 'Aceptadas'], ['RECHAZADA', 'Rechazadas'], ['', 'Todas']].map(([v, t]) => <button key={v} className={estado === v ? 'active' : ''} onClick={() => { setEstado(v); setPagina(1) }}>{t}</button>)}</div>
    <section className="panel sdd-lista">
      {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.length === 0 ? <EmptyState icon="refresh" title="No hay solicitudes" text="Las solicitudes de cambio de flujo aparecerán aquí."/> :
        lista.datos?.results.map(s => <div className="sdd-item" key={s.id}>
          <Avatar nombre={s.solicitante.nombre_completo} id={s.solicitante.id}/>
          <div className="sdd-item-main"><strong><button className="sdd-enlace" onClick={() => abrirDocumento(s.documento.id)}>{s.documento.titulo}</button> <Status>{s.estado_etiqueta}</Status></strong>
            <small>{s.solicitante.nombre_completo} · {fechaHora(s.fecha_creacion)}</small>
            <p>Propone: <b>{describir(s.requiere_aprobacion, s.tipo_firma)}</b>{s.aprobador && ` · aprobador ${s.aprobador.nombre_completo}`}{s.firmante && ` · firmante ${s.firmante.nombre_completo}`}</p>
            <blockquote>«{s.motivo}»</blockquote>
            {s.resuelta_por && <small>Resuelta por {s.resuelta_por.nombre_completo} · {fechaHora(s.fecha_resolucion)}{s.comentario_resolucion && ` · «${s.comentario_resolucion}»`}</small>}</div>
          {s.puede_resolver && s.estado === 'PENDIENTE' && <div className="sdd-acciones"><Button variant="danger" onClick={() => setResolver({ s, aceptar: false })}>Rechazar</Button><Button icon="check" onClick={() => setResolver({ s, aceptar: true })}>Aceptar</Button></div>}
        </div>)}
      <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina} etiqueta="solicitudes"/>
    </section>
    {resolver && <ModalResolver {...resolver} onClose={() => setResolver(null)} onListo={() => { setResolver(null); avisar('Solicitud resuelta.'); lista.recargar() }}/>}
  </div>
}
