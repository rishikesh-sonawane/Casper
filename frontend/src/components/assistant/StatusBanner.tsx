import type { ConnectionState } from '../../hooks/useAssistant'

interface StatusBannerProps {
  connectionState: ConnectionState
  isThinking: boolean
  /** Replaces "Thinking…" while a long reply says what it is doing. */
  progress?: string
  isSpeaking: boolean
  isListening?: boolean
  isAlwaysOn?: boolean
  micLevel?: number
  error?: string
  onRetry?: () => void
  idleText?: string
}

/** What Casper is doing right now, or what went wrong and how to retry. */
export function StatusBanner({
  connectionState,
  isThinking,
  progress,
  isSpeaking,
  isListening = false,
  isAlwaysOn = false,
  micLevel = 0,
  error,
  onRetry,
  idleText = 'Ready',
}: StatusBannerProps) {
  const text = error
    ? error
    : progress
      ? `${progress}…`
    : connectionState === 'offline'
      ? 'Offline. Reconnecting…'
      : isThinking
        ? 'Thinking…'
        : isSpeaking
          ? 'Speaking'
          : isListening
            ? 'Listening'
            : connectionState === 'connecting'
              ? 'Connecting…'
              : isAlwaysOn
                ? 'Waiting for the wake word'
                : idleText

  return (
    <div className="flex min-h-8 min-w-0 items-center gap-3 text-[14px] text-foreground">
      <span role="status" className={`min-w-0 ${error ? 'text-danger' : ''}`}><span key={text} className="fade">{text}</span></span>
      {isListening && !error && (
        <span className="flex items-center gap-0.5" data-testid="mic-meter" aria-hidden="true">
          {[0, 1, 2, 3].map((bar) => (
            <span
              key={bar}
              className="h-3 w-1 rounded-full bg-accent transition-opacity duration-100"
              style={{ opacity: micLevel * 4 > bar ? 1 : 0.25 }}
            />
          ))}
        </span>
      )}
      {error && onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="pressable shrink-0 rounded-lg bg-surface-2 px-3 py-1.5 font-medium text-foreground hover:bg-line"
        >
          Retry
        </button>
      )}
    </div>
  )
}
