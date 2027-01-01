import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { VoiceSettings } from './VoiceSettings'

describe('VoiceSettings (E14)', () => {
  it('lists voices and selects one', () => {
    const onVoice = vi.fn()
    render(<VoiceSettings voices={['af_sky', 'am_michael']} voice="af_sky" speed={1} onVoice={onVoice} onSpeed={vi.fn()} />)
    screen.getByRole('button', { name: 'am_michael' }).click()
    expect(onVoice).toHaveBeenCalledWith('am_michael')
  })

  it('shows speaking speed control', () => {
    render(<VoiceSettings voices={[]} voice="af_sky" speed={1.1} onVoice={vi.fn()} onSpeed={vi.fn()} />)
    expect(screen.getByLabelText(/speed/i)).toBeTruthy()
  })
})
