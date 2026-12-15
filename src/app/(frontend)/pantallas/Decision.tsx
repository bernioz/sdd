'use client'

import { useState } from 'react'
import { api } from '../lib/api'
import type { DocumentoDetalle, TipoFirma } from '../lib/tipos'
import { Alerta, Button, Modal, useAccion } from '../ui'

type Decision = 'aprobar' | 'rechazar' | 'solicitar_cambios'

/**
 * Aprobar, solicitar cambios o rechazar (S-148). Si quien decide es también el
 * firmante (siempre que el documento lleva firma), puede «Aprobar y firmar»:
 * se aprueba y `onListo` pide abrir la firma enseguida.
 */
export function ModalDecision({ documentoId, titulo, tipoFirma, onClose, onListo }: {
  documentoId: number; titulo: string; tipoFirma: TipoFirma | string
  onClose: () => void; onListo: (d: DocumentoDetalle, firmar: boolean) => void
}) {
  const [comentario, setComentario] = useState('')
  const { ocupado, error, setError, ejecutar } = useAccion()
  const conFirma = tipoFirma === 'FES' || tipoFirma === 'FEA'
  const decidir = async (decision: Decision, firmar = false) => {
    if (decision !== 'aprobar' && !comentario.trim()) return setError('Añade un comentario para explicar esta decisión.')
    let d: DocumentoDetalle | null = null
    if (await ejecutar(async () => { d = await api<DocumentoDetalle>(`/documentos/${documentoId}/decision/`, { json: { decision, comentario } }) })) onListo(d!, firmar)
  }
  return <Modal titulo="Revisar documento" subtitulo={titulo} onClose={onClose} ancho={620} footer={<>
    <Button variant="danger" onClick={() => decidir('rechazar')} disabled={ocupado}>Rechazar</Button>
    <Button variant="secondary" onClick={() => decidir('solicitar_cambios')} disabled={ocupado}>Solicitar cambios</Button>
    <Button variant={conFirma ? 'secondary' : 'primary'} icon="check" onClick={() => decidir('aprobar')} disabled={ocupado}>Aprobar</Button>
    {conFirma && <Button icon="shield" onClick={() => decidir('aprobar', true)} disabled={ocupado}>Aprobar y firmar</Button>}
  </>}>
    <div className="sdd-form"><Alerta>{error}</Alerta>
      <label className="sdd-campo"><span>Comentario para el autor (obligatorio para rechazar o solicitar cambios)</span><textarea value={comentario} onChange={e => { setComentario(e.target.value); setError('') }} placeholder="Explica tu decisión..."/></label>
      <small className="sdd-ayuda">{conFirma
        ? `Al aprobar, el documento queda listo para tu firma (${tipoFirma}). Con «Aprobar y firmar» la firma se abre de inmediato.`
        : 'Al aprobar, el documento queda vigente.'} Si pides cambios o lo rechazas, el autor recibe tu comentario.</small>
    </div>
  </Modal>
}
