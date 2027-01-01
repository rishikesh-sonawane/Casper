import { useState } from 'react'
import { Download, Search } from 'lucide-react'
import { MAX_SESSIONS, searchSessions, sessionMarkdown } from '../../history/sessions'
import type { SavedSession } from '../../history/sessions'
import type { CodingArtifact } from '../../hooks/useAssistant'
import { EditableRow, IconButton, Row, Section } from './Page'

export interface HistoryProps {
  sessions: SavedSession[]
  currentId: string
  onOpen: (session: SavedSession) => void
  onRename: (id: string, label: string) => void
  onDelete: (id: string) => void
}

function download({ label, ...session }: SavedSession) {
  const url = URL.createObjectURL(new Blob([sessionMarkdown({ label, ...session })], { type: 'text/markdown' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${label.replace(/[^\p{L}\p{N}]+/gu, '-').slice(0, 60).replace(/^-|-$/g, '') || 'chat'}.md`
  link.click()
  URL.revokeObjectURL(url)
}

function Conversation({ session, currentId, onOpen, onRename, onDelete }: { session: SavedSession } & Omit<HistoryProps, 'sessions'>) {
  return (
    <EditableRow
      text={session.label}
      maxLength={120}
      editLabel="Rename"
      onEdit={(label) => onRename(session.id, label)}
      onDelete={() => onDelete(session.id)}
      actions={<IconButton label={`Export ${session.label}`} onClick={() => download(session)}><Download size={15} /></IconButton>}
    >
      <button
        type="button"
        onClick={() => onOpen(session)}
        className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-6 py-2 text-left hover:text-accent"
      >
        <span className="max-w-full truncate">{session.label}</span>
        <span className="text-muted tabular-nums">
          {session.id === currentId
            ? 'Open now'
            : new Date(Number(session.id)).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}
        </span>
      </button>
    </EditableRow>
  )
}

export function HistoryPage({ sessions, artifacts, ...actions }: HistoryProps & { artifacts: CodingArtifact[] }) {
  const [query, setQuery] = useState('')
  const found = searchSessions(sessions, query)
  return (
    <>
      <Section title="Conversations" note={`Open one to carry on where you left off. The last ${MAX_SESSIONS} are kept, in this browser only.`}>
        {sessions.length > 0 && (
          <label className="flex items-center gap-3 py-2.5 text-muted">
            <Search size={16} aria-hidden="true" />
            <input
              type="search"
              aria-label="Search conversations"
              placeholder="Search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="min-w-0 flex-1 rounded-md bg-transparent px-1 py-1 text-[14px] text-foreground placeholder:text-muted"
            />
          </label>
        )}
        {sessions.length === 0 && <Row label="Your conversations will appear here after Casper's first reply." value="" />}
        {sessions.length > 0 && found.length === 0 && <Row label={`Nothing matches "${query}".`} value="" />}
        {found.map((session) => <Conversation key={session.id} session={session} {...actions} />)}
      </Section>
      {artifacts.length > 0 && (
        <Section title="Scripts" note="Programs Casper wrote for you. Click one to download it.">
          {artifacts.map((artifact) => (
            <a
              key={artifact.name}
              href={artifact.url}
              download={artifact.name}
              className="flex items-baseline justify-between gap-6 py-3 text-[14px] hover:text-accent"
            >
              <span className="min-w-0 truncate">{artifact.task || artifact.name}</span>
              <span className={`shrink-0 ${artifact.success ? 'text-success' : 'text-danger'}`}>
                {artifact.success ? 'Ran' : 'Failed'}
              </span>
            </a>
          ))}
        </Section>
      )}
    </>
  )
}
