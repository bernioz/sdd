# SDD — Backend (Django + DRF)

Backend del sistema de gestión documental con aprobación y firma electrónica.
Requerimientos: `../Historias_de_usuario_y_casos_de_uso.md`. Supuestos y riesgos: [`docs/supuestos.md`](docs/supuestos.md).

## Requisitos

- Python 3.12 o superior (probado con 3.13)
- Docker (solo para levantar PostgreSQL 17 y Redis 7 en desarrollo)

## Puesta en marcha

```bash
cd backend
docker compose up -d                 # PostgreSQL :5433, Redis :6380, Mailpit :1025 (SMTP) / :8025 (web)
python -m venv .venv
.venv/Scripts/activate               # Windows (en Linux/macOS: source .venv/bin/activate)
pip install -r requirements-dev.txt
cp .env.example .env                 # y cambia DJANGO_SECRET_KEY
python manage.py migrate
python manage.py createsuperuser     # crea el primer Administrador
python manage.py runserver
```

- Documentación interactiva de la API: http://localhost:8000/api/v1/docs/
- Esquema OpenAPI: http://localhost:8000/api/v1/schema/

Celery (worker y tareas programadas):

```bash
celery -A config worker -l info --pool=solo   # --pool=solo es necesario en Windows
celery -A config beat -l info
```

## Frontend y datos de prueba

El frontend (Next.js, en la raíz del repo) consume esta API. Next reenvía `/api/v1/*`
a Django (`DJANGO_API_URL`, por defecto `http://127.0.0.1:8000`), así que se usa todo
desde http://localhost:3000.

```bash
# backend/ (con el venv activo y docker compose arriba)
python manage.py crear_datos_prueba        # solo con DEBUG=True; se puede repetir
python manage.py runserver 127.0.0.1:8000
celery -A config worker -l info --pool=solo
celery -A config beat -l info
# raíz del repo
corepack pnpm dev                          # http://localhost:3000
```

`python manage.py crear_datos_prueba` (solo con `DEBUG=True`) crea estos usuarios. Todos piden el código
de doble factor que llega al correo. En desarrollo el código es aleatorio y se lee en Mailpit
(http://localhost:8025); con `MFA_CODIGO_FIJO_DEV=111111` en `.env` vuelve a ser siempre **`111111`**.

| Usuario | Contraseña | Perfil | Puede |
|---------|-----------|--------|-------|
| `admin@sdd.cl` | `Admin2026` | Administrador (área Administración) | Ver todos los documentos, configurar carpetas y su acceso por áreas, ver la auditoría, gestionar usuarios y áreas, subir y crear archivos. **No firma.** |
| `fea@sdd.cl` | `Fea2026` | Firmante FEA (área Legal) | Ver lo público de todas las áreas, subir en las carpetas de su área y en las compartidas, firmar con FES y FEA, ver la lista de usuarios y sus áreas. |
| `fes@sdd.cl` | `Fes2026` | Firmante FES (área Finanzas) | Ver lo público de todas las áreas, subir en las carpetas de su área y en las compartidas, firmar con FES. |
| `usuario@sdd.cl` | `Usuario2026` | Usuario (área Operaciones) | Ver y subir en las carpetas de su área; modificar solo lo que subió. |

En desarrollo **todos** los correos (códigos de inicio de sesión, avisos y **códigos de firma FES**) llegan
al buzón de pruebas **Mailpit**: bandeja web en http://localhost:8025 (SMTP en `localhost:1025`). No sale
ningún correo real. Sin Docker se puede usar `EMAIL_BACKEND=django.core.mail.backends.filebased.EmailBackend`,
que los deja como archivos en `backend/correos_dev/`.

## Pruebas

```bash
pytest
```

Las pruebas requieren PostgreSQL, porque la inmutabilidad se verifica también con los triggers de la base de datos.

## Estructura

```
config/            settings (variables de entorno), urls, celery
apps/core/         errores uniformes en español, permisos, paginación, contexto (actor + IP)
apps/auditoria/    EventoAuditoria encadenado por hash + triggers de solo inserción
apps/usuarios/     Usuario (4 perfiles), áreas, Firmante FEA único, autenticación con 2FA por correo
apps/redaccion/    «Crear archivo»: borradores privados y PDF según la plantilla de la categoría (S-159)
apps/carpetas/     árbol de carpetas + acceso por áreas con herencia (S-153)
apps/flujos/       categorías con su regla de flujo y regla por defecto de carpeta
apps/documentos/   documentos, versiones, máquina de estados (estados.py), validación de archivos
apps/firmas/       (fase siguiente)
apps/notificaciones/ (fase siguiente)
```

La lógica de negocio vive en `services.py` (y en `acceso.py` / `autenticacion.py`). Las vistas solo validan la entrada, llaman al servicio y serializan la respuesta. Todo servicio que modifica datos registra su evento de auditoría en la **misma transacción**.

## Autenticación (flujo para el frontend)

1. `GET /api/v1/auth/sesion/`: devuelve el estado de la sesión y deja la cookie `sdd_csrftoken`. Envía su valor en `X-CSRFToken` en cada POST, PATCH, PUT o DELETE.
2. `POST /api/v1/auth/login/` `{email, password}`. La respuesta trae `estado`:
   - `requiere_2fa` (siempre, para todos los perfiles): se envió un código de 6 dígitos al correo (`correo` trae la dirección enmascarada).
     Continúa con `POST /auth/2fa/verificar/` `{codigo}`. `POST /auth/2fa/reenviar/` envía uno nuevo (espera mínima entre envíos).
3. Errores de acceso que el frontend debe manejar (HTTP 403, campo `codigo`):
   `debe_cambiar_password` (ir a `POST /auth/cambiar-password/`) y `mfa_requerido`.

## Endpoints

| Método | Ruta | Quién |
|---|---|---|
| GET | `/auth/sesion/` | todos |
| POST | `/auth/login/`, `/auth/logout/`, `/auth/2fa/{verificar,reenviar}/`, `/auth/cambiar-password/`, `/auth/recuperar/{solicitar,reenviar,confirmar}/` (S-151) | según el flujo |
| GET/POST/PATCH | `/usuarios/`, `/usuarios/{id}/` | administrador |
| POST | `/usuarios/{id}/{desactivar,activar,restablecer-password}/` | administrador |
| GET/POST/PATCH | `/areas/`, `/areas/{id}/` | leer: administrador y Firmante FEA; escribir: administrador |
| GET | `/directorio/` | administrador y Firmante FEA |
| GET/POST/PATCH/DELETE | `/borradores/`, `/borradores/{id}/` | cada persona, solo los suyos |
| POST/DELETE | `/borradores/{id}/anexos/`, `/borradores/{id}/anexos/{anexo}/` | dueño del borrador |
| POST | `/borradores/{id}/crear-documento/` (genera el PDF y lo sube a la carpeta elegida) | dueño del borrador, con Edición en la carpeta |
| POST | `/borradores/{id}/nueva-version/` `{nota_cambios?}` (S-157: genera el PDF con el texto editado y lo sube como la siguiente versión del documento) | autor del documento (dueño del borrador) |
| GET/POST/DELETE | `/firmante-fea/` | administrador |
| GET / POST, PATCH, DELETE | `/carpetas/`, `/carpetas/{id}/` | con acceso / administrador (S-153) |
| GET | `/carpetas/arbol/` | todos (solo lo visible) |
| GET, PUT | `/carpetas/{id}/acceso/` (áreas con acceso y «compartida», S-153) | administrador |
| GET | `/administracion/resumen/` (portada con alertas, S-154) | administrador |
| GET | `/auditoria/eventos/`, `/auditoria/eventos/verificar/` | administrador |
| GET / POST, PATCH | `/categorias/`, `/categorias/{id}/` | todos (solo las activas) / administrador |
| GET | `/categorias/{id}/resumen-flujo/?carpeta=&firma=FEA` (`firma` opcional, S-159: FEA elegida en una categoría con «FEA opcional») | con acceso a la carpeta (HU-08) |
| GET / PUT, DELETE | `/carpetas/{id}/regla/` | con acceso / administrador |
| GET, POST (multipart) | `/documentos/` | según la carpeta: listado, búsqueda (`buscar`), filtros, orden (`orden`), `papelera=true` |
| GET, PATCH | `/documentos/{id}/` | Lectura / Edición |
| GET, POST (multipart) | `/documentos/{id}/versiones/` | Lectura / Edición (nueva versión) |
| GET | `/documentos/{id}/descargar/`, `/documentos/{id}/versiones/{n}/descargar/`, `.../vista-previa/`, `.../integridad/` | Lectura |
| POST | `/documentos/{id}/papelera/`, `/documentos/{id}/restaurar/` | Edición |
| GET | `/documentos/{id}/actividad/` | Lectura |
| GET | `/categorias/{id}/historial/` | administrador (HU-15) |
| GET | `/firmantes-disponibles/` | todos: opciones de «Enviar a firmar a» (FES), sin el propio usuario; con `?previos=1`, opciones de «Firmantes FES previos» (sin el Firmante FEA, S-156) |
| GET | `/firmas/pendientes/?tipo_firma=FES\|FEA` | firmante: sección «Por firmar», solo lo asignado a él (HU-25) |
| GET | `/documentos/{id}/firma/timbre/` | firmante asignado: tamaño de las páginas y posición por defecto del timbre |
| GET | `/documentos/{id}/firma/timbre/paginas/{n}/` | firmante asignado: PNG de la página `n` (desde 0) para ubicar el timbre |
| POST | `/documentos/{id}/firma/iniciar/` | firmante asignado o firmante FES previo pendiente (S-156): envía el código al correo (CU-03) |
| POST | `/firmas/solicitudes/{uuid}/verificar/` `{codigo}` | firmante asignado: devuelve `token_confirmacion` y la pregunta de confirmación |
| POST | `/firmas/solicitudes/{uuid}/confirmar/` `{token_confirmacion, confirmo: true, timbre?: {pagina, x, y}}` | firmante asignado: firma |
| POST | `/firmas/solicitudes/{uuid}/cancelar/` | firmante asignado |
| GET | `/documentos/{id}/firmas/` | Lectura: pestaña «Firmas» (HU-28) |
| GET | `/firmas/{id}/comprobante/`, `/firmas/{id}/integridad/` | Lectura |
| GET | `/firmas/verificar/{codigo}/` | administrador (el código va impreso en el timbre y en el pie del PDF) |
| POST | `/documentos/{id}/firma-fea/iniciar/` | Firmante FEA asignado: valida que pueda firmar con FEA y avisa si el certificado registrado falta o venció (S-152) |
| POST | `/documentos/{id}/firma-fea/subir/` (multipart `archivo`) | Firmante FEA asignado: sube el PDF firmado fuera del sistema; debe traer una firma digital (S-152, `docs/fea.md`) |
| POST | `/documentos/{id}/firma-fea/firmagob/` `{otp}` (S-161: firma con la API de FirmaGob; requiere `FIRMAGOB_ACTIVO`) | Firmante FEA asignado |
| GET / POST | `/firmante-fea/certificado/` | administradores y Firmante FEA / administrador: certificado del Firmante FEA (HU-04, HU-32) |
| GET | `/documentos/seguimiento/?etapa=en_curso\|devueltos\|terminados` | autenticado: los documentos que subió, con progreso, firmante y última decisión (S-149) |
| GET | `/aprobaciones/pendientes/` | firmante o aprobador (los que le toca revisar) / administrador (todos, solo lectura) (HU-20, S-148) |
| POST | `/documentos/{id}/decision/` `{decision: aprobar\|rechazar\|solicitar_cambios, comentario}` | aprobador asignado; con firma, es el firmante asignado (CU-02, S-148) |
| GET | `/documentos/{id}/aprobaciones/` | Lectura (historial de decisiones) |
| POST | `/documentos/{id}/solicitudes-cambio-flujo/` | Edición (CU-07) |
| GET | `/solicitudes-cambio-flujo/`, `/solicitudes-cambio-flujo/{id}/` | administrador (todas), aprobador (las de sus documentos), solicitante (las propias) |
| POST | `/solicitudes-cambio-flujo/{id}/{aceptar,rechazar}/` | administrador o aprobador asignado |
| GET | `/notificaciones/?leida=&tipo=`, `/notificaciones/{id}/`, `/notificaciones/resumen/` | cada usuario, solo las propias (HU-34) |
| POST | `/notificaciones/{id}/leer/`, `/notificaciones/leer-todas/` | cada usuario |
| GET | `/panel/` | todos: contadores de inicio (por vencer, vencidos, por aprobar, por firmar, avisos no leídos) |

Visibilidad: un documento `RESTRINGIDO` solo lo ven su autor, su firmante, su aprobador (si hay aprobación) y los administradores (cuyo acceso queda auditado); responde 404 a cualquier otro. Subida: campo `firmante` obligatorio en FES; en FEA se asigna el Firmante FEA designado.

Botones de firma: el detalle del documento trae `acciones_firma.fes` y `acciones_firma.fea` con `visible`, `habilitado`, `codigo` y `motivo`.

Filtros de `/documentos/`: `carpeta` (+ `incluir_subcarpetas`), `categoria`, `autor`, `estado` (repetible), `tipo` (repetible: pdf, docx, ...), `etiquetas` (separadas por coma), `firma` (firmado / pendiente / no_requiere), `tipo_firma`, `visibilidad`, `creado_desde/hasta`, `modificado_desde/hasta`, `vence_desde/hasta`, `por_vencer`. Orden: `titulo`, `fecha_creacion`, `fecha_actualizacion`, `estado`, `tamano`, `tipo`, `propietario`, `fecha_vencimiento` (con `-` para descendente).

## Búsqueda (`buscar`)

Búsqueda de texto en español sobre título, etiquetas y nombre del archivo: entiende plurales y conjugaciones y no distingue tildes. Sintaxis: `"frase exacta"`, `-excluir`, `bodega o local`. Sin operadores, también busca partes de palabra (`arrien`, `OC-2026`). Se ordena por relevancia salvo que se indique `orden`; cada resultado trae `resaltado` (HTML seguro con `<mark>`). Sin resultados, la respuesta incluye `sugerencias`. El contenido de los archivos no se busca (ver `docs/busqueda_contenido.md`).

## Tareas programadas

Con `celery beat`: aviso del certificado FEA a las 08:00 (HU-32), vencimientos diarios a las 00:15 (Vigente/Firmado → Vencido, avisos «por vencer») y reenvío de correos pendientes cada 10 minutos. Manualmente: `python manage.py procesar_vencimientos`. Parámetros: `DOCUMENTOS_DIAS_POR_VENCER`, `NOTIFICACIONES_*`, `FRONTEND_URL`.

## Firma electrónica simple (flujo para el frontend)

1. `POST /documentos/{id}/firma/iniciar/`: el servidor valida que el usuario sea el firmante asignado (no el autor, con permiso) y envía un código de 6 dígitos a su correo. En desarrollo el correo llega a Mailpit (http://localhost:8025).
2. `POST /firmas/solicitudes/{uuid}/verificar/` con `{"codigo": "123456"}`: devuelve `token_confirmacion` y la pregunta «¿Estás seguro de que quieres firmar este documento?». Un código incorrecto descuenta intentos (`codigo_incorrecto`, `intentos_agotados`).
3. Solo si la persona pulsa «Sí, firmar»: `POST /firmas/solicitudes/{uuid}/confirmar/` con `{"token_confirmacion": "...", "confirmo": true}`. Sin eso no se firma (`confirmacion_requerida`). Opcional: `"timbre": {"pagina": 0, "x": 50, "y": 300}` (puntos PDF, esquina inferior izquierda) si el firmante movió el timbre; fuera de la hoja responde `400 timbre_invalido` y no firma.

La versión firmada se descarga como PDF sellado (`?original=true` para el original): mismas páginas que el original, con una leyenda de firma en el pie de cada página y un timbre con nombre, cargo, fecha y código. Por defecto el timbre va sobre el nombre del firmante (oficios de «Crear archivo») o en la última página, abajo a la derecha (PDF subidos); el firmante lo puede mover antes de firmar (S-147). La vista previa usa `pypdfium2`. No se agrega página de firma: la evidencia completa está en el comprobante (`/firmas/{id}/comprobante/`). El cargo sale del campo `cargo` del usuario. Parámetros: `FIRMA_*` en `.env.example`.

## Reglas que se cumplen en la base de datos

- `auditoria_eventoauditoria`: solo inserción (triggers contra UPDATE, DELETE y TRUNCATE).
- `documentos_versiondocumento`: una versión firmada no se modifica, no se elimina y no se trunca; en ninguna versión se puede cambiar el archivo o el hash (trigger `version_documento_inmutable`).
- `flujos_aprobacion`: solo inserción (trigger `aprobacion_bloquear_cambios`).
- `firmas_firma` (evidencia de firma): solo inserción (trigger `firma_bloquear_cambios`).
- Constraints: una versión (o solicitud) con firma tiene exactamente un firmante; sin firma, ninguno.
- Constraints: una sola solicitud de cambio de flujo pendiente por documento; rechazar o solicitar cambios exige comentario.
- Constraints: Firmante autorizado ⇒ Administrador; un solo Firmante FEA vigente; una regla con aprobación requiere aprobador.

Todas las rutas cuelgan de `/api/v1/`. Errores: `{"codigo": "...", "mensaje": "...", "detalles": {...}}`.

## Comandos de auditoría

```bash
python manage.py verificar_auditoria        # recorre la cadena y detecta alteraciones o huecos
python manage.py exportar_ancla_auditoria   # último hash, para guardarlo fuera de la base de datos
```
