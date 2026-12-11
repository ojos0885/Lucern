'use client'

import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { getPracticeEvidence, markPracticeMastery, type PracticeEvidence, type MasteryState } from '@/lib/practice-api'

const EVIDENCE_LABEL: Record<MasteryState, string> = {
  independent: 'Independent',
  pending: 'closedLoop.evidencePending',
  hinted: 'Used hints',
  revealed: 'Answer revealed',
  unmastered: 'Needs review',
  unattempted: 'Not attempted yet',
  self_marked: 'closedLoop.evidenceSelfMarked',
}

/**
 * T7 · what the answer record proves, shown next to the question.
 *
 * The badge is derived from the graded attempt (hints / reveal / correctness);
 * the manual "mastered" mark is a second, separate chip — a learner can mark a
 * page they already know without that overwriting what the last attempt showed.
 */
export function EvidenceBadge({ questionId, workspaceId }: { questionId: number; workspaceId?: string }) {
  const { t } = useTranslation()
  const [evidence, setEvidence] = useState<PracticeEvidence | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    void getPracticeEvidence(questionId, workspaceId)
      .then((row) => {
        if (active) setEvidence(row)
      })
      .catch(() => {
        /* the badge is an extra: a missing one must not block answering */
      })
    return () => {
      active = false
    }
  }, [questionId, workspaceId])

  async function toggleMark() {
    if (!evidence || busy) return
    setBusy(true)
    try {
      setEvidence(await markPracticeMastery(questionId, !evidence.self_marked_mastered, workspaceId))
    } catch {
      /* leave the badge as it was; the action is repeatable */
    } finally {
      setBusy(false)
    }
  }

  if (!evidence) return null
  const label = evidence.explanation_question
    ? t('Independent (explanation)')
    : t(EVIDENCE_LABEL[evidence.state])
  const detail =
    evidence.state === 'independent'
      ? evidence.explanation_question
        ? t('No hints · self-assessed')
        : t('No hints · {{count}} attempts', { count: evidence.attempts })
      : evidence.state === 'hinted'
        ? t('Hint level {{level}} · {{count}} attempts', {
            level: evidence.hint_level_used,
            count: evidence.attempts,
          })
        : evidence.state === 'revealed'
          ? t('Revealed before answering · not counted as independent')
          : evidence.state === 'unmastered'
            ? t('Last attempt was not correct')
            : evidence.state === 'pending'
              ? t('closedLoop.evidencePendingDetail')
              : evidence.state === 'self_marked'
                ? t('closedLoop.evidenceSelfMarkedDetail')
                : t('No graded attempt yet')
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2" data-mastery-evidence data-mastery-state={evidence.state}>
      <span className="rounded-full border border-border bg-muted/40 px-2 py-0.5 text-[11px] font-medium">
        {label}
      </span>
      <span className="text-[11px] text-muted-foreground" data-mastery-detail>{detail}</span>
      {evidence.self_marked_mastered ? (
        <button
          type="button"
          data-mastery-marked="true"
          disabled={busy}
          onClick={() => void toggleMark()}
          className="rounded-full border border-primary/40 bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary hover:bg-primary/20"
        >
          {t('Marked as mastered · undo')}
        </button>
      ) : (
        <button
          type="button"
          data-mastery-mark="true"
          disabled={busy}
          onClick={() => void toggleMark()}
          className="rounded-full border border-border px-2 py-0.5 text-[11px] text-muted-foreground hover:bg-muted"
        >
          {t('Mark as mastered')}
        </button>
      )}
    </div>
  )
}
