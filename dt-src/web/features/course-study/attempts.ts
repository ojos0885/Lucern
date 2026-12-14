import { apiRequest } from '@/shared/api/typed-client'
import { randomUuid } from '@/lib/random-uuid'
import { courseParams, type Schema, type Scope } from './api'

export type Attempt = Schema['StudyAttemptView']
export type Work = Schema['StudyWork']
export type Guide = Schema['StudyAttemptGuide']
export type Step = Schema['StudyAttemptStep']
export type Check = Schema['AttemptCheck']
export type Result = Schema['StudyAttemptResult']
export type Start = Schema['BeginStudyAttempt']
export type GuideTab = 'steps' | 'short' | 'figure'
export type Experiment = { offset: number; frame: number; guess?: string }
export type QuestionLocation = {
  id: string
  number: string
  focus: number
  tab: GuideTab
  trial?: Experiment
}
export type Target =
  { id: string; discussion?: QuestionLocation } | { start: Start; focus?: number }
export type Decision = Schema['ReviewStudyAttempt']['decision']

export function attemptKey(target: Target) {
  return 'id' in target ? target.id : target.start.request_id
}

export function openAttempt(scope: Scope, target: Target, signal: AbortSignal): Promise<Attempt> {
  return 'id' in target
    ? resumeAttempt(scope, target.id, signal)
    : apiRequest('post', '/api/courses/{course_id}/study/attempts', {
        ...courseParams(scope),
        body: target.start,
        signal,
      })
}

function params(scope: Scope, id: string) {
  const { workspaceId, path } = courseParams(scope)
  return { workspaceId, path: { ...path, attempt_id: id } }
}

export function resumeAttempt(scope: Scope, id: string, signal?: AbortSignal): Promise<Attempt> {
  return apiRequest('get', '/api/courses/{course_id}/study/attempts/{attempt_id}', {
    ...params(scope, id),
    signal,
    cache: 'no-store',
  })
}

export function getArea(scope: Scope, id: string, area: string, signal: AbortSignal) {
  const { workspaceId, path } = params(scope, id)
  return apiRequest('get', '/api/courses/{course_id}/study/attempts/{attempt_id}/areas/{area_id}', {
    workspaceId,
    path: { ...path, area_id: area },
    signal,
    cache: 'no-store',
  })
}

export type Command =
  | { action: 'save'; work: Work; check?: string }
  | { action: 'hint'; step: string }
  | { action: 'submit' | 'leave'; work: Work }
  | { action: 'review'; decision: Decision; comment: string }

export async function writeAttempt(
  scope: Scope,
  view: Attempt,
  change: Command,
  request_id: string
): Promise<Attempt> {
  const id = view.attempt_id
  const p = params(scope, id)
  const base = { request_id, base_version: view.version }
  switch (change.action) {
    case 'save':
      return apiRequest('put', '/api/courses/{course_id}/study/attempts/{attempt_id}/draft', {
        ...p,
        // A small final edit may still be in flight when a native tab closes.
        // The browser's keepalive pool is limited and shared across requests.
        keepalive: !change.check && new Blob([JSON.stringify(change.work)]).size < 48 * 1024,
        body: { ...base, work: change.work, check_step: change.check },
      })
    case 'hint':
      return apiRequest('post', '/api/courses/{course_id}/study/attempts/{attempt_id}/hint', {
        ...p,
        body: { ...base, step_id: change.step },
      })
    case 'submit':
      return apiRequest('post', '/api/courses/{course_id}/study/attempts/{attempt_id}/submit', {
        ...p,
        body: { ...base, work: change.work },
      })
    case 'leave':
      await apiRequest('post', '/api/courses/{course_id}/study/attempts/{attempt_id}/leave', {
        ...p,
        body: { ...base, work: change.work },
      })
      return resumeAttempt(scope, id)
    case 'review':
      return apiRequest('post', '/api/courses/{course_id}/study/attempts/{attempt_id}/review', {
        ...p,
        body: { ...base, decision: change.decision, comment: change.comment },
      })
  }
}

export function releaseUnavailable(scope: Scope, id: string) {
  return apiRequest('post', '/api/courses/{course_id}/study/attempts/{attempt_id}/leave', {
    ...params(scope, id),
    body: { request_id: randomUuid() },
  })
}

export function questionLabel(
  number: string,
  t: (k: string, vars: Record<string, string>) => string
) {
  const m = /^(.+?) \((.+)\)$/.exec(number)
  return m
    ? t('study.childNo', { main: m[1], sub: m[2].replace(/\) \(/g, ' · ') })
    : t('study.itemLabel', { n: number })
}

export function isIndependent(view: Attempt) {
  return view.mode === 'independent' && view.status === 'working'
}
