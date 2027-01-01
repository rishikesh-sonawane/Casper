import { FileText, X } from 'lucide-react'

export interface AttachedFile {
  name: string
  pages?: number
  /** False when only parts of a long file fit into one question. */
  whole?: boolean
  error?: string
  /** True until the server has read it. */
  reading?: boolean
}

export function Attachment({ file, onRemove }: { file: AttachedFile; onRemove: () => void }) {
  const note = file.error
    ?? (file.reading
      ? 'Reading…'
      : [file.pages ? `${file.pages} page${file.pages === 1 ? '' : 's'}` : '', file.whole === false ? 'reading matching parts' : 'ready'].filter(Boolean).join(', '))
  return (
    <div className="mx-auto flex w-full max-w-2xl justify-center px-3 pb-2">
      <div className="grow-in smoked flex max-w-full items-center gap-2 rounded-2xl py-1 pr-1 pl-3.5 text-[14px]">
        <FileText size={15} aria-hidden="true" className="shrink-0 text-muted" />
        <span className="min-w-20 truncate">{file.name}</span>
        <span role="status" className={file.error ? 'text-danger' : 'min-w-0 truncate text-muted'}>{note}</span>
        <button type="button" aria-label={`Remove ${file.name}`} onClick={onRemove} className="shrink-0 rounded-full p-2 text-muted hover:bg-foreground/10 hover:text-foreground">
          <X size={14} />
        </button>
      </div>
    </div>
  )
}
