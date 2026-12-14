# Firma electrónica avanzada (FEA): estado y lo que falta definir

**Estado (Fase 5):** el método de firma con FEA está por definir con el cliente. Están listos:

- El botón «Firmar con FEA» en la API (`acciones_firma.fea` en el detalle del documento) y
  `POST /documentos/{id}/firma-fea/iniciar/`, que valida en el servidor todas las precondiciones de CU-04:
  - el documento está Por firmar y exige FEA;
  - el usuario es el Firmante FEA asignado y no es el autor;
  - hay un certificado registrado y vigente (A5).

  Mientras no se defina el método responde `503 fea_no_disponible`.
- El registro del certificado del Firmante FEA (HU-04), con su estado (Activo, Por vencer o Vencido), su
  historial y la auditoría.
- El aviso a los administradores y al Firmante FEA 30 días antes del vencimiento y al vencer, y el aviso
  destacado en `/panel/` (HU-32).

El punto de conexión es `apps/firmas/fea.py` (`FIRMA_FEA_METODO`, `METODOS_IMPLEMENTADOS`).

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
