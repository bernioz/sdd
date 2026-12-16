'use client'

import { useState } from 'react'
import { api } from '../lib/api'
import { fechaHora, haceCuanto, TIPOS_FIRMA, TIPOS_FIRMA_CORTO } from '../lib/textos'
import type { CambioPendiente, Paginado, Pendiente, PorFirmar, Solicitud, TipoFirma } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Avatar, Button, Cargando, EmptyState, FileMark, Icon, Modal, PageTitle, Paginacion, Status, useAccion, useCarga } from '../ui'
import { ModalDecision } from './Decision'
import { FirmaFEA, FirmaFES } from './Firmar'

const POR_PAGINA = 20

/** Marca de un documento con cambio de flujo pendiente en la bandeja (S-155). */
function MarcaCambio({ c }: { c: CambioPendiente | null }) {
  if (!c) return null
  return <span className="sdd-marca-cambio" title={`«${c.motivo}»`}><Icon name="refresh" size={13}/>Cambio de flujo: espera a {c.destino?.nombre_completo ?? 'un administrador'}</span>
}

type Pestana = 'revisar' | 'firmar'

/**
 * «Por revisar y firmar» (S-148): el firmante asignado primero revisa el
 * documento (aprobar, solicitar cambios o rechazar) y, una vez aprobado, lo firma.
 */
export function PorFirmarPantalla() {
  const { abrirDocumento, usuario, panel, refrescarPanel, ruta, avisar } = useApp()
  const fea = usuario.es_firmante_fea
  // Abre en «Por revisar» si hay algo que revisar (o nada que firmar); si no, en «Por firmar».
  const inicial: Pestana = ruta.seccion === 'firmar' || ruta.seccion === 'revisar' ? ruta.seccion
    : ruta.screen === 'aprobaciones' || (panel?.por_aprobar ?? 0) > 0 || !panel?.por_firmar ? 'revisar' : 'firmar'
  const [pestana, setPestana] = useState<Pestana>(inicial)
  const [tipo, setTipo] = useState<'' | 'FES' | 'FEA'>('')
  const [pagina, setPagina] = useState(1)
  const [firmando, setFirmando] = useState<{ id: number; titulo: string; tipo_firma: string } | null>(null)
  const [decidiendo, setDecidiendo] = useState<Pendiente | null>(null)
  const revisar = useCarga(() => api<Paginado<Pendiente>>('/aprobaciones/pendientes/', { query: { pagina: pestana === 'revisar' ? pagina : 1, por_pagina: POR_PAGINA } }), [pestana, pagina])
  const firmar = useCarga(() => api<Paginado<PorFirmar>>('/firmas/pendientes/', { query: { tipo_firma: fea ? tipo : '', pagina: pestana === 'firmar' ? pagina : 1, por_pagina: POR_PAGINA } }), [tipo, pestana, pagina, fea])
  const recargar = () => { revisar.recargar(); firmar.recargar(); refrescarPanel() }
  const cerrarFirma = () => { setFirmando(null); recargar() }
  const cambiar = (p: Pestana) => { setPestana(p); setPagina(1) }
  const nRevisar = revisar.datos?.count, nFirmar = firmar.datos?.count
  const plural = (n: number | undefined, s: string) => `${n ?? 0} documento${n === 1 ? '' : 's'} ${s}`

  return <div className="page signing-queue">
    <PageTitle title="Por revisar y firmar" description="Revisa los documentos que te asignaron: apruébalos, solicita cambios o recházalos. Los aprobados quedan listos para tu firma. Si te piden firmar antes del firmante final, firmas directamente desde «Revisar»."
      action={<span className="authorized-badge"><Icon name="shield" size={15}/>{fea ? 'Firmante FEA' : 'Firmante FES'}</span>}/>
    <div className="admin-tabs sdd-bandeja-tabs">
      <button className={pestana === 'revisar' ? 'active' : ''} onClick={() => cambiar('revisar')}>Por revisar{!!nRevisar && <em>{nRevisar}</em>}</button>
      <button className={pestana === 'firmar' ? 'active' : ''} onClick={() => cambiar('firmar')}>Por firmar{!!nFirmar && <em>{nFirmar}</em>}</button>
    </div>
    {pestana === 'revisar' ? <section className="panel signing-list">
      <div className="signing-list-head"><div><strong>{plural(nRevisar, 'por revisar')}</strong><span>Ordenados por fecha de envío</span></div></div>
      {revisar.cargando ? <Cargando/> : revisar.error ? <Alerta>{revisar.error}</Alerta> : revisar.datos?.results.length === 0 ? <EmptyState icon="check" title="No tienes documentos por revisar" text="Cuando suban un documento que debas firmar, primero aparecerá aquí para que lo revises."/> :
        revisar.datos?.results.map(item => <div className="signing-row" key={item.id}>
          <FileMark type="PDF" color="red"/>
          <div className="signing-document"><strong>{item.titulo}</strong><small>{item.autor.nombre_completo} · {item.carpeta} · {item.categoria}</small><MarcaCambio c={item.cambio_flujo_pendiente}/></div>
          <div className="signing-meta">
            {item.es_firmante_previo ? <span className="signing-tipo fes" title="Firmas antes del firmante final">FES · firma previa</span>
              : item.tipo_firma !== 'SIN_FIRMA' && <span className={`signing-tipo ${item.tipo_firma.toLowerCase()}`}>{TIPOS_FIRMA_CORTO[item.tipo_firma as TipoFirma] ?? item.tipo_firma}</span>}
            {item.firmantes_previos.length > 0 && <span title={item.firmantes_previos.map(p => `${p.usuario.nombre_completo}: ${p.firmado ? 'firmó' : 'pendiente'}`).join(' · ')}><Icon name="users" size={14}/>Firmas previas {item.firmantes_previos.filter(p => p.firmado).length} de {item.firmantes_previos.length}</span>}
            <span><Icon name="clock" size={14}/>{haceCuanto(item.fecha_envio)}</span>
            <span><Icon name="file" size={14}/>Versión {item.numero_version}</span>
          </div>
          <div className="signing-actions"><Button variant="secondary" icon="eye" onClick={() => abrirDocumento(item.id)}>Ver</Button>
            {item.puede_decidir ? <Button icon="check" onClick={() => setDecidiendo(item)}>Revisar</Button> : !item.cambio_flujo_pendiente && <small className="sdd-ayuda" title={item.motivo_bloqueo ?? ''}>{item.motivo_bloqueo}</small>}</div>
        </div>)}
      <Paginacion pagina={pagina} total={nRevisar ?? 0} porPagina={POR_PAGINA} onCambio={setPagina}/>
    </section> : <section className="panel signing-list">
      <div className="signing-list-head"><div><strong>{plural(nFirmar, 'por firmar')}</strong><span>Ya aprobados · ordenados por fecha de envío</span></div>
        {fea && <div className="view-toggle sdd-segmentos">{([['', 'Todos'], ['FES', 'FES'], ['FEA', 'FEA']] as const).map(([v, t]) => <button key={v} className={tipo === v ? 'active' : ''} onClick={() => { setTipo(v); setPagina(1) }}>{t}</button>)}</div>}</div>
      {firmar.cargando ? <Cargando/> : firmar.error ? <Alerta>{firmar.error}</Alerta> : firmar.datos?.results.length === 0 ? <EmptyState icon="shield" title="No tienes documentos por firmar" text="Los documentos que apruebes aparecerán aquí para firmarlos."/> :
        firmar.datos?.results.map(item => <div className="signing-row" key={item.id}>
          <FileMark type="PDF" color="red"/>
          <div className="signing-document"><strong>{item.titulo}{item.visibilidad === 'RESTRINGIDO' && <em className="sdd-restringido">Restringido</em>}</strong><small>{item.autor.nombre_completo} · {item.carpeta} · {item.categoria}</small><MarcaCambio c={item.cambio_flujo_pendiente}/></div>
          <div className="signing-meta">
            <span className={`signing-tipo ${item.tipo_firma.toLowerCase()}`}>{TIPOS_FIRMA_CORTO[item.tipo_firma]}</span>
            <span><Icon name="clock" size={14}/>{haceCuanto(item.fecha_envio)}</span>
            <span><Icon name="file" size={14}/>Versión {item.numero_version}</span>
          </div>
          <div className="signing-actions"><Button variant="secondary" icon="eye" onClick={() => abrirDocumento(item.id)}>Ver</Button>{!item.cambio_flujo_pendiente && <Button icon="shield" onClick={() => setFirmando(item)}>Firmar con {item.tipo_firma}</Button>}</div>
        </div>)}
      <Paginacion pagina={pagina} total={nFirmar ?? 0} porPagina={POR_PAGINA} onCambio={setPagina}/>
    </section>}
    {decidiendo && <ModalDecision documentoId={decidiendo.id} titulo={decidiendo.titulo} tipoFirma={decidiendo.tipo_firma} onClose={() => setDecidiendo(null)}
      firmantePrevio={decidiendo.es_firmante_previo}
      onFirmar={() => { setFirmando({ id: decidiendo.id, titulo: decidiendo.titulo, tipo_firma: 'FES' }); setDecidiendo(null) }}
      onCambioSolicitado={() => { setDecidiendo(null); recargar(); avisar('Cambio de flujo solicitado: sigue en tu bandeja hasta que se resuelva.') }}
      onListo={(d, conFirma) => {
        setDecidiendo(null); recargar()
        if (conFirma && d.estado === 'POR_FIRMAR') setFirmando({ id: d.id, titulo: d.titulo, tipo_firma: d.version_actual.flujo.tipo_firma })
        else avisar(d.estado === 'POR_FIRMAR' ? 'Documento aprobado: quedó en «Por firmar».' : d.estado === 'RECHAZADO' ? 'Documento rechazado.' : d.estado === 'CAMBIOS_SOLICITADOS' ? 'Cambios solicitados al autor.' : 'Decisión registrada.')
      }}/>}
    {firmando?.tipo_firma === 'FES' && <FirmaFES documentoId={firmando.id} titulo={firmando.titulo} onClose={cerrarFirma} onFirmado={refrescarPanel}/>}
    {firmando?.tipo_firma === 'FEA' && <FirmaFEA documentoId={firmando.id} titulo={firmando.titulo} onClose={cerrarFirma} onFirmado={refrescarPanel}/>}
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
    <PageTitle title="Cambios de flujo" description="Documentos que te derivaron con otro tipo de firma u otro firmante: acéptalos o recházalos. También ves los cambios que pediste tú."/>
    <div className="admin-tabs">{[['PENDIENTE', 'Pendientes'], ['ACEPTADA', 'Aceptadas'], ['RECHAZADA', 'Rechazadas'], ['', 'Todas']].map(([v, t]) => <button key={v} className={estado === v ? 'active' : ''} onClick={() => { setEstado(v); setPagina(1) }}>{t}</button>)}</div>
    <section className="panel sdd-lista">
      {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.length === 0 ? <EmptyState icon="refresh" title="No hay solicitudes" text="Las solicitudes de cambio de flujo aparecerán aquí."/> :
        lista.datos?.results.map(s => <div className="sdd-item" key={s.id}>
          <Avatar nombre={s.solicitante.nombre_completo} id={s.solicitante.id}/>
          <div className="sdd-item-main"><strong>{s.documento.titulo} <Status>{s.estado_etiqueta}</Status></strong>
            <small>{s.solicitante.nombre_completo} · {fechaHora(s.fecha_creacion)}</small>
            <p>Propone: <b>{describir(s.requiere_aprobacion, s.tipo_firma)}</b>{s.aprobador && ` · aprobador ${s.aprobador.nombre_completo}`}{s.firmante && ` · firmante ${s.firmante.nombre_completo}`}</p>
            <blockquote>«{s.motivo}»</blockquote>
            {s.resuelta_por && <small>Resuelta por {s.resuelta_por.nombre_completo} · {fechaHora(s.fecha_resolucion)}{s.comentario_resolucion && ` · «${s.comentario_resolucion}»`}</small>}</div>
          <div className="sdd-acciones sdd-acciones-solicitud"><Button variant="secondary" icon="eye" onClick={() => abrirDocumento(s.documento.id)}>Ver documento</Button>
            {s.puede_resolver && s.estado === 'PENDIENTE' && <><Button variant="danger" onClick={() => setResolver({ s, aceptar: false })}>Rechazar</Button><Button icon="check" onClick={() => setResolver({ s, aceptar: true })}>Aceptar</Button></>}</div>
        </div>)}
      <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina} etiqueta="solicitudes"/>
    </section>
    {resolver && <ModalResolver {...resolver} onClose={() => setResolver(null)} onListo={() => { setResolver(null); avisar('Solicitud resuelta.'); lista.recargar() }}/>}
  </div>
}
