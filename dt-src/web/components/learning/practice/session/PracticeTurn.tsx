'use client'

import dynamic from 'next/dynamic'
import { Check, Loader2, Sparkles } from 'lucide-react'
import { AnswerDraftStatus } from '@/components/common/AnswerDraftStatus'
import { type PracticeTurnProps } from './sessionTypes'
import { usePracticeHotkeys } from './usePracticeHotkeys'
import { usePracticeTurn } from './usePracticeTurn'
import { QuestionPrompt } from './QuestionPrompt'
import { ChoiceAnswer } from './ChoiceAnswer'
import { WrittenAnswer } from './WrittenAnswer'
import { ReviewFeedback } from './ReviewFeedback'
import { ReviewRatings } from './ReviewRatings'
import { PracticeHintsAndSources } from './PracticeHintsAndSources'
import { CbmConfidenceBar } from './CbmConfidenceBar'

export function PracticeTurn(props: PracticeTurnProps) {
  const model = usePracticeTurn(props)
  usePracticeHotkeys(model)
  const { answer, busy, choices, confidence, conflict, correct, draft, entry, error, examMode, gradeWithRubric, handwrittenImg, isLastExamQuestion, onSkip, optimisticPhase, practiceStage, question, rate, reset, reveal, revealed, rubricBusy, setConfidence, submitExamTurn, t, undoNote } = model
  const cardVerdictTone = revealed
    ? correct === true
      ? 'border-[var(--success)]'
      : correct === false
        ? 'border-[var(--warning)]'
        : 'border-border'
    : 'border-border'
  return (
    <div
      className={`rounded-2xl border bg-card p-5 transition-[border-color] duration-short ease-standard motion-reduce:transition-none sm:p-8 ${cardVerdictTone}`}
      data-practice-stage={practiceStage}
      data-practice-verdict-tone={revealed ? (correct === true ? 'correct' : correct === false ? 'retry' : 'pending') : 'draft'}
    >
      {error && (
        <div role="alert" className="mb-4 rounded-lg bg-destructive/5 p-3 text-sm text-destructive">
          <p>{error}</p>
          {(conflict || !entry) && (
            <button type="button" onClick={reset} className="mt-2 underline">
              {t('Reload question')}
            </button>
          )}
        </div>
      )}
      {undoNote && (
        <p role="status" className="mb-4 rounded-lg bg-muted/50 p-3 text-sm">
          {undoNote}
        </p>
      )}
      {!entry ? (
        <p role="status" className="py-8 text-sm text-muted-foreground">
          {t('Loading…')}
        </p>
      ) : (
        <div className={examMode ? 'mx-auto max-w-2xl' : 'lg:grid lg:grid-cols-[minmax(0,1fr)_320px] lg:items-start lg:gap-7'}>
          <div className="min-w-0">
          <QuestionPrompt {...model} entry={entry} />
          {choices.length > 0 ? (
            <ChoiceAnswer {...model} />
          ) : (
            <WrittenAnswer {...model} />
          )}
          {!revealed && <AnswerDraftStatus {...draft} />}
          {!revealed && (
            <div className={answer.trim() || handwrittenImg ? 'mt-4' : 'mt-0'}>
              <CbmConfidenceBar
                value={confidence}
                onChange={setConfidence}
                disabled={busy || conflict}
                enableHotkeys={false}
                visible={Boolean(answer.trim() || handwrittenImg)}
                testIdPrefix="practice-cbm-confidence"
              />
            </div>
          )}
          {!revealed ? (
            examMode ? (
              <div className="mt-5 flex flex-wrap items-center justify-end gap-3">
                <button
                  type="button"
                  data-testid="exam-mode-submit-btn"
                  data-tactile="commit"
                  data-practice-enter-target="true"
                  disabled={busy || conflict}
                  onClick={() => void submitExamTurn()}
                  className="rounded-xl bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground disabled:opacity-50"
                >
                  {busy
                    ? t('Checking…')
                    : isLastExamQuestion
                      ? t('closedLoop.examModeFinish')
                      : t('closedLoop.examModeNext')}
                </button>
              </div>
            ) : (
            <div className="mt-5 flex flex-wrap items-center gap-3">
              <button
                type="button"
                data-liquid-control="primary"
                data-tactile="commit"
                data-practice-enter-target="true"
                disabled={busy}
                onClick={() => void reveal()}
                className="inline-flex items-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-50"
              >
                <span>{busy && !rubricBusy ? t('Checking…') : t('Check answer')}</span>
                <kbd
                  aria-hidden="true"
                  className="hidden rounded border border-primary-foreground/30 bg-primary-foreground/15 px-1.5 py-0.5 font-mono text-xs font-normal text-primary-foreground/90 sm:inline-block"
                >
                  ↵
                </kbd>
              </button>
              {choices.length === 0 && (
                <button
                  type="button"
                  data-testid="rubric-grade-btn"
                  disabled={busy || rubricBusy || (!answer.trim() && !handwrittenImg)}
                  onClick={() => void gradeWithRubric()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-primary/40 bg-primary/10 px-4 py-2.5 text-sm font-medium text-primary hover:bg-primary/15 disabled:opacity-45"
                >
                  {rubricBusy ? (
                    <Loader2 size={14} className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Sparkles size={14} aria-hidden="true" />
                  )}
                  <span>
                    {rubricBusy
                      ? t('closedLoop.rubricGrading')
                      : t('closedLoop.rubricGradeBtn')}
                  </span>
                </button>
              )}
              <button
                type="button"
                data-testid="practice-skip-familiar-btn"
                disabled={busy || conflict}
                onClick={() => void rate('good', true)}
                className="rounded-xl border border-border px-4 py-2.5 text-sm hover:bg-muted"
              >
                {t('closedLoop.skipMarkFamiliar')}
              </button>
              <button
                type="button"
                onClick={onSkip}
                disabled={busy}
                className="text-sm text-muted-foreground hover:underline"
              >
                {t('Skip for now')}
              </button>
            </div>
            )
          ) : (
            <div className="mt-6 space-y-5">
              <ReviewRatings
                {...model}
                canGoPrev={props.canGoPrev}
                onPrevCard={props.onPrevCard}
                onDeferCard={props.onDeferCard ?? props.onSkip}
                sessionCorrectCount={props.sessionCorrectCount}
                sessionIncorrectCount={props.sessionIncorrectCount}
              />
              <ReviewFeedback {...model} entry={entry} />
            </div>
          )}
          {!revealed && optimisticPhase === 'checking' && (
            <div
              role="status"
              data-testid="practice-optimistic-status"
              data-optimistic-state="checking"
              className="mt-3 flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2 text-xs text-[var(--muted-foreground)]"
            >
              <Loader2 size={13} className="animate-spin motion-reduce:animate-none text-[var(--primary)]" aria-hidden="true" />
              <span>{t('practice.optimisticChecking')}</span>
            </div>
          )}
          {/* Round 72 D2: Cross-card saved toast & Ctrl+Z undo bar live in PracticeSession */}
          </div>
          <PracticeHintsAndSources {...model} entry={entry} />
        </div>
      )}
    </div>
  )
}
