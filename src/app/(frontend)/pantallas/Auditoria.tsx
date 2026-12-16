'use client'

import { FormEvent, useState } from 'react'
import { api, mensajeDe } from '../lib/api'
import { accion, fechaHora } from '../lib/textos'
import type { EventoAuditoria, Paginado, ResultadoVerificacion } from '../lib/tipos'
import { Alerta, Avatar, Button, Cargando, Icon, Modal, PageTitle, Paginacion, useCarga } from '../ui'

const POR_PAGINA = 25
const GRUPOS = [['', 'Todas las acciones'], ['auth.', 'Sesiones'], ['usuario.', 'Usuarios'], ['carpeta.', 'Carpetas y permisos'], ['flujo.', 'Reglas y aprobaciones'], ['documento.', 'Documentos'], ['firma.', 'Firmas'], ['redaccion.', 'Borradores'], ['auditoria.', 'Auditoría']]
const icono = (a: string) => a.startsWith('auth') ? 'lock' : a.startsWith('usuario') ? 'users' : a.startsWith('carpeta') ? 'folder' : a.startsWith('flujo') ? 'check' : a.startsWith('firma') || a === 'documento.firmado' || a === 'documento.firma_previa' ? 'shield' : a.includes('descargado') ? 'download' : 'file'

/** `incrustada`: dentro de Administración (S-154), sin el título de página propio. */
export function Auditoria({ incrustada = false }: { incrustada?: boolean }) {
  const [entrada, setEntrada] = useState('')
  const [buscar, setBuscar] = useState('')
  const [grupo, setGrupo] = useState('')
  const [desde, setDesde] = useState('')
  const [hasta, setHasta] = useState('')
  const [pagina, setPagina] = useState(1)
  const [detalle, setDetalle] = useState<EventoAuditoria | null>(null)
  const [verificacion, setVerificacion] = useState<ResultadoVerificacion | string | null>(null)
  const [verificando, setVerificando] = useState(false)
  const eventos = useCarga(() => api<Paginado<EventoAuditoria>>('/auditoria/eventos/', { query: {
    buscar, accion: grupo, fecha_desde: desde ? `${desde}T00:00:00` : undefined, fecha_hasta: hasta ? `${hasta}T23:59:59` : undefined,
    orden: '-secuencia', pagina, por_pagina: POR_PAGINA,
  } }), [buscar, grupo, desde, hasta, pagina])

  const verificar = async () => {
    setVerificando(true)
    try { setVerificacion(await api<ResultadoVerificacion>('/auditoria/eventos/verificar/')) } catch (e) { setVerificacion(mensajeDe(e)) }
    setVerificando(false)
    eventos.recargar()
  }

  const botonVerificar = <Button variant="secondary" icon="shield" onClick={verificar} disabled={verificando}>{verificando ? 'Verificando...' : 'Verificar integridad'}</Button>
  return <div className={incrustada ? 'activity-page sdd-admin-registro' : 'page activity-page'}>
    {incrustada ? <div className="sdd-admin-acciones">{botonVerificar}</div> : <PageTitle title="Registro de actividad" description="Trazabilidad completa de las acciones. El registro es de solo inserción y está encadenado por hash." action={botonVerificar}/>}
    {verificacion && (typeof verificacion === 'string' ? <Alerta onClose={() => setVerificacion(null)}>{verificacion}</Alerta> :
      <Alerta tipo={verificacion.integra ? 'ok' : 'error'} onClose={() => setVerificacion(null)}>{verificacion.integra ? `Cadena íntegra: ${verificacion.eventos_verificados} eventos verificados.` : `Se detectaron alteraciones: evento #${verificacion.primer_error?.secuencia} (${verificacion.primer_error?.problema}).`}</Alerta>)}
    <section className="panel audit-panel">
      <div className="audit-toolbar">
        <form className="mini-search" onSubmit={(e: FormEvent) => { e.preventDefault(); setBuscar(entrada.trim()); setPagina(1) }}><Icon name="search" size={17}/><input value={entrada} onChange={e => setEntrada(e.target.value)} placeholder="Buscar por persona, objeto o acción..."/></form>
        <label><span>Acción</span><select value={grupo} onChange={e => { setGrupo(e.target.value); setPagina(1) }}>{GRUPOS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>
        <label><span>Desde</span><input type="date" value={desde} onChange={e => { setDesde(e.target.value); setPagina(1) }}/></label>
        <label><span>Hasta</span><input type="date" value={hasta} onChange={e => { setHasta(e.target.value); setPagina(1) }}/></label>
      </div>
      <div className="audit-notice"><Icon name="shield" size={16}/><span><strong>Registro protegido</strong> · Las acciones no pueden modificarse ni eliminarse.</span></div>
      <div className="audit-table">
        <div className="audit-row audit-head"><span>Persona</span><span>Acción</span><span>Elemento afectado</span><span>Fecha y hora</span><span>Origen</span><i/></div>
        {eventos.cargando ? <Cargando/> : eventos.error ? <Alerta>{eventos.error}</Alerta> : eventos.datos?.results.map(ev => <div className="audit-row" key={ev.id}>
          <span className="audit-person"><Avatar nombre={ev.actor_repr || 'Sistema'} id={ev.actor}/><span><strong>{ev.actor_repr || 'Sistema'}</strong><small>#{ev.secuencia}</small></span></span>
          <span className="audit-action"><i className="event-file"><Icon name={icono(ev.accion)} size={14}/></i><strong>{accion(ev.accion)}</strong></span>
          <span className="audit-target"><strong>{ev.objeto_repr || '—'}</strong><small>{ev.objeto_tipo}{ev.objeto_id ? ` #${ev.objeto_id}` : ''}</small></span>
          <span className="audit-date"><strong>{fechaHora(ev.fecha)}</strong></span>
          <span className="audit-origin"><Icon name="lock" size={13}/>{ev.ip ?? '—'}</span>
          <button title="Ver detalles" onClick={() => setDetalle(ev)}><Icon name="chevron" size={16}/></button>
        </div>)}
        {eventos.datos?.results.length === 0 && <div className="audit-empty"><Icon name="search" size={25}/><strong>No se encontraron movimientos</strong><span>Prueba con otros términos o cambia los filtros.</span></div>}
      </div>
      <Paginacion pagina={pagina} total={eventos.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina} etiqueta="movimientos"/>
    </section>
    {detalle && <Modal titulo={accion(detalle.accion)} subtitulo={`Evento #${detalle.secuencia} · ${fechaHora(detalle.fecha)}`} onClose={() => setDetalle(null)} ancho={720}>
      <div className="sdd-form">
        <dl className="sdd-dl"><dt>Persona</dt><dd>{detalle.actor_repr || 'Sistema'}</dd><dt>Acción</dt><dd><code>{detalle.accion}</code></dd><dt>Objeto</dt><dd>{detalle.objeto_tipo} #{detalle.objeto_id} · {detalle.objeto_repr}</dd><dt>IP</dt><dd>{detalle.ip ?? '—'}</dd><dt>Navegador</dt><dd>{detalle.user_agent || '—'}</dd><dt>Hash</dt><dd><code>{detalle.hash}</code></dd><dt>Hash anterior</dt><dd><code>{detalle.hash_anterior}</code></dd></dl>
        <pre className="sdd-json">{JSON.stringify(detalle.datos, null, 2)}</pre>
      </div>
    </Modal>}
  </div>
}
