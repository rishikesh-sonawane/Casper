import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { configuredVrmUrl, disposeVrmLayer, initVrmLayer } from '../../avatar/vrmLayer'
import { Ghost } from './Ghost'
import type { GhostState } from './Ghost'

interface AvatarViewportProps {
  isSpeaking: boolean
  isListening: boolean
  isThinking?: boolean
  isOffline?: boolean
  audioLevel?: number
  micLevel?: number
  emotion?: string
  large?: boolean
}

const EMOTION_TINT: Record<string, string> = {
  joy: '#F5B942',
  excited: '#FFA53A',
  calm: '#7AB8FF',
  sympathy: '#C6A6F5',
  neutral: '#E6B566',
}

/**
 * Casper's presence: large on the empty screen, small beside the status line in
 * a conversation. A configured VRM model replaces the ghost and keeps its own
 * full-width stage.
 */
export function AvatarViewport({
  isSpeaking,
  isListening,
  isThinking = false,
  isOffline = false,
  audioLevel = 0,
  micLevel = 0,
  emotion = 'neutral',
  large = false,
}: AvatarViewportProps) {
  const state: GhostState = isOffline
    ? 'offline'
    : isSpeaking
      ? 'speaking'
      : isThinking
        ? 'thinking'
        : isListening
          ? 'listening'
          : 'idle'
  const level = Math.max(0, Math.min(1, isSpeaking ? audioLevel : micLevel))
  const boxRef = useRef<HTMLDivElement>(null)
  const lastRect = useRef<DOMRect | null>(null)
  const vrmRef = useRef<HTMLDivElement>(null)
  const [vrmActive, setVrmActive] = useState(false)

  useEffect(() => {
    if (!vrmRef.current || !configuredVrmUrl()) return
    let active = true
    void initVrmLayer(vrmRef.current).then((ok) => { if (active) setVrmActive(ok) })
    return () => { active = false; disposeVrmLayer() }
  }, [])

  // The first question sends Casper from the middle of the screen to the message box.
  useLayoutEffect(() => {
    const box = boxRef.current
    if (!box) return
    const from = lastRect.current
    const to = box.getBoundingClientRect()
    lastRect.current = to
    if (!from || !to.width || from.width === to.width) return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    box.animate?.(
      [
        {
          transformOrigin: '0 0',
          transform: `translate(${from.x - to.x}px, ${from.y - to.y}px) scale(${from.width / to.width})`,
        },
        { transformOrigin: '0 0', transform: 'none' },
      ],
      { duration: 450, easing: 'cubic-bezier(0.23, 1, 0.32, 1)' },
    )
  }, [large])

  const size = vrmActive ? 'h-[min(320px,38vh)] w-full' : large ? 'h-40 w-32' : 'h-12 w-10'
  return (
    <div ref={boxRef} className={`relative flex shrink-0 items-center justify-center ${size}`}>
      <div ref={vrmRef} className="absolute inset-0" aria-hidden={!vrmActive} />
      <div data-testid="orb-avatar" className={vrmActive ? 'hidden' : 'relative h-full w-full'}>
        <div
          className="absolute inset-0 rounded-full blur-xl transition-opacity duration-300"
          style={{
            opacity: isSpeaking || isListening ? 0.2 + level * 0.5 : 0,
            transform: `scale(${1 + level * 0.35})`,
            backgroundColor: EMOTION_TINT[emotion] ?? EMOTION_TINT.neutral,
          }}
          data-testid="audio-glow"
        />
        <div className={`relative h-full w-full ${large ? 'ghost-shadow' : ''}`}>
          <Ghost state={state} level={level} className="h-full w-full" />
        </div>
      </div>
    </div>
  )
}
