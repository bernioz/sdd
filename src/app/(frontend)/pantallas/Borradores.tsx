'use client'

import { useState } from 'react'
import { api, mensajeDe } from '../lib/api'
import { fechaHora, haceCuanto } from '../lib/textos'
import type { BorradorLista, Paginado } from '../lib/tipos'
import { useApp } from '../contexto'
import { Alerta, Button, Cargando, EmptyState, FileMark, Icon, PageTitle, Paginacion, useCarga } from '../ui'

const POR_PAGINA = 20

/** Borradores de «Crear archivo». Son privados: la API solo devuelve los del usuario. */
export function Borradores() {
  const { ir, avisar } = useApp()
  const [pagina, setPagina] = useState(1)
  const [error, setError] = useState('')
  const lista = useCarga(() => api<Paginado<BorradorLista>>('/borradores/', { query: { pagina, por_pagina: POR_PAGINA } }), [pagina])
  const abrir = (id: number) => ir('crear', { borradorId: id })
  const eliminar = async (b: BorradorLista) => {
    if (!window.confirm(`¿Eliminar el borrador «${b.titulo || 'Sin título'}»? No se puede deshacer.`)) return
    try { await api(`/borradores/${b.id}/`, { method: 'DELETE' }); avisar('Borrador eliminado.'); lista.recargar() } catch (e) { setError(mensajeDe(e)) }
  }
  const filas = lista.datos?.results ?? []
  return <div className="page document-page">
    <PageTitle onVolver={() => ir('documentos')} title="Mis borradores" description="Oficios y memorándums que guardaste sin crear. Solo tú puedes verlos." action={<Button icon="file" onClick={() => ir('crear')}>Crear archivo</Button>}/>
    <section className="panel sdd-borradores">
      <Alerta onClose={() => setError('')}>{error}</Alerta>
      {lista.cargando ? <Cargando/> : lista.error ? <Alerta>{lista.error}</Alerta> : filas.length === 0 ?
        <EmptyState icon="file" title="No tienes borradores" text="En «Crear archivo» usa «Guardar borrador» para seguir más tarde." action="Crear archivo" onAction={() => ir('crear')}/> :
        filas.map(b => <div className="sdd-borrador" key={b.id}>
          <button className="sdd-borrador-abrir" onClick={() => abrir(b.id)}>
            <FileMark type="DOC" color="blue"/>
            <span><strong>{b.titulo || 'Sin título'}</strong><small>{b.categoria?.nombre ?? 'Sin categoría'}{b.materia && ` · ${b.materia}`}</small></span>
          </button>
          <span className="sdd-borrador-destino">{b.carpeta ? <><Icon name="folder" size={14}/>{b.carpeta.nombre}</> : <i>Sin carpeta elegida</i>}{b.anexos > 0 && <small>{b.anexos} anexo{b.anexos > 1 ? 's' : ''}</small>}</span>
          <span title={fechaHora(b.fecha_actualizacion)}>Editado {haceCuanto(b.fecha_actualizacion)}</span>
          <span className="sdd-acciones-fila"><button title="Seguir editando" onClick={() => abrir(b.id)}><Icon name="edit" size={15}/></button><button title="Eliminar borrador" onClick={() => eliminar(b)}><Icon name="trash" size={15}/></button></span>
        </div>)}
      <Paginacion pagina={pagina} total={lista.datos?.count ?? 0} porPagina={POR_PAGINA} onCambio={setPagina} etiqueta="borradores"/>
    </section>
  </div>
}
