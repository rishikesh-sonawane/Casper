import { describe, expect, it } from 'vitest'
import { createBargeInDetector } from './bargein'

const run = (levels: number[], isPlaying = true) => {
  const detect = createBargeInDetector()
  return levels.findIndex((level) => detect(level, isPlaying) !== null)
}

describe('createBargeInDetector', () => {
  // Recorded on a MacBook Air: a voice over Casper's own playback, after echo cancellation.
  it('hears speech that echo cancellation cut into bursts', () => {
    expect(run([3, 4, 7, 1513, 257, 3, 3, 3, 3, 1002, 982, 59, 50, 1273])).toBe(9)
    expect(run([5, 570, 344, 31, 77, 602, 32, 500])).toBe(5)
    expect(run([4, 714, 118, 4, 7, 3, 3, 158, 114, 3, 4, 538, 59, 440, 154, 82, 3, 4, 3, 292])).toBe(19)
  })

  it('ignores echo residue, a steady hum and a single knock', () => {
    expect(run([3, 58, 161, 3, 4, 58, 161, 120, 3, 3])).toBe(-1)
    expect(run(Array(50).fill(900))).toBe(-1)
    expect(run([5, 2000, 1500, ...Array(9).fill(5), 2000])).toBe(-1)
  })

  it('does not count the end of the question against a fast reply', () => {
    const detect = createBargeInDetector()
    for (const level of [5, 2000, 2000, 2000, 2000]) expect(detect(level, false)).toBe(null)
    expect(detect(5, true)).toBe(null)
    expect(detect(2000, true)).toBe(null)
  })

  const actions = (levels: number[]) => {
    const detect = createBargeInDetector()
    return levels.map((level) => detect(level, true)).filter(Boolean)
  }

  it('asks what a short sound was once it ends', () => {
    expect(actions([5, ...Array(4).fill(900), ...Array(8).fill(5)])).toEqual(['duck', 'check'])
  })

  it('stops for speech that goes on, without asking', () => {
    expect(actions([5, ...Array(10).fill(900)])).toEqual(['duck', 'check-long'])
  })
})
