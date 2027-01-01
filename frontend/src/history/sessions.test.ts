import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  conversationTurns, deleteSession, listSessions, renameSession, saveSession, searchSessions, sessionMarkdown,
} from './sessions'

describe('session history (E11)', () => {
  beforeEach(() => localStorage.clear())

  it('saves and lists sessions with the first user message as label', () => {
    saveSession([
      { role: 'user', text: 'hello casper' },
      { role: 'assistant', text: 'hi there' },
    ])
    const sessions = listSessions()
    expect(sessions).toHaveLength(1)
    expect(sessions[0].label).toBe('hello casper')
    expect(sessions[0].messages).toHaveLength(2)
  })

  it('updates a conversation instead of listing it once per reply', () => {
    const turn = [
      { role: 'user' as const, text: 'hello' },
      { role: 'assistant' as const, text: 'hi' },
    ]
    saveSession(turn, '1')
    saveSession([...turn, ...turn], '1')
    expect(listSessions()).toHaveLength(1)
    expect(listSessions()[0].messages).toHaveLength(4)
  })

  it('renames, finds, exports and deletes a conversation', () => {
    const turn = [
      { role: 'user' as const, text: 'tallest mountain' },
      { role: 'assistant' as const, text: 'Aconcagua', sources: [{ title: 'Atlas', url: 'https://a.test', confidence: 1 }] },
    ]
    saveSession(turn, '1')
    renameSession('1', 'Mountains')
    saveSession(turn, '1')
    expect(listSessions()[0].label).toBe('Mountains')
    expect(searchSessions(listSessions(), 'aconcagua MOUNTAINS')).toHaveLength(1)
    expect(searchSessions(listSessions(), 'aconcagua rivers')).toHaveLength(0)
    expect(sessionMarkdown(listSessions()[0])).toContain('- [Atlas](https://a.test)')
    expect(deleteSession('1')).toEqual([])
  })

  it('drops the oldest conversation when browser storage is full', () => {
    const turn = [{ role: 'user' as const, text: 'a' }, { role: 'assistant' as const, text: 'b' }]
    saveSession(turn, '1')
    saveSession(turn, '2')
    const real = Storage.prototype.setItem
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key, value) {
      if ((JSON.parse(value) as unknown[]).length > 2) throw new DOMException('full', 'QuotaExceededError')
      real.call(this, key, value)
    })
    saveSession(turn, '3')
    spy.mockRestore()
    expect(listSessions().map((s) => s.id)).toEqual(['3', '2'])
  })

  it('turns a chat into pairs, without the greeting, errors or unanswered questions', () => {
    expect(conversationTurns([
      { role: 'assistant', text: 'Hello.' },
      { role: 'user', text: 'one' }, { role: 'assistant', text: '1' },
      { role: 'user', text: 'two' }, { role: 'assistant', text: 'Error (X_1): boom' },
      { role: 'user', text: 'three' },
    ])).toEqual([['one', '1']])
  })

  it('ignores empty sessions and survives bad storage', () => {
    expect(saveSession([])).toEqual([])
    localStorage.setItem('casper.sessions', 'not json')
    expect(listSessions()).toEqual([])
  })
})
