import { useEffect } from 'react'
import { BEFORE_FAMILY_CHANGE } from '@/lib/recovery-principal'

// Join the existing navigation fence before the family cookie or workspace
// can change. A failed draft blocks the switch; a page cursor is best effort.
export function useDeparture(flush?: () => Promise<boolean | void>) {
  useEffect(() => {
    if (!flush) return
    const leave = (event: Event) => {
      const tasks = (event as CustomEvent<Promise<void>[]>).detail
      if (!Array.isArray(tasks)) return
      tasks.push(
        flush().then(ok => {
          if (ok === false) throw new Error('unsaved_study_work')
        })
      )
    }
    window.addEventListener(BEFORE_FAMILY_CHANGE, leave)
    window.addEventListener('deeptutor:before-workspace-switch', leave)
    return () => {
      window.removeEventListener(BEFORE_FAMILY_CHANGE, leave)
      window.removeEventListener('deeptutor:before-workspace-switch', leave)
      void flush()
    }
  }, [flush])
}
