import type { Estado, NivelAcceso, TipoFirma } from './tipos'

export const ESTADOS: Record<Estado, string> = {
  BORRADOR: 'Borrador', EN_REVISION: 'En revisión', CAMBIOS_SOLICITADOS: 'Cambios solicitados', RECHAZADO: 'Rechazado',
  APROBADO: 'Aprobado', VIGENTE: 'Vigente', POR_FIRMAR: 'Por firmar', FIRMADO: 'Firmado', VENCIDO: 'Vencido',
}

export const TIPOS_FIRMA: Record<TipoFirma, string> = {
  SIN_FIRMA: 'Sin firma', FES: 'Firma electrónica simple (FES)', FEA: 'Firma electrónica avanzada (FEA)',
}
export const TIPOS_FIRMA_CORTO: Record<TipoFirma, string> = { SIN_FIRMA: 'Sin firma', FES: 'FES', FEA: 'FEA' }

export const NIVELES: Record<NivelAcceso, string> = { SIN_ACCESO: 'Sin acceso', LECTURA: 'Solo lectura', EDICION: 'Edición' }

export const ACCIONES: Record<string, string> = {
  'auth.login_exitoso': 'Inició sesión', 'auth.login_fallido': 'Intento de inicio de sesión fallido', 'auth.logout': 'Cerró sesión',
  'auth.mfa_verificado': 'Verificó el doble factor', 'auth.mfa_fallido': 'Código de doble factor incorrecto',
  'auth.mfa_configurado': 'Configuró el doble factor', 'auth.mfa_restablecido': 'Restableció el doble factor',
  'auth.password_cambiada': 'Cambió su contraseña', 'auth.password_restablecida': 'Restableció una contraseña',
  'auth.password_recuperacion_solicitada': 'Pidió un código para restablecer su contraseña', 'auth.password_recuperacion_fallida': 'Ingresó un código de recuperación incorrecto', 'auth.password_recuperada': 'Restableció su contraseña con un código',
  'usuario.creado': 'Creó un usuario', 'usuario.invitado': 'Envió una invitación para crear la cuenta', 'auth.invitacion_aceptada': 'Aceptó su invitación y creó su contraseña', 'usuario.actualizado': 'Modificó un usuario', 'usuario.desactivado': 'Desactivó un usuario',
  'usuario.activado': 'Activó un usuario', 'usuario.firmante_fea_designado': 'Designó al Firmante FEA',
  'usuario.firmante_fea_revocado': 'Revocó al Firmante FEA',
  'carpeta.creada': 'Creó una carpeta', 'carpeta.actualizada': 'Modificó una carpeta', 'carpeta.movida': 'Movió una carpeta',
  'carpeta.eliminada': 'Eliminó una carpeta', 'carpeta.permiso_cambiado': 'Modificó permisos',
  'flujo.categoria_creada': 'Creó una categoría', 'flujo.categoria_actualizada': 'Modificó una regla de categoría',
  'flujo.regla_carpeta_cambiada': 'Modificó la regla de una carpeta', 'flujo.aprobacion_decidida': 'Decidió una aprobación',
  'flujo.solicitud_cambio_creada': 'Solicitó un cambio de flujo', 'flujo.solicitud_cambio_aceptada': 'Aceptó un cambio de flujo',
  'flujo.solicitud_cambio_rechazada': 'Rechazó un cambio de flujo', 'documento.flujo_cambiado': 'Cambió el flujo del documento',
  'documento.creado': 'Subió un documento', 'documento.actualizado': 'Modificó la información', 'documento.movido': 'Movió el documento',
  'documento.estado_cambiado': 'Cambió el estado', 'documento.enviado_a_papelera': 'Envió a la papelera',
  'documento.restaurado': 'Restauró el documento', 'documento.version_creada': 'Subió una nueva versión',
  'documento.descargado': 'Descargó el documento', 'documento.integridad_verificada': 'Verificó la integridad',
  'documento.archivo_rechazado': 'Archivo rechazado', 'documento.restringido_acceso_admin': 'Acceso de administrador a un documento restringido',
  'firma.codigo_enviado': 'Solicitó el código de firma', 'firma.codigo_fallido': 'Código de firma incorrecto',
  'firma.codigo_bloqueado': 'Bloqueo por intentos de firma', 'firma.codigo_verificado': 'Verificó el código de firma',
  'firma.cancelada': 'Canceló la firma', 'documento.firmado': 'Firmó el documento', 'documento.firma_previa': 'Firmó como firmante previo',
  'firma.certificado_fea_registrado': 'Registró el certificado FEA', 'firma.comprobante_descargado': 'Descargó el comprobante de firma',
  'firma.integridad_verificada': 'Verificó la integridad de una firma', 'auditoria.verificada': 'Verificó la cadena de auditoría',
}
export const accion = (codigo: string) => ACCIONES[codigo] ?? codigo

export const fecha = (valor?: string | null) =>
  valor ? new Intl.DateTimeFormat('es-CL', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: valor.length === 10 ? 'UTC' : undefined }).format(new Date(valor.length === 10 ? `${valor}T00:00:00Z` : valor)) : '—'

export const fechaHora = (valor?: string | null) =>
  valor ? new Intl.DateTimeFormat('es-CL', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(valor)) : '—'

export function haceCuanto(valor?: string | null) {
  if (!valor) return '—'
  const segundos = (Date.now() - new Date(valor).getTime()) / 1000
  if (segundos < 60) return 'hace un momento'
  if (segundos < 3600) return `hace ${Math.floor(segundos / 60)} min`
  if (segundos < 86400) return `hace ${Math.floor(segundos / 3600)} h`
  if (segundos < 172800) return 'ayer'
  return fecha(valor)
}

export function tamano(bytes?: number) {
  if (bytes === undefined || bytes === null) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 / 1024).toLocaleString('es-CL', { maximumFractionDigits: 1 })} MB`
}

export function iniciales(nombre?: string | null) {
  if (!nombre) return '?'
  const partes = nombre.replace(/@.*/, '').split(/[\s._-]+/).filter(Boolean)
  return ((partes[0]?.[0] ?? '') + (partes[1]?.[0] ?? '')).toUpperCase() || '?'
}

const TONOS = ['violet', 'blue', 'green', 'amber']
export const tono = (id?: number | null) => TONOS[(id ?? 0) % TONOS.length]

export function colorTipo(tipo?: string) {
  const t = (tipo ?? '').toLowerCase()
  if (t === 'pdf') return 'red'
  if (['xlsx', 'xls', 'csv'].includes(t)) return 'green'
  if (['png', 'jpg', 'jpeg', 'gif', 'webp'].includes(t)) return 'purple'
  return 'blue'
}

export const hoyISO = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/** Configurar «Requiere aprobación» en reglas y cambios de flujo (solo documentos sin firma). La aprobación por el firmante sí se muestra (S-148). */
export const APROBACION_VISIBLE = false
