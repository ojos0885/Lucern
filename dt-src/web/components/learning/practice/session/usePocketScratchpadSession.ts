import { useCallback, useEffect, useRef, useState } from 'react'
import { getPocketCompanionStatus, pollPocketScratchpads } from '@/lib/practice-export-api'

export type ScratchpadImage = { name: string; dataUrl: string }
type Receive = (shots: ScratchpadImage[]) => void

export function usePocketScratchpadSession(workspaceId?: string) {
  const [open, setOpen] = useState(false)
  const [listening, setListening] = useState(false)
  const subscriptions = useRef(new Map<string, Receive>())
  const held = useRef(new Map<string, ScratchpadImage[]>())
  const activeTurn = useRef<string | null>(null)
  const register = useCallback((key: string, receive: Receive) => {
    subscriptions.current.set(key, receive)
    activeTurn.current = key
    const previous = held.current.get(key)
    if (previous?.length) {
      held.current.delete(key)
      receive(previous)
    }
    return () => {
      subscriptions.current.delete(key)
      if (activeTurn.current === key) activeTurn.current = null
    }
  }, [])
  useEffect(() => {
    let active = true
    setOpen(false)
    setListening(false)
    void getPocketCompanionStatus(workspaceId, { includeQr: false })
      .then(status => { if (active) setListening(status.running) })
      .catch(() => {})
    return () => { active = false }
  }, [workspaceId])
  useEffect(() => {
    if (!listening || open) return
    let busy = false
    const timer = window.setInterval(async () => {
      const turn = activeTurn.current
      if (busy || document.hidden || !turn) return
      busy = true
      try {
        const response = await pollPocketScratchpads(workspaceId)
        if (!response.items.length) return
        const shots = response.items.map(shot => ({ name: shot.filename, dataUrl: shot.data_url }))
        const receive = subscriptions.current.get(turn)
        if (receive) receive(shots)
        else held.current.set(turn, [...(held.current.get(turn) ?? []), ...shots].slice(-6))
      } catch { /* Retry the phone on the next poll. */ }
      finally { busy = false }
    }, 2000)
    return () => window.clearInterval(timer)
  }, [listening, open, workspaceId])
  return { open, setOpen, setListening, register }
}
