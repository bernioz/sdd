"""Catálogo de acciones auditables. Usa siempre estas constantes."""

# Autenticación
LOGIN_EXITOSO = "auth.login_exitoso"
LOGIN_FALLIDO = "auth.login_fallido"
LOGOUT = "auth.logout"
MFA_VERIFICADO = "auth.mfa_verificado"
MFA_FALLIDO = "auth.mfa_fallido"
MFA_CONFIGURADO = "auth.mfa_configurado"
MFA_RESTABLECIDO = "auth.mfa_restablecido"
MFA_CODIGO_ENVIADO = "auth.mfa_codigo_enviado"
PASSWORD_CAMBIADA = "auth.password_cambiada"
PASSWORD_RESTABLECIDA = "auth.password_restablecida"
PASSWORD_RECUPERACION_SOLICITADA = "auth.password_recuperacion_solicitada"
PASSWORD_RECUPERACION_FALLIDA = "auth.password_recuperacion_fallida"
PASSWORD_RECUPERADA = "auth.password_recuperada"

# Usuarios y permisos
USUARIO_CREADO = "usuario.creado"
USUARIO_ACTUALIZADO = "usuario.actualizado"
USUARIO_DESACTIVADO = "usuario.desactivado"
USUARIO_ACTIVADO = "usuario.activado"
USUARIO_INVITADO = "usuario.invitado"  # S-165: se le envió (o reenvió) la invitación
INVITACION_ACEPTADA = "auth.invitacion_aceptada"
AREA_CREADA = "usuario.area_creada"
AREA_ACTUALIZADA = "usuario.area_actualizada"
FIRMANTE_FEA_DESIGNADO = "usuario.firmante_fea_designado"
FIRMANTE_FEA_REVOCADO = "usuario.firmante_fea_revocado"

# Carpetas
CARPETA_CREADA = "carpeta.creada"
CARPETA_ACTUALIZADA = "carpeta.actualizada"
CARPETA_MOVIDA = "carpeta.movida"
CARPETA_ELIMINADA = "carpeta.eliminada"
PERMISO_CARPETA_CAMBIADO = "carpeta.permiso_cambiado"  # histórico: permisos por persona (antes de S-153)
ACCESO_CARPETA_CAMBIADO = "carpeta.acceso_cambiado"

# Reglas de flujo
CATEGORIA_CREADA = "flujo.categoria_creada"
CATEGORIA_ACTUALIZADA = "flujo.categoria_actualizada"
REGLA_CARPETA_CAMBIADA = "flujo.regla_carpeta_cambiada"

# Aprobación y cambios de flujo
APROBACION_DECIDIDA = "flujo.aprobacion_decidida"
SOLICITUD_FLUJO_CREADA = "flujo.solicitud_cambio_creada"
SOLICITUD_FLUJO_ACEPTADA = "flujo.solicitud_cambio_aceptada"
SOLICITUD_FLUJO_RECHAZADA = "flujo.solicitud_cambio_rechazada"
FLUJO_DOCUMENTO_CAMBIADO = "documento.flujo_cambiado"

# Documentos
DOCUMENTO_CREADO = "documento.creado"
DOCUMENTO_ACTUALIZADO = "documento.actualizado"
DOCUMENTO_MOVIDO = "documento.movido"
DOCUMENTO_ESTADO_CAMBIADO = "documento.estado_cambiado"
DOCUMENTO_A_PAPELERA = "documento.enviado_a_papelera"
DOCUMENTO_RESTAURADO = "documento.restaurado"
VERSION_CREADA = "documento.version_creada"
DOCUMENTO_DESCARGADO = "documento.descargado"
INTEGRIDAD_VERIFICADA = "documento.integridad_verificada"
ARCHIVO_RECHAZADO = "documento.archivo_rechazado"
# Acceso de un administrador a un documento restringido del que no es participante.
DOCUMENTO_RESTRINGIDO_ACCESO_ADMIN = "documento.restringido_acceso_admin"

# Firma electrónica simple (FES)
FIRMA_CODIGO_ENVIADO = "firma.codigo_enviado"
FIRMA_CODIGO_FALLIDO = "firma.codigo_fallido"
FIRMA_CODIGO_BLOQUEADO = "firma.codigo_bloqueado"
FIRMA_CODIGO_VERIFICADO = "firma.codigo_verificado"
FIRMA_CANCELADA = "firma.cancelada"
DOCUMENTO_FIRMADO = "documento.firmado"
FIRMA_PREVIA = "documento.firma_previa"  # S-156: firmó un firmante previo; el flujo sigue
# Firma electrónica avanzada (FEA)
CERTIFICADO_FEA_REGISTRADO = "firma.certificado_fea_registrado"

COMPROBANTE_DESCARGADO = "firma.comprobante_descargado"
FIRMA_INTEGRIDAD_VERIFICADA = "firma.integridad_verificada"

# Auditoría
AUDITORIA_VERIFICADA = "auditoria.verificada"

# Redacción (Crear archivo): nunca se guarda el contenido del borrador
BORRADOR_CREADO = "redaccion.borrador_creado"
BORRADOR_GUARDADO = "redaccion.borrador_guardado"
BORRADOR_ELIMINADO = "redaccion.borrador_eliminado"
BORRADOR_ANEXO_AGREGADO = "redaccion.anexo_agregado"
BORRADOR_ANEXO_QUITADO = "redaccion.anexo_quitado"
BORRADOR_CONVERTIDO = "redaccion.borrador_convertido"
