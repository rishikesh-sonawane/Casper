import { useEffect, useState } from 'react'
import { useAssistant } from './hooks/useAssistant'
import { Sidebar } from './components/assistant/Sidebar'
import { AvatarViewport } from './components/assistant/AvatarViewport'
import { ChatStream } from './components/assistant/ChatStream'
import { ControlsDock } from './components/assistant/ControlsDock'
import { DebugToggles } from './components/assistant/DebugToggles'
import { StatusBanner } from './components/assistant/StatusBanner'
import { NavPanel } from './components/assistant/NavPanel'
import type { Health } from './components/assistant/NavPanel'
import { Briefing } from './components/assistant/Briefing'
import { Attachment } from './components/assistant/Attachment'
import { Reminders } from './components/assistant/Reminders'
import { deleteSession, listSessions, renameSession, saveSession } from './history/sessions'
import { useLight } from './light'
import type { SavedSession } from './history/sessions'
import type { CodingArtifact } from './hooks/useAssistant'

function App() {
  const [activeNav, setActiveNav] = useState('chat')
  const [voices, setVoices] = useState<string[]>([])
  const [artifacts, setArtifacts] = useState<CodingArtifact[]>([])
  const [health, setHealth] = useState<Health | null>()
  const [sessions, setSessions] = useState(listSessions)
  const [sessionId, setSessionId] = useState(() => String(Date.now()))
  const {
    isListening, isAlwaysOn, isSpeaking, isThinking, connectionState, partialTranscript,
    audioLevel, micLevel, lastError, emotion, chatMessages,
    sendMessage, openChat, resend, reminders, dismissReminder, progress, attachment, attach, toggleListening, toggleAlwaysOn, interrupt, forceSpeak, forceListen, forceAlwaysOn,
  } = useAssistant()

  useEffect(() => {
    if (chatMessages.some((m) => m.role === 'user') && chatMessages.at(-1)?.role === 'assistant') {
      setSessions(saveSession(chatMessages, sessionId))
    }
  }, [chatMessages, sessionId])

  useEffect(() => {
    if (activeNav === 'chat' || activeNav === 'memory' || activeNav === 'reminders') return
    let active = true
    const load = <T,>(url: string, use: (data: T) => void, failed?: () => void) =>
      fetch(url)
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(url))))
        .then((data: T) => { if (active) use(data) })
        .catch(() => { if (active) failed?.() })
    if (activeNav === 'history') {
      void load<{ artifacts?: CodingArtifact[] }>('/artifacts/history', (d) => setArtifacts(d.artifacts ?? []))
    } else {
      void load<Health>('/health', setHealth, () => setHealth(null))
      void load<{ voices?: string[] }>('/voices', (d) => setVoices(d.voices ?? []))
    }
    return () => { active = false }
  }, [activeNav])

  const lastQuestion = chatMessages.filter((m) => m.role === 'user').at(-1)
  const lastQuestionId = lastQuestion?.id
  const isHearing = Boolean(partialTranscript)
  // A question asked from another page, by voice or keyboard, is answered in the chat.
  useEffect(() => {
    if (isHearing || lastQuestionId !== undefined) setActiveNav('chat')
  }, [isHearing, lastQuestionId])

  const newChat = () => {
    openChat()
    setSessionId(String(Date.now()))
  }
  const history = {
    sessions,
    currentId: sessionId,
    onOpen: (session: SavedSession) => {
      if (session.id !== sessionId) {
        openChat(session.messages)
        setSessionId(session.id)
      }
      setActiveNav('chat')
    },
    onRename: (id: string, label: string) => setSessions(renameSession(id, label)),
    onDelete: (id: string) => {
      setSessions(deleteSession(id))
      if (id === sessionId) newChat()
    },
  }

  const inConversation =
    chatMessages.length > 1 || lastQuestion !== undefined || isHearing
  const light = useLight()
  const [dragging, setDragging] = useState(false)
  const isWelcome = activeNav === 'chat' && !inConversation

  return (
    <div className="relative isolate flex h-dvh w-full flex-col overflow-hidden md:flex-row">
      <div className="room -z-10" data-dim={!isWelcome} data-light={light} aria-hidden="true" />
      <Sidebar active={activeNav} onNavigate={setActiveNav} onNewChat={() => { newChat(); setActiveNav('chat') }} connectionState={connectionState} />

      <main
        className="relative flex min-h-0 min-w-0 flex-1 flex-col"
        onDragOver={(e) => {
          if (!e.dataTransfer.types.includes('Files')) return
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false) }}
        onDrop={(e) => {
          setDragging(false)
          const file = e.dataTransfer.files[0]
          if (!file) return
          e.preventDefault()
          setActiveNav('chat')
          void attach(file)
        }}
      >
        {dragging && (
          <div className="fade smoked pointer-events-none absolute inset-3 z-20 flex items-center justify-center rounded-3xl border border-dashed border-accent text-[18px]">
            Drop to attach
          </div>
        )}
        {import.meta.env.DEV && (
          <DebugToggles forceSpeak={forceSpeak} forceListen={forceListen} forceAlwaysOn={forceAlwaysOn} />
        )}

        {activeNav !== 'chat' ? (
          <NavPanel page={activeNav} voices={voices} health={health} history={history} artifacts={artifacts} reminders={reminders} onDismiss={dismissReminder} />
        ) : inConversation ? (
          <ChatStream messages={chatMessages} partial={partialTranscript} onResend={resend} />
        ) : (
          <div className="flex-1" />
        )}

        <div className="mx-auto w-full max-w-3xl shrink-0 px-3 pb-3 md:px-6 md:pb-6">
          <div className={isWelcome ? 'mb-10 flex flex-col items-center text-center' : 'mb-2 flex flex-wrap items-center gap-3 px-3'}>
            <AvatarViewport
              large={isWelcome}
              isSpeaking={isSpeaking}
              isListening={isListening}
              isThinking={isThinking}
              isOffline={connectionState === 'offline'}
              audioLevel={audioLevel}
              micLevel={micLevel}
              emotion={emotion}
            />
            {isWelcome && (
              <h1 className="mt-8 max-w-[22ch] text-balance font-display text-[34px] leading-[1.15] md:text-[44px]">
                {chatMessages[0]?.text ?? "Hi, I'm Casper."}
              </h1>
            )}
            <div className={isWelcome ? 'mt-4' : 'min-w-0 flex-1 basis-48'}>
              <StatusBanner
                connectionState={connectionState}
                isThinking={isThinking}
                progress={progress}
                isSpeaking={isSpeaking}
                isListening={isListening}
                isAlwaysOn={isAlwaysOn}
                micLevel={micLevel}
                error={lastError}
                idleText={isWelcome ? 'Type below, or press the microphone and talk' : undefined}
                onRetry={lastError && lastQuestion ? () => sendMessage(lastQuestion.text) : undefined}
              />
            </div>
            {isWelcome && <Briefing />}
          </div>
          {activeNav !== 'reminders' && <Reminders items={reminders} onDismiss={dismissReminder} />}
          {attachment && <Attachment file={attachment} onRemove={() => void attach()} />}
          <ControlsDock
            onAttach={(file) => { setActiveNav('chat'); void attach(file) }}
            isListening={isListening}
            isAlwaysOn={isAlwaysOn}
            isReplying={isThinking || isSpeaking}
            onSend={sendMessage}
            onToggleListening={toggleListening}
            onToggleAlwaysOn={toggleAlwaysOn}
            onCancel={interrupt}
          />
        </div>

        {isWelcome && <div className="flex-1" />}
      </main>
    </div>
  )
}

export default App
