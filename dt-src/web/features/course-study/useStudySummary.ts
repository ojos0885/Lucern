import { useState, useEffect } from 'react'
import { recoveryPrincipal } from '@/lib/recovery-principal'
import { isApiError } from '@/shared/api/errors'
import { latestStudy, type Summary } from './recent'
import { forgetCourse } from './pointer'
import type { Scope } from './api'

// Mounted only for the one visible course. Callers key this boundary by
// principal, workspace and course, so an earlier response cannot flash.
export function useStudySummary(
  { courseId, workspaceId }: Scope,
  owner: string | null,
  subject?: string
) {
  const [summary, setSummary] = useState<Summary>()
  const [error, setError] = useState(false)
  const [version, reload] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const scope = { workspaceId, courseId }
    void latestStudy(scope, controller.signal, subject != null)
      .then(value => {
        if (controller.signal.aborted || owner !== recoveryPrincipal()) return
        setSummary(value)
        setError(false)
      })
      .catch(reason => {
        if (controller.signal.aborted || owner !== recoveryPrincipal()) return
        if (isApiError(reason) && reason.status === 404 && subject != null && owner) {
          forgetCourse(owner, scope, subject)
          setSummary(undefined)
          return
        }
        setSummary(undefined)
        setError(true)
      })
    return () => controller.abort()
  }, [owner, workspaceId, subject, courseId, version])
  return {
    summary,
    error,
    retry() {
      setError(false)
      reload(n => n + 1)
    },
  }
}
