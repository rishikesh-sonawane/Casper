import { useEffect, useState } from 'react'
import { X } from 'lucide-react'
import type { Reminder } from '../../hooks/useAssistant'
import { IconButton, Row, Section } from './Page'
import { NAMES, left } from './Reminders'

const clock = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

/** Every timer, alarm and reminder, ringing ones first, then the soonest. */
export function RemindersPage({ items, onDismiss }: { items: Reminder[]; onDismiss: (id: number) => void }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(timer)
  }, [])

  const sorted = [...items].sort((a, b) => Number(b.state === 'ringing') - Number(a.state === 'ringing') || a.due_at - b.due_at)
  return (
    <Section title="Scheduled" note='To add one, tell Casper something like "remind me at 6 pm to call home" or "set a timer for 10 minutes".'>
      {items.length === 0 && <Row label="Nothing scheduled." value="" />}
      {sorted.map((r) => {
        const name = r.label || NAMES[r.kind]
        const ringing = r.state === 'ringing'
        return (
          <div key={r.id} role={ringing ? 'alert' : undefined} className="flex items-center gap-3 py-2 text-[14px]">
            <div className="min-w-0 flex-1">
              <p className="break-words leading-6">{name}</p>
              <p className="text-[13px] text-muted">
                {NAMES[r.kind]}, {clock(r.due_at)}
                {ringing ? <span className="text-accent">, ringing now</span> : r.kind === 'timer' && <span className="tabular-nums">, {left(r.due_at - now / 1000)} left</span>}
              </p>
            </div>
            <IconButton label={`${ringing ? 'Dismiss' : 'Cancel'} ${name}`} onClick={() => onDismiss(r.id)}>
              <X size={16} />
            </IconButton>
          </div>
        )
      })}
    </Section>
  )
}
