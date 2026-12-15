'use client'

import { FormEvent, Fragment, ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Image from 'next/image'
import { alPerderSesion, api, mensajeDe } from './lib/api'
import { haceCuanto } from './lib/textos'
import type { Notificacion, Paginado, Panel, Sesion, Usuario } from './lib/tipos'
import { BANDEJAS, Contexto, esAdmin, esFirmante, useApp as useApp2, type ContextoApp, type Ruta, type Screen } from './contexto'
import { Avatar, Cargando, Icon, useDesplegable, type IconName } from './ui'
import { CambiarPassword, Login, MarcoAcceso } from './pantallas/Acceso'
import { Administracion, Directorio } from './pantallas/Administracion'
import { Borradores } from './pantallas/Borradores'
import { Auditoria } from './pantallas/Auditoria'
import { PorFirmarPantalla, Solicitudes } from './pantallas/Bandejas'
import { Seguimiento } from './pantallas/Seguimiento'
import { CreateFilePage } from './pantallas/CrearArchivo'
import { Detalle } from './pantallas/Detalle'
import { Documentos } from './pantallas/Documentos'
import { Inicio } from './pantallas/Inicio'
import { Subir } from './pantallas/Subir'

// ---------------------------------------------------------------- cabecera --
function Notificaciones() {
  const { abrirDocumento, panel, refrescarPanel } = useApp2()
  const [abierto, setAbierto] = useState(false)
  const [lista, setLista] = useState<Notificacion[] | null>(null)
  const [error, setError] = useState('')
  const caja = useRef<HTMLDivElement>(null)
  const noLeidas = panel?.notificaciones_no_leidas ?? 0

  const cargar = useCallback(async () => {
    setError('')
    try { setLista((await api<Paginado<Notificacion>>('/notificaciones/', { query: { por_pagina: 20 } })).results) } catch (e) { setError(mensajeDe(e)) }
  }, [])
  useEffect(() => { if (abierto) cargar() }, [abierto, cargar])
  useEffect(() => {
    if (!abierto) return
    const fuera = (e: MouseEvent) => { if (caja.current && !caja.current.contains(e.target as Node)) setAbierto(false) }
    document.addEventListener('mousedown', fuera)
    return () => document.removeEventListener('mousedown', fuera)
  }, [abierto])

  const abrir = async (n: Notificacion) => {
    try { if (!n.leida) await api(`/notificaciones/${n.id}/leer/`, { method: 'POST' }) } catch { /* no bloquea la navegación */ }
    setAbierto(false)
    refrescarPanel()
    if (n.documento) abrirDocumento(n.documento)
  }
  const leerTodas = async () => {
    try { await api('/notificaciones/leer-todas/', { method: 'POST' }); await cargar(); refrescarPanel() } catch (e) { setError(mensajeDe(e)) }
  }

  return <div className="sdd-notif" ref={caja}>
    <button className="icon-button notification" title="Notificaciones" aria-label={`Notificaciones${noLeidas ? `, ${noLeidas} sin leer` : ''}`} aria-expanded={abierto} onClick={() => setAbierto(!abierto)}><Icon name="bell"/>{noLeidas > 0 && <b className="sdd-contador">{noLeidas > 99 ? '99+' : noLeidas}</b>}</button>
    {abierto && <div className="sdd-notif-menu role-menu">
      <div className="sdd-notif-head"><strong>Notificaciones</strong>{noLeidas > 0 && <button className="sdd-enlace" onClick={leerTodas}>Marcar todas como leídas</button>}</div>
      {error && <p className="sdd-ayuda">{error}</p>}
      {!lista && !error && <Cargando/>}
      {lista?.length === 0 && <p className="sdd-vacio">No tienes notificaciones.</p>}
      <div className="sdd-notif-lista">{lista?.map(n => <button key={n.id} className={`sdd-notif-item ${n.leida ? '' : 'nueva'}`} onClick={() => abrir(n)}>
        <i/><span><strong>{n.asunto}</strong>{n.detalle.slice(0, 2).map((d, k) => <small key={k}>{d}</small>)}<em>{haceCuanto(n.fecha_creacion)}</em></span>
      </button>)}</div>
    </div>}
  </div>
}

type Tema = 'claro' | 'oscuro'

/** Alterna el tema. La preferencia se guarda en este navegador; sin preferencia se sigue al sistema (ver layout.tsx). */
function BotonTema() {
  const [tema, setTema] = useState<Tema>('claro')
  useEffect(() => { setTema(document.documentElement.dataset.tema === 'oscuro' ? 'oscuro' : 'claro') }, [])
  const cambiar = () => {
    const nuevo: Tema = tema === 'oscuro' ? 'claro' : 'oscuro'
    document.documentElement.dataset.tema = nuevo
    try { localStorage.setItem('sdd-tema', nuevo) } catch { /* modo privado: solo dura la sesión */ }
    setTema(nuevo)
  }
  const texto = tema === 'oscuro' ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'
  return <button className="topnav-icono" onClick={cambiar} title={texto} aria-label={texto}><Icon name={tema === 'oscuro' ? 'sun' : 'moon'} size={19}/></button>
}

function MenuUsuario({ onPassword }: { onPassword: () => void }) {
  const { usuario, cerrarSesion } = useApp2()
  const [abierto, setAbierto] = useState(false)
  const caja = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!abierto) return
    const fuera = (e: MouseEvent) => { if (caja.current && !caja.current.contains(e.target as Node)) setAbierto(false) }
    document.addEventListener('mousedown', fuera)
    return () => document.removeEventListener('mousedown', fuera)
  }, [abierto])
  const rol = usuario.rol_etiqueta
  const permisos = [usuario.area?.nombre].filter(Boolean) as string[]
  return <div className="profile-switcher" ref={caja}>
    <button className="topnav-avatar" onClick={() => setAbierto(!abierto)} aria-expanded={abierto} title={`${usuario.nombre_completo} · ${rol}`} aria-label="Mi cuenta"><Avatar nombre={usuario.nombre_completo} id={usuario.id}/></button>
    {abierto && <div className="role-menu topnav-cuenta">
      <div className="role-menu-head"><span>MI CUENTA</span><strong>{usuario.nombre_completo}</strong><small>{usuario.email}</small><p>{rol}{permisos.length ? ` · ${permisos.join(' · ')}` : ''}</p></div>
      <button onClick={() => { setAbierto(false); onPassword() }}><Icon name="key" size={16}/><span><span><strong>Cambiar contraseña</strong></span></span></button>
      <button onClick={() => { setAbierto(false); cerrarSesion() }}><Icon name="logout" size={16}/><span><span><strong>Cerrar sesión</strong></span></span></button>
    </div>}
  </div>
}

type Opcion = { etiqueta: string; icono: IconName; accion: () => void; contador?: number | null; activa?: boolean; separar?: boolean }

function MenuNav({ etiqueta, activa, contador, opciones }: { etiqueta: string; activa: boolean; contador?: number; opciones: Opcion[] }) {
  const { abierto, setAbierto, caja } = useDesplegable()
  return <div className="topnav-grupo" ref={caja}>
    <button className={`topnav-link ${activa ? 'on' : ''}`} aria-haspopup="menu" aria-expanded={abierto} onClick={() => setAbierto(!abierto)}>
      {etiqueta}{!!contador && <b className="topnav-badge">{contador > 99 ? '99+' : contador}</b>}<Icon name="chevron" size={13} className="topnav-chev"/>
    </button>
    {abierto && <div className="topnav-menu" role="menu">{opciones.map(o => <Fragment key={o.etiqueta}>
      {o.separar && <hr/>}
      <button role="menuitem" className={o.activa ? 'on' : ''} onClick={() => { setAbierto(false); o.accion() }}><Icon name={o.icono} size={16}/><span>{o.etiqueta}</span>{!!o.contador && <b className="topnav-badge">{o.contador}</b>}</button>
    </Fragment>)}</div>}
  </div>
}

function BotonNuevo() {
  const { ir } = useApp2()
  const { abierto, setAbierto, caja } = useDesplegable()
  return <div className="topnav-grupo" ref={caja}>
    <button className="topnav-nuevo" aria-haspopup="menu" aria-expanded={abierto} onClick={() => setAbierto(!abierto)}><Icon name="plus" size={17}/>Nuevo<Icon name="chevron" size={13} className="topnav-chev"/></button>
    {abierto && <div className="topnav-menu derecha" role="menu">
      <button role="menuitem" onClick={() => { setAbierto(false); ir('subir') }}><Icon name="upload" size={16}/><span>Subir documento<small>PDF, Word, Excel o imagen</small></span></button>
      <button role="menuitem" onClick={() => { setAbierto(false); ir('crear') }}><Icon name="file" size={16}/><span>Crear archivo<small>Oficio o memorándum institucional</small></span></button>
    </div>}
  </div>
}

function Buscador() {
  const { ir, ruta } = useApp2()
  const [abierto, setAbierto] = useState(false)
  const [texto, setTexto] = useState('')
  const entrada = useRef<HTMLInputElement>(null)
  useEffect(() => { if (abierto) entrada.current?.focus() }, [abierto])
  useEffect(() => { setTexto(''); setAbierto(false) }, [ruta])
  const buscar = (e: FormEvent) => { e.preventDefault(); ir('documentos', { texto: texto.trim() }); setAbierto(false) }
  if (!abierto) return <button className="topnav-icono" title="Buscar documentos" aria-label="Buscar documentos" onClick={() => setAbierto(true)}><Icon name="search" size={19}/></button>
  return <form className="topnav-buscar" onSubmit={buscar} role="search">
    <Icon name="search" size={17}/>
    <input ref={entrada} value={texto} onChange={e => setTexto(e.target.value)} onBlur={() => { if (!texto) setAbierto(false) }} onKeyDown={e => { if (e.key === 'Escape') setAbierto(false) }} placeholder="Buscar por título, etiqueta o archivo..." aria-label="Buscar documentos"/>
  </form>
}

const ADMIN_SECCIONES: [string, IconName][] = [['Usuarios', 'users'], ['Áreas', 'tag'], ['Permisos por carpeta', 'lock'], ['Reglas por categoría', 'tag'], ['Reglas por carpeta', 'folder'], ['Firmante FEA', 'shield'], ['Verificar firma', 'check']]

function BarraSuperior({ onPassword }: { onPassword: () => void }) {
  const { usuario, ruta, ir, panel } = useApp2()
  // Un documento abierto desde una bandeja de Pendientes marca esa bandeja en el menú.
  const s = ruta.screen === 'detalle' && ruta.desde ? ruta.desde : ruta.screen
  // S-148: el firmante asignado revisa (aprueba) y luego firma, todo en «Por revisar y firmar».
  const firmante = esFirmante(usuario)
  const porRevisarYFirmar = (panel?.por_aprobar ?? 0) + (panel?.por_firmar ?? 0)
  const pendientes: Opcion[] = [
    ...(firmante ? [{ etiqueta: 'Por revisar y firmar', icono: 'shield' as IconName, accion: () => ir('por-firmar'), contador: porRevisarYFirmar, activa: s === 'por-firmar' || s === 'aprobaciones' }] : []),
    // Los usuarios (perfil Usuario) no ven «Cambios de flujo»: siguen sus documentos en «Seguimiento» (S-149).
    ...(usuario.rol !== 'USUARIO' ? [{ etiqueta: 'Cambios de flujo', icono: 'refresh' as IconName, accion: () => ir('solicitudes'), activa: s === 'solicitudes' }] : []),
  ]
  const totalPendientes = firmante ? porRevisarYFirmar : 0
  const documentos: Opcion[] = [
    { etiqueta: 'Explorar y buscar', icono: 'folder', accion: () => ir('documentos'), activa: ['documentos', 'papelera', 'detalle'].includes(s) && ruta.seccion !== 'nueva-carpeta' },
    { etiqueta: 'Subir archivo', icono: 'upload', accion: () => ir('subir'), activa: s === 'subir', separar: true },
    { etiqueta: 'Crear archivo', icono: 'file', accion: () => ir('crear'), activa: s === 'crear' && !ruta.borradorId },
    { etiqueta: 'Mis borradores', icono: 'clock', accion: () => ir('borradores'), activa: s === 'borradores' || (s === 'crear' && !!ruta.borradorId) },
    { etiqueta: 'Seguimiento', icono: 'eye', accion: () => ir('seguimiento'), activa: s === 'seguimiento' },
    { etiqueta: 'Crear carpeta', icono: 'plus', accion: () => ir('documentos', { seccion: 'nueva-carpeta' }) },
  ]
  const admin: Opcion[] = [
    ...ADMIN_SECCIONES.map(([t, i]) => ({ etiqueta: t, icono: i, accion: () => ir('administracion', { seccion: t }), activa: s === 'administracion' && (ruta.seccion ?? 'Usuarios') === t })),
    { etiqueta: 'Registro de actividad', icono: 'clock', accion: () => ir('actividad'), activa: s === 'actividad', separar: true },
  ]
  return <header className="topnav">
    <div className="topnav-franja" aria-hidden="true"/>
    <div className="topnav-fila">
      <button className="topnav-marca" onClick={() => ir('inicio')} title="Ir al inicio" aria-label="Corporación Municipal de San Miguel — ir al inicio">
        <Image src="/escudo-san-miguel.png" alt="" width={242} height={393} priority/>
        <span><strong>San Miguel</strong><small>Gestión Documental</small></span>
      </button>
      <nav className="topnav-links" aria-label="Principal">
        <button className={`topnav-link ${s === 'inicio' ? 'on' : ''}`} onClick={() => ir('inicio')}>Inicio</button>
        <MenuNav etiqueta="Documentos" activa={['documentos', 'papelera', 'detalle', 'subir', 'crear', 'borradores', 'seguimiento'].includes(s)} opciones={documentos}/>
        {pendientes.length > 0 && <MenuNav etiqueta="Pendientes" activa={['aprobaciones', 'por-firmar', 'solicitudes'].includes(s)} contador={totalPendientes} opciones={pendientes}/>}
        {firmante && <button className={`topnav-link ${s === 'directorio' ? 'on' : ''}`} onClick={() => ir('directorio')}>Usuarios</button>}
        {esAdmin(usuario) && <MenuNav etiqueta="Administración" activa={s === 'administracion' || s === 'actividad'} opciones={admin}/>}
      </nav>
      <div className="topnav-der">
        <Buscador/>
        <BotonNuevo/>
        <BotonTema/>
        <Notificaciones/>
        <MenuUsuario onPassword={onPassword}/>
      </div>
    </div>
  </header>
}

// ---------------------------------------------------------------- contexto --
function Pantalla({ ruta }: { ruta: Ruta }) {
  const { usuario } = useApp2()
  switch (ruta.screen) {
    case 'inicio': return <Inicio/>
    // La búsqueda vive dentro de Documentos: una búsqueda nueva desde la barra superior reinicia la pantalla.
    case 'documentos': return <Documentos key={`explorar-${ruta.texto ?? ''}-${ruta.seccion ?? ''}`} modo="explorar"/>
    case 'papelera': return <Documentos key="papelera" modo="papelera"/>
    case 'subir': return <Subir/>
    case 'crear': return <CreateFilePage key={ruta.borradorId ?? 'nuevo'}/>
    case 'borradores': return <Borradores/>
    case 'detalle': return <Detalle key={ruta.documentoId}/>
    case 'aprobaciones': return <PorFirmarPantalla key="revisar"/>
    case 'por-firmar': return <PorFirmarPantalla key={ruta.seccion ?? 'por-firmar'}/>
    case 'seguimiento': return <Seguimiento/>
    case 'solicitudes': return usuario.rol === 'USUARIO' ? <Seguimiento/> : <Solicitudes/>
    case 'actividad': return <Auditoria/>
    case 'administracion': return <Administracion key={ruta.seccion ?? ''}/>
    case 'directorio': return <Directorio/>
    default: return <Inicio/>
  }
}

type Aviso = { id: number; texto: string; tipo: 'ok' | 'error' }

export default function App() {
  const [usuario, setUsuario] = useState<Usuario | null | undefined>(undefined)
  const [errorInicial, setErrorInicial] = useState('')
  const [ruta, setRuta] = useState<Ruta>({ screen: 'inicio' })
  const [panel, setPanel] = useState<Panel | null>(null)
  const [avisos, setAvisos] = useState<Aviso[]>([])
  const [cambiarPassword, setCambiarPassword] = useState(false)

  const cargarSesion = useCallback(async () => {
    setErrorInicial('')
    try {
      const s = await api<Sesion>('/auth/sesion/')
      // Con 2FA pendiente de verificar la sesión no sirve: se vuelve a iniciar sesión.
      setUsuario(s.autenticado && s.usuario && (s.mfa_verificado || !s.usuario.requiere_2fa) ? s.usuario : null)
    } catch (e) {
      setErrorInicial(mensajeDe(e))
    }
  }, [])
  useEffect(() => { cargarSesion() }, [cargarSesion])
  useEffect(() => { alPerderSesion(() => setUsuario(null)) }, [])

  const refrescarPanel = useCallback(async () => {
    try { setPanel(await api<Panel>('/panel/')) } catch { /* el panel es informativo */ }
  }, [])
  useEffect(() => {
    if (!usuario || usuario.debe_cambiar_password) return
    refrescarPanel()
    const t = window.setInterval(refrescarPanel, 60_000)
    return () => window.clearInterval(t)
  }, [usuario, refrescarPanel])

  const avisar = useCallback((texto: string, tipo: 'ok' | 'error' = 'ok') => {
    const id = Date.now() + Math.random()
    setAvisos(a => [...a, { id, texto, tipo }])
    window.setTimeout(() => setAvisos(a => a.filter(x => x.id !== id)), tipo === 'error' ? 7000 : 4000)
  }, [])

  const ir = useCallback((screen: Screen, extra: Omit<Ruta, 'screen'> = {}) => {
    setRuta({ screen, ...extra })
    window.scrollTo({ top: 0 })
  }, [])

  const cerrarSesion = useCallback(async () => {
    try { await api('/auth/logout/', { method: 'POST' }) } catch { /* se cierra igual en el cliente */ }
    setUsuario(null)
    setPanel(null)
    setRuta({ screen: 'inicio' })
  }, [])

  const contexto = useMemo<ContextoApp | null>(() => usuario ? {
    usuario, ruta, ir, avisar, panel, refrescarPanel, cerrarSesion,
    abrirDocumento: (id: number) => {
      const origen = ruta.screen === 'detalle' ? ruta.desde : ruta.screen
      ir('detalle', { documentoId: id, desde: origen && BANDEJAS[origen] ? origen : undefined })
    },
  } : null, [usuario, ruta, ir, avisar, panel, refrescarPanel, cerrarSesion])

  const toasts: ReactNode = <div className="sdd-toasts" aria-live="polite">{avisos.map(a => <div key={a.id} className={`sdd-toast ${a.tipo}`}><Icon name={a.tipo === 'ok' ? 'check' : 'warning'} size={16}/><span>{a.texto}</span></div>)}</div>

  if (usuario === undefined) return <MarcoAcceso titulo={errorInicial ? 'Sin conexión' : 'Cargando...'} subtitulo={errorInicial || 'Revisando tu sesión.'}>
    {errorInicial ? <button className="login-boton" onClick={cargarSesion}><Icon name="refresh" size={17}/>Reintentar</button> : <Cargando texto="Cargando sesión..."/>}
  </MarcoAcceso>
  if (!usuario || !contexto) return <Login onListo={u => { setUsuario(u); setRuta({ screen: 'inicio' }) }}/>
  if (usuario.debe_cambiar_password) return <CambiarPassword obligatorio onListo={u => setUsuario(u)} onCancelar={cerrarSesion}/>
  if (cambiarPassword) return <>{toasts}<CambiarPassword obligatorio={false} onListo={u => { setUsuario(u); setCambiarPassword(false); avisar('Contraseña actualizada.') }} onCancelar={() => setCambiarPassword(false)}/></>

  return <Contexto.Provider value={contexto}>
    <div className="app-shell sdd-horizontal">
      <BarraSuperior onPassword={() => setCambiarPassword(true)}/>
      <main className="app-main">
        <Pantalla ruta={ruta}/>
      </main>
    </div>
    {toasts}
  </Contexto.Provider>
}
