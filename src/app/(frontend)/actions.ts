'use server'

import config from '@payload-config'
import type { Media } from '@/payload-types'
import { getPayload } from 'payload'

const categories = new Set([
  'contratos',
  'politicas',
  'actas',
  'presupuestos',
  'documento-trabajo',
])

const templates = new Set(['oficio-institucional', 'memorandum'])

export type DocumentTable = {
  cells: string[][]
}

export type DocumentBodyBlock =
  | {
      blockType: 'text'
      text: string
    }
  | {
      blockType: 'table'
      cells: string[][]
    }

export type CreateDocumentInput = {
  title: string
  content: string
  category: string
  template: string
  subject?: string
  date?: string
  recipient?: string
  recipientRole?: string
  senderName?: string
  senderRole?: string
  senderOrganization?: string
  distribution?: string
  bodyBlocks?: DocumentBodyBlock[]
  tables?: DocumentTable[]
}

type DocumentFieldErrors = Partial<Record<keyof CreateDocumentInput | 'attachments', string>>

export type CreateDocumentResult =
  | {
      success: true
      document: {
        id: string
        title: string
        content: string
        category: string
        status: string
        updatedAt: string
        template: string
        officeNumber?: string
        subject?: string
        date?: string
        recipient?: string
        recipientRole?: string
        senderName?: string
        senderRole?: string
        senderOrganization?: string
        distribution?: string
        tables?: DocumentTable[]
      }
    }
  | {
      success: false
      fieldErrors?: DocumentFieldErrors
      message: string
    }

function optionalText(value: unknown) {
  return typeof value === 'string' ? value.trim() : ''
}

function parseTables(value: unknown): DocumentTable[] | null {
  if (value === undefined) return []
  if (!Array.isArray(value) || value.length > 6) return null

  const tables: DocumentTable[] = []
  for (const table of value) {
    if (!table || typeof table !== 'object' || !('cells' in table) || !Array.isArray(table.cells)) {
      return null
    }
    if (table.cells.length < 1 || table.cells.length > 8) return null
    const width = Array.isArray(table.cells[0]) ? table.cells[0].length : 0
    if (width < 1 || width > 8) return null

    const cells: string[][] = []
    for (const row of table.cells) {
      if (!Array.isArray(row) || row.length !== width) return null
      const parsedRow = row.map((cell) => (typeof cell === 'string' ? cell.trim() : ''))
      if (parsedRow.some((cell) => cell.length > 120)) return null
      cells.push(parsedRow)
    }
    tables.push({ cells })
  }
  return tables
}

function parseBodyBlocks(value: unknown): DocumentBodyBlock[] | null {
  if (!Array.isArray(value) || value.length < 1 || value.length > 20) return null

  const blocks: DocumentBodyBlock[] = []
  let tableCount = 0
  let totalTextLength = 0

  for (const block of value) {
    if (!block || typeof block !== 'object' || !('blockType' in block)) return null

    if (block.blockType === 'text' && 'text' in block && typeof block.text === 'string') {
      totalTextLength += block.text.length
      blocks.push({ blockType: 'text', text: block.text.trim() })
      continue
    }

    if (block.blockType === 'table' && 'cells' in block) {
      const parsed = parseTables([{ cells: block.cells }])
      if (!parsed?.[0]) return null
      tableCount += 1
      if (tableCount > 6) return null
      blocks.push({ blockType: 'table', cells: parsed[0].cells })
      continue
    }

    return null
  }

  if (totalTextLength > 100000) return null
  return blocks
}

const MAX_ATTACHMENT_COUNT = 5
const MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024

function safePDFName(name: string) {
  const normalized = name
    .normalize('NFKC')
    .replace(/[^\p{L}\p{N}._ ()-]/gu, '_')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 180)
  return normalized.toLowerCase().endsWith('.pdf') ? normalized : `${normalized}.pdf`
}

export async function createDocument(
  input: CreateDocumentInput,
  attachmentData?: FormData,
): Promise<CreateDocumentResult> {
  const title = optionalText(input.title)
  const content = optionalText(input.content)
  const category = optionalText(input.category)
  const template = optionalText(input.template)
  const subject = optionalText(input.subject)
  const date = optionalText(input.date)
  const recipient = optionalText(input.recipient)
  const recipientRole = optionalText(input.recipientRole)
  const senderName = optionalText(input.senderName)
  const senderRole = optionalText(input.senderRole)
  const senderOrganization = optionalText(input.senderOrganization)
  const distribution = optionalText(input.distribution)
  const bodyBlocks = parseBodyBlocks(input.bodyBlocks)
  const tables = parseTables(input.tables)
  const attachmentEntries = attachmentData?.getAll('attachments') ?? []
  const attachments = attachmentEntries.filter((entry): entry is File => entry instanceof File)

  const fieldErrors: DocumentFieldErrors = {}

  if (!title) fieldErrors.title = 'Escribe un título para el archivo.'
  if (title.length > 160) fieldErrors.title = 'El título no puede superar 160 caracteres.'
  if (!content) fieldErrors.content = 'Escribe el contenido del archivo.'
  if (content.length > 100000) {
    fieldErrors.content = 'El contenido no puede superar 100.000 caracteres.'
  }
  if (!categories.has(category)) fieldErrors.category = 'Selecciona una categoría válida.'
  if (!templates.has(template)) fieldErrors.template = 'Selecciona un formato válido.'
  if (subject.length > 300) fieldErrors.subject = 'La materia no puede superar 300 caracteres.'
  if (date && !/^\d{4}-\d{2}-\d{2}$/.test(date)) fieldErrors.date = 'Selecciona una fecha válida.'
  if (recipient.length > 300) fieldErrors.recipient = 'El destinatario no puede superar 300 caracteres.'
  if (recipientRole.length > 500) fieldErrors.recipientRole = 'El cargo no puede superar 500 caracteres.'
  if (senderName.length > 160) fieldErrors.senderName = 'El nombre no puede superar 160 caracteres.'
  if (senderRole.length > 160) fieldErrors.senderRole = 'El cargo no puede superar 160 caracteres.'
  if (senderOrganization.length > 240) {
    fieldErrors.senderOrganization = 'La organización no puede superar 240 caracteres.'
  }
  if (distribution.length > 2000) {
    fieldErrors.distribution = 'La distribución no puede superar 2.000 caracteres.'
  }
  if (tables === null) {
    fieldErrors.tables = 'Cada cuadro debe tener entre 1 y 8 filas y columnas.'
  }
  if (bodyBlocks === null) {
    fieldErrors.bodyBlocks = 'El cuerpo debe contener bloques de texto o cuadros válidos.'
  }
  if (attachmentEntries.length !== attachments.length || attachments.length > MAX_ATTACHMENT_COUNT) {
    fieldErrors.attachments = `Puedes adjuntar hasta ${MAX_ATTACHMENT_COUNT} archivos PDF.`
  } else if (
    attachments.some(
      (file) =>
        file.type !== 'application/pdf' ||
        !file.name.toLowerCase().endsWith('.pdf') ||
        file.size < 5 ||
        file.size > MAX_ATTACHMENT_SIZE,
    )
  ) {
    fieldErrors.attachments = 'Cada anexo debe ser un PDF válido de hasta 10 MB.'
  }

  if (Object.keys(fieldErrors).length > 0) {
    return {
      success: false,
      fieldErrors,
      message: 'Revisa los campos indicados.',
    }
  }

  const uploadedMediaIDs: Array<Media['id']> = []

  try {
    const payload = await getPayload({ config })
    const preparedAttachments = await Promise.all(
      attachments.map(async (attachment) => ({
        attachment,
        data: Buffer.from(await attachment.arrayBuffer()),
      })),
    )
    if (preparedAttachments.some(({ data }) => data.subarray(0, 5).toString('ascii') !== '%PDF-')) {
      return {
        success: false,
        fieldErrors: { attachments: 'Uno de los anexos no contiene un PDF válido.' },
        message: 'Revisa los archivos anexos.',
      }
    }

    for (const { attachment, data } of preparedAttachments) {
      const name = safePDFName(attachment.name)
      const media = await payload.create({
        collection: 'media',
        context: {
          documentAttachmentUpload: true,
        },
        data: {
          alt: name,
        },
        file: {
          data,
          mimetype: 'application/pdf',
          name,
          size: data.length,
        },
        overrideAccess: false,
      })
      uploadedMediaIDs.push(media.id)
    }

    const document = await payload.create({
      collection: 'created-documents',
      overrideAccess: false,
      data: {
        title,
        content,
        category: category as
          | 'contratos'
          | 'politicas'
          | 'actas'
          | 'presupuestos'
          | 'documento-trabajo',
        template: template as 'oficio-institucional' | 'memorandum',
        subject: subject || undefined,
        date: date || undefined,
        recipient: recipient || undefined,
        recipientRole: recipientRole || undefined,
        senderName: senderName || undefined,
        senderRole: senderRole || undefined,
        senderOrganization: senderOrganization || undefined,
        distribution: distribution || undefined,
        bodyBlocks: bodyBlocks ?? undefined,
        tables: tables ?? undefined,
        attachments: uploadedMediaIDs.length ? uploadedMediaIDs : undefined,
      },
    })

    return {
      success: true,
      document: {
        id: String(document.id),
        title: document.title,
        content: document.content,
        category: document.category,
        status: document.status ?? 'borrador',
        updatedAt: document.updatedAt,
        template: document.template ?? 'oficio-institucional',
        officeNumber: document.officeNumber ?? undefined,
        subject: document.subject ?? undefined,
        date: document.date ?? undefined,
        recipient: document.recipient ?? undefined,
        recipientRole: document.recipientRole ?? undefined,
        senderName: document.senderName ?? undefined,
        senderRole: document.senderRole ?? undefined,
        senderOrganization: document.senderOrganization ?? undefined,
        distribution: document.distribution ?? undefined,
        tables: Array.isArray(document.tables) ? (document.tables as DocumentTable[]) : undefined,
      },
    }
  } catch {
    if (uploadedMediaIDs.length) {
      try {
        const payload = await getPayload({ config })
        await Promise.all(
          uploadedMediaIDs.map((id) =>
            payload.delete({
              collection: 'media',
              context: {
                documentAttachmentCleanup: true,
              },
              id,
              overrideAccess: false,
            }),
          ),
        )
      } catch {
        // The original save error is more useful to the user than a cleanup failure.
      }
    }
    return {
      success: false,
      message: 'No se pudo guardar el archivo. Inténtalo de nuevo.',
    }
  }
}
