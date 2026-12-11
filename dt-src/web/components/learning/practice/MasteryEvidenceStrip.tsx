'use client'

import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { getEvidenceSummary, type EvidenceSummary } from '@/lib/practice-api'

/**
 * T7 · what the graded attempts prove, across the reviewed questions.
 *
 * Denominator is "questions with at least one graded attempt" — a question that
 * was never answered has no evidence either way. A revealed answer never counts
 * toward independent mastery, even if the learner then answered correctly.
 */
export function MasteryEvidenceStrip({ workspaceId }: { workspaceId?: string }) {
  const { t } = useTranslation()
  const [summary, setSummary] = useState<EvidenceSummary | null>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    let active = true
    void getEvidenceSummary(workspaceId)
      .then((row) => {
        if (active) setSummary(row)
      })
      .catch(() => {
        if (active) setError(true)
      })
    return () => {
      active = false
    }
  }, [workspaceId])

  if (error) return null
  if (!summary) {
    return (
      <div className="rounded-xl border border-border px-4 py-3 text-xs text-muted-foreground" role="status">
        {t('Loading mastery evidence…')}
      </div>
    )
  }
  const percent = (value: number) => `${Math.round(value * 100)}%`
  const rows: { key: string; count: number; label: string }[] = [
    { key: 'independent', count: summary.counts.independent ?? 0, label: t('Independent') },
    { key: 'hinted', count: summary.counts.hinted ?? 0, label: t('Used hints') },
    { key: 'revealed', count: summary.counts.revealed ?? 0, label: t('Answer revealed') },
  ]
  return (
    <section
      aria-label={t('Mastery evidence')}
      data-mastery-summary="true"
      data-denominator={summary.denominator}
      className="rounded-xl border border-border bg-card px-4 py-3"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        <span className="font-medium">{t('Mastery evidence')}</span>
        {rows.map((row) => (
          <span key={row.key} className="text-muted-foreground" data-mastery-rate={row.key}>
            {row.label} {percent(summary.rates[row.key] ?? 0)}{' '}
            <span className="tabular-nums">
              ({row.count}/{summary.denominator})
            </span>
          </span>
        ))}
        <span className="text-muted-foreground" data-mastery-rate="unmastered">
          {t('Needs review')} {summary.counts.unmastered ?? 0}
        </span>
      </div>
      <p className="mt-1 text-[11px] text-muted-foreground">
        {t('Revealed answers are not counted as independent mastery.')}
      </p>
    </section>
  )
}

export default MasteryEvidenceStrip
