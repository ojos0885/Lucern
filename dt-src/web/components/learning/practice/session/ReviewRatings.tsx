'use client'

import Markdown from '@/components/common/MarkdownRenderer'
import { sanitizePracticeExplanation } from '@/lib/practice-source-clean'
import { SubjectiveRubricGradeCard } from '../SubjectiveRubricGradeCard'
import { Loader2 } from 'lucide-react'
import { RATINGS } from './turnStateMachine'
import { type PracticeTurnState } from './usePracticeTurn'

export function ReviewRatings({
  answer,
  busy,
  conflict,
  correct,
  pending,
  question,
  rate,
  reference,
  rubricGrade,
  showReference,
  submission,
  t,
  transferVerdict,
}: Pick<PracticeTurnState, 'answer' | 'busy' | 'conflict' | 'correct' | 'pending' | 'question' | 'rate' | 'reference' | 'rubricGrade' | 'showReference' | 'submission' | 't' | 'transferVerdict'>) {
  return (
    <>
      <div className="rounded-xl bg-muted/50 p-4">
        <p className="mb-3 flex flex-wrap items-center gap-2 text-sm font-semibold">
          {correct === null ? (
            <>
              <span
                data-practice-verdict="pending"
                className="rounded-full border border-dashed border-border px-2 py-0.5 text-xs font-medium"
              >
                {t('Pending confirmation')}
              </span>
              {t('Compare your answer with the reference')}
            </>
          ) : correct ? (
            t('Correct')
          ) : (
            t('Needs another try')
          )}
        </p>
        <div className="text-sm">
          {!reference ? <button type="button" disabled={busy} onClick={() => void showReference()} className="rounded-lg border border-border px-3 py-2 hover:bg-muted disabled:opacity-50">{t('View reference answer')}</button> : <Markdown
            learningTextSize={16}
            content={
              reference?.correct_answer ||
              t(
                'No reference answer was saved. Use the original source to check your work.'
              )
            }
          />}
          {reference?.explanation ? (() => {
            const { body, sourceLabel } = sanitizePracticeExplanation(reference.explanation)
            return (
              <div className="mt-3 border-t border-border pt-3">
                {body ? <Markdown learningTextSize={16} content={body} /> : null}
                {sourceLabel ? (
                  <p
                    data-testid="practice-clean-source-footer"
                    className="mt-2.5 text-xs text-muted-foreground"
                  >
                    {t('Source: {{source}}', { source: sourceLabel })}
                  </p>
                ) : null}
              </div>
            )
          })() : null}
        </div>
      </div>
      {rubricGrade && <SubjectiveRubricGradeCard result={rubricGrade} />}
      {/* Primary FSRS Rating / Next Row always immediately follows the Reference Answer */}
      {correct !== null ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-muted-foreground">
            {correct && transferVerdict !== 'illusion_caught'
              ? t(
                  'Mastered questions leave this round and return when your next review is due.'
                )
              : t('Practice again this round')}
          </p>
          {correct && transferVerdict !== 'illusion_caught' ? (
            <div className="flex flex-wrap items-center gap-2" data-testid="objective-fsrs-rating-group">
              <button
                type="button"
                data-liquid-control="button"
                data-practice-rating-idx={1}
                data-testid="objective-rate-hard"
                disabled={busy || conflict}
                onClick={() => void rate('hard', false, true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-background px-3 py-2 text-xs font-medium text-foreground transition hover:border-warning/50 hover:bg-warning-surface disabled:opacity-40"
              >
                <span>{t('Hard')}</span>
                <kbd className="hidden rounded border border-border/80 bg-muted/60 px-1 py-0.5 font-mono text-[10px] text-muted-foreground sm:inline-block">
                  2
                </kbd>
              </button>
              <button
                type="button"
                data-liquid-control="primary"
                data-practice-enter-target="true"
                data-practice-rating-idx={2}
                disabled={busy || conflict}
                onClick={() => void rate('good')}
                className="inline-flex items-center gap-1.5 rounded-xl bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-40"
              >
                <span>{t('Mastered · Next question')}</span>
              </button>
              <button
                type="button"
                data-liquid-control="button"
                data-practice-rating-idx={3}
                data-testid="objective-rate-easy"
                disabled={busy || conflict}
                onClick={() => void rate('easy', false, true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-background px-3 py-2 text-xs font-medium text-foreground transition hover:border-success/50 hover:bg-success-surface disabled:opacity-40"
              >
                <span>{t('Easy')}</span>
                <kbd className="hidden rounded border border-border/80 bg-muted/60 px-1 py-0.5 font-mono text-[10px] text-muted-foreground sm:inline-block">
                  4
                </kbd>
              </button>
            </div>
          ) : (
            <button
              type="button"
              data-liquid-control="primary"
              data-practice-enter-target="true"
              data-practice-rating-idx={0}
              disabled={busy || conflict}
              onClick={() => void rate('again')}
              className="rounded-xl bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-40"
            >
              {transferVerdict === 'illusion_caught'
                ? t('closedLoop.illusionForcedRetry')
                : t('Practice again')}
            </button>
          )}
        </div>
      ) : (
        <div>
          <h3 className="text-sm font-medium">{t('How well did you remember?')}</h3>
          <p className="mt-1 text-xs text-muted-foreground">
            {t(
              'Mastered questions leave this round and return when your next review is due.'
            )}
          </p>
          <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {RATINGS.map((rating, ratingIdx) => (
              <button
                key={rating.value}
                data-liquid-control="button"
                data-practice-rating-idx={ratingIdx}
                aria-label={`${t(rating.label)} ${t(rating.description)}`}
                type="button"
                disabled={
                  busy ||
                  conflict ||
                  (!!submission.current && submission.current.rating !== rating.value)
                }
                onClick={() => void rate(rating.value, false, true)}
                className="rounded-xl border border-border p-3 text-left transition hover:border-primary hover:bg-primary/5 disabled:cursor-not-allowed disabled:opacity-35"
              >
                <span className="flex items-center justify-between gap-1.5">
                  <span className="text-sm font-semibold">{t(rating.label)}</span>
                  <kbd
                    aria-hidden="true"
                    className="hidden rounded border border-border/80 bg-muted/60 px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-muted-foreground sm:inline-block"
                  >
                    {ratingIdx + 1}
                  </kbd>
                </span>
                <span className="mt-1 block text-xs text-muted-foreground">
                  {t(rating.description)}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
      {busy && (
        <p role="status" className="flex items-center gap-2 text-sm">
          <Loader2 size={15} className="animate-spin" />
          {t('Saving review…')}
        </p>
      )}
    </>
  )
}
