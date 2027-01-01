import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'

import { ChatStream } from './ChatStream'

describe('ChatStream', () => {
  it('renders nothing for an empty conversation', () => {
    const { container } = render(<ChatStream messages={[]} />)
    expect(container.firstChild).toBeNull()
  })

  it('renders user and assistant bubbles with their text', () => {
    render(
      <ChatStream
        messages={[
          { id: 1, role: 'user', text: 'hello casper' },
          { id: 2, role: 'assistant', text: 'Hey there.' },
        ]}
      />,
    )
    expect(screen.getByText('hello casper')).toBeInTheDocument()
    expect(screen.getByText('Hey there.')).toBeInTheDocument()
  })

  it('keeps message order', () => {
    render(
      <ChatStream
        messages={[
          { id: 1, role: 'user', text: 'first' },
          { id: 2, role: 'assistant', text: 'second' },
        ]}
      />,
    )
    const texts = screen.getAllByText(/first|second/).map((el) => el.textContent)
    expect(texts).toEqual(['first', 'second'])
  })
})
