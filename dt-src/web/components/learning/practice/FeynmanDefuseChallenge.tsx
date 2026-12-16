'use client'

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { CheckCircle2, Flame, MessageSquareWarning } from 'lucide-react'
import { defuseFeynmanBomb } from '@/lib/practice-api'
import { useFeedbackPrefs, type FeynmanDefuseResult } from '@/lib/feedback-experience'
import { playFeedbackTone } from '@/lib/feedback-sound'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import { FeynmanTriggerButton } from '@/features/feynman/FeynmanTriggerButton'

const STARTERS_ZH = ['因为前提满足……所以……', '核心边界条件在于……', '如果反向代入极值则会……']
const STARTERS_EN = ['Because condition holds, ...', 'The boundary requires ...', 'Counterexample breaks when ...']

export function FeynmanDefuseCard({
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
  const { t, i18n } = useTranslation()
  const { soundEnabled } = useFeedbackPrefs()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<FeynmanDefuseResult | null>(null)
  const [rewarded, setRewarded] = useState(false)

  const starters = i18n.language?.toLowerCase().startsWith('zh') ? STARTERS_ZH : STARTERS_EN

  function insertStarter(snippet: string) {
    setText(prev => (prev.trim() ? `${prev.trim()} ${snippet}` : snippet))
  }

  async function submitDefuse() {
    if (busy || !text.trim()) return
    setBusy(true)
    try {
      const next = await defuseFeynmanBomb(
        entryId,
        { explanation: text, language: i18n.language },
        workspaceId,
      )
      setResult(next)
      if (next.defused) {
        if (soundEnabled) playFeedbackTone('insight', true)
        if (!rewarded) {
          setRewarded(true)
          onSolved?.({
            key: `feynman:${entryId}`,
            bonus: 30,
            label: t('Explanation verified'),
          })
        }
      } else if (soundEnabled) {
        playFeedbackTone('miss', true)
      }
    } catch {
      setResult(null)
    } finally {
      setBusy(false)
    }
  }

  const isDone = completed || rewarded || Boolean(result?.defused)

  return (
    <div className="inline-block">
      <div className="flex flex-wrap items-center gap-1.5">
      <button
        type="button"
        onClick={() => setOpen(v => !v)}
        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
          isDone
            ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
            : 'border-border bg-card text-foreground hover:bg-muted'
        }`}
      >
        <MessageSquareWarning className="size-3.5" />
        <span>{open ? t('Close teach-back') : t('Self-explain (Feynman)')}</span>
        {isDone && <CheckCircle2 className="size-3.5 shrink-0" />}
      </button>
      <FeynmanTriggerButton testId="feynman-defuse-rubric-btn" compact detail={{ conceptTitle: t('feynmanRubric.defaultMistakeConcept'), entryId, workspaceId, entrySource: 'feynman_defuse', onPromoted: () => { if (!rewarded) { setRewarded(true); onSolved?.({ key: `feynman:${entryId}`, bonus: 30, label: t('Explanation verified') }) } } }} />
      </div>

      {open && (
        <div
          data-testid="feynman-defuse-card"
          className="mt-3 rounded-2xl border border-border bg-card p-4 text-xs shadow-sm"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <p className="font-semibold text-foreground">
                {t('Explain why it works in your own words (Feynman check):')}
              </p>
            </div>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                result?.defused
                  ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
              }`}
            >
              <Flame className="size-3" />
              {result?.defused ? t('Verified') : t('Pending check')}
            </span>
          </div>

          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {starters.map(chip => (
              <button
                key={chip}
                type="button"
                onClick={() => insertStarter(chip)}
                className="rounded-full border border-border bg-muted/35 px-2.5 py-1 text-[11px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                + {chip}
              </button>
            ))}
          </div>

          <textarea
            value={text}
            onChange={e => setText(e.target.value)}
            rows={2}
            placeholder={t('E.g. Because condition X holds, therefore Y follows...')}
            className="mt-2.5 block w-full resize-y rounded-xl border border-border bg-background p-2.5 text-xs text-foreground outline-none focus:border-primary"
          />
          <button
            type="button"
            disabled={busy || !text.trim()}
            onClick={() => void submitDefuse()}
            className="mt-2.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            {busy ? t('Checking…') : t('Verify explanation')}
          </button>
          {result && (
            <p
              className={`mt-2.5 rounded-xl border px-3 py-2 leading-relaxed ${
                result.defused
                  ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                  : 'border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300'
              }`}
            >
              <InlineMathText text={result.feedback} inlineDisplayMath />
            </p>
          )}
        </div>
      )}
    </div>
  )
}
