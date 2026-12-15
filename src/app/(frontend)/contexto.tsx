'use client'

import { createContext, useContext } from 'react'
import type { Panel, Usuario } from './lib/tipos'

export type Screen =
  | 'inicio' | 'documentos' | 'subir' | 'crear' | 'detalle' | 'aprobaciones' | 'por-firmar' | 'solicitudes'
  | 'actividad' | 'administracion' | 'papelera' | 'perfil' | 'directorio' | 'borradores' | 'seguimiento'

export type Ruta = { screen: Screen; documentoId?: number; texto?: string; carpetaId?: number; seccion?: string; borradorId?: number; desde?: Screen }

/** Pantallas de seguimiento: el detalle abierto desde ellas vuelve a la misma pantalla, no a Documentos. */
export const BANDEJAS: Partial<Record<Screen, string>> = { 'por-firmar': 'Por revisar y firmar', aprobaciones: 'Por revisar y firmar', solicitudes: 'Cambios de flujo', seguimiento: 'Seguimiento' }

export type ContextoApp = {
  usuario: Usuario
  ruta: Ruta
  ir: (screen: Screen, extra?: Omit<Ruta, 'screen'>) => void
  abrirDocumento: (id: number) => void
  avisar: (texto: string, tipo?: 'ok' | 'error') => void
  panel: Panel | null
  refrescarPanel: () => void
  cerrarSesion: () => void
}

export const Contexto = createContext<ContextoApp | null>(null)

export function useApp() {
  const ctx = useContext(Contexto)
  if (!ctx) throw new Error('useApp fuera de la aplicación')
  return ctx
}

export const esAdmin = (u: Usuario) => u.rol === 'ADMIN'
/** Firmante FES o Firmante FEA (el administrador no firma). */
export const esFirmante = (u: Usuario) => u.rol === 'FIRMANTE_FES' || u.rol === 'FIRMANTE_FEA'
/** Lista de usuarios y sus áreas: administrador y firmantes FES y FEA (S-150). */
export const veDirectorio = (u: Usuario) => u.rol === 'ADMIN' || esFirmante(u)
