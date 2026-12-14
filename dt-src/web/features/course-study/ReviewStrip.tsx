'use client'

import dynamic from 'next/dynamic'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowRight, CalendarDays, History, RefreshCw } from 'lucide-react'
import type { Scope } from './api'
import { questionLabel, type Target } from './attempts'
import type { Index } from './papers'
import { asTime, findOrigins, practiceTarget, sourceId } from './progress'
import type { ProgressFeed } from './useProgress'

const ReviewPlan = dynamic(() => import('./ReviewPlan'), { ssr: false })
const PracticeHistory = dynamic(() => import('./PracticeHistory'), { ssr: false })

type Props = {
  scope: Scope
  index: Index
  progress: ProgressFeed
  onStart: (target: Target) => void
}

export default function ReviewStrip({ scope, index, progress, onStart }: Props) {
  const { t, i18n } = useTranslation()
  const [panel, setPanel] = useState<'order' | 'history'>()
  const { data, error, busy } = progress
  if (error)
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center justify-between gap-2 border-y border-border py-2"
      >
        {t(error)}
        <button className="study-action" type="button" onClick={progress.refresh} disabled={busy}>
          <RefreshCw size={16} aria-hidden />
          {t('Retry')}
        </button>
      </div>
    )
  if (!data || busy)
    return (
      <p role="status" className="study-meta py-2">
        {t('study.restoring')}
      </p>
    )
  if (!data.tasks.length && !data.history_count && !data.plan.needs_review) return null

  const problem = data.tasks.find(task => task.today)
  const waiting = data.tasks
    .filter(
      task => task.reason === 'waiting' && task.due_at && (!data.plan.plan_id || task.in_plan)
    )
    .sort((a, b) => (a.due_at ?? 0) - (b.due_at ?? 0))[0]
  const origin = problem && findOrigins(index).get(sourceId(problem.source))
  const paper = origin && index.papers.find(row => row.material_id === origin.material_id)
  const ready = problem && origin && paper && !data.plan.needs_review
  const saved = !!data.plan.plan_id
  const n =
    problem?.reason === 'resume'
      ? (problem.latest?.focus ?? 0) + 1
      : problem?.latest?.first_difference
  const nothingFit = data.tasks.some(x => x.reason !== 'waiting' && (!saved || x.in_plan))
  function close() {
    setPanel(undefined)
  }
  return (
    <section
      data-review-strip=""
      data-indexed="true"
      aria-label={t('study.reviewTitle')}
      className="study-shelf mb-5 border-y border-border py-3"
    >
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        <div className="min-w-48 flex-1">
          {ready ? (
            <>
              <h3 className="study-subhead mt-1">{origin.method}</h3>
              <p className="study-margin mt-1">
                {paper.title} · {questionLabel(origin.number, t)} ·{' '}
                {t('study.page', { n: origin.page })}
              </p>
              <p className="study-meta mt-1">
                {t(`study.why.${problem.reason}`, { n })} ·{' '}
                {t('study.minutes', { n: problem.minutes })}
              </p>
            </>
          ) : (
            <p className="study-margin mt-2">
              {data.plan.needs_review || problem
                ? t('study.planChanged')
                : nothingFit
                  ? t('study.tooShort')
                  : waiting?.due_at
                    ? t('study.dueTime', { when: asTime(waiting.due_at, i18n.language) })
                    : t('study.noneReady')}
            </p>
          )}
        </div>
        {ready && (
          <button
            type="button"
            className="study-primary"
            onClick={() => {
              const target = practiceTarget(problem, i18n.language)
              if (target) onStart(target)
            }}
          >
            {t(`study.next.${problem.reason}`, { n })}
            <ArrowRight size={16} aria-hidden />
          </button>
        )}
      </div>
      <div className="flex min-w-0 flex-col justify-center">
        <p className="study-meta">
          {t(saved ? 'study.scheduled' : 'study.proposed', {
            used: data.today_minutes,
            budget: data.budget.minutes ?? 30,
          })}
        </p>
        <p className="study-meta mt-1">
          {t('study.openedAll', {
            opened: data.counts.opened ?? 0,
            total: data.counts.available ?? 0,
            passed: data.counts.originals_verified ?? 0,
          })}
        </p>
        <div className="mt-1 -ml-3 flex flex-wrap">
          <button type="button" className="study-action" onClick={() => setPanel('order')}>
            <CalendarDays size={16} aria-hidden />
            {t('study.allocate')}
          </button>
          <button type="button" className="study-action" onClick={() => setPanel('history')}>
            <History size={16} aria-hidden />
            {t('study.record')}
          </button>
        </div>
      </div>
      {panel === 'order' && (
        <ReviewPlan {...{ scope, index, data }} onChange={progress.apply} onClose={close} />
      )}
      {panel === 'history' && (
        <PracticeHistory {...{ scope, index, data, onStart }} onClose={close} />
      )}
    </section>
  )
}
