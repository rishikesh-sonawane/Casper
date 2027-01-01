// Mean absolute sample level (of 32767) below which a mic chunk is never speech.
// Built-in speakers and mic: Casper's own echo stayed under 161 but for one stray 369, quiet speech over it mostly at 200-700.
const MIN_SPEECH_LEVEL = 200
const WINDOW_CHUNKS = 10
const LOUD_CHUNKS = 3

// In 100 ms chunks: speech this long is never a "mm-hmm", and this much quiet ends what was said.
const LONG_CHUNKS = 10
const END_CHUNKS = 4

/** `duck`: lower the volume. `check`: a short utterance ended, ask what it was. `check-long`: still talking, ask who. */
export type BargeIn = 'duck' | 'check' | 'check-long' | null

/**
 * Follows the user talking over Casper, one 100 ms mic chunk at a time.
 * Loud chunks need not be consecutive: echo cancellation cuts speech over playback into bursts.
 */
export function createBargeInDetector() {
  let floor = Infinity
  let recent: boolean[] = []
  let speech: { age: number; quiet: number } | null = null
  let checking = false

  const detect = (level: number, isPlaying: boolean): BargeIn => {
    // Speech has to stand out from this room's own noise: the floor drops to
    // a quieter chunk at once and climbs about 5% per chunk.
    floor = Math.min(level, floor * 1.05 + 1)
    const loud = level > Math.max(MIN_SPEECH_LEVEL, floor * 3)
    if (checking) return null
    if (speech) {
      speech.age += 1
      speech.quiet = loud ? 0 : speech.quiet + 1
      if (speech.quiet >= END_CHUNKS) {
        speech = null
        checking = true
        return 'check'
      }
      if (speech.age - speech.quiet < LONG_CHUNKS) return null
      speech = null
      checking = true
      return 'check-long'
    }
    if (!isPlaying) {
      recent = []
      return null
    }
    recent = [...recent, loud].slice(-WINDOW_CHUNKS)
    if (recent.filter(Boolean).length < LOUD_CHUNKS) return null
    speech = { age: recent.length - recent.indexOf(true), quiet: 0 }
    recent = []
    return 'duck'
  }

  return Object.assign(detect, {
    /** Still deciding: keep the mic audio, it may be the start of the next question. */
    holding: () => speech !== null || checking,
    reset: () => {
      speech = null
      checking = false
      recent = []
    },
  })
}
