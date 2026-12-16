'use client'

import { ReactNode, useCallback, useEffect, useRef, useState } from 'react'
import { mensajeDe } from './lib/api'
import { ESTADOS, iniciales, tono } from './lib/textos'
import type { Estado } from './lib/tipos'

export type IconName =
  | 'home' | 'file' | 'check' | 'users' | 'share' | 'star' | 'trash' | 'search' | 'bell' | 'plus' | 'folder' | 'upload'
  | 'chevron' | 'more' | 'filter' | 'sort' | 'grid' | 'list' | 'download' | 'clock' | 'shield' | 'tag' | 'calendar'
  | 'message' | 'close' | 'menu' | 'settings' | 'arrow' | 'lock' | 'warning' | 'refresh' | 'logout' | 'eye' | 'key' | 'edit' | 'sun' | 'moon' | 'mail'

const iconPaths: Record<IconName, ReactNode> = {
  home: <><path d="m3 10 9-7 9 7"/><path d="M5 9v11h14V9"/><path d="M9 20v-6h6v6"/></>,
  file: <><path d="M6 2h8l4 4v16H6z"/><path d="M14 2v5h5"/></>,
  check: <><path d="M20 11a8 8 0 1 1-4-6.5"/><path d="m9 11 2 2 7-7"/></>,
  users: <><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/></>,
  share: <><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 10.5 6.8-4M8.6 13.5l6.8 4"/></>,
  star: <path d="m12 2.5 3 6 6.5.9-4.7 4.6 1.1 6.5-5.9-3.1-5.9 3.1 1.1-6.5-4.7-4.6L9 8.5z"/>,
  trash: <><path d="M3 6h18M8 6V3h8v3M19 6l-1 16H6L5 6M10 11v6M14 11v6"/></>,
  search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
  bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/></>,
  plus: <path d="M12 5v14M5 12h14"/>,
  folder: <path d="M3 6h7l2 2h9v11H3z"/>,
  upload: <><path d="M12 16V4m0 0L7 9m5-5 5 5"/><path d="M4 15v5h16v-5"/></>,
  chevron: <path d="m9 18 6-6-6-6"/>,
  more: <><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></>,
  filter: <path d="M3 5h18l-7 8v6l-4 2v-8z"/>,
  sort: <><path d="M3 6h14M3 12h10M3 18h6"/><path d="m18 15 3 3 3-3M21 18V8"/></>,
  grid: <><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></>,
  list: <><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3" cy="6" r="1"/><circle cx="3" cy="12" r="1"/><circle cx="3" cy="18" r="1"/></>,
  download: <><path d="M12 3v12m0 0 5-5m-5 5-5-5"/><path d="M4 20h16"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  shield: <><path d="M12 2 4 5v6c0 5 3.4 9.2 8 11 4.6-1.8 8-6 8-11V5z"/><path d="m9 12 2 2 4-4"/></>,
  tag: <><path d="M20 13 13 20 4 11V4h7z"/><circle cx="8.5" cy="8.5" r="1"/></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4M17 3v4M3 10h18"/></>,
  message: <path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  menu: <path d="M4 6h16M4 12h16M4 18h16"/>,
  settings: <><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 0 0 9 4.6 1.7 1.7 0 0 0 10 3v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z"/></>,
  arrow: <path d="m19 12-6-6m6 6-6 6M5 12h14"/>,
  lock: <><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></>,
  warning: <><path d="M12 3 2 21h20z"/><path d="M12 9v5M12 18h.01"/></>,
  refresh: <><path d="M20 7h-6V1"/><path d="M20 7a9 9 0 1 0 1 8"/></>,
  logout: <><path d="M9 21H5V3h4"/><path d="m16 17 5-5-5-5M21 12H9"/></>,
  eye: <><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></>,
  key: <><circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.3-9.3M17 6l3 3M15 8l2 2"/></>,
  edit: <><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13 7 4 4"/></>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></>,
  moon: <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></>,
}

export function Icon({ name, size = 18, className = '' }: { name: IconName; size?: number; className?: string }) {
  return <svg aria-hidden="true" className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{iconPaths[name]}</svg>
}

export function FileMark({ type, color = 'blue', large = false }: { type: string; color?: string; large?: boolean }) {
  return <div className={`file-mark ${color} ${large ? 'large' : ''}`}><Icon name="file" size={large ? 28 : 20}/><span>{type.toUpperCase()}</span></div>
}

/** Acepta el código del estado (POR_FIRMAR) o su etiqueta (Por firmar). */
export function Status({ children }: { children: string }) {
  const texto = ESTADOS[children as Estado] ?? children
  const cls = texto === 'Firmado' ? 'signed' : texto === 'Por firmar' ? 'to-sign' : texto === 'Aprobado' || texto === 'Vigente' || texto === 'Aceptada' || texto === 'Activo' ? 'approved' : texto === 'En revisión' || texto === 'Pendiente' || texto === 'Por vencer' ? 'review' : texto === 'Cambios solicitados' ? 'changes' : texto === 'Rechazado' || texto === 'Rechazada' ? 'rejected' : texto === 'Vencido' ? 'expired' : 'draft'
  return <span className={`status ${cls}`}>{texto === 'Firmado' ? <Icon name="lock" size={10}/> : <i />}{texto}</span>
}

export function Avatar({ nombre, id }: { nombre?: string | null; id?: number | null }) {
  return <span className={`avatar ${tono(id)}`}>{iniciales(nombre)}</span>
}

export function Button({ children, variant = 'primary', icon, onClick, type = 'button', disabled = false, title, form, className }: { children: ReactNode; variant?: 'primary' | 'secondary' | 'ghost' | 'danger'; icon?: IconName; onClick?: () => void; type?: 'button' | 'submit'; disabled?: boolean; title?: string; form?: string; className?: string }) {
  return <button className={`button ${variant}${className ? ` ${className}` : ''}`} onClick={onClick} type={type} disabled={disabled} title={title} form={form}>{icon && <Icon name={icon} size={17}/>}<span>{children}</span></button>
}

export function PageTitle({ eyebrow, title, description, action, onVolver }: { eyebrow?: string; title: string; description?: string; action?: ReactNode; onVolver?: () => void }) {
  return <div className="page-title">{onVolver && <button type="button" className="sdd-volver" onClick={onVolver}><Icon name="arrow" size={16}/>Volver a documentos</button>}{eyebrow && <div className="eyebrow">{eyebrow}</div>}<div className="title-row"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>{action}</div></div>
}

export function PanelHead({ title, action }: { title: string; action?: ReactNode }) {
  return <div className="panel-head"><h3>{title}</h3>{action}</div>
}

export function Info({ label, value, warning }: { label: string; value: ReactNode; warning?: boolean }) {
  return <div className="info-row"><span>{label}</span><div className={warning ? 'warning-text' : ''}>{value}{warning && <Icon name="warning" size={14}/>}</div></div>
}

export function EmptyState({ icon, title, text, action, onAction }: { icon: IconName; title: string; text: string; action?: string; onAction?: () => void }) {
  return <div className="empty-state"><span><Icon name={icon} size={28}/></span><h2>{title}</h2><p>{text}</p>{action && <Button variant="secondary" onClick={onAction}>{action}</Button>}</div>
}

export function Cargando({ texto = 'Cargando...' }: { texto?: string }) {
  return <div className="sdd-cargando" role="status"><Icon name="refresh" size={20}/><span>{texto}</span></div>
}

export function Alerta({ tipo = 'error', children, onClose }: { tipo?: 'error' | 'ok' | 'info' | 'aviso'; children: ReactNode; onClose?: () => void }) {
  if (!children) return null
  const icono: IconName = tipo === 'ok' ? 'check' : tipo === 'info' ? 'shield' : 'warning'
  return <div className={`sdd-alerta ${tipo}`} role={tipo === 'error' ? 'alert' : 'status'}><Icon name={icono} size={16}/><div>{children}</div>{onClose && <button type="button" onClick={onClose} aria-label="Cerrar"><Icon name="close" size={14}/></button>}</div>
}

export function Modal({ titulo, subtitulo, eyebrow, onClose, children, footer, ancho }: { titulo: string; subtitulo?: string; eyebrow?: string; onClose: () => void; children: ReactNode; footer?: ReactNode; ancho?: number }) {
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  }, [onClose])
  return <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
    <div className="modal sdd-modal" style={ancho ? { width: `min(${ancho}px, 94vw)` } : undefined} role="dialog" aria-modal="true" aria-label={titulo}>
      <div className="modal-head"><div>{eyebrow && <span className="modal-eyebrow">{eyebrow}</span>}<h2>{titulo}</h2>{subtitulo && <p>{subtitulo}</p>}</div><button type="button" onClick={onClose} aria-label="Cerrar"><Icon name="close"/></button></div>
      <div className="sdd-modal-body">{children}</div>
      {footer && <div className="modal-footer">{footer}</div>}
    </div>
  </div>
}

export function Paginacion({ pagina, total, porPagina, onCambio, etiqueta = 'documentos' }: { pagina: number; total: number; porPagina: number; onCambio: (p: number) => void; etiqueta?: string }) {
  const paginas = Math.max(1, Math.ceil(total / porPagina))
  if (total === 0) return null
  const desde = (pagina - 1) * porPagina + 1
  const hasta = Math.min(total, pagina * porPagina)
  const visibles = Array.from({ length: paginas }, (_, i) => i + 1).filter(p => p === 1 || p === paginas || Math.abs(p - pagina) <= 1)
  return <div className="pagination"><span>Mostrando {desde}–{hasta} de {total} {etiqueta}</span><div>
    <button disabled={pagina <= 1} onClick={() => onCambio(pagina - 1)}>Anterior</button>
    {visibles.map(p => <button key={p} className={p === pagina ? 'active' : ''} onClick={() => onCambio(p)}>{p}</button>)}
    <button disabled={pagina >= paginas} onClick={() => onCambio(pagina + 1)}>Siguiente</button>
  </div></div>
}

/** Carga datos de la API y expone {datos, error, cargando, recargar}. */
export function useCarga<T>(cargar: () => Promise<T>, deps: unknown[]) {
  const [datos, setDatos] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [cargando, setCargando] = useState(true)
  const vigente = useRef(0)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const recargar = useCallback(async () => {
    const turno = ++vigente.current
    setCargando(true)
    setError('')
    try {
      const resultado = await cargar()
      if (turno === vigente.current) setDatos(resultado)
    } catch (e) {
      if (turno === vigente.current) setError(mensajeDe(e))
    } finally {
      if (turno === vigente.current) setCargando(false)
    }
  }, deps)
  useEffect(() => { recargar() }, [recargar])
  return { datos, error, cargando, recargar, setDatos }
}

/** Ejecuta una acción mostrando su error; devuelve true si terminó bien. */
export function useAccion() {
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState('')
  const ejecutar = useCallback(async (fn: () => Promise<unknown>) => {
    setOcupado(true)
    setError('')
    try {
      await fn()
      return true
    } catch (e) {
      setError(mensajeDe(e))
      return false
    } finally {
      setOcupado(false)
    }
  }, [])
  return { ocupado, error, setError, ejecutar }
}

/** Cierra un desplegable al hacer clic fuera o con Escape. */
export function useDesplegable() {
  const [abierto, setAbierto] = useState(false)
  const caja = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!abierto) return
    const fuera = (e: MouseEvent) => { if (caja.current && !caja.current.contains(e.target as Node)) setAbierto(false) }
    const tecla = (e: KeyboardEvent) => { if (e.key === 'Escape') setAbierto(false) }
    document.addEventListener('mousedown', fuera)
    document.addEventListener('keydown', tecla)
    return () => { document.removeEventListener('mousedown', fuera); document.removeEventListener('keydown', tecla) }
  }, [abierto])
  return { abierto, setAbierto, caja }
}
