'use client'

import { useState } from 'react'
import { CheckCircle2, Loader2, RefreshCw, Sparkles, XCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { TransferVerifyResult } from '@/lib/closed-loop-api'
import { practiceModelErrorMessage } from '@/lib/practice-model-status'
import {
  splitInlineChoiceOptions,
  type AssessmentModality,
} from '@/lib/practice-source-clean'
import Markdown from '@/components/common/MarkdownRenderer'
import {
  requestIsomorphicVariant,
  type IsomorphicVariantResponse,
} from '@/lib/practice-api'

interface SymPyIsomorphicVariantPanelProps {
  entryId: number
  misconceptionCode?: string
  assessmentModality?: AssessmentModality
  language?: string
  onVerdictChange?: (verdict: TransferVerifyResult['verdict'] | null) => void
  workspaceId?: string
}

export function SymPyIsomorphicVariantPanel({
  entryId,
  misconceptionCode,
  assessmentModality,
  language = 'zh',
  workspaceId,
  onVerdictChange,
}: SymPyIsomorphicVariantPanelProps) {
  const { t } = useTranslation()
  const [variant, setVariant] = useState<
    Extract<IsomorphicVariantResponse, { status: 'ready' }> | null
  >(null)
  const [seedCounter, setSeedCounter] = useState(1)
  const [loading, setLoading] = useState(false)
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState('')

  const resolvedModality: AssessmentModality =
    (variant?.assessment_modality as AssessmentModality | undefined) ??
    assessmentModality ??
    'stem_symbolic'
  const isStemSymbolic = resolvedModality === 'stem_symbolic'

  const loadVariant = async (nextSeed: number) => {
    setLoading(true)
    setError('')
    try {
      const res = await requestIsomorphicVariant(
        entryId,
        {
          misconception_code: misconceptionCode || '',
          seed: `entry-${entryId}-v${nextSeed}`,
          language,
        },
        workspaceId,
      )
      if (res.status !== 'ready') {
        setError(t(practiceModelErrorMessage(res.status)))
        return
      }
      setVariant(res)
      setAnswer('')
      onVerdictChange?.(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  const checkVariant = async (explicitAnswer?: string) => {
    const candidateAnswer = (explicitAnswer ?? answer).trim()
    if (!variant || !candidateAnswer || loading) return
    setLoading(true)
    setError('')
    try {
      const res = await requestIsomorphicVariant(
        entryId,
        {
          misconception_code: variant.misconception_code,
          seed: `entry-${entryId}-v${seedCounter}`,
          language,
          variant_id: variant.variant_id,
          student_answer: candidateAnswer,
        },
        workspaceId,
      )
      if (res.status !== 'ready') {
        setError(t(practiceModelErrorMessage(res.status)))
        return
      }
      setVariant(res)
      if ('graded' in res) {
        onVerdictChange?.(res.graded.correct ? 'transfer_mastered' : 'still_blocked')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  if (!variant) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[color:var(--border)] bg-[color:var(--card)] px-4 py-3 text-xs">
        <div className="min-w-0">
          <p className="font-semibold text-[color:var(--foreground)]">
            {isStemSymbolic
              ? t('synergy.isomorphicTitleStem')
              : t('synergy.isomorphicTitleChoice')}
          </p>
          <p className="mt-0.5 text-xs text-[color:var(--muted-foreground)]">
            {isStemSymbolic
              ? t('synergy.isomorphicSubtitleStem')
              : t('synergy.isomorphicSubtitleChoice')}
          </p>
          {error && (
            <p role="alert" className="mt-1 text-xs text-[color:var(--danger-text)]">
              {error}
            </p>
          )}
        </div>
        <button
          type="button"
          data-testid="isomorphic-variant-trigger"
          disabled={loading}
          onClick={() => void loadVariant(seedCounter)}
          className="inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-lg bg-[color:var(--primary)] px-3.5 py-1.5 text-xs font-semibold text-[color:var(--primary-foreground)] transition-[opacity,background-color] duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[color:var(--ring)] disabled:opacity-50 motion-reduce:transition-none"
        >
          {loading ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />}
          <span>{t('synergy.isomorphicLaunchBtn')}</span>
        </button>
      </div>
    )
  }

  const parsed = splitInlineChoiceOptions(
    variant.question,
    (variant.options as Record<string, string> | undefined) ?? null,
  )
  const optionEntries = Object.entries(parsed.options)
  const isChoiceVariant = variant.question_mode === 'choice' || optionEntries.length >= 2
  const isSymbolicMode = isStemSymbolic && !isChoiceVariant
  const graded = 'graded' in variant ? variant.graded : undefined
  const selectedGradedOption =
    'selected_option' in variant && typeof variant.selected_option === 'string'
      ? variant.selected_option.toUpperCase()
      : answer.trim().toUpperCase()
  const wrongOptionReason =
    'wrong_option_reason' in variant && typeof variant.wrong_option_reason === 'string'
      ? variant.wrong_option_reason.trim()
      : ''
  const explanationText =
    'explanation' in variant && typeof variant.explanation === 'string'
      ? variant.explanation.trim()
      : ''
  const hintText = String(variant.hint || '').trim()

  const headerTitle =
    String(variant.misconception_tag || '').trim() ||
    (isSymbolicMode
      ? t('synergy.isomorphicTitleStem')
      : resolvedModality === 'concept_written'
        ? t('synergy.isomorphicTitleConcept')
        : t('synergy.isomorphicTitleChoice'))

  const verifierLabel =
    isSymbolicMode && variant.verification_badge === 'sympy'
      ? 'SymPy ✓'
      : t('synergy.isomorphicVerifierIndependent')

  const rerollLabel = isSymbolicMode
    ? t('synergy.isomorphicNextParams')
    : t('synergy.isomorphicNextVariant')

  const feedbackBody = graded
    ? graded.correct
      ? explanationText
      : wrongOptionReason || hintText
    : ''

  const wrongHeadline = (() => {
    if (!graded || graded.correct) return ''
    if (graded.matched_trap) {
      return t('synergy.isomorphicHitTrap')
    }
    if (isSymbolicMode) {
      return t('synergy.isomorphicMismatch')
    }
    if (isChoiceVariant && selectedGradedOption) {
      return t('synergy.isomorphicChoiceMismatchOption', {
        option: selectedGradedOption,
      })
    }
    if (isChoiceVariant) {
      return t('synergy.isomorphicChoiceMismatch')
    }
    return t('synergy.isomorphicConceptMismatch')
  })()

  return (
    <div
      data-testid="isomorphic-variant-card"
      data-modality={resolvedModality}
      data-question-mode={isChoiceVariant ? 'choice' : isStemSymbolic ? 'symbolic' : 'written'}
      className="space-y-3 rounded-xl border border-[color:var(--border)] bg-[color:var(--card)] p-4 text-xs"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <Sparkles size={14} className="shrink-0 text-[color:var(--primary)]" aria-hidden="true" />
          <span className="truncate text-sm font-semibold text-[color:var(--foreground)]">
            {headerTitle}
          </span>
          <span className="shrink-0 text-xs font-medium text-[color:var(--muted-foreground)]">
            · {verifierLabel}
          </span>
        </div>
        <button
          type="button"
          data-testid="isomorphic-variant-reroll"
          disabled={loading}
          onClick={() => {
            const next = seedCounter + 1
            setSeedCounter(next)
            void loadVariant(next)
          }}
          className="inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1 text-xs font-medium text-[var(--foreground-secondary)] transition-[background-color,border-color,color] duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:border-primary/50 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-50 motion-reduce:transition-none"
        >
          <RefreshCw size={11} className={loading ? 'animate-spin' : ''} aria-hidden="true" />
          <span>{rerollLabel}</span>
        </button>
      </div>

      {/* Question stem */}
      <div
        data-testid="isomorphic-variant-stem"
        className="rounded-lg border border-[color:var(--border)] bg-[color:var(--background)] px-3.5 py-3 text-sm leading-relaxed text-[color:var(--foreground)]"
      >
        <Markdown content={parsed.stem || variant.question} variant="compact" allowHtml={false} />
      </div>

      {/* Interactive answer surface: clickable A/B/C/D option cards for MCQ vs text input for symbolic/written */}
      {isChoiceVariant ? (
        <div className="space-y-2.5">
          <div
            role="radiogroup"
            aria-label={t('synergy.isomorphicOptionsAria')}
            data-testid="isomorphic-variant-options"
            className="space-y-2"
          >
            {optionEntries.map(([key, text], idx) => {
              const isSelected = answer.trim().toUpperCase() === key
              const isGradedChoice = Boolean(graded) && selectedGradedOption === key
              const toneClass = isGradedChoice
                ? graded?.correct
                  ? 'border-success bg-success-surface text-success-foreground'
                  : 'border-destructive/55 bg-warning-surface text-[var(--danger-text)]'
                : isSelected
                  ? 'border-primary bg-accent text-foreground'
                  : 'border-border bg-card text-foreground hover:border-primary/50 hover:bg-secondary/60'
              const badgeToneClass = isGradedChoice
                ? graded?.correct
                  ? 'bg-success text-primary-foreground'
                  : 'bg-destructive text-destructive-foreground'
                : isSelected
                  ? 'bg-primary text-primary-foreground'
                  : 'bg-secondary text-[var(--foreground-secondary)]'

              return (
                <button
                  key={key}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  data-testid={`isomorphic-option-${key}`}
                  disabled={loading}
                  onClick={() => {
                    setAnswer(key)
                    setError('')
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
                      e.preventDefault()
                      const nextKey = optionEntries[(idx + 1) % optionEntries.length]?.[0]
                      if (nextKey) {
                        setAnswer(nextKey)
                        setError('')
                        const nextEl = e.currentTarget.parentElement?.querySelector<HTMLButtonElement>(
                          `[data-testid="isomorphic-option-${nextKey}"]`,
                        )
                        nextEl?.focus()
                      }
                    } else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
                      e.preventDefault()
                      const prevKey =
                        optionEntries[(idx - 1 + optionEntries.length) % optionEntries.length]?.[0]
                      if (prevKey) {
                        setAnswer(prevKey)
                        setError('')
                        const prevEl = e.currentTarget.parentElement?.querySelector<HTMLButtonElement>(
                          `[data-testid="isomorphic-option-${prevKey}"]`,
                        )
                        prevEl?.focus()
                      }
                    }
                  }}
                  className={`flex min-h-[42px] w-full items-start gap-3 rounded-xl border px-3.5 py-2.5 text-left transition-[background-color,border-color,color,transform] duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] active:scale-[0.99] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[color:var(--ring)] disabled:opacity-50 motion-reduce:transition-none motion-reduce:transform-none ${toneClass}`}
                >
                  <span
                    className={`mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-md text-xs font-semibold tabular-nums transition-[background-color,color] duration-[var(--dt-duration-short)] ${badgeToneClass}`}
                  >
                    {key}
                  </span>
                  <span className="min-w-0 flex-1 text-sm leading-relaxed">
                    <Markdown content={text} variant="compact" allowHtml={false} />
                  </span>
                </button>
              )
            })}
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2 pt-0.5">
            <button
              type="button"
              data-testid="isomorphic-variant-submit"
              disabled={loading || !answer.trim()}
              onClick={() => void checkVariant()}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-[color:var(--primary)] px-4 py-1.5 text-xs font-semibold text-[color:var(--primary-foreground)] transition-[opacity,background-color] duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[color:var(--ring)] disabled:opacity-45 motion-reduce:transition-none"
            >
              {loading && <Loader2 size={13} className="animate-spin" />}
              <span>{t('synergy.isomorphicSubmitBtn')}</span>
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <input
            aria-label={isSymbolicMode ? t("synergy.isomorphicInputPlaceholder") : t("synergy.isomorphicConceptPlaceholder")}
            type="text"
            data-testid="isomorphic-variant-input"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing || e.keyCode === 229) return
              if (e.key === 'Enter') {
                e.preventDefault()
                void checkVariant()
              }
            }}
            placeholder={
              isSymbolicMode
                ? t('synergy.isomorphicInputPlaceholder')
                : t('synergy.isomorphicConceptPlaceholder')
            }
            className="h-9 min-w-[200px] flex-1 rounded-lg border border-[color:var(--border)] bg-[color:var(--background)] px-3 text-sm text-[color:var(--foreground)] placeholder:text-[color:var(--muted-foreground)] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[color:var(--ring)]"
          />
          <button
            type="button"
            data-testid="isomorphic-variant-submit"
            disabled={loading || !answer.trim()}
            onClick={() => void checkVariant()}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[color:var(--primary)] px-4 text-xs font-semibold text-[color:var(--primary-foreground)] transition-[opacity,background-color] duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[color:var(--ring)] disabled:opacity-45 motion-reduce:transition-none"
          >
            {loading && <Loader2 size={13} className="animate-spin" />}
            <span>{t('synergy.isomorphicSubmitBtn')}</span>
          </button>
        </div>
      )}

      {error && (
        <p role="alert" className="text-xs text-[color:var(--danger-text)]">
          {error}
        </p>
      )}

      {/* Modality-aware grading verdict — never renders a dangling empty colon */}
      {graded && (
        <div
          data-testid="isomorphic-variant-verdict"
          className={`rounded-xl border px-3.5 py-2.5 text-xs ${
            graded.correct
              ? 'border-success/35 bg-success-surface text-success-foreground'
              : 'border-warning/35 bg-warning-surface text-warning-foreground'
          }`}
        >
          <div className="flex items-start gap-2 font-semibold leading-relaxed">
            {graded.correct ? (
              <CheckCircle2 size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
            ) : (
              <XCircle
                size={14}
                className="mt-0.5 shrink-0 text-[color:var(--danger-text)]"
                aria-hidden="true"
              />
            )}
            <span>
              {graded.correct
                ? isSymbolicMode
                  ? t('synergy.isomorphicPassed')
                  : t('synergy.isomorphicChoicePassed')
                : wrongHeadline}
            </span>
          </div>
          {feedbackBody && (
            <div
              data-testid="isomorphic-variant-feedback-body"
              className="mt-1.5 pl-6 text-sm leading-relaxed text-[color:var(--foreground)] [&_p]:mb-0"
            >
              <Markdown content={feedbackBody} variant="compact" allowHtml={false} />
            </div>
          )}
        </div>
      )}
    </div>
  )
}
