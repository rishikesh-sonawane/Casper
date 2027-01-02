import { describe, expect, it, vi } from 'vitest'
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
    render(<NavPanel page="models" health={health} />)
    expect(screen.getByRole('heading', { name: 'Models' })).toBeTruthy()
    expect(screen.getByText('openai/gpt-oss-120b')).toBeTruthy()
    expect(screen.getByText('groq, no API key')).toBeTruthy()
    expect(screen.getByText('gemini, tried first')).toBeTruthy()
    expect(screen.getByText('ollama, backup')).toBeTruthy()
    expect(screen.getByText('48')).toBeTruthy()
    expect(screen.getByText('kokoro, loads on first use')).toBeTruthy()
  })

  it('offers the saved choices and says what goes online', async () => {
    const choices = { address: 'boss', city: '', voice: 'am_michael', chat: 'gemini', coding: 'gemini', research: 'gemini', local_only: false, providers: [], voices: ['af_sky', 'am_michael'] }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(choices))))
    render(<NavPanel page="config" health={health} />)
    expect(screen.getByRole('heading', { name: 'Settings' })).toBeTruthy()
    expect(await screen.findByDisplayValue('boss')).toBeTruthy()
    expect(screen.getByDisplayValue('am_michael')).toBeTruthy()
    expect(screen.getByText(/the others are online services and need a key/i)).toBeTruthy()
    vi.unstubAllGlobals()
  })

  it('says so when the server does not answer', () => {
    render(<NavPanel page="models" health={null} />)
    expect(screen.getByText(/did not answer/i)).toBeTruthy()
  })
})
