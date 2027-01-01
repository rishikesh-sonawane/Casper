import { useState } from 'react'
import type { ReactNode } from 'react'
import { Pencil, Trash2 } from 'lucide-react'

export function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="font-display text-[20px]">{title}</h2>
      {note && <p className="mt-1 max-w-[65ch] text-[14px] leading-6 text-muted">{note}</p>}
      <div className="mt-3 divide-y divide-line border-y border-line">{children}</div>
    </section>
  )
}

export function Row({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-3 text-[14px]">
      <span className="min-w-0 break-words">{label}</span>
      <span className="min-w-0 break-words text-muted">{value}</span>
    </div>
  )
}

export function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      className="pressable rounded-md p-2 text-muted hover:bg-foreground/8 hover:text-foreground"
    >
      {children}
    </button>
  )
}

const TEXT_BUTTON = 'pressable rounded-md px-2 py-1 text-[13px] hover:bg-foreground/8'

interface EditableRowProps {
  text: string
  maxLength: number
  editLabel: string
  onEdit: (text: string) => void
  onDelete: () => void
  /** More buttons, between edit and delete. */
  actions?: ReactNode
  children: ReactNode
}

/** A row whose text can be changed in place, and deleted after a second click. */
export function EditableRow({ text, maxLength, editLabel, onEdit, onDelete, actions, children }: EditableRowProps) {
  const [mode, setMode] = useState<'view' | 'edit' | 'delete'>('view')
  if (mode === 'edit') {
    return (
      <form
        className="flex items-center gap-2 py-2"
        onSubmit={(e) => {
          e.preventDefault()
          const next = String(new FormData(e.currentTarget).get('text')).trim()
          if (next && next !== text) onEdit(next)
          setMode('view')
        }}
      >
        <input
          name="text"
          aria-label={`${editLabel} "${text}"`}
          defaultValue={text}
          maxLength={maxLength}
          autoFocus
          onFocus={(e) => e.currentTarget.select()}
          onKeyDown={(e) => { if (e.key === 'Escape') setMode('view') }}
          className="min-w-0 flex-1 rounded-md bg-foreground/8 px-2.5 py-1.5 text-[14px]"
        />
        <button type="submit" className={TEXT_BUTTON}>Save</button>
      </form>
    )
  }
  if (mode === 'delete') {
    return (
      <div className="flex items-center gap-2 py-2 text-[14px]">
        <span className="min-w-0 flex-1 truncate">Delete "{text}"?</span>
        <button type="button" className={`${TEXT_BUTTON} text-danger`} onClick={onDelete}>Delete</button>
        <button type="button" autoFocus className={TEXT_BUTTON} onClick={() => setMode('view')}>Keep</button>
      </div>
    )
  }
  return (
    <div className="flex items-center gap-1 py-1 text-[14px]">
      {children}
      <IconButton label={`${editLabel} ${text}`} onClick={() => setMode('edit')}><Pencil size={15} /></IconButton>
      {actions}
      <IconButton label={`Delete ${text}`} onClick={() => setMode('delete')}><Trash2 size={15} /></IconButton>
    </div>
  )
}
