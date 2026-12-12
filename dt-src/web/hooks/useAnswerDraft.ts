import { useEffect, useLayoutEffect, useMemo, useRef, useSyncExternalStore } from 'react'
import { AnswerDraftController, type DraftSnapshot } from '@/lib/answer-draft-controller'
import type { DraftScope } from '@/lib/answer-drafts'
import { activeWorkspaceId } from '@/lib/workspace-scope'
import { recoveryPrincipal, recoveryPrincipalVersion, subscribeRecoveryPrincipal } from '@/lib/recovery-principal'

const idle: DraftSnapshot = { phase: 'idle', payload: null, restored: false, savedAt: 0, localSaved: false }
const noopSubscribe = () => () => {}
const getIdle = () => idle
const serverVersion = () => 0

export function useAnswerDraft(
  scope: DraftScope, key: string | null,
  onRestore: (payload: Record<string, unknown>) => void,
  workspaceId = activeWorkspaceId(),
) {
  const generation = useSyncExternalStore(subscribeRecoveryPrincipal, recoveryPrincipalVersion, serverVersion)
  const owner = recoveryPrincipal()
  const controller = useMemo(() => key && owner
    ? new AnswerDraftController(scope, key, workspaceId, owner, () =>
        recoveryPrincipalVersion() === generation && recoveryPrincipal() === owner)
    : null, [key, owner, generation, scope, workspaceId])
  const state = useSyncExternalStore(controller?.subscribe ?? noopSubscribe,
    controller?.getSnapshot ?? getIdle, getIdle)
  // Consumers keep the editable input outside the controller. Reset it even
  // when the next member has no draft to restore (or is still offline).
  const lastVersion = useRef(generation)
  useLayoutEffect(() => {
    const prior = lastVersion.current
    lastVersion.current = generation
    if (prior > 0 && prior !== generation && generation === recoveryPrincipalVersion()) onRestore({})
  }, [generation, onRestore])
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
    if (generation === recoveryPrincipalVersion() && state.restored && state.payload) {
      restoreRef.current(state.payload)
    }
  }, [generation, state.payload, state.restored])
  return { state, controller }
}
