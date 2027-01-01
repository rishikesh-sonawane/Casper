import { useEffect, useState } from 'react'
import { X } from 'lucide-react'
import type { Reminder } from '../../hooks/useAssistant'

export function left(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds))
  const two = (n: number) => String(n).padStart(2, '0')
  return s >= 3600 ? `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}` : `${Math.floor(s / 60)}:${two(s % 60)}`
}

function when(reminder: Reminder, now: number): string {
  if (reminder.state === 'ringing') return 'Now'
  if (reminder.kind === 'timer') return left(reminder.due_at - now / 1000)
  const due = new Date(reminder.due_at * 1000)
  const today = due.toDateString() === new Date(now).toDateString()
  return due.toLocaleString([], { ...(today ? {} : { weekday: 'short', day: 'numeric', month: 'short' }), hour: 'numeric', minute: '2-digit' })
}

export const NAMES = { timer: 'Timer', alarm: 'Alarm', reminder: 'Reminder' }

/** Waiting and ringing timers, alarms and reminders. */
export function Reminders({ items, onDismiss }: { items: Reminder[]; onDismiss: (id: number) => void }) {
  const [now, setNow] = useState(() => Date.now())
  const counting = items.some((r) => r.kind === 'timer' && r.state === 'pending')
  useEffect(() => {
    // Also once a minute, so "today" stays right for clock times.
    const timer = window.setInterval(() => setNow(Date.now()), counting ? 500 : 60_000)
    return () => window.clearInterval(timer)
  }, [counting, items])

  if (items.length === 0) return null
  return (
    <ul aria-label="Timers and reminders" className="mx-auto flex max-h-32 w-full max-w-2xl flex-wrap justify-center gap-2 overflow-y-auto px-3 py-2">
      {/* A ringing one must not be below the fold of a short strip. */}
      {[...items].sort((a, b) => Number(b.state === 'ringing') - Number(a.state === 'ringing')).map((r) => {
        const name = r.label || NAMES[r.kind]
        return (
          <li
            key={r.id}
            role={r.state === 'ringing' ? 'alert' : undefined}
            className={`grow-in smoked flex max-w-full items-center gap-2 rounded-full py-1 pr-1 pl-3.5 text-[14px] ${r.state === 'ringing' ? 'ring-once ring-1 ring-accent' : ''}`}
          >
            <span className="min-w-0 truncate">{name}</span>
            <span className={`shrink-0 whitespace-nowrap tabular-nums ${r.state === 'ringing' ? 'text-accent' : 'text-muted'}`}>{when(r, now)}</span>
            <button
              type="button"
              aria-label={`${r.state === 'ringing' ? 'Dismiss' : 'Cancel'} ${name}`}
              onClick={() => onDismiss(r.id)}
              className="rounded-full p-2 text-muted hover:bg-foreground/10 hover:text-foreground"
            >
              <X size={14} />
            </button>
          </li>
        )
      })}
    </ul>
  )
}
