'use client'

import { FormEvent, ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError, mensajeDe } from '../lib/api'
import { accion, APROBACION_VISIBLE, fecha, fechaHora, haceCuanto, TIPOS_FIRMA } from '../lib/textos'
import { ROLES } from '../lib/tipos'
import type { AccesoCarpeta, Actividad, Area, Carpeta, Categoria, CertificadoFEA, Designacion, Paginado, Plantilla, ReglaCarpetaEstado, ResumenAdmin, Rol, SeccionAlerta, TipoFirma, Usuario, UsuarioDirectorio, VerificacionFirma } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Avatar, Button, Cargando, Icon, IconName, Modal, PageTitle, Paginacion, Status, useAccion, useCarga } from '../ui'
import { Auditoria } from './Auditoria'
import { arbolDe, NodoCarpeta, rutaCarpeta } from './Documentos'

// S-154: menú lateral agrupado y una portada («Resumen») con lo que requiere atención.
export type Seccion = 'Resumen' | 'Usuarios' | 'Áreas' | 'Carpetas y acceso' | 'Categorías y reglas' | 'Firmante FEA' | 'Verificar firma' | 'Registro de actividad'
const GRUPOS: [string | null, [Seccion, IconName][]][] = [
  [null, [['Resumen', 'home']]],
  ['Personas', [['Usuarios', 'users'], ['Áreas', 'tag']]],
  ['Documentos', [['Carpetas y acceso', 'folder'], ['Categorías y reglas', 'file']]],
  ['Firma', [['Firmante FEA', 'shield'], ['Verificar firma', 'check']]],
  ['Seguridad', [['Registro de actividad', 'clock']]],
]
const DESCRIPCIONES: Record<Seccion, string> = {
  'Resumen': 'Lo que requiere tu atención y el estado general del sistema.',
  'Usuarios': 'Personas del sistema, su perfil y el área a la que pertenecen.',
  'Áreas': 'Las áreas dan acceso a las carpetas: cada persona ve las carpetas de su área.',
  'Carpetas y acceso': 'Qué áreas ven cada carpeta y qué regla de firma aplica en ella.',
  'Categorías y reglas': 'Tipos de documento y la firma que exige cada uno.',
  'Firmante FEA': 'Quién firma con firma electrónica avanzada y su certificado.',
  'Verificar firma': 'Comprueba un documento firmado a partir de su código de verificación.',
  'Registro de actividad': 'Trazabilidad completa de las acciones. El registro es de solo inserción y está encadenado por hash.',
}
// Nombres de las pestañas anteriores (enlaces guardados).
const ANTIGUAS: Record<string, Seccion> = { 'Permisos por carpeta': 'Carpetas y acceso', 'Reglas por carpeta': 'Carpetas y acceso', 'Reglas por categoría': 'Categorías y reglas' }
const SECCION_DE_ALERTA: Record<SeccionAlerta, Seccion> = { usuarios: 'Usuarios', areas: 'Áreas', carpetas: 'Carpetas y acceso', categorias: 'Categorías y reglas', 'firma-fea': 'Firmante FEA', registro: 'Registro de actividad', documentos: 'Resumen' }

function marcas(r: ResumenAdmin | null): Partial<Record<Seccion, { texto: string; critica: boolean }>> {
  if (!r) return {}
  const m: Partial<Record<Seccion, { texto: string; critica: boolean }>> = {}
  const critica = (s: Seccion) => r.alertas.some(a => a.nivel === 'critica' && SECCION_DE_ALERTA[a.seccion] === s)
  if (r.usuarios.sin_area) m['Usuarios'] = { texto: String(r.usuarios.sin_area), critica: false }
  if (r.carpetas.sin_acceso) m['Carpetas y acceso'] = { texto: String(r.carpetas.sin_acceso), critica: false }
  if (r.categorias.sin_regla) m['Categorías y reglas'] = { texto: String(r.categorias.sin_regla), critica: false }
  if (r.alertas.some(a => a.seccion === 'firma-fea')) m['Firmante FEA'] = { texto: '!', critica: critica('Firmante FEA') }
  if (r.registro.integra === false) m['Registro de actividad'] = { texto: '!', critica: true }
  return m
}

export function Administracion() {
  const { ruta, ir } = useApp()
  const seccion: Seccion = ruta.screen === 'actividad' ? 'Registro de actividad' : ANTIGUAS[ruta.seccion ?? ''] ?? (ruta.seccion as Seccion) ?? 'Resumen'
  const resumen = useCarga(() => api<ResumenAdmin>('/administracion/resumen/'), [])
  const m = marcas(resumen.datos)
  const abrir = (s: Seccion) => ir('administracion', { seccion: s })
  return <div className="page admin-page">
    <PageTitle eyebrow="Administración" title={seccion === 'Resumen' ? 'Administración' : seccion} description={DESCRIPCIONES[seccion]}/>
    <div className="sdd-admin">
      <nav className="sdd-admin-nav" aria-label="Secciones de administración">
        {GRUPOS.map(([grupo, items]) => <div key={grupo ?? 'inicio'}>
          {grupo && <h6>{grupo}</h6>}
          {items.map(([s, icono]) => <button key={s} className={seccion === s ? 'on' : ''} aria-current={seccion === s ? 'page' : undefined} onClick={() => abrir(s)}>
            <Icon name={icono} size={16}/><span>{s}</span>{m[s] && <b className={m[s]!.critica ? 'critica' : ''}>{m[s]!.texto}</b>}
          </button>)}
        </div>)}
      </nav>
      <div className="sdd-admin-cuerpo">
        {seccion === 'Resumen' && <Resumen resumen={resumen.datos} cargando={resumen.cargando} error={resumen.error} abrir={abrir}/>}
        {seccion === 'Usuarios' && <Usuarios/>}
        {seccion === 'Áreas' && <Areas/>}
        {seccion === 'Carpetas y acceso' && <CarpetasYAcceso alCambiar={resumen.recargar}/>}
        {seccion === 'Categorías y reglas' && <ReglasCategoria/>}
        {seccion === 'Firmante FEA' && <FirmanteFEA/>}
        {seccion === 'Verificar firma' && <VerificarFirma/>}
        {seccion === 'Registro de actividad' && <Auditoria incrustada/>}
      </div>
    </div>
  </div>
}

// ------------------------------------------------------------------ resumen --
function Tarjeta({ titulo, icono, cifra, detalle, estado, accion, onClick }: { titulo: string; icono: IconName; cifra?: ReactNode; detalle: ReactNode; estado?: { texto: string; tono: 'ok' | 'aviso' | 'critica' }; accion: string; onClick: () => void }) {
  return <section className="panel sdd-admin-tarjeta">
    <h3><Icon name={icono} size={16}/>{titulo}</h3>
    {cifra !== undefined && <strong className="sdd-admin-cifra">{cifra}</strong>}
    <p>{detalle}</p>
    {estado && <p className={`sdd-admin-estado ${estado.tono}`}>{estado.tono === 'ok' ? <Icon name="check" size={13}/> : <Icon name="warning" size={13}/>}{estado.texto}</p>}
    <Button variant="secondary" onClick={onClick}>{accion}</Button>
  </section>
}

function Resumen({ resumen: r, cargando, error, abrir }: { resumen: ResumenAdmin | null; cargando: boolean; error: string; abrir: (s: Seccion) => void }) {
  const { abrirDocumento } = useApp()
  const [verEstancados, setVerEstancados] = useState(false)
  if (cargando) return <Cargando/>
  if (error || !r) return <Alerta>{error || 'No se pudo cargar el resumen.'}</Alerta>
  const plural = (n: number, s: string, p: string) => `${n} ${n === 1 ? s : p}`
  const cert = r.firmante_fea?.certificado
  return <div className="sdd-admin-resumen">
    {r.alertas.length === 0
      ? <Alerta tipo="ok">Todo en orden: no hay nada que requiera tu atención.</Alerta>
      : <div className="sdd-admin-alertas">{r.alertas.map(a => <div key={a.codigo} className={`sdd-admin-alerta ${a.nivel}`}>
          <Icon name="warning" size={17}/><span>{a.mensaje}</span>
          {a.seccion === 'documentos'
            ? <Button variant="secondary" onClick={() => setVerEstancados(v => !v)}>{verEstancados ? 'Ocultar documentos' : 'Ver documentos'}</Button>
            : <Button variant="secondary" onClick={() => abrir(SECCION_DE_ALERTA[a.seccion])}>Revisar</Button>}
        </div>)}</div>}
    {verEstancados && r.documentos.lista_estancados.length > 0 && <section className="panel sdd-admin-estancados">
      <h3>Documentos esperando revisión o firma hace más de {r.documentos.dias_estancado} días</h3>
      {r.documentos.lista_estancados.map(d => <div key={d.id}>
        <span><strong>{d.titulo}</strong><small><Status>{d.estado}</Status> hace {plural(d.dias, 'día', 'días')}{d.responsable && ` · espera a ${d.responsable}`}</small></span>
        <Button variant="secondary" icon="eye" onClick={() => abrirDocumento(d.id)}>Abrir</Button>
      </div>)}
      {r.documentos.estancados > r.documentos.lista_estancados.length && <p className="sdd-ayuda">Se muestran los {r.documentos.lista_estancados.length} más antiguos de {r.documentos.estancados}.</p>}
    </section>}
    <div className="sdd-admin-tarjetas">
      <Tarjeta titulo="Usuarios" icono="users" cifra={r.usuarios.activos} detalle={`activos · ${plural(r.usuarios.inactivos, 'inactivo', 'inactivos')}`}
        estado={r.usuarios.sin_area ? { texto: `${plural(r.usuarios.sin_area, 'usuario', 'usuarios')} sin área`, tono: 'aviso' } : { texto: 'Todos tienen área', tono: 'ok' }}
        accion="Gestionar usuarios" onClick={() => abrir('Usuarios')}/>
      <Tarjeta titulo="Áreas" icono="tag" cifra={r.areas.activas} detalle="áreas activas"
        estado={r.areas.sin_integrantes ? { texto: `${plural(r.areas.sin_integrantes, 'área', 'áreas')} sin integrantes`, tono: 'aviso' } : { texto: 'Todas tienen integrantes', tono: 'ok' }}
        accion="Gestionar áreas" onClick={() => abrir('Áreas')}/>
      <Tarjeta titulo="Carpetas" icono="folder" cifra={r.carpetas.total} detalle={`carpetas y subcarpetas · ${plural(r.carpetas.compartidas, 'compartida', 'compartidas')}`}
        estado={r.carpetas.sin_acceso ? { texto: `${plural(r.carpetas.sin_acceso, 'carpeta', 'carpetas')} sin áreas con acceso`, tono: 'aviso' } : { texto: 'Todas tienen acceso asignado', tono: 'ok' }}
        accion="Gestionar carpetas" onClick={() => abrir('Carpetas y acceso')}/>
      <Tarjeta titulo="Categorías" icono="file" cifra={r.categorias.activas} detalle="categorías activas"
        estado={r.categorias.sin_regla ? { texto: `${plural(r.categorias.sin_regla, 'categoría', 'categorías')} sin regla propia`, tono: 'aviso' } : { texto: 'Todas tienen regla de firma', tono: 'ok' }}
        accion="Gestionar categorías" onClick={() => abrir('Categorías y reglas')}/>
      <Tarjeta titulo="Firmante FEA" icono="shield" cifra={r.firmante_fea ? <span className="sdd-admin-nombre">{r.firmante_fea.usuario.nombre_completo}</span> : '—'}
        detalle={cert ? `Certificado vence el ${fecha(cert.fecha_vencimiento)}` : r.firmante_fea ? 'Sin certificado registrado' : 'No hay Firmante FEA designado'}
        estado={!r.firmante_fea || !cert ? { texto: 'Requiere configuración', tono: 'aviso' }
          : cert.dias_restantes < 0 ? { texto: 'Certificado vencido', tono: 'critica' }
          : cert.estado === 'POR_VENCER' ? { texto: cert.dias_restantes === 0 ? 'Vence hoy' : `Vence en ${plural(cert.dias_restantes, 'día', 'días')}`, tono: r.alertas.some(a => a.codigo === 'certificado_por_vencer' && a.nivel === 'critica') ? 'critica' : 'aviso' }
          : { texto: 'Certificado vigente', tono: 'ok' }}
        accion="Gestionar" onClick={() => abrir('Firmante FEA')}/>
      <Tarjeta titulo="Registro de actividad" icono="clock" cifra={r.registro.eventos_hoy} detalle={`eventos hoy${r.registro.ultimo_evento ? ` · último ${fechaHora(r.registro.ultimo_evento)}` : ''}`}
        estado={r.registro.integra === null ? { texto: 'Aún no se verifica la integridad', tono: 'aviso' } : r.registro.integra ? { texto: `Registro íntegro (verificado ${fechaHora(r.registro.fecha_verificacion!)})`, tono: 'ok' } : { texto: 'Se detectaron alteraciones', tono: 'critica' }}
        accion="Ver registro" onClick={() => abrir('Registro de actividad')}/>
    </div>
  </div>
}

// ------------------------------------------------------------------ usuarios --
function useAreas(soloActivas = false) {
  return useCarga(() => api<Paginado<Area>>('/areas/', { query: { por_pagina: 100, ...(soloActivas ? { activa: true } : {}) } }), [soloActivas])
}

function avisoInvitacion(enviada: boolean | null | undefined, email: string) {
  if (enviada === false) return `No pudimos enviar la invitación a ${email}. Revisa el correo e inténtalo con «Reenviar invitación».`
  return enviada ? `Invitación enviada a ${email}.` : 'Usuario guardado.'
}

function ModalUsuario({ usuario, onClose, onListo }: { usuario?: Usuario; onClose: () => void; onListo: (aviso: string, error?: boolean) => void }) {
  const [d, setD] = useState({ email: usuario?.email ?? '', nombre: usuario?.nombre ?? '', apellidos: usuario?.apellidos ?? '', cargo: usuario?.cargo ?? '', rut: usuario?.rut ?? '', rol: usuario?.rol ?? 'USUARIO' as Rol, area: usuario?.area ? String(usuario.area.id) : '' })
  const [confirmar, setConfirmar] = useState('')
  const areas = useAreas(true)
  const { ocupado, error, setError, ejecutar } = useAccion()
  const set = (k: keyof typeof d, v: string) => { setConfirmar(''); setD(x => ({ ...x, [k]: v })) }
  const guardar = async (confirmado = false) => {
    const { area, ...resto } = d
    const json = { ...resto, area: area ? Number(area) : null, ...(confirmado ? { confirmar_reasignacion: true } : {}) }
    try {
      if (usuario) {
        await api(`/usuarios/${usuario.id}/`, { method: 'PATCH', json })
        onListo('Usuario guardado.')
      } else {
        const r = await api<{ invitacion_enviada: boolean | null }>('/usuarios/', { json })
        onListo(avisoInvitacion(r.invitacion_enviada, d.email), r.invitacion_enviada === false)
      }
    } catch (e) {
      if (e instanceof ApiError && e.codigo === 'requiere_confirmar_reasignacion') setConfirmar(e.message)
      else setError(mensajeDe(e))
    }
  }
  const enviar = (e: FormEvent) => { e.preventDefault(); void ejecutar(() => guardar()) }
  const perfil = ROLES.find(r => r.valor === d.rol)
  return <Modal titulo={usuario ? 'Editar usuario' : 'Añadir usuario'} subtitulo={usuario?.email} onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" form="form-usuario" icon={usuario ? 'check' : 'mail'} disabled={ocupado}>{usuario ? 'Guardar' : 'Guardar e invitar'}</Button></>}>
    <form id="form-usuario" className="sdd-form" onSubmit={enviar}>
      <Alerta>{error}</Alerta>
      {confirmar && <Alerta tipo="aviso">{confirmar} La persona anterior pasará a ser Firmante FES. <button type="button" className="sdd-enlace" onClick={() => void ejecutar(() => guardar(true))}>Confirmar reasignación</button></Alerta>}
      <label className="sdd-campo"><span>Correo *</span><input type="email" value={d.email} onChange={e => set('email', e.target.value)} required/></label>
      <div className="sdd-fila"><label className="sdd-campo"><span>Nombre *</span><input value={d.nombre} onChange={e => set('nombre', e.target.value)} required/></label><label className="sdd-campo"><span>Apellidos</span><input value={d.apellidos} onChange={e => set('apellidos', e.target.value)}/></label></div>
      <label className="sdd-campo"><span>Cargo</span><input value={d.cargo} onChange={e => set('cargo', e.target.value)} maxLength={160} placeholder="Ej.: Secretario General"/><small className="sdd-ayuda">Aparece en el timbre cuando esta persona firma un documento.</small></label>
      <label className="sdd-campo"><span>RUT</span><input value={d.rut} onChange={e => set('rut', e.target.value)} maxLength={14} placeholder="12.345.678-9"/><small className="sdd-ayuda">Necesario para firmar con FEA a través de FirmaGob.</small></label>
      <div className="sdd-fila">
        <label className="sdd-campo"><span>Perfil *</span><select value={d.rol} onChange={e => set('rol', e.target.value)}>{ROLES.map(r => <option key={r.valor} value={r.valor}>{r.etiqueta}</option>)}</select></label>
        <label className="sdd-campo"><span>Área</span><select value={d.area} onChange={e => set('area', e.target.value)}><option value="">Sin área</option>{ordenarAreas(areas.datos?.results ?? []).map(a => <option key={a.id} value={a.id}>{nombreArea(a)}</option>)}{usuario?.area && !areas.datos?.results.some(a => a.id === usuario.area?.id) && <option value={usuario.area.id}>{nombreArea(usuario.area)} (desactivada)</option>}</select></label>
      </div>
      {perfil && <small className="sdd-ayuda"><Icon name="shield" size={12}/> {perfil.descripcion}</small>}
      {!d.area && d.rol === 'USUARIO' && <small className="sdd-ayuda"><Icon name="warning" size={12}/> Sin área no verá ninguna carpeta: el acceso se da por área.</small>}
      {!usuario && <Alerta tipo="info"><Icon name="mail" size={14}/> Enviaremos al correo un enlace para que la persona cree su propia contraseña. Vence en 72 horas; si vence, puedes reenviarlo.</Alerta>}
      <small className="sdd-ayuda"><Icon name="lock" size={12}/> Todos los perfiles inician sesión con un código que llega a su correo.</small>
    </form>
  </Modal>
}

function ModalAccionUsuario({ usuario, tipo, onClose, onListo }: { usuario: Usuario; tipo: 'desactivar' | 'activar' | 'password'; onClose: () => void; onListo: () => void }) {
  const [valor, setValor] = useState('')
  const { ocupado, error, ejecutar } = useAccion()
  const { abrirDocumento } = useApp()
  // V-06 / S-163: antes de desactivar, lo que queda esperando a esta persona.
  const pendientes = useCarga(() => tipo === 'desactivar'
    ? api<{ total: number; documentos: { id: number; titulo: string; estado_etiqueta: string; espera: string }[] }>(`/usuarios/${usuario.id}/pendientes/`)
    : Promise.resolve(null), [usuario.id, tipo])
  const textos = { desactivar: ['Desactivar usuario', 'Motivo (opcional)'], activar: ['Activar usuario', 'Motivo (opcional)'], password: ['Restablecer contraseña', 'Contraseña temporal nueva'] }[tipo]
  const enviar = async () => {
    const ruta = { desactivar: 'desactivar', activar: 'activar', password: 'restablecer-password' }[tipo]
    if (await ejecutar(() => api(`/usuarios/${usuario.id}/${ruta}/`, { json: tipo === 'password' ? { password_temporal: valor } : { motivo: valor } }))) onListo()
  }
  return <Modal titulo={textos[0]} subtitulo={`${usuario.nombre_completo} · ${usuario.email}`} onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button variant={tipo === 'desactivar' ? 'danger' : 'primary'} onClick={enviar} disabled={ocupado || (tipo === 'password' && valor.length < 10)}>Confirmar</Button></>}>
    <div className="sdd-form"><Alerta>{error}</Alerta>
      {!!pendientes.datos?.total && <div className="sdd-pendientes-usuario">
        <Alerta tipo="aviso">{pendientes.datos.total === 1 ? 'Hay 1 documento esperando' : `Hay ${pendientes.datos.total} documentos esperando`} a esta persona. Si la desactivas, quedarán detenidos hasta que su autor pida un cambio de flujo para derivarlos a otra persona.</Alerta>
        <ul>{pendientes.datos.documentos.map(d => <li key={d.id}><button type="button" onClick={() => { onClose(); abrirDocumento(d.id) }}><strong>{d.titulo}</strong><small>{d.espera} · {d.estado_etiqueta}</small></button></li>)}</ul>
        {pendientes.datos.total > pendientes.datos.documentos.length && <small className="sdd-ayuda">Y {pendientes.datos.total - pendientes.datos.documentos.length} más.</small>}
      </div>}
      <label className="sdd-campo"><span>{textos[1]}</span><input value={valor} onChange={e => setValor(e.target.value)} autoFocus/></label></div>
  </Modal>
}

function FiltrosUsuarios({ entrada, setEntrada, onBuscar, rol, setRol, area, setArea, children }: { entrada: string; setEntrada: (v: string) => void; onBuscar: () => void; rol: string; setRol: (v: string) => void; area: string; setArea: (v: string) => void; children?: ReactNode }) {
  const areas = useAreas()
  return <div className="admin-toolbar"><form className="mini-search" onSubmit={e => { e.preventDefault(); onBuscar() }}><Icon name="search"/><input value={entrada} onChange={e => setEntrada(e.target.value)} placeholder="Buscar por nombre, correo o área"/></form>
    <select className="sdd-select" value={rol} onChange={e => setRol(e.target.value)}><option value="">Todos los perfiles</option>{ROLES.map(r => <option key={r.valor} value={r.valor}>{r.etiqueta}</option>)}</select>
    <select className="sdd-select" value={area} onChange={e => setArea(e.target.value)}><option value="">Todas las áreas</option>{ordenarAreas(areas.datos?.results ?? []).map(a => <option key={a.id} value={a.id}>{nombreArea(a)}</option>)}</select>
    {children}</div>
}

function Usuarios() {
  const { usuario: yo, avisar } = useApp()
  const [entrada, setEntrada] = useState('')
  const [buscar, setBuscar] = useState('')
  const [rol, setRol] = useState('')
  const [area, setArea] = useState('')
  const [pagina, setPagina] = useState(1)
  const [modal, setModal] = useState<null | { u?: Usuario }>(null)
  const [accionU, setAccionU] = useState<null | { u: Usuario; tipo: 'desactivar' | 'activar' | 'password' }>(null)
  const lista = useCarga(() => api<Paginado<Usuario>>('/usuarios/', { query: { buscar, rol, area, pagina, por_pagina: 25, orden: 'nombre' } }), [buscar, rol, area, pagina])
  const [reenviando, setReenviando] = useState<number | null>(null)
  const reenviar = async (u: Usuario) => {
    setReenviando(u.id)
    try {
      const r = await api<{ invitacion_enviada: boolean }>(`/usuarios/${u.id}/invitar/`, { method: 'POST' })
      avisar(avisoInvitacion(r.invitacion_enviada, u.email), r.invitacion_enviada ? 'ok' : 'error')
      lista.recargar()
    } catch (e) {
      avisar(mensajeDe(e), 'error')
    } finally {
      setReenviando(null)
    }
  }
  return <section className="panel admin-table permission-users">
    <FiltrosUsuarios entrada={entrada} setEntrada={setEntrada} onBuscar={() => { setBuscar(entrada); setPagina(1) }} rol={rol} setRol={v => { setRol(v); setPagina(1) }} area={area} setArea={v => { setArea(v); setPagina(1) }}>
      <span className="sdd-espacio"/><Button icon="plus" onClick={() => setModal({})}>Añadir usuario</Button>
    </FiltrosUsuarios>
    <div className="admin-row permission-head sdd-fila-usuario sdd-perfiles"><span>Usuario</span><span>Perfil</span><span>Área</span><span>Estado</span><span>Último acceso</span><span>Acciones</span></div>
    {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.map(u => <div className="admin-row permission-row sdd-fila-usuario sdd-perfiles" key={u.id}>
      <span className="admin-user"><Avatar nombre={u.nombre_completo} id={u.id}/><span><strong>{u.nombre_completo}</strong><small>{u.cargo ? `${u.cargo} · ` : ''}{u.email}</small></span></span>
      <span className={`role-badge sdd-perfil ${u.rol.toLowerCase()}`}>{u.rol_etiqueta}</span>
      <span>{u.area ? nombreArea(u.area) : <i className="sdd-ayuda">Sin área</i>}</span>
      {u.activo && u.invitacion
        ? <span className={`sdd-invitado ${u.invitacion === 'VENCIDA' ? 'vencida' : ''}`} title={u.invitacion_expira ? `${u.invitacion === 'VENCIDA' ? 'Venció' : 'Vence'} el ${new Date(u.invitacion_expira).toLocaleString('es-CL', { dateStyle: 'short', timeStyle: 'short' })}` : 'Sin enlace vigente'}><i/>{u.invitacion === 'VENCIDA' ? 'Invitación vencida' : 'Invitación pendiente'}</span>
        : <span className={u.activo ? 'active-user' : 'sdd-inactivo'}><i/>{u.activo ? 'Activo' : 'Inactivo'}</span>}
      <span>{haceCuanto(u.ultimo_acceso)}</span>
      <span className="sdd-acciones-fila">
        <button title="Editar" onClick={() => setModal({ u })}><Icon name="edit" size={15}/></button>
        {u.invitacion
          ? <button title="Reenviar invitación" disabled={!u.activo || reenviando === u.id} onClick={() => void reenviar(u)}><Icon name="mail" size={15}/></button>
          : <button title="Restablecer contraseña" onClick={() => setAccionU({ u, tipo: 'password' })}><Icon name="key" size={15}/></button>}
        {u.id !== yo.id && <button title={u.activo ? 'Desactivar' : 'Activar'} onClick={() => setAccionU({ u, tipo: u.activo ? 'desactivar' : 'activar' })}><Icon name={u.activo ? 'close' : 'check'} size={15}/></button>}
      </span>
    </div>)}
    <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={25} onCambio={setPagina} etiqueta="usuarios"/>
    {modal && <ModalUsuario usuario={modal.u} onClose={() => setModal(null)} onListo={(aviso, error) => { setModal(null); avisar(aviso, error ? 'error' : 'ok'); lista.recargar() }}/>}
    {accionU && <ModalAccionUsuario usuario={accionU.u} tipo={accionU.tipo} onClose={() => setAccionU(null)} onListo={() => { setAccionU(null); avisar('Listo.'); lista.recargar() }}/>}
  </section>
}

/** Lista de usuarios con su perfil y área, solo lectura (administrador y Firmante FEA). */
export function Directorio() {
  const [entrada, setEntrada] = useState('')
  const [buscar, setBuscar] = useState('')
  const [rol, setRol] = useState('')
  const [area, setArea] = useState('')
  const [pagina, setPagina] = useState(1)
  const lista = useCarga(() => api<Paginado<UsuarioDirectorio>>('/directorio/', { query: { buscar, rol, area, activo: true, pagina, por_pagina: 25 } }), [buscar, rol, area, pagina])
  return <div className="page admin-page">
    <PageTitle title="Usuarios" description="Personas del sistema, su perfil y el área a la que pertenecen."/>
    <section className="panel admin-table permission-users">
      <FiltrosUsuarios entrada={entrada} setEntrada={setEntrada} onBuscar={() => { setBuscar(entrada); setPagina(1) }} rol={rol} setRol={v => { setRol(v); setPagina(1) }} area={area} setArea={v => { setArea(v); setPagina(1) }}/>
      <div className="admin-row permission-head sdd-fila-usuario sdd-directorio"><span>Usuario</span><span>Perfil</span><span>Área</span></div>
      {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.length === 0 ? <p className="sdd-vacio">No hay usuarios con esos filtros.</p> : lista.datos?.results.map(u => <div className="admin-row permission-row sdd-fila-usuario sdd-directorio" key={u.id}>
        <span className="admin-user"><Avatar nombre={u.nombre_completo} id={u.id}/><span><strong>{u.nombre_completo}</strong><small>{u.email}</small></span></span>
        <span className={`role-badge sdd-perfil ${u.rol.toLowerCase()}`}>{u.rol_etiqueta}</span>
        <span>{u.area ? nombreArea(u.area) : <i className="sdd-ayuda">Sin área</i>}</span>
      </div>)}
      <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={25} onCambio={setPagina} etiqueta="usuarios"/>
    </section>
  </div>
}

// --------------------------------------------------------------------- áreas --
function Areas() {
  const { avisar } = useApp()
  const lista = useAreas()
  const [nombre, setNombre] = useState('')
  const [padre, setPadre] = useState('')
  const [editando, setEditando] = useState<{ id: number; nombre: string; padre: string } | null>(null)
  const entrada = useRef<HTMLInputElement>(null)
  const { ocupado, error, setError, ejecutar } = useAccion()
  const todas = lista.datos?.results ?? []
  const principales = todas.filter(a => !a.padre && a.activa)
  const crear = async (e: FormEvent) => {
    e.preventDefault()
    if (!nombre.trim()) { setError(padre ? 'Escribe el nombre de la subárea.' : 'Escribe el nombre del área.'); entrada.current?.focus(); return }
    if (await ejecutar(() => api('/areas/', { json: { nombre: nombre.trim(), padre: padre ? Number(padre) : null } }))) {
      setNombre(''); avisar(padre ? 'Subárea creada.' : 'Área creada.'); lista.recargar()
    }
  }
  const actualizar = async (id: number, json: { nombre?: string; activa?: boolean; padre?: number | null }) => {
    if (await ejecutar(() => api(`/areas/${id}/`, { method: 'PATCH', json }))) { setEditando(null); avisar('Área actualizada.'); lista.recargar() }
  }
  const agregarSubarea = (a: Area) => { setPadre(String(a.id)); setError(''); entrada.current?.focus(); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  const elegida = principales.find(a => String(a.id) === padre)
  return <section className="panel admin-table">
    <form className="admin-toolbar sdd-areas-toolbar" onSubmit={crear}>
      <input ref={entrada} className="sdd-input" value={nombre} onChange={e => { setNombre(e.target.value); setError('') }} placeholder={elegida ? `Nombre de la subárea de ${elegida.nombre}` : 'Nombre de la nueva área'} maxLength={100}/>
      <select className="sdd-select" value={padre} onChange={e => setPadre(e.target.value)} aria-label="Ubicación">
        <option value="">Área principal</option>
        {principales.map(a => <option key={a.id} value={a.id}>Subárea de {a.nombre}</option>)}
      </select>
      <Button type="submit" icon="plus" disabled={ocupado}>{padre ? 'Crear subárea' : 'Crear área'}</Button>
    </form>
    <Alerta onClose={() => setError('')}>{error}</Alerta>
    <p className="sdd-ayuda sdd-areas-ayuda">Quienes están en un área principal ven también las carpetas de sus subáreas; quienes están en una subárea solo ven las de su subárea. Se permite un nivel de subáreas.</p>
    <div className="admin-row permission-head sdd-fila-area"><span>Área</span><span>Usuarios activos</span><span>Estado</span><span>Acciones</span></div>
    {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : todas.length === 0 ? <p className="sdd-vacio">Aún no hay áreas.</p> : ordenarAreas(todas).map(a => {
      const esSub = !!a.padre && todas.some(p => p.id === a.padre)
      return <div className={`admin-row permission-row sdd-fila-area ${esSub ? 'subarea' : ''}`} key={a.id}>
        {editando?.id === a.id
          ? <form className="sdd-acciones" onSubmit={e => { e.preventDefault(); void actualizar(a.id, { nombre: editando.nombre, ...(a.subareas ? {} : { padre: editando.padre ? Number(editando.padre) : null }) }) }}>
            <input className="sdd-input" autoFocus value={editando.nombre} onChange={e => setEditando({ ...editando, nombre: e.target.value })}/>
            {!a.subareas && <select className="sdd-select" value={editando.padre} onChange={e => setEditando({ ...editando, padre: e.target.value })} aria-label="Ubicación"><option value="">Área principal</option>{principales.filter(p => p.id !== a.id).map(p => <option key={p.id} value={p.id}>Subárea de {p.nombre}</option>)}</select>}
            <Button type="submit" icon="check" disabled={ocupado}>Guardar</Button><Button variant="ghost" onClick={() => setEditando(null)}>Cancelar</Button></form>
          : <strong className="admin-user">{esSub ? <span className="sdd-rama" aria-hidden>↳</span> : <Icon name="tag" size={16}/>}{a.nombre}{!esSub && a.subareas > 0 && <small className="sdd-ayuda">{a.subareas} {a.subareas === 1 ? 'subárea' : 'subáreas'}</small>}</strong>}
        <span>{a.usuarios}</span>
        <span className={a.activa ? 'active-user' : 'sdd-inactivo'}><i/>{a.activa ? 'Activa' : 'Desactivada'}</span>
        <span className="sdd-acciones-fila">
          {!a.padre && a.activa && <button title="Agregar subárea" onClick={() => agregarSubarea(a)}><Icon name="plus" size={15}/></button>}
          <button title="Editar nombre y ubicación" onClick={() => setEditando({ id: a.id, nombre: a.nombre, padre: a.padre ? String(a.padre) : '' })}><Icon name="edit" size={15}/></button>
          <button title={a.activa ? 'Desactivar (no se podrá asignar a nuevas personas)' : 'Activar'} onClick={() => void actualizar(a.id, { activa: !a.activa })}><Icon name={a.activa ? 'close' : 'check'} size={15}/></button>
        </span>
      </div>
    })}
  </section>
}

/** S-162: cada área principal seguida de sus subáreas (orden alfabético). */
function ordenarAreas<T extends { id: number; nombre: string; padre?: number | null }>(lista: T[]): T[] {
  const porNombre = (x: T, y: T) => x.nombre.localeCompare(y.nombre, 'es')
  const principales = lista.filter(a => !a.padre || !lista.some(p => p.id === a.padre)).sort(porNombre)
  return principales.flatMap(p => [p, ...lista.filter(s => s.padre === p.id).sort(porNombre)])
}
const nombreArea = (a: { nombre: string; nombre_completo?: string }) => a.nombre_completo || a.nombre

// --------------------------------------------------------- carpetas y acceso --
/** Áreas efectivas de una carpeta (propias y de sus carpetas superiores) y si es compartida. */
function accesoEfectivo(carpetas: Carpeta[], id: number) {
  const porId = new Map(carpetas.map(c => [c.id, c]))
  let c = porId.get(id)
  let areas = 0, compartida = false
  while (c) { areas += c.areas?.length ?? 0; compartida ||= c.compartida; c = c.padre ? porId.get(c.padre) : undefined }
  return { areas, compartida }
}

function NodoAdmin({ n, todas, activa, onElegir }: { n: NodoCarpeta; todas: Carpeta[]; activa: number | null; onElegir: (id: number) => void }) {
  const ef = accesoEfectivo(todas, n.id)
  return <li>
    <button className={activa === n.id ? 'on' : ''} onClick={() => onElegir(n.id)}>
      <Icon name="folder" size={16}/><span>{n.nombre}</span>
      {n.compartida && <em className="compartida" title="Compartida: la ven todas las áreas">Compartida</em>}
      {!ef.areas && !ef.compartida && <em className="sin-acceso" title="Ningún área tiene acceso">Sin acceso</em>}
      {!!n.areas?.length && <small>{n.areas.map(nombreArea).join(', ')}</small>}
    </button>
    {n.hijos.length > 0 && <ul>{n.hijos.map(h => <NodoAdmin key={h.id} n={h} todas={todas} activa={activa} onElegir={onElegir}/>)}</ul>}
  </li>
}

function CarpetasYAcceso({ alCambiar }: { alCambiar: () => void }) {
  const { ir } = useApp()
  const carpetas = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  const [sel, setSel] = useState<number | null>(null)
  const [tab, setTab] = useState<'acceso' | 'regla'>('acceso')
  const arbol = useMemo(() => arbolDe(carpetas.datos ?? []), [carpetas.datos])
  useEffect(() => { if (sel === null && arbol[0]) setSel(arbol[0].id) }, [arbol, sel])
  if (carpetas.cargando) return <Cargando/>
  if (carpetas.error) return <Alerta>{carpetas.error}</Alerta>
  if (!arbol.length) return <section className="panel sdd-panel"><p className="sdd-vacio">Aún no hay carpetas.</p><Button icon="folder" onClick={() => ir('documentos', { seccion: 'nueva-carpeta' })}>Crear carpeta</Button></section>
  const cambio = () => { carpetas.recargar(); alCambiar() }
  return <div className="sdd-admin-carpetas">
    <section className="panel sdd-admin-arbol">
      <div className="sdd-admin-arbol-head"><strong>Carpetas</strong><Button variant="secondary" icon="plus" onClick={() => ir('documentos', { seccion: 'nueva-carpeta' })}>Nueva</Button></div>
      <ul>{arbol.map(n => <NodoAdmin key={n.id} n={n} todas={carpetas.datos ?? []} activa={sel} onElegir={setSel}/>)}</ul>
    </section>
    {sel !== null && <section className="panel sdd-admin-detalle">
      <div className="sdd-admin-detalle-head"><span><small>Carpeta</small><strong>{rutaCarpeta(carpetas.datos ?? [], sel)}</strong></span></div>
      <div className="admin-tabs sdd-admin-subtabs">
        <button className={tab === 'acceso' ? 'active' : ''} onClick={() => setTab('acceso')}>Acceso por áreas</button>
        <button className={tab === 'regla' ? 'active' : ''} onClick={() => setTab('regla')}>Regla de firma</button>
      </div>
      {tab === 'acceso' ? <AccesoDeCarpeta key={sel} carpeta={sel} onGuardado={cambio}/> : <ReglaDeCarpeta key={sel} carpeta={sel}/>}
    </section>}
  </div>
}

function AccesoDeCarpeta({ carpeta, onGuardado }: { carpeta: number; onGuardado: () => void }) {
  const { avisar } = useApp()
  const acceso = useCarga(() => api<AccesoCarpeta>(`/carpetas/${carpeta}/acceso/`), [carpeta])
  const areas = useAreas(true)
  const [marcadas, setMarcadas] = useState<number[]>([])
  const [compartida, setCompartida] = useState(false)
  const [motivo, setMotivo] = useState('')
  const { ocupado, error, ejecutar } = useAccion()
  useEffect(() => {
    if (acceso.datos) { setMarcadas(acceso.datos.areas.map(a => a.id)); setCompartida(acceso.datos.compartida) }
  }, [acceso.datos])
  if (acceso.cargando) return <Cargando/>
  if (acceso.error || !acceso.datos) return <Alerta>{acceso.error}</Alerta>
  const a = acceso.datos
  const heredadas = new Map(a.areas_heredadas.map(h => [h.area.id, h.desde]))
  const original = a.areas.map(x => x.id).sort().join(',')
  const cambiado = [...marcadas].sort().join(',') !== original || compartida !== a.compartida
  const alternar = (id: number) => setMarcadas(m => m.includes(id) ? m.filter(x => x !== id) : [...m, id])
  const guardar = async () => {
    const ok = await ejecutar(async () => { acceso.setDatos(await api<AccesoCarpeta>(`/carpetas/${carpeta}/acceso/`, { method: 'PUT', json: { areas: marcadas, compartida, motivo } })) })
    if (ok) { setMotivo(''); avisar('Acceso de la carpeta guardado.'); onGuardado() }
  }
  // Áreas desactivadas que la carpeta aún tiene: se muestran para poder quitarlas.
  const lista = [...(areas.datos?.results ?? []), ...a.areas.filter(x => !areas.datos?.results.some(r => r.id === x.id)).map(x => ({ ...x, activa: false }))]
  const sinNadie = !marcadas.length && !heredadas.size && !compartida && !a.compartida_heredada_de
  return <div className="sdd-form sdd-admin-acceso">
    <Alerta>{error}</Alerta>
    <div className="sdd-admin-regla-texto"><Icon name="shield" size={15}/><span>Las personas de las áreas marcadas ven esta carpeta y sus subcarpetas, y pueden subir archivos. Cada persona solo modifica lo que subió; los firmantes ven además lo público de todas las áreas.</span></div>
    <label className={`sdd-check sdd-admin-compartida ${a.compartida_heredada_de ? 'deshabilitado' : ''}`}>
      <input type="checkbox" checked={compartida || !!a.compartida_heredada_de} disabled={!!a.compartida_heredada_de} onChange={e => setCompartida(e.target.checked)}/>
      <span><strong>Carpeta compartida</strong> (circulares, reglamentos…)<small>La ven todas las áreas; solo suben los firmantes FES y FEA y los administradores.{a.compartida_heredada_de && ` Heredado de «${a.compartida_heredada_de.nombre}».`}</small></span>
    </label>
    <div className="sdd-admin-areas">
      <h4>Áreas con acceso</h4>
      {areas.cargando ? <Cargando/> : lista.length === 0 ? <p className="sdd-ayuda">Aún no hay áreas. Créalas en <strong>Áreas</strong>.</p> : ordenarAreas(lista).map(ar => {
        const desde = heredadas.get(ar.id)
        return <label key={ar.id} className={`sdd-check ${desde ? 'deshabilitado' : ''}`}>
          <input type="checkbox" checked={!!desde || marcadas.includes(ar.id)} disabled={!!desde} onChange={() => alternar(ar.id)}/>
          <span>{nombreArea(ar)}{!ar.activa && <small> (desactivada)</small>}{desde && <small> · heredada de «{desde.nombre}»</small>}</span>
        </label>
      })}
    </div>
    {sinNadie && <Alerta tipo="aviso">Ningún área tiene acceso: solo la ven los administradores y los firmantes.</Alerta>}
    {cambiado && <input className="sdd-input" value={motivo} onChange={e => setMotivo(e.target.value)} placeholder="Motivo del cambio (opcional, queda en el registro de actividad)"/>}
    <div className="sdd-acciones"><Button icon="check" onClick={guardar} disabled={ocupado || !cambiado}>Guardar acceso</Button></div>
  </div>
}

// ------------------------------------------------------------ reglas de flujo --
function useAprobadores(activo: boolean) {
  return useCarga(async () => activo ? api<Paginado<Usuario>>('/usuarios/', { query: { es_aprobador: true, activo: true, por_pagina: 100 } }) : null, [activo])
}

function CamposRegla({ requiere, tipo, aprobador, onChange, permitirSinRegla }: { requiere: boolean | null; tipo: TipoFirma | null; aprobador: string; onChange: (r: { requiere?: boolean | null; tipo?: TipoFirma | null; aprobador?: string }) => void; permitirSinRegla?: boolean }) {
  const aprobadores = useAprobadores(APROBACION_VISIBLE)
  const sinRegla = permitirSinRegla && requiere === null && tipo === null
  return <>
    {permitirSinRegla && <label className="sdd-check"><input type="checkbox" checked={!sinRegla} onChange={e => onChange(e.target.checked ? { requiere: false, tipo: 'SIN_FIRMA' } : { requiere: null, tipo: null, aprobador: '' })}/>La categoría tiene regla propia (si no, se usa la regla de la carpeta)</label>}
    {!sinRegla && <>
      {APROBACION_VISIBLE && <label className="sdd-check"><input type="checkbox" checked={!!requiere} onChange={e => onChange({ requiere: e.target.checked })}/>Requiere aprobación</label>}
      {APROBACION_VISIBLE && requiere && <label className="sdd-campo"><span>Aprobador asignado *</span><select value={aprobador} onChange={e => onChange({ aprobador: e.target.value })} required><option value="">Elige un aprobador</option>{aprobadores.datos?.results.map(a => <option key={a.id} value={a.id}>{a.nombre_completo}</option>)}</select></label>}
      <label className="sdd-campo"><span>Tipo de firma</span><select value={tipo ?? 'SIN_FIRMA'} onChange={e => onChange({ tipo: e.target.value as TipoFirma })}>{(['SIN_FIRMA', 'FES', 'FEA'] as TipoFirma[]).map(t => <option key={t} value={t}>{TIPOS_FIRMA[t]}</option>)}</select></label>
      {tipo === 'FEA' && <small className="sdd-ayuda"><Icon name="warning" size={12}/> La firma con FEA aún no está disponible: los documentos quedarán «Por firmar» hasta que se defina el método.</small>}
    </>}
  </>
}

const PLANTILLAS: Record<Plantilla, string> = { OFICIO: 'Oficio', MEMORANDUM: 'Memorándum', CONTRATO: 'Contrato (con cabecera institucional)', RESOLUCION: 'Resolución (VISTOS, CONSIDERANDO y RESUELVO)', SIN_FORMATO: 'Sin formato' }

function ModalCategoria({ categoria, onClose, onListo }: { categoria?: Categoria; onClose: () => void; onListo: (advertencias: string[]) => void }) {
  const [nombre, setNombre] = useState(categoria?.nombre ?? '')
  const [descripcion, setDescripcion] = useState(categoria?.descripcion ?? '')
  const [activa, setActiva] = useState(categoria?.activa ?? true)
  const [plantilla, setPlantilla] = useState<Plantilla>(categoria?.plantilla ?? 'SIN_FORMATO')
  const [feaOpcional, setFeaOpcional] = useState(categoria?.fea_opcional ?? false)
  const [regla, setRegla] = useState({ requiere: categoria ? categoria.requiere_aprobacion : false, tipo: categoria ? categoria.tipo_firma : 'SIN_FIRMA' as TipoFirma | null, aprobador: categoria?.aprobador ? String(categoria.aprobador.id) : '' })
  const { ocupado, error, ejecutar } = useAccion()
  const guardar = async (e: FormEvent) => {
    e.preventDefault()
    const json = { nombre, descripcion, activa, plantilla, fea_opcional: regla.tipo === 'FES' && feaOpcional, requiere_aprobacion: regla.requiere, tipo_firma: regla.tipo, aprobador: regla.requiere && regla.aprobador ? Number(regla.aprobador) : null }
    let r: { advertencias: string[] } | null = null
    if (await ejecutar(async () => { r = await api(categoria ? `/categorias/${categoria.id}/` : '/categorias/', { method: categoria ? 'PATCH' : 'POST', json }) })) onListo(r!.advertencias ?? [])
  }
  return <Modal titulo={categoria ? 'Editar categoría' : 'Nueva categoría'} subtitulo="Los cambios aplican a los documentos que se suban desde ahora." onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" form="form-categoria" icon="check" disabled={ocupado}>Guardar</Button></>}>
    <form id="form-categoria" className="sdd-form" onSubmit={guardar}>
      <Alerta>{error}</Alerta>
      <label className="sdd-campo"><span>Nombre *</span><input value={nombre} onChange={e => setNombre(e.target.value)} required/></label>
      <label className="sdd-campo"><span>Descripción</span><input value={descripcion} onChange={e => setDescripcion(e.target.value)}/></label>
      <CamposRegla requiere={regla.requiere} tipo={regla.tipo} aprobador={regla.aprobador} permitirSinRegla onChange={c => setRegla(r => ({ ...r, ...c }))}/>
      {regla.tipo === 'FES' && <label className="sdd-check"><input type="checkbox" checked={feaOpcional} onChange={e => setFeaOpcional(e.target.checked)}/>FEA opcional: quien crea o sube el documento puede elegir firmarlo con FEA</label>}
      <label className="sdd-campo"><span>Plantilla en «Crear archivo»</span><select value={plantilla} onChange={e => setPlantilla(e.target.value as Plantilla)}>{Object.entries(PLANTILLAS).map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select><small className="sdd-ayuda">Diseño del PDF que se genera al redactar un documento de esta categoría.</small></label>
      <label className="sdd-check"><input type="checkbox" checked={activa} onChange={e => setActiva(e.target.checked)}/>Activa (se puede elegir al subir documentos)</label>
    </form>
  </Modal>
}

function ModalHistorial({ categoria, onClose }: { categoria: Categoria; onClose: () => void }) {
  const h = useCarga(() => api<Paginado<Actividad>>(`/categorias/${categoria.id}/historial/`, { query: { por_pagina: 50 } }), [categoria.id])
  return <Modal titulo={`Historial de «${categoria.nombre}»`} onClose={onClose} ancho={720}>
    {h.cargando ? <Cargando/> : h.error ? <Alerta>{h.error}</Alerta> : <div className="sdd-form">{h.datos?.results.map(a => <div className="activity" key={a.secuencia}><Avatar nombre={a.actor}/><div><p><strong>{a.actor}</strong> {accion(a.accion).toLowerCase()}</p><pre className="sdd-json">{JSON.stringify(a.datos, null, 2)}</pre><small>{fechaHora(a.fecha)}</small></div></div>)}</div>}
  </Modal>
}

function ReglasCategoria() {
  const { avisar } = useApp()
  const [modal, setModal] = useState<null | { c?: Categoria }>(null)
  const [historial, setHistorial] = useState<Categoria | null>(null)
  const [advertencias, setAdvertencias] = useState<string[]>([])
  const lista = useCarga(() => api<Paginado<Categoria>>('/categorias/', { query: { por_pagina: 100, orden: 'nombre' } }), [])
  return <section className="panel workflow-rules">
    <div className="rules-note"><Icon name="warning" size={15}/><span>Las reglas por categoría tienen prioridad sobre las de carpeta. Los cambios no afectan a los documentos que ya están en curso.</span><span className="sdd-espacio"/><Button icon="plus" onClick={() => setModal({})}>Nueva categoría</Button></div>
    {advertencias.length > 0 && <Alerta tipo="aviso" onClose={() => setAdvertencias([])}>{advertencias.join(' ')}</Alerta>}
    <div className="rules-row rules-head sdd-sin-aprobacion"><span>Categoría</span><span>Firma</span><span>Última modificación</span><i/></div>
    {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.map(c => <div className="rules-row sdd-sin-aprobacion" key={c.id}>
      <strong><Icon name="tag" size={16}/>{c.nombre}{!c.activa && <Status>Inactiva</Status>}</strong>
      <span>{c.tiene_regla && c.tipo_firma ? TIPOS_FIRMA[c.tipo_firma].replace('Firma electrónica ', '') : 'Según carpeta'}{c.fea_opcional && ' · FEA opcional'}<small className="sdd-ayuda"> {PLANTILLAS[c.plantilla]}</small></span>
      <span>{fechaHora(c.fecha_actualizacion)}</span>
      <span className="sdd-acciones-fila"><button title="Editar" onClick={() => setModal({ c })}><Icon name="edit" size={15}/></button><button title="Historial de cambios" onClick={() => setHistorial(c)}><Icon name="clock" size={15}/></button></span>
    </div>)}
    {modal && <ModalCategoria categoria={modal.c} onClose={() => setModal(null)} onListo={adv => { setModal(null); setAdvertencias(adv); avisar('Categoría guardada.'); lista.recargar() }}/>}
    {historial && <ModalHistorial categoria={historial} onClose={() => setHistorial(null)}/>}
  </section>
}

function ReglaDeCarpeta({ carpeta }: { carpeta: number }) {
  const { avisar } = useApp()
  const estado = useCarga(() => api<ReglaCarpetaEstado>(`/carpetas/${carpeta}/regla/`), [carpeta])
  const [regla, setRegla] = useState<{ requiere: boolean | null; tipo: TipoFirma | null; aprobador: string }>({ requiere: false, tipo: 'SIN_FIRMA', aprobador: '' })
  const { ocupado, error, ejecutar } = useAccion()
  useEffect(() => {
    const p = estado.datos?.propia
    setRegla({ requiere: p?.requiere_aprobacion ?? false, tipo: p?.tipo_firma ?? 'SIN_FIRMA', aprobador: p?.aprobador ? String(p.aprobador.id) : '' })
  }, [estado.datos])
  const guardar = async () => {
    const ok = await ejecutar(async () => { estado.setDatos(await api<ReglaCarpetaEstado>(`/carpetas/${carpeta}/regla/`, { method: 'PUT', json: { requiere_aprobacion: regla.requiere, tipo_firma: regla.tipo, aprobador: regla.requiere && regla.aprobador ? Number(regla.aprobador) : null } })) })
    if (ok) avisar('Regla de la carpeta guardada.')
  }
  const quitar = async () => { if (await ejecutar(() => api(`/carpetas/${carpeta}/regla/`, { method: 'DELETE' }))) { avisar('Regla eliminada.'); estado.recargar() } }
  const e = estado.datos
  if (estado.cargando) return <Cargando/>
  if (estado.error || !e) return <Alerta>{estado.error}</Alerta>
  return <div className="sdd-form sdd-admin-acceso">
    <Alerta>{error}</Alerta>
    <div className="sdd-admin-regla-texto"><Icon name="file" size={15}/><span>Se aplica a los documentos cuya categoría no tiene regla propia (la regla de la categoría prevalece). Las subcarpetas la heredan.</span></div>
    {e.advertencias.map(a => <Alerta tipo="aviso" key={a}>{a}</Alerta>)}
    <Alerta tipo="info">{e.efectiva ? `Regla efectiva: ${TIPOS_FIRMA[e.efectiva.tipo_firma]}${e.heredada_de ? ` (heredada de ${e.heredada_de.nombre})` : ''}.` : 'Sin regla efectiva: las categorías sin regla propia no se pueden subir aquí.'}</Alerta>
    <CamposRegla requiere={regla.requiere} tipo={regla.tipo} aprobador={regla.aprobador} onChange={c => setRegla(r => ({ ...r, ...c }))}/>
    <div className="sdd-acciones"><Button icon="check" onClick={guardar} disabled={ocupado}>Guardar regla propia</Button>{e.propia && <Button variant="secondary" icon="trash" onClick={quitar} disabled={ocupado}>Quitar regla propia</Button>}</div>
  </div>
}

// ------------------------------------------------------------- firmante FEA --
function FirmanteFEA() {
  const { avisar } = useApp()
  const fea = useCarga(() => api<{ actual: Designacion | null; historial: Designacion[] }>('/firmante-fea/'), [])
  const cert = useCarga(() => api<{ actual: CertificadoFEA | null; dias_aviso: number; historial: CertificadoFEA[] }>('/firmante-fea/certificado/'), [])
  const usuarios = useCarga(() => api<Paginado<Usuario>>('/usuarios/', { query: { activo: true, por_pagina: 100, orden: 'nombre' } }), [])
  const [elegido, setElegido] = useState('')
  const [confirmar, setConfirmar] = useState('')
  const [c, setC] = useState({ proveedor: '', fecha_vencimiento: '', numero_serie: '', observaciones: '' })
  const designar = useAccion()
  const registrar = useAccion()

  const enviarDesignacion = async (confirmado = false) => {
    setConfirmar('')
    try {
      await api('/firmante-fea/', { json: { usuario: Number(elegido), confirmar_reasignacion: confirmado } })
      avisar('Firmante FEA designado.'); fea.recargar(); cert.recargar(); setElegido('')
    } catch (e) {
      if (e instanceof ApiError && e.codigo === 'requiere_confirmar_reasignacion') setConfirmar(e.message)
      else designar.setError(mensajeDe(e))
    }
  }
  const revocar = async () => {
    if (!window.confirm('¿Revocar al Firmante FEA? Los documentos FEA pendientes quedarán sin firmante.')) return
    if (await designar.ejecutar(() => api('/firmante-fea/', { method: 'DELETE', json: { motivo: 'Revocación desde la administración' } }))) { avisar('Firmante FEA revocado.'); fea.recargar(); cert.recargar() }
  }
  const guardarCert = async (e: FormEvent) => {
    e.preventDefault()
    if (await registrar.ejecutar(() => api('/firmante-fea/certificado/', { json: c }))) { avisar('Certificado registrado.'); setC({ proveedor: '', fecha_vencimiento: '', numero_serie: '', observaciones: '' }); cert.recargar() }
  }
  const actual = fea.datos?.actual
  const certActual = cert.datos?.actual
  return <div className="sdd-grid-2">
    <section className="panel sdd-panel">
      <h2>Firmante FEA designado</h2><p className="sdd-ayuda">Una sola persona firma los documentos que exigen FEA (RN-09). Al designarla, su perfil pasa a Firmante FEA; quien lo tenía antes queda como Firmante FES. Los administradores no firman.</p>
      {fea.cargando ? <Cargando/> : fea.error ? <Alerta>{fea.error}</Alerta> : <>
        {actual ? <div className="signer-identity"><span>Actual</span><div><Avatar nombre={actual.usuario.nombre_completo} id={actual.usuario.id}/><div><strong>{actual.usuario.nombre_completo}</strong><small>{actual.usuario.email} · desde {fecha(actual.desde)}</small></div><Button variant="ghost" onClick={revocar}>Revocar</Button></div></div> : <Alerta tipo="aviso">No hay un Firmante FEA designado.</Alerta>}
        <Alerta onClose={() => designar.setError('')}>{designar.error}</Alerta>
        {confirmar && <Alerta tipo="aviso">{confirmar} <button className="sdd-enlace" onClick={() => enviarDesignacion(true)}>Confirmar reasignación</button></Alerta>}
        <div className="sdd-acciones"><select className="sdd-select" value={elegido} onChange={e => setElegido(e.target.value)}><option value="">Designar a...</option>{usuarios.datos?.results.filter(u => u.id !== actual?.usuario.id && u.rol !== 'ADMIN').map(u => <option key={u.id} value={u.id}>{u.nombre_completo} · {u.email}</option>)}</select><Button onClick={() => enviarDesignacion()} disabled={!elegido}>Designar</Button></div>
        {fea.datos && fea.datos.historial.length > 1 && <><h3 className="sdd-subtitulo">Historial</h3>{fea.datos.historial.map(h => <p className="sdd-ayuda" key={h.id}>{h.usuario.nombre_completo}: {fecha(h.desde)} → {h.hasta ? fecha(h.hasta) : 'vigente'}{h.motivo_revocacion && ` · ${h.motivo_revocacion}`}</p>)}</>}
      </>}
    </section>
    <section className="panel sdd-panel">
      <h2>Certificado del Firmante FEA</h2><p className="sdd-ayuda">Se avisa a los administradores y al Firmante FEA {cert.datos?.dias_aviso ?? 30} días antes de su vencimiento (HU-32).</p>
      {cert.cargando ? <Cargando/> : cert.error ? <Alerta>{cert.error}</Alerta> : <>
        {certActual ? <div className="sdd-cert"><Status>{certActual.estado === 'ACTIVO' ? 'Activo' : certActual.estado === 'POR_VENCER' ? 'Por vencer' : 'Vencido'}</Status><strong>{certActual.proveedor}</strong><small>Titular: {certActual.titular.nombre_completo} · Vence el {fecha(certActual.fecha_vencimiento)} ({certActual.dias_restantes} días){certActual.numero_serie && ` · N.º ${certActual.numero_serie}`}</small></div> : <Alerta tipo="aviso">{actual ? 'No hay un certificado registrado: no se podrá firmar con FEA.' : 'Primero designa al Firmante FEA.'}</Alerta>}
        {actual && <form className="sdd-form" onSubmit={guardarCert}>
          <h3 className="sdd-subtitulo">{certActual ? 'Renovar certificado' : 'Registrar certificado'}</h3>
          <Alerta onClose={() => registrar.setError('')}>{registrar.error}</Alerta>
          <div className="sdd-fila"><label className="sdd-campo"><span>Proveedor *</span><input value={c.proveedor} onChange={e => setC({ ...c, proveedor: e.target.value })} required/></label><label className="sdd-campo"><span>Vencimiento *</span><input type="date" value={c.fecha_vencimiento} onChange={e => setC({ ...c, fecha_vencimiento: e.target.value })} required/></label></div>
          <div className="sdd-fila"><label className="sdd-campo"><span>N.º de serie</span><input value={c.numero_serie} onChange={e => setC({ ...c, numero_serie: e.target.value })}/></label><label className="sdd-campo"><span>Observaciones</span><input value={c.observaciones} onChange={e => setC({ ...c, observaciones: e.target.value })}/></label></div>
          <div className="sdd-acciones"><Button type="submit" icon="check" disabled={registrar.ocupado}>Registrar</Button></div>
        </form>}
        {cert.datos && cert.datos.historial.length > 1 && <><h3 className="sdd-subtitulo">Historial</h3>{cert.datos.historial.map(h => <p className="sdd-ayuda" key={h.id}>{h.proveedor} · vence {fecha(h.fecha_vencimiento)} · {h.titular.nombre_completo}{h.vigente ? ' · vigente' : ` · reemplazado ${fecha(h.fecha_reemplazo)}`}</p>)}</>}
      </>}
    </section>
  </div>
}

// ------------------------------------------------------------ verificar firma --
// Solo administradores (S-141): busca una firma por el código impreso en el timbre / pie del PDF.
function VerificarFirma() {
  const { abrirDocumento } = useApp()
  const [codigo, setCodigo] = useState('')
  const [res, setRes] = useState<VerificacionFirma | null>(null)
  const [noExiste, setNoExiste] = useState('')
  const { ocupado, error, setError, ejecutar } = useAccion()
  const buscar = (e: FormEvent) => {
    e.preventDefault()
    const limpio = codigo.trim().toUpperCase()
    if (!limpio) return
    setRes(null); setNoExiste('')
    void ejecutar(async () => {
      try { setRes(await api<VerificacionFirma>(`/firmas/verificar/${encodeURIComponent(limpio)}/`)) }
      catch (err) { if (err instanceof ApiError && err.status === 404) setNoExiste(limpio); else setError(mensajeDe(err)) }
    })
  }
  return <section className="panel sdd-verificar">
    <div className="matrix-head"><div><h2>Verificar firma</h2><p>Escribe el código de verificación impreso en el timbre o en el pie del documento firmado (por ejemplo SDD-7K4M-Q9PX-2RTB). Se comprueba que la firma exista y que el archivo no haya sido alterado.</p></div></div>
    <form className="sdd-verificar-form" onSubmit={buscar}>
      <input className="sdd-input" value={codigo} onChange={e => setCodigo(e.target.value)} placeholder="SDD-XXXX-XXXX-XXXX" maxLength={40} autoComplete="off" spellCheck={false} aria-label="Código de verificación"/>
      <Button type="submit" icon="search" disabled={ocupado || !codigo.trim()}>{ocupado ? 'Verificando...' : 'Verificar'}</Button>
    </form>
    <Alerta>{error}</Alerta>
    {noExiste && <div className="sdd-verificar-resultado malo"><Icon name="warning" size={22}/><div><strong>No existe una firma con el código {noExiste}</strong><small>Revisa que esté bien escrito. Si lo está, el documento no fue firmado en este sistema.</small></div></div>}
    {res && <div className={`sdd-verificar-resultado ${res.integro ? 'bueno' : 'malo'}`}>
      <Icon name={res.integro ? 'check' : 'warning'} size={22}/>
      <div>
        <strong>{res.integro ? 'Firma válida: el documento no ha sido alterado' : 'Atención: el archivo firmado fue ALTERADO'}</strong>
        <dl>
          <dt>Documento</dt><dd><button type="button" className="sdd-enlace" onClick={() => abrirDocumento(res.documento.id)}>{res.documento.titulo}</button> <small>(carpeta {res.documento.carpeta}, versión {res.version})</small></dd>
          <dt>Firmado por</dt><dd>{res.firmante}{res.cargo_firmante && <small> · {res.cargo_firmante}</small>}</dd>
          <dt>Fecha y hora</dt><dd>{fechaHora(res.fecha_firma)}</dd>
          <dt>Tipo de firma</dt><dd>{res.tipo_firma}</dd>
          <dt>Código</dt><dd><code>{res.codigo_verificacion}</code></dd>
        </dl>
        <small>Verificado {fechaHora(res.verificado_en)}. La consulta queda en el registro de actividad.</small>
      </div>
    </div>}
  </section>
}
