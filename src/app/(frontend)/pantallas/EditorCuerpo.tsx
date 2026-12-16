'use client'

// Editor del cuerpo de oficios y memorándums: un SOLO texto continuo en el que se
// insertan cuadros sin partirlo. Solo se habilita lo que el backend acepta
// (apps/redaccion/contenido.py): negrita, cursiva, subrayado, listas y cuadros.
import { Fragment, ReactNode, useState } from 'react'
import { EditorContent, Extension, useEditor, useEditorState } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { TableKit } from '@tiptap/extension-table'
import type { NodoCuerpo } from '../lib/tipos'
import { Icon } from '../ui'

export const CUERPO_VACIO: NodoCuerpo = { type: 'doc', content: [{ type: 'paragraph' }] }

/** Texto sin formato (para contar caracteres y saber si está vacío). */
export function textoDe(nodo: NodoCuerpo): string {
  if (nodo.type === 'text') return nodo.text ?? ''
  return (nodo.content ?? []).map(textoDe).join(' ').trim()
}

function Boton({ activo, onClick, titulo, disabled, children }: { activo?: boolean; onClick: () => void; titulo: string; disabled?: boolean; children: ReactNode }) {
  return <button type="button" className={activo ? 'on' : ''} onMouseDown={e => e.preventDefault()} onClick={onClick} title={titulo} aria-label={titulo} aria-pressed={activo} disabled={disabled}>{children}</button>
}

// Opciones fijas (misma referencia en cada render): si cambian, useEditor reconfigura
// el editor en cada tecla.
/** S-163: en las secciones de la resolución, un párrafo puede ir «sin número» (continuación). */
const SinNumero = Extension.create({
  name: 'sinNumero',
  addGlobalAttributes: () => [{
    types: ['paragraph'],
    attributes: {
      sinNumero: {
        default: false,
        keepOnSplit: false,  // al apretar Enter, el párrafo nuevo vuelve a numerarse
        parseHTML: el => el.hasAttribute('data-sin-numero'),
        renderHTML: attrs => attrs.sinNumero ? { 'data-sin-numero': '' } : {},
      },
    },
  }],
})
const EXTENSIONES = [
  StarterKit.configure({ heading: false, blockquote: false, code: false, codeBlock: false, horizontalRule: false, strike: false, link: false }),
  TableKit.configure({ table: { resizable: false, allowTableNodeSelection: false } }),
  SinNumero,
]
const PROPS_EDITOR = { attributes: { class: 'sdd-editor-area', 'aria-label': 'Cuerpo del documento', 'aria-multiline': 'true' } }

/** `valor` solo se lee al montar; para cargar otro contenido, remontar con otra `key`. */
export function EditorCuerpo({ valor, onChange, error, numerado }: { valor: NodoCuerpo; onChange: (v: NodoCuerpo) => void; error?: string; numerado?: boolean }) {
  const [inicial] = useState(valor)
  const editor = useEditor({
    immediatelyRender: false,
    extensions: EXTENSIONES,
    content: inicial,
    editorProps: PROPS_EDITOR,
    onUpdate: ({ editor }) => onChange(editor.getJSON() as NodoCuerpo),
  })
  // Ojo: el snapshot de useEditorState sigue en null hasta la primera transacción del
  // editor; por eso se lee el editor del hook y nunca se condiciona el montaje a `estado`.
  const estado = useEditorState({
    editor,
    selector: () => editor ? {
      negrita: editor.isActive('bold'), cursiva: editor.isActive('italic'), subrayado: editor.isActive('underline'),
      vinetas: editor.isActive('bulletList'), numerada: editor.isActive('orderedList'), enCuadro: editor.isActive('table'),
      enLista: editor.isActive('listItem'), sinNumero: editor.isActive('paragraph', { sinNumero: true }), caracteres: editor.getText().length,
    } : null,
  })
  if (!editor) return <div className="sdd-editor cargando"><div className="sdd-editor-area"/></div>
  const est = estado ?? { negrita: false, cursiva: false, subrayado: false, vinetas: false, numerada: false, enCuadro: false, enLista: false, sinNumero: false, caracteres: editor.getText().length }
  const c = () => editor.chain().focus()
  return <div className={`sdd-editor ${numerado ? 'numerado' : ''} ${error ? 'con-error' : ''}`}>
    <div className="sdd-editor-barra" role="toolbar" aria-label="Formato del texto">
      <Boton titulo="Negrita (Ctrl+B)" activo={est.negrita} onClick={() => c().toggleBold().run()}><b>N</b></Boton>
      <Boton titulo="Cursiva (Ctrl+I)" activo={est.cursiva} onClick={() => c().toggleItalic().run()}><i>C</i></Boton>
      <Boton titulo="Subrayado (Ctrl+U)" activo={est.subrayado} onClick={() => c().toggleUnderline().run()}><u>S</u></Boton>
      <i className="sep"/>
      <Boton titulo="Lista con viñetas" activo={est.vinetas} onClick={() => c().toggleBulletList().run()} disabled={est.enCuadro}><Icon name="list" size={15}/></Boton>
      <Boton titulo="Lista numerada" activo={est.numerada} onClick={() => c().toggleOrderedList().run()} disabled={est.enCuadro}><span className="num">1.</span></Boton>
      {numerado && <><i className="sep"/>
        <Boton titulo={est.sinNumero ? 'Volver a numerar este párrafo' : 'Párrafo sin número: continúa el punto anterior'} activo={est.sinNumero} disabled={est.enCuadro || est.enLista}
          onClick={() => c().updateAttributes('paragraph', { sinNumero: !est.sinNumero }).run()}><span className="sdd-sin-numero">Sin n°</span></Boton></>}
      <i className="sep"/>
      {!est.enCuadro
        ? <button type="button" className="sdd-editor-cuadro" onMouseDown={e => e.preventDefault()} disabled={est.enLista} title={est.enLista ? 'Sal de la lista para insertar un cuadro' : 'Inserta un cuadro donde está el cursor; el texto sigue debajo'}
            onClick={() => c().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()}><Icon name="grid" size={14}/>Insertar cuadro</button>
        : <span className="sdd-editor-tabla">
            <span>Cuadro:</span>
            <Boton titulo="Agregar fila debajo" onClick={() => c().addRowAfter().run()}>+ fila</Boton>
            <Boton titulo="Agregar columna a la derecha" onClick={() => c().addColumnAfter().run()}>+ columna</Boton>
            <Boton titulo="Quitar fila" onClick={() => c().deleteRow().run()}>− fila</Boton>
            <Boton titulo="Quitar columna" onClick={() => c().deleteColumn().run()}>− columna</Boton>
            <Boton titulo="Fila de títulos" onClick={() => c().toggleHeaderRow().run()}>Títulos</Boton>
            <Boton titulo="Eliminar el cuadro" onClick={() => c().deleteTable().run()}><Icon name="trash" size={14}/></Boton>
          </span>}
      <span className="sdd-espacio"/>
      <small>{est.caracteres.toLocaleString('es-CL')} caracteres</small>
    </div>
    <EditorContent editor={editor}/>
    {error && <small className="sdd-error-campo">{error}</small>}
  </div>
}

// ------------------------------------------------------- vista previa (React) --
// Se dibuja con elementos React (nunca con innerHTML): el texto del usuario no se interpreta.
function Inline({ nodo }: { nodo: NodoCuerpo }) {
  if (nodo.type === 'hardBreak') return <br/>
  let el: ReactNode = nodo.text ?? ''
  for (const m of nodo.marks ?? []) {
    if (m.type === 'bold') el = <strong>{el}</strong>
    else if (m.type === 'italic') el = <em>{el}</em>
    else if (m.type === 'underline') el = <u>{el}</u>
  }
  return <>{el}</>
}

function Bloque({ nodo }: { nodo: NodoCuerpo }) {
  const hijos = nodo.content ?? []
  switch (nodo.type) {
    case 'paragraph': return <p>{hijos.length ? hijos.map((h, i) => <Inline key={i} nodo={h}/>) : <br/>}</p>
    case 'bulletList': return <ul>{hijos.map((li, i) => <li key={i}>{(li.content ?? []).map((b, j) => <Bloque key={j} nodo={b}/>)}</li>)}</ul>
    case 'orderedList': return <ol start={Number(nodo.attrs?.start ?? 1)}>{hijos.map((li, i) => <li key={i}>{(li.content ?? []).map((b, j) => <Bloque key={j} nodo={b}/>)}</li>)}</ol>
    case 'table': return <table className="office-data-table"><tbody>{hijos.map((fila, r) => <tr key={r}>{(fila.content ?? []).map((celda, c) => {
      const Celda = celda.type === 'tableHeader' ? 'th' : 'td'
      return <Celda key={c}>{(celda.content ?? []).map((b, j) => <Bloque key={j} nodo={b}/>)}</Celda>
    })}</tr>)}</tbody></table>
    default: return null
  }
}

export function CuerpoVista({ cuerpo, vacio }: { cuerpo: NodoCuerpo; vacio?: string }) {
  if (!textoDe(cuerpo) && !JSON.stringify(cuerpo).includes('"table"')) return <div className="office-body sdd-vacio-preview">{vacio}</div>
  return <div className="office-body sdd-cuerpo-vista">{(cuerpo.content ?? []).map((b, i) => <Fragment key={i}><Bloque nodo={b}/></Fragment>)}</div>
}
