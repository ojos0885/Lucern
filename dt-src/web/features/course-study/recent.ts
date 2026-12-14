import type { TFunction } from 'i18next'
import { sourceTitle } from './core'
import { questionLabel } from './attempts'
import { studyRoute } from '@/lib/learning-routes'
import { getStudy, type Scope, type StudyView } from './api'
import { getProgress, type Progress } from './progress'

export type Summary = { course: StudyView; progress?: Progress }

export async function latestStudy(
  scope: Scope,
  signal: AbortSignal,
  activeOnly = false
): Promise<Summary> {
  const course = await getStudy(scope, signal, true)
  if (signal.aborted || course.course_id !== scope.courseId) throw new Error('course_changed')
  if (
    (activeOnly && course.archived) ||
    course.strict ||
    course.active_attempt_id ||
    !course.materials.length
  )
    return { course }
  return { course, progress: await getProgress(scope, signal, 0, 1) }
}

export function continueRoute(scope: Scope, exam: boolean, id?: string) {
  const root = studyRoute(scope.courseId, scope.workspaceId)
  if (!exam) return root
  const q = new URLSearchParams({ mode: 'exam' })
  if (id) q.set('resume', id)
  return root + (root.includes('?') ? '&' : '?') + q.toString()
}

export function currentReading({ course, progress }: Summary) {
  if (!progress || course.strict || course.active_attempt_id) return
  const point = progress.reading
  const file =
    point &&
    course.materials.find(
      x =>
        x.material_id === point.material_id && x.revision === point.revision && x.status === 'ready'
    )
  if (point && file) return { kind: 'reading', file, point } as const
}

export function nextStudy({ course, progress }: Summary, requireExam: boolean) {
  if (course.strict) return { kind: 'locked' } as const
  if (course.active_attempt_id) return { kind: 'independent' } as const
  if (!progress) return { kind: 'course' } as const
  const draft = progress.tasks
    .filter(
      task => task.reason === 'resume' && task.attempt_id && task.latest && !task.latest.superseded
    )
    .sort((a, b) => (b.latest?.updated_at ?? 0) - (a.latest?.updated_at ?? 0))[0]
  if (draft && draft.latest && draft.attempt_id)
    return { kind: 'draft', id: draft.attempt_id, visit: draft.latest } as const
  const reading = currentReading({ course, progress })
  const task = progress.tasks.find(x => x.today)
  const lastReview = Math.max(progress.history[0]?.updated_at ?? 0, progress.plan.confirmed_at ?? 0)
  if (!requireExam && reading && ((progress.read_at ?? 0) >= lastReview || !task)) return reading
  if (task || progress.tasks.length || progress.history_count || requireExam)
    return { kind: 'review', task } as const
  return { kind: 'course' } as const
}

export function resumeAction(
  { courseId, workspaceId }: Scope,
  next: Exclude<ReturnType<typeof nextStudy>, { kind: 'course' | 'locked' }>,
  t: TFunction
) {
  const link = continueRoute(
    { courseId, workspaceId },
    next.kind !== 'reading',
    next.kind === 'draft' ? next.id : undefined
  )
  const reason = next.kind === 'review' && next.task?.reason
  const label =
    next.kind === 'reading'
      ? t('study.keepReading', { where: sourceTitle(t, next.file, next.point.locator) })
      : next.kind === 'draft'
        ? t('study.resumeAt', {
            where: questionLabel(next.visit.number, t),
            n: next.visit.focus + 1,
          })
        : next.kind === 'independent'
          ? t('study.keepIndependent')
          : next.task?.latest && reason === 'review_error'
            ? t('study.reviewAt', {
                where: questionLabel(next.task.latest.number, t),
                n: next.task.latest.first_difference,
              })
            : t('study.returnReview')
  return { link, label }
}
