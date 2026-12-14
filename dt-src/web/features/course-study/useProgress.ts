import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { recoveryPrincipalVersion } from '@/lib/recovery-principal'
import { useDeparture } from './useDeparture'
import { randomUuid } from '@/lib/random-uuid'
import type { Scope } from './api'
import { studyError } from './core'
import { getProgress, updateProgress, type Point, type Progress, type Update } from './progress'

type Receipt = { query: { version?: number; scope: Scope }; data?: Progress; error?: string }

// Wait for course authorization first. A locked session can be resumed
// without requesting the shelf, history or study aids. A new authorization
// or an explicit retry gets a distinct request even for the same edition.
export function useProgress(scope: Scope, version: number | undefined, enabled: boolean) {
  const [receipt, setReceipt] = useState<Receipt>()
  const [reload, retry] = useState(0)
  const query = useMemo(
    () => ({ scope, version, enabled, reload }),
    [scope, version, enabled, reload]
  )
  const pending = useRef<AbortController | null>(null)
  const apply = useCallback(
    (data: Progress) => {
      pending.current?.abort()
      setReceipt({ query, data })
    },
    [query]
  )
  useEffect(() => {
    if (!query.enabled || query.version === undefined) return
    const controller = new AbortController()
    pending.current = controller
    void getProgress(query.scope, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setReceipt({ query, data })
      })
      .catch(reason => {
        if (!controller.signal.aborted)
          setReceipt({ query, error: studyError(reason, 'study.progressFailed') })
      })
    return () => controller.abort()
  }, [query])
  const current =
    receipt?.query.version === version && receipt?.query.scope === scope ? receipt : undefined
  function refresh() {
    retry(n => n + 1)
  }
  function reset() {
    setReceipt(undefined)
    refresh()
  }
  return {
    reset,
    data: current?.data,
    error: current?.error,
    busy: enabled && current?.query !== query,
    apply,
    refresh,
  }
}
export type ProgressFeed = ReturnType<typeof useProgress>

function samePage(a?: Point | null, b?: Point | null) {
  return (
    a?.material_id === b?.material_id &&
    a?.revision === b?.revision &&
    a?.locator === b?.locator &&
    (a?.zoom ?? 1) === (b?.zoom ?? 1) &&
    (a?.lesson_id ?? null) === (b?.lesson_id ?? null)
  )
}

// At most one unacknowledged page and the most recent local destination.
// If a reply is lost, retry its original id before sending a newer location.
export function pointWriter(
  scope: Scope,
  snapshot: Pick<Progress, 'reading' | 'reading_version'>,
  report: (error: string) => void
) {
  let revision = snapshot.reading_version
  let saved = snapshot.reading
  let destination: Point | undefined
  let unacknowledged: Update | undefined
  const identity = recoveryPrincipalVersion()
  let writing: Promise<void> | undefined
  let failed = false
  let timer: ReturnType<typeof setTimeout> | undefined
  const send = async () => {
    try {
      while (unacknowledged || (destination && !samePage(saved, destination))) {
        if (identity !== recoveryPrincipalVersion()) return
        const body: Update = unacknowledged ?? {
          base_version: revision,
          request_id: randomUuid(),
          reading: destination,
        }
        unacknowledged = body
        const receipt = await updateProgress(scope, body)
        revision = receipt.version
        saved = body.reading
        unacknowledged = undefined
      }
      report('')
    } catch (error) {
      failed = true
      report(studyError(error, 'study.pageNotSaved'))
    }
  }
  const flush = () => {
    clearTimeout(timer)
    if (failed || writing || (!unacknowledged && (!destination || samePage(saved, destination))))
      return writing ?? Promise.resolve()
    writing = send().finally(() => {
      writing = undefined
    })
    return writing
  }
  return {
    move(to: Point) {
      destination = to
      clearTimeout(timer)
      if (!failed && !writing && !samePage(saved, to)) timer = setTimeout(() => void flush(), 450)
    },
    retry() {
      failed = false
      return flush()
    },
    flush,
  }
}

export function useReadingPoint(
  scope: Scope,
  initial: Progress | undefined,
  point: Point,
  active: boolean
) {
  const [error, report] = useState('')
  // The reader remounts on a new course edition. Refetching the list of
  // reviews must never rewind the page or reset its compare-and-swap token.
  const [writer] = useState(() => initial && pointWriter(scope, initial, report))
  useDeparture(writer?.flush)
  const { material_id, revision, locator, lesson_id, zoom } = point
  useEffect(() => {
    if (active) writer?.move({ material_id, revision, locator, lesson_id, zoom })
    else void writer?.flush()
  }, [writer, active, material_id, revision, locator, lesson_id, zoom])
  useEffect(() => {
    if (!writer) return
    function persist() {
      void writer?.flush()
    }
    function hide() {
      if (document.hidden) persist()
    }
    window.addEventListener('pagehide', persist)
    document.addEventListener('visibilitychange', hide)
    return () => {
      window.removeEventListener('pagehide', persist)
      document.removeEventListener('visibilitychange', hide)
    }
  }, [writer])
  return { error, retry: writer?.retry, flush: writer?.flush }
}
