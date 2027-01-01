import { describe, expect, it, vi } from 'vitest'
import { EARCONS, playEarcon } from './earcons'

describe('playEarcon', () => {
  it('uses a distinct tone per cue', () => {
    const gain = {
      gain: { setValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() },
      connect: vi.fn(),
    }
    const osc = {
      frequency: { value: 0 },
      connect: vi.fn(() => gain),
      start: vi.fn(),
      stop: vi.fn(),
      onended: null as null | (() => void),
    }
    const ctx = {
      createOscillator: () => osc,
      createGain: () => gain,
      currentTime: 1,
      destination: {},
    }
    // @ts-expect-error minimal fake AudioContext
    globalThis.AudioContext = class { constructor() { return ctx } }
    playEarcon('wake')
    expect(osc.frequency.value).toBe(EARCONS.wake.frequency)
    expect(osc.start).toHaveBeenCalledWith(1)
    expect(osc.stop).toHaveBeenCalled()
  })
})
