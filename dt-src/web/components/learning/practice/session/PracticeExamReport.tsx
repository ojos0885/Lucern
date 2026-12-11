'use client'

import Markdown from '@/components/common/MarkdownRenderer'
import { practiceMarkdown } from '@/lib/practice-content'
import { Sparkles } from 'lucide-react'
import { type PracticeQueueState } from './usePracticeQueueController'
import { formatElapsedClock } from './PracticeSessionClock'

export function PracticeExamReport({
  backLabel,
  drillExamMisses,
  examFinalSec,
  examRecords,
  mode,
  onClose,
  t,
  toggleExamMode,
  total,
}: Pick<PracticeQueueState, 'backLabel' | 'drillExamMisses' | 'examFinalSec' | 'examRecords' | 'mode' | 'onClose' | 't' | 'toggleExamMode' | 'total'>) {
  return (
    <>
      <div
        data-testid="exam-mode-report"
        className="rounded-2xl border border-warning/35 bg-card p-6 sm:p-8"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-serif text-xl font-semibold text-foreground">
            {t('closedLoop.examModeResultTitle')}
          </h2>
          <span className="rounded-full bg-warning-surface px-3 py-1 font-mono text-xs font-semibold tabular-nums text-warning-foreground">
            {formatElapsedClock(examFinalSec)}
          </span>
        </div>
        <p className="mt-2 text-sm font-medium text-foreground">
          {(() => {
            const totalCount = examRecords.length || 1
            const okCount = examRecords.filter(r => r.correct === true).length
            return t('closedLoop.examModeResultSummary', {
              rate: Math.round((okCount / totalCount) * 100),
              correct: okCount,
              total: examRecords.length,
              time: formatElapsedClock(examFinalSec),
            })
          })()}
        </p>
        <ul className="mt-4 space-y-2 text-xs">
          {examRecords.map((rec, idx) => (
            <li
              key={`${rec.id}-${idx}`}
              className="flex items-center justify-between gap-3 rounded-xl border border-border bg-muted/20 px-3.5 py-2.5"
            >
              <span className="min-w-0 flex-1 truncate text-foreground [&_p]:inline">
                {idx + 1}.{' '}
                <Markdown
                  variant="compact"
                  allowHtml={false}
                  className="inline [&_p]:inline"
                  content={practiceMarkdown(rec.question)}
                />
              </span>
              <span
                className={`shrink-0 rounded-full px-2.5 py-0.5 font-semibold ${
                  rec.correct === true
                    ? 'bg-success-surface text-success-foreground'
                    : rec.correct === false
                      ? 'bg-destructive/15 text-destructive'
                      : 'bg-muted text-muted-foreground'
                }`}
              >
                {rec.correct === true
                  ? t('Correct')
                  : rec.correct === false
                    ? t('Needs another try')
                    : t('Pending confirmation')}
              </span>
            </li>
          ))}
        </ul>
        <div className="mt-5 space-y-3">
          {examRecords.some(r => r.persisted) && (
            <p
              data-testid="exam-mode-persisted-note"
              className="text-xs font-medium text-success-foreground"
            >
              {t('closedLoop.examModePersistedNote')}
            </p>
          )}
          <div className="flex flex-wrap gap-3">
            {(() => {
              const missedCount = new Set(
                examRecords.filter(r => r.correct === false).map(r => r.id)
              ).size
              if (missedCount <= 0) return null
              return (
                <button
                  type="button"
                  data-testid="exam-mode-drill-misses-btn"
                  onClick={drillExamMisses}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground transition-opacity hover:opacity-95"
                >
                  <Sparkles size={13} aria-hidden="true" />
                  <span>{t('closedLoop.examModeDrillMissesBtn', { count: missedCount })}</span>
                </button>
              )
            })()}
            <button
              type="button"
              onClick={toggleExamMode}
              className="rounded-xl border border-border px-4 py-2 text-xs font-medium text-foreground hover:bg-muted"
            >
              {t('closedLoop.examModeExit')}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-border bg-secondary px-5 py-2 text-xs font-medium text-foreground hover:bg-muted"
            >
              {backLabel ?? t('Back to practice')}
            </button>
          </div>
        </div>
      </div>
    </>
  )
}
