import { useState } from 'react'
import { SlidersHorizontal } from 'lucide-react'

interface DebugTogglesProps {
  forceSpeak: (on: boolean) => void
  forceListen: (on: boolean) => void
  forceAlwaysOn: (on: boolean) => void
}

function Toggle({
  label,
  onToggle,
}: {
  label: string
  onToggle: (on: boolean) => void
}) {
  const [on, setOn] = useState(false)
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={() => {
        const next = !on
        setOn(next)
        onToggle(next)
      }}
      className="flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 transition-colors hover:bg-surface-2"
    >
      <span className="text-[12px] text-muted">{label}</span>
      <span
        className={`relative h-4 w-7 rounded-full transition-colors ${
          on ? 'bg-accent' : 'bg-surface-2'
        }`}
      >
        <span
          className={`absolute top-0.5 h-3 w-3 rounded-full bg-foreground transition-all ${
            on ? 'left-3.5' : 'left-0.5'
          }`}
        />
      </span>
    </button>
  )
}

/**
 * Development-only toggles to see each avatar state without real audio.
 */
export function DebugToggles({ forceSpeak, forceListen, forceAlwaysOn }: DebugTogglesProps) {
  return (
    <details className="absolute right-4 top-4 z-20 hidden rounded-xl bg-surface p-1 open:w-48 md:block">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-1 text-[12px] text-muted">
        <SlidersHorizontal size={13} /> Debug state
      </summary>
      <Toggle label="Force Speak State" onToggle={forceSpeak} />
      <Toggle label="Force Listen State" onToggle={forceListen} />
      <Toggle label="Force Always-On" onToggle={forceAlwaysOn} />
    </details>
  )
}