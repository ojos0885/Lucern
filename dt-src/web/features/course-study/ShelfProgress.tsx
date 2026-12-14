'use client'

import Link from 'next/link'
import { ArrowRight, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useActiveWorkspaceId } from '@/hooks/useActiveWorkspaceId'
import { useRecoveryPrincipal } from '@/hooks/useRecoveryPrincipal'
import type { Scope } from './api'
import { currentReading, nextStudy, resumeAction } from './recent'
import { useStudySummary } from './useStudySummary'

export default function ShelfProgress({ courseId }: { courseId: string }) {
  const workspaceId = useActiveWorkspaceId()
  const owner = useRecoveryPrincipal()
  return (
    <Overview
      key={JSON.stringify([owner, workspaceId, courseId])}
      scope={{ courseId, workspaceId }}
      owner={owner}
    />
  )
}

function Overview({ scope, owner }: { scope: Scope; owner: string | null }) {
  const { t } = useTranslation()
  const { summary, error, retry } = useStudySummary(scope, owner)
  if (error)
    return (
      <div role="status" className="flex min-h-11 flex-wrap items-center gap-x-3 text-sm">
        {t('study.shelfUnavailable')}
        <button
          type="button"
          onClick={retry}
          className="inline-flex min-h-11 items-center gap-2 text-primary hover:underline"
        >
          <RefreshCw size={15} aria-hidden />
          {t('Retry')}
        </button>
      </div>
    )
  if (!summary)
    return (
      <p role="status" className="py-3 text-sm text-muted-foreground">
        {t('study.shelfLoading')}
      </p>
    )
  const next = nextStudy(summary, false)
  if (next.kind === 'locked') return <p className="py-3 text-sm">{t('study.locked')}</p>
  const reading = currentReading(summary)
  const targets = [
    ...(reading && next.kind !== 'reading' ? [resumeAction(scope, reading, t)] : []),
    ...(next.kind !== 'course' ? [resumeAction(scope, next, t)] : []),
  ]
  const { course, progress } = summary
  const usable = course.materials.filter(file => file.status === 'ready')
  const counts = progress?.counts
  return (
    <div
      className="flex flex-wrap items-center justify-between gap-x-5 gap-y-1 text-sm leading-relaxed"
      data-study-overview=""
    >
      {next.kind !== 'independent' && (
        <div className="min-w-0 flex-auto py-2">
          <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1 font-medium tabular-nums">
            {course.materials.length ? (
              <span>{t('study.shelfFiles', { n: usable.length })}</span>
            ) : (
              <span>{t('study.shelfEmpty')}</span>
            )}
            {usable.length < course.materials.length && (
              <span>{t('study.shelfHeld', { n: course.materials.length - usable.length })}</span>
            )}
            {counts && counts.originals_submitted != null && (
              <span>{t('study.shelfOriginals', { n: counts.originals_submitted })}</span>
            )}
            {counts && counts.originals_verified != null && (
              <span>{t('study.shelfVerified', { n: counts.originals_verified })}</span>
            )}
          </div>
          {usable.length > 0 && (
            <p className="mt-1 max-w-prose break-words text-muted-foreground">
              {usable
                .slice(0, 3)
                .map(f => f.title)
                .join(' · ')}
              {usable.length > 3 ? t('study.shelfOther', { n: usable.length - 3 }) : ''}
            </p>
          )}
        </div>
      )}
      {!!targets.length && (
        <div className="flex max-w-full flex-wrap items-center gap-x-5">
          {targets.map(target => (
            <Link
              key={target.link}
              href={target.link}
              className="inline-flex min-h-11 max-w-full items-center gap-2 rounded-md py-2 font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
              prefetch={false}
            >
              {target.label}
              <ArrowRight aria-hidden className="shrink-0" size={16} />
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}
