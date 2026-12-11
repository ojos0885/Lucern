import { useEffect, useMemo, useRef, useSyncExternalStore } from 'react'
import { AnswerDraftController, type DraftSnapshot } from '@/lib/answer-draft-controller'
import type { DraftScope } from '@/lib/answer-drafts'
import { activeWorkspaceId } from '@/lib/workspace-scope'
import { recoveryPrincipal, RECOVERY_PRINCIPAL_CHANGED } from '@/lib/recovery-principal'

const idle: DraftSnapshot = { phase: 'idle', payload: null, restored: false, savedAt: 0, localSaved: false }
const noopSubscribe = () => () => {}
const getIdle = () => idle
const noOwner = () => null
const subscribeOwner = (fn: () => void) => {
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, fn)
  return () => window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, fn)
}

export function useAnswerDraft(
  scope: DraftScope, key: string | null,
  onRestore: (payload: Record<string, unknown>) => void,
  workspaceId = activeWorkspaceId(),
) {
  const owner = useSyncExternalStore(subscribeOwner, recoveryPrincipal, noOwner)
  const controller = useMemo(() => key ? new AnswerDraftController(scope, key, workspaceId, owner, () => recoveryPrincipal() === owner) : null,
    [key, owner, scope, workspaceId])
  const state = useSyncExternalStore(controller?.subscribe ?? noopSubscribe,
    controller?.getSnapshot ?? getIdle, getIdle)
  const restoreRef = useRef(onRestore)
  useEffect(() => { restoreRef.current = onRestore }, [onRestore])
  useEffect(() => {
    if (!controller) return
    void controller.start()
    const retry = () => { void controller.retry() }
    const flush = () => { void controller.flush() }
    const beforeUnload = (event: BeforeUnloadEvent) => {
      const snapshot = controller.getSnapshot()
      if (snapshot.payload && !snapshot.localSaved && ['error', 'saving', 'conflict'].includes(snapshot.phase)) {
        event.preventDefault()
        event.returnValue = ''
      }
    }
    window.addEventListener('online', retry)
    window.addEventListener('pagehide', flush)
    window.addEventListener('beforeunload', beforeUnload)
    return () => {
      window.removeEventListener('online', retry)
      window.removeEventListener('pagehide', flush)
      window.removeEventListener('beforeunload', beforeUnload)
      controller.stop()
    }
  }, [controller])
  useEffect(() => {
    if (state.restored && state.payload) restoreRef.current(state.payload)
  }, [state.payload, state.restored])
  return { state, controller }
}
