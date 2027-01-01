/** Tiny WebAudio earcons — five UI cues, no audio files or network needed (E2). */

export const EARCONS = {
  send: { frequency: 520, duration: 0.07, volume: 0.05 },
  wake: { frequency: 880, duration: 0.14, volume: 0.08 },
  error: { frequency: 220, duration: 0.18, volume: 0.07 },
  done: { frequency: 660, duration: 0.1, volume: 0.05 },
} as const

export type Earcon = keyof typeof EARCONS

let context: AudioContext | null = null

export function playEarcon(kind: Earcon): void {
  try {
    if (!context) context = new AudioContext()
    const ctx = context
    const { frequency, duration, volume } = EARCONS[kind]
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = 'sine'
    osc.frequency.value = frequency
    gain.gain.setValueAtTime(volume, ctx.currentTime)
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + duration)
    osc.connect(gain).connect(ctx.destination)
    osc.start(ctx.currentTime)
    osc.stop(ctx.currentTime + duration)
    osc.onended = () => { osc.disconnect(); gain.disconnect() }
  } catch {
    // Earcons are decorative — never break the interaction if audio is blocked.
  }
}
