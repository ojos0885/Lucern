'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { readClientCache, withClientCache } from '@/lib/client-cache'
import { usePathname } from 'next/navigation'
import { apiFetch, apiUrl } from '@/lib/api'
import { subscribeSessionChanges } from '@/lib/session-events'
import type { LearningKind, LearningSources } from '@/lib/learning-dashboard'

const CACHE_KEY = 'navigation:learning-index'
type LearningIndex = { sources: LearningSources; failed: LearningKind[] }
const EMPTY: LearningSources = { books: [], mastery: [], reading: [], watching: [], practice: [] }
export function useLearningIndex(enabled = true) {
  const pathname = usePathname()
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
    const refresh = async (force: boolean) => {
      if (busy || document.visibilityState === 'hidden') return
      busy = true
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
        if (alive) {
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
        if (alive) setFailed(Object.keys(EMPTY) as LearningKind[])
      } finally {
        if (alive) setLoading(false)
        busy = false
      }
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
    const timer = window.setInterval(refreshAfterChange, 30000)
    return () => {
      alive = false
      unsubscribe()
      window.clearInterval(timer)
      window.removeEventListener('focus', reuseOrRefresh)
      document.removeEventListener('visibilitychange', reuseOrRefresh)
    }
  }, [enabled, pathname, revision])
  return { sources, failed, loading, retry }
}
