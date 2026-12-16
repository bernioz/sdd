// Tipos de la API de Django (ver /api/v1/docs/ en el backend).

export type Paginado<T> = { count: number; next: string | null; previous: string | null; results: T[]; sugerencias?: string[] }

export type Rol = 'ADMIN' | 'FIRMANTE_FEA' | 'FIRMANTE_FES' | 'USUARIO'
export const ROLES: { valor: Rol; etiqueta: string; descripcion: string }[] = [
  { valor: 'ADMIN', etiqueta: 'Administrador', descripcion: 'Explora todo, da permisos, ve la auditoría y sube archivos. No firma.' },
  { valor: 'FIRMANTE_FEA', etiqueta: 'Firmante FEA', descripcion: 'Sube archivos, firma con FES y FEA y ve la lista de usuarios. Es una sola persona.' },
  { valor: 'FIRMANTE_FES', etiqueta: 'Firmante FES', descripcion: 'Sube archivos y firma con FES.' },
  { valor: 'USUARIO', etiqueta: 'Usuario', descripcion: 'Sube y crea archivos.' },
]
/** S-162: `nombre_completo` es «Área › Subárea» en las subáreas. */
export type AreaResumen = { id: number; nombre: string; nombre_completo?: string }
export type Area = AreaResumen & { nombre_completo: string; padre: number | null; subareas: number; activa: boolean; usuarios: number; fecha_creacion: string; fecha_actualizacion: string }
export type UsuarioDirectorio = {
  id: number; email: string; nombre_completo: string; rol: Rol; rol_etiqueta: string; area: AreaResumen | null; activo: boolean
}
export type Usuario = {
  id: number; email: string; nombre: string; apellidos: string; cargo: string; rut: string; nombre_completo: string; rol: Rol; rol_etiqueta: string
  area: AreaResumen | null
  es_aprobador: boolean; es_firmante_autorizado: boolean; es_firmante_fea: boolean; permisos: string[]
  activo: boolean; tiene_2fa: boolean; requiere_2fa: boolean; debe_cambiar_password: boolean
  ultimo_acceso: string | null; fecha_creacion: string; fecha_actualizacion: string
  /** S-165: la persona aún no crea su contraseña. */
  invitacion: 'PENDIENTE' | 'VENCIDA' | null; invitacion_expira: string | null
}
export type UsuarioResumen = { id: number; email: string; nombre_completo: string }
export type Sesion = { autenticado: boolean; mfa_verificado: boolean; usuario: Usuario | null }
export type EstadoLogin = { estado: 'autenticado' | 'requiere_2fa'; usuario?: Usuario | null; correo?: string }

export type NivelAcceso = 'SIN_ACCESO' | 'LECTURA' | 'EDICION'
export type Carpeta = {
  id: number; nombre: string; padre: number | null; padre_visible: number | null; profundidad: number
  nivel_acceso: NivelAcceso; compartida: boolean; areas?: AreaResumen[]; creada_por: number | null; fecha_creacion: string; fecha_actualizacion: string
}
export type Miga = { id: number; nombre: string }
/** Acceso por áreas de una carpeta (S-153). */
export type AccesoCarpeta = {
  compartida: boolean; compartida_heredada_de: Miga | null
  areas: AreaResumen[]; areas_heredadas: { area: AreaResumen; desde: Miga }[]
}

/** Portada de Administración (S-154). */
export type SeccionAlerta = 'usuarios' | 'areas' | 'carpetas' | 'categorias' | 'firma-fea' | 'registro' | 'documentos'
export type AlertaAdmin = { codigo: string; nivel: 'critica' | 'aviso'; mensaje: string; seccion: SeccionAlerta }
export type ResumenAdmin = {
  alertas: AlertaAdmin[]
  usuarios: { activos: number; inactivos: number; sin_area: number }
  areas: { activas: number; sin_integrantes: number }
  carpetas: { total: number; compartidas: number; sin_acceso: number }
  categorias: { activas: number; sin_regla: number }
  firmante_fea: null | {
    usuario: { id: number; nombre_completo: string }
    certificado: null | { fecha_vencimiento: string; dias_restantes: number; estado: 'ACTIVO' | 'POR_VENCER' | 'VENCIDO' }
  }
  documentos: {
    dias_estancado: number; estancados: number
    lista_estancados: { id: number; titulo: string; estado: string; estado_etiqueta: string; dias: number; responsable: string | null }[]
  }
  registro: { eventos_hoy: number; ultimo_evento: string | null; integra: boolean | null; fecha_verificacion: string | null }
}

export type TipoFirma = 'SIN_FIRMA' | 'FES' | 'FEA'
/** S-159: diseño del PDF de «Crear archivo», según la categoría. */
export type Plantilla = 'OFICIO' | 'MEMORANDUM' | 'CONTRATO' | 'RESOLUCION' | 'SIN_FORMATO'
export type Categoria = {
  id: number; nombre: string; descripcion: string; tiene_regla: boolean; requiere_aprobacion: boolean | null
  tipo_firma: TipoFirma | null; aprobador: UsuarioResumen | null; fea_opcional: boolean; plantilla: Plantilla
  activa: boolean; fecha_creacion: string; fecha_actualizacion: string
}
export type ReglaCarpeta = { carpeta: number; requiere_aprobacion: boolean; tipo_firma: TipoFirma; aprobador: UsuarioResumen | null; fecha_actualizacion: string }
export type ReglaCarpetaEstado = { propia: ReglaCarpeta | null; efectiva: ReglaCarpeta | null; heredada_de: Miga | null; nota: string; advertencias: string[] }
export type ResumenFlujo = {
  requiere_aprobacion: boolean; tipo_firma: string; aprobador: UsuarioResumen | null; origen: string; origen_nombre: string
  descripcion: string; solo_pdf: boolean; pasos: { estado: string; etiqueta: string }[]; nota: string
  /** S-159: FES por defecto; quien sube puede elegir FEA. */
  fea_opcional: boolean; plantilla: Plantilla
}

export type Estado = 'BORRADOR' | 'EN_REVISION' | 'CAMBIOS_SOLICITADOS' | 'RECHAZADO' | 'APROBADO' | 'VIGENTE' | 'POR_FIRMAR' | 'FIRMADO' | 'VENCIDO'
export type Visibilidad = 'PUBLICO' | 'RESTRINGIDO'
export type DocumentoLista = {
  id: number; titulo: string; resaltado?: string | null; tipo: string; estado: Estado; estado_etiqueta: string
  propietario: UsuarioResumen; fecha_actualizacion: string; fecha_creacion: string; tamano: number; numero_version: number
  firmado: boolean; tipo_firma: TipoFirma; categoria: { id: number; nombre: string }; carpeta: { id: number; nombre: string }
  etiquetas: string[]; fecha_vencimiento: string | null; visibilidad: Visibilidad; en_papelera: boolean
}
/** Cambio de flujo pendiente (S-155): quién lo pidió y a quién se deriva. */
export type CambioPendiente = { id: number; solicitante: UsuarioResumen; destino: UsuarioResumen | null; tipo_firma: TipoFirma; motivo: string; fecha: string }
/** Firmante FES que firma antes del firmante final, FEA o FES (S-156, S-158). */
export type FirmantePrevio = { usuario: UsuarioResumen; orden: number; firmado: boolean; fecha: string | null }
export type Seguimiento = DocumentoLista & {
  cambio_flujo_pendiente: CambioPendiente | null; firmantes_previos: FirmantePrevio[]
  /** S-157: borrador de «Crear archivo» del que salió (solo para su autor): su texto se puede editar. */
  borrador_id: number | null
  progreso: { estado: Estado; etiqueta: string; situacion: 'completado' | 'actual' | 'pendiente' }[]
  firmante: UsuarioResumen | null; fecha_estado: string
  ultima_decision: { decision: string; decision_etiqueta: string; comentario: string; aprobador: UsuarioResumen; fecha: string } | null
}
export type Version = {
  id: number; numero: number; nombre_original: string; extension: string; tipo_mime: string; tamano: number; sha256: string
  firmada: boolean; sha256_sellado: string; nota_cambios: string
  flujo: { requiere_aprobacion: boolean; tipo_firma: TipoFirma; aprobador: UsuarioResumen | null; firmante: UsuarioResumen | null; firmantes_previos: FirmantePrevio[]; origen: string; origen_id: number | null }
  creada_por: UsuarioResumen; fecha_creacion: string; es_actual: boolean
}
export type AccionFirma = { visible: boolean; habilitado: boolean; codigo: string | null; motivo: string | null; aviso?: string | null }
export type DocumentoDetalle = DocumentoLista & {
  version_actual: Version; progreso: { estado: Estado; etiqueta: string; situacion: 'completado' | 'actual' | 'pendiente' }[]
  migas: Miga[]; mi_nivel_acceso: NivelAcceso; puede_editar: boolean; tiene_versiones_firmadas: boolean; numero_versiones: number
  fecha_estado: string; resumen_flujo: string; puede_decidir: boolean; puede_firmar: boolean; motivo_no_puede_firmar: string | null
  acciones_firma: { fes: AccionFirma; fea: AccionFirma }; solicitud_flujo_pendiente: number | null
  cambio_flujo_pendiente: CambioPendiente | null; puede_solicitar_cambio_flujo: boolean
  /** S-156: me toca firmar como firmante previo (firmar, pedir cambios o rechazar). */
  es_firmante_previo: boolean
  /** S-157: borrador de «Crear archivo» del que salió (solo para su autor): su texto se puede editar. */
  borrador_id: number | null
}
export type Actividad = { secuencia: number; fecha: string; actor: string; accion: string; datos: Record<string, unknown> }
export type Aprobacion = { id: number; version: number; aprobador: UsuarioResumen; decision: string; decision_etiqueta: string; comentario: string; fecha: string }
export type Integridad = { version: number; sha256_registrado: string; sha256_actual: string | null; integro: boolean; resultado: string; verificado_en?: string }

export type Pendiente = {
  id: number; titulo: string; estado: string; autor: UsuarioResumen; categoria: string; carpeta: string; numero_version: number
  tipo_firma: string; aprobador: UsuarioResumen | null; fecha_envio: string; puede_decidir: boolean; motivo_bloqueo: string | null
  cambio_flujo_pendiente: CambioPendiente | null; es_firmante_previo: boolean; firmantes_previos: FirmantePrevio[]
}
export type PorFirmar = {
  id: number; titulo: string; estado: string; autor: UsuarioResumen; categoria: string; carpeta: string; numero_version: number
  tipo_firma: TipoFirma; visibilidad: Visibilidad; fecha_envio: string
  cambio_flujo_pendiente: CambioPendiente | null
}
export type ResumenFirma = { documento_id: number; titulo: string; version: number; nombre_archivo: string; tipo_firma: string; firmante: string | null }
export type InicioFirma = { solicitud_id: string; correo: string; expira: string; intentos_permitidos: number; resumen: ResumenFirma }
/** Posición del timbre en puntos PDF (origen abajo a la izquierda, como en el PDF). */
export type ZonaTimbre = { pagina: number; x: number; y: number; ancho: number; alto: number }
export type VistaTimbre = { version: number; paginas: { ancho: number; alto: number }[]; zona: ZonaTimbre; /** S-156: el timbre no baja de aquí (pie reservado a las leyendas). */ y_minima?: number }
export type Verificacion = { token_confirmacion: string; expira: string; pregunta: string; resumen: ResumenFirma }
export type Firma = {
  id: number; version: number; firmante: UsuarioResumen; tipo_firma: TipoFirma; metodo: string; metodo_etiqueta: string
  fecha: string; ip: string | null; codigo_verificacion: string; sha256_original: string; sha256_sellado: string; estado_validez: string
  /** S-156: firma de un firmante previo; el documento sigue hacia el firmante final. */
  es_firma_previa?: boolean
  detalle_fea?: { archivo_subido?: string; proveedor?: string; ambiente?: string; id_solicitud?: string; firmas_detectadas: { nombre: string; fecha: string; formato: string }[]; conserva_original: boolean; aviso_certificado: string | null } | null
}
export type IntegridadFirma = { firma_id: number; version: number; codigo_verificacion: string; integro: boolean; resultado: string; detalle: Record<string, unknown>; verificado_en: string }
export type VerificacionFirma = IntegridadFirma & { documento: { id: number; titulo: string; carpeta: string }; firmante: string; cargo_firmante: string; tipo_firma: string; fecha_firma: string }

export type Solicitud = {
  id: number; documento: { id: number; titulo: string }; solicitante: UsuarioResumen; motivo: string; requiere_aprobacion: boolean
  tipo_firma: TipoFirma; aprobador: UsuarioResumen | null; firmante: UsuarioResumen | null; flujo_anterior: Record<string, unknown>
  estado: 'PENDIENTE' | 'ACEPTADA' | 'RECHAZADA'; estado_etiqueta: string; resuelta_por: UsuarioResumen | null
  comentario_resolucion: string; fecha_resolucion: string | null; fecha_creacion: string; puede_resolver: boolean
}

export type Notificacion = {
  id: number; tipo: string; asunto: string; detalle: string[]; documento: number | null; datos: Record<string, unknown>
  leida: boolean; fecha_creacion: string; fecha_lectura: string | null
}
export type AvisoCertificado = { estado: string; destacado: boolean; proveedor: string | null; fecha_vencimiento: string | null; dias_restantes: number | null; mensaje: string }
export type Panel = {
  por_vencer: number; dias_por_vencer: number; vencidos: number; por_aprobar: number | null; por_firmar: number | null
  cambios_flujo: number | null; notificaciones_no_leidas: number; certificado_fea: AvisoCertificado | null
}

export type EventoAuditoria = {
  id: number; secuencia: number; fecha: string; actor: number | null; actor_repr: string; accion: string; objeto_tipo: string
  objeto_id: string; objeto_repr: string; datos: Record<string, unknown>; ip: string | null; user_agent: string; hash_anterior: string; hash: string
}
export type ResultadoVerificacion = { integra: boolean; eventos_verificados: number; primer_error: { secuencia: number; id: number; problema: string } | null }

export type Designacion = {
  id: number; usuario: UsuarioResumen; vigente: boolean; desde: string; hasta: string | null
  designado_por: UsuarioResumen | null; revocado_por: UsuarioResumen | null; motivo_revocacion: string
}
export type CertificadoFEA = {
  id: number; titular: UsuarioResumen; proveedor: string; fecha_vencimiento: string; numero_serie: string; observaciones: string
  vigente: boolean; estado: 'ACTIVO' | 'POR_VENCER' | 'VENCIDO'; dias_restantes: number; registrado_por: UsuarioResumen | null
  fecha_registro: string; fecha_reemplazo: string | null
}

// ------------------------------------------------- Crear archivo (borradores) --
/** Documento del editor (JSON de TipTap/ProseMirror). El backend valida qué nodos se aceptan. */
export type NodoCuerpo = { type: string; text?: string; attrs?: Record<string, unknown>; marks?: { type: string }[]; content?: NodoCuerpo[] }
export type AnexoBorrador = { id: number; nombre_original: string; tamano: number; orden: number; fecha_creacion: string }
export type DatosBorrador = {
  titulo: string; materia: string; fecha: string | null; destinatario: string; destinatario_cargo: string
  remitente_nombre: string; remitente_cargo: string; remitente_organizacion: string; distribucion: string; cuerpo: NodoCuerpo
  /** S-160: secciones de una resolución (el cuerpo es el RESUELVO). */
  vistos: NodoCuerpo; considerando: NodoCuerpo
  carpeta: number | null; categoria: number | null; firmante: number | null; firmantes_previos: number[]; visibilidad: 'PUBLICO' | 'RESTRINGIDO'
  /** S-159: '' = la firma de la categoría; 'FEA' si la categoría tiene FEA opcional y se eligió. */
  tipo_firma: '' | 'FEA'
}
/** S-157: documento que salió del borrador; su texto se edita para crear la siguiente versión. */
export type DocumentoDelBorrador = { id: number; titulo: string; estado: Estado; estado_etiqueta: string; numero_version: number; admite_nueva_version: boolean; motivo: string | null }
export type Borrador = DatosBorrador & { id: number; anexos: AnexoBorrador[]; fecha_creacion: string; fecha_actualizacion: string; documento: DocumentoDelBorrador | null }
export type BorradorLista = {
  id: number; titulo: string; materia: string
  carpeta: { id: number; nombre: string } | null; categoria: { id: number; nombre: string } | null
  anexos: number; fecha_creacion: string; fecha_actualizacion: string
}
