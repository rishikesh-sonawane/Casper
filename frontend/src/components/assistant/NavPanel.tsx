import type { CodingArtifact, Reminder } from '../../hooks/useAssistant'
import { HistoryPage } from './HistoryPage'
import { MemoryPage } from './MemoryPage'
import { RemindersPage } from './RemindersPage'
import type { HistoryProps } from './HistoryPage'
import { Row, Section } from './Page'

/** The parts of `/health` these pages show. */
export interface Health {
  llm?: {
    chain?: { provider: string; model: string; ready: boolean }[]
    spend?: { calls?: number }
  }
  services?: { stt?: string; tts?: string; tts_provider?: string; tts_voice?: string }
}

interface NavPanelProps {
  page: string
  voices: string[]
  /** undefined while loading, null when the server did not answer. */
  health?: Health | null
  history?: HistoryProps
  artifacts?: CodingArtifact[]
  reminders?: Reminder[]
  onDismiss?: (id: number) => void
}

const TITLES: Record<string, string> = { models: 'Models', config: 'Settings', history: 'History', reminders: 'Reminders', memory: 'Memory' }

const loaded = (state?: string) => (state === 'ready' ? 'loaded' : 'loads on first use')

function Models({ health }: { health: Health }) {
  const chain = health.llm?.chain ?? []
  const first = chain.findIndex((entry) => entry.ready)
  return (
    <>
      <Section title="Language models" note="Casper asks the first one, then works down the list if it doesn't answer.">
        {chain.length === 0 && <Row label="No models reported by the server" value="" />}
        {chain.map((entry, i) => (
          <Row
            key={`${entry.provider}-${entry.model}`}
            label={entry.model.replace(`${entry.provider}/`, '')}
            value={
              <span className="inline-block first-letter:uppercase">
                {`${entry.provider}, ${!entry.ready ? 'no API key' : i === first ? 'tried first' : 'backup'}`}
              </span>
            }
          />
        ))}
        {health.llm?.spend?.calls !== undefined && (
          <Row label="Requests today (UTC)" value={<span className="tabular-nums">{health.llm.spend.calls}</span>} />
        )}
      </Section>
      <Section title="Speech">
        <Row label="Speech recognition" value={`Moonshine, ${loaded(health.services?.stt)}`} />
        <Row label="Voice" value={
            <span className="inline-block first-letter:uppercase">
              {`${health.services?.tts_provider || 'not reported'}, ${loaded(health.services?.tts)}`}
            </span>
          } />
      </Section>
    </>
  )
}

function SettingsPage({ health, voices }: { health: Health; voices: string[] }) {
  return (
    <>
      <Section title="Voice" note="To change the voice, edit config/settings.yaml and restart Casper.">
        <Row label="Current voice" value={health.services?.tts_voice || 'Not reported'} />
        <Row label="Available voices" value={voices.length ? voices.join(', ') : 'None reported'} />
      </Section>
      <Section
        title="Privacy"
        note="Your voice is transcribed on this Mac, and Casper's voice is made here too. Questions go to whichever model answers: Ollama runs on this Mac, the others are online services. Research also searches the web."
      >
        <Row label="History page" value="Kept in this browser" />
      </Section>
    </>
  )
}

/** The History, Reminders, Memory, Models and Settings pages. */
export function NavPanel({ page, voices, health, history, artifacts = [], reminders = [], onDismiss = () => {} }: NavPanelProps) {
  if (!TITLES[page]) return null
  return (
    <div className="fade-top min-h-0 flex-1 overflow-y-auto" data-testid="nav-panel">
      <div className="mx-auto w-full max-w-3xl space-y-10 px-5 py-8 md:px-8 md:py-10">
        <h1 className="font-display text-[36px] leading-tight">{TITLES[page]}</h1>
        {page === 'history' && history ? (
          <HistoryPage {...history} artifacts={artifacts} />
        ) : page === 'reminders' ? (
          <RemindersPage items={reminders} onDismiss={onDismiss} />
        ) : page === 'memory' ? (
          <MemoryPage />
        ) : health ? (
          page === 'models' ? <Models health={health} /> : <SettingsPage health={health} voices={voices} />
        ) : (
          <p className="text-[14px] text-muted">
            {health === null ? "Casper's server did not answer. Start it, then come back to this page." : 'Loading…'}
          </p>
        )}
      </div>
    </div>
  )
}
