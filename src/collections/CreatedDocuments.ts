import type { Access, CollectionConfig } from 'payload'

const isPayloadAdmin: Access = ({ req }) => req.user?.collection === 'admins'

type DocumentBodyBlock =
  | { blockType: 'text'; text?: string | null }
  | { blockType: 'table'; cells?: unknown }

function getRelationshipID(value: unknown) {
  if (typeof value === 'string' || typeof value === 'number') return value
  if (value && typeof value === 'object' && 'id' in value) {
    const id = value.id
    if (typeof id === 'string' || typeof id === 'number') return id
  }
  return null
}

export const CreatedDocuments: CollectionConfig = {
  slug: 'created-documents',
  labels: {
    singular: 'Documento creado',
    plural: 'Documentos creados',
  },
  access: {
    create: () => true,
    delete: isPayloadAdmin,
    read: () => true,
    update: isPayloadAdmin,
  },
  admin: {
    useAsTitle: 'title',
    defaultColumns: ['title', 'category', 'status', 'updatedAt'],
  },
  hooks: {
    beforeValidate: [
      async ({ data, req }) => {
        const bodyBlocks = Array.isArray(data?.bodyBlocks)
          ? (data.bodyBlocks as DocumentBodyBlock[])
          : []

        if (bodyBlocks.length) {
          data!.content = bodyBlocks
            .filter((block) => block.blockType === 'text')
            .map((block) => block.text?.trim() ?? '')
            .filter(Boolean)
            .join('\n\n')
          data!.tables = bodyBlocks
            .filter((block) => block.blockType === 'table')
            .map((block) => ({ cells: block.cells }))
        }

        if (Array.isArray(data?.attachments)) {
          for (const attachment of data.attachments) {
            const id = getRelationshipID(attachment)
            if (id === null) throw new Error('El anexo seleccionado no es válido.')

            const media = await req.payload.findByID({
              collection: 'media',
              id,
              overrideAccess: false,
              req,
            })
            if (media.mimeType !== 'application/pdf') {
              throw new Error('Los anexos de documentos deben ser archivos PDF.')
            }
          }
        }

        return data
      },
    ],
  },
  fields: [
    {
      name: 'title',
      label: 'Título',
      type: 'text',
      required: true,
      maxLength: 160,
    },
    {
      name: 'content',
      label: 'Contenido',
      type: 'textarea',
      required: true,
      maxLength: 100000,
      admin: {
        hidden: true,
      },
    },
    {
      name: 'bodyBlocks',
      label: 'Cuerpo del documento',
      type: 'blocks',
      maxRows: 20,
      blocks: [
        {
          slug: 'text',
          labels: {
            singular: 'Texto',
            plural: 'Textos',
          },
          fields: [
            {
              name: 'text',
              label: 'Texto',
              type: 'textarea',
              required: true,
              maxLength: 100000,
            },
          ],
        },
        {
          slug: 'table',
          labels: {
            singular: 'Cuadro',
            plural: 'Cuadros',
          },
          fields: [
            {
              name: 'cells',
              label: 'Celdas',
              type: 'json',
              required: true,
            },
          ],
        },
      ],
      admin: {
        description: 'Bloques de texto y cuadros en el orden en que aparecen en el documento.',
      },
    },
    {
      name: 'template',
      label: 'Formato',
      type: 'select',
      defaultValue: 'oficio-institucional',
      options: [
        { label: 'Oficio institucional', value: 'oficio-institucional' },
        { label: 'Memorándum', value: 'memorandum' },
      ],
      admin: {
        position: 'sidebar',
      },
    },
    {
      name: 'officeNumber',
      label: 'Número de oficio',
      type: 'text',
      maxLength: 40,
      access: {
        create: ({ req }) => req.user?.collection === 'admins',
        update: ({ req }) => req.user?.collection === 'admins',
      },
      admin: {
        description: 'Se asigna automáticamente al completar la firma.',
        position: 'sidebar',
      },
    },
    { name: 'subject', label: 'Materia', type: 'text', maxLength: 300 },
    { name: 'date', label: 'Fecha del documento', type: 'date' },
    { name: 'recipient', label: 'Destinatario', type: 'text', maxLength: 300 },
    {
      name: 'recipientRole',
      label: 'Cargo o institución del destinatario',
      type: 'textarea',
      maxLength: 500,
    },
    { name: 'senderName', label: 'Nombre del remitente', type: 'text', maxLength: 160 },
    { name: 'senderRole', label: 'Cargo del remitente', type: 'text', maxLength: 160 },
    {
      name: 'senderOrganization',
      label: 'Organización del remitente',
      type: 'text',
      maxLength: 240,
    },
    { name: 'distribution', label: 'Distribución', type: 'textarea', maxLength: 2000 },
    {
      name: 'tables',
      label: 'Cuadros',
      type: 'json',
      admin: {
        hidden: true,
      },
    },
    {
      name: 'attachments',
      label: 'Anexos PDF',
      type: 'upload',
      relationTo: 'media',
      hasMany: true,
      maxRows: 5,
      filterOptions: {
        mimeType: {
          equals: 'application/pdf',
        },
      },
      admin: {
        description: 'Boletas y otros respaldos PDF mostrados en páginas posteriores.',
      },
    },
    {
      name: 'category',
      label: 'Categoría',
      type: 'select',
      required: true,
      defaultValue: 'documento-trabajo',
      options: [
        { label: 'Contratos', value: 'contratos' },
        { label: 'Políticas', value: 'politicas' },
        { label: 'Actas', value: 'actas' },
        { label: 'Presupuestos', value: 'presupuestos' },
        { label: 'Documento de trabajo', value: 'documento-trabajo' },
      ],
      admin: {
        position: 'sidebar',
      },
    },
    {
      name: 'status',
      label: 'Estado',
      type: 'select',
      defaultValue: 'borrador',
      access: {
        create: ({ req }) => req.user?.collection === 'admins',
        update: ({ req }) => req.user?.collection === 'admins',
      },
      options: [
        { label: 'Borrador', value: 'borrador' },
        { label: 'En revisión', value: 'en-revision' },
        { label: 'Vigente', value: 'vigente' },
      ],
      admin: {
        position: 'sidebar',
      },
    },
  ],
  versions: true,
}
