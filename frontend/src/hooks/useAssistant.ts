import { useCallback, useEffect, useRef, useState } from 'react'
import type { AttachedFile } from '../components/assistant/Attachment'
import { createBargeInDetector } from '../audio/bargein'

// Casper's volume while it finds out whether the user said something.
const DUCKED_VOLUME = 0.25
const VERDICT_TIMEOUT_MS = 2000

function toBase64(chunks: ArrayBuffer[]): string {
  let binary = ''
  for (const chunk of chunks) for (const byte of new Uint8Array(chunk)) binary += String.fromCharCode(byte)
  return btoa(binary)
}
import { playEarcon } from '../audio/earcons'
import { feedVrmAudio } from '../avatar/vrmLayer'
import { conversationTurns } from '../history/sessions'
import type { SavedMessage } from '../history/sessions'

export interface CodingArtifact {
  name: string
  url: string
  task: string
  created_at: string
  success: boolean
  output_preview: string
}

export interface ResearchSource {
  title: string
  url: string
  confidence: number
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  text: string
  ts?: string
  agent?: string
  sources?: ResearchSource[]
  artifact?: CodingArtifact
}

export interface Reminder {
  id: number
  kind: 'timer' | 'alarm' | 'reminder'
  label: string
  /** Seconds since the epoch. */
  due_at: number
  state: 'pending' | 'ringing'
  /** What to say, once it is ringing. */
  say?: string
}

export type ConnectionState = 'connecting' | 'online' | 'offline'

interface ServerFrame {
  type: string
  text?: string
  is_filler?: boolean
  state?: string
  pcm?: string
  sample_rate?: number
  is_final?: boolean
  replaces_previous?: boolean
  emotion?: string
  interrupt?: boolean
  follow_up_s?: number
  code?: string
  agent?: string
  sources?: ResearchSource[]
  artifact?: CodingArtifact
  items?: Reminder[]
  name?: string
  pages?: number
  whole?: boolean
  error?: string
}

let messageId = 0
const MAX_FILE_BYTES = 8_000_000

function micErrorMessage(err: unknown): string {
  if (!window.isSecureContext) {
    return 'The microphone only works on a secure page. Open Casper at http://localhost:8000 or over https.'
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    return 'This browser does not expose microphone access here. Try Chrome or Safari on localhost.'
  }
  const name = err instanceof DOMException ? err.name : ''
  switch (name) {
    case 'NotAllowedError':
    case 'SecurityError':
      return 'Microphone permission denied. Allow mic access from the address-bar site icon (and macOS Settings → Privacy & Security → Microphone), then retry.'
    case 'NotFoundError':
      return 'No microphone was found. Connect one and retry.'
    case 'NotReadableError':
      return 'The microphone is busy in another app. Close that app and retry.'
    case 'OverconstrainedError':
      return 'The selected microphone does not support the requested audio format.'
    default:
      return `The microphone is unavailable${name ? ` (${name})` : ''}. Check the browser's permissions.`
  }
}

/**
 * useAssistant — state for the assistant UI, backed by the real /ws stream.
 *
 * Typed messages go to the backend over WebSocket; reply sentences
 * (``agent_text``) appear as they stream and ``agent_audio`` PCM chunks are
 * scheduled through the Web Audio API. No canned replies on the text path.
 * Mic capture is still simulated (B4 will replace it with a real uplink).
 */
export function useAssistant() {
  const [isListening, setIsListening] = useState(false)
  const [isAlwaysOn, setIsAlwaysOn] = useState(false)
  const [isSpeaking, setIsSpeaking] = useState(false)
  const [connectionState, setConnectionState] = useState<ConnectionState>('connecting')
  const [partialTranscript, setPartialTranscript] = useState('')
  const [audioLevel, setAudioLevel] = useState(0)
  const [emotion, setEmotion] = useState('neutral')
  const [isThinking, setIsThinking] = useState(false)
  /** What a long reply is doing right now. */
  const [progress, setProgress] = useState('')
  const [attachment, setAttachment] = useState<AttachedFile>()
  const [lastError, setLastError] = useState('')
  const [micLevel, setMicLevel] = useState(0)
  const [greetingText, setGreetingText] = useState('')
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([])
  const messagesRef = useRef(chatMessages)
  const [reminders, setReminders] = useState<Reminder[]>([])
  const announcedRef = useRef(new Set<number>())
  const wsRef = useRef<WebSocket | null>(null)
  const timerRef = useRef<number | null>(null)
  const audioCtxRef = useRef<AudioContext | null>(null)
  const micStreamRef = useRef<MediaStream | null>(null)
  const nextPlayTimeRef = useRef(0)
  const detectBargeInRef = useRef(createBargeInDetector())
  const sourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set())
  const volumeRef = useRef<GainNode | null>(null)
  const verdictTimerRef = useRef<number | null>(null)
  // The server has sent the whole reply; its audio may still be playing.
  const replySentRef = useRef(true)
  // Set by an interrupt until the server's `idle`: frames of the old reply.
  const discardReplyRef = useRef(false)
  const preRollRef = useRef<ArrayBuffer[]>([])
  const micModeRef = useRef<'wake' | 'talk'>('talk')
  const followUpRef = useRef(0)
  const [leaving, setLeaving] = useState(false)
  const micNodesRef = useRef<{
    stream: MediaStream
    source: MediaStreamAudioSourceNode
    worklet: AudioWorkletNode
    sink: GainNode
  } | null>(null)
  const micGenerationRef = useRef(0)
  const stopMicRef = useRef(() => {})
  const stopLevelMeterRef = useRef(() => {})
  const analyserRef = useRef<AnalyserNode | null>(null)
  const levelRafRef = useRef<number | null>(null)
  const assistantTurnRef = useRef<number | null>(null)
  const greetingSpokenRef = useRef(false)

  useEffect(() => {
    messagesRef.current = chatMessages
  }, [chatMessages])

  useEffect(() => {
    let active = true
    fetch('/health')
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error('health failed'))))
      .then((data: { greeting?: string }) => {
        if (!active || !data.greeting) return
        setGreetingText(data.greeting)
        setChatMessages((prev) =>
          prev.length === 0 || prev[0].role !== 'assistant'
            ? [{ id: messageId++, role: 'assistant', text: String(data.greeting) }, ...prev]
            : prev.map((message, index) =>
                index === 0 ? { ...message, text: String(data.greeting) } : message,
              ),
        )
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const setVolume = useCallback((value: number) => {
    if (volumeRef.current) volumeRef.current.gain.value = value
  }, [])

  const endBargeCheck = useCallback(() => {
    if (verdictTimerRef.current !== null) window.clearTimeout(verdictTimerRef.current)
    verdictTimerRef.current = null
    detectBargeInRef.current.reset()
    setVolume(1)
  }, [setVolume])

  const interruptPlayback = useCallback(() => {
    endBargeCheck()
    for (const source of sourcesRef.current) {
      try { source.stop() } catch { /* already stopped */ }
    }
    sourcesRef.current.clear()
    nextPlayTimeRef.current = 0
    setIsSpeaking(false)
    setProgress('')
    const socket = wsRef.current
    if (socket?.readyState === WebSocket.OPEN) {
      discardReplyRef.current = true
      socket.send(JSON.stringify({ type: 'interrupt' }))
    }
  }, [endBargeCheck])

  const ensureAudioContext = useCallback((): AudioContext => {
    if (!audioCtxRef.current) audioCtxRef.current = new AudioContext()
    return audioCtxRef.current
  }, [])

  const pushMessage = useCallback((
    role: 'user' | 'assistant',
    text: string,
    agent?: string,
    sources?: ResearchSource[],
    artifact?: CodingArtifact,
  ): number => {
    const id = messageId++
    setChatMessages((prev) => [...prev, {
      id,
      role,
      text,
      ts: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      agent,
      sources,
      artifact,
    }])
    return id
  }, [])

  const appendMessage = useCallback((id: number, text: string) => {
    setChatMessages((prev) =>
      prev.map((message) => {
        if (message.id !== id) return message
        const needsSpace =
          !/[\s`]$/.test(message.text) && !/^\s/.test(text) && !text.startsWith('```')
        return { ...message, text: message.text + (needsSpace ? ' ' : '') + text }
      }),
    )
  }, [])

  const playPcm = useCallback((base64Pcm: string, sampleRate: number) => {
    try {
      const Ctor = window.AudioContext
      if (!Ctor) return
      const ctx = audioCtxRef.current ?? new Ctor()
      audioCtxRef.current = ctx
      const binary = atob(base64Pcm)
      const bytes = new Uint8Array(binary.length)
      for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
      const pcm = new Int16Array(bytes.buffer)
      const buffer = ctx.createBuffer(1, pcm.length, sampleRate)
      const channel = buffer.getChannelData(0)
      for (let i = 0; i < pcm.length; i++) channel[i] = pcm[i] / 32768
      const analyser = analyserRef.current ?? ctx.createAnalyser()
      analyser.fftSize = 512
      analyserRef.current = analyser
      feedVrmAudio(ctx, buffer)
      const source = ctx.createBufferSource()
      source.buffer = buffer
      if (!volumeRef.current) {
        volumeRef.current = ctx.createGain()
        volumeRef.current.connect(ctx.destination)
      }
      source.connect(analyser).connect(volumeRef.current)
      sourcesRef.current.add(source)
      source.onended = () => {
        sourcesRef.current.delete(source)
        if (replySentRef.current && sourcesRef.current.size === 0) {
          setIsSpeaking(false)
          stopLevelMeterRef.current()
        }
      }
      const when = Math.max(ctx.currentTime, nextPlayTimeRef.current)
      source.start(when)
      nextPlayTimeRef.current = when + buffer.duration
    } catch (err) {
      console.error('Audio playback failed', err)
    }
  }, [])

  /** Play one short line outside a reply, such as the greeting. */
  const speakLine = useCallback(async (text: string) => {
    try {
      const ctx = ensureAudioContext()
      if (ctx.state === 'suspended') await ctx.resume()
      const response = await fetch('/tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      })
      if (!response.ok) return
      const data = await response.json() as { pcm?: string; sample_rate?: number }
      if (data.pcm && data.sample_rate) playPcm(data.pcm, data.sample_rate)
    } catch {
      // Best-effort: the words are on screen either way.
    }
  }, [ensureAudioContext, playPcm])

  // Say what is ringing once, and not over a reply or the user.
  useEffect(() => {
    if (isThinking || isSpeaking || partialTranscript) return
    const next = reminders.find((r) => r.say && !announcedRef.current.has(r.id))
    if (!next?.say) return
    announcedRef.current.add(next.id)
    playEarcon('wake')
    void speakLine(next.say)
  }, [reminders, isThinking, isSpeaking, partialTranscript, speakLine])

  const dismissReminder = useCallback((id: number) => {
    const socket = wsRef.current
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'reminder_dismiss', id }))
  }, [])

  const speakGreeting = useCallback(async () => {
    if (greetingSpokenRef.current || !greetingText) return
    greetingSpokenRef.current = true
    await speakLine(greetingText)
  }, [greetingText, speakLine])

  const stopLevelMeter = useCallback(() => {
    if (levelRafRef.current !== null) cancelAnimationFrame(levelRafRef.current)
    levelRafRef.current = null
    setAudioLevel(0)
  }, [])

  useEffect(() => {
    stopLevelMeterRef.current = stopLevelMeter
  }, [stopLevelMeter])

  const startLevelMeter = useCallback(() => {
    const analyser = analyserRef.current
    if (!analyser || levelRafRef.current !== null) return
    const data = new Uint8Array(analyser.fftSize)
    const tick = () => {
      analyser.getByteTimeDomainData(data)
      let sum = 0
      for (const sample of data) {
        const centered = (sample - 128) / 128
        sum += centered * centered
      }
      setAudioLevel(Math.sqrt(sum / data.length))
      levelRafRef.current = requestAnimationFrame(tick)
    }
    levelRafRef.current = requestAnimationFrame(tick)
  }, [])

  useEffect(() => {
    let disposed = false
    let retry: number | null = null

    const handleFrame = (raw: string) => {
      let frame: ServerFrame
      try {
        frame = JSON.parse(raw) as ServerFrame
      } catch {
        return
      }
      if (discardReplyRef.current) {
        if (frame.type === 'status' && frame.state === 'idle') discardReplyRef.current = false
        else if (frame.type === 'status' || frame.type === 'agent_audio') return
        else if (frame.type === 'agent_text' && frame.is_final === undefined) return
      }
      switch (frame.type) {
        case 'document':
          setAttachment({ name: frame.name ?? 'file', pages: frame.pages, whole: frame.whole, error: frame.error })
          break
        case 'progress':
          setProgress(frame.text ?? '')
          break
        case 'reminders':
          setReminders(frame.items ?? [])
          break
        case 'status':
          if (frame.state !== 'speaking') setProgress('')
          if (frame.state === 'processing') {
            setIsThinking(true)
            setLastError('')
            assistantTurnRef.current = null
          }
          if (frame.state === 'speaking') {
            setIsThinking(false)
            setIsSpeaking(true)
            replySentRef.current = false
            if (frame.emotion) setEmotion(frame.emotion)
            playEarcon('wake')
            startLevelMeter()
          } else if (frame.state === 'idle' || frame.state === 'processing') {
            if (frame.state === 'idle') setIsThinking(false)
            replySentRef.current = true
            if (sourcesRef.current.size === 0) {
              setIsSpeaking(false)
              stopLevelMeter()
            }
            if (frame.state === 'idle') {
              setPartialTranscript('')
              assistantTurnRef.current = null
            }
          }
          break
        case 'agent_text':
          if (frame.is_final === false) {
            setPartialTranscript(frame.text ?? '')
          } else if (frame.text && !frame.is_filler) {
            // The filler ("One moment.") is only heard; it is not part of the reply.
            setPartialTranscript('')
            if (frame.is_final === true) {
              // Voice input: the final transcript is the user's turn.
              if (frame.replaces_previous) {
                // The user paused mid-question: drop the half and its unheard reply.
                setChatMessages((prev) => {
                  const last = prev.map((message) => message.role).lastIndexOf('user')
                  return last < 0 ? prev : prev.slice(0, last)
                })
              }
              pushMessage('user', frame.text)
              assistantTurnRef.current = null
            } else if (assistantTurnRef.current === null) {
              setProgress('')
              // First sentence of a new reply: open one bubble for the reply.
              assistantTurnRef.current = pushMessage('assistant', frame.text, frame.agent, frame.sources, frame.artifact)
            } else {
              appendMessage(assistantTurnRef.current, frame.text)
            }
          }
          break
        case 'wake':
          playEarcon('wake')
          // B1: wake phrase heard by the daemon — switch this mic to talk mode.
          micModeRef.current = 'talk'
          followUpRef.current = frame.follow_up_s ?? 0
          setLeaving(false)
          setIsListening(true)
          break
        case 'farewell':
          setLeaving(true)
          break
        case 'barge_verdict':
          if (verdictTimerRef.current === null) break
          if (frame.interrupt) interruptPlayback()
          else {
            preRollRef.current = []
            endBargeCheck()
          }
          break
        case 'agent_audio':
          if (frame.pcm && frame.sample_rate) playPcm(frame.pcm, frame.sample_rate)
          break
        case 'error':
          setIsThinking(false)
          setLastError(frame.text ?? 'unknown error')
          if (frame.code === 'WAKE_MODEL_MISSING_005') {
            setIsAlwaysOn(false)
            micModeRef.current = 'talk'
            stopMicRef.current()
          }
          playEarcon('error')
          pushMessage('assistant', `Error${frame.code ? ` (${frame.code})` : ''}: ${frame.text ?? 'unknown error'}`)
          setIsSpeaking(false)
          assistantTurnRef.current = null
          break
      }
    }

    const connect = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const socket = new WebSocket(`${proto}://${location.host}/ws`)
      wsRef.current = socket
      setConnectionState('connecting')
      socket.onopen = () => {
        setConnectionState('online')
        // A new connection starts blank: remind the server what was said.
        const turns = conversationTurns(messagesRef.current)
        if (turns.length > 0) socket.send(JSON.stringify({ type: 'conversation', turns }))
      }
      socket.onclose = () => {
        if (disposed) return
        setConnectionState('offline')
        setProgress('')
        // The server forgets an attached file with the connection.
        setAttachment(undefined)
        setIsThinking(false)
        discardReplyRef.current = false
        replySentRef.current = true
        retry = window.setTimeout(connect, 2000)
      }
      socket.onerror = () => socket.close()
      socket.onmessage = (event) => handleFrame(String(event.data))
    }
    connect()

    return () => {
      disposed = true
      if (retry !== null) window.clearTimeout(retry)
      wsRef.current?.close()
      void audioCtxRef.current?.close()
      if (levelRafRef.current !== null) cancelAnimationFrame(levelRafRef.current)
    }
  }, [appendMessage, playPcm, pushMessage, startLevelMeter, stopLevelMeter])

  const sendMessage = useCallback(
    (text: string) => {
      const trimmed = text.trim()
      if (!trimmed) return
      pushMessage('user', trimmed)
      assistantTurnRef.current = null
      playEarcon('send')
      const socket = wsRef.current
      if (!socket || socket.readyState !== WebSocket.OPEN) {
        pushMessage('assistant', 'Casper is offline, so your message was not sent.')
        return
      }
      // User gesture: unlock audio before the reply's first audio frame.
      if (audioCtxRef.current?.state === 'suspended') void audioCtxRef.current.resume()
      socket.send(JSON.stringify({ type: 'user_text', text: trimmed, speak: false }))
    },
    [pushMessage],
  )

  /** Leave this conversation for a new one, or for a saved one. */
  const openChat = useCallback((messages?: SavedMessage[], resending = false) => {
    interruptPlayback()
    setIsThinking(false)
    setProgress('')
    if (!resending) setAttachment(undefined)
    setLastError('')
    setPartialTranscript('')
    assistantTurnRef.current = null
    setChatMessages(
      // Asking again keeps the ids, so the messages that stay do not move in a second time.
      messages?.map((message) => ({ ...message, id: resending ? (message as ChatMessage).id : messageId++ })) ??
        (greetingText ? [{ id: messageId++, role: 'assistant', text: greetingText }] : []),
    )
    const socket = wsRef.current
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: 'conversation', turns: conversationTurns(messages ?? []), keep_document: resending }))
    }
  }, [greetingText, interruptPlayback])

  /** Ask again from one of the user's messages, dropping everything after it. */
  const resend = useCallback(
    (id: number, text: string) => {
      const index = messagesRef.current.findIndex((message) => message.id === id)
      if (index < 0 || wsRef.current?.readyState !== WebSocket.OPEN) return
      openChat(messagesRef.current.slice(0, index), true)
      sendMessage(text)
    },
    [openChat, sendMessage],
  )

  /** Give Casper a file to answer questions about, or take it back. */
  const attach = useCallback(async (file?: File) => {
    const socket = wsRef.current
    if (socket?.readyState !== WebSocket.OPEN) return
    if (!file) {
      setAttachment(undefined)
      socket.send(JSON.stringify({ type: 'document' }))
      return
    }
    if (file.size > MAX_FILE_BYTES) {
      setAttachment({ name: file.name, error: 'That file is too big. The limit is 8 MB.' })
      return
    }
    setAttachment({ name: file.name, reading: true })
    const data = await new Promise<string>((resolve) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
      reader.onerror = () => resolve('')
      reader.readAsDataURL(file)
    })
    if (!data) setAttachment({ name: file.name, error: 'That file could not be read, or it is empty.' })
    else socket.send(JSON.stringify({ type: 'document', name: file.name, data }))
  }, [])

  // Real mic uplink: AudioWorklet captures PCM and streams user_audio chunks.
  // Accumulate ~100ms of 16kHz audio before posting: the render quantum is
  // only 128 samples (~375 posts/sec if forwarded directly), which floods
  // the socket and makes STT inference per-chunk extremely slow.
  const WORKLET_SOURCE = `
class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.buffer = new Int16Array(1600) // 100ms @ 16kHz
    this.filled = 0
  }
  process(inputs) {
    const input = inputs[0]
    if (input && input[0]) {
      const src = input[0]
      const step = Math.max(1, Math.round(sampleRate / 16000))
      for (let i = 0; i < src.length && this.filled < this.buffer.length; i += step) {
        this.buffer[this.filled++] = Math.max(-32768, Math.min(32767, Math.round(src[i] * 32767)))
      }
      if (this.filled === this.buffer.length) {
        const out = this.buffer
        this.port.postMessage(out.buffer, [out.buffer])
        this.buffer = new Int16Array(1600)
        this.filled = 0
      }
    }
    return true
  }
}
registerProcessor('pcm-processor', PCMProcessor)
`

  const teardownMic = useCallback(() => {
    const nodes = micNodesRef.current
    if (!nodes) return
    nodes.worklet.port.onmessage = null
    nodes.worklet.disconnect()
    nodes.source.disconnect()
    nodes.sink.disconnect()
    nodes.stream.getTracks().forEach((track) => track.stop())
    micNodesRef.current = null
  }, [])

  const startMic = useCallback(async () => {
    try {
      if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
        const detail = micErrorMessage(null)
        setLastError(detail)
        pushMessage('assistant', detail)
        setIsListening(false)
        return
      }
      const ctx = ensureAudioContext()
      if (ctx.state === 'suspended') await ctx.resume()
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: false,
          channelCount: 1,
        },
        video: false,
      })
      const generation = ++micGenerationRef.current
      if (generation !== micGenerationRef.current) {
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      teardownMic()
      micStreamRef.current = stream
      const url = URL.createObjectURL(new Blob([WORKLET_SOURCE], { type: 'text/javascript' }))
      await ctx.audioWorklet.addModule(url)
      URL.revokeObjectURL(url)
      const source = ctx.createMediaStreamSource(stream)
      const worklet = new AudioWorkletNode(ctx, 'pcm-processor')
      const sink = ctx.createGain()
      sink.gain.value = 0 // process, never play back (no feedback loop)
      source.connect(worklet).connect(sink).connect(ctx.destination)
      if (generation !== micGenerationRef.current) {
        worklet.disconnect(); source.disconnect(); sink.disconnect()
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      micNodesRef.current = { stream, source, worklet, sink }
      worklet.port.onmessage = (event) => {
        const socket = wsRef.current
        if (!socket || socket.readyState !== WebSocket.OPEN) return
        const pcm = new Int16Array(event.data)
        let energy = 0
        for (const sample of pcm) energy += Math.abs(sample)
        const rms = energy / Math.max(1, pcm.length)
        setMicLevel(Math.min(1, rms / 3000))
        const bargeIn = detectBargeInRef.current(rms, sourcesRef.current.size > 0)
        if (bargeIn === 'duck') setVolume(DUCKED_VOLUME)
        // Hold the mic back while Casper speaks, or its own echo becomes the
        // next turn. The last 800ms are kept so a barge-in's opening words are
        // sent right after the interrupt.
        preRollRef.current.push(event.data)
        // A short sound is kept whole until the server says whether it was words.
        if (bargeIn === 'check' || bargeIn === 'check-long') {
          const long = bargeIn === 'check-long'
          socket.send(JSON.stringify({ type: 'barge_check', pcm: toBase64(preRollRef.current), long }))
          verdictTimerRef.current = window.setTimeout(interruptPlayback, VERDICT_TIMEOUT_MS)
        }
        if (detectBargeInRef.current.holding()) return
        if (sourcesRef.current.size > 0) {
          preRollRef.current = preRollRef.current.slice(-8)
          return
        }
        for (const chunk of preRollRef.current) {
          socket.send(
            JSON.stringify({
              type: 'user_audio',
              pcm: toBase64([chunk]),
              sample_rate: 16000,
              final: false,
              mode: micModeRef.current === 'wake' ? 'wake' : undefined,
            }),
          )
        }
        preRollRef.current = []
      }
    } catch (err) {
      console.error('Microphone setup failed', err)
      const detail = micErrorMessage(err)
      setLastError(detail)
      pushMessage('assistant', detail)
      setIsListening(false)
    }
  }, [ensureAudioContext, pushMessage, interruptPlayback, teardownMic])

  const stopMic = useCallback(() => {
    micGenerationRef.current += 1 // invalidate any in-flight getUserMedia
    setMicLevel(0)
    preRollRef.current = []
    teardownMic()
    micStreamRef.current = null
    const socket = wsRef.current
    if (socket?.readyState === WebSocket.OPEN) {
      // Ask the server to finalize the turn immediately (B2 endpointing).
      socket.send(JSON.stringify({ type: 'user_audio', pcm: '', sample_rate: 16000, final: true }))
    }
  }, [])

  useEffect(() => {
    stopMicRef.current = stopMic
  }, [stopMic])

  // Keeps the mic open but only listens for the wake phrase again.
  const waitForWake = useCallback(() => {
    micModeRef.current = 'wake'
    preRollRef.current = []
    setPartialTranscript('')
    setIsListening(false)
    setLeaving(false)
    const socket = wsRef.current
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: 'always_on', enabled: true }))
    }
  }, [])

  // After a wake, a follow-up needs no wake phrase until it has been quiet a while.
  useEffect(() => {
    if (!isAlwaysOn || !isListening || isThinking || isSpeaking) return
    if (!leaving && !followUpRef.current) return
    const timer = window.setTimeout(waitForWake, leaving ? 0 : followUpRef.current * 1000)
    return () => window.clearTimeout(timer)
  }, [isAlwaysOn, isListening, isThinking, isSpeaking, partialTranscript, leaving, waitForWake])

  // Mic + always-on toggles; always-on remains simulated pending B1.
  const toggleListening = useCallback(() => {
    setIsListening((prev) => {
      const next = !prev
      if (next) {
        void speakGreeting()
        micModeRef.current = 'talk'
        void startMic()
      } else if (isAlwaysOn) {
        // Finish what was said, then go back to the wake phrase.
        const socket = wsRef.current
        if (socket?.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ type: 'user_audio', pcm: '', sample_rate: 16000, final: true }))
        }
        waitForWake()
      } else stopMic()
      return next
    })
  }, [isAlwaysOn, speakGreeting, startMic, stopMic, waitForWake])

  // Always-on: stream mic audio to the daemon's wake-word detector (B1).
  // Built-in openWakeWord models are placeholders until a custom
  // "hey casper" model is trained (E4); the switch is config-only.
  const toggleAlwaysOn = useCallback(() => {
    setIsAlwaysOn((prev) => {
      const next = !prev
      const socket = wsRef.current
      if (socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: 'always_on', enabled: next }))
      }
      if (next) {
        void speakGreeting()
        micModeRef.current = 'wake'
        void startMic()
      } else {
        micModeRef.current = 'talk'
        setIsListening(false)
        stopMic()
      }
      return next
    })
  }, [speakGreeting, startMic, stopMic])

  useEffect(() => {
    return () => {
      if (timerRef.current) window.clearTimeout(timerRef.current)
      teardownMic()
    }
  }, [teardownMic])

  return {
    isListening,
    isAlwaysOn,
    isSpeaking,
    connectionState,
    partialTranscript,
    audioLevel,
    micLevel,
    isThinking,
    progress,
    attachment,
    attach,
    lastError,
    emotion,
    chatMessages,
    sendMessage,
    openChat,
    resend,
    reminders,
    dismissReminder,
    toggleListening,
    toggleAlwaysOn,
    pushMessage,
    // Exposed force-toggles for testing avatar/state animations.
    interrupt: interruptPlayback,
    forceSpeak: (on: boolean) => setIsSpeaking(on),
    forceListen: (on: boolean) => setIsListening(on),
    forceAlwaysOn: (on: boolean) => setIsAlwaysOn(on),
  }
}

export type UseAssistant = ReturnType<typeof useAssistant>
