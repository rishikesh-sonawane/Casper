import { useEffect, useState } from 'react'

export type Light = 'morning' | 'afternoon' | 'evening' | 'night'

export function lightAt(hour: number): Light {
  if (hour >= 5 && hour < 11) return 'morning'
  if (hour >= 11 && hour < 16) return 'afternoon'
  if (hour >= 16 && hour < 20) return 'evening'
  return 'night'
}

/** The light in the room, following this machine's clock. */
export function useLight(): Light {
  const [light, setLight] = useState(() => lightAt(new Date().getHours()))
  useEffect(() => {
    const timer = window.setInterval(() => setLight(lightAt(new Date().getHours())), 60_000)
    return () => window.clearInterval(timer)
  }, [])
  return light
}
