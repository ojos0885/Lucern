'use client'

import Markdown from '@/components/common/MarkdownRenderer'
import { normalizeChemProseAndMath } from '@/lib/katex-config'
import { TargetedMicroRemediationCard } from '../TargetedMicroRemediationCard'
import { MathRecallField } from '@/components/common/math/MathRecallField'
import { isImeComposing } from '@/lib/ime'
import { practiceMarkdown } from '@/lib/practice-content'
import {
  inferClientAssessmentModality,
  type AssessmentModality,
} from '@/lib/practice-source-clean'
import { browserStorage } from '@/shared/storage'
import { gradeRecallDraft } from '@/lib/practice-api'
import { type PracticeTurnState } from './usePracticeTurn'

export function ChoiceAnswer({
  answer,
  assessmentModality,
  busy,
  changeAnswer,
  checkModality,
  choices,
  choicesHidden,
  choicesUnlocked,
  correct,
  draft,
  entry,
  examMode,
  id,
  multi,
  question,
  recallDraft,
  recallDraftResult,
  recallFirstMode,
  reveal,
  revealed,
  setChoicesUnlocked,
  setRecallDraft,
  setRecallDraftResult,
  setRecallFirstMode,
  t,
  workspaceId,
}: Pick<PracticeTurnState, 'answer' | 'busy' | 'changeAnswer' | 'checkModality' | 'choices' | 'choicesHidden' | 'choicesUnlocked' | 'correct' | 'draft' | 'entry' | 'examMode' | 'id' | 'multi' | 'recallDraft' | 'recallDraftResult' | 'recallFirstMode' | 'reveal' | 'revealed' | 'setChoicesUnlocked' | 'setRecallDraft' | 'setRecallDraftResult' | 'setRecallFirstMode' | 't' | 'workspaceId'> & {
  assessmentModality?: PracticeTurnState['assessmentModality']
  question?: PracticeTurnState['question']
}) {
  const resolvedModality: AssessmentModality =
    checkModality ??
    assessmentModality ??
    (question?.assessment_modality as AssessmentModality | undefined) ??
    inferClientAssessmentModality(entry)
  const isStemSymbolic = resolvedModality === 'stem_symbolic'
  const hasComplexChoice = choices.some(([, text]) => {
    const trimmed = text.trim()
    return (
      trimmed.length > 60 ||
      trimmed.includes('\n') ||
      /\$\$|\\\[|\\begin\{/.test(trimmed)
    )
  })
  const useTwoColGrid = !hasComplexChoice && choices.length >= 2 && choices.length <= 6
  const submitRecallDraft = () => {
    setChoicesUnlocked(true)
    if (recallDraft.trim()) {
      void gradeRecallDraft(id, recallDraft, workspaceId)
        .then(res => setRecallDraftResult(res))
        .catch(() => {})
    }
  }
  return (
    <>
      <div className="mt-5 space-y-3">
        {!revealed && !examMode && (
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <button
              type="button"
              data-testid="recall-first-toggle"
              aria-pressed={recallFirstMode}
              onClick={() => {
                const next = !recallFirstMode
                setRecallFirstMode(next)
                setChoicesUnlocked(!next)
                browserStorage.writeRaw('local', 'dt_recall_first_pref', next ? 'on' : 'off')
              }}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12.5px] font-medium transition-colors ${
                recallFirstMode
                  ? 'border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]'
                  : 'border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--foreground)]'
              }`}
            >
              <span>
                {recallFirstMode
                  ? t('closedLoop.recallFirstActive')
                  : t('closedLoop.recallFirstToggle')}
              </span>
            </button>
            {recallFirstMode && !choicesUnlocked && (
              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                {t('closedLoop.recallFirstHint')}
              </span>
            )}
          </div>
        )}
        {choicesHidden && !revealed ? (
          <div
            data-testid="recall-first-cloak"
            data-modality={resolvedModality}
            className="space-y-2.5 rounded-xl border border-primary/25 bg-primary/[0.03] p-3.5"
          >
            {isStemSymbolic ? (
              <MathRecallField
                testId="recall-first-input"
                multiline
                value={recallDraft}
                onChange={setRecallDraft}
                onSubmit={submitRecallDraft}
                placeholder={t('closedLoop.recallFirstPlaceholder')}
              />
            ) : (
              <textarea
                data-testid="recall-first-input"
                rows={3}
                value={recallDraft}
                onChange={e => setRecallDraft(e.target.value)}
                onKeyDown={e => {
                  if (isImeComposing(e)) return
                  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                    e.preventDefault()
                    submitRecallDraft()
                  }
                }}
                placeholder={t('closedLoop.recallFirstPlaceholder')}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
              />
            )}
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                {t('closedLoop.recallFirstBenefit')}
              </span>
              <button
                type="button"
                data-testid="recall-first-reveal-choices"
                onClick={() => {
                  setChoicesUnlocked(true)
                  if (recallDraft.trim()) {
                    void gradeRecallDraft(id, recallDraft, workspaceId)
                      .then(res => setRecallDraftResult(res))
                      .catch(() => {})
                  }
                }}
                className="rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-95"
              >
                {t('closedLoop.recallFirstRevealBtn')}
              </button>
            </div>
          </div>
        ) : (
          <>
            {recallDraftResult?.verdict === 'correct' && (
              <div
                data-testid="recall-draft-generative-badge"
                className="rounded-lg border border-success/35 bg-success-surface px-3 py-1.5 text-xs font-medium text-success-foreground"
              >
                {t('closedLoop.recallDraftCorrectBadge')}
              </div>
            )}
            {recallDraftResult?.verdict === 'distractor' && (
              <div
                data-testid="recall-draft-misconception-banner"
                className="space-y-2 rounded-xl border border-warning/40 bg-warning-surface p-3 text-xs"
              >
                <p className="font-semibold text-warning-foreground">
                  {t('closedLoop.recallDraftMisconceptionBanner', {
                    key: recallDraftResult.matched_key || '',
                  })}
                  {recallDraftResult.misconception_tag
                    ? ` · ${recallDraftResult.misconception_tag}`
                    : ''}
                </p>
                <TargetedMicroRemediationCard
                  entryId={id}
                  wrongAnswer={recallDraftResult.matched_key || recallDraft}
                  autoStart
                />
              </div>
            )}
            <fieldset
              disabled={revealed || busy}
              data-choice-layout={useTwoColGrid ? 'grid-2x2' : 'stack'}
              className={
                useTwoColGrid
                  ? 'grid grid-cols-1 gap-2.5 sm:grid-cols-2'
                  : 'grid grid-cols-1 gap-2.5'
              }
            >
            <legend className="sr-only">{t('Your answer')}</legend>
            {choices.map(([key, text], choiceIdx) => {
              const selected = multi ? answer.split(',').includes(key) : answer === key
              return (
                <label
                  key={key}
                  data-liquid-control="button"
                  data-practice-choice-idx={choiceIdx}
                  className={`flex min-h-[48px] cursor-pointer items-start gap-3 rounded-[var(--dt-radius-xl)] border p-3.5 text-[14px] leading-[22px] transition-[border-color,background-color] duration-150 motion-reduce:transition-none ${
                    selected
                      ? 'border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]'
                      : 'border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--ring)] hover:bg-[var(--secondary)]'
                  }`}
                >
                  <input
                    type={multi ? 'checkbox' : 'radio'}
                    name={`practice-${id}`}
                    checked={selected}
                    value={key}
                    onChange={() =>
                      changeAnswer(
                        multi
                          ? (selected
                              ? answer.split(',').filter(value => value !== key)
                              : [...answer.split(',').filter(Boolean), key]
                            )
                              .sort()
                              .join(',')
                          : key
                      )
                    }
                    className="mt-1 accent-[var(--primary)]"
                  />
                  <span className="font-semibold text-[var(--foreground)]">{key}</span>
                  <div className="min-w-0 flex-1">
                    <Markdown learningTextSize={16} content={normalizeChemProseAndMath(practiceMarkdown(text))} allowHtml={false} />
                  </div>
                  {choiceIdx < 9 && (
                    <kbd
                      aria-hidden="true"
                      className="mt-0.5 hidden shrink-0 rounded-[var(--dt-radius-xs)] border border-[var(--border)] bg-[var(--background)] px-1.5 py-0.5 font-sans text-[12.5px] font-medium tabular-nums text-[var(--muted-foreground)] sm:inline-block"
                    >
                      {choiceIdx + 1}
                    </kbd>
                  )}
                </label>
              )
            })}
          </fieldset>
          </>
        )}
      </div>
    </>
  )
}
