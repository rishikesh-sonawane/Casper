/** Conversation history, kept in this browser. */
import type { ChatMessage } from '../hooks/useAssistant'

export type SavedMessage = Omit<ChatMessage, 'id'>

export interface SavedSession {
  id: string
  label: string
  messages: SavedMessage[]
}

const KEY = 'casper.sessions'
export const MAX_SESSIONS = 100

function store(sessions: SavedSession[]): SavedSession[] {
  let next = sessions.slice(0, MAX_SESSIONS)
  for (;;) {
    try {
      localStorage.setItem(KEY, JSON.stringify(next))
      return next
    } catch (err) {
      // Browser storage is full: let the oldest conversation go.
      if (next.length <= 1) {
        console.warn('Conversation not saved', err)
        return listSessions()
      }
      next = next.slice(0, -1)
    }
  }
}

/** Saves the conversation; a repeated `id` updates its entry and keeps its name. */
export function saveSession(messages: SavedMessage[], id = String(Date.now())): SavedSession[] {
  const sessions = listSessions()
  if (messages.length < 2) return sessions
  const session: SavedSession = {
    id,
    label:
      sessions.find((saved) => saved.id === id)?.label ??
      messages.find((m) => m.role === 'user')?.text.slice(0, 120) ??
      'Session',
    messages: messages.map(({ role, text, ts, agent, sources, artifact }) => ({ role, text, ts, agent, sources, artifact })),
  }
  return store([session, ...sessions.filter((saved) => saved.id !== id)])
}

export function renameSession(id: string, label: string): SavedSession[] {
  return store(listSessions().map((s) => (s.id === id ? { ...s, label: label.trim() || s.label } : s)))
}

export function deleteSession(id: string): SavedSession[] {
  return store(listSessions().filter((s) => s.id !== id))
}

export function listSessions(): SavedSession[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? '[]') as SavedSession[]
  } catch {
    return []
  }
}

export function searchSessions(sessions: SavedSession[], query: string): SavedSession[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  return sessions.filter((s) => {
    const text = [s.label, ...s.messages.map((m) => m.text)].join('\n').toLowerCase()
    return words.every((word) => text.includes(word))
  })
}

export function sessionMarkdown({ id, label, messages }: SavedSession): string {
  const body = messages.map((m) => {
    const sources = m.sources?.map((s) => `- [${s.title}](${s.url})`).join('\n')
    return `**${m.role === 'user' ? 'You' : 'Casper'}:** ${m.text}${sources ? `\n\nSources:\n\n${sources}` : ''}`
  })
  return `# ${label}\n\n${new Date(Number(id)).toLocaleString()}\n\n${body.join('\n\n')}\n`
}

/** Question and reply pairs, as the server remembers a conversation. */
export function conversationTurns(messages: SavedMessage[]): [string, string][] {
  const turns: [string, string][] = []
  let question: string | null = null
  for (const m of messages) {
    if (m.role === 'user') question = m.text
    else if (question !== null) {
      // An error shown in the chat is not something Casper said.
      if (!/^Error( \(|: )/.test(m.text)) turns.push([question, m.text])
      question = null
    }
  }
  return turns
}
