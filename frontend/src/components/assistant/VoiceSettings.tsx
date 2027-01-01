interface VoiceSettingsProps {
  voices: string[]
  voice: string
  speed: number
  onVoice: (voice: string) => void
  onSpeed: (speed: number) => void
}

/** Voice/speed settings panel (E14); persists choices in localStorage. */
export function VoiceSettings({ voices, voice, speed, onVoice, onSpeed }: VoiceSettingsProps) {
  return (
    <div className="space-y-3 text-[13px]" data-testid="voice-settings">
      <div>
        <p className="mb-1 text-[11px] uppercase tracking-[0.12em] text-muted">Voice</p>
        <div className="flex flex-wrap gap-2">
          {(voices.length ? voices : [voice]).map((v) => (
            <button
              key={v}
              onClick={() => onVoice(v)}
              aria-pressed={v === voice}
              className={`rounded-lg border px-2 py-1 text-[12px] ${v === voice ? 'border-accent bg-accent-soft text-accent' : 'border-accent-border/40 text-muted'}`}
            >
              {v}
            </button>
          ))}
        </div>
      </div>
      <label className="block">
        <span className="mb-1 block text-[11px] uppercase tracking-[0.12em] text-muted">Speed</span>
        <input
          type="range"
          min={0.8}
          max={1.2}
          step={0.05}
          value={speed}
          aria-label="Speaking speed"
          onChange={(e) => onSpeed(Number(e.target.value))}
          className="w-full accent-[var(--color-accent,#EFAE42)]"
        />
        <span className="text-muted">{speed.toFixed(2)}×</span>
      </label>
      <p className="text-[11px] text-muted">Voice / speed apply to the next reply; persist in this browser.</p>
    </div>
  )
}
