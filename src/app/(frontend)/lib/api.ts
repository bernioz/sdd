// Cliente de la API de Django (backend/). Next.js reenvía /api/v1/* al backend
// (next.config.ts), así que la cookie de sesión y el CSRF funcionan en el mismo origen.

export const API = '/api/v1'

export class ApiError extends Error {
  status: number
  codigo: string
  detalles: Record<string, unknown>

  constructor(status: number, codigo: string, mensaje: string, detalles: Record<string, unknown> = {}) {
    super(mensaje)
    this.status = status
    this.codigo = codigo
    this.detalles = detalles
  }

  /** Errores de validación por campo: {campo: "mensaje"}. */
  get campos(): Record<string, string> {
    const salida: Record<string, string> = {}
    for (const [campo, valor] of Object.entries(this.detalles ?? {})) {
      salida[campo] = Array.isArray(valor) ? valor.map(String).join(' ') : typeof valor === 'string' ? valor : JSON.stringify(valor)
    }
    return salida
  }

  /** Mensaje para mostrar: el general más, si es de validación, el detalle de cada campo. */
  get completo(): string {
    const campos = Object.values(this.campos)
    return this.codigo === 'validacion' && campos.length ? `${this.message} ${campos.join(' ')}` : this.message
  }
}

function leerCookie(nombre: string) {
  if (typeof document === 'undefined') return ''
  const fila = document.cookie.split('; ').find(c => c.startsWith(`${nombre}=`))
  return fila ? decodeURIComponent(fila.split('=')[1]) : ''
}

export type Query = Record<string, string | number | boolean | null | undefined | (string | number)[]>

export function conQuery(ruta: string, query?: Query) {
  if (!query) return ruta
  const params = new URLSearchParams()
  for (const [clave, valor] of Object.entries(query)) {
    if (valor === undefined || valor === null || valor === '') continue
    if (Array.isArray(valor)) valor.forEach(v => params.append(clave, String(v)))
    else params.append(clave, String(valor))
  }
  const texto = params.toString()
  return texto ? `${ruta}${ruta.includes('?') ? '&' : '?'}${texto}` : ruta
}

type Opciones = { method?: string; json?: unknown; form?: FormData; query?: Query }

let onNoAutenticado: (() => void) | null = null
export function alPerderSesion(fn: () => void) {
  onNoAutenticado = fn
}

export async function api<T = unknown>(ruta: string, opciones: Opciones = {}): Promise<T> {
  const method = opciones.method ?? (opciones.json !== undefined || opciones.form ? 'POST' : 'GET')
  const headers: Record<string, string> = { Accept: 'application/json' }
  let body: BodyInit | undefined
  if (opciones.form) body = opciones.form
  else if (opciones.json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opciones.json)
  }
  if (method !== 'GET') headers['X-CSRFToken'] = leerCookie('sdd_csrftoken')

  let respuesta: Response
  try {
    respuesta = await fetch(conQuery(`${API}${ruta}`, opciones.query), { method, headers, body, credentials: 'same-origin' })
  } catch {
    throw new ApiError(0, 'sin_conexion', 'No se pudo conectar con el servidor. ¿Está corriendo el backend?')
  }
  if (respuesta.status === 204) return undefined as T
  const tipo = respuesta.headers.get('content-type') ?? ''
  const datos = tipo.includes('json') ? await respuesta.json().catch(() => null) : null
  if (!respuesta.ok) {
    const codigo = datos?.codigo ?? 'error'
    const mensaje = datos?.mensaje ?? (respuesta.status >= 500 ? 'Ocurrió un error en el servidor. Inténtalo de nuevo.' : 'No se pudo completar la acción.')
    if (respuesta.status === 401 || codigo === 'no_autenticado') onNoAutenticado?.()
    throw new ApiError(respuesta.status, codigo, mensaje, datos?.detalles ?? {})
  }
  return datos as T
}

/** Descarga un archivo de la API como blob (para vistas previas). */
export async function blob(ruta: string): Promise<Blob> {
  const respuesta = await fetch(`${API}${ruta}`, { credentials: 'same-origin' })
  if (!respuesta.ok) {
    const datos = await respuesta.json().catch(() => null)
    throw new ApiError(respuesta.status, datos?.codigo ?? 'error', datos?.mensaje ?? 'No se pudo abrir el archivo.')
  }
  return respuesta.blob()
}

export const urlApi = (ruta: string, query?: Query) => conQuery(`${API}${ruta}`, query)

export function mensajeDe(error: unknown) {
  if (error instanceof ApiError) return error.completo
  return error instanceof Error ? error.message : 'Ocurrió un error inesperado.'
}
