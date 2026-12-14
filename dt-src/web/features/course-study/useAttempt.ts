import { useCallback, useEffect, useRef, useState } from 'react'
import { useDeparture } from './useDeparture'
import { recoveryPrincipalVersion } from '@/lib/recovery-principal'
import { randomUuid } from '@/lib/random-uuid'
import type { Scope } from './api'
import { studyError } from './core'
import { writeAttempt, type Attempt, type Command, type Work } from './attempts'

type Job = { change: Command; key: string }

// Serialize updates on a single attempt. Work typed while an older save is
// in flight belongs to the next revision. A retry reuses its original receipt.
export function useAttempt(scope: Scope, initial: Attempt, requestedStep?: number) {
  const [view, setView] = useState(initial)
  const [work, setWork] = useState<Work>(() => {
    if (
      initial.mode !== 'guided' ||
      initial.status !== 'working' ||
      !initial.guide ||
      requestedStep === undefined ||
      !Number.isInteger(requestedStep) ||
      requestedStep < 0 ||
      requestedStep >= initial.guide.steps.length ||
      requestedStep === (initial.work.focus ?? 0)
    )
      return initial.work
    return { ...initial.work, focus: requestedStep }
  })
  const [identity] = useState(recoveryPrincipalVersion)
  const [count, setCount] = useState(0)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(initial.work)
  const pending = useRef<Promise<boolean>>(Promise.resolve(true))
  const failed = useRef<Job | null>(null)
  const latest = useRef(work)
  const server = useRef(initial)
  const acknowledged = useRef(initial.work)
  const scheduled = useRef<Work | null>(null)
  const edit = useCallback((patch: Work) => {
    latest.current = { ...latest.current, ...patch }
    setWork(latest.current)
  }, [])
  const enqueue = useCallback(
    (job: Job, retry = false) => {
      const { change, key } = job
      setCount(n => n + 1)
      const run = async () => {
        if (identity !== recoveryPrincipalVersion() || (failed.current && !retry)) return false
        if (change.action === 'save' && !change.check && change.work === acknowledged.current)
          return true
        try {
          const next = await writeAttempt(scope, server.current, change, key)
          server.current = next
          if ('work' in change) {
            acknowledged.current = change.work
            setSaved(change.work)
          }
          failed.current = null
          setError('')
          setView(next)
          return true
        } catch (reason) {
          failed.current = job
          setError(studyError(reason, 'study.writeProblem'))
          return false
        }
      }
      pending.current = pending.current.then(run).finally(() => {
        setCount(n => n - 1)
        if (change.action === 'save' && change.work === scheduled.current) scheduled.current = null
      })
      return pending.current
    },
    [scope, identity]
  )
  const send = useCallback((change: Command) => enqueue({ change, key: randomUuid() }), [enqueue])
  const flush = useCallback(() => {
    if (failed.current) return Promise.resolve(false)
    const draft = latest.current
    if (
      server.current.status !== 'working' ||
      scheduled.current === draft ||
      draft === acknowledged.current
    )
      return pending.current
    scheduled.current = draft
    return send({ action: 'save', work: draft })
  }, [send])
  useDeparture(flush)
  const dirty = saved !== work && view.status === 'working'
  useEffect(() => {
    if (!dirty || count || error) return
    const timer = setTimeout(() => void flush(), 420)
    return () => clearTimeout(timer)
  }, [count, dirty, flush, error, work])
  useEffect(() => {
    if (!dirty) return
    const hide = () => {
      if (document.hidden) void flush()
    }
    const protect = (event: BeforeUnloadEvent) => {
      if (latest.current === acknowledged.current) return
      void flush()
      event.preventDefault()
      event.returnValue = true
    }
    document.addEventListener('visibilitychange', hide)
    window.addEventListener('beforeunload', protect)
    return () => {
      document.removeEventListener('visibilitychange', hide)
      window.removeEventListener('beforeunload', protect)
    }
  }, [dirty, flush])
  return {
    view,
    work,
    edit,
    dirty,
    error,
    busy: count > 0,
    flush,
    send,
    retry: () => failed.current && enqueue(failed.current, true),
  }
}

export type Practice = ReturnType<typeof useAttempt>
