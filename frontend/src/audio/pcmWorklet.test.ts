import { describe, expect, it } from 'vitest'
import { PCM_WORKLET } from './pcmWorklet'

/** Run one second of a constant signal through the worklet at a device rate. */
function samplesPerSecond(rate: number): number {
  let sent = 0
  let Processor: new () => { filled: number; process(inputs: Float32Array[][]): boolean }
  class Base { port = { postMessage: (data: ArrayBuffer) => { sent += data.byteLength / 2 } } }
  new Function('AudioWorkletProcessor', 'registerProcessor', 'sampleRate', PCM_WORKLET)(
    Base, (_: string, made: typeof Processor) => { Processor = made }, rate,
  )
  const worklet = new Processor!()
  for (let done = 0; done < rate; done += 128) worklet.process([[new Float32Array(Math.min(128, rate - done)).fill(0.5)]])
  return sent + worklet.filled
}

describe('microphone worklet', () => {
  it.each([16000, 24000, 44100, 48000])('sends 16000 samples for a second at %i Hz', (rate) => {
    expect(Math.abs(samplesPerSecond(rate) - 16000)).toBeLessThanOrEqual(1)
  })
})
