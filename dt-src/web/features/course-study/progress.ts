import { apiRequest } from '@/shared/api/typed-client'
import { randomUuid } from '@/lib/random-uuid'
import { courseParams, type Schema, type Scope } from './api'
import type { Target } from './attempts'
import type { Index, Origin } from './papers'

export type RecallPanel = 'card' | 'quiz' | 'result'
export type RecallPlace = { id: string; panel: RecallPanel }
export type Progress = Schema['CourseStudyProgress']
export type Update = Schema['UpdateCourseProgress']
export type Point = Schema['CourseReadingPoint']
export type Budget = Schema['CourseReviewBudget']
export type Task = Schema['CourseReviewTask']
export type Visit = Schema['CoursePracticeVisit']
export type Source = Schema['AttemptSource']
export type Confirm = Schema['ConfirmCourseReviewPlan']
export type Withdraw = Schema['WithdrawCourseReviewPlan']
export type PlanAdjustment = Schema['PlanAdjustmentState']
export type PlanAdjustmentInput = Schema['PlanAdjustmentInput']
export type RecognitionSubmission = Schema['SubmitRecognitionDrill']
export type RecognitionReceipt = Schema['RecognitionDrillReceipt']
export type RecognitionStats = Schema['RecognitionStats']

export function getProgress(scope: Scope, signal?: AbortSignal, offset = 0, limit = 30) {
  return apiRequest('get', '/api/courses/{course_id}/study/progress', {
    ...courseParams(scope),
    signal,
    query: { offset, limit },
    cache: 'no-store',
  })
}

export function updateProgress(scope: Scope, body: Update) {
  return apiRequest('put', '/api/courses/{course_id}/study/progress', {
    ...courseParams(scope),
    body,
    keepalive: !!body.reading,
  })
}

export function confirmPlan(scope: Scope, body: Confirm) {
  return apiRequest('post', '/api/courses/{course_id}/study/plan/confirm', {
    ...courseParams(scope),
    body,
  })
}

export function withdrawPlan(scope: Scope, body: Withdraw) {
  return apiRequest('post', '/api/courses/{course_id}/study/plan/withdraw', {
    ...courseParams(scope),
    body,
  })
}

export function sourceId(row: Source) {
  return JSON.stringify([row.material_id, row.revision, row.version, row.item_id])
}

export function findOrigins(index: Index) {
  const bySource = new Map<string, Origin>()
  for (const paper of index.papers) {
    for (const row of paper.origins ?? []) if (row.ready) bySource.set(sourceId(row), row)
  }
  return bySource
}

export function practiceTarget(task: Task, language: string): Target | undefined {
  if (task.reason === 'waiting') return
  if (task.attempt_id) return { id: task.attempt_id }
  const difference =
    task.reason === 'review_error' && task.mode === 'guided' && task.latest?.first_difference
  return {
    start: {
      request_id: randomUuid(),
      mode: task.mode,
      variant: task.variant,
      language: language.startsWith('zh') ? 'zh' : 'en',
      source: task.source,
    },
    ...(difference ? { focus: difference - 1 } : {}),
  }
}

// An answer belongs to one specific prerequisite and paper edition. Show only
// the latest submitted answer for each; the server checks the edge again.
export function previousWork(source: Origin, history: readonly Visit[]) {
  const needed = new Set(source.result_items ?? [])
  return history.filter(visit => {
    const item = visit.source
    if (
      !visit.can_carry ||
      visit.superseded ||
      visit.variant !== 'original' ||
      visit.status !== 'submitted' ||
      item.material_id !== source.material_id ||
      item.revision !== source.revision ||
      item.version !== source.version
    )
      return false
    return needed.delete(item.item_id)
  })
}

export function selectedTasks(progress: Progress) {
  if (!progress.plan.plan_id) return progress.tasks.slice(0, 500)
  const map = new Map(progress.tasks.map(task => [sourceId(task.source), task]))
  return (progress.plan.order ?? []).flatMap(row => map.get(sourceId(row)) ?? [])
}

export function asTime(value: number, language: string, year = false) {
  return new Intl.DateTimeFormat(language, {
    ...(year ? { year: 'numeric' as const } : {}),
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(value * 1000))
}
