'use client'

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import Markdown from '@/components/common/MarkdownRenderer'
import { sanitizePracticeExplanation } from '@/lib/practice-source-clean'
import { SubjectiveRubricGradeCard } from '../SubjectiveRubricGradeCard'
import { CheckCircle2, ChevronLeft, Loader2, PenLine, RotateCcw } from 'lucide-react'
import { InlineScratchpadDrawer, type ScratchpadDraftPayload } from './InlineScratchpadDrawer'
import { RATINGS } from './turnStateMachine'
import { type PracticeTurnState } from './usePracticeTurn'

export interface ReviewRatingsFlowBarProps {
  onPrevCard?: () => void
  canGoPrev?: boolean
  onPrimaryAction?: () => void
  onDeferCard?: () => void
  sessionCorrectCount?: number
  sessionIncorrectCount?: number
  scratchpadCardId?: string | number
  defaultScratchpadOpen?: boolean
  onScratchpadChange?: (payload: ScratchpadDraftPayload) => void
}

export function ReviewRatings({
  answer,
  busy,
  canGoPrev,
  conflict,
  correct,
  defaultScratchpadOpen = false,
  onDeferCard,
  onPrevCard,
  onPrimaryAction,
  onScratchpadChange,
  optimisticRating = null,
  pending,
  question,
  rate,
  reference,
  retryWrongAnswer,
  rubricGrade,
  scratchpadCardId,
  sessionCorrectCount,
  sessionIncorrectCount,
  showReference,
  spoilerRevealed = true,
  submission,
  t,
  transferVerdict,
}: Pick<
  PracticeTurnState,
  | 'answer'
  | 'busy'
  | 'conflict'
  | 'correct'
  | 'pending'
  | 'question'
  | 'rate'
  | 'reference'
  | 'rubricGrade'
  | 'showReference'
  | 'submission'
  | 't'
  | 'transferVerdict'
> &
  Partial<
    Pick<
      PracticeTurnState,
      'optimisticRating' | 'retryWrongAnswer' | 'spoilerRevealed'
    >
  > &
  ReviewRatingsFlowBarProps) {
  const { i18n } = useTranslation()
  const isEn = (i18n?.resolvedLanguage ?? i18n?.language ?? 'zh').toLowerCase().startsWith('en')
  const [scratchpadOpen, setScratchpadOpen] = useState(defaultScratchpadOpen)

  const resolvedCardId = scratchpadCardId ?? question?.entry?.id ?? 'active'
  const displayCorrectCount =
    typeof sessionCorrectCount === 'number' && Number.isFinite(sessionCorrectCount)
      ? Math.max(0, Math.floor(sessionCorrectCount))
      : correct === true
        ? 1
        : 0
  const displayIncorrectCount =
    typeof sessionIncorrectCount === 'number' && Number.isFinite(sessionIncorrectCount)
      ? Math.max(0, Math.floor(sessionIncorrectCount))
      : correct === false
        ? 1
        : 0

  const isWrongNonSpoiler = correct === false && !spoilerRevealed && Boolean(retryWrongAnswer)
  const showReferenceBody = Boolean(reference) && (correct !== false || spoilerRevealed)
  const panelToneClass =
    correct === true
      ? 'border-[var(--success)] bg-[var(--success-surface)]'
      : correct === false
        ? 'border-[var(--warning)] bg-[var(--warning-surface)]'
        : 'border-[var(--border)] bg-muted/50'

  const handleMinimalPrimary = () => {
    if (onPrimaryAction) {
      onPrimaryAction()
      return
    }
    if (!showReferenceBody) {
      void showReference()
      return
    }
    if (correct !== false && transferVerdict !== 'illusion_caught') {
      void rate('good', false, correct === null)
      return
    }
    void rate('again', false, correct === null)
  }

  const handleMinimalDefer = () => {
    if (onDeferCard) {
      onDeferCard()
      return
    }
    void rate('again')
  }

  const isPrevDisabled = busy || !onPrevCard || canGoPrev === false
  const isPrimaryDisabled = busy || conflict || (!onPrimaryAction && showReferenceBody && Boolean(submission.current))
  const isDeferDisabled = busy || conflict || (!onDeferCard && Boolean(submission.current))

  return (
    <>
      <div
        data-testid="practice-verdict-panel"
        data-verdict={correct === true ? 'correct' : correct === false ? 'retry' : 'pending'}
        className={`rounded-xl border p-4 transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none ${panelToneClass}`}
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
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
              <span className="inline-flex items-center gap-1.5 text-[var(--success-foreground)]">
                <CheckCircle2 size={16} aria-hidden="true" className="text-[var(--success)]" />
                <span>{t('Correct')}</span>
              </span>
            ) : (
              <span className="text-[var(--warning-foreground)]">
                {t('Needs another try')}
              </span>
            )}
          </p>
          {correct === true ? (
            <span
              data-testid="practice-correct-progress-pill"
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--success)] bg-[var(--card)] px-2.5 py-0.5 text-xs font-medium text-[var(--success-foreground)]"
            >
              {t('practice.progressAdvanceBadge')}
            </span>
          ) : null}
        </div>
        {correct === true ? (
          <div
            aria-hidden="true"
            className="mb-3 h-1 w-full overflow-hidden rounded-full bg-[var(--card)]"
          >
            <div className="h-full w-full rounded-full bg-[var(--success)] transition-[width] duration-medium ease-standard motion-reduce:transition-none" />
          </div>
        ) : null}
        <div className="text-sm">
          {!showReferenceBody ? (
            <div className="flex flex-wrap items-center gap-2">
              {isWrongNonSpoiler ? (
                <button
                  type="button"
                  data-testid="practice-try-again-btn"
                  data-liquid-control="button"
                  data-tactile="commit"
                  data-tactile-tone="warning"
                  disabled={busy}
                  onClick={retryWrongAnswer}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--warning)] bg-[var(--card)] px-3.5 py-2 text-xs font-semibold text-[var(--warning-foreground)] hover:bg-[var(--background)] disabled:opacity-50"
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  <span>{t('practice.tryAgainBtn')}</span>
                </button>
              ) : null}
              <button
                type="button"
                data-liquid-control="button"
                data-tactile="commit"
                data-tactile-tone="surface"
                disabled={busy}
                onClick={() => void showReference()}
                className="rounded-lg border border-border bg-[var(--card)] px-3 py-2 text-xs font-medium text-[var(--foreground)] hover:bg-muted disabled:opacity-50"
              >
                {t('View reference answer')}
              </button>
            </div>
          ) : (
            <Markdown
              learningTextSize={16}
              content={
                reference?.correct_answer ||
                t(
                  'No reference answer was saved. Use the original source to check your work.'
                )
              }
            />
          )}
          {showReferenceBody && reference?.explanation ? (() => {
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
                data-tactile="commit"
                data-tactile-tone="surface"
                data-practice-rating-idx={1}
                data-optimistic-selected={optimisticRating === 'hard' ? 'true' : undefined}
                data-testid="objective-rate-hard"
                disabled={busy || conflict}
                onClick={() => void rate('hard', false, true)}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium hover:border-warning/50 hover:bg-warning-surface ${
                  optimisticRating === 'hard'
                    ? 'border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)] disabled:opacity-90'
                    : 'border-border bg-background text-foreground disabled:opacity-40'
                }`}
              >
                <span>{t('Hard')}</span>
                <kbd className="hidden rounded border border-border/80 bg-muted/60 px-1 py-0.5 font-mono text-xs text-muted-foreground sm:inline-block">
                  2
                </kbd>
              </button>
              <button
                type="button"
                data-liquid-control="primary"
                data-tactile="commit"
                data-tactile-tone="success"
                data-practice-enter-target="true"
                data-practice-rating-idx={2}
                data-optimistic-selected={optimisticRating === 'good' ? 'true' : undefined}
                disabled={busy || conflict}
                onClick={() => void rate('good')}
                className={`inline-flex items-center gap-1.5 rounded-xl bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground ${
                  optimisticRating === 'good' ? 'disabled:opacity-90' : 'disabled:opacity-40'
                }`}
              >
                <span>{t('Mastered · Next question')}</span>
                <kbd
                  aria-hidden="true"
                  className="hidden rounded border border-primary-foreground/30 bg-primary-foreground/15 px-1.5 py-0.5 font-mono text-xs text-primary-foreground/90 sm:inline-block"
                >
                  3
                </kbd>
              </button>
              <button
                type="button"
                data-liquid-control="button"
                data-tactile="commit"
                data-tactile-tone="surface"
                data-practice-rating-idx={3}
                data-optimistic-selected={optimisticRating === 'easy' ? 'true' : undefined}
                data-testid="objective-rate-easy"
                disabled={busy || conflict}
                onClick={() => void rate('easy', false, true)}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium hover:border-success/50 hover:bg-success-surface ${
                  optimisticRating === 'easy'
                    ? 'border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)] disabled:opacity-90'
                    : 'border-border bg-background text-foreground disabled:opacity-40'
                }`}
              >
                <span>{t('Easy')}</span>
                <kbd className="hidden rounded border border-border/80 bg-muted/60 px-1 py-0.5 font-mono text-xs text-muted-foreground sm:inline-block">
                  4
                </kbd>
              </button>
            </div>
          ) : (
            <button
              type="button"
              data-liquid-control="primary"
              data-tactile="commit"
              data-practice-enter-target="true"
              data-practice-rating-idx={0}
              data-optimistic-selected={optimisticRating === 'again' ? 'true' : undefined}
              disabled={busy || conflict}
              onClick={() => void rate('again')}
              className={`rounded-xl bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground ${
                optimisticRating === 'again' ? 'disabled:opacity-90' : 'disabled:opacity-40'
              }`}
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
                data-tactile="commit"
                data-tactile-tone="surface"
                data-practice-rating-idx={ratingIdx}
                data-optimistic-selected={optimisticRating === rating.value ? 'true' : undefined}
                aria-label={`${t(rating.label)} ${t(rating.description)}`}
                type="button"
                disabled={
                  busy ||
                  conflict ||
                  (!!submission.current && submission.current.rating !== rating.value)
                }
                onClick={() => void rate(rating.value, false, true)}
                className={`rounded-xl border p-3 text-left hover:border-primary hover:bg-primary/5 disabled:cursor-not-allowed ${
                  optimisticRating === rating.value
                    ? 'border-[var(--primary)] bg-[var(--accent)] disabled:opacity-90'
                    : 'border-border disabled:opacity-35'
                }`}
              >
                <span className="flex items-center justify-between gap-1.5">
                  <span className="text-sm font-semibold">{t(rating.label)}</span>
                  <kbd
                    aria-hidden="true"
                    className="hidden rounded border border-border/80 bg-muted/60 px-1.5 py-0.5 text-xs font-medium tabular-nums text-muted-foreground sm:inline-block"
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
      {/* Boost #7C: Collapsible resizable inline calculation scratchpad drawer */}
      <InlineScratchpadDrawer
        cardId={resolvedCardId}
        open={scratchpadOpen}
        onOpenChange={setScratchpadOpen}
        onDraftChange={onScratchpadChange}
      />

      {/* Boost #7C: Minimalist 3-segment footer bar + lightweight ✓/✗ score slot + scratchpad toggle */}
      <div
        data-testid="review-minimal-bottom-bar"
        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-secondary/60 px-3 py-2"
      >
        <div
          role="group"
          aria-label={t('boost7c.reviewBar.actionsAria', {
            defaultValue: isEn ? 'Review quick actions' : '复习快捷操作条',
          })}
          className="inline-flex flex-wrap items-center gap-1.5"
        >
          <button
            type="button"
            data-testid="review-bar-prev-btn"
            disabled={isPrevDisabled}
            onClick={() => onPrevCard?.()}
            className="inline-flex min-h-8 items-center gap-1 rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors duration-short hover:bg-muted motion-reduce:transition-none disabled:opacity-45"
          >
            <ChevronLeft size={13} aria-hidden="true" />
            <span>
              {t('boost7c.reviewBar.prevCard', {
                defaultValue: isEn ? 'Previous' : '上一张',
              })}
            </span>
          </button>

          <button
            type="button"
            data-testid="review-bar-primary-btn"
            disabled={isPrimaryDisabled}
            onClick={handleMinimalPrimary}
            className={`inline-flex min-h-8 items-center gap-1 rounded-lg px-3 py-1 text-xs font-medium transition-colors duration-short motion-reduce:transition-none disabled:opacity-45 ${
              showReferenceBody
                ? 'border border-border bg-card text-foreground hover:bg-muted'
                : 'bg-primary text-primary-foreground hover:opacity-90'
            }`}
          >
            {!showReferenceBody
              ? t('boost7c.reviewBar.submitOrFlip', {
                  defaultValue: isEn ? 'Submit / Flip' : '提交 / 翻面',
                })
              : t('boost7c.reviewBar.confirmNext', {
                  defaultValue: isEn ? 'Submit / Next' : '提交 / 下一张',
                })}
          </button>

          <button
            type="button"
            data-testid="review-bar-defer-btn"
            disabled={isDeferDisabled}
            onClick={handleMinimalDefer}
            className="inline-flex min-h-8 items-center rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors duration-short hover:bg-muted hover:text-foreground motion-reduce:transition-none disabled:opacity-45"
          >
            {t('boost7c.reviewBar.deferLater', {
              defaultValue: isEn ? 'Answer later' : '稍后重答',
            })}
          </button>
        </div>

        <div className="flex items-center gap-2">
          <div
            data-testid="review-score-slot"
            role="img"
            aria-label={t('boost7c.reviewBar.scoreAria', {
              correct: displayCorrectCount,
              incorrect: displayIncorrectCount,
              defaultValue: isEn
                ? `Round score: ${displayCorrectCount} right, ${displayIncorrectCount} to retry`
                : `本轮计分：正确 ${displayCorrectCount}，待重答 ${displayIncorrectCount}`,
            })}
            className="inline-flex items-center gap-2 rounded-lg border border-border bg-card px-2.5 py-1 font-mono text-xs tabular-nums"
          >
            <span className="text-success-foreground">{`✓ ${displayCorrectCount}`}</span>
            <span aria-hidden="true" className="text-border">
              /
            </span>
            <span className="text-warning-foreground">{`✗ ${displayIncorrectCount}`}</span>
          </div>

          <button
            type="button"
            data-testid="review-scratchpad-toggle-btn"
            aria-expanded={scratchpadOpen}
            onClick={() => setScratchpadOpen((prev) => !prev)}
            className={`inline-flex min-h-8 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors duration-short motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
              scratchpadOpen
                ? 'border-primary bg-accent text-accent-foreground'
                : 'border-border bg-card text-foreground hover:bg-muted'
            }`}
          >
            <PenLine size={13} aria-hidden="true" />
            <span>
              {t('boost7c.reviewBar.scratchpadBtn', {
                defaultValue: isEn ? 'Scratchpad' : '草稿板',
              })}
            </span>
          </button>
        </div>
      </div>

      {busy && (
        <p role="status" className="flex items-center gap-2 text-sm">
          <Loader2 size={15} className="animate-spin motion-reduce:animate-none" />
          {t('Saving review…')}
        </p>
      )}
    </>
  )
}
