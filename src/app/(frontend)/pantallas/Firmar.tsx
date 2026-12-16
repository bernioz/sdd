'use client'

import { FormEvent, PointerEvent as EventoPuntero, useEffect, useRef, useState } from 'react'
import { api, blob, mensajeDe, urlApi } from '../lib/api'
import { fechaHora, TIPOS_FIRMA } from '../lib/textos'
import type { Firma, InicioFirma, TipoFirma, Verificacion, VistaTimbre, ZonaTimbre } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Avatar, Button, FileMark, Icon, Modal } from '../ui'

function useCuentaRegresiva(hasta?: string) {
  const [ahora, setAhora] = useState(() => Date.now())
  useEffect(() => { const t = setInterval(() => setAhora(Date.now()), 1000); return () => clearInterval(t) }, [])
  if (!hasta) return ''
  const resto = Math.max(0, Math.floor((new Date(hasta).getTime() - ahora) / 1000))
  return `${String(Math.floor(resto / 60)).padStart(2, '0')}:${String(resto % 60).padStart(2, '0')}`
}

const limitar = (v: number, min: number, max: number) => Math.min(max, Math.max(min, v))

/**
 * Vista previa del documento con el timbre en su posición por defecto; el firmante lo puede
 * arrastrar (o hacer clic donde lo quiere) y cambiar de página. Informa la zona elegida,
 * o null si se deja la posición por defecto (S-147).
 */
function UbicarTimbre({ documentoId, onCambio }: { documentoId: number; onCambio: (z: ZonaTimbre | null) => void }) {
  const { usuario } = useApp()
  const [vista, setVista] = useState<VistaTimbre | null>(null)
  const [zona, setZona] = useState<ZonaTimbre | null>(null)
  const [imagenes, setImagenes] = useState<Record<number, string>>({})
  const [error, setError] = useState('')
  const [anchoPx, setAnchoPx] = useState(0)
  const hoja = useRef<HTMLDivElement>(null)
  const arrastre = useRef<{ dx: number; dy: number } | null>(null)

  useEffect(() => {
    api<VistaTimbre>(`/documentos/${documentoId}/firma/timbre/`).then(v => { setVista(v); setZona(v.zona) }).catch(e => setError(mensajeDe(e)))
  }, [documentoId])
  // Imagen de la página visible (se pide una sola vez por página).
  const pagina = zona?.pagina
  useEffect(() => {
    if (pagina === undefined || imagenes[pagina]) return
    blob(`/documentos/${documentoId}/firma/timbre/paginas/${pagina}/`)
      .then(b => setImagenes(m => ({ ...m, [pagina]: URL.createObjectURL(b) })))
      .catch(e => setError(mensajeDe(e)))
  }, [documentoId, pagina, imagenes])
  useEffect(() => () => Object.values(imagenes).forEach(u => URL.revokeObjectURL(u)), []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!hoja.current) return
    const obs = new ResizeObserver(([e]) => setAnchoPx(e.contentRect.width))
    obs.observe(hoja.current)
    return () => obs.disconnect()
  }, [vista])

  if (error) return <Alerta>{`No se pudo cargar la vista previa del timbre: ${error}`}</Alerta>
  if (!vista || !zona) return <div className="sdd-timbre-cargando">Cargando la vista previa…</div>

  const { ancho: W, alto: H } = vista.paginas[zona.pagina]
  const escala = anchoPx / W // píxeles por punto
  const mover = (z: ZonaTimbre) => {
    const p = vista.paginas[z.pagina]
    const nueva = { ...z, x: limitar(z.x, 0, p.ancho - z.ancho), y: limitar(z.y, Math.min(vista.y_minima ?? 0, p.alto - z.alto), p.alto - z.alto) }
    setZona(nueva)
    const d = vista.zona
    onCambio(nueva.pagina === d.pagina && Math.abs(nueva.x - d.x) < 0.5 && Math.abs(nueva.y - d.y) < 0.5 ? null : nueva)
  }
  // Coordenadas del puntero → puntos PDF (el PDF mide y desde abajo).
  const enPuntos = (e: EventoPuntero) => {
    const caja = hoja.current!.getBoundingClientRect()
    return { x: (e.clientX - caja.left) / escala, y: (caja.bottom - e.clientY) / escala }
  }
  const empezar = (e: EventoPuntero<HTMLDivElement>) => {
    e.preventDefault(); e.stopPropagation()
    const p = enPuntos(e)
    arrastre.current = { dx: p.x - zona.x, dy: p.y - zona.y }
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const arrastrar = (e: EventoPuntero) => {
    if (!arrastre.current) return
    const p = enPuntos(e)
    mover({ ...zona, x: p.x - arrastre.current.dx, y: p.y - arrastre.current.dy })
  }
  const soltar = () => { arrastre.current = null }
  const clicEnHoja = (e: EventoPuntero) => { const p = enPuntos(e); mover({ ...zona, x: p.x - zona.ancho / 2, y: p.y - zona.alto / 2 }) }
  const total = vista.paginas.length
  const movido = !(zona.pagina === vista.zona.pagina && Math.abs(zona.x - vista.zona.x) < 0.5 && Math.abs(zona.y - vista.zona.y) < 0.5)
  const pt = (n: number) => `${n * escala}px`

  return <div className="sdd-timbre">
    <div className="sdd-timbre-barra">
      <div><strong>Ubicación del timbre</strong><small>Arrástralo o haz clic donde quieras ponerlo.</small></div>
      {total > 1 && <div className="sdd-timbre-paginas">
        <button type="button" onClick={() => mover({ ...zona, pagina: zona.pagina - 1 })} disabled={zona.pagina === 0} aria-label="Página anterior"><Icon name="chevron" size={15}/></button>
        <span>Página {zona.pagina + 1} de {total}</span>
        <button type="button" onClick={() => mover({ ...zona, pagina: zona.pagina + 1 })} disabled={zona.pagina === total - 1} aria-label="Página siguiente"><Icon name="chevron" size={15}/></button>
      </div>}
      <Button variant="secondary" icon="refresh" className="sdd-timbre-reset" onClick={() => mover(vista.zona)} disabled={!movido} title={movido ? 'Devuelve el timbre a su posición por defecto' : 'El timbre ya está en su posición por defecto'}>Volver a la posición original</Button>
    </div>
    <div className="sdd-timbre-marco">
      <div ref={hoja} className="sdd-timbre-hoja" style={{ aspectRatio: `${W} / ${H}`, width: `min(100%, calc(56vh * ${W / H}))` }}
        onPointerDown={clicEnHoja} onPointerMove={arrastrar} onPointerUp={soltar}>
        {imagenes[zona.pagina] ? <img src={imagenes[zona.pagina]} alt={`Página ${zona.pagina + 1}`} draggable={false}/> : <span className="sdd-timbre-cargando">Cargando página…</span>}
        {anchoPx > 0 && <div className="sdd-timbre-sello" role="slider" aria-label="Timbre de firma" aria-valuetext={`Página ${zona.pagina + 1}`}
          style={{ left: pt(zona.x), bottom: pt(zona.y + 2 * 72 / 25.4), width: pt(zona.ancho), height: pt(zona.alto - 2 * 72 / 25.4), fontSize: pt(7) }}
          onPointerDown={empezar} onPointerMove={arrastrar} onPointerUp={soltar}>
          <b>FIRMADO ELECTRÓNICAMENTE (FES)</b><strong>{usuario.nombre_completo}</strong>{usuario.cargo && <span>{usuario.cargo}</span>}<span>Fecha · código de verificación</span>
        </div>}
      </div>
    </div>
  </div>
}

/** Asistente de firma FES (CU-03): código por correo → confirmación explícita → firma. */
export function FirmaFES({ documentoId, titulo, onClose, onFirmado }: { documentoId: number; titulo: string; onClose: () => void; onFirmado: () => void }) {
  const { usuario, abrirDocumento } = useApp()
  const [paso, setPaso] = useState<'inicio' | 'codigo' | 'confirmar' | 'listo'>('inicio')
  const [inicio, setInicio] = useState<InicioFirma | null>(null)
  const [verificacion, setVerificacion] = useState<Verificacion | null>(null)
  const [firma, setFirma] = useState<Firma | null>(null)
  const [codigo, setCodigo] = useState('')
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [timbre, setTimbre] = useState<ZonaTimbre | null>(null)
  const resta = useCuentaRegresiva(paso === 'codigo' ? inicio?.expira : verificacion?.expira)

  const correr = async (fn: () => Promise<void>) => {
    setOcupado(true); setError('')
    try { await fn() } catch (e) { setError(mensajeDe(e)) } finally { setOcupado(false) }
  }
  const enviarCodigo = () => correr(async () => {
    setInicio(await api<InicioFirma>(`/documentos/${documentoId}/firma/iniciar/`, { method: 'POST' }))
    setCodigo('')
    setPaso('codigo')
  })
  const verificar = (e: FormEvent) => { e.preventDefault(); correr(async () => {
    setVerificacion(await api<Verificacion>(`/firmas/solicitudes/${inicio!.solicitud_id}/verificar/`, { json: { codigo } }))
    setPaso('confirmar')
  }) }
  const confirmar = () => correr(async () => {
    setFirma(await api<Firma>(`/firmas/solicitudes/${inicio!.solicitud_id}/confirmar/`, { json: { token_confirmacion: verificacion!.token_confirmacion, confirmo: true, timbre: timbre && { pagina: timbre.pagina, x: timbre.x, y: timbre.y } } }))
    setPaso('listo')
    onFirmado()
  })
  const cancelar = async () => {
    if (inicio && paso !== 'listo') await api(`/firmas/solicitudes/${inicio.solicitud_id}/cancelar/`, { method: 'POST' }).catch(() => undefined)
    onClose()
  }

  const cabecera = <div className="sign-doc-summary"><FileMark type="PDF" color="red" large/><div><strong>{titulo}</strong><span>{inicio ? `Versión ${inicio.resumen.version} · ${inicio.resumen.nombre_archivo}` : 'Documento por firmar'}</span><small>{TIPOS_FIRMA.FES}</small></div></div>

  if (paso === 'listo' && firma) return <Modal titulo={firma.es_firma_previa ? 'Tu firma quedó registrada' : 'Documento firmado correctamente'} onClose={onClose} footer={<>
    <a className="button secondary" href={urlApi(`/firmas/${firma.id}/comprobante/`)}><Icon name="download" size={17}/><span>Descargar comprobante</span></a>
    <a className="button secondary" href={urlApi(`/documentos/${documentoId}/descargar/`)}><Icon name="download" size={17}/><span>{firma.es_firma_previa ? 'PDF con las firmas' : 'PDF firmado'}</span></a>
    {/* Desde «Por firmar» el documento ya no está en la lista: se abre su detalle. */}
    <Button onClick={() => { onClose(); abrirDocumento(documentoId) }}>Ver documento</Button></>}>
    <div className="sdd-resultado ok"><span><Icon name="check" size={28}/></span><p>{firma.es_firma_previa
      ? 'Tu firma quedó registrada. Cuando firmen todos los firmantes previos, el documento llega al firmante final para su revisión y firma.'
      : 'La firma quedó registrada y el documento está bloqueado.'}</p></div>
    <div className="signature-receipt"><div><small>Firmante</small><strong>{firma.firmante.nombre_completo}</strong></div><div><small>Tipo</small><strong>{TIPOS_FIRMA.FES}</strong></div><div><small>Fecha y hora</small><strong>{fechaHora(firma.fecha)}</strong></div><div><small>Código de verificación</small><strong>{firma.codigo_verificacion}</strong></div></div>
  </Modal>

  if (paso === 'confirmar' && verificacion) return <Modal titulo={verificacion.pregunta} onClose={cancelar} footer={<><Button variant="secondary" onClick={cancelar} disabled={ocupado}>Cancelar</Button><Button icon="shield" onClick={confirmar} disabled={ocupado}>{ocupado ? 'Firmando...' : 'Sí, firmar'}</Button></>}>
    <Alerta onClose={() => setError('')}>{error}</Alerta>
    <div className="sdd-resultado aviso"><span><Icon name="warning" size={26}/></span><p>La firma quedará registrada con la fecha, la hora, tu IP y tu usuario. El documento se bloqueará y no podrá editarse. La confirmación vence en <strong>{resta}</strong>.</p></div>
    {cabecera}
  </Modal>

  if (paso === 'codigo' && inicio) return <Modal eyebrow="FIRMA ELECTRÓNICA" titulo="Verifica tu identidad" subtitulo={`Enviamos un código de 6 dígitos a ${inicio.correo}.`} onClose={cancelar} footer={<><Button variant="ghost" onClick={cancelar}>Cancelar</Button><Button type="submit" form="form-codigo" icon="arrow" disabled={ocupado || codigo.length !== 6}>Continuar</Button></>}>
    <form id="form-codigo" onSubmit={verificar} className="sdd-form">
      <Alerta onClose={() => setError('')}>{error}</Alerta>
      {cabecera}
      <label className="sdd-campo"><span>Código de verificación</span><input className="sdd-codigo" autoFocus inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={codigo} onChange={e => setCodigo(e.target.value.replace(/\D/g, ''))} placeholder="••••••"/></label>
      <div className="code-help"><span>El código caduca en <strong>{resta}</strong> · {inicio.intentos_permitidos} intentos</span><button type="button" onClick={enviarCodigo} disabled={ocupado}>Reenviar código</button></div>
      <small className="sdd-ayuda"><Icon name="message" size={12}/> En desarrollo, el correo queda como archivo en <code>backend/correos_dev/</code>.</small>
    </form>
  </Modal>

  return <Modal ancho={780} eyebrow="FIRMA ELECTRÓNICA" titulo="Firmar documento" subtitulo="Verifica los datos y la ubicación del timbre antes de continuar." onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button icon="arrow" onClick={enviarCodigo} disabled={ocupado}>{ocupado ? 'Enviando...' : 'Enviar código a mi correo'}</Button></>}>
    <Alerta onClose={() => setError('')}>{error}</Alerta>
    {cabecera}
    <label className="readonly-field"><span>Tipo de firma</span><div><Icon name="shield" size={16}/><strong>{TIPOS_FIRMA.FES}</strong></div><small>Registra tu identidad, la fecha, la hora y tu dirección IP. Se te pedirá un código enviado a tu correo.</small></label>
    <UbicarTimbre documentoId={documentoId} onCambio={setTimbre}/>
    <div className="signer-identity"><span>Firmante</span><div><Avatar nombre={usuario.nombre_completo} id={usuario.id}/><div><strong>{usuario.nombre_completo}</strong><small>{usuario.email} · Firmante autorizado</small></div><Icon name="check" size={16}/></div></div>
  </Modal>
}

/**
 * «Firmar con FEA» manual (S-152): el Firmante FEA descarga el PDF, lo firma fuera
 * del sistema con su certificado y sube el PDF firmado. El sistema exige que traiga
 * una firma digital; el certificado registrado solo genera un aviso.
 */
type InicioFEA = { metodo: 'firmagob' | 'manual'; aviso_certificado: string | null; requiere_otp: boolean; ambiente_pruebas: boolean; falta_rut: boolean; muy_grande_firmagob: boolean }

export function FirmaFEA({ documentoId, titulo, onClose, onFirmado }: { documentoId: number; titulo: string; onClose: () => void; onFirmado?: () => void }) {
  const { abrirDocumento } = useApp()
  const [inicio, setInicio] = useState<InicioFEA | null>(null)
  // S-161: con FirmaGob se firma aquí mismo; la subida manual queda como respaldo.
  const [manual, setManual] = useState(false)
  const [otp, setOtp] = useState('')
  const [errorInicio, setErrorInicio] = useState('')
  const [descargado, setDescargado] = useState(false)
  const [archivo, setArchivo] = useState<File | null>(null)
  const [confirmo, setConfirmo] = useState(false)
  const [firma, setFirma] = useState<Firma | null>(null)
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)

  useEffect(() => {
    api<InicioFEA>(`/documentos/${documentoId}/firma-fea/iniciar/`, { method: 'POST' })
      .then(setInicio).catch(e => setErrorInicio(mensajeDe(e)))
  }, [documentoId])

  const subir = async () => {
    if (!archivo) return
    setOcupado(true); setError('')
    try {
      const form = new FormData()
      form.append('archivo', archivo)
      setFirma(await api<Firma>(`/documentos/${documentoId}/firma-fea/subir/`, { method: 'POST', form }))
      onFirmado?.()
    } catch (e) { setError(mensajeDe(e)) } finally { setOcupado(false) }
  }

  const firmarFirmaGob = async () => {
    setOcupado(true); setError('')
    try {
      setFirma(await api<Firma>(`/documentos/${documentoId}/firma-fea/firmagob/`, { method: 'POST', json: { otp: otp.trim() } }))
      onFirmado?.()
    } catch (e) { setError(mensajeDe(e)); setOtp('') } finally { setOcupado(false) }
  }

  if (firma) return <Modal titulo="Documento firmado con FEA" onClose={onClose} footer={<>
    <a className="button secondary" href={urlApi(`/firmas/${firma.id}/comprobante/`)}><Icon name="download" size={17}/><span>Descargar comprobante</span></a>
    <Button onClick={() => { onClose(); abrirDocumento(documentoId) }}>Ver documento</Button></>}>
    <div className="sdd-resultado ok"><span><Icon name="check" size={28}/></span><p>{firma.metodo === 'FIRMAGOB' ? 'FirmaGob firmó el documento con tu certificado. Quedó Firmado y bloqueado; «Descargar» entrega el PDF firmado.' : 'Se guardó el PDF firmado y el documento quedó Firmado y bloqueado. Desde ahora, «Descargar» entrega el PDF que subiste.'}</p></div>
    <div className="signature-receipt"><div><small>Firmante</small><strong>{firma.firmante.nombre_completo}</strong></div><div><small>Tipo</small><strong>{TIPOS_FIRMA.FEA}</strong></div><div><small>Fecha y hora</small><strong>{fechaHora(firma.fecha)}</strong></div><div><small>Código de registro</small><strong>{firma.codigo_verificacion}</strong></div></div>
  </Modal>

  if (errorInicio) return <Modal eyebrow="FIRMA ELECTRÓNICA AVANZADA" titulo="Firmar con FEA" onClose={onClose} footer={<Button onClick={onClose}>Entendido</Button>}>
    <div className="sdd-resultado aviso"><span><Icon name="warning" size={26}/></span><p>{errorInicio}</p></div>
  </Modal>

  const otpValido = !inicio?.requiere_otp || /^\d{6,8}$/.test(otp.trim())
  // S-163: si el PDF no cabe en FirmaGob (5 MB por solicitud), se va directo a la subida manual.
  const firmagobDisponible = inicio?.metodo === 'firmagob' && !inicio.muy_grande_firmagob
  if (firmagobDisponible && !manual) return <Modal ancho={600} eyebrow="FIRMA ELECTRÓNICA AVANZADA · FIRMAGOB" titulo="Firmar con FEA" subtitulo={titulo} onClose={onClose} footer={<>
    <Button variant="secondary" icon="upload" onClick={() => { setManual(true); setError('') }}>Subir PDF firmado</Button>
    <span className="sdd-espacio"/>
    <Button variant="ghost" onClick={onClose}>Cancelar</Button>
    <Button icon="shield" onClick={firmarFirmaGob} disabled={!otpValido || !confirmo || ocupado || inicio.falta_rut}>{ocupado ? 'Firmando en FirmaGob...' : 'Firmar con FirmaGob'}</Button></>}>
    <Alerta onClose={() => setError('')}>{error}</Alerta>
    {inicio.ambiente_pruebas && <Alerta tipo="aviso">Ambiente de PRUEBAS de FirmaGob: el documento quedará firmado en el sistema, pero esa firma no tiene validez legal.</Alerta>}
    {inicio.falta_rut && <Alerta>Tu perfil no tiene RUT registrado y FirmaGob lo necesita para firmar. Pide al administrador que lo agregue en Administración › Usuarios.</Alerta>}
    {inicio.aviso_certificado && <Alerta tipo="aviso">{inicio.aviso_certificado} Puedes firmar igual; quedará anotado.</Alerta>}
    <div className="sdd-firmagob">
      <p>El documento se firmará con tu certificado de FirmaGob, la firma electrónica avanzada del Estado. Se envía el PDF tal como está pendiente (con las firmas previas) y tu firma visible queda en el espacio del firmante.</p>
      {inicio.requiere_otp
        ? <label className="sdd-campo"><span>Código OTP de tu app FirmaGob</span>
            <input className="sdd-otp" inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={otp} onChange={e => { setOtp(e.target.value.replace(/\D/g, '')); setError('') }} placeholder="000000" autoFocus/>
            <small className="sdd-ayuda">Abre la app con la que registraste tu firma y escribe el código que aparece. Cambia cada pocos segundos.</small></label>
        : <p className="sdd-ayuda">Firma desatendida: no se pide código OTP.</p>}
    </div>
    <label className="sdd-check"><input type="checkbox" checked={confirmo} onChange={e => setConfirmo(e.target.checked)}/>Confirmo que revisé el documento y quiero firmarlo con mi firma electrónica avanzada. Quedará Firmado y bloqueado.</label>
  </Modal>

  return <Modal ancho={640} eyebrow="FIRMA ELECTRÓNICA AVANZADA" titulo="Firmar con FEA" subtitulo={titulo} onClose={onClose} footer={<>
    {firmagobDisponible && <><Button variant="secondary" icon="shield" onClick={() => { setManual(false); setError('') }}>Volver a FirmaGob</Button><span className="sdd-espacio"/></>}
    <Button variant="ghost" onClick={onClose}>Cancelar</Button>
    <Button icon="shield" onClick={subir} disabled={!inicio || !archivo || !confirmo || ocupado}>{ocupado ? 'Subiendo...' : 'Subir PDF firmado'}</Button></>}>
    <Alerta onClose={() => setError('')}>{error}</Alerta>
    {inicio?.metodo === 'firmagob' && inicio.muy_grande_firmagob && <Alerta tipo="aviso">Este PDF es demasiado pesado para FirmaGob, que acepta hasta 5 MB por solicitud. Fírmalo con tu herramienta FEA y súbelo aquí.</Alerta>}
    {inicio?.aviso_certificado && <Alerta tipo="aviso">{inicio.aviso_certificado} Puedes firmar igual; quedará anotado.</Alerta>}
    <ol className="sdd-fea-pasos">
      <li className={descargado ? 'hecho' : ''}><strong>Descarga el documento</strong><span>Es la versión aprobada, tal como está pendiente de firma.</span>
        <a className="button secondary" href={urlApi(`/documentos/${documentoId}/descargar/`)} onClick={() => setDescargado(true)}><Icon name="download" size={17}/><span>Descargar PDF</span></a></li>
      <li><strong>Fírmalo con tu certificado FEA</strong><span>Usa tu herramienta de siempre (token, tarjeta o firma en la nube). No cambies el contenido: solo agrega tu firma digital.</span></li>
      <li className={archivo ? 'hecho' : ''}><strong>Sube el PDF firmado</strong><span>Debe traer la firma digital incrustada; si no, el sistema lo rechaza.</span>
        <label className="sdd-fea-archivo"><input type="file" accept="application/pdf,.pdf" onChange={e => { setArchivo(e.target.files?.[0] ?? null); setError('') }}/>
          <Icon name="upload" size={17}/><span>{archivo ? archivo.name : 'Elegir PDF firmado'}</span></label></li>
    </ol>
    <label className="sdd-check"><input type="checkbox" checked={confirmo} onChange={e => setConfirmo(e.target.checked)}/>Confirmo que este PDF es el documento firmado con mi certificado FEA. Al subirlo, el documento quedará Firmado y bloqueado.</label>
  </Modal>
}

export const etiquetaFirma = (t: TipoFirma) => TIPOS_FIRMA[t]
