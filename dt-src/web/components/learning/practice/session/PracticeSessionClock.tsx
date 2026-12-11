'use client'

import { useEffect, useState } from 'react'

export function formatElapsedClock(totalSec: number): string {
  const safe = Math.max(0, Math.floor(totalSec))
  const m = Math.floor(safe / 60)
  const s = safe % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

/** R73 P4-1: Isolated 1Hz leaf clock so exam mode never re-renders the root PracticeSession tree. */
export function ExamElapsedClock({
  active,
  startedAtMs,
}: {
  active: boolean
  startedAtMs: number
}) {
  const [nowMs, setNowMs] = useState(() => Date.now())
  useEffect(() => {
    if (!active || startedAtMs <= 0) {
      return
    }
    const timer = window.setInterval(() => {
      if (typeof document !== 'undefined' && document.hidden) return
      setNowMs(Date.now())
    }, 1000)
    return () => window.clearInterval(timer)
  }, [active, startedAtMs])
  const elapsedSec =
    active && startedAtMs > 0 ? Math.max(0, Math.floor((nowMs - startedAtMs) / 1000)) : 0
  return <>{formatElapsedClock(elapsedSec)}</>
}
