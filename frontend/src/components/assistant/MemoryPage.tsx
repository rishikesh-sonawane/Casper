import { useEffect, useState } from 'react'
import { EditableRow, Row, Section } from './Page'

interface Fact {
  note: string
  fact: string
}

/** What Casper remembers, straight from the notes it is stored in. */
export function MemoryPage() {
  /** undefined while loading, null when the server did not answer. */
  const [facts, setFacts] = useState<Fact[] | null>()
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    fetch('/memory')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((data: { facts: Fact[] }) => { if (active) setFacts(data.facts) })
      .catch(() => { if (active) setFacts(null) })
    return () => { active = false }
  }, [])

  const change = async (method: 'PUT' | 'DELETE', fact: Fact, text?: string) => {
    setError('')
    try {
      const response = await fetch('/memory', {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...fact, text }),
      })
      if (!response.ok) throw new Error(String(response.status))
      setFacts((prev) =>
        text === undefined
          ? prev?.filter((f) => f !== fact)
          : prev?.map((f) => (f === fact ? { ...f, fact: text } : f)),
      )
    } catch {
      setError(`Casper could not ${method === 'PUT' ? 'save that change' : 'delete that'}. Reload the page to see what is stored now.`)
    }
  }

  return (
    <Section
      title="About you"
      note={'Things you asked Casper to remember, kept as notes on this Mac. Change or delete anything here. Past chats that state it are removed too. Your daily notes and their summaries are left alone. To add something, tell Casper "remember that" and what it is.'}
    >
      {error && <p role="alert" className="py-3 text-[14px] text-danger">{error}</p>}
      {facts === undefined && <Row label="Loading…" value="" />}
      {facts === null && <Row label="Casper's server did not answer. Start it, then come back to this page." value="" />}
      {facts?.length === 0 && <Row label="Nothing yet." value="" />}
      {facts?.map((fact) => (
        <EditableRow
          key={`${fact.note}/${fact.fact}`}
          text={fact.fact}
          maxLength={500}
          editLabel="Edit"
          onEdit={(text) => void change('PUT', fact, text)}
          onDelete={() => void change('DELETE', fact)}
        >
          <div className="min-w-0 flex-1 py-2">
            <p className="break-words leading-6">{fact.fact}</p>
            <p className="text-[13px] text-muted">{fact.note}</p>
          </div>
        </EditableRow>
      ))}
    </Section>
  )
}
