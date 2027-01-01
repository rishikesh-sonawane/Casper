import { useEffect, useRef } from 'react'

export type GhostState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'offline'

interface GhostProps {
  state?: GhostState
  /** 0 to 1: how wide the mouth opens while speaking. */
  level?: number
  className?: string
}

/** Casper himself: the shape from the app icon, lit from the window side, with a face that shows the state. */
export function Ghost({ state = 'idle', level = 0, className = '' }: GhostProps) {
  const gaze = useRef<SVGGElement>(null)
  // The eyes follow the pointer. A ref, not state: a mouse move must not re-render the page.
  useEffect(() => {
    const follow = (e: PointerEvent) => {
      const eyes = gaze.current
      const box = eyes?.ownerSVGElement?.getBoundingClientRect()
      if (!eyes || !box?.width || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
      const x = e.clientX - (box.left + box.width / 2)
      const y = e.clientY - (box.top + box.height * 0.4)
      // Fully turned from 160 px away; nearer than that, only part of the way.
      const reach = 1 / Math.max(160, Math.hypot(x, y))
      eyes.style.transform = `translate(${(x * reach * 2.6).toFixed(2)}px, ${(y * reach * 2.4).toFixed(2)}px)`
    }
    window.addEventListener('pointermove', follow, { passive: true })
    return () => window.removeEventListener('pointermove', follow)
  }, [])
  return (
    <svg viewBox="2 0 36 46" className={`ghost ${className}`} data-state={state} aria-hidden="true">
      <defs>
        <radialGradient id="ghost-body" cx="0.68" cy="0.2" r="0.95">
          <stop offset="0" stopColor="#fffaf0" />
          <stop offset="0.45" stopColor="#efe3cf" />
          <stop offset="0.8" stopColor="#c9b394" />
          <stop offset="1" stopColor="#96795a" />
        </radialGradient>
      </defs>
      <path
        fill="url(#ghost-body)"
        d="M20 2C11 2 4 9 4 18v20.5c0 3.2 3.4 4.4 5.4 2.2 1.5-1.7 3.7-1.7 5.2 0l1.6 1.8c2 2.3 5.6 2.3 7.6 0l1.6-1.8c1.5-1.7 3.7-1.7 5.2 0 2 2.2 5.4 1 5.4-2.2V18C36 9 29 2 20 2z"
      />
      <g ref={gaze} className="ghost-gaze">
        <g className="ghost-eyes" fill="#1b1508">
          <ellipse cx="14.2" cy="18.5" rx="2.3" ry="3.2" />
          <ellipse cx="25.8" cy="18.5" rx="2.3" ry="3.2" />
        </g>
      </g>
      <ellipse className="ghost-mouth" fill="#1b1508" cx="20" cy="26" rx="2.4" ry={0.7 + level * 2.6} />
    </svg>
  )
}
