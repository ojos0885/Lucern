'use client'

import { useState, useEffect, type ReactNode } from 'react'
import { useSearchParams } from 'next/navigation'
import Link from 'next/link'
import { ArrowRight, PencilLine, BookOpen, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useActiveWorkspaceId } from '@/hooks/useActiveWorkspaceId'
import { useRecoveryPrincipal } from '@/hooks/useRecoveryPrincipal'
import { useSubjectFocusScope } from '@/hooks/useSubjectFocusScope'
import { recoveryPrincipal } from '@/lib/recovery-principal'
import { isApiError } from '@/shared/api/errors'
import { sourceTitle } from './core'
import { questionLabel } from './attempts'
import { continueRoute, latestStudy, nextStudy, type Summary } from './recent'
import { recentCourse, forgetCourse } from './pointer'

type Props = { exam?: boolean; fallback?: ReactNode; newerThan?: number }

export default function StudyResume(props: Props) {
  const owner = useRecoveryPrincipal()
  const workspaceId = useActiveWorkspaceId()
  const subject = useSubjectFocusScope({ workspaceId }).subjectId
  const named = useSearchParams()?.get('course')?.trim()
  const courseId = owner && recentCourse(owner, workspaceId, subject)
  const fallback = subject === 'all' && !named ? props.fallback : null
  if (!owner || !courseId || (named && named !== courseId)) return fallback ?? null
  return (
    <CurrentStudy
      key={JSON.stringify([owner, workspaceId, subject, courseId])}
      {...props}
      fallback={fallback}
      {...{ owner, workspaceId, subject, courseId }}
    />
  )
}

function CurrentStudy({
  owner,
  workspaceId,
  subject,
  courseId,
  exam = false,
  fallback = null,
  newerThan = 0,
}: Props & {
  owner: string
  workspaceId: string
  subject: string
  courseId: string
}) {
  const { t } = useTranslation()
  const [summary, setSummary] = useState<Summary>()
  const [error, setError] = useState(false)
  const [version, retry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const scope = { workspaceId, courseId }
    void latestStudy(scope, controller.signal)
      .then(value => {
        if (controller.signal.aborted || owner !== recoveryPrincipal()) return
        setSummary(value)
        setError(false)
      })
      .catch(reason => {
        if (controller.signal.aborted || owner !== recoveryPrincipal()) return
        if (isApiError(reason) && reason.status === 404) {
          forgetCourse(owner, scope, subject)
          setSummary(undefined)
          return
        }
        setError(true)
      })
    return () => controller.abort()
  }, [owner, workspaceId, subject, courseId, version])
  if (error)
    return (
      <div
        role="status"
        className="flex flex-wrap items-center gap-x-3 text-sm text-muted-foreground"
      >
        {t('study.cannotResume')}
        <button
          type="button"
          className="inline-flex min-h-11 items-center gap-2 px-2 font-medium text-primary hover:underline"
          onClick={() => {
            setError(false)
            retry(n => n + 1)
          }}
        >
          <RefreshCw size={15} aria-hidden />
          {t('Retry')}
        </button>
      </div>
    )
  if (!summary) return fallback
  const { course, progress } = summary
  const next = nextStudy(summary, exam)
  if (
    next.kind === 'locked' ||
    next.kind === 'course' ||
    (exam && next.kind === 'review' && !next.task && !progress?.tasks.length)
  )
    return fallback
  const last = Math.max(
    progress?.read_at ?? 0,
    progress?.history[0]?.updated_at ?? 0,
    progress?.plan.confirmed_at ?? 0
  )
  if (next.kind !== 'independent' && next.kind !== 'draft' && newerThan > last) return fallback
  const link = continueRoute(
    { courseId, workspaceId },
    next.kind !== 'reading',
    next.kind === 'draft' ? next.id : undefined
  )
  const Icon = next.kind === 'reading' ? BookOpen : PencilLine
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
  return (
    <div
      className={exam ? 'mb-4 border-b border-border pb-3' : 'mt-1'}
      data-study-resume={next.kind}
    >
      <Link
        href={link}
        prefetch={false}
        className="inline-flex min-h-11 max-w-full flex-wrap items-center gap-x-2 rounded-md py-1 text-sm font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
      >
        <Icon size={16} aria-hidden className="shrink-0" />
        <span className="min-w-0 max-w-full truncate text-foreground">{course.name}</span>
        <span className="min-w-0 tabular-nums">{label}</span>
        <ArrowRight size={15} aria-hidden className="shrink-0" />
      </Link>
      {exam && next.kind === 'review' && next.task && (
        <p className="text-sm leading-relaxed text-muted-foreground">
          {t(`study.why.${next.task.reason}`, { n: next.task.latest?.first_difference })} ·{' '}
          {t('study.minutes', { n: next.task.minutes })}
        </p>
      )}
    </div>
  )
}
