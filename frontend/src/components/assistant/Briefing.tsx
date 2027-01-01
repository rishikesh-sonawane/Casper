import { useEffect, useState } from 'react'

interface Today {
  weather?: { city: string; temp: number; sky: string; high: number; low: number } | null
  events?: { title: string; start: number; all_day: boolean }[] | null
}

const time = (seconds: number) => new Date(seconds * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })

/** Weather and the rest of today's calendar. Renders nothing when neither is known. */
export function Briefing() {
  const [today, setToday] = useState<Today>()
  useEffect(() => {
    let gone = false
    fetch('/briefing')
      .then((response) => (response.ok ? response.json() : {}))
      .then((data: Today) => { if (!gone) setToday(data) })
      .catch(() => { if (!gone) setToday({}) })
    return () => { gone = true }
  }, [])

  // Room for the usual three lines, so the screen does not jump when they arrive.
  if (!today) return <div className="mt-5 min-h-[4.5rem]" aria-hidden="true" />
  const { weather, events } = today
  if (!weather && !events) return null
  return (
    <div aria-label="Today" role="group" className="fade mt-5 flex min-h-[4.5rem] w-full max-w-md flex-col items-center gap-1 px-4 text-[14px] text-muted">
      {weather && (
        <p className="text-balance">
          <span className="text-foreground">{weather.temp}°</span> and {weather.sky} in {weather.city}. High {weather.high}°, low {weather.low}°.
        </p>
      )}
      {events && events.length === 0 && <p>Nothing else on your calendar today.</p>}
      {events?.slice(0, 3).map((event) => (
        <p key={`${event.start}-${event.title}`} className="max-w-full truncate">
          <span className="text-foreground tabular-nums">{event.all_day ? 'All day' : time(event.start)}</span> {event.title}
        </p>
      ))}
      {events && events.length > 3 && <p>and {events.length - 3} more today.</p>}
    </div>
  )
}
