'use client'

import { FormEvent, ReactNode, useEffect, useState } from 'react'
import Image from 'next/image'
import { api, mensajeDe } from '../lib/api'
import type { EstadoLogin, Usuario } from '../lib/tipos'
import { Icon } from '../ui'

type Paso = 'credenciales' | 'codigo'

/** Marco de las pantallas de acceso: marca institucional a la izquierda, formulario a la derecha. */
export function MarcoAcceso({ titulo, subtitulo, paso, children }: { titulo: string; subtitulo?: string; paso?: string; children: ReactNode }) {
  return <div className="login">
    <div className="login-fondo" aria-hidden="true"><i/><i/><i/></div>
    <main className="login-tarjeta">
      <section className="login-marca">
        <Image src="/logo-san-miguel.png" alt="Corporación Municipal de San Miguel — Comuna Familia" width={475} height={645} priority className="login-logo"/>
        <div className="login-sistema">
          <span className="login-cinta">Sistema de Gestión Documental</span>
          <p>Documentos, aprobaciones y firma electrónica en un solo lugar.</p>
        </div>
      </section>
      <section className="login-panel">
        <div className="login-cabeza">
          {paso && <span className="login-paso">{paso}</span>}
          <h1>{titulo}</h1>
          {subtitulo && <p>{subtitulo}</p>}
        </div>
        {children}
        <footer className="login-pie"><Icon name="lock" size={13}/>Conexión segura · Uso exclusivo del personal autorizado</footer>
      </section>
    </main>
  </div>
}

function ErrorAcceso({ children, onClose }: { children: string; onClose: () => void }) {
  if (!children) return null
  return <div className="login-error" role="alert"><Icon name="warning" size={16}/><span>{children}</span><button type="button" onClick={onClose} aria-label="Cerrar"><Icon name="close" size={14}/></button></div>
}

function Enviar({ ocupado, children, textoOcupado, disabled }: { ocupado: boolean; children: ReactNode; textoOcupado: string; disabled?: boolean }) {
  return <button type="submit" className="login-boton" disabled={ocupado || disabled}>{ocupado ? <><Icon name="refresh" size={17} className="login-girando"/>{textoOcupado}</> : <>{children}<Icon name="arrow" size={17}/></>}</button>
}

function CampoCodigo({ valor, onChange }: { valor: string; onChange: (v: string) => void }) {
  return <label className="login-campo">
    <span>Código de 6 dígitos</span>
    <input className="login-codigo" autoFocus inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={valor} onChange={e => onChange(e.target.value.replace(/\D/g, ''))} placeholder="000000" aria-label="Código de 6 dígitos"/>
  </label>
}

/**
 * «¿Olvidaste tu contraseña?» (S-151): pide el correo, envía un código y con él
 * se fija una contraseña nueva. No inicia sesión: vuelve al login.
 */
function Recuperar({ emailInicial, onVolver, onListo }: { emailInicial: string; onVolver: () => void; onListo: (mensaje: string) => void }) {
  const [paso, setPaso] = useState<'correo' | 'codigo'>('correo')
  const [email, setEmail] = useState(emailInicial)
  const [codigo, setCodigo] = useState('')
  const [nueva, setNueva] = useState('')
  const [repetida, setRepetida] = useState('')
  const [ver, setVer] = useState(false)
  const [espera, setEspera] = useState(0)
  const [aviso, setAviso] = useState('')
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)

  useEffect(() => {
    if (espera <= 0) return
    const t = setTimeout(() => setEspera(espera - 1), 1000)
    return () => clearTimeout(t)
  }, [espera])

  const expirada = (err: unknown) => /expir|vuelve a pedir/i.test(mensajeDe(err))

  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    setError(''); setAviso('')
    if (paso === 'codigo' && nueva !== repetida) return setError('Las contraseñas nuevas no coinciden.')
    setOcupado(true)
    try {
      if (paso === 'correo') {
        const r = await api<{ mensaje: string }>('/auth/recuperar/solicitar/', { json: { email } })
        setAviso(r.mensaje); setCodigo(''); setEspera(30); setPaso('codigo')
      } else {
        const r = await api<{ mensaje: string }>('/auth/recuperar/confirmar/', { json: { codigo, nueva } })
        onListo(r.mensaje)
      }
    } catch (err) {
      setError(mensajeDe(err))
      if (paso === 'codigo' && expirada(err)) setPaso('correo')
    } finally {
      setOcupado(false)
    }
  }

  const reenviar = async () => {
    setError(''); setAviso('')
    try {
      await api('/auth/recuperar/reenviar/', { method: 'POST' })
      setCodigo(''); setEspera(30); setAviso('Te enviamos un código nuevo. El anterior ya no sirve.')
    } catch (err) {
      setError(mensajeDe(err))
      if (expirada(err)) setPaso('correo')
    }
  }

  if (paso === 'correo') return <MarcoAcceso paso="Restablecer contraseña" titulo="¿Olvidaste tu contraseña?" subtitulo="Escribe tu correo institucional y te enviaremos un código para crear una nueva.">
    <form onSubmit={enviar} className="login-form">
      <ErrorAcceso onClose={() => setError('')}>{error}</ErrorAcceso>
      <label className="login-campo">
        <span>Correo electrónico</span>
        <div className="login-input"><Icon name="message" size={17}/><input type="email" autoFocus autoComplete="username" value={email} onChange={e => setEmail(e.target.value)} placeholder="nombre@corporacion.cl" required/></div>
      </label>
      <Enviar ocupado={ocupado} textoOcupado="Enviando...">Enviar código</Enviar>
      <button type="button" className="login-secundario volver" onClick={onVolver}><Icon name="arrow" size={16}/>Volver a iniciar sesión</button>
    </form>
  </MarcoAcceso>

  return <MarcoAcceso paso="Restablecer contraseña" titulo="Crea tu nueva contraseña" subtitulo={`Ingresa el código que enviamos a ${email}. Vence en 10 minutos.`}>
    <form onSubmit={enviar} className="login-form">
      <ErrorAcceso onClose={() => setError('')}>{error}</ErrorAcceso>
      {aviso && <div className="login-aviso" role="status"><Icon name="check" size={16}/><span>{aviso}</span></div>}
      <CampoCodigo valor={codigo} onChange={setCodigo}/>
      <label className="login-campo"><span>Nueva contraseña</span><div className="login-input"><Icon name="key" size={17}/><input type={ver ? 'text' : 'password'} autoComplete="new-password" value={nueva} onChange={e => setNueva(e.target.value)} required/>
        <button type="button" className="login-ver" onClick={() => setVer(!ver)} aria-label={ver ? 'Ocultar contraseña' : 'Mostrar contraseña'} title={ver ? 'Ocultar contraseña' : 'Mostrar contraseña'}><Icon name="eye" size={17}/></button></div></label>
      <label className="login-campo"><span>Repite la nueva contraseña</span><div className="login-input"><Icon name="key" size={17}/><input type={ver ? 'text' : 'password'} autoComplete="new-password" value={repetida} onChange={e => setRepetida(e.target.value)} required/></div></label>
      <p className="login-ayuda">Mínimo 10 caracteres; no puede ser solo números ni parecerse a tus datos. Al cambiarla se cerrarán tus sesiones abiertas.</p>
      <Enviar ocupado={ocupado} textoOcupado="Guardando..." disabled={codigo.length !== 6}>Guardar contraseña</Enviar>
      <div className="login-acciones">
        <button type="button" className="login-enlace" onClick={reenviar} disabled={espera > 0}>{espera > 0 ? `Reenviar código en ${espera} s` : 'Reenviar código'}</button>
        <button type="button" className="login-enlace" onClick={onVolver}>Volver a iniciar sesión</button>
      </div>
    </form>
  </MarcoAcceso>
}

/** Token de invitación de la URL (`/?invitacion=...`), S-165. */
function tokenInvitacion() {
  return typeof window === 'undefined' ? '' : new URLSearchParams(window.location.search).get('invitacion') ?? ''
}

function quitarTokenDeLaUrl() {
  const url = new URL(window.location.href)
  url.searchParams.delete('invitacion')
  window.history.replaceState(null, '', url.pathname + url.search + url.hash)
}

/**
 * Activar la cuenta desde el enlace de invitación (S-165): la persona crea su propia
 * contraseña. No inicia sesión: vuelve al login con el correo ya escrito.
 */
function AceptarInvitacion({ token, onVolver, onListo }: { token: string; onVolver: () => void; onListo: (email: string, mensaje: string) => void }) {
  const [datos, setDatos] = useState<{ email: string; nombre: string; expira: string } | null>(null)
  const [invalida, setInvalida] = useState('')
  const [nueva, setNueva] = useState('')
  const [repetida, setRepetida] = useState('')
  const [ver, setVer] = useState(false)
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)

  useEffect(() => {
    api<{ email: string; nombre: string; expira: string }>('/auth/invitacion/consultar/', { json: { token } })
      .then(setDatos, err => setInvalida(mensajeDe(err)))
  }, [token])

  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (nueva !== repetida) return setError('Las contraseñas no coinciden.')
    setOcupado(true)
    try {
      const r = await api<{ mensaje: string }>('/auth/invitacion/aceptar/', { json: { token, password: nueva } })
      onListo(datos?.email ?? '', r.mensaje)
    } catch (err) {
      const mensaje = mensajeDe(err)
      if (/no es válido|venció/i.test(mensaje)) setInvalida(mensaje)
      else setError(mensaje)
    } finally {
      setOcupado(false)
    }
  }

  if (invalida) return <MarcoAcceso paso="Activar cuenta" titulo="No pudimos usar este enlace" subtitulo={invalida}>
    <div className="login-form"><button type="button" className="login-secundario volver" onClick={onVolver}><Icon name="arrow" size={16}/>Ir a iniciar sesión</button></div>
  </MarcoAcceso>

  if (!datos) return <MarcoAcceso paso="Activar cuenta" titulo="Revisando tu invitación..."><div className="login-form"/></MarcoAcceso>

  return <MarcoAcceso paso="Activar cuenta" titulo={`Hola, ${datos.nombre}`} subtitulo="Crea la contraseña con la que ingresarás al sistema.">
    <form onSubmit={enviar} className="login-form">
      <ErrorAcceso onClose={() => setError('')}>{error}</ErrorAcceso>
      <label className="login-campo"><span>Correo electrónico</span><div className="login-input"><Icon name="message" size={17}/><input type="email" autoComplete="username" value={datos.email} readOnly/></div></label>
      <label className="login-campo"><span>Contraseña</span><div className="login-input"><Icon name="key" size={17}/><input type={ver ? 'text' : 'password'} autoFocus autoComplete="new-password" value={nueva} onChange={e => setNueva(e.target.value)} required/>
        <button type="button" className="login-ver" onClick={() => setVer(!ver)} aria-label={ver ? 'Ocultar contraseña' : 'Mostrar contraseña'} title={ver ? 'Ocultar contraseña' : 'Mostrar contraseña'}><Icon name="eye" size={17}/></button></div></label>
      <label className="login-campo"><span>Repite la contraseña</span><div className="login-input"><Icon name="key" size={17}/><input type={ver ? 'text' : 'password'} autoComplete="new-password" value={repetida} onChange={e => setRepetida(e.target.value)} required/></div></label>
      <p className="login-ayuda">Mínimo 10 caracteres; no puede ser solo números ni parecerse a tus datos. Después ingresarás con tu correo, esta contraseña y un código que llegará a tu correo.</p>
      <Enviar ocupado={ocupado} textoOcupado="Activando...">Activar mi cuenta</Enviar>
    </form>
  </MarcoAcceso>
}

export function Login({ onListo }: { onListo: (u: Usuario) => void }) {
  const [invitacion, setInvitacion] = useState('')
  useEffect(() => setInvitacion(tokenInvitacion()), [])
  const [recuperando, setRecuperando] = useState(false)
  const [paso, setPaso] = useState<Paso>('credenciales')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [verPassword, setVerPassword] = useState(false)
  const [codigo, setCodigo] = useState('')
  const [correo, setCorreo] = useState('')
  const [espera, setEspera] = useState(0)
  const [aviso, setAviso] = useState('')
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)

  // Cuenta regresiva para «Reenviar código».
  useEffect(() => {
    if (espera <= 0) return
    const t = setTimeout(() => setEspera(espera - 1), 1000)
    return () => clearTimeout(t)
  }, [espera])

  const continuar = (estado: EstadoLogin) => {
    if (estado.estado === 'autenticado' && estado.usuario) return onListo(estado.usuario)
    setCorreo(estado.correo || '')
    setCodigo('')
    setEspera(30)
    setPaso('codigo')
  }

  const expirada = (err: unknown) => /vencid|expir|inicia sesión/i.test(mensajeDe(err))

  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setAviso('')
    setOcupado(true)
    try {
      if (paso === 'credenciales') continuar(await api<EstadoLogin>('/auth/login/', { json: { email, password } }))
      else continuar(await api<EstadoLogin>('/auth/2fa/verificar/', { json: { codigo } }))
    } catch (err) {
      setError(mensajeDe(err))
      if (paso !== 'credenciales' && expirada(err)) setPaso('credenciales')
    } finally {
      setOcupado(false)
    }
  }

  const reenviar = async () => {
    setError('')
    setAviso('')
    try {
      const r = await api<{ correo: string }>('/auth/2fa/reenviar/', { method: 'POST' })
      setCorreo(r.correo)
      setCodigo('')
      setEspera(30)
      setAviso('Te enviamos un código nuevo. El anterior ya no sirve.')
    } catch (err) {
      setError(mensajeDe(err))
      if (expirada(err)) setPaso('credenciales')
    }
  }

  const volver = () => { setError(''); setAviso(''); setCodigo(''); setPaso('credenciales') }

  if (invitacion) return <AceptarInvitacion token={invitacion} onVolver={() => { quitarTokenDeLaUrl(); setInvitacion('') }}
    onListo={(correoCuenta, mensaje) => { quitarTokenDeLaUrl(); setInvitacion(''); setEmail(correoCuenta); setPassword(''); setError(''); setAviso(mensaje) }}/>

  if (recuperando) return <Recuperar emailInicial={email} onVolver={() => { setRecuperando(false); setError(''); setAviso('') }}
    onListo={mensaje => { setRecuperando(false); setPassword(''); setError(''); setAviso(mensaje) }}/>

  if (paso === 'codigo') return <MarcoAcceso paso="Paso 2 de 2" titulo="Revisa tu correo" subtitulo={`Enviamos un código de 6 dígitos a ${correo || 'tu correo'}. Vence en 10 minutos.`}>
    <form onSubmit={enviar} className="login-form">
      <ErrorAcceso onClose={() => setError('')}>{error}</ErrorAcceso>
      {aviso && <div className="login-aviso" role="status"><Icon name="check" size={16}/><span>{aviso}</span></div>}
      <CampoCodigo valor={codigo} onChange={setCodigo}/>
      <Enviar ocupado={ocupado} textoOcupado="Verificando..." disabled={codigo.length !== 6}>Verificar</Enviar>
      <div className="login-acciones">
        <button type="button" className="login-enlace" onClick={reenviar} disabled={espera > 0}>{espera > 0 ? `Reenviar código en ${espera} s` : 'Reenviar código'}</button>
        <button type="button" className="login-enlace" onClick={volver}>Volver</button>
      </div>
    </form>
  </MarcoAcceso>

  return <MarcoAcceso titulo="Bienvenido" subtitulo="Ingresa con tu correo institucional para continuar.">
    <form onSubmit={enviar} className="login-form">
      <ErrorAcceso onClose={() => setError('')}>{error}</ErrorAcceso>
      {aviso && <div className="login-aviso" role="status"><Icon name="check" size={16}/><span>{aviso}</span></div>}
      <label className="login-campo">
        <span>Correo electrónico</span>
        <div className="login-input"><Icon name="message" size={17}/><input type="email" autoFocus autoComplete="username" value={email} onChange={e => setEmail(e.target.value)} placeholder="nombre@corporacion.cl" required/></div>
      </label>
      <label className="login-campo">
        <span>Contraseña</span>
        <div className="login-input"><Icon name="lock" size={17}/><input type={verPassword ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} placeholder="Tu contraseña" required/>
          <button type="button" className="login-ver" onClick={() => setVerPassword(!verPassword)} aria-label={verPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'} title={verPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'}><Icon name="eye" size={17}/></button></div>
      </label>
      <Enviar ocupado={ocupado} textoOcupado="Ingresando...">Ingresar</Enviar>
      <button type="button" className="login-secundario" onClick={() => { setError(''); setAviso(''); setRecuperando(true) }}><Icon name="key" size={16}/>¿Olvidaste tu contraseña?</button>
    </form>
  </MarcoAcceso>
}

export function CambiarPassword({ obligatorio, onListo, onCancelar }: { obligatorio: boolean; onListo: (u: Usuario) => void; onCancelar?: () => void }) {
  const [actual, setActual] = useState('')
  const [nueva, setNueva] = useState('')
  const [repetida, setRepetida] = useState('')
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)
  useEffect(() => setError(''), [actual, nueva, repetida])

  const enviar = async (e: FormEvent) => {
    e.preventDefault()
    if (nueva !== repetida) return setError('Las contraseñas nuevas no coinciden.')
    setOcupado(true)
    try {
      onListo(await api<Usuario>('/auth/cambiar-password/', { json: { actual, nueva } }))
    } catch (err) {
      setError(mensajeDe(err))
    } finally {
      setOcupado(false)
    }
  }

  return <MarcoAcceso paso={obligatorio ? 'Contraseña temporal' : undefined} titulo="Cambia tu contraseña" subtitulo={obligatorio ? 'Tu contraseña es temporal: debes cambiarla antes de continuar.' : 'Elige una contraseña nueva.'}>
    <form onSubmit={enviar} className="login-form">
      <ErrorAcceso onClose={() => setError('')}>{error}</ErrorAcceso>
      <label className="login-campo"><span>Contraseña actual</span><div className="login-input"><Icon name="lock" size={17}/><input type="password" autoFocus autoComplete="current-password" value={actual} onChange={e => setActual(e.target.value)} required/></div></label>
      <label className="login-campo"><span>Nueva contraseña</span><div className="login-input"><Icon name="key" size={17}/><input type="password" autoComplete="new-password" value={nueva} onChange={e => setNueva(e.target.value)} required/></div></label>
      <label className="login-campo"><span>Repite la nueva contraseña</span><div className="login-input"><Icon name="key" size={17}/><input type="password" autoComplete="new-password" value={repetida} onChange={e => setRepetida(e.target.value)} required/></div></label>
      <p className="login-ayuda">Mínimo 10 caracteres; no puede ser solo números ni parecerse a tus datos.</p>
      <Enviar ocupado={ocupado} textoOcupado="Guardando...">Guardar contraseña</Enviar>
      {onCancelar && <button type="button" className="login-enlace" onClick={onCancelar}>{obligatorio ? 'Cerrar sesión' : 'Cancelar'}</button>}
    </form>
  </MarcoAcceso>
}
