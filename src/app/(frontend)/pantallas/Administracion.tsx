'use client'

import { FormEvent, ReactNode, useEffect, useMemo, useState } from 'react'
import { api, ApiError, mensajeDe } from '../lib/api'
import { accion, APROBACION_VISIBLE, fecha, fechaHora, haceCuanto, NIVELES, TIPOS_FIRMA } from '../lib/textos'
import { ROLES } from '../lib/tipos'
import type { Actividad, Area, Carpeta, Categoria, CertificadoFEA, Designacion, FilaMatriz, NivelAcceso, Paginado, ReglaCarpetaEstado, Rol, TipoFirma, Usuario, UsuarioDirectorio, VerificacionFirma } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Avatar, Button, Cargando, Icon, Modal, PageTitle, Paginacion, Status, useAccion, useCarga } from '../ui'
import { rutaCarpeta } from './Documentos'

export type Tab = 'Usuarios' | 'Áreas' | 'Permisos por carpeta' | 'Reglas por categoría' | 'Reglas por carpeta' | 'Firmante FEA' | 'Verificar firma'

export function Administracion() {
  const { ruta } = useApp()
  const [tab, setTab] = useState<Tab>((ruta.seccion as Tab) || 'Usuarios')
  const tabs: Tab[] = ['Usuarios', 'Áreas', 'Permisos por carpeta', 'Reglas por categoría', 'Reglas por carpeta', 'Firmante FEA', 'Verificar firma']
  return <div className="page admin-page">
    <PageTitle title="Administración" description="Gestiona usuarios, áreas, permisos, reglas de firma y el Firmante FEA."/>
    <div className="admin-tabs">{tabs.map(x => <button className={tab === x ? 'active' : ''} onClick={() => setTab(x)} key={x}>{x}</button>)}</div>
    {tab === 'Usuarios' && <Usuarios/>}
    {tab === 'Áreas' && <Areas/>}
    {tab === 'Permisos por carpeta' && <Permisos/>}
    {tab === 'Reglas por categoría' && <ReglasCategoria/>}
    {tab === 'Reglas por carpeta' && <ReglasCarpeta/>}
    {tab === 'Firmante FEA' && <FirmanteFEA/>}
    {tab === 'Verificar firma' && <VerificarFirma/>}
  </div>
}

// ------------------------------------------------------------------ usuarios --
function useAreas(soloActivas = false) {
  return useCarga(() => api<Paginado<Area>>('/areas/', { query: { por_pagina: 100, ...(soloActivas ? { activa: true } : {}) } }), [soloActivas])
}

function ModalUsuario({ usuario, onClose, onListo }: { usuario?: Usuario; onClose: () => void; onListo: () => void }) {
  const [d, setD] = useState({ email: usuario?.email ?? '', nombre: usuario?.nombre ?? '', apellidos: usuario?.apellidos ?? '', cargo: usuario?.cargo ?? '', rol: usuario?.rol ?? 'USUARIO' as Rol, area: usuario?.area ? String(usuario.area.id) : '', password_temporal: '' })
  const [confirmar, setConfirmar] = useState('')
  const areas = useAreas(true)
  const { ocupado, error, setError, ejecutar } = useAccion()
  const set = (k: keyof typeof d, v: string) => { setConfirmar(''); setD(x => ({ ...x, [k]: v })) }
  const guardar = async (confirmado = false) => {
    const { password_temporal, area, ...resto } = d
    const json = { ...resto, area: area ? Number(area) : null, ...(confirmado ? { confirmar_reasignacion: true } : {}) }
    try {
      await (usuario ? api(`/usuarios/${usuario.id}/`, { method: 'PATCH', json }) : api('/usuarios/', { json: { ...json, password_temporal } }))
      onListo()
    } catch (e) {
      if (e instanceof ApiError && e.codigo === 'requiere_confirmar_reasignacion') setConfirmar(e.message)
      else setError(mensajeDe(e))
    }
  }
  const enviar = (e: FormEvent) => { e.preventDefault(); void ejecutar(() => guardar()) }
  const perfil = ROLES.find(r => r.valor === d.rol)
  return <Modal titulo={usuario ? 'Editar usuario' : 'Añadir usuario'} subtitulo={usuario?.email} onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" form="form-usuario" icon="check" disabled={ocupado}>Guardar</Button></>}>
    <form id="form-usuario" className="sdd-form" onSubmit={enviar}>
      <Alerta>{error}</Alerta>
      {confirmar && <Alerta tipo="aviso">{confirmar} La persona anterior pasará a ser Firmante FES. <button type="button" className="sdd-enlace" onClick={() => void ejecutar(() => guardar(true))}>Confirmar reasignación</button></Alerta>}
      <label className="sdd-campo"><span>Correo *</span><input type="email" value={d.email} onChange={e => set('email', e.target.value)} required/></label>
      <div className="sdd-fila"><label className="sdd-campo"><span>Nombre *</span><input value={d.nombre} onChange={e => set('nombre', e.target.value)} required/></label><label className="sdd-campo"><span>Apellidos</span><input value={d.apellidos} onChange={e => set('apellidos', e.target.value)}/></label></div>
      <label className="sdd-campo"><span>Cargo</span><input value={d.cargo} onChange={e => set('cargo', e.target.value)} maxLength={160} placeholder="Ej.: Secretario General"/><small className="sdd-ayuda">Aparece en el timbre cuando esta persona firma un documento.</small></label>
      <div className="sdd-fila">
        <label className="sdd-campo"><span>Perfil *</span><select value={d.rol} onChange={e => set('rol', e.target.value)}>{ROLES.map(r => <option key={r.valor} value={r.valor}>{r.etiqueta}</option>)}</select></label>
        <label className="sdd-campo"><span>Área</span><select value={d.area} onChange={e => set('area', e.target.value)}><option value="">Sin área</option>{areas.datos?.results.map(a => <option key={a.id} value={a.id}>{a.nombre}</option>)}{usuario?.area && !areas.datos?.results.some(a => a.id === usuario.area?.id) && <option value={usuario.area.id}>{usuario.area.nombre} (desactivada)</option>}</select></label>
      </div>
      {perfil && <small className="sdd-ayuda"><Icon name="shield" size={12}/> {perfil.descripcion}</small>}
      {!usuario && <label className="sdd-campo"><span>Contraseña temporal *</span><input type="text" value={d.password_temporal} onChange={e => set('password_temporal', e.target.value)} required minLength={10}/><small className="sdd-ayuda">La persona deberá cambiarla al iniciar sesión. Entrégasela por un canal seguro.</small></label>}
      <small className="sdd-ayuda"><Icon name="lock" size={12}/> Todos los perfiles inician sesión con un código que llega a su correo.</small>
    </form>
  </Modal>
}

function ModalAccionUsuario({ usuario, tipo, onClose, onListo }: { usuario: Usuario; tipo: 'desactivar' | 'activar' | 'password'; onClose: () => void; onListo: () => void }) {
  const [valor, setValor] = useState('')
  const { ocupado, error, ejecutar } = useAccion()
  const textos = { desactivar: ['Desactivar usuario', 'Motivo (opcional)'], activar: ['Activar usuario', 'Motivo (opcional)'], password: ['Restablecer contraseña', 'Contraseña temporal nueva'] }[tipo]
  const enviar = async () => {
    const ruta = { desactivar: 'desactivar', activar: 'activar', password: 'restablecer-password' }[tipo]
    if (await ejecutar(() => api(`/usuarios/${usuario.id}/${ruta}/`, { json: tipo === 'password' ? { password_temporal: valor } : { motivo: valor } }))) onListo()
  }
  return <Modal titulo={textos[0]} subtitulo={`${usuario.nombre_completo} · ${usuario.email}`} onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button variant={tipo === 'desactivar' ? 'danger' : 'primary'} onClick={enviar} disabled={ocupado || (tipo === 'password' && valor.length < 10)}>Confirmar</Button></>}>
    <div className="sdd-form"><Alerta>{error}</Alerta>
      <label className="sdd-campo"><span>{textos[1]}</span><input value={valor} onChange={e => setValor(e.target.value)} autoFocus/></label></div>
  </Modal>
}

function FiltrosUsuarios({ entrada, setEntrada, onBuscar, rol, setRol, area, setArea, children }: { entrada: string; setEntrada: (v: string) => void; onBuscar: () => void; rol: string; setRol: (v: string) => void; area: string; setArea: (v: string) => void; children?: ReactNode }) {
  const areas = useAreas()
  return <div className="admin-toolbar"><form className="mini-search" onSubmit={e => { e.preventDefault(); onBuscar() }}><Icon name="search"/><input value={entrada} onChange={e => setEntrada(e.target.value)} placeholder="Buscar por nombre, correo o área"/></form>
    <select className="sdd-select" value={rol} onChange={e => setRol(e.target.value)}><option value="">Todos los perfiles</option>{ROLES.map(r => <option key={r.valor} value={r.valor}>{r.etiqueta}</option>)}</select>
    <select className="sdd-select" value={area} onChange={e => setArea(e.target.value)}><option value="">Todas las áreas</option>{areas.datos?.results.map(a => <option key={a.id} value={a.id}>{a.nombre}</option>)}</select>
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
  return <section className="panel admin-table permission-users">
    <FiltrosUsuarios entrada={entrada} setEntrada={setEntrada} onBuscar={() => { setBuscar(entrada); setPagina(1) }} rol={rol} setRol={v => { setRol(v); setPagina(1) }} area={area} setArea={v => { setArea(v); setPagina(1) }}>
      <span className="sdd-espacio"/><Button icon="plus" onClick={() => setModal({})}>Añadir usuario</Button>
    </FiltrosUsuarios>
    <div className="admin-row permission-head sdd-fila-usuario sdd-perfiles"><span>Usuario</span><span>Perfil</span><span>Área</span><span>Estado</span><span>Último acceso</span><span>Acciones</span></div>
    {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.map(u => <div className="admin-row permission-row sdd-fila-usuario sdd-perfiles" key={u.id}>
      <span className="admin-user"><Avatar nombre={u.nombre_completo} id={u.id}/><span><strong>{u.nombre_completo}</strong><small>{u.cargo ? `${u.cargo} · ` : ''}{u.email}</small></span></span>
      <span className={`role-badge sdd-perfil ${u.rol.toLowerCase()}`}>{u.rol_etiqueta}</span>
      <span>{u.area?.nombre ?? <i className="sdd-ayuda">Sin área</i>}</span>
      <span className={u.activo ? 'active-user' : 'sdd-inactivo'}><i/>{u.activo ? 'Activo' : 'Inactivo'}</span>
      <span>{haceCuanto(u.ultimo_acceso)}</span>
      <span className="sdd-acciones-fila">
        <button title="Editar" onClick={() => setModal({ u })}><Icon name="edit" size={15}/></button>
        <button title="Restablecer contraseña" onClick={() => setAccionU({ u, tipo: 'password' })}><Icon name="key" size={15}/></button>
        {u.id !== yo.id && <button title={u.activo ? 'Desactivar' : 'Activar'} onClick={() => setAccionU({ u, tipo: u.activo ? 'desactivar' : 'activar' })}><Icon name={u.activo ? 'close' : 'check'} size={15}/></button>}
      </span>
    </div>)}
    <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={25} onCambio={setPagina} etiqueta="usuarios"/>
    {modal && <ModalUsuario usuario={modal.u} onClose={() => setModal(null)} onListo={() => { setModal(null); avisar('Usuario guardado.'); lista.recargar() }}/>}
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
        <span>{u.area?.nombre ?? <i className="sdd-ayuda">Sin área</i>}</span>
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
  const [editando, setEditando] = useState<{ id: number; nombre: string } | null>(null)
  const { ocupado, error, setError, ejecutar } = useAccion()
  const crear = async (e: FormEvent) => {
    e.preventDefault()
    if (await ejecutar(() => api('/areas/', { json: { nombre } }))) { setNombre(''); avisar('Área creada.'); lista.recargar() }
  }
  const actualizar = async (id: number, json: { nombre?: string; activa?: boolean }) => {
    if (await ejecutar(() => api(`/areas/${id}/`, { method: 'PATCH', json }))) { setEditando(null); avisar('Área actualizada.'); lista.recargar() }
  }
  return <section className="panel admin-table">
    <form className="admin-toolbar" onSubmit={crear}><input className="sdd-input" value={nombre} onChange={e => setNombre(e.target.value)} placeholder="Nombre de la nueva área" required/><Button type="submit" icon="plus" disabled={ocupado || !nombre.trim()}>Crear área</Button></form>
    <Alerta onClose={() => setError('')}>{error}</Alerta>
    <div className="admin-row permission-head sdd-fila-area"><span>Área</span><span>Usuarios activos</span><span>Estado</span><span>Acciones</span></div>
    {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : lista.datos?.results.length === 0 ? <p className="sdd-vacio">Aún no hay áreas.</p> : lista.datos?.results.map(a => <div className="admin-row permission-row sdd-fila-area" key={a.id}>
      {editando?.id === a.id
        ? <form className="sdd-acciones" onSubmit={e => { e.preventDefault(); void actualizar(a.id, { nombre: editando.nombre }) }}><input className="sdd-input" autoFocus value={editando.nombre} onChange={e => setEditando({ id: a.id, nombre: e.target.value })}/><Button type="submit" icon="check" disabled={ocupado}>Guardar</Button><Button variant="ghost" onClick={() => setEditando(null)}>Cancelar</Button></form>
        : <strong className="admin-user"><Icon name="tag" size={16}/>{a.nombre}</strong>}
      <span>{a.usuarios}</span>
      <span className={a.activa ? 'active-user' : 'sdd-inactivo'}><i/>{a.activa ? 'Activa' : 'Desactivada'}</span>
      <span className="sdd-acciones-fila">
        <button title="Renombrar" onClick={() => setEditando({ id: a.id, nombre: a.nombre })}><Icon name="edit" size={15}/></button>
        <button title={a.activa ? 'Desactivar (no se podrá asignar a nuevas personas)' : 'Activar'} onClick={() => void actualizar(a.id, { activa: !a.activa })}><Icon name={a.activa ? 'close' : 'check'} size={15}/></button>
      </span>
    </div>)}
  </section>
}

// ----------------------------------------------------------------- permisos --
function SelectorCarpeta({ valor, onChange }: { valor: string; onChange: (v: string) => void }) {
  const carpetas = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  const opciones = useMemo(() => (carpetas.datos ?? []).map(c => ({ id: c.id, nombre: rutaCarpeta(carpetas.datos ?? [], c.id) })).sort((a, b) => a.nombre.localeCompare(b.nombre)), [carpetas.datos])
  useEffect(() => { if (!valor && opciones[0]) onChange(String(opciones[0].id)) }, [opciones, valor, onChange])
  return <select className="sdd-select" value={valor} onChange={e => onChange(e.target.value)}>{opciones.length === 0 && <option value="">No hay carpetas</option>}{opciones.map(c => <option key={c.id} value={c.id}>{c.nombre}</option>)}</select>
}

function Permisos() {
  const { avisar } = useApp()
  const [carpeta, setCarpeta] = useState('')
  const [cambios, setCambios] = useState<Record<number, NivelAcceso | null>>({})
  const [motivo, setMotivo] = useState('')
  const matriz = useCarga(async () => carpeta ? api<FilaMatriz[]>(`/carpetas/${carpeta}/matriz/`) : [], [carpeta])
  const arbol = useCarga(() => api<Carpeta[]>('/carpetas/arbol/'), [])
  // En una carpeta principal no hay nada que heredar: «sin permiso propio» equivale a Sin acceso,
  // así que esa opción se llama «Sin acceso» y no se ofrece además el Sin acceso explícito.
  const principal = arbol.datos?.find(c => String(c.id) === carpeta)?.padre === null
  const niveles = (Object.keys(NIVELES) as NivelAcceso[]).filter(n => !(principal && n === 'SIN_ACCESO'))
  const { ocupado, error, ejecutar } = useAccion()
  useEffect(() => setCambios({}), [carpeta])
  const guardar = async () => {
    const lista = Object.entries(cambios).map(([usuario, nivel]) => ({ usuario: Number(usuario), nivel }))
    const ok = await ejecutar(async () => { matriz.setDatos(await api<FilaMatriz[]>(`/carpetas/${carpeta}/permisos/`, { method: 'PUT', json: { cambios: lista, motivo } })) })
    if (ok) { setCambios({}); setMotivo(''); avisar('Permisos guardados.') }
  }
  return <section className="panel matrix">
    <div className="matrix-head"><div><h2>Matriz de permisos</h2><p>Define el nivel de acceso de cada persona. En las subcarpetas, «Heredar» toma el permiso de la carpeta superior; en las carpetas principales la opción equivalente es «Sin acceso». Los administradores tienen acceso total.</p></div>
      <div className="sdd-acciones"><SelectorCarpeta valor={carpeta} onChange={setCarpeta}/><Button onClick={guardar} disabled={ocupado || !Object.keys(cambios).length}>Guardar cambios</Button></div></div>
    <Alerta>{error}</Alerta>
    {Object.keys(cambios).length > 0 && <div className="sdd-franja"><input className="sdd-input" value={motivo} onChange={e => setMotivo(e.target.value)} placeholder="Motivo del cambio (opcional, queda en la auditoría)"/></div>}
    <div className="matrix-row head sdd-matriz"><span>Persona</span><span>Permiso propio en esta carpeta</span><span>Acceso efectivo</span></div>
    {matriz.cargando ? <Cargando/> : matriz.error ? <Alerta>{matriz.error}</Alerta> : matriz.datos?.map(f => {
      const actual = f.usuario.id in cambios ? cambios[f.usuario.id] : f.nivel_explicito
      const valor = principal && actual === 'SIN_ACCESO' ? null : actual
      return <div className="matrix-row sdd-matriz" key={f.usuario.id}>
        <strong><Avatar nombre={f.usuario.nombre_completo} id={f.usuario.id}/>{f.usuario.nombre_completo}<small>{f.usuario.email}</small></strong>
        {f.por_rol_administrador ? <span className="sdd-ayuda">Administrador (acceso total)</span> :
          <select value={valor ?? ''} onChange={e => setCambios(c => ({ ...c, [f.usuario.id]: (e.target.value || null) as NivelAcceso | null }))}><option value="">{principal ? 'Sin acceso' : 'Heredar'}</option>{niveles.map(n => <option key={n} value={n}>{NIVELES[n]}</option>)}</select>}
        <span>{NIVELES[f.nivel_efectivo]}{f.heredado_de && <small> · heredado de {f.heredado_de.nombre}</small>}</span>
      </div>
    })}
  </section>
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

function ModalCategoria({ categoria, onClose, onListo }: { categoria?: Categoria; onClose: () => void; onListo: (advertencias: string[]) => void }) {
  const [nombre, setNombre] = useState(categoria?.nombre ?? '')
  const [descripcion, setDescripcion] = useState(categoria?.descripcion ?? '')
  const [activa, setActiva] = useState(categoria?.activa ?? true)
  const [regla, setRegla] = useState({ requiere: categoria ? categoria.requiere_aprobacion : false, tipo: categoria ? categoria.tipo_firma : 'SIN_FIRMA' as TipoFirma | null, aprobador: categoria?.aprobador ? String(categoria.aprobador.id) : '' })
  const { ocupado, error, ejecutar } = useAccion()
  const guardar = async (e: FormEvent) => {
    e.preventDefault()
    const json = { nombre, descripcion, activa, requiere_aprobacion: regla.requiere, tipo_firma: regla.tipo, aprobador: regla.requiere && regla.aprobador ? Number(regla.aprobador) : null }
    let r: { advertencias: string[] } | null = null
    if (await ejecutar(async () => { r = await api(categoria ? `/categorias/${categoria.id}/` : '/categorias/', { method: categoria ? 'PATCH' : 'POST', json }) })) onListo(r!.advertencias ?? [])
  }
  return <Modal titulo={categoria ? 'Editar categoría' : 'Nueva categoría'} subtitulo="Los cambios aplican a los documentos que se suban desde ahora." onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" form="form-categoria" icon="check" disabled={ocupado}>Guardar</Button></>}>
    <form id="form-categoria" className="sdd-form" onSubmit={guardar}>
      <Alerta>{error}</Alerta>
      <label className="sdd-campo"><span>Nombre *</span><input value={nombre} onChange={e => setNombre(e.target.value)} required/></label>
      <label className="sdd-campo"><span>Descripción</span><input value={descripcion} onChange={e => setDescripcion(e.target.value)}/></label>
      <CamposRegla requiere={regla.requiere} tipo={regla.tipo} aprobador={regla.aprobador} permitirSinRegla onChange={c => setRegla(r => ({ ...r, ...c }))}/>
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
      <span>{c.tiene_regla && c.tipo_firma ? TIPOS_FIRMA[c.tipo_firma].replace('Firma electrónica ', '') : 'Según carpeta'}</span>
      <span>{fechaHora(c.fecha_actualizacion)}</span>
      <span className="sdd-acciones-fila"><button title="Editar" onClick={() => setModal({ c })}><Icon name="edit" size={15}/></button><button title="Historial de cambios" onClick={() => setHistorial(c)}><Icon name="clock" size={15}/></button></span>
    </div>)}
    {modal && <ModalCategoria categoria={modal.c} onClose={() => setModal(null)} onListo={adv => { setModal(null); setAdvertencias(adv); avisar('Categoría guardada.'); lista.recargar() }}/>}
    {historial && <ModalHistorial categoria={historial} onClose={() => setHistorial(null)}/>}
  </section>
}

function ReglasCarpeta() {
  const { avisar } = useApp()
  const [carpeta, setCarpeta] = useState('')
  const estado = useCarga(async () => carpeta ? api<ReglaCarpetaEstado>(`/carpetas/${carpeta}/regla/`) : null, [carpeta])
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
  return <section className="panel sdd-panel">
    <div className="matrix-head"><div><h2>Regla por defecto de la carpeta</h2><p>Se aplica a las categorías sin regla propia. Las subcarpetas la heredan.</p></div><SelectorCarpeta valor={carpeta} onChange={setCarpeta}/></div>
    {estado.cargando ? <Cargando/> : estado.error ? <Alerta>{estado.error}</Alerta> : e && <div className="sdd-form">
      <Alerta>{error}</Alerta>
      {e.advertencias.map(a => <Alerta tipo="aviso" key={a}>{a}</Alerta>)}
      <Alerta tipo="info">{e.efectiva ? `Regla efectiva: ${TIPOS_FIRMA[e.efectiva.tipo_firma]}${e.heredada_de ? ` (heredada de ${e.heredada_de.nombre})` : ''}.` : 'Sin regla efectiva: se usa la regla por defecto del sistema.'} {e.nota}</Alerta>
      <CamposRegla requiere={regla.requiere} tipo={regla.tipo} aprobador={regla.aprobador} onChange={c => setRegla(r => ({ ...r, ...c }))}/>
      <div className="sdd-acciones"><Button onClick={guardar} disabled={ocupado || !carpeta}>Guardar regla propia</Button>{e.propia && <Button variant="ghost" icon="trash" onClick={quitar} disabled={ocupado}>Quitar regla propia</Button>}</div>
    </div>}
  </section>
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
