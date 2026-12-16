'use client'

import { FormEvent, useState } from 'react'
import { api } from '../lib/api'
import { APROBACION_VISIBLE, TIPOS_FIRMA } from '../lib/textos'
import type { DocumentoDetalle, TipoFirma, UsuarioResumen } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Button, Modal, useAccion, useCarga } from '../ui'
import { SelectorFirmante } from './Subir'

type Decision = 'aprobar' | 'rechazar' | 'solicitar_cambios'

/**
 * Aprobar, solicitar cambios o rechazar (S-148). Si quien decide es también el
 * firmante (siempre que el documento lleva firma), puede «Aprobar y firmar»:
 * se aprueba y `onListo` pide abrir la firma enseguida.
 */
export function ModalDecision({ documentoId, titulo, tipoFirma, onClose, onListo, onCambioSolicitado, firmantePrevio = false, onFirmar }: {
  documentoId: number; titulo: string; tipoFirma: TipoFirma | string
  onClose: () => void; onListo: (d: DocumentoDetalle, firmar: boolean) => void
  /** S-155: quien revisa pidió derivar el documento (otro tipo de firma u otra persona). */
  onCambioSolicitado: () => void
  /** S-156: quien revisa es un firmante FES previo: su visto bueno es firmar (con `onFirmar`). */
  firmantePrevio?: boolean; onFirmar?: () => void
}) {
  const [comentario, setComentario] = useState('')
  const [cambio, setCambio] = useState<DocumentoDetalle | null>(null)
  const { ocupado, error, setError, ejecutar } = useAccion()
  const abrirCambio = () => ejecutar(async () => setCambio(await api<DocumentoDetalle>(`/documentos/${documentoId}/`)))
  if (cambio) return <ModalSolicitudFlujo doc={cambio} desdeRevision onClose={() => setCambio(null)} onListo={onCambioSolicitado}/>
  const conFirma = tipoFirma === 'FES' || tipoFirma === 'FEA'
  const decidir = async (decision: Decision, firmar = false) => {
    if (decision !== 'aprobar' && !comentario.trim()) return setError('Añade un comentario para explicar esta decisión.')
    let d: DocumentoDetalle | null = null
    if (await ejecutar(async () => { d = await api<DocumentoDetalle>(`/documentos/${documentoId}/decision/`, { json: { decision, comentario } }) })) onListo(d!, firmar)
  }
  return <Modal titulo="Revisar documento" subtitulo={titulo} onClose={onClose} ancho={880} footer={<>
    <Button variant="secondary" icon="refresh" onClick={() => void abrirCambio()} disabled={ocupado} title="Derivarlo a otro tipo de firma o a otra persona">Solicitar cambio de flujo</Button>
    <span className="sdd-espacio"/>
    <Button variant="danger" onClick={() => decidir('rechazar')} disabled={ocupado}>Rechazar</Button>
    <Button variant="secondary" onClick={() => decidir('solicitar_cambios')} disabled={ocupado}>Solicitar cambios</Button>
    {firmantePrevio ? <Button icon="shield" onClick={onFirmar} disabled={ocupado || !onFirmar}>Firmar con FES</Button> : <>
      <Button variant={conFirma ? 'secondary' : 'primary'} icon="check" onClick={() => decidir('aprobar')} disabled={ocupado}>Aprobar</Button>
      {conFirma && <Button icon="shield" onClick={() => decidir('aprobar', true)} disabled={ocupado}>Aprobar y firmar</Button>}
    </>}
  </>}>
    <div className="sdd-form"><Alerta>{error}</Alerta>
      <label className="sdd-campo"><span>Comentario para el autor (obligatorio para rechazar o solicitar cambios)</span><textarea value={comentario} onChange={e => { setComentario(e.target.value); setError('') }} placeholder="Explica tu decisión..."/></label>
      <small className="sdd-ayuda">{firmantePrevio
        ? 'Te piden firmar este documento antes del firmante final: tu firma (FES) es tu visto bueno. Cuando hayan firmado todos, el documento llega al firmante final para su revisión y firma.'
        : conFirma
        ? `Al aprobar, el documento queda listo para tu firma (${tipoFirma}). Con «Aprobar y firmar» la firma se abre de inmediato.`
        : 'Al aprobar, el documento queda vigente.'} Si pides cambios o lo rechazas, el autor recibe tu comentario. Si debe firmarlo otra persona o con otro tipo de firma, usa «Solicitar cambio de flujo».</small>
    </div>
  </Modal>
}

/**
 * Solicitar un cambio de flujo (CU-07, S-155). Lo pide el autor o quien revisa el
 * documento; lo acepta o rechaza la persona a quien se deriva.
 */
export function ModalSolicitudFlujo({ doc, desdeRevision = false, onClose, onListo }: { doc: DocumentoDetalle; desdeRevision?: boolean; onClose: () => void; onListo: () => void }) {
  const { usuario } = useApp()
  const actual = doc.version_actual.flujo
  const [requiere, setRequiere] = useState(actual.requiere_aprobacion)
  const [tipo, setTipo] = useState<TipoFirma>(desdeRevision && actual.tipo_firma === 'SIN_FIRMA' ? 'FES' : actual.tipo_firma)
  const [aprobador, setAprobador] = useState(actual.aprobador ? String(actual.aprobador.id) : '')
  // Desde la revisión, derivar a otra persona: el firmante actual (uno mismo) no se propone.
  const [firmante, setFirmante] = useState(!desdeRevision && actual.firmante ? String(actual.firmante.id) : '')
  const [motivo, setMotivo] = useState('')
  const aprobadores = useCarga(async () => APROBACION_VISIBLE ? api<UsuarioResumen[]>('/aprobadores-disponibles/') : [], [])
  const { ocupado, error, ejecutar } = useAccion()
  const tipos: TipoFirma[] = desdeRevision ? ['FES', 'FEA'] : ['SIN_FIRMA', 'FES', 'FEA']
  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    const ok = await ejecutar(() => api(`/documentos/${doc.id}/solicitudes-cambio-flujo/`, { json: {
      // Con firma revisa el propio firmante (S-148): la aprobación de la regla solo se envía si está a la vista.
      requiere_aprobacion: APROBACION_VISIBLE && requiere, tipo_firma: tipo, motivo,
      aprobador: APROBACION_VISIBLE && requiere && aprobador ? Number(aprobador) : null, firmante: tipo === 'FES' && firmante ? Number(firmante) : null,
    } }))
    if (ok) onListo()
  }
  const decide = tipo === 'FEA' ? 'el Firmante FEA' : tipo === 'FES' ? 'la persona que elijas como firmante' : 'quien revisa el documento ahora'
  return <Modal titulo={desdeRevision ? 'Derivar con cambio de flujo' : 'Solicitar cambio de flujo'} subtitulo={`Flujo actual: ${doc.resumen_flujo}`} onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" form="form-solicitud" icon="refresh" disabled={ocupado || !motivo.trim() || (tipo === 'FES' && !firmante && (desdeRevision || actual.tipo_firma !== 'FES'))}>Enviar solicitud</Button></>}>
    <form id="form-solicitud" onSubmit={enviar} className="sdd-form">
      <Alerta>{error}</Alerta>
      {APROBACION_VISIBLE && <label className="sdd-check"><input type="checkbox" checked={requiere} onChange={e => setRequiere(e.target.checked)}/>Requiere aprobación</label>}
      {APROBACION_VISIBLE && requiere && <label className="sdd-campo"><span>Aprobador</span><select value={aprobador} onChange={e => setAprobador(e.target.value)} required><option value="">Elige un aprobador</option>{aprobadores.datos?.filter(a => a.id !== usuario.id).map(a => <option key={a.id} value={a.id}>{a.nombre_completo}</option>)}</select></label>}
      <label className="sdd-campo"><span>Tipo de firma</span><select value={tipo} onChange={e => setTipo(e.target.value as TipoFirma)}>{tipos.map(t => <option key={t} value={t}>{TIPOS_FIRMA[t]}</option>)}</select></label>
      {tipo === 'FES' && <label className="sdd-campo"><span>{desdeRevision ? 'Derivar a (firmante)' : 'Firmante'}</span><SelectorFirmante valor={firmante} onChange={setFirmante} excluir={usuario.id}/></label>}
      {tipo === 'FEA' && <small className="sdd-ayuda">La firma avanzada la hace siempre el Firmante FEA designado.</small>}
      <label className="sdd-campo"><span>Motivo *</span><textarea value={motivo} onChange={e => setMotivo(e.target.value)} required placeholder={desdeRevision ? 'Ej.: este documento debe firmarlo la jefatura del área' : 'Explica por qué este documento necesita otro flujo'}/></label>
      <Alerta tipo="info">La acepta o rechaza {decide}. Si la acepta, el documento pasa a su bandeja para revisarlo y firmarlo.{desdeRevision ? ' Mientras tanto sigue en tu bandeja, pero no podrás aprobarlo ni firmarlo.' : ''} El autor lo ve en «Seguimiento».</Alerta>
    </form>
  </Modal>
}
