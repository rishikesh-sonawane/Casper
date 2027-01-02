import { useEffect, useRef, useState } from 'react'
import { Check, Copy, Download, Pencil, RotateCcw } from 'lucide-react'
import type { ChatMessage } from '../../hooks/useAssistant'

interface ChatStreamProps {
  messages: ChatMessage[]
  partial?: string
  /** Ask a question again, as it was or reworded; later messages are dropped. */
  onResend?: (id: number, text: string) => void
}

const ROUTE_LABELS: Record<string, string> = {
  coding: 'coding agent',
  research: 'research agent',
  browser: 'browser agent',
  mac_control: 'Mac control agent',
  tools: 'tools',
  memory_access: 'memory agent',
  reminder: 'reminders',
}

/** Minimal, safe markdown: `code`, **bold**, headings and links. No raw HTML. */
function InlineText({ text }: { text: string }) {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*|^#{1,6} .+$|\[[^\]]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s)]+)/gm)
  return (
    <>
      {parts.map((part, i) => {
        if (part.startsWith('`') && part.endsWith('`')) {
          return <code key={i} className="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-[0.9em]">{part.slice(1, -1)}</code>
        }
        if (part.startsWith('**') && part.endsWith('**')) return <strong key={i}>{part.slice(2, -2)}</strong>
        if (/^#{1,6} /.test(part)) return <strong key={i}><InlineText text={part.replace(/^#+ /, '')} /></strong>
        const link = part.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/)
        if (link || /^https?:\/\//.test(part)) {
          return (
            <a key={i} href={link?.[2] ?? part} target="_blank" rel="noopener noreferrer" className="text-accent underline underline-offset-4">
              {link?.[1] ?? 'source'}
            </a>
          )
        }
        return <span key={i}>{part}</span>
      })}
    </>
  )
}

/** Split fenced code blocks from prose; code is rendered as text, never HTML. */
export function RichText({ text }: { text: string }) {
  const parts = text.split(/```/)
  return (
    <>
      {parts.map((part, i) => {
        if (i % 2 === 1) {
          const body = part.replace(/^(?:python|py|text|bash|sh|json|javascript|js)\n/i, '').replace(/\n$/, '')
          return (
            <div key={i} className="relative my-3">
              <pre
                tabIndex={0}
                className="overflow-x-auto rounded-xl border border-line bg-black/30 p-4 pr-12 text-[13px] leading-6"
              >
                <code className="font-mono whitespace-pre">{body}</code>
              </pre>
              <span className="absolute top-2.5 right-2.5 text-muted">
                <CopyButton text={body} label="Copy code" />
              </span>
            </div>
          )
        }
        const prose = parts.length > 1 ? part.trim() : part
        return prose ? <InlineText key={i} text={prose} /> : null
      })}
    </>
  )
}

const MESSAGE_BUTTON = 'pressable -m-1 rounded-md p-2 hover:bg-surface-2 hover:text-foreground'

function EditForm({ text, onSend, onCancel }: { text: string; onSend: (text: string) => void; onCancel: () => void }) {
  const [draft, setDraft] = useState(text)
  const send = () => { if (draft.trim()) onSend(draft.trim()) }
  return (
    <form className="w-full sm:w-[80%]" onSubmit={(e) => { e.preventDefault(); send() }}>
      <textarea
        aria-label="Edit your message"
        value={draft}
        rows={Math.min(8, draft.split('\n').length + 1)}
        autoFocus
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') onCancel()
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            send()
          }
        }}
        className="w-full resize-none rounded-2xl bg-surface-2 px-4 py-2 text-[16px] leading-7"
      />
      <div className="mt-1 flex justify-end gap-2 text-[14px]">
        <button type="button" className={CHIP} onClick={onCancel}>Keep as it was</button>
        <button type="submit" className={CHIP}>Send</button>
      </div>
    </form>
  )
}

function CopyButton({ text, label = 'Copy message' }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(false), 1500)
    return () => window.clearTimeout(timer)
  }, [copied])
  const Icon = copied ? Check : Copy
  return (
    <button
      type="button"
      aria-label={copied ? 'Copied' : label}
      title={copied ? 'Copied' : 'Copy'}
      className={MESSAGE_BUTTON}
      onClick={() => void navigator.clipboard?.writeText(text).then(() => setCopied(true)).catch(() => {})}
    >
      <Icon size={14} />
    </button>
  )
}

const CHIP =
  'pressable inline-flex max-w-full items-center gap-1.5 rounded-lg bg-foreground/8 px-2.5 py-1.5 text-foreground hover:bg-foreground/14'

/** The conversation: your messages in bubbles, Casper's replies as plain text. */
export function ChatStream({ messages, partial = '', onResend }: ChatStreamProps) {
  const [editingId, setEditingId] = useState<number>()
  const scrollRef = useRef<HTMLDivElement>(null)
  const followRef = useRef(true)
  // Only messages that arrive while the chat is open move in, not a whole reopened one.
  const [opened] = useState(() => new Set(messages.map((m) => m.id)))
  const lastUserId = messages.findLast((m) => m.role === 'user')?.id

  useEffect(() => {
    followRef.current = true
  }, [lastUserId])

  // Keep up with a growing reply, unless the user scrolled up to read.
  useEffect(() => {
    const el = scrollRef.current
    if (el && followRef.current) el.scrollTop = el.scrollHeight
  }, [messages, partial])

  if (messages.length === 0 && !partial) return null

  return (
    <div
      ref={scrollRef}
      onScroll={(e) => {
        const el = e.currentTarget
        followRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48
      }}
      className="fade-top min-h-0 flex-1 overflow-y-auto"
      role="log"
      aria-live="polite"
      aria-label="Conversation"
      tabIndex={0}
    >
      <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col justify-end gap-3 px-5 py-8 md:px-8">
        {messages.map((m) => {
          const isUser = m.role === 'user'
          return (
            <div key={m.id} className={`group flex flex-col ${opened.has(m.id) ? '' : 'rise'} ${isUser ? 'mt-4 items-end gap-x-3 sm:pointer-fine:flex-row-reverse' : 'items-start'}`}>
              {editingId === m.id ? (
                <EditForm
                  text={m.text}
                  onCancel={() => setEditingId(undefined)}
                  onSend={(text) => {
                    setEditingId(undefined)
                    onResend?.(m.id, text)
                  }}
                />
              ) : (
              <div
                className={`max-w-full whitespace-pre-wrap break-words text-[16px] leading-7 ${
                  isUser ? 'rounded-2xl rounded-br-md bg-surface-2/85 px-4 py-2 sm:max-w-[80%]' : 'w-full'
                }`}
              >
                <RichText text={m.text} />
              </div>
              )}
              {m.sources && m.sources.length > 0 && (
                <div className="mt-3 flex max-w-full flex-wrap items-center gap-2 text-[13px] text-muted">
                  <span>Sources</span>
                  {m.sources.map((source, i) => (
                    <a
                      key={`${source.url}-${i}`}
                      href={source.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={CHIP}
                      title={`${source.title}, ${Math.round(source.confidence * 100)}% confidence`}
                    >
                      <span className="truncate">{source.title} · {Math.round(source.confidence * 100)}%</span>
                    </a>
                  ))}
                </div>
              )}
              {m.artifact && (
                <div className="mt-3 flex max-w-full flex-wrap items-center gap-2 text-[13px]">
                  <a href={m.artifact.url} download={m.artifact.name} className={CHIP}>
                    <Download size={14} aria-hidden="true" />
                    <span className="truncate">{m.artifact.name}</span>
                  </a>
                  <span className={m.artifact.success ? 'text-success' : 'text-danger'}>
                    {m.artifact.success ? 'Ran without errors' : 'Run failed'}
                  </span>
                </div>
              )}
              <div className="mt-1.5 flex min-h-7 items-center gap-3 text-[12px] text-muted">
                {m.agent && ROUTE_LABELS[m.agent] && <span>Routed to {ROUTE_LABELS[m.agent]}</span>}
                <span className="flex items-center gap-3 transition-opacity duration-150 focus-within:opacity-100 group-hover:opacity-100 pointer-fine:opacity-0">
                  {m.ts && <span className="tabular-nums">{m.ts}</span>}
                  <CopyButton text={m.text} />
                  {isUser && onResend && (
                    <>
                      <button type="button" aria-label="Edit message" title="Edit" className={MESSAGE_BUTTON} onClick={() => setEditingId(m.id)}>
                        <Pencil size={14} />
                      </button>
                      <button type="button" aria-label="Ask again" title="Ask again" className={MESSAGE_BUTTON} onClick={() => onResend(m.id, m.text)}>
                        <RotateCcw size={14} />
                      </button>
                    </>
                  )}
                </span>
              </div>
            </div>
          )
        })}
        {partial && (
          <div
            className="max-w-full self-end break-words rounded-2xl rounded-br-md border border-dashed border-line px-4 py-2 text-[16px] leading-7 text-muted sm:max-w-[80%]"
            data-testid="partial-transcript"
          >
            {partial}
          </div>
        )}
      </div>
    </div>
  )
}
