import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Row, Section } from './Page'

interface Choices {
  address: string
  city: string
  voice: string
  chat: string
  coding: string
  research: string
  local_only: boolean
}

interface Loaded extends Choices {
  defaults: Pick<Choices, 'chat' | 'coding' | 'research'>
  voices: string[]
  problem?: string
  providers: { name: string; ready: boolean }[]
}

const FIELD = 'w-56 max-w-full rounded-md bg-surface-2 px-2.5 py-1.5 text-[14px] text-foreground disabled:opacity-50'
const JOBS = [['chat', 'Chat'], ['coding', 'Writing code'], ['research', 'Research']] as const

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 py-2 text-[14px]">
      <span>{label}</span>
      {children}
    </label>
  )
}

/** The user's own choices, saved on the Mac in config/settings.local.yaml. */
export function PreferencesForm() {
  /** undefined while loading, null when the server did not answer. */
  const [choices, setChoices] = useState<Loaded | null>()
  const [result, setResult] = useState<'' | 'saved' | 'failed'>('')

  useEffect(() => {
    let active = true
    fetch('/settings')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((data: Loaded) => { if (active) setChoices(data) })
      .catch(() => { if (active) setChoices(null) })
    return () => { active = false }
  }, [])

  if (!choices) {
    return (
      <Section title="Yours">
        <Row label={choices === null ? "Casper's server did not answer. Start it, then come back to this page." : 'Loading…'} value="" />
      </Section>
    )
  }

  const set = (change: Partial<Choices>) => {
    setResult('')
    setChoices({ ...choices, ...change })
  }

  const save = async (event: FormEvent) => {
    event.preventDefault()
    try {
      const { providers: _, voices: __, defaults: ___, problem: ____, ...body } = choices
      const response = await fetch('/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (!response.ok) throw new Error(String(response.status))
      setChoices(await response.json()) // what was saved can differ from what was picked
      setResult('saved')
    } catch {
      setResult('failed')
    }
  }

  const { voices } = choices
  const known = voices.includes(choices.voice) || !choices.voice ? voices : [choices.voice, ...voices]
  return (
    <form onSubmit={(e) => void save(e)} className="space-y-10">
      {choices.problem && <p role="alert" className="text-[14px] text-danger">{choices.problem} Saving here repairs it and keeps a copy of the old file.</p>}
      <Section title="Yours">
        <Field label="What Casper calls you">
          <input className={FIELD} maxLength={40} placeholder="Nothing, or sir, ma'am, boss" value={choices.address} onChange={(e) => set({ address: e.target.value })} />
        </Field>
        <Field label="Your city, for weather">
          <input className={FIELD} maxLength={80} value={choices.city} onChange={(e) => set({ city: e.target.value })} />
        </Field>
        <Field label="Voice">
          <select className={FIELD} value={choices.voice} onChange={(e) => set({ voice: e.target.value })}>
            {known.map((v) => <option key={v}>{v}</option>)}
          </select>
        </Field>
      </Section>
      <Section title="Who answers" note="Ollama runs on this Mac; the others are online services and need a key in the .env file. Weather and web search are always online. Ollama and its models must be installed first (docs/SETUP.md).">
        <Field label="Use only models on this Mac">
          <input type="checkbox" className="size-5 accent-[var(--color-accent)]" checked={choices.local_only} onChange={(e) => set({ local_only: e.target.checked, ...(e.target.checked ? {} : choices.defaults) })} />
        </Field>
        {JOBS.map(([job, label]) => (
          <Field key={job} label={label}>
            <select className={FIELD} disabled={choices.local_only} value={choices.local_only ? 'ollama' : choices[job]} onChange={(e) => set({ [job]: e.target.value })}>
              {choices.providers.map((p) => <option key={p.name} value={p.name}>{p.ready ? p.name : `${p.name} (no key)`}</option>)}
            </select>
          </Field>
        ))}
      </Section>
      <div className="flex flex-wrap items-center gap-4 text-[14px]">
        <button type="submit" className="pressable rounded-md bg-accent-soft px-4 py-2 text-accent">Save</button>
        {result === 'saved' && <p role="status">Saved. Restart Casper to use it.</p>}
        {result === 'failed' && <p role="alert" className="text-danger">Casper could not save that.</p>}
      </div>
    </form>
  )
}
