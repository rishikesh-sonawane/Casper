/** The microphone worklet: 16 kHz int16 PCM in 100 ms pieces, whatever rate the device runs at.
 * Each output sample is the average of the input it covers; keeping every Nth sample instead
 * speeds speech up at 44.1 or 24 kHz and it is then misheard. */
export const PCM_WORKLET = `
class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.buffer = new Int16Array(1600) // 100ms @ 16kHz, not one post per 128 samples
    this.filled = 0
    this.ratio = sampleRate / 16000
    this.position = 0
    this.sum = 0
    this.count = 0
  }
  process(inputs) {
    const src = inputs[0] && inputs[0][0]
    if (!src) return true
    for (let i = 0; i < src.length; i++) {
      this.sum += src[i]
      this.count++
      if (++this.position < this.ratio) continue
      this.position -= this.ratio
      this.buffer[this.filled++] = Math.max(-32768, Math.min(32767, Math.round((this.sum / this.count) * 32767)))
      this.sum = 0
      this.count = 0
      if (this.filled === this.buffer.length) {
        const out = this.buffer
        this.port.postMessage(out.buffer, [out.buffer])
        this.buffer = new Int16Array(1600)
        this.filled = 0
      }
    }
    return true
  }
}
registerProcessor('pcm-processor', PCMProcessor)
`
