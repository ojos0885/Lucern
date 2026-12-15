'use client'

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowDown, CheckCheck, ClipboardList } from 'lucide-react'
import ExamVariantPreviewCard, {
  type ExamVariantDiscipline,
} from '@/components/learning/ExamVariantPreviewCard'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import { SegmentedChoice } from '@/shared/ui/SegmentedChoice'
import type { Decision, Guide, Start } from './attempts'
import type { Practice } from './useAttempt'

type Props = {
  practice: Practice
  guide: Guide
  onFocus: (index: number) => void
  onAgain?: (mode: Start['mode'], variant: Start['variant']) => void
}

function inferVariantDiscipline(method: string, prompt: string): ExamVariantDiscipline {
  const text = `${method} ${prompt}`.toLowerCase()
  if (/(?:电路|力学|电场|磁场|波动|光学|热力学|newton|circuit|force|wave|voltage)/.test(text)) {
    return 'physics'
  }
  if (/(?:化学|离子|反应|摩尔|酸碱|mole|reagent|stoich)/.test(text)) {
    return 'chemistry'
  }
  if (/(?:细胞|基因|代谢|酶|光合|cell|enzyme|dna|biology)/.test(text)) {
    return 'biology'
  }
  return 'math'
}

export default function PracticeResult({ practice, guide, onFocus, onAgain }: Props) {
  const { t, i18n } = useTranslation()
  const { view, work, send, busy, error } = practice
  const result = view.result
  const [decision, setDecision] = useState<Decision | undefined>(result?.decision ?? undefined)
  const [comment, setComment] = useState(result?.comment ?? '')
  if (!result) return null
  const spot = result.first_difference
  const stepNumber = (id: string) => guide.steps.findIndex(row => row.step_id === id) + 1
  function locate(index: number) {
    onFocus(index)
    const el = document.getElementById(`practice-step-${index}`)
    el?.focus({ preventScroll: true })
    el?.scrollIntoView({ block: 'start' })
  }
  return (
    <section className="mb-6 border-b border-border pb-4" data-result={result.status}>
      <div className="study-meta flex flex-wrap items-center gap-x-2">
        <span>{t(result.independent ? 'study.doneAlone' : 'study.doneWithHelp')}</span>
        {!result.first_exposure && <span> · {t('study.previouslySeen')}</span>}
        {result.help_count > 0 && <span> · {t('study.hintCount', { n: result.help_count })}</span>}
      </div>
      <h2 className="study-heading my-3">{t(`study.outcome.${result.status}`)}</h2>
      {spot && (
        <p className="study-margin my-2">
          {t('study.firstDifference', { n: stepNumber(spot.step_id) })}
          <span className="ml-2 font-medium">
            <InlineMathText text={spot.observed} />
          </span>
        </p>
      )}
      <p className="study-prose dt-learning-prose">{result.summary}</p>
      {spot && (
        <button
          className="study-action -ml-3 text-primary"
          type="button"
          onClick={() => locate(stepNumber(spot.step_id) - 1)}
        >
          {t('study.revisitStep')}
          <ArrowDown size={15} aria-hidden />
        </button>
      )}
      <p className="study-meta mt-2">{result.scope}</p>
      {(result.status === 'verified' ||
        (result.status !== 'revise' && result.decision === 'understood')) && (
        <ExamVariantPreviewCard
          className="mt-4"
          topic={guide.method}
          discipline={inferVariantDiscipline(guide.method, view.question.prompt)}
          language={i18n?.language}
          defaultExpanded
          onTryVariant={
            onAgain
              ? variant => {
                  const targetVariant: Start['variant'] =
                    variant.question_type === 'inverse_design' &&
                    guide.variants.includes('reverse')
                      ? 'reverse'
                      : guide.variants.includes('sibling')
                        ? 'sibling'
                        : view.variant
                  onAgain('independent', targetVariant)
                }
              : undefined
          }
        />
      )}
      <details className="study-margin mt-2">
        <summary className="min-h-11 cursor-pointer py-3 font-medium">
          {t('study.originalWork')}
        </summary>
        {Object.entries(work.responses ?? {}).map(
          ([key, value]) =>
            value.trim() && (
              <div key={key} className="py-1">
                <span className="study-meta mr-2">{t('study.stepAt', { n: stepNumber(key) })}</span>
                <span className="whitespace-pre-wrap">
                  <InlineMathText text={value} />
                </span>
              </div>
            )
        )}
        {work.reasoning && (
          <p className="my-2 whitespace-pre-wrap">
            <InlineMathText text={work.reasoning} />
          </p>
        )}
        {work.final && (
          <p className="my-2 whitespace-pre-wrap">
            <InlineMathText text={work.final} />
          </p>
        )}
        {!!result.checks.length && (
          <ol className="mt-3 divide-y divide-border">
            {result.checks.map((entry, i) => (
              <li className="flex flex-wrap items-baseline gap-2 py-2" key={i}>
                <strong className="font-medium">
                  {t('study.stepAt', { n: stepNumber(entry.step_id) })}
                </strong>
                <span>
                  <InlineMathText text={entry.observed} />
                </span>
                <span className="study-meta">{entry.message}</span>
              </li>
            ))}
          </ol>
        )}
      </details>
      <details className="study-margin">
        <summary className="min-h-11 cursor-pointer py-3 font-medium">
          {t('study.reviewSelf')}
          {result.decision && (
            <span className="study-meta ml-3">{t(`study.decision.${result.decision}`)}</span>
          )}
        </summary>
        <p className="study-meta mb-2">{t('study.reviewPolicy')}</p>
        <SegmentedChoice<Decision>
          label={t('study.reviewSelf')}
          value={decision}
          onChange={setDecision}
          options={(['understood', 'revisit', 'dispute'] as const).map(value => ({
            value,
            label: t(`study.decision.${value}`),
          }))}
        />
        <textarea
          rows={2}
          className="study-field mt-3 w-full"
          value={comment}
          onChange={e => setComment(e.target.value)}
          aria-label={t('study.reviewComment')}
          placeholder={t('study.reviewComment')}
          maxLength={2000}
        />
        {decision && decision === result.decision && comment.trim() === result.comment ? (
          <p role="status" className="mt-2 flex items-center gap-2">
            <CheckCheck size={16} aria-hidden />
            {t('study.selfSaved')}
          </p>
        ) : (
          <button
            type="button"
            className="study-action text-primary"
            disabled={busy || !!error || !decision}
            onClick={() => decision && void send({ action: 'review', decision, comment })}
          >
            <ClipboardList size={16} aria-hidden />
            {t('study.saveSelf')}
          </button>
        )}
      </details>
    </section>
  )
}
