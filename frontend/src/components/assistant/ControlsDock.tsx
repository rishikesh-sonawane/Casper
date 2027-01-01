import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Ear, Mic, Paperclip, Square } from 'lucide-react'

interface ControlsDockProps {
  isListening: boolean
  isAlwaysOn: boolean
  isReplying?: boolean
  onSend: (text: string) => void
  onToggleListening: () => void
  onToggleAlwaysOn: () => void
  onCancel: () => void
  onAttach?: (file: File) => void
}

const BUTTON = 'pressable flex h-11 w-9 sm:w-11 shrink-0 items-center justify-center rounded-full'
const QUIET = 'text-muted hover:bg-foreground/8 hover:text-foreground'
const ON = 'bg-accent text-background'
const READY = 'bg-foreground text-background'

/** Message box with wake word, microphone, and a send button that becomes Stop during a reply. */
export function ControlsDock({
  isListening,
  isAlwaysOn,
  isReplying = false,
  onSend,
  onToggleListening,
  onToggleAlwaysOn,
  onCancel,
  onAttach,
}: ControlsDockProps) {
  const fileRef = useRef<HTMLInputElement>(null)
  const [draft, setDraft] = useState('')
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const hasDraft = Boolean(draft.trim())

  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [draft])

  const submit = () => {
    if (!hasDraft) return
    onSend(draft)
    setDraft('')
  }

  return (
    <div className="flex w-full items-end gap-0 sm:gap-1 tray rounded-[28px] border border-line p-1.5 transition-colors duration-150 focus-within:border-foreground/35">
      {onAttach && (
        <>
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx,.txt,.md,.csv,.json"
            className="hidden"
            data-testid="file-input"
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) onAttach(file)
              e.target.value = ''
            }}
          />
          <button type="button" onClick={() => fileRef.current?.click()} aria-label="Attach a file" title="Attach a PDF or text file" className={`${BUTTON} ${QUIET}`}>
            <Paperclip size={20} strokeWidth={1.8} />
          </button>
        </>
      )}
      <textarea
        ref={inputRef}
        rows={1}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit() }
          if (e.key === 'Escape') { e.preventDefault(); onCancel(); setDraft('') }
        }}
        placeholder="Message Casper"
        aria-label="Message"
        className="max-h-40 min-w-0 flex-1 resize-none bg-transparent py-2.5 pl-1 sm:pr-2 placeholder:whitespace-nowrap text-base leading-6 outline-none md:text-[15px]"
      />
      <button
        type="button"
        onClick={onToggleAlwaysOn}
        aria-label={isAlwaysOn ? 'Disable always-on' : 'Enable always-on'}
        aria-pressed={isAlwaysOn}
        title={isAlwaysOn ? 'Stop waiting for the wake word' : 'Wait for the wake word'}
        className={`${BUTTON} ${isAlwaysOn ? 'bg-accent-soft text-accent' : QUIET}`}
      >
        <Ear size={20} strokeWidth={1.8} />
      </button>
      <button
        type="button"
        onClick={onToggleListening}
        aria-label={isListening ? 'Stop listening' : 'Start listening'}
        aria-pressed={isListening}
        title={isListening ? 'Turn the microphone off' : 'Talk to Casper'}
        className={`${BUTTON} ${isListening ? ON : QUIET}`}
      >
        <Mic size={20} strokeWidth={1.8} />
      </button>
      {isReplying && !hasDraft ? (
        <button type="button" onClick={onCancel} aria-label="Stop reply" title="Stop reply (Esc)" className={`${BUTTON} bg-foreground text-background`}>
          <Square size={14} fill="currentColor" />
        </button>
      ) : (
        <button
          type="button"
          onClick={submit}
          aria-label="Send message"
          title="Send"
          disabled={!hasDraft}
          className={`${BUTTON} ${hasDraft ? READY : 'bg-foreground/8 text-muted'}`}
        >
          <ArrowUp size={20} strokeWidth={2.2} />
        </button>
      )}
    </div>
  )
}
