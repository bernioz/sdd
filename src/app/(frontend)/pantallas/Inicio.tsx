'use client'

import { api } from '../lib/api'
import { APROBACION_VISIBLE, colorTipo, fecha, haceCuanto } from '../lib/textos'
import type { DocumentoLista, Paginado, Pendiente, PorFirmar } from '../lib/tipos'
import { esAdmin, esFirmante, useApp } from '../contexto'
import { Alerta, Avatar, Cargando, FileMark, Icon, IconName, PageTitle, PanelHead, Status, useCarga } from '../ui'

function Metric({ icon, label, value, detail, tone, onClick }: { icon: IconName; label: string; value: string | number; detail: string; tone: string; onClick?: () => void }) {
  return <button className="metric panel sdd-metric" onClick={onClick} disabled={!onClick}><div className={`metric-icon ${tone}`}><Icon name={icon}/></div><div><span>{label}</span><strong>{value}</strong><small className={tone}>{detail}</small></div></button>
}

const saludo = () => { const h = new Date().getHours(); return h < 12 ? 'Buenos días' : h < 20 ? 'Buenas tardes' : 'Buenas noches' }

export function Inicio() {
  const { usuario, ir, abrirDocumento, panel } = useApp()
  const firmante = esFirmante(usuario)
  const aprobador = APROBACION_VISIBLE && (usuario.es_aprobador || esAdmin(usuario))
  const recientes = useCarga(() => api<Paginado<DocumentoLista>>('/documentos/', { query: { orden: '-fecha_actualizacion', por_pagina: 5 } }), [])
  const porVencer = useCarga(() => api<Paginado<DocumentoLista>>('/documentos/', { query: { por_vencer: true, orden: 'fecha_vencimiento', por_pagina: 4 } }), [])
  const pendientes = useCarga(async () => {
    if (firmante) {  // S-148: primero lo que espera su revisión, luego lo aprobado que espera su firma
      const [rev, fir] = await Promise.all([
        api<Paginado<Pendiente>>('/aprobaciones/pendientes/', { query: { por_pagina: 4 } }),
        api<Paginado<PorFirmar>>('/firmas/pendientes/', { query: { por_pagina: 4 } }),
      ])
      return { tipo: 'firma' as const, filas: [...rev.results.map(p => ({ ...p, etapa: 'Por revisar' })), ...fir.results.map(p => ({ ...p, etapa: 'Por firmar' }))].slice(0, 4) }
    }
    if (aprobador) return { tipo: 'aprobacion' as const, filas: (await api<Paginado<Pendiente>>('/aprobaciones/pendientes/', { query: { por_pagina: 4 } })).results.map(p => ({ ...p, etapa: '' })) }
    return null
  }, [firmante, aprobador])

  const hoy = new Intl.DateTimeFormat('es-CL', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date())
  const cert = panel?.certificado_fea

  return <div className="page dashboard">
    <PageTitle eyebrow={hoy.charAt(0).toUpperCase() + hoy.slice(1)} title={`${saludo()}, ${usuario.nombre}`} description="Aquí tienes un resumen de la actividad documental que te corresponde."/>
    {cert?.destacado && <Alerta tipo="aviso"><strong>Certificado FEA:</strong> {cert.mensaje}{cert.fecha_vencimiento && ` Vence el ${fecha(cert.fecha_vencimiento)}.`}{esAdmin(usuario) && <> <button className="sdd-enlace" onClick={() => ir('administracion')}>Ir a Administración</button></>}</Alerta>}
    <div className="metrics">
      <Metric icon="file" label="Documentos visibles" value={recientes.datos?.count ?? '—'} detail="Según tus permisos" tone="blue" onClick={() => ir('documentos')}/>
      {APROBACION_VISIBLE && <Metric icon="clock" label="Pendientes de aprobación" value={panel?.por_aprobar ?? '—'} detail={panel?.por_aprobar == null ? 'No eres aprobador' : 'Esperan una decisión'} tone="amber" onClick={panel?.por_aprobar != null ? () => ir('aprobaciones') : undefined}/>}
      {firmante && <Metric icon="clock" label="Por revisar" value={panel?.por_aprobar ?? '—'} detail="Esperan tu aprobación" tone="amber" onClick={() => ir('por-firmar', { seccion: 'revisar' })}/>}
      {firmante && <Metric icon="shield" label="Pendientes de firma" value={panel?.por_firmar ?? '—'} detail="Aprobados, listos para firmar" tone="green" onClick={() => ir('por-firmar', { seccion: 'firmar' })}/>}
      <Metric icon="calendar" label="Próximos a vencer" value={panel?.por_vencer ?? '—'} detail={`En los próximos ${panel?.dias_por_vencer ?? 30} días · ${panel?.vencidos ?? 0} vencidos`} tone="red"/>
    </div>
    <div className="dashboard-grid">
      <section className="panel recent-panel">
        <PanelHead title="Documentos recientes" action={<button onClick={() => ir('documentos')}>Ver todos <Icon name="arrow" size={15}/></button>}/>
        {recientes.cargando ? <Cargando/> : recientes.error ? <Alerta>{recientes.error}</Alerta> : <div className="recent-list">
          {recientes.datos?.results.length === 0 && <p className="sdd-vacio">Aún no hay documentos. <button className="sdd-enlace" onClick={() => ir('subir')}>Sube el primero</button>.</p>}
          {recientes.datos?.results.map(d => <button className="recent-row" key={d.id} onClick={() => abrirDocumento(d.id)}>
            <FileMark type={d.tipo} color={colorTipo(d.tipo)}/><div className="doc-main"><strong>{d.titulo}{d.firmado && <Icon name="lock" size={12} className="signed-lock"/>}</strong><small>Modificado {haceCuanto(d.fecha_actualizacion)}</small></div>
            <div className="owner"><Avatar nombre={d.propietario.nombre_completo} id={d.propietario.id}/><span>{d.propietario.nombre_completo}</span></div><Status>{d.estado}</Status><Icon name="chevron" size={16}/>
          </button>)}
        </div>}
      </section>
      <div className="right-stack">
        <section className="panel quick-panel">
          <PanelHead title="Acciones rápidas"/>
          <div className="quick-actions"><button onClick={() => ir('subir')}><span><Icon name="upload"/></span><b>Subir documento</b><small>Añade archivos y metadatos</small></button><button onClick={() => ir('documentos')}><span><Icon name="folder"/></span><b>Explorar carpetas</b><small>Organiza tus documentos</small></button></div>
        </section>
        {pendientes.datos && <section className="panel pending-panel">
          <PanelHead title={pendientes.datos.tipo === 'firma' ? 'Por revisar y firmar' : 'Pendientes de aprobación'} action={<button onClick={() => ir(pendientes.datos!.tipo === 'firma' ? 'por-firmar' : 'aprobaciones')}>Ver todos <Icon name="arrow" size={15}/></button>}/>
          {pendientes.datos.filas.length === 0 && <p className="sdd-vacio">No tienes pendientes.</p>}
          {pendientes.datos.filas.map(p => <button key={p.id} onClick={() => abrirDocumento(p.id)}><FileMark type={p.tipo_firma === 'SIN_FIRMA' ? 'DOC' : p.tipo_firma} color="red"/><span><strong>{p.titulo}</strong><small>{p.etapa ? `${p.etapa} · ` : ''}{p.autor.nombre_completo} · {haceCuanto(p.fecha_envio)}</small></span><Icon name="chevron" size={16}/></button>)}
        </section>}
        <section className="panel pending-panel">
          <PanelHead title="Próximos a vencer" action={<button onClick={() => ir('documentos', { seccion: 'por-vencer' })}>Ver todos <Icon name="arrow" size={15}/></button>}/>
          {porVencer.datos?.results.length === 0 && <p className="sdd-vacio">Nada vence en los próximos {panel?.dias_por_vencer ?? 30} días.</p>}
          {porVencer.datos?.results.map(d => <button key={d.id} onClick={() => abrirDocumento(d.id)}><FileMark type={d.tipo} color={colorTipo(d.tipo)}/><span><strong>{d.titulo}</strong><small>Vence el {fecha(d.fecha_vencimiento)}</small></span><Icon name="chevron" size={16}/></button>)}
        </section>
      </div>
    </div>
  </div>
}
