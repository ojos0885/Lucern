'use client'

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, CheckCircle2, Lock, ShieldCheck, Unlock } from 'lucide-react'
import { getPracticeTriadLock } from '@/lib/practice-api'
import { useFeedbackPrefs, type TriadLockChallenge } from '@/lib/feedback-experience'
import { playFeedbackTone } from '@/lib/feedback-sound'
import { InlineMathText } from '@/shared/ui/InlineMathText'

export function TriadLockChallengeCard({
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
  const [challenge, setChallenge] = useState<TriadLockChallenge | null>(null)
  const [answers, setAnswers] = useState<Record<string, boolean>>({})
  const [loading, setLoading] = useState(false)
  const [rewarded, setRewarded] = useState(false)

  async function toggleChallenge() {
    if (challenge) {
      setChallenge(null)
      setAnswers({})
      return
    }
    setLoading(true)
    try {
      setChallenge(await getPracticeTriadLock(entryId, workspaceId))
    } catch {
      setChallenge(null)
    } finally {
      setLoading(false)
    }
  }

  function pickAnswer(itemId: string, nextValue: boolean) {
    const updated = { ...answers, [itemId]: nextValue }
    setAnswers(updated)
    if (!challenge) return
    const allNowAnswered = challenge.items.every(item => typeof updated[item.id] === 'boolean')
    const allNowMatched =
      allNowAnswered && challenge.items.every(item => updated[item.id] === item.expected)
    if (allNowMatched) {
      if (soundEnabled) playFeedbackTone('gate_clear', true)
      if (!rewarded) {
        setRewarded(true)
        onSolved?.({
          key: `triad_lock:${entryId}`,
          bonus: 25,
          label: t('Triad lock cleared'),
        })
      }
    } else if (allNowAnswered && soundEnabled) {
      playFeedbackTone('miss', true)
    }
  }

  const allAnswered =
    challenge !== null && challenge.items.every(item => typeof answers[item.id] === 'boolean')
  const allMatched =
    allAnswered && challenge!.items.every(item => answers[item.id] === item.expected)
  const matchedCount =
    challenge?.items.filter(item => answers[item.id] === item.expected).length ?? 0
  const isDone = completed || rewarded || allMatched

  return (
    <div className="inline-block">
      <button
        type="button"
        disabled={loading}
        onClick={() => void toggleChallenge()}
        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 ${
          isDone
            ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
            : 'border-border bg-card text-foreground hover:bg-muted'
        }`}
      >
        <Lock className="size-3.5" />
        <span>{challenge ? t('Hide triad lock') : t('Triad lock')}</span>
        {isDone && <CheckCircle2 className="size-3.5 shrink-0" />}
      </button>

      {challenge && (
        <div
          data-testid="triad-lock-card"
          className="mt-3 rounded-2xl border border-border bg-card p-4 text-xs shadow-sm"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-semibold text-foreground">
              <InlineMathText text={challenge.title} inlineDisplayMath />
            </p>
            <div className="flex items-center gap-1.5" aria-label={t('Lock cylinder progress')}>
              {challenge.items.map((item, idx) => {
                const chosen = answers[item.id]
                const answered = typeof chosen === 'boolean'
                const ok = answered && chosen === item.expected
                return (
                  <span
                    key={item.id}
                    className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                      ok
                        ? 'border-emerald-500/50 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                        : answered
                          ? 'border-amber-500/50 bg-amber-500/10 text-amber-700 dark:text-amber-300'
                          : 'border-border bg-muted/30 text-muted-foreground'
                    }`}
                  >
                    {ok ? <Unlock className="size-2.5" /> : <Lock className="size-2.5" />}
                    <span>{idx + 1}</span>
                  </span>
                )
              })}
            </div>
          </div>

          <ul className="mt-3 space-y-2">
            {challenge.items.map(item => {
              const choice = answers[item.id]
              const hasChoice = typeof choice === 'boolean'
              const itemCorrect = hasChoice && choice === item.expected
              return (
                <li
                  key={item.id}
                  className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-2.5 transition-colors ${
                    itemCorrect
                      ? 'border-emerald-500/40 bg-emerald-500/5'
                      : hasChoice
                        ? 'border-amber-500/40 bg-amber-500/5'
                        : 'border-border/70 bg-muted/20'
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <span className="mr-1.5 inline-flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                      {itemCorrect && <Check className="size-2.5 text-emerald-600" />}
                      {item.tag}
                    </span>
                    <span className="leading-relaxed text-foreground">
                      <InlineMathText text={item.statement} inlineDisplayMath />
                    </span>
                  </div>
                  <div className="flex shrink-0 gap-1.5">
                    <button
                      type="button"
                      aria-pressed={choice === true}
                      onClick={() => pickAnswer(item.id, true)}
                      className={`rounded-full border px-2.5 py-1 transition-colors ${
                        choice === true
                          ? 'border-primary bg-primary/10 font-medium text-foreground'
                          : 'border-border hover:bg-muted'
                      }`}
                    >
                      {t('Holds')}
                    </button>
                    <button
                      type="button"
                      aria-pressed={choice === false}
                      onClick={() => pickAnswer(item.id, false)}
                      className={`rounded-full border px-2.5 py-1 transition-colors ${
                        choice === false
                          ? 'border-primary bg-primary/10 font-medium text-foreground'
                          : 'border-border hover:bg-muted'
                      }`}
                    >
                      {t('Fails')}
                    </button>
                  </div>
                </li>
              )
            })}
          </ul>
          {allAnswered && (
            <p
              className={`mt-3 flex items-center gap-1.5 rounded-xl border px-3 py-2 font-medium ${
                allMatched
                  ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                  : 'border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300'
              }`}
            >
              <ShieldCheck className="size-3.5 shrink-0" />
              {allMatched
                ? t('All three gates locked — true concept discrimination!')
                : t('{{matched}}/{{total}} gates aligned — check the highlighted condition above.', {
                    matched: matchedCount,
                    total: challenge.items.length,
                  })}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
