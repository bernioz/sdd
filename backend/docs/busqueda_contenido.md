# Búsqueda dentro del contenido de los archivos (OCR): no implementada

Hoy la búsqueda (HU-10, CU-08) cubre **título, etiquetas y nombre del archivo** (`Documento.busqueda`,
configuración `es_sdd`). Este documento deja anotado qué haría falta para buscar también dentro del
contenido, **sin implementarlo**.

## 1. Extracción de texto

| Formato | Cómo | Observaciones |
|---|---|---|
| PDF con texto | `pdftotext` (poppler) o `pdfminer.six` / `pypdf` | Rápido. Muchos PDF «escaneados» no tienen capa de texto: requieren OCR. |
| PDF escaneado / imágenes (JPG, PNG) | OCR con **Tesseract** + paquete de idioma `spa` (vía `ocrmypdf` para PDF) | Lento (segundos por página) y con errores en documentos de mala calidad, timbres o manuscritos. |
| DOCX / XLSX / PPTX | `python-docx`, `openpyxl`, `python-pptx` | Incluir encabezados, tablas y notas al pie. |
| DOC / XLS antiguos | LibreOffice en modo *headless* para convertir | Dependencia pesada; aislarla. |

Detectar si un PDF tiene texto (p. ej., menos de N caracteres por página ⇒ aplicar OCR).

## 2. Proceso (Celery)

1. Al subir una versión (después del commit), encolar `extraer_texto(version_id)` en una cola propia
   (`ocr`) con workers separados, para no demorar los avisos ni la firma.
2. Guardar el resultado en una **tabla aparte** (`TextoVersion`: versión, texto, `tsvector`, estado
   `PENDIENTE/LISTO/ERROR/SIN_TEXTO`, páginas, motor, duración). No en `Documento`: el texto puede ser
   enorme y el `tsvector` de PostgreSQL tiene un límite de 1 MB.
3. Indexar con `to_tsvector('es_sdd', texto)` con **peso D** (menor que título, etiquetas y archivo), con
   índice GIN. Buscar sobre la versión vigente (o todas, a definir).
4. Integrar en `busqueda.aplicar()` con un `OR` sobre la tabla de texto, sumando su `ts_rank`, y un
   fragmento de contexto con `ts_headline` sobre el texto (no solo el título).
5. Comando de **reindexación** (`manage.py reindexar_contenido`) para cambios de motor, de idioma o de
   configuración, y reintentos de los que quedaron en ERROR.

## 3. Límites y costos

- Tope de páginas por archivo, tope de tiempo por tarea (`soft_time_limit`) y de memoria por worker.
- El OCR consume CPU: dimensionar workers aparte; estimar el volumen (documentos/día × páginas).
- Mostrar en la ficha «Contenido indexado / en proceso / no se pudo leer».

## 4. Seguridad

- **Visibilidad:** el texto extraído debe respetar las mismas reglas que el documento (`documentos_visibles`).
  El fragmento de contexto (*snippet*) puede revelar contenido: nunca devolverlo para documentos que el
  usuario no puede ver, ni en avisos.
- Los extractores procesan archivos no confiables (bombas de descompresión en DOCX, PDF maliciosos):
  ejecutarlos **aislados** (contenedor sin red, usuario sin privilegios, límites de recursos) y después del
  antivirus (R-10).
- Las versiones firmadas no se modifican: el OCR no debe reescribir el PDF (usar `ocrmypdf` solo para
  obtener el texto, guardando el original intacto).
- Al purgar un documento, eliminar también su texto extraído.

## 5. Preguntas para el cliente / abogado

- ¿Se requiere? ¿Para qué categorías? (Puede no ser necesario para documentos ya nativos con texto.)
- ¿Indexar el contenido de documentos **restringidos** o con datos personales (Ley 19.628)? Aumenta la
  superficie de exposición: los administradores podrían encontrarlos por su contenido.
- ¿Plazo aceptable entre la subida y que el contenido sea buscable?
- ¿Servicio externo de OCR (nube)? Implicaría enviar documentos a terceros: requiere validación legal.
