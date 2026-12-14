import { useMemo } from 'react'
import { useRecoveryPrincipal } from '@/hooks/useRecoveryPrincipal'
import { recoveryPrincipal } from '@/lib/recovery-principal'
import { browserStorage, dynamicStorageKey } from '@/shared/storage'
import type { Scope } from './api'

const validId = (id: unknown): id is string =>
  typeof id === 'string' && /^[A-Za-z0-9_-]{1,120}$/.test(id)

function pointer(owner: string, workspace: string, subject: string) {
  return dynamicStorageKey<string | null>(
    {
      scope: 'local',
      version: 1,
      fallback: null,
      validate: validId,
    },
    'study:recent:' + JSON.stringify([owner, workspace, subject])
  )
}

// Persist a lookup key only. Even the title, question number and page label
// come from a fresh, authorized read. No draft or note goes into local storage.
export function rememberCourse(owner: string, scope: Scope, subject: string) {
  if (owner !== recoveryPrincipal() || !validId(scope.courseId)) return
  browserStorage.write(pointer(owner, scope.workspaceId, subject), scope.courseId)
  if (subject !== 'all')
    browserStorage.write(pointer(owner, scope.workspaceId, 'all'), scope.courseId)
}

export function recentCourse(owner: string, workspace: string, subject: string) {
  if (recoveryPrincipal() !== owner) return null
  return browserStorage.read(pointer(owner, workspace, subject))
}

export function forgetCourse(owner: string, scope: Scope, subject: string) {
  if (recentCourse(owner, scope.workspaceId, subject) === scope.courseId)
    browserStorage.remove(pointer(owner, scope.workspaceId, subject))
}

// A lookup key can suppress first-run suggestions, never reveal a title.
// StudyResume fetches the scoped record before rendering saved work.
export function useHasStudyHistory(workspaceId: string) {
  const owner = useRecoveryPrincipal()
  return useMemo(
    () => Boolean(owner && recentCourse(owner, workspaceId, 'all')),
    [owner, workspaceId]
  )
}
