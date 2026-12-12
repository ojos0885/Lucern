'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { readClientCache, withClientCache } from '@/lib/client-cache'
import { usePathname } from 'next/navigation'
import { apiFetch, apiUrl } from '@/lib/api'
import { activeWorkspaceId } from '@/lib/workspace-scope'
import { subscribeSessionChanges } from '@/lib/session-events'
import type { LearningKind, LearningSources } from '@/lib/learning-dashboard'

const CACHE_KEY = 'navigation:learning-index'
type LearningIndex = { sources: LearningSources; failed: LearningKind[] }
const EMPTY: LearningSources = { books: [], mastery: [], reading: [], watching: [], practice: [] }
export function useLearningIndex(enabled = true) {
  const pathname = usePathname()
  const workspace = activeWorkspaceId()
  const owner = useRef(workspace)
  const [sources, setSources] = useState<LearningSources>(
    () => readClientCache<LearningIndex>(CACHE_KEY)?.sources ?? EMPTY
  )
  const [failed, setFailed] = useState<LearningKind[]>(
    () => readClientCache<LearningIndex>(CACHE_KEY)?.failed ?? []
  )
  const [loading, setLoading] = useState(() => !readClientCache<LearningIndex>(CACHE_KEY))
  const [revision, setRevision] = useState(0)
  const lastRevision = useRef(revision)
  const retry = useCallback(() => setRevision(value => value + 1), [])
  useEffect(() => {
    if (!enabled) return
    let alive = true
    let busy = false
    let dirty = false
    const refresh = async (force: boolean) => {
      dirty ||= force
      if (!alive || busy || document.visibilityState === 'hidden') return
      busy = true
      force = dirty
      dirty = false
      try {
        const payload = await withClientCache(
          CACHE_KEY,
          async () => {
            const response = await apiFetch(
              apiUrl('/api/dashboard/learning-index'),
              {
                signal: AbortSignal.timeout(20000),
              }
            )
            if (!response.ok) throw new Error('Learning index unavailable')
            return (await response.json()) as LearningIndex
          },
          { force, ttlMs: 15000 }
        )
        if (alive && workspace === activeWorkspaceId()) {
          owner.current = workspace
          // Keep readable collections during a transient partial outage.
          setSources(
            previous =>
              Object.fromEntries(
                Object.keys(EMPTY).map(key => {
                  const kind = key as LearningKind
                  const rows = payload.sources[kind] ?? []
                  return [
                    kind,
                    payload.failed.includes(kind) && !rows.length ? previous[kind] : rows,
                  ]
                })
              ) as unknown as LearningSources
          )
          setFailed(payload.failed)
        }
      } catch {
        if (alive && workspace === activeWorkspaceId()) {
          owner.current = workspace
          setFailed(Object.keys(EMPTY) as LearningKind[])
        }
      } finally {
        if (alive) setLoading(false)
        busy = false
        if (alive && dirty) void refresh(true)
      }
    }
    if (workspace !== owner.current) {
      setSources(EMPTY)
      setLoading(true)
      setFailed([])
    }
    const retryRequested = lastRevision.current !== revision
    lastRevision.current = revision
    // Returning from a file picker or opening a child page can happen within
    // the same second. Reuse a fresh workspace index for those transitions.
    const reuseOrRefresh = () => void refresh(false)
    const refreshAfterChange = () => void refresh(true)
    void refresh(retryRequested)
    const unsubscribe = subscribeSessionChanges(refreshAfterChange)
    window.addEventListener('focus', reuseOrRefresh)
    document.addEventListener('visibilitychange', reuseOrRefresh)
    return () => {
      alive = false
      unsubscribe()
      window.removeEventListener('focus', reuseOrRefresh)
      document.removeEventListener('visibilitychange', reuseOrRefresh)
    }
  }, [enabled, pathname, revision, workspace])
  return owner.current === workspace
    ? { sources, failed, loading, retry }
    : { sources: EMPTY, failed: [], loading: true, retry }
}
