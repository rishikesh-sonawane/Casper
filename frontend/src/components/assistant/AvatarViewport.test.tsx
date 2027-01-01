import { describe, expect, it } from 'vitest'
import { render } from '@testing-library/react'
import { AvatarViewport } from './AvatarViewport'

describe('AvatarViewport audio reactivity (E3)', () => {
  it('scales the glow with the audio level', () => {
    const { container } = render(<AvatarViewport isSpeaking isListening={false} audioLevel={0.8} />)
    const glow = container.querySelector('[data-testid="audio-glow"]')
    expect(glow).toBeTruthy()
    expect(glow?.getAttribute('style')).toContain('opacity')
    expect(glow?.getAttribute('style')).toContain('scale')
  })

  it('has no glow when idle', () => {
    const { container } = render(<AvatarViewport isSpeaking={false} isListening={false} audioLevel={0} />)
    const glow = container.querySelector('[data-testid="audio-glow"]')
    expect(glow?.getAttribute('style')).toContain('opacity: 0')
  })
})
