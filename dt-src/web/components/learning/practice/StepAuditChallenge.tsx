'use client'

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, CheckCircle2, RotateCcw, Scale, Sparkles, X } from 'lucide-react'
import { getPracticeStepAudit } from '@/lib/practice-api'
import { useFeedbackPrefs, type StepAuditChallenge } from '@/lib/feedback-experience'
import { playFeedbackTone } from '@/lib/feedback-sound'
import { InlineMathText } from '@/shared/ui/InlineMathText'

export function StepAuditChallengeCard({
  entryId,
  workspaceId,
  completed = false,
  onSolved,
}: {
  entryId: number
  workspaceId?: string
  completed?: boolean
  onSolved?: (reward: { key: string; bonus: number; label: string }) => void
}) {
  const { t } = useTranslation()
  const { soundEnabled } = useFeedbackPrefs()
  const [challenge, setChallenge] = useState<StepAuditChallenge | null>(null)
  const [loading, setLoading] = useState(false)
  const [verdict, setVerdict] = useState<'green' | 'red' | null>(null)
  const [checkedSteps, setCheckedSteps] = useState<number[]>([])
  const [rewarded, setRewarded] = useState(false)

  async function openAudit() {
    if (challenge) {
      setChallenge(null)
      setVerdict(null)
      setCheckedSteps([])
      return
    }
    setLoading(true)
    try {
      setChallenge(await getPracticeStepAudit(entryId, workspaceId))
    } catch {
      setChallenge(null)
    } finally {
      setLoading(false)
    }
  }

  function toggleStep(idx: number) {
    setCheckedSteps(prev => (prev.includes(idx) ? prev.filter(item => item !== idx) : [...prev, idx]))
  }

  function castStamp(next: 'green' | 'red') {
    setVerdict(next)
    if (!challenge) return
    const matched = next === challenge.expected_verdict
    if (matched) {
      if (soundEnabled) playFeedbackTone('hit', true)
      if (!rewarded) {
        setRewarded(true)
        onSolved?.({
          key: `step_audit:${entryId}`,
          bonus: 15,
          label: t('Step audit cleared'),
        })
      }
    } else if (soundEnabled) {
      playFeedbackTone('miss', true)
    }
  }

  const isCorrect = Boolean(challenge && verdict && verdict === challenge.expected_verdict)
  const isWrong = Boolean(challenge && verdict && verdict !== challenge.expected_verdict)
  const isDone = completed || rewarded || isCorrect

  return (
    <div className="inline-block">
      <button
        type="button"
        disabled={loading}
        onClick={() => void openAudit()}
        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 ${
          isDone
            ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
            : 'border-border bg-card text-foreground hover:bg-muted'
        }`}
      >
        <Scale className="size-3.5" />
        <span>{challenge ? t('Hide step audit') : t('Step audit check')}</span>
        {isDone && <CheckCircle2 className="size-3.5 shrink-0" />}
      </button>

      {challenge && (
        <div
          data-testid="step-audit-card"
          className="mt-3 rounded-2xl border border-border bg-card p-4 text-sm shadow-sm"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-semibold text-foreground">
              <InlineMathText text={challenge.title} inlineDisplayMath />
            </p>
            <span className="rounded-full bg-muted px-2.5 py-0.5 text-[11px] text-muted-foreground tabular-nums">
              {t('Steps checked {{done}}/{{total}}', {
                done: checkedSteps.length,
                total: challenge.steps.length,
              })}
            </span>
          </div>

          <ol className="mt-3 space-y-1.5 text-xs">
            {challenge.steps.map((step, idx) => {
              const checked = checkedSteps.includes(idx)
              return (
                <li key={idx}>
                  <button
                    type="button"
                    aria-pressed={checked}
                    onClick={() => toggleStep(idx)}
                    className={`flex w-full items-start gap-2 rounded-xl border px-3 py-2 text-left transition-colors ${
                      checked
                        ? 'border-primary/40 bg-primary/5 text-foreground'
                        : 'border-border/60 bg-muted/25 text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    <span className="mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-current text-[10px] font-semibold">
                      {checked ? <Check className="size-2.5" /> : idx + 1}
                    </span>
                    <span className="leading-relaxed">
                      <InlineMathText text={step} inlineDisplayMath />
                    </span>
                  </button>
                </li>
              )
            })}
          </ol>

          <p className="mt-3 rounded-xl bg-muted/45 px-3 py-2 text-xs font-medium text-foreground">
            <InlineMathText text={challenge.claim} inlineDisplayMath />
          </p>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button
              type="button"
              aria-pressed={verdict === 'green'}
              onClick={() => castStamp('green')}
              className={`inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
                verdict === 'green'
                  ? 'border-emerald-600 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  : 'border-border hover:bg-muted'
              }`}
            >
              <Check className="size-3.5" />
              {t('Stamp sound')}
            </button>
            <button
              type="button"
              aria-pressed={verdict === 'red'}
              onClick={() => castStamp('red')}
              className={`inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
                verdict === 'red'
                  ? 'border-rose-600 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                  : 'border-border hover:bg-muted'
              }`}
            >
              <X className="size-3.5" />
              {t('Stamp gap')}
            </button>
            {isWrong && (
              <button
                type="button"
                onClick={() => setVerdict(null)}
                className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <RotateCcw className="size-3" />
                {t('Re-check step')}
              </button>
            )}
          </div>

          {verdict && (
            <div
              className={`mt-3 rounded-xl border p-3 text-xs leading-relaxed ${
                isCorrect
                  ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200'
                  : 'border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-200'
              }`}
            >
              <p className="flex items-center gap-1.5 font-semibold">
                <Sparkles className="size-3.5 shrink-0" />
                {isCorrect
                  ? t('Accurate audit! +15 exploration momentum')
                  : t('Not quite — compare the highlight claim against the conditions above.')}
              </p>
              <p className="mt-1 opacity-90">
                <InlineMathText text={challenge.rationale} inlineDisplayMath />
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
