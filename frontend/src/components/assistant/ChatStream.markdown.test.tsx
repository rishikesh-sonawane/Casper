import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ChatStream } from './ChatStream'

describe('ChatStream depth (D9)', () => {
  it('renders inline code and bold without raw markers', () => {
    render(<ChatStream messages={[{ id: 1, role: 'assistant', text: 'Use `npm test` now **ok**.' }]} />)
    expect(screen.getByText('npm test').tagName).toBe('CODE')
    expect(screen.getByText('ok').tagName).toBe('STRONG')
    expect(screen.queryByText(/`npm/)).toBeNull()
  })

  it('renders headings and links without raw markers', () => {
    const text = '## Findings\nSee [the guide](https://example.com/a).\n### **Bold** [heading](https://example.com/b)'
    const { container } = render(<ChatStream messages={[{ id: 1, role: 'assistant', text }]} />)
    expect(screen.getByText('Findings').closest('strong')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'the guide' }).getAttribute('href')).toBe('https://example.com/a')
    expect(screen.getByRole('link', { name: 'heading' })).toBeTruthy()
    expect(container.textContent).not.toMatch(/##|\*\*|\]\(/)
  })

  it('renders fenced code blocks as preformatted text', () => {
    const { container } = render(
      <ChatStream
        messages={[
          {
            id: 1,
            role: 'assistant',
            text: "Here's the script:\n\n```python\nprint('hi')\n```\n\nIt ran.",
          },
        ]}
      />,
    )
    const pre = container.querySelector('pre')
    expect(pre?.textContent).toBe("print('hi')")
    expect(screen.queryByText(/```/)).toBeNull()
    expect(screen.getByText("Here's the script:")).toBeTruthy()
  })

  it('shows the routed agent badge', () => {
    render(
      <ChatStream
        messages={[
          {
            id: 1,
            role: 'assistant',
            text: "Here's the script.",
            agent: 'coding',
          },
        ]}
      />,
    )
    expect(screen.getByText(/routed to coding agent/i)).toBeTruthy()
  })

  it('shows research source links with confidence', () => {
    render(
      <ChatStream
        messages={[
          {
            id: 1,
            role: 'assistant',
            text: 'Cloves contain eugenol.',
            agent: 'research',
            sources: [
              {
                title: 'Clove',
                url: 'https://en.wikipedia.org/wiki/Clove',
                confidence: 0.9,
              },
            ],
          },
        ]}
      />,
    )
    const link = screen.getByRole('link', { name: /clove · 90%/i })
    expect(link.getAttribute('href')).toBe('https://en.wikipedia.org/wiki/Clove')
    expect(screen.getByText(/sources/i)).toBeTruthy()
  })

  it('shows a copy button and timestamp', () => {
    render(<ChatStream messages={[{ id: 1, role: 'assistant', text: 'Hello', ts: '12:30' }]} />)
    expect(screen.getByRole('button', { name: /copy/i })).toBeTruthy()
    expect(screen.getByText('12:30')).toBeTruthy()
  })
})
