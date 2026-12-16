'use client'

import { useState } from 'react'
import { api, urlApi } from '../lib/api'
import { colorTipo, fechaHora, haceCuanto } from '../lib/textos'
import type { DocumentoDetalle, Paginado, Seguimiento as Fila } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Button, Cargando, EmptyState, FileMark, Icon, PageTitle, Paginacion, Status, useAccion, useCarga } from '../ui'
import { ModalNuevaVersion } from './Detalle'

const POR_PAGINA = 20
type Etapa = '' | 'en_curso' | 'devueltos' | 'terminados'
const ETAPAS: [Etapa, string][] = [['', 'Todos'], ['en_curso', 'En curso'], ['devueltos', 'Devueltos'], ['terminados', 'Terminados']]

/** Quién tiene el documento ahora y qué falta (S-149). */
function situacion(d: Fila): string {
  const firmante = d.firmante?.nombre_completo ?? 'el firmante'
  switch (d.estado) {
    case 'BORRADOR': return 'Preparando el flujo.'
    case 'EN_REVISION': {
      // S-156: primero firman los firmantes previos (en cualquier orden); luego revisa el firmante final (S-158: FEA o FES).
      const faltan = d.firmantes_previos.filter(p => !p.firmado).map(p => p.usuario.nombre_completo)
      if (faltan.length) return `Esperando las firmas de ${faltan.join(', ')} (${d.firmantes_previos.length - faltan.length} de ${d.firmantes_previos.length}). Después lo revisa ${firmante}.`
      return d.firmantes_previos.length ? `Ya firmaron todos los firmantes previos. Esperando la revisión de ${firmante}.` : `Esperando la revisión de ${firmante}.`
    }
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
  const { abrirDocumento, ir, avisar, refrescarPanel } = useApp()
  // Corregir y reenviar desde aquí: el autor sube la versión corregida sin salir de «Seguimiento».
  const [corrigiendo, setCorrigiendo] = useState<DocumentoDetalle | null>(null)
  const abrir = useAccion()
  const corregir = (id: number) => abrir.ejecutar(async () => setCorrigiendo(await api<DocumentoDetalle>(`/documentos/${id}/`)))
  const [etapa, setEtapa] = useState<Etapa>('')
  const [pagina, setPagina] = useState(1)
  const lista = useCarga(() => api<Paginado<Fila>>('/documentos/seguimiento/', { query: { etapa, pagina, por_pagina: POR_PAGINA } }), [etapa, pagina])

  return <div className="page">
    <PageTitle title="Seguimiento" description="Los documentos que subiste: en qué etapa van, quién los tiene y, cuando quedan firmados, su descarga."/>
    <div className="admin-tabs sdd-bandeja-tabs">{ETAPAS.map(([v, t]) => <button key={v} className={etapa === v ? 'active' : ''} onClick={() => { setEtapa(v); setPagina(1) }}>{t}</button>)}</div>
    <section className="panel sdd-seguimiento">
      <Alerta onClose={() => abrir.setError('')}>{abrir.error}</Alerta>
      {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.length === 0
        ? <EmptyState icon="file" title="No hay documentos aquí" text="Cuando subas o crees un documento, podrás seguir su avance desde esta pantalla." action="Subir documento" onAction={() => ir('subir')}/>
        : lista.datos?.results.map(d => <article key={d.id} className="sdd-seg-fila">
          <div className="sdd-seg-cabeza">
            <FileMark type={d.tipo} color={colorTipo(d.tipo)}/>
            <div className="sdd-seg-titulo"><strong>{d.titulo}{d.firmado && <Icon name="lock" size={13}/>}</strong><small>{d.carpeta.nombre} · {d.categoria.nombre} · versión {d.numero_version} · {haceCuanto(d.fecha_estado)}</small></div>
            <Status>{d.estado}</Status>
            <div className="sdd-seg-acciones">
              <Button variant="secondary" icon="eye" onClick={() => abrirDocumento(d.id)}>Ver</Button>
              {(d.estado === 'CAMBIOS_SOLICITADOS' || d.estado === 'RECHAZADO') && !d.en_papelera && (d.borrador_id
                // S-157: hecho con «Crear archivo»: se edita el texto y se guarda como la siguiente versión.
                ? <Button icon="edit" onClick={() => ir('crear', { borradorId: d.borrador_id!, desde: 'seguimiento' })}>Editar y reenviar</Button>
                : <Button icon="upload" onClick={() => void corregir(d.id)} disabled={abrir.ocupado} title="Sube el archivo corregido como una nueva versión">Subir versión corregida</Button>)}
              {d.firmado && <a className="button primary" href={urlApi(`/documentos/${d.id}/descargar/`)}><Icon name="download" size={17}/><span>Descargar firmado</span></a>}
            </div>
          </div>
          <div className="tracker-steps sdd-seg-pasos">{d.progreso.map((p, i) => <div className={`${p.situacion === 'completado' ? 'done' : ''} ${p.situacion === 'actual' ? 'current' : ''}`} key={`${p.estado}-${i}`}><i>{p.situacion === 'completado' ? <Icon name="check" size={10}/> : i + 1}</i><span>{p.etiqueta}</span></div>)}</div>
          <p className="sdd-seg-situacion">{d.cambio_flujo_pendiente
            ? `${d.cambio_flujo_pendiente.solicitante.nombre_completo} pidió derivarlo a ${d.cambio_flujo_pendiente.destino?.nombre_completo ?? 'otra persona'}. Espera su respuesta.`
            : situacion(d)}</p>
          {d.firmantes_previos.length > 0 && <div className="sdd-seg-firmas" aria-label="Firmas del documento">
            {d.firmantes_previos.map(p => <span key={p.usuario.id} className={p.firmado ? 'ok' : ''} title={p.firmado && p.fecha ? `Firmó ${fechaHora(p.fecha)}` : 'Pendiente'}>
              <Icon name={p.firmado ? 'check' : 'clock'} size={13}/>{p.usuario.nombre_completo}<small>{p.firmado ? 'firmó' : 'pendiente'}</small></span>)}
            <span className={`fea ${d.firmado ? 'ok' : ''}`}><Icon name={d.firmado ? 'check' : 'shield'} size={13}/>{d.firmante?.nombre_completo ?? 'Firmante final'}<small>{d.firmado ? `firmó (${d.tipo_firma})` : `${d.tipo_firma} · al final`}</small></span>
          </div>}
          {d.cambio_flujo_pendiente && <blockquote className="sdd-seg-comentario sdd-seg-cambio">Motivo del cambio de flujo: «{d.cambio_flujo_pendiente.motivo}»</blockquote>}
          {d.ultima_decision && d.ultima_decision.comentario && (d.estado === 'RECHAZADO' || d.estado === 'CAMBIOS_SOLICITADOS') &&
            <blockquote className="sdd-seg-comentario"><strong>{d.ultima_decision.aprobador.nombre_completo}</strong> · {fechaHora(d.ultima_decision.fecha)}<br/>«{d.ultima_decision.comentario}»</blockquote>}
        </article>)}
      <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina}/>
    </section>
    {corrigiendo && <ModalNuevaVersion doc={corrigiendo} onClose={() => setCorrigiendo(null)}
      onListo={n => { setCorrigiendo(null); lista.recargar(); refrescarPanel(); avisar(`Versión ${n.numero_version} enviada: el flujo de revisión y firma volvió a empezar.`) }}/>}
  </div>
}
