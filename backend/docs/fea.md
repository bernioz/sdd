# Firma electrónica avanzada (FEA)

**S-161 (16/12/2026): FirmaGob integrado en ambiente de pruebas.** Con `FIRMAGOB_ACTIVO=true`, «Firmar con FEA» firma
con la API de FirmaGob (`POST /documentos/{id}/firma-fea/firmagob/` `{otp}`; cliente en `apps/firmas/firmagob.py`). La
opción manual de abajo sigue disponible como respaldo. Variables en `.env.example`; supuestos y pendientes en S-161.

**Estado (15/12/2026, S-152): implementada la opción A, manual, sin validación criptográfica.**

- `POST /documentos/{id}/firma-fea/iniciar/`: valida que el usuario sea el Firmante FEA asignado (no el autor), que el
  documento esté Por firmar con FEA y sea PDF. Devuelve `aviso_certificado` si el certificado registrado falta o
  venció (ya no bloquea).
- El firmante descarga el PDF (`/documentos/{id}/descargar/`), lo firma fuera con su certificado y lo sube con
  `POST /documentos/{id}/firma-fea/subir/` (multipart `archivo`).
- Se exige un PDF válido con al menos una firma digital incrustada (`apps/firmas/pdf.py::firmas_digitales`). El PDF
  subido queda como archivo firmado de la versión, sin re-sellar; evidencia en `Firma.detalle_fea`.
- Pendiente (opcional): los puntos 1 a 5 de validación con pyHanko descritos abajo.

Lógica en `apps/firmas/fea.py`.

**Probar sin el certificado (solo desarrollo):** `python manage.py simular_firma_fea pendiente.pdf [salida.pdf] [--nombre "..."]`
agrega al final del PDF un campo de firma digital simulado (no criptográfico), como una actualización incremental, y deja
el resultado listo para subirlo en «Firmar con FEA».

## Opción A: manual asistida (CU-04, lo planificado)

Flujo:

1. Confirmar.
2. Descargar el PDF pendiente.
3. Firmar fuera del sistema con la herramienta del firmante.
4. Subir el PDF firmado.
5. El sistema valida.

Requiere:

- **Modelo `SolicitudFirmaFEA`** (progreso del asistente, A4): estado DESCARGADO, SUBIDO, VALIDADO o
  RECHAZADO; la huella del PDF descargado; el PDF subido; y el resultado de cada validación.
- **Validación con pyHanko** (`pyhanko`, `pyhanko-certvalidator`):
  1. **La firma es válida.** Hay al menos una firma PAdES/CMS y su integridad criptográfica es correcta
     (`validate_pdf_signature`).
  2. **El certificado es del firmante designado.** Se compara el certificado del firmante con el registrado.
     Para eso el registro debe guardar **el certificado público (.cer/.pem) o su huella SHA-256 y el
     RUT/serialNumber del titular**. Hoy solo se guardan el proveedor, el vencimiento y el número de serie
     (opcional).
  3. **El certificado estaba vigente al firmar.** Se revisa la cadena hasta una CA acreditada en Chile, que
     hay que configurar como *trust roots*, y la revocación (OCSP/CRL). Con sello de tiempo (TSA), se valida
     a la fecha del sello; sin él, a la fecha actual.
  4. **El contenido es el del documento pendiente.** La revisión cubierta por la firma
     (`signed_revision`) debe ser byte a byte el PDF descargado: su SHA-256 debe coincidir con el de la
     versión pendiente.
  5. **No hubo alteraciones después de firmar.** `coverage == ENTIRE_FILE`, o solo cambios incrementales
     permitidos (DocMDP), sin modificaciones posteriores.
- **Guardar el PDF firmado** como archivo de la versión firmada, sin re-sellarlo: cualquier cambio rompe la
  firma, así que no lleva el sello visible de la FES. Además, guardar la evidencia (`Firma` con
  método FEA, datos del certificado y resultado de la validación) y pasar el documento a Firmado.
- **Riesgos:**
  - PDF malicioso: tamaño máximo y antivirus (R-10, R-11).
  - Validación en línea de OCSP/CRL: requiere salida a internet y tiempos de espera.
  - Herramientas que firman «aplanando» o reescribiendo el PDF hacen fallar la validación 4.

## Opción B: integración por API con el proveedor

- Depende del proveedor (firma en la nube, firma por lotes, etc.): autenticación del firmante en el
  proveedor (a menudo con su propio segundo factor), envío del hash o del documento y devolución del PDF
  firmado.
- Igualmente conviene validar el resultado con pyHanko (puntos 1 a 5).
- Implica enviar el documento, o su hash, a un tercero: requiere validación legal y un contrato
  (Ley 19.628 si contiene datos personales).

## Preguntas para el cliente (D-03)

1. ¿Qué proveedor emitió el certificado? ¿Es token físico, tarjeta o firma en la nube?
2. ¿Qué herramienta usa hoy para firmar (Adobe, la del proveedor, otra)? ¿Produce firma PAdES embebida?
3. ¿El proveedor ofrece API? ¿Con qué costo y qué volumen mensual se espera?
4. ¿Se exige sello de tiempo (TSA)?
5. ¿Quién reemplaza al Firmante FEA si no está o si su certificado vence (D-04)?
6. ⚠️ Para el abogado: ¿qué categorías exigen FEA? ¿Basta la FES para las demás (R-01, R-18)?
