import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { NavPanel } from './NavPanel'

const health = {
  llm: {
    chain: [
      { provider: 'groq', model: 'groq/openai/gpt-oss-120b', ready: false },
      { provider: 'gemini', model: 'gemini-3.5-flash-lite', ready: true },
      { provider: 'ollama', model: 'qwen3', ready: true },
    ],
    spend: { calls: 48 },
  },
  services: { stt: 'ready', tts: 'cold', tts_provider: 'kokoro', tts_voice: 'af_sky' },
}

describe('NavPanel (B10)', () => {
  it('shows the models the server reports, in the order they are tried', () => {
    render(<NavPanel page="models" voices={[]} health={health} />)
    expect(screen.getByRole('heading', { name: 'Models' })).toBeTruthy()
    expect(screen.getByText('openai/gpt-oss-120b')).toBeTruthy()
    expect(screen.getByText('groq, no API key')).toBeTruthy()
    expect(screen.getByText('gemini, tried first')).toBeTruthy()
    expect(screen.getByText('ollama, backup')).toBeTruthy()
    expect(screen.getByText('48')).toBeTruthy()
    expect(screen.getByText('kokoro, loads on first use')).toBeTruthy()
  })

  it('shows the active voice and says what goes online', () => {
    render(<NavPanel page="config" voices={['af_sky', 'am_michael']} health={health} />)
    expect(screen.getByRole('heading', { name: 'Settings' })).toBeTruthy()
    expect(screen.getByText('af_sky')).toBeTruthy()
    expect(screen.getByText(/online services/i)).toBeTruthy()
  })

  it('says so when the server does not answer', () => {
    render(<NavPanel page="models" voices={[]} health={null} />)
    expect(screen.getByText(/did not answer/i)).toBeTruthy()
  })
})
