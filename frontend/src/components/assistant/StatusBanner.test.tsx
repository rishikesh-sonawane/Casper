import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { StatusBanner } from './StatusBanner'

describe('StatusBanner (D7)', () => {
  it('shows thinking state', () => {
    render(<StatusBanner connectionState="online" isThinking isSpeaking={false} />)
    expect(screen.getByText(/thinking/i)).toBeTruthy()
  })

  it('shows reconnect banner when offline with retry affordance', () => {
    render(<StatusBanner connectionState="offline" isThinking={false} isSpeaking={false} />)
    expect(screen.getByRole('status').textContent).toMatch(/offline|reconnect/i)
  })

  it('shows error with a retry button', () => {
    const retry = vi.fn()
    render(<StatusBanner connectionState="online" isThinking={false} isSpeaking={false} error="boom" onRetry={retry} />)
    screen.getByRole('button', { name: /retry/i }).click()
    expect(retry).toHaveBeenCalledOnce()
  })
})
