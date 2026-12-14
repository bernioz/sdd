'use client'

// «Crear archivo» sigue usando el backend de Payload (server action createDocument) sin cambios:
// aún no existe en la API de Django (ver backend/docs/supuestos.md).
import { FormEvent, useState, useTransition } from 'react'
import { useRouter } from 'next/navigation'
import Image from 'next/image'
import { createDocument, type DocumentBodyBlock, type DocumentTable } from '../actions'
import { Button, FileMark, Icon, PageTitle, Status } from '../ui'

type OfficePreviewProps = {
  template: string;
  subject: string;
  date: string;
  recipient: string;
  recipientRole: string;
  senderName: string;
  senderRole: string;
  senderOrganization: string;
  distribution: string;
  bodyBlocks: DocumentBodyBlock[];
  attachments: File[];
};

function formatOfficeDate(value: string) {
  if (!value) return 'fecha por definir';
  return new Intl.DateTimeFormat('es-CL', {
    day: 'numeric',
    month: 'long',
    timeZone: 'UTC',
    year: 'numeric',
  }).format(new Date(`${value}T00:00:00Z`));
}

function OfficePreview(props: OfficePreviewProps) {
  const distributionLines = props.distribution.split('\n').filter(Boolean);
  const documentName = props.template === 'memorandum' ? 'MEMORANDUM' : 'OFICIO';
  return <div className="office-preview-shell">
    <div className="office-preview-toolbar"><span><Icon name="file" size={14}/>Vista previa del documento</span><small>Formato oficio · 216 × 330 mm</small></div>
    <div className="office-paper-scroll">
      <article className="office-paper">
        <header className="office-letterhead">
          <Image src="/oficio-logo.png" alt="Corporación Municipal de San Miguel" width={475} height={645}/>
        </header>
        <section className="office-reference">
          <strong>{documentName} N° Se asignará al firmar / {props.date ? props.date.slice(0, 4) : new Date().getFullYear()}</strong>
          <strong>MAT.: {props.subject || 'Materia del documento'}</strong>
        </section>
        <p className="office-date">San Miguel, {formatOfficeDate(props.date)}</p>
        <section className="office-parties">
          <div><b>A:</b><span><strong>{props.recipient || 'NOMBRE DEL DESTINATARIO'}</strong>{(props.recipientRole || 'Cargo o institución').split('\n').map((line, index) => <em key={`${line}-${index}`}>{line}</em>)}</span></div>
          <div><b>DE:</b><span><strong>{props.senderName || 'NOMBRE DEL REMITENTE'}</strong><strong>{props.senderRole || 'CARGO DEL REMITENTE'}</strong><strong>{props.senderOrganization || 'ORGANIZACIÓN'}</strong></span></div>
        </section>
        <div className="office-body-blocks">
          {props.bodyBlocks.map((block, blockIndex) => block.blockType === 'text'
            ? <div className="office-body" key={`text-${blockIndex}`}>{block.text || (blockIndex === 0 ? 'Escribe el cuerpo del documento en el panel de edición. La vista previa conservará los párrafos y mostrará el texto con alineación justificada.' : '')}</div>
            : <table className="office-data-table" key={`table-${blockIndex}`}><tbody>{block.cells.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex}>{cell || '—'}</td>)}</tr>)}</tbody></table>)}
        </div>
        <section className="office-signature">
          <strong>{props.senderName || 'NOMBRE DEL REMITENTE'}</strong>
          <strong>{props.senderRole || 'CARGO DEL REMITENTE'}</strong>
          <strong>{props.senderOrganization || 'ORGANIZACIÓN'}</strong>
        </section>
        <footer className="office-distribution">
          <strong>DISTRIBUCIÓN:</strong>
          {distributionLines.length ? distributionLines.map((line, index) => <span key={`${line}-${index}`}>{line}</span>) : <span>Indica las personas o unidades que recibirán copia.</span>}
        </footer>
      </article>
      {props.attachments.map((attachment, index) => <article className="office-paper attachment-page" key={`${attachment.name}-${attachment.lastModified}`}>
        <div className="attachment-page-heading"><span>ANEXO {index + 1}</span><strong>{attachment.name}</strong><small>Archivo PDF · {(attachment.size / 1024 / 1024).toLocaleString('es-CL', { maximumFractionDigits: 2 })} MB</small></div>
        <div className="attachment-pdf-placeholder"><FileMark type="PDF" color="red" large/><strong>Documento anexo</strong><p>Este archivo se incorporará como una página posterior al documento principal.</p></div>
        <footer><span>Corporación Municipal de San Miguel</span><span>Anexo {index + 1} de {props.attachments.length}</span></footer>
      </article>)}
    </div>
  </div>;
}

type EditorBodyBlock = DocumentBodyBlock & { editorKey: string };

export function CreateFilePage() {
  const router = useRouter();
  const [isPending, startTransition] = useTransition();
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState('documento-trabajo');
  const [template, setTemplate] = useState('oficio-institucional');
  const [subject, setSubject] = useState('');
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [recipient, setRecipient] = useState('');
  const [recipientRole, setRecipientRole] = useState('');
  const [senderName, setSenderName] = useState('Camilo Sánchez Villagrán');
  const [senderRole, setSenderRole] = useState('Secretario General');
  const [senderOrganization, setSenderOrganization] = useState('Corporación Municipal de San Miguel');
  const [distribution, setDistribution] = useState('Archivo Secretaría General, C.M.S.M.');
  const [bodyBlocks, setBodyBlocks] = useState<EditorBodyBlock[]>([
    { blockType: 'text', text: '', editorKey: 'text-initial' },
  ]);
  const [attachments, setAttachments] = useState<File[]>([]);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string | undefined>>({});
  const [message, setMessage] = useState('');

  const clearError = (field: string) => setFieldErrors(current => ({ ...current, [field]: undefined }));
  const hasErrors = Object.values(fieldErrors).some(Boolean);
  const documentLabel = template === 'memorandum' ? 'memorándum' : 'oficio';
  const content = bodyBlocks
    .filter((block): block is Extract<EditorBodyBlock, { blockType: 'text' }> => block.blockType === 'text')
    .map((block) => block.text)
    .join('\n\n');
  const tables = bodyBlocks
    .filter((block): block is Extract<EditorBodyBlock, { blockType: 'table' }> => block.blockType === 'table')
    .map((block) => ({ cells: block.cells }));

  const addTable = (afterIndex: number) => setBodyBlocks(current => {
    if (current.filter(block => block.blockType === 'table').length >= 6) return current;
    const next = [...current];
    next.splice(
      afterIndex + 1,
      0,
      { blockType: 'table', cells: Array.from({ length: 3 }, () => Array(3).fill('')), editorKey: crypto.randomUUID() },
      { blockType: 'text', text: '', editorKey: crypto.randomUUID() },
    );
    return next;
  });
  const removeTable = (blockIndex: number) => setBodyBlocks(current => current.filter((_, index) => index !== blockIndex));
  const updateText = (blockIndex: number, text: string) => setBodyBlocks(current => current.map((block, index) => index === blockIndex && block.blockType === 'text' ? { ...block, text } : block));
  const updateCell = (blockIndex: number, rowIndex: number, cellIndex: number, value: string) => setBodyBlocks(current => current.map((block, index) => index !== blockIndex || block.blockType !== 'table' ? block : { ...block, cells: block.cells.map((row, currentRow) => currentRow !== rowIndex ? row : row.map((cell, column) => column === cellIndex ? value : cell)) }));
  const addRow = (blockIndex: number) => setBodyBlocks(current => current.map((block, index) => index !== blockIndex || block.blockType !== 'table' || block.cells.length >= 8 ? block : { ...block, cells: [...block.cells, Array(block.cells[0].length).fill('')] }));
  const addColumn = (blockIndex: number) => setBodyBlocks(current => current.map((block, index) => index !== blockIndex || block.blockType !== 'table' || block.cells[0].length >= 8 ? block : { ...block, cells: block.cells.map(row => [...row, '']) }));
  const selectAttachments = (files: FileList | null) => {
    const selected = Array.from(files ?? []);
    if (selected.length > 5 || selected.some(file => file.type !== 'application/pdf' || !file.name.toLowerCase().endsWith('.pdf') || file.size > 10 * 1024 * 1024)) {
      setFieldErrors(current => ({ ...current, attachments: 'Selecciona hasta 5 archivos PDF de máximo 10 MB cada uno.' }));
      return;
    }
    setAttachments(selected);
    clearError('attachments');
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setMessage('');
    startTransition(async () => {
      const attachmentData = new FormData();
      attachments.forEach(attachment => attachmentData.append('attachments', attachment));
      const result = await createDocument({
        title,
        content,
        category,
        template,
        subject,
        date,
        recipient,
        recipientRole,
        senderName,
        senderRole,
        senderOrganization,
        distribution,
        bodyBlocks: bodyBlocks.map(({ editorKey: _editorKey, ...block }) => block),
        tables,
      }, attachmentData);
      if (!result.success) {
        setFieldErrors(result.fieldErrors ?? {});
        setMessage(result.message);
        return;
      }

      setFieldErrors({});
      setTitle('');
      setSubject('');
      setRecipient('');
      setRecipientRole('');
      setBodyBlocks([{ blockType: 'text', text: '', editorKey: crypto.randomUUID() }]);
      setAttachments([]);
      setMessage('Documento guardado correctamente.');
      router.refresh();
    });
  };

  return <div className="page create-file-page corporation-create-page">
    <PageTitle title="Crear archivo" description="Redacta un oficio o memorándum institucional y revisa el resultado antes de guardarlo."/>
    <form className="panel document-editor" onSubmit={submit}>
      <div className="editor-head"><div><span><Icon name="file"/></span><div><h2>Nuevo {documentLabel} institucional</h2><p>El número se asignará automáticamente cuando el documento sea firmado.</p></div></div><Status>Borrador</Status></div>
      {message && <div className={`save-message ${hasErrors ? 'error' : ''}`}><Icon name={hasErrors ? 'warning' : 'check'} size={16}/>{message}</div>}
      <div className="editor-fields">
        <label className={fieldErrors.title ? 'field-error' : ''}><span>Título <b>*</b></span><input value={title} onChange={event => { setTitle(event.target.value); clearError('title'); }} placeholder={`Ej.: ${template === 'memorandum' ? 'Memorándum' : 'Oficio'} respuesta solicitud de antecedentes`}/>{fieldErrors.title && <small>{fieldErrors.title}</small>}</label>
        <label className={fieldErrors.category ? 'field-error' : ''}><span>Categoría <b>*</b></span><select value={category} onChange={event => { setCategory(event.target.value); clearError('category'); }}><option value="documento-trabajo">Documento de trabajo</option><option value="contratos">Contratos</option><option value="politicas">Políticas</option><option value="actas">Actas</option><option value="presupuestos">Presupuestos</option></select>{fieldErrors.category && <small>{fieldErrors.category}</small>}</label>
        <label className={fieldErrors.template ? 'field-error' : ''}><span>Formato</span><select value={template} onChange={event => { setTemplate(event.target.value); clearError('template'); }}><option value="oficio-institucional">Oficio institucional</option><option value="memorandum">Memorándum</option></select>{fieldErrors.template && <small>{fieldErrors.template}</small>}</label>
        <label className={fieldErrors.date ? 'field-error' : ''}><span>Fecha</span><input type="date" value={date} onChange={event => { setDate(event.target.value); clearError('date'); }}/>{fieldErrors.date && <small>{fieldErrors.date}</small>}</label>
        <div className="office-editor-workspace">
          <div className="office-input-panel">
            <div className="office-form-section single-field"><div><strong>Identificación del documento</strong><small>El número se incorporará automáticamente después de la firma.</small></div><label className={fieldErrors.subject ? 'field-error' : ''}><span>Materia</span><input value={subject} onChange={event => { setSubject(event.target.value); clearError('subject'); }} placeholder="Resume el propósito del documento"/>{fieldErrors.subject && <small>{fieldErrors.subject}</small>}</label></div>
            <div className="office-form-section"><div><strong>Destinatario</strong><small>Persona, cargo o institución receptora.</small></div><label className={fieldErrors.recipient ? 'field-error' : ''}><span>Nombre</span><input value={recipient} onChange={event => { setRecipient(event.target.value); clearError('recipient'); }} placeholder="Nombre del destinatario"/>{fieldErrors.recipient && <small>{fieldErrors.recipient}</small>}</label><label className={fieldErrors.recipientRole ? 'field-error' : ''}><span>Cargo o institución</span><textarea value={recipientRole} onChange={event => { setRecipientRole(event.target.value); clearError('recipientRole'); }} placeholder={'Cargo\nInstitución'}/>{fieldErrors.recipientRole && <small>{fieldErrors.recipientRole}</small>}</label></div>
            <div className="office-form-section"><div><strong>Remitente y firma</strong><small>Estos datos se repiten en la firma institucional.</small></div><label className={fieldErrors.senderName ? 'field-error' : ''}><span>Nombre</span><input value={senderName} onChange={event => { setSenderName(event.target.value); clearError('senderName'); }}/>{fieldErrors.senderName && <small>{fieldErrors.senderName}</small>}</label><label className={fieldErrors.senderRole ? 'field-error' : ''}><span>Cargo</span><input value={senderRole} onChange={event => { setSenderRole(event.target.value); clearError('senderRole'); }}/>{fieldErrors.senderRole && <small>{fieldErrors.senderRole}</small>}</label><label className={fieldErrors.senderOrganization ? 'field-error' : ''}><span>Organización</span><input value={senderOrganization} onChange={event => { setSenderOrganization(event.target.value); clearError('senderOrganization'); }}/>{fieldErrors.senderOrganization && <small>{fieldErrors.senderOrganization}</small>}</label></div>
            <div className="body-block-editor">
              <div className="body-block-heading"><span>Cuerpo del documento <b>*</b></span><small>Inserta cuadros entre párrafos y continúa escribiendo debajo.</small></div>
              {bodyBlocks.map((block, blockIndex) => block.blockType === 'text'
                ? <label className={`editor-content text-block ${fieldErrors.content ? 'field-error' : ''}`} key={block.editorKey}><div className="editor-toolbar"><button type="button" title="Negrita"><b>N</b></button><button type="button" title="Cursiva"><i>C</i></button><button type="button" title="Lista"><Icon name="list" size={15}/></button><button className="spreadsheet-add-button" type="button" onClick={() => addTable(blockIndex)} disabled={tables.length >= 6}><Icon name="grid" size={14}/>Insertar cuadro debajo</button><i/><span>{block.text.length.toLocaleString('es-ES')} caracteres</span></div><textarea value={block.text} onChange={event => { updateText(blockIndex, event.target.value); clearError('content'); clearError('bodyBlocks'); }} placeholder={blockIndex === 0 ? 'Escribe el cuerpo del documento...' : 'Continúa escribiendo debajo del cuadro...'}/>{fieldErrors.content && blockIndex === 0 && <small>{fieldErrors.content}</small>}</label>
                : <section className="spreadsheet-editor" key={block.editorKey}><header><div><Icon name="grid" size={15}/><span><strong>Cuadro {bodyBlocks.slice(0, blockIndex + 1).filter(item => item.blockType === 'table').length}</strong><small>{block.cells.length} filas × {block.cells[0].length} columnas</small></span></div><div><button type="button" onClick={() => addRow(blockIndex)} disabled={block.cells.length >= 8}>Añadir fila</button><button type="button" onClick={() => addColumn(blockIndex)} disabled={block.cells[0].length >= 8}>Añadir columna</button><button className="remove-table" type="button" onClick={() => removeTable(blockIndex)} title="Eliminar cuadro"><Icon name="trash" size={14}/></button></div></header><div className="spreadsheet-grid"><table><tbody>{block.cells.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex}><input aria-label={`Cuadro, fila ${rowIndex + 1}, columna ${cellIndex + 1}`} value={cell} onChange={event => updateCell(blockIndex, rowIndex, cellIndex, event.target.value)} placeholder={rowIndex === 0 ? `Columna ${cellIndex + 1}` : '0'}/></td>)}</tr>)}</tbody></table></div></section>)}
              {fieldErrors.tables && <small className="table-error">{fieldErrors.tables}</small>}
              {fieldErrors.bodyBlocks && <small className="table-error">{fieldErrors.bodyBlocks}</small>}
            </div>
            <section className="attachment-editor">
              <div><span><Icon name="file" size={16}/></span><div><strong>Anexos PDF</strong><small>Boletas y respaldos se incorporarán en páginas posteriores.</small></div></div>
              <label className={fieldErrors.attachments ? 'field-error' : ''}><input type="file" accept="application/pdf,.pdf" multiple onChange={event => selectAttachments(event.target.files)}/><span><Icon name="upload" size={16}/>Seleccionar PDF</span><small>Hasta 5 archivos · Máximo 10 MB cada uno</small></label>
              {attachments.length > 0 && <div className="attachment-list">{attachments.map((attachment, index) => <div key={`${attachment.name}-${attachment.lastModified}`}><FileMark type="PDF" color="red"/><span><strong>{attachment.name}</strong><small>{(attachment.size / 1024 / 1024).toLocaleString('es-CL', { maximumFractionDigits: 2 })} MB · Página de anexo {index + 1}</small></span><button type="button" onClick={() => setAttachments(current => current.filter((_, itemIndex) => itemIndex !== index))} aria-label={`Quitar ${attachment.name}`}><Icon name="close" size={15}/></button></div>)}</div>}
              {fieldErrors.attachments && <small className="table-error">{fieldErrors.attachments}</small>}
            </section>
            <label className={`editor-content ${fieldErrors.distribution ? 'field-error' : ''}`}><span>Distribución</span><textarea className="distribution-input" value={distribution} onChange={event => { setDistribution(event.target.value); clearError('distribution'); }} placeholder="Una persona o unidad por línea"/>{fieldErrors.distribution && <small>{fieldErrors.distribution}</small>}</label>
          </div>
          <OfficePreview template={template} subject={subject} date={date} recipient={recipient} recipientRole={recipientRole} senderName={senderName} senderRole={senderRole} senderOrganization={senderOrganization} distribution={distribution} bodyBlocks={bodyBlocks} attachments={attachments}/>
        </div>
      </div>
      <div className="editor-footer"><span><Icon name="shield" size={14}/>Guardado seguro en la organización</span><Button type="submit" icon="file" disabled={isPending}>{isPending ? 'Guardando...' : 'Guardar archivo'}</Button></div>
    </form>
  </div>;
}

