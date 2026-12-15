'use client'

import { useState } from 'react'
import { api, urlApi } from '../lib/api'
import { colorTipo, fechaHora, haceCuanto } from '../lib/textos'
import type { Paginado, Seguimiento as Fila } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Button, Cargando, EmptyState, FileMark, Icon, PageTitle, Paginacion, Status, useCarga } from '../ui'

const POR_PAGINA = 20
type Etapa = '' | 'en_curso' | 'devueltos' | 'terminados'
const ETAPAS: [Etapa, string][] = [['', 'Todos'], ['en_curso', 'En curso'], ['devueltos', 'Devueltos'], ['terminados', 'Terminados']]

/** Quién tiene el documento ahora y qué falta (S-149). */
function situacion(d: Fila): string {
  const firmante = d.firmante?.nombre_completo ?? 'el firmante'
  switch (d.estado) {
    case 'BORRADOR': return 'Preparando el flujo.'
    case 'EN_REVISION': return `Esperando la revisión de ${firmante}.`
    case 'APROBADO': case 'POR_FIRMAR': return `Aprobado. Esperando la firma de ${firmante}.`
    case 'CAMBIOS_SOLICITADOS': return 'Te pidieron cambios: sube una nueva versión para volver a enviarlo.'
    case 'RECHAZADO': return 'Fue rechazado.'
    case 'FIRMADO': return 'Firmado. Ya puedes descargarlo.'
    case 'VIGENTE': return 'Vigente. No requería firma.'
    case 'VENCIDO': return 'Vencido.'
    default: return ''
  }
}

/** «Seguimiento»: los documentos que subí, en qué etapa van y, al quedar firmados, su descarga. */
export function Seguimiento() {
  const { abrirDocumento, ir } = useApp()
  const [etapa, setEtapa] = useState<Etapa>('')
  const [pagina, setPagina] = useState(1)
  const lista = useCarga(() => api<Paginado<Fila>>('/documentos/seguimiento/', { query: { etapa, pagina, por_pagina: POR_PAGINA } }), [etapa, pagina])

  return <div className="page">
    <PageTitle title="Seguimiento" description="Los documentos que subiste: en qué etapa van, quién los tiene y, cuando quedan firmados, su descarga."/>
    <div className="admin-tabs sdd-bandeja-tabs">{ETAPAS.map(([v, t]) => <button key={v} className={etapa === v ? 'active' : ''} onClick={() => { setEtapa(v); setPagina(1) }}>{t}</button>)}</div>
    <section className="panel sdd-seguimiento">
      {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.length === 0
        ? <EmptyState icon="file" title="No hay documentos aquí" text="Cuando subas o crees un documento, podrás seguir su avance desde esta pantalla." action="Subir documento" onAction={() => ir('subir')}/>
        : lista.datos?.results.map(d => <article key={d.id} className="sdd-seg-fila">
          <div className="sdd-seg-cabeza">
            <FileMark type={d.tipo} color={colorTipo(d.tipo)}/>
            <div className="sdd-seg-titulo"><strong>{d.titulo}{d.firmado && <Icon name="lock" size={13}/>}</strong><small>{d.carpeta.nombre} · {d.categoria.nombre} · versión {d.numero_version} · {haceCuanto(d.fecha_estado)}</small></div>
            <Status>{d.estado}</Status>
            <div className="sdd-seg-acciones">
              <Button variant="secondary" icon="eye" onClick={() => abrirDocumento(d.id)}>Ver</Button>
              {d.firmado && <a className="button primary" href={urlApi(`/documentos/${d.id}/descargar/`)}><Icon name="download" size={17}/><span>Descargar firmado</span></a>}
            </div>
          </div>
          <div className="tracker-steps sdd-seg-pasos">{d.progreso.map((p, i) => <div className={`${p.situacion === 'completado' ? 'done' : ''} ${p.situacion === 'actual' ? 'current' : ''}`} key={`${p.estado}-${i}`}><i>{p.situacion === 'completado' ? <Icon name="check" size={10}/> : i + 1}</i><span>{p.etiqueta}</span></div>)}</div>
          <p className="sdd-seg-situacion">{d.cambio_flujo_pendiente
            ? `${d.cambio_flujo_pendiente.solicitante.nombre_completo} pidió derivarlo a ${d.cambio_flujo_pendiente.destino?.nombre_completo ?? 'otra persona'}. Espera su respuesta.`
            : situacion(d)}</p>
          {d.cambio_flujo_pendiente && <blockquote className="sdd-seg-comentario sdd-seg-cambio">Motivo del cambio de flujo: «{d.cambio_flujo_pendiente.motivo}»</blockquote>}
          {d.ultima_decision && d.ultima_decision.comentario && (d.estado === 'RECHAZADO' || d.estado === 'CAMBIOS_SOLICITADOS') &&
            <blockquote className="sdd-seg-comentario"><strong>{d.ultima_decision.aprobador.nombre_completo}</strong> · {fechaHora(d.ultima_decision.fecha)}<br/>«{d.ultima_decision.comentario}»</blockquote>}
        </article>)}
      <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina}/>
    </section>
  </div>
}
