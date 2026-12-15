# Supuestos, decisiones y riesgos

Fuente de verdad: `Historias_de_usuario_y_casos_de_usov2.md` (v0.2, 09/12/2026), que reemplaza a la v0.1
(`Historias_de_usuario_y_casos_de_uso.md`, 07/12/2026).
Este archivo registra lo que **no** está definido en ese documento y cómo se resolvió.
Estados: **Confirmado** (lo validó el responsable del proyecto), **Supuesto** (decisión
técnica provisional, revisable) o **Riesgo** (requiere validación de seguridad o legal).

## 1. Decisiones confirmadas (09/12/2026)

| # | Tema | Decisión |
|---|------|----------|
| C-01 | Firma y formato | Las firmas (FES y FEA) se aplican **solo a PDF**. Las categorías con firma solo aceptarán PDF. |
| C-02 | Quién aprueba | Los administradores **ven** la bandeja de aprobaciones, pero **solo decide el aprobador asignado** a la categoría. |
| C-03 | Acceso de administradores | Los administradores **ven todas las carpetas** (Edición en todas). El resto accede por las áreas de cada carpeta (S-153). |
| C-04 | Cambio de flujo (HU-18, HU-19, CU-07) | ~~Fuera de alcance por ahora.~~ **Revertida en la Fase 2:** se implementa por pedido explícito de esa fase (ver S-60 y S-64). |
| C-05 | Papelera | No se puede enviar a la papelera un documento con alguna versión firmada. En la Fase 1 no se borra nada físicamente. |
| C-06 | Autenticación | Sesión de Django (cookie HttpOnly + CSRF) con TOTP obligatorio para firmantes. |

### Ajuste de requerimientos confirmado en entrevista con el cliente (09/12/2026)

| # | Tema | Decisión |
|---|------|----------|
| C-07 | Firmante asignado | Al subir un documento con firma, el autor elige el firmante en «Enviar a firmar a». La lista incluye solo Firmantes autorizados (FES) y nunca al autor. Si la regla exige FEA, el firmante es automáticamente el Firmante FEA designado. Un único firmante por documento (sin firma múltiple). **Solo el firmante asignado firma.** La sección «Por firmar» muestra solo lo asignado a cada firmante. |
| C-08 | Reasignación de firmante | **No se implementa por ahora.** Queda prevista en el diseño: el firmante vive en `VersionDocumento.firmante` y se cambiaría ahí, antes de la firma y con auditoría. |
| C-09 | Visibilidad | Reemplaza a la confidencialidad. **Restringido:** solo lo ven el autor, el firmante asignado, el aprobador (si el flujo tiene aprobación) y los administradores; la matriz de la carpeta no lo habilita para nadie más. **Público:** lo ven quienes tienen acceso a la carpeta. Se aplica en listados, detalle, descargas, versiones, búsqueda, contadores, bandejas, solicitudes, notificaciones y actividad. |
| C-10 | Administradores y restringidos | Los administradores ven todo, pero cada acceso de un administrador a un documento restringido del que no es participante queda en la auditoría (`documento.restringido_acceso_admin`). |
| C-11 | Avisos neutros | Las notificaciones de documentos restringidos no llevan el título ni el nombre del archivo (por ejemplo, «Tienes un documento por firmar»). |
| C-12 | Aprobación opcional | Se mantiene lo construido. Una categoría sin aprobación va Borrador → Por firmar → Firmado. Ninguna categoría tiene aprobación activada por defecto. No se agregan funciones de aprobación nuevas hasta nuevo aviso. |
| C-13 | Separación de funciones en la firma | **Regla fija:** el autor no puede firmar su propio documento (no depende de `SEPARACION_FUNCIONES`). En la aprobación sigue siendo configurable (S-01). |

### Revisión de la v0.2 (09/12/2026)

| # | Tema | Situación en el backend |
|---|------|-------------------------|
| V-01 | RN-14, RN-16, RN-17, RN-18, HU-36, HU-37, HU-38, CU-01 A5 y CU-03 (solo firma el firmante asignado) | Ya implementados (C-07 a C-13). |
| V-02 | HU-25: filtro por tipo de firma en «Por firmar» | Implementado en la Fase 3 (`/firmas/pendientes/?tipo_firma=`). |
| V-03 | Sección 7, «Firma ahora: solo FES» | Un documento FEA no se firma con el flujo FES (`requiere_fea`); queda para el asistente FEA (CU-04). |
| V-04 | **RN-10** y la sección 7 dicen ahora que «el autor no aprueba» está **Definida**, pero la HU-24 y la RN-15 siguen «por confirmar» | Se mantiene `SEPARACION_FUNCIONES` (activada por defecto: en la práctica ya se cumple). Pregunta P-06. |
| V-05 | **RN-13:** «Excepción: los documentos restringidos se rigen por RN-16» | No queda claro qué cambia en el vencimiento de un restringido. Pregunta P-07; el vencimiento aún no se implementa. |
| V-06 | **CU-09 A3:** al desactivar un usuario con documentos pendientes, advertir y proponer reasignarlos | Pendiente: depende de la reasignación (fuera de alcance, C-08). |
| V-07 | HU-04 / HU-29 a HU-32 / CU-04 (FEA) | Fase siguiente (Fase 2 del documento). |

## 2. Supuestos

### Generales
| # | Supuesto | Motivo |
|---|----------|--------|
| S-01 | RN-10 (separación de funciones) en la **aprobación** se controla con `SEPARACION_FUNCIONES`, **activado** por defecto. En la **firma** ya es una regla fija (C-13). | RN-10 sigue "por confirmar" para la aprobación. |
| S-02 | Si la categoría no tiene reglas y la carpeta tampoco tiene una regla por defecto, la subida se **rechaza** con un error claro (CU-01 A3). | No quedó confirmado; es la opción más segura. |
| S-03 | No se puede subir una nueva versión mientras el documento esté En revisión o Por firmar (CU-05). | Propuesta del propio documento. |
| S-04 | Un cambio en la regla de una categoría solo afecta a documentos nuevos (CU-06 A3). El flujo se congela en el documento. | Propuesta del propio documento. |
| S-05 | Archivos permitidos: PDF, DOCX, XLSX, PPTX, PNG y JPG, hasta 50 MB (configurable). | No está definido. |
| S-06 | Solo los documentos Vigentes y Firmados pasan a Vencido. "Por vencer" = 30 días antes (configurable). | La sección 4 solo define esas transiciones. |
| S-07 | La versión firmada guarda dos hashes: el del original (lo que se firmó) y el del PDF sellado. | Para poder verificar ambos. |
| S-08 | Notificaciones dentro del sistema y por correo. | El canal está "por confirmar" (HU-34). |
| S-09 | "Compartidos conmigo" (HU-14) y la búsqueda dentro del contenido de los archivos quedan fuera de la Fase 1. | Prioridad Baja / por confirmar. |
| S-10 | ~~"Confidencialidad" es una etiqueta informativa.~~ **Reemplazado por la visibilidad Público / Restringido (C-09), que sí afecta al acceso.** | Ajuste del 09/12/2026. |
| S-11 | Zona horaria `America/Santiago`. | El documento menciona la Ley 19.799 (Chile). |

### Fase 0: usuarios, autenticación y carpetas
| # | Supuesto |
|---|----------|
| S-20 | Los usuarios nunca se eliminan: se desactivan. Desactivar a alguien corta sus sesiones al instante. |
| S-21 | Un administrador no puede desactivarse a sí mismo. Tampoco se puede desactivar ni quitar el rol al **último administrador activo**. |
| S-22 | Para quitar el rol Administrador a alguien que es Firmante autorizado, primero hay que quitarle ese permiso (el sistema no lo quita en silencio). |
| S-23 | El Firmante FEA puede tener cualquier rol (el documento no lo restringe). Si se desactiva, conserva la designación pero **deja de ser firmante efectivo** hasta que se reactive o se reasigne. |
| S-24 | El certificado del Firmante FEA (proveedor y vencimiento, HU-04) aún no se registra: solo existe la designación con su historial. Los datos del certificado siguen pendientes con el cliente (sección 5). |
| S-25 | Al crear un usuario, el administrador fija una **contraseña temporal**. El usuario debe cambiarla antes de usar el sistema (la API lo bloquea con `codigo=debe_cambiar_password`). Lo mismo ocurre al restablecerla. |
| S-26 | El doble factor (TOTP con una app autenticadora) es obligatorio para Firmante autorizado y Firmante FEA. Para administradores es opcional (`MFA_OBLIGATORIO_ADMINS`). Si alguien lo activa voluntariamente, se le exige siempre. |
| S-27 | Si a un usuario con sesión abierta se le asigna un permiso de firma, en la siguiente petición debe completar el 2FA (se evalúa en cada petición). |
| S-28 | Quien pierde su dispositivo pide a un administrador que restablezca su 2FA. No hay códigos de respaldo en esta fase. |
| S-29 | Pre-autenticación (contraseña correcta, falta el 2FA): dura 5 minutos y admite 5 intentos de código. Login: 10 intentos por minuto por IP. |
| S-30 | **Herencia de permisos por carpeta:** el nivel efectivo es el del permiso explícito más cercano subiendo por el árbol. Sin ninguno, es Sin acceso. Un "Sin acceso" explícito en una subcarpeta corta la herencia. **Reemplazado por S-153.** |
| S-31 | Un usuario no ve las carpetas a las que no tiene acceso. Si tiene acceso a una subcarpeta pero no a la carpeta padre, esa subcarpeta aparece como raíz de su árbol y las migas de pan omiten los ancestros ocultos (no se revelan ni su nombre ni su id). Una carpeta sin acceso responde **404**, no 403. |
| S-32 | Crear carpetas en la raíz: solo administradores. Crear subcarpetas, renombrar o mover: quien tenga Edición en la carpeta (y en el destino, si se mueve). Eliminar: solo administradores y solo carpetas vacías. |
| S-33 | Los nombres de carpeta son únicos dentro de la misma carpeta padre, sin distinguir mayúsculas. |
| S-34 | La auditoría es visible solo para administradores. La pestaña "Actividad" de cada documento (HU-11) se resolverá en la fase de documentos. |
| S-35 | No se usa el panel `django.contrib.admin`: toda la gestión pasa por la API y sus servicios, para que nada escape a las reglas ni a la auditoría. |

### Fase 1: categorías, documentos y versiones
| # | Supuesto |
|---|----------|
| S-40 | Una categoría puede existir **sin regla** (requiere aprobación y tipo de firma vacíos). En ese caso se aplica la regla por defecto de la carpeta, propia o **heredada del ancestro más cercano** (HU-16). Si la categoría tiene regla, prevalece (RN-02). |
| S-41 | **Cada versión congela su flujo** (aprobación, tipo de firma, aprobador y origen de la regla) al subirse, con las reglas vigentes en ese momento. Un cambio de regla no afecta lo ya subido (CU-06 A3), pero sí a la **siguiente versión** (CU-05 paso 5). |
| S-42 | El aprobador de una regla debe estar activo y tener el permiso Aprobador. Si deja de cumplirlo, las subidas con esa regla se rechazan (`aprobador_no_disponible`) hasta que un administrador lo corrija. |
| S-43 | La categoría de un documento no cambia después de subirlo (el cambio de flujo (S-60) cambia la regla de la versión, no la categoría). Las categorías no se eliminan: se desactivan. Una categoría inactiva no admite nuevas subidas. |
| S-44 | El título es opcional al subir: por defecto se usa el nombre del archivo sin extensión. Las etiquetas se guardan en minúsculas, sin duplicados (máx. 20, de hasta 50 caracteres cada una). |
| S-45 | Los metadatos se editan solo en los estados Vigente, Cambios solicitados, Rechazado y Vencido. Mover un documento a otra carpeta se permite en cualquier estado, con Edición en ambas carpetas. |
| S-46 | Papelera: la ven y la usan quienes tienen Edición en la carpeta. No admite documentos con alguna versión firmada (C-05) ni documentos en curso (Borrador, En revisión, Aprobado, Por firmar). |
| S-47 | El tipo de archivo se determina por su contenido, y la extensión debe coincidir. Se rechazan los documentos de Office con macros. La vista previa en línea solo está disponible para PDF e imágenes. |
| S-48 | Los archivos se guardan con un nombre aleatorio, sin extensión y en solo lectura. Las versiones nunca se borran físicamente. Si una subida falla a mitad de camino, el archivo ya escrito se elimina. |
| S-49 | La búsqueda (HU-10) cubre el título, las etiquetas y el nombre del archivo, sin distinguir mayúsculas ni tildes; deben aparecer todos los términos. El texto resaltado se entrega **escapado** (HTML seguro) con `<mark>`. La búsqueda dentro del contenido de los archivos sigue pendiente (S-09). |
| S-50 | La pestaña Actividad (HU-11) la ve cualquiera con acceso al documento, pero sin IP ni hashes: esos datos quedan solo en la auditoría de administradores. |
| S-51 | "Por vencer" y el paso automático a Vencido (RN-13) se implementarán con Celery en la fase de vencimientos. La función central ya valida que la fecha se haya cumplido. |

### Fase 2: reglas, transiciones, aprobación y cambio de flujo
| # | Supuesto |
|---|----------|
| S-60 | **Reinicio del flujo al aceptar un cambio de flujo.** La sección 4 solo permite volver a Borrador desde Cambios solicitados, Rechazado, Vigente, Firmado y Vencido. Para aplicar un cambio de flujo, la función central permite además *X → Borrador* desde En revisión y Por firmar, **solo** con la marca `por_cambio_flujo` (nunca desde Firmado). Luego el flujo nuevo se aplica desde Borrador, igual que al subir. Ejemplo: Vigente + nuevo flujo con FES → Borrador → Por firmar. |
| S-61 | **El aprobador asignado puede leer y descargar el documento mientras está En revisión**, aunque la matriz de la carpeta no le dé acceso. Es una excepción a RN-11: sin ella no podría decidir. El acceso termina con la decisión. Aplica a documentos **públicos**; en los restringidos el aprobador ya es participante (S-71). **Pendiente de confirmación (P-02).** |
| S-62 | **Separación de funciones (RN-10, `SEPARACION_FUNCIONES`):** no decide quien es autor del documento ni quien subió la versión actual. Tampoco resuelve una solicitud de cambio de flujo quien la creó. |
| S-63 | Respuesta por defecto a P-01: si el autor es el aprobador asignado, la subida **se permite** y el documento queda En revisión. Su decisión queda bloqueada y la pantalla le indica que pida un cambio de flujo para reasignar el aprobador. |
| S-64 | **Solicitudes de cambio de flujo:** las crea quien tiene Edición en la carpeta, con motivo obligatorio, y pueden proponer aprobación, aprobador y tipo de firma. Las resuelve un administrador o el aprobador asignado, con comentario opcional. Solo puede haber una pendiente por documento. No se aceptan si el documento ya está firmado o si se subió una versión nueva desde la solicitud (409). El cambio afecta solo a la versión actual: la siguiente versión vuelve a usar las reglas de la categoría o la carpeta (RN-05). |
| S-65 | **Decisiones de aprobación:** aprobar no exige comentario; rechazar y solicitar cambios sí (RN-12). Las decisiones son de solo inserción, por aplicación y por trigger (`aprobacion_bloquear_cambios`). Un administrador ve la bandeja completa, pero solo decide el aprobador asignado (C-02). |
| S-66 | **Notificaciones:** los servicios ya emiten los eventos (por aprobar, por firmar, decisión, solicitud creada y resuelta) mediante `apps.notificaciones.eventos.notificar`. Por ahora solo se registran en el log; el envío (en el sistema y por correo) llega en la fase de notificaciones. |

### Ajuste de requerimientos (09/12/2026): firmante asignado y visibilidad
| # | Supuesto |
|---|----------|
| S-70 | **Participante** de un documento = su autor, el firmante asignado o el aprobador (solo si el flujo tiene aprobación) de **cualquier** versión. Así no pierde el acceso quien firmó o aprobó una versión anterior. «Un documento restringido que no sea suyo» (C-10) se interpreta como uno del que el administrador no es participante. |
| S-71 | En un documento **restringido**, los participantes lo ven (al menos con Lectura) aunque la matriz de la carpeta no se lo permita. Con Edición en la carpeta conservan la Edición. Nadie más lo ve, salvo los administradores, aunque tenga Edición en la carpeta. |
| S-72 | En un documento **público**, además de la matriz, el firmante asignado puede leerlo mientras está Por firmar (análogo a S-61). Sin esto, un Firmante FEA que no es administrador no podría ver lo que debe firmar. |
| S-73 | La regla fija «el autor no firma» alcanza también a **quien subió la versión actual**. Por lo mismo, quien sube una versión no puede quedar como su firmante. |
| S-74 | Si el Firmante FEA designado es el autor (o quien sube la versión), la subida se **rechaza** (`firmante_es_autor`), porque no hay suplente definido. Ver P-04. |
| S-75 | Una nueva versión **hereda el firmante** de la anterior si el tipo de firma sigue siendo FES y el firmante sigue siendo válido. Quien sube la versión puede elegir otro (es una nueva subida, no una reasignación). En FEA se asigna el designado vigente. |
| S-76 | Al firmar se vuelve a validar que el firmante asignado conserve el permiso (Firmante autorizado y administrador para FES; seguir siendo el designado para FEA). Si lo perdió, nadie puede firmar ese documento hasta que exista la reasignación (C-08, R-16). |
| S-77 | La visibilidad por defecto al subir es **Público**. Solo el autor o un administrador la cambian (`visibilidad_solo_autor`), en los mismos estados en que se editan los metadatos. Migración de datos anteriores: Interna → Público; Confidencial y Restringida → Restringido. |
| S-78 | El acceso del administrador a un restringido ajeno se audita **por documento**: detalle, versiones, descargas, vista previa, integridad, actividad, historial de decisiones, decisión y solicitudes de cambio de flujo. Las filas de un listado o búsqueda no generan un evento cada una. |
| S-79 | Las notificaciones solo llegan a quien puede ver el documento. En las de documentos restringidos tampoco se incluyen el comentario ni el motivo, porque pueden revelar el contenido. El log técnico nunca incluye títulos. |
| S-80 | En las solicitudes de cambio de flujo, si el flujo ya era FES se conserva el firmante: proponer otro sería una reasignación y se rechaza (`reasignacion_no_disponible`). Si se propone FES desde otro flujo, el firmante se elige; si se propone FEA, se asigna el designado. |
| S-81 | Al crear una categoría con tipo de firma sin indicar aprobación, se asume «no requiere aprobación». No hay categorías de ejemplo precargadas en el backend; la única de la base de desarrollo («Humo») no tiene aprobación. |
| S-82 | **«Público» se asume como visible para los usuarios internos del sistema, según la matriz de la carpeta.** No significa acceso anónimo ni externo. **A confirmar con el cliente.** |

### Fase 3: firma electrónica simple (HU-25 a HU-28, CU-03, CU-10)
| # | Supuesto |
|---|----------|
| S-90 | La firma FES exige **dos factores** distintos: la sesión del firmante con TOTP (obligatorio para firmantes, S-26) **y** un código de 6 dígitos enviado a su correo para cada firma. El método registrado en la evidencia es «Código de verificación enviado al correo del firmante + doble factor de la sesión». |
| S-91 | Parámetros (variables de entorno): el código vence en **10 min**, admite **5 intentos**, exige **60 s** entre envíos y un tope de **10 códigos por hora** por firmante. El token de confirmación vence en **5 min** y es de un solo uso. Pedir un código nuevo anula el anterior. Un token equivocado anula la solicitud. |
| S-92 | **El PDF sellado no lleva una firma digital PAdES** (pyHanko), porque no hay un certificado de la organización definido. La integridad se garantiza con las huellas SHA-256 del original, del sellado y del comprobante, guardadas en la evidencia (solo inserción, con trigger) y en la auditoría encadenada. Ver R-18. |
| S-93 | El sello visible va en el pie de **cada página** del original, encima del contenido y sin modificarlo; al final se agrega una **página de firma** con la evidencia y un QR. El comprobante es un PDF aparte que incluye además la huella del PDF sellado. Las fechas se muestran en `America/Santiago` con su desfase UTC. |
| S-94 | El QR lleva un código de verificación aleatorio (`SDD-XXXX-XXXX-XXXX-XXXX`) y la URL `FIRMA_URL_VERIFICACION`. La verificación **exige iniciar sesión y tener acceso al documento** (R-02 sigue abierta). |
| S-95 | Al descargar una versión firmada se entrega el **PDF sellado**; el original se obtiene con `?original=true`. Ambas descargas quedan auditadas. |
| S-96 | Antes de firmar se recalcula la huella del archivo original: si no coincide con la registrada al subirlo, no se firma (`archivo_alterado`). Un PDF protegido con contraseña o dañado no se puede sellar (`pdf_no_sellable`). |
| S-97 | El correo con el código es **siempre neutro** (no incluye el nombre del documento), sea público o restringido (RN-18). |
| S-98 | «Estado de validez» en la pestaña Firmas = las tres huellas recalculadas coinciden con las registradas («Válida» / «Alterada»). Para la FES no hay certificado que validar (CU-10 A1 aplica solo a la FEA). |
| S-99 | Si falla el envío del correo, no se crea la solicitud (`correo_no_enviado`, 503). Si falla la generación del PDF o el guardado, no se firma nada, no quedan archivos huérfanos y el mismo token sirve para reintentar (CU-03 A4). |

### Fase 4: búsqueda, notificaciones y vencimientos (HU-10, HU-34, HU-35, CU-08)
| # | Supuesto |
|---|----------|
| S-100 | **Búsqueda:** búsqueda de texto de PostgreSQL con la configuración `es_sdd` (español + `unaccent`): entiende plurales y conjugaciones, sin distinguir tildes ni mayúsculas. Campos y pesos: título (A), etiquetas (B), nombre del archivo (C); se mantiene con un trigger. Sintaxis de buscador web: `"frase exacta"`, `-excluir`, `o`/`or`. Si la consulta no tiene operadores, también vale la coincidencia por partes de palabra («arrien», «OC-2026»), con menor prioridad. Orden por relevancia, salvo que se pida `orden`. |
| S-101 | La «o» suelta se interpreta como **o lógico** («bodega o local»). Un término de una sola letra rara vez se busca, y es la forma natural en español. |
| S-102 | **El contenido de los archivos no se busca** (sin OCR). Lo que requeriría: `docs/busqueda_contenido.md`. |
| S-103 | Sin resultados, la respuesta incluye `sugerencias` (revisar ortografía, menos palabras, quitar filtros) (CU-08 A1). |
| S-104 | **Notificaciones:** cada aviso se guarda en el sistema en la misma transacción que el hecho que lo origina (si se revierte, no hay aviso) y el correo se envía con Celery después del commit. Si el correo falla, queda pendiente y una tarea lo reintenta cada 10 minutos hasta `NOTIFICACIONES_CORREO_MAX_INTENTOS` (5); luego queda en ERROR. Si la cola no responde, la operación no falla. |
| S-105 | Solo se avisa a usuarios activos que pueden ver el documento. Si un usuario pierde el acceso, sus avisos anteriores se muestran neutros (sin título, sin enlace, sin detalle). En documentos restringidos, el aviso y el correo son siempre neutros (RN-18) y no incluyen el comentario del aprobador. |
| S-106 | Eventos que avisan: por aprobar, por firmar, decisión de aprobación (al autor), solicitud de cambio de flujo y su resolución, documento firmado (al autor), por vencer y vencido (al autor), y cadena de auditoría alterada (a los administradores). No hay preferencias por usuario para desactivar correos (no está en los requerimientos). |
| S-107 | **Vencimientos:** una tarea diaria (Celery beat, 00:15 hora de Chile) pasa a Vencido los documentos Vigente o Firmado cuya fecha ya se cumplió (incluye atrasados si un día no corrió) y avisa al autor. La transición la registra el **sistema** en la auditoría. También se puede ejecutar con `manage.py procesar_vencimientos`. Cada documento se procesa por separado: un error no detiene a los demás. |
| S-108 | «Por vencer»: vence dentro de `DOCUMENTOS_DIAS_POR_VENCER` (30) días. Se avisa al autor **una sola vez** por documento y fecha (si la fecha cambia, se vuelve a avisar). Solo se avisa al autor, no a los lectores. |
| S-109 | No vencen los documentos en la papelera ni los que están en curso (Borrador, En revisión, Por firmar). Los **restringidos vencen igual** que los demás; el aviso solo llega a quien puede verlos (interpretación de RN-13 + RN-16, ver P-07). |
| S-110 | `GET /panel/` entrega los contadores de la pantalla de inicio (por vencer, vencidos, por aprobar, por firmar, avisos no leídos), contando solo lo que el usuario puede ver. |

### Fase 5: FEA y certificado del Firmante FEA (HU-04, HU-29 a HU-32, CU-04)
| # | Supuesto |
|---|----------|
| S-111 | **FES sin QR** (indicación del usuario, 09/12/2026). El PDF sellado y el comprobante ya no llevan QR ni URL de verificación (se eliminó `FIRMA_URL_VERIFICACION`). Se mantiene el código `SDD-XXXX-…` impreso, que se puede buscar dentro del sistema (`/firmas/verificar/{codigo}/`; desde el 14/12/2026 solo administradores, S-142). Reemplaza en parte a S-94. El QR queda como idea futura (S-143). |
| S-112 | **El método de la FEA está por definir** (manual asistido o API del proveedor; el usuario lo conversará con el cliente). «Firmar con FEA» valida las precondiciones de CU-04 y responde `503 fea_no_disponible`. No se implementó la validación con pyHanko; lo que requiere está en `docs/fea.md`. |
| S-113 | **Botones de firma en la API:** `acciones_firma.fes` y `acciones_firma.fea` (visible, habilitado, código y motivo). Un botón es visible si el documento está Por firmar con ese tipo de firma; administradores y lectores lo ven deshabilitado (HU-29). |
| S-114 | **Certificado FEA:** se registran sus datos (proveedor, vencimiento y, opcionalmente, número de serie y observaciones), no el archivo (D-03). Solo los administradores lo registran; lo ven los administradores y el Firmante FEA. Renovar deja el anterior en el historial. No se registra un certificado ya vencido. |
| S-115 | El certificado pertenece a la designación vigente: al reasignar el Firmante FEA, el certificado anterior deja de contar y hay que registrar el del nuevo. |
| S-116 | Estados: **Por vencer** desde 30 días antes (`FIRMA_FEA_DIAS_AVISO_CERTIFICADO`), **Vencido** desde el día siguiente a la fecha de vencimiento. Sin certificado, o con el certificado vencido, no se puede iniciar la FEA (CU-04 A5). |
| S-117 | Aviso (HU-32): una tarea diaria (08:00) avisa a los administradores y al Firmante FEA una vez al entrar en «Por vencer» y otra vez al vencer, dentro del sistema y por correo. `/panel/` muestra `certificado_fea` destacado si está por vencer, vencido o falta. |

### Fase 6: conexión con el frontend (Next.js)

| # | Supuesto |
|---|----------|
| S-118 | El frontend habla con Django por el mismo origen: Next.js reenvía `/api/v1/*` a `DJANGO_API_URL` (por defecto `http://127.0.0.1:8000`) y conserva la barra final (`skipTrailingSlashRedirect`). Así funcionan la cookie de sesión y el CSRF sin abrir CORS. |
| S-119 | Nuevo endpoint de solo lectura `GET /aprobadores-disponibles/` (usuarios activos con `es_aprobador`): un usuario que no es administrador lo necesita para proponer un aprobador en una solicitud de cambio de flujo, y `/usuarios/` es solo para administradores. Expone solo nombre y correo. |
| S-120 | «Compartidos conmigo» del diseño original se reemplazó por Favoritos (no existe la función de compartir; el acceso se da con permisos por carpeta). **Los favoritos se eliminaron después (S-144).** Los **comentarios** del diseño se quitaron: no están en las historias de usuario. |
| S-121 | ~~Reemplazado por S-137 (14/12/2026).~~ **«Crear archivo» (oficios y memorándums) sigue usando Payload** sin cambios: no existe en la API de Django. Lo que se crea ahí no aparece en Documentos. Queda pendiente decidir si se migra. |
| S-122 | Se quitó el selector de perfil de prueba: la navegación depende del usuario real (rol, aprobador, firmante). |
| S-123 | ~~En desarrollo, los correos se guardan como archivos en `backend/correos_dev/`.~~ **Reemplazado (14/12/2026, pedido del usuario):** en desarrollo todos los correos (2FA, firma FES, avisos) se envían por SMTP al buzón de pruebas **Mailpit** (`docker compose`, SMTP `localhost:1025`, web `http://localhost:8025`); no sale correo real. El backend de archivo queda como alternativa sin Docker. Mailpit es solo para desarrollo: en producción `EMAIL_*` debe apuntar al servidor SMTP institucional (pendiente de definir). |
| S-124 | `manage.py crear_datos_prueba` (solo con `DEBUG=True`, idempotente) crea los 4 perfiles (ver S-126), sus áreas, carpetas con permisos, categorías sin aprobación y documentos de ejemplo. No se debe usar en producción. |
| S-125 | **Código de 2FA fijo en desarrollo** (pedido del usuario, 09/12/2026; ajustado el 14/12/2026 con S-129): con `DEBUG=True` y `MFA_CODIGO_FIJO_DEV=111111`, el código de inicio de sesión que se envía por correo es siempre `111111`. Sin `DEBUG` se ignora y el código es aleatorio. **No afecta a los códigos de firma FES**, que siguen siendo aleatorios. Desde el 14/12/2026 el `.env` local lo deja **vacío** (código aleatorio, leído en Mailpit; ver S-123). |

### Perfiles, áreas y doble factor por correo (decisión del usuario, 14/12/2026)

| # | Supuesto |
|---|----------|
| S-126 | **Cuatro perfiles** reemplazan a «Administrador / Usuario + permisos sueltos» (deja sin efecto HU-01/HU-03 en lo que toca a roles y **invierte RN-08**: antes solo un administrador podía ser firmante autorizado, ahora **el administrador no firma**). **Administrador:** explora todos los documentos, da permisos, ve la auditoría, gestiona usuarios y áreas, sube y crea archivos; no firma. **Firmante FEA:** ve y sube archivos (según permisos por carpeta), firma con FES y FEA y ve la lista de usuarios y sus áreas; no ve la auditoría. **Firmante FES:** igual que el anterior, pero solo firma con FES y no ve la lista de usuarios. **Usuario:** sube y crea archivos (según permisos por carpeta). La capacidad de firmar FES se deriva del perfil (ya no hay un interruptor aparte). |
| S-127 | **(Reemplazado por S-148.)** **La etapa de aprobación queda oculta** por ahora (pedido del usuario). El backend la conserva, pero el frontend no muestra «Por aprobar», la métrica, el botón «Decidir aprobación», ni la opción en reglas y cambios de flujo (`APROBACION_VISIBLE = false` en `lib/textos.ts`). Las categorías de prueba no la usan. Si una regla antigua la exige, el documento quedaría En revisión sin un botón visible: no crear reglas con aprobación mientras esté oculta. |
| S-128 | **El perfil Firmante FEA va sincronizado con la designación** (RN-09, sigue siendo una sola persona). Asignar el perfil a otra persona exige confirmar la reasignación; quien lo tenía pasa a **Firmante FES** (sigue firmando FES). Quitar el perfil cierra la designación. Un administrador no puede ser Firmante FEA. Restricción de BD: un solo usuario activo con perfil FIRMANTE_FEA. Si se reactiva a un ex Firmante FEA cuando ya hay otro, vuelve como Firmante FES. |
| S-129 | **Doble factor por correo para todos los perfiles** (reemplaza la app autenticadora TOTP y el QR). Tras la contraseña se envía un código de 6 dígitos al correo; vence en `MFA_CODIGO_SEGUNDOS` (10 min), sirve una vez, se puede reenviar cada `MFA_ESPERA_REENVIO_SEGUNDOS` (30 s; el reenvío invalida el anterior) y se mantiene el bloqueo tras `MFA_MAX_INTENTOS`. Desaparecen `restablecer-2fa`, `2fa/configurar/` y `2fa/confirmar/`. |
| S-130 | **Áreas administrables** (`/areas/`, alta, renombrar y desactivar con auditoría; no se borran para conservar el historial). Cada usuario tiene una o ninguna. Un área desactivada no se puede asignar a nuevas personas, pero quienes ya la tienen la conservan. |
| S-131 | **Lista de usuarios** (`GET /directorio/`): nombre, correo, perfil y área, solo lectura. La ven el administrador y el Firmante FEA; las áreas (`GET /areas/`) se leen con el mismo permiso y solo el administrador las modifica. |
| S-132 | **Los firmantes ven documentos según los permisos por carpeta**, como cualquier persona (antes eran administradores y veían todo). Se mantiene la excepción S-72: el firmante asignado puede leer el documento mientras espera su firma, aunque no tenga permiso en la carpeta. **Reemplazado por S-153.** |
| S-133 | La base de desarrollo se reinició para el cambio de perfiles (se borraron los usuarios y documentos de prueba anteriores). Usuarios nuevos con contraseñas simples (ver README); `crear_datos_prueba` las fija sin pasar por los validadores de contraseña. |

### Crear archivo: borradores y PDF (pedido del usuario, 14/12/2026)

| # | Supuesto |
|---|----------|
| S-134 | **Los borradores son privados de quien los crea**: la API (`/borradores/`) solo devuelve los propios; a cualquier otra persona, administrador incluido, le responde 404. La auditoría registra que se creó, guardó, eliminó o convirtió un borrador (y cuántos anexos tenía), pero **nunca su título ni su texto**. Límites: 200 borradores por persona y 5 anexos PDF de hasta 10 MB por borrador (`REDACCION_MAX_BORRADORES`, `REDACCION_MAX_ANEXOS`, `REDACCION_ANEXO_MAX_MB`). |
| S-135 | **El cuerpo es un solo texto continuo** (editor TipTap) con negrita, cursiva, subrayado, listas y cuadros insertados en medio, sin partir el texto. El backend acepta solo esa lista blanca (sin enlaces, imágenes, títulos ni celdas combinadas; máx. 20 cuadros de 60 × 10 y 100.000 caracteres) y reconstruye el contenido validado. |
| S-136 | **La numeración del oficio/memorándum no está definida**: el PDF dice «N° S/N / año». Pendiente con el cliente: quién asigna el número, si es correlativo por tipo y año, y en qué momento (al crear o al firmar). |
| S-137 | **«Crear archivo» ya no usa Payload.** Al crear, Django genera el PDF en formato oficio (216 × 330 mm, membrete, referencia, A/DE, cuerpo, firma y distribución) con los anexos al final, y lo sube con el mismo servicio que «Subir archivo» (permiso de Edición en la carpeta, flujo según la categoría, firmante FES si corresponde). El documento queda en la carpeta elegida y el borrador se elimina. Si la subida falla, el borrador se conserva. |
| S-138 | El remitente se completa por defecto con el nombre (y el cargo, si lo tiene) de quien redacta; se puede cambiar. |

### Sello de la FES y verificación (decisión del usuario, 14/12/2026)

| # | Supuesto |
|---|----------|
| S-139 | **Sin página de firma al final del PDF.** El PDF sellado tiene las mismas páginas que el original. La evidencia completa (firmante, correo, IP, método, huellas SHA-256, código) queda en el **comprobante** (PDF aparte, pestaña «Firmas») y en la auditoría. Ley 19.799 no exige una página de firma para la FES. |
| S-140 | **Marcas visibles de la firma:** (a) **leyenda en el pie de cada página**, en una línea bajo el pie del oficio, con firmante, cargo, fecha y código; (b) **timbre sobre el nombre del firmante** (nombre, cargo, fecha y código), solo en documentos hechos con «Crear archivo»: el generador reserva ese espacio y guarda su posición en la versión (`zona_firma`). En los **PDF subidos** no se sabe dónde va la firma: llevan solo la leyenda. Una zona inválida se ignora. Por ahora hay **un solo firmante** por documento. |
| S-141 | **Cargo del firmante:** nuevo campo `cargo` en el usuario (lo edita el administrador). Se copia en la firma al firmar (`cargo_firmante`) para que la verificación muestre lo mismo que quedó impreso aunque después cambie. Sin cargo, el timbre y la leyenda lo omiten. |
| S-142 | **Verificar firma por código: solo administradores** por ahora (pestaña Administración › Verificar firma; `GET /firmas/verificar/{codigo}/` responde 403 a otros perfiles). Muestra documento, firmante, cargo, fecha, tipo e integridad; la consulta queda auditada. |
| S-143 | **QR de verificación: idea futura, no se implementa** (se mantiene S-111). Requeriría una página de verificación **pública** (sin sesión) y decidir qué datos ve cualquiera que escanee (ver P-08). Si algún día se necesita, se agrega sin cambiar el sello: el QR llevaría el mismo código. |
| S-144 | **Sin favoritos** (decisión del usuario, 14/12/2026: no son útiles para ningún perfil). Se eliminaron el modelo `Favorito` (migración `documentos.0007`, se borra la tabla y las marcas existentes), el endpoint `/documentos/{id}/favorito/`, el filtro `favoritos`, el campo `es_favorito` y, en la web, la estrella del detalle, la pestaña y la acción masiva. Se aparta de la HU-13, que los mencionaba. |
| S-145 | **Modo oscuro** (pedido del usuario, 14/12/2026). Botón sol/luna en la barra superior. La preferencia se guarda **en el navegador** (`localStorage`), no en la cuenta; si no hay preferencia, sigue la del sistema operativo. La vista previa del oficio se mantiene en papel blanco. Los estilos oscuros se generan desde `styles.css` con `corepack pnpm tema:oscuro` (hay que volver a correrlo cuando cambie `styles.css`); los ajustes manuales van en `tema-oscuro-extra.css`. |
| S-146 | **Crear subcarpetas desde «Nueva carpeta»:** el formulario tiene un campo «Crear dentro de» con el árbol de carpetas; por defecto propone la carpeta abierta. Solo se listan las carpetas con Edición (todas, para un administrador); la opción de carpeta principal aparece solo para administradores (regla ya existente en el backend). Quien no tiene Edición en ninguna carpeta no ve el botón. |
| S-147 | **Timbre FES también en PDFs subidos, y el firmante puede moverlo** (decisión del usuario, 14/12/2026; reemplaza la parte de S-140 que dejaba solo la leyenda en los PDF subidos). Posición por defecto: en los oficios de «Crear archivo», sobre el nombre del firmante; en los PDF subidos, en la última página, abajo a la derecha, sobre la leyenda. Al firmar, el firmante ve la vista previa con el timbre y puede arrastrarlo o cambiar de página; la posición usada queda en la firma (`zona_timbre`) y en la auditoría (con `movido`). Una posición fuera de la hoja se rechaza y no se firma. **Límites:** los documentos ya firmados no se pueden timbrar (el PDF firmado es inmutable); en páginas con rotación (`/Rotate`) la vista previa puede no coincidir con la posición final. |
| S-148 | **Aprueba quien firma** (decisión del usuario, 15/12/2026; reemplaza S-127 y resuelve D-06). Todo documento con firma (FES o FEA) pasa primero por la revisión de su **firmante asignado**: lo aprueba, solicita cambios o lo rechaza (los dos últimos con comentario obligatorio, que recibe el autor). Al aprobarlo pasa solo a «Por firmar». Se puede «Aprobar y firmar»: se aprueba y la firma se abre de inmediato; si el firmante la cancela, el documento queda aprobado en «Por firmar». Quien aprueba y firma no recibe además el aviso «por firmar». En las reglas, la opción «Requiere aprobación» y su aprobador solo aplican a documentos **sin firma** (siguen ocultas en la interfaz). Aprueban solo los firmantes (Firmante FES y Firmante FEA; el permiso «Aprobador» antiguo se conserva para reglas sin firma). La pantalla «Por firmar» pasa a llamarse **«Por revisar y firmar»**, con dos pestañas; el filtro FES/FEA solo lo ve el Firmante FEA. Los documentos subidos antes de este cambio conservan su flujo congelado (los que ya estaban «Por firmar» se firman sin revisión). |
| S-149 | **Seguimiento de mis documentos y «Cambios de flujo» solo para firmantes y administradores** (pedido del usuario, 15/12/2026). Nueva pantalla «Seguimiento» (menú Documentos, para todos): los documentos que subió la persona (sin papelera y dentro de lo que puede ver), con su etapa, quién lo tiene (el firmante asignado), el comentario si se lo devolvieron y el botón «Descargar firmado» cuando ya está firmado (`GET /documentos/seguimiento/?etapa=en_curso\|devueltos\|terminados`). El perfil Usuario deja de ver la pantalla «Cambios de flujo» (y el menú Pendientes, que quedaba vacío); la API de solicitudes no cambia y desde el detalle aún puede solicitar un cambio. |
| S-150 | **Los Firmantes FES también ven la lista de usuarios y sus áreas** (pedido del usuario, 15/12/2026; amplía S-131). `GET /directorio/` y la lectura de `/areas/` quedan para administrador y firmantes FES y FEA; solo el administrador modifica áreas. El perfil Usuario sigue sin acceso. |
| S-151 | **Restablecer la contraseña olvidada desde el inicio de sesión** (pedido del usuario, 15/12/2026; se mantiene el restablecimiento por el administrador). «¿Olvidaste tu contraseña?» pide el correo y envía un **código de 6 dígitos** (no un enlace: la aplicación no tiene rutas por URL). La respuesta es igual exista o no la cuenta, y a cuentas desactivadas no se envía nada. El código vence como el del 2FA (`MFA_CODIGO_SEGUNDOS`), sirve una vez, admite `MFA_MAX_INTENTOS` intentos y se puede reenviar con la misma espera; en la sesión solo se guarda su huella HMAC. Con el código se fija la contraseña nueva (mismos validadores), se quita la marca de contraseña temporal, se cierran las sesiones abiertas y se avisa por correo; **no inicia sesión**: se entra después con la contraseña nueva y el código 2FA. Auditoría: `auth.password_recuperacion_solicitada`, `auth.password_recuperacion_fallida`, `auth.password_recuperada`. En desarrollo, el código es el fijo de S-125. |
| S-152 | **FEA manual** (decisión del usuario, 15/12/2026; resuelve el método de D-03). El Firmante FEA asignado descarga el PDF pendiente, lo firma **fuera del sistema** con su certificado y **sube el PDF firmado (obligatorio)** en «Firmar con FEA» (`POST /documentos/{id}/firma-fea/subir/`). El sistema solo comprueba que sea un PDF válido (tamaño, tipo, antivirus) con **al menos una firma digital incrustada** (`pdf_sin_firma_digital`); **no valida** la criptografía, el certificado, su cadena ni la revocación (queda para pyHanko, docs/fea.md). El PDF subido se guarda tal cual, sin el sello visible de la FES, como el archivo firmado de la versión (lo que entrega «Descargar»); el original se conserva. Evidencia: `Firma` con método `FEA_MANUAL`, sin solicitud de código, con `detalle_fea` (archivo subido, firmas detectadas con nombre/fecha/formato declarados, si el PDF empieza con los bytes del original, aviso del certificado) y comprobante. **El certificado registrado ya no bloquea**: si falta o venció se advierte y queda anotado (sigue el aviso de vencimiento de HU-32). Riesgo: sin validar el certificado, un PDF firmado por otra persona o con otro contenido sería aceptado; la responsabilidad queda en el Firmante FEA y en la evidencia. |
| S-153 | **Acceso por áreas, no por persona** (decisión del usuario, 15/12/2026; reemplaza la matriz por persona de HU-05/RN-11, S-30 y S-132). Cada carpeta tiene **una o varias áreas** con acceso, y las subcarpetas lo heredan (una subcarpeta puede sumar áreas; ya no existe el «Sin acceso» que cortaba la herencia). **Usuarios del área:** ven la carpeta, descargan lo que hay y **suben** archivos; **solo modifican lo que subieron ellos** (metadatos, nuevas versiones, papelera, cambio de flujo); lo ajeno lo ven en Solo lectura. El autor sigue viendo sus documentos aunque su área pierda el acceso, pero ya no los modifica. **Firmantes FES y FEA:** ven **todas las carpetas** y los documentos **públicos** de todas las áreas (los restringidos, solo si participan, S-70); suben solo donde su área tiene acceso o en carpetas compartidas. **Carpetas compartidas** (p. ej. circulares y reglamentos; marca «compartida», heredable): las ven todos los usuarios con área; **suben solo los firmantes FES/FEA y los administradores**. **Sin área (o con el área desactivada): no se ve ninguna carpeta.** **Solo el administrador crea, renombra, mueve y elimina carpetas** y configura su acceso (`GET/PUT /carpetas/{id}/acceso/`, auditado como `carpeta.acceso_cambiado`). **Un documento con alguna versión firmada no admite nuevas versiones ni cambio de flujo** (409 `documento_firmado`), **salvo para un administrador**, que puede subir una versión corregida para arreglar errores (la firmada se conserva, el flujo se reinicia y el evento `documento.version_creada` lleva `correccion_de_firmado_por_admin`). El administrador interviene lo mínimo: su rol es corregir errores y resolver problemas. Migración: cada permiso por persona (Lectura o Edición) de alguien con área dio acceso a **su área** en esa carpeta (por eso un área puede haber quedado con más acceso que antes); los «Sin acceso» y los permisos de personas sin área se descartaron. |
| S-154 | **Portada de Administración** (decisión del usuario, 15/12/2026). Administración se ordena en un **menú lateral agrupado** (Personas: Usuarios, Áreas · Documentos: Carpetas y acceso, Categorías y reglas · Firma: Firmante FEA, Verificar firma · Seguridad: Registro de actividad) con un **Resumen** como portada (`GET /administracion/resumen/`, solo administradores, solo lectura). Alertas: usuarios sin área, carpetas sin ningún área ni compartidas, categorías sin regla propia, sin Firmante FEA o sin certificado, certificado por vencer (**aviso desde 30 días, en rojo desde 7**: `FIRMA_FEA_DIAS_AVISO_CERTIFICADO`, `FIRMA_FEA_DIAS_CRITICO_CERTIFICADO`), documentos **estancados** (En revisión, Aprobado o Por firmar hace **más de 7 días**: `ADMIN_DIAS_DOCUMENTO_ESTANCADO`) y registro alterado. La integridad del registro es la de la **última verificación** (tarea nocturna o botón «Verificar integridad»); el resumen no recorre la cadena en cada visita. |

## 3. Riesgos que requieren validación

| # | Riesgo | Recomendación |
|---|--------|---------------|
| R-01 | **Validez legal de la FES (Ley 19.799).** Un código por correo más la evidencia registrada constituye una FES, pero si basta para cada tipo de documento lo debe validar un abogado. | Validar con asesoría legal qué categorías exigen FEA. |
| R-02 | **El QR del PDF firmado:** si apunta a una página pública de verificación, expone metadatos fuera del sistema. | Propuesta: el QR lleva el código del comprobante y una URL que exige iniciar sesión. La verificación pública requiere una decisión explícita. |
| R-03 | **La auditoría encadenada detecta, pero no impide**, que alguien con privilegios de dueño de la tabla reescriba la cadena completa. | Guardar periódicamente el ancla (`manage.py exportar_ancla_auditoria`) fuera de la base de datos, en correo o almacenamiento WORM. |
| R-04 | **Los triggers se pueden desactivar** si se tiene el rol dueño de la tabla. | En producción, la aplicación debe conectarse con un rol que **no** sea dueño de las tablas (solo `SELECT, INSERT` sobre la auditoría). Las migraciones se ejecutan con otro rol. |
| R-05 | **El trigger protege la fila, no el archivo en disco.** | La integridad del archivo se detecta por hash. Para producción, usar almacenamiento inmutable (*object lock*). |
| R-06 | **IP en la evidencia detrás de un proxy:** si se confía en `X-Forwarded-For` sin control, el cliente puede falsear su IP. | Configurar `NUM_PROXIES_CONFIABLES` con el número exacto de proxies propios. |
| R-07 | **El secreto TOTP se guarda sin cifrar** en la base de datos (comportamiento de `django-otp`). | Proteger los respaldos de la base de datos y evaluar cifrado a nivel de columna o disco. |
| R-08 | **Primer enrolamiento del 2FA:** quien conozca la contraseña de un firmante que todavía no configuró su 2FA podría enrolar su propio dispositivo. | Entregar las contraseñas temporales por un canal seguro y pedir a los firmantes que configuren el 2FA de inmediato. Alternativa futura: enrolamiento iniciado por un administrador. |
| R-10 | **Sin antivirus configurado**, los archivos no se escanean (el sistema lo advierte en el log). | Configurar `ANTIVIRUS_BACKEND` (por ejemplo, ClamAV) antes de producción. |
| R-11 | **Contenido activo en PDF** (JavaScript, adjuntos embebidos): se valida el tipo, pero no se sanea el contenido. La vista previa se entrega con `Content-Security-Policy: default-src 'none'` y `nosniff`. | El antivirus mitiga el riesgo. Evaluar sanear o rasterizar los PDF si se requiere más. |
| R-12 | **La extensión `unaccent` de PostgreSQL** se crea en la migración y necesita privilegios para crear extensiones. | En producción, que la cree un DBA antes de migrar. |
| R-13 | **El límite de tamaño se valida después de recibir el archivo.** | Configurar también el límite en el proxy inverso (por ejemplo, `client_max_body_size` en nginx). |
| R-14 | **Acceso implícito del aprobador (S-61):** un aprobador puede leer documentos de carpetas en las que no tiene permiso. Si la carpeta es confidencial, la regla de la categoría expone el documento. | Confirmar con el negocio (P-02). Alternativa: exigir Lectura en la carpeta al configurar el aprobador de la regla. |
| R-15 | **Insinuación por carpetas:** eliminar una carpeta que contiene un documento restringido falla con «La carpeta no está vacía», aunque el usuario no vea ningún documento en ella. | Aceptable (no revela título ni cantidad). Alternativa: que solo un administrador elimine carpetas con documentos restringidos. |
| R-16 | **Documentos bloqueados sin reasignación:** si el firmante asignado pierde el permiso, se desactiva o cambia el Firmante FEA designado, el documento queda Por firmar sin nadie que pueda firmarlo. | Definir pronto la reasignación de firmante (C-08) y el suplente FEA (P-04). Mientras tanto: subir una nueva versión (FES, elige otro firmante) o aceptar un cambio de flujo. |
| R-17 | **Visibilidad y validez legal:** un documento Restringido sigue siendo visible para todos los administradores. Si hay documentos que ni siquiera los administradores deberían ver (por ejemplo, datos sensibles de la Ley 19.628), esto no lo cubre. | Validar con el cliente o un abogado si se necesita un nivel adicional. |
| R-18 | **Validez y fuerza probatoria de la FES (Ley 19.799).** Sin firma digital PAdES, la prueba de que el PDF no se alteró depende de las huellas guardadas en el sistema (y de que la base de datos y la auditoría estén protegidas, R-03 y R-04). Un tercero no puede verificarlo de forma independiente. | ⚠️ Validar con un abogado si basta para los documentos FES. Alternativa: sellar con un certificado de la organización (pyHanko, PAdES) y sello de tiempo (TSA). |
| R-19 | **El código viaja por correo.** Si el correo del firmante está comprometido, el segundo factor de la firma también. El TOTP de la sesión lo mitiga. | Usar correo corporativo con MFA. Evaluar enviar el código también por otro canal. |
| R-20 | **El correo de producción no está configurado** (por defecto se usa la consola). | Configurar `EMAIL_*` (SMTP con TLS) antes de producción; sin él, no se puede firmar. |
| R-21 | **El correo de los avisos sale del sistema:** aunque se omiten los títulos de los restringidos, el asunto de los públicos sí viaja por correo (y queda en servidores de terceros si el correo es externo). | Confirmar con el cliente; alternativa: correos siempre neutros. |
| R-22 | **El vencimiento automático cambia el estado legal aparente de un documento** (Firmado → Vencido) sin intervención humana. | Validar con el negocio/abogado que «Vencido» no invalida la firma ya realizada (la evidencia se conserva intacta). |
| R-23 | Si Celery beat no está corriendo, **los documentos no vencen** ni se reenvían correos. | Monitorear beat en producción (o programar `procesar_vencimientos` con cron como respaldo). |
| R-24 | **Sin QR, un tercero que recibe el PDF firmado no tiene forma directa de verificarlo**; debe pedir a alguien con acceso que busque el código en el sistema. | Aceptado mientras la FES se termina de definir. Retomar con P-08. |
| R-25 | **Documentos FEA bloqueados mientras no se defina el método:** las categorías que exijan FEA dejarán los documentos en Por firmar sin poder completarse. | No configurar categorías con FEA en producción hasta definir el método, o aceptar un cambio de flujo (CU-07). |
| R-26 | **Usuarios de prueba con contraseñas conocidas** (`crear_datos_prueba`). | El comando se niega a correr sin `DEBUG`; no ejecutarlo en una base que vaya a producción y borrar esos usuarios antes de salir a producción. |
| R-27 | **El código fijo de 2FA anula el doble factor** si llegara a producción con `DEBUG=True`. | Producción siempre con `DJANGO_DEBUG=False` y `MFA_CODIGO_FIJO_DEV` vacío; revisarlo en la lista de salida a producción. |
| R-28 | **El doble factor por correo es más débil que una app autenticadora**: quien controle el correo de la persona (contraseña del correo filtrada, reenvío automático, sesión abierta) entra al sistema. Además, **el inicio de sesión y la firma FES usan el mismo canal** (correo), así que comprometer el correo permite entrar *y* firmar FES. Para la FES esto debilita el vínculo «firma ↔ persona» que justifica su valor probatorio. | Validar con el área legal. Opciones: volver a TOTP para firmantes, usar otro canal para el código de firma (SMS o app), o exigir que el correo institucional tenga su propio 2FA. |
| R-30 | **El PDF generado usa Helvetica**, que solo cubre el alfabeto latino: caracteres fuera de él (p. ej. emojis o algunos símbolos) no se ven en el PDF. Tampoco es PDF/A (archivo a largo plazo). | Si se requiere PDF/A o una tipografía institucional, incorporar la fuente al backend y validar el formato con el área legal o de archivo. |
| R-31 | **El formato del oficio es una aproximación al de la Corporación** (membrete, márgenes y orden de los bloques). | Validar el PDF con quien redacta oficios hoy antes de usarlo oficialmente. |
| R-29 | **El Firmante FEA ve la lista completa de usuarios y áreas** (correo incluido). Es un dato personal de otras personas. | Confirmar que es lo deseado; si no, quitar el correo de `/directorio/`. |
| R-09 | **La inserción en la auditoría está serializada** (un *advisory lock*) para que la cadena no se bifurque. Limita la concurrencia de escritura. | Suficiente para el volumen esperado de una organización. Revisar si el volumen crece mucho. |

## 4. Preguntas abiertas para la próxima fase

| # | Pregunta |
|---|----------|
| P-01 | Con RN-10 activa, ¿qué pasa si el **autor es el aprobador asignado** a la categoría? Hoy el documento quedaría En revisión sin nadie que pueda decidir. Opciones: rechazar la subida, derivarlo a un aprobador alternativo o dejar que un administrador lo resuelva. **Supuesto mientras tanto: S-63.** |
| P-02 | ¿Confirmas que el aprobador asignado puede leer el documento pendiente aunque no tenga permiso en la carpeta (S-61, R-14)? La alternativa es exigirle Lectura en la carpeta. |
| P-03 | ¿Confirmas el reinicio del flujo desde En revisión o Por firmar al aceptar un cambio de flujo (S-60)? Son transiciones que no están en la sección 4. |
| P-04 | ¿Qué pasa si el Firmante FEA designado sube un documento que exige FEA? Hoy se rechaza (S-74). Depende de que exista un suplente. |
| P-05 | ¿«Público» significa visible para todos los usuarios internos según la carpeta (S-82)? |
| P-06 | La v0.2 marca como **Definida** la regla «el autor no aprueba» (RN-10, sección 7), pero la HU-24 y la RN-15 siguen «por confirmar». ¿La dejamos fija como en la firma o configurable? |
| P-07 | (Supuesto mientras tanto: S-109.) RN-13: ¿qué significa que los documentos restringidos «se rigen por RN-16» para el vencimiento? ¿No vencen, o vencen pero solo se avisa a los participantes? |
| P-08 | ¿La verificación del QR debe ser pública (sin iniciar sesión)? Hoy exige sesión y acceso (S-94, R-02). |

## 5. Pendiente de definición con el cliente (ajuste del 09/12/2026)

| # | Tema | Estado |
|---|------|--------|
| D-01 | **Lista de categorías** del negocio y la regla de cada una (aprobación y tipo de firma). | Pendiente. Ninguna categoría tiene aprobación por defecto (C-12, S-81). |
| D-02 | **Tiempo de conservación de los archivos** (versiones, firmados, papelera, auditoría). | Pendiente. Hoy no se borra nada físicamente (C-05). |
| D-03 | (Ver `docs/fea.md`.) **Datos del certificado FEA:** proveedor (entidad acreditada), soporte (token físico o firma en la nube), vencimiento y herramienta de firma. | Pendiente. Condiciona la Fase 3 (integración de la firma FEA). |
| D-04 | **Suplente del Firmante FEA** (ausencias, vencimiento del certificado o cuando el designado es el autor). | Pendiente (P-04, S-74, R-16). |
| D-05 | **Reasignación de firmante.** | Fuera de alcance por ahora; prevista en el diseño (C-08). |
| D-06 | **Si se usará la aprobación.** | Resuelto: sí, la da el firmante asignado antes de firmar (S-148). |
| D-07 | **Alcance de «Público»** (S-82, P-05). | A confirmar. |
