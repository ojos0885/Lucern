'use client'

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { BarChart3, Clock, RotateCcw, SlidersHorizontal, Sparkles, Target } from 'lucide-react'
import { randomUuid } from '@/lib/random-uuid'
import type { Scope } from './api'
import { studyError } from './core'
import type { ChapterWeight, DiagnosticReport, PlaybookAnchor } from './papers'
import { updateProgress, type PlanAdjustment } from './progress'

type Props = {
  scope: Scope
  weights: readonly ChapterWeight[]
  diagnostic?: DiagnosticReport | null
  activeChapterId: string
  adjustmentVersion: number
  activeAdjustment?: PlanAdjustment | null
  onSelectChapter: (chapterId: string) => void
  onJumpAnchor: (anchor: PlaybookAnchor) => void
  onPlanUpdated: () => void
}

export default function ChapterWeightBoard({
  scope,
  weights,
  diagnostic,
  activeChapterId,
  adjustmentVersion,
  activeAdjustment,
  onSelectChapter,
  onJumpAnchor,
  onPlanUpdated,
}: Props) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language.startsWith('zh') ? 'zh' : 'en'
  const [instruction, setInstruction] = useState('')
  const [preview, setPreview] = useState<PlanAdjustment | null>(null)
  const [syncedVersion, setSyncedVersion] = useState(adjustmentVersion)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const effectiveVersion = Math.max(adjustmentVersion, syncedVersion)

  async function runAdjustment(mode: 'preview' | 'apply' | 'reset') {
    if (mode !== 'reset' && !instruction.trim()) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const receipt = await updateProgress(scope, {
        request_id: randomUuid(),
        base_version: effectiveVersion,
        plan_adjustment:
          mode === 'reset'
            ? { reset: true, language: lang }
            : {
                instruction: instruction.trim(),
                language: lang,
                preview_only: mode === 'preview',
              },
      })
      if (mode === 'preview') {
        setPreview(receipt.plan_adjustment ?? null)
      } else {
        setSyncedVersion(prev => Math.max(prev, receipt.version ?? effectiveVersion + 1))
        setPreview(null)
        if (mode === 'apply') {
          setInstruction('')
          setNotice(receipt.plan_adjustment?.summary || t('v130Playbook.nlApplied'))
        } else {
          setNotice(t('v130Playbook.nlReset'))
        }
        onPlanUpdated()
      }
    } catch (reason) {
      setError(studyError(reason, 'v130Playbook.nlError'))
    } finally {
      setBusy(false)
    }
  }

  const maxShare = Math.max(...weights.map(w => w.mark_share ?? 0), 0.01)

  return (
    <section
      data-weight-board=""
      aria-label={t('v130Playbook.diagnosticTitle')}
      className="border-b border-border bg-card px-4 py-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <BarChart3 size={17} className="shrink-0 text-primary" aria-hidden />
          <h2 className="text-sm font-semibold text-foreground">
            {t('v130Playbook.diagnosticTitle')}
          </h2>
          {diagnostic && (diagnostic.total_scored_marks ?? 0) > 0 && (
            <span className="rounded-full bg-secondary px-2.5 py-0.5 text-xs font-medium text-secondary-foreground tabular-nums">
              {t('v130Playbook.totalMarks', { marks: diagnostic.total_scored_marks ?? 0 })}
            </span>
          )}
          {diagnostic && (
            <span className="study-meta text-xs">
              {t('v130Playbook.scoredSummary', {
                scored: diagnostic.scored_question_count,
                unscored: diagnostic.unscored_question_count,
              })}
            </span>
          )}
          {diagnostic?.days_budget != null && (
            <span className="inline-flex items-center gap-1 rounded-full bg-warning-surface px-2.5 py-0.5 text-xs font-medium text-warning-foreground tabular-nums">
              <Clock size={12} aria-hidden />
              {t('v130Playbook.nlDaysBudget', { days: diagnostic.days_budget })}
            </span>
          )}
          {activeAdjustment?.instruction && (
            <span className="inline-flex items-center gap-1 rounded-full bg-info-surface px-2.5 py-0.5 text-xs font-medium text-info-foreground">
              <Sparkles size={12} aria-hidden />
              {t('v130Playbook.nlActiveBadge')}
            </span>
          )}
        </div>
        {activeAdjustment?.instruction && (
          <button
            type="button"
            className="study-action text-xs"
            disabled={busy}
            onClick={() => void runAdjustment('reset')}
          >
            <RotateCcw size={14} aria-hidden />
            {t('v130Playbook.nlReset')}
          </button>
        )}
      </div>

      {diagnostic?.priority_summary && (
        <p className="mt-1.5 text-sm text-foreground">{diagnostic.priority_summary}</p>
      )}
      {diagnostic?.adjustment_note && (
        <p role="status" className="mt-1 text-xs font-medium text-primary">
          {diagnostic.adjustment_note}
        </p>
      )}

      {/* Chapter score weight bars */}
      <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {weights.map(ch => {
          const share = ch.mark_share ?? 0
          const pct = Math.round(share * 100)
          const barPct = Math.max(6, Math.round((share / maxShare) * 100))
          const selected = ch.chapter_id === activeChapterId
          const skipped = ch.status === 'skipped'
          const focused = ch.status === 'focus'
          const priority = ch.priority ?? 'medium'
          const allocatedMinutes = ch.allocated_minutes ?? 0
          return (
            <div
              key={ch.chapter_id}
              data-chapter-weight={ch.chapter_id}
              data-chapter-status={ch.status ?? 'normal'}
              className={
                selected
                  ? 'rounded-lg border border-primary bg-accent/50 p-2.5'
                  : 'rounded-lg border border-border bg-background p-2.5'
              }
            >
              <button
                type="button"
                className="w-full text-left"
                aria-pressed={selected}
                onClick={() => {
                  onSelectChapter(ch.chapter_id)
                  const topQ = ch.mother_questions?.[0]
                  if (topQ) {
                    onJumpAnchor({
                      material_id: topQ.material_id,
                      revision: topQ.revision,
                      version: topQ.version ?? 0,
                      item_id: topQ.item_id,
                      paper_title: topQ.paper_title,
                      year: topQ.year ?? null,
                      number: topQ.number,
                      page: topQ.page,
                      region_box: topQ.region_box ?? null,
                      marks: topQ.marks ?? null,
                      prompt_excerpt: topQ.prompt_excerpt ?? '',
                    })
                  }
                }}
              >
                <div className="flex items-start justify-between gap-2">
                  <span
                    className={
                      skipped
                        ? 'text-sm font-semibold text-muted-foreground line-through'
                        : 'text-sm font-semibold text-foreground'
                    }
                  >
                    {ch.label}
                  </span>
                  <span className="shrink-0 text-xs font-semibold text-primary tabular-nums">
                    {t('v130Playbook.chapterShare', { marks: ch.total_marks ?? 0, pct })}
                  </span>
                </div>
                <div className="playbook-weight-track mt-1.5" aria-hidden>
                  <div
                    className="playbook-weight-fill"
                    data-status={ch.status ?? 'normal'}
                    style={{ width: `${skipped ? 8 : barPct}%` }}
                  />
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="study-meta">
                    {t('v130Playbook.chapterFreq', {
                      count: ch.question_count ?? 0,
                      papers: ch.paper_occurrences ?? 0,
                    })}
                  </span>
                  <span
                    className={
                      focused
                        ? 'rounded-md bg-info-surface px-1.5 py-0.5 font-medium text-info-foreground'
                        : skipped
                          ? 'rounded-md bg-muted px-1.5 py-0.5 font-medium text-muted-foreground'
                          : priority === 'high'
                            ? 'rounded-md bg-warning-surface px-1.5 py-0.5 font-medium text-warning-foreground'
                            : 'rounded-md bg-secondary px-1.5 py-0.5 font-medium text-secondary-foreground'
                    }
                  >
                    {focused
                      ? t('v130Playbook.status.focus')
                      : skipped
                        ? t('v130Playbook.status.skipped')
                        : t(`v130Playbook.priority.${priority}`)}
                  </span>
                  {allocatedMinutes > 0 && (
                    <span className="study-meta ml-auto tabular-nums">
                      {t('v130Playbook.allocatedTime', {
                        minutes: allocatedMinutes,
                        days: ch.allocated_days ?? 0,
                      })}
                    </span>
                  )}
                </div>
              </button>
            </div>
          )
        })}
      </div>

      {/* Natural-language plan adjustment bar */}
      <form
        className="mt-2 rounded-lg border border-border bg-background p-2"
        onSubmit={e => {
          e.preventDefault()
          void runAdjustment('apply')
        }}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <SlidersHorizontal size={14} className="text-primary" aria-hidden />
            {t('v130Playbook.nlTitle')}
          </span>
          <div className="flex flex-wrap gap-1.5">
            {(['v130Playbook.nlChip1', 'v130Playbook.nlChip2'] as const).map(chipKey => (
              <button
                key={chipKey}
                type="button"
                className="rounded-full border border-border bg-card px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                disabled={busy}
                onClick={() => {
                  setInstruction(t(chipKey))
                  setPreview(null)
                  setError('')
                }}
              >
                {t(chipKey)}
              </button>
            ))}
          </div>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input
            type="text"
            className="study-field min-w-60 flex-1 text-sm"
            maxLength={600}
            aria-label={t('v130Playbook.nlAria')}
            placeholder={t('v130Playbook.nlPlaceholder')}
            value={instruction}
            disabled={busy}
            onChange={e => {
              setInstruction(e.target.value)
              setPreview(null)
              setError('')
            }}
          />
          <button
            type="button"
            className="study-action"
            disabled={busy || !instruction.trim()}
            onClick={() => void runAdjustment('preview')}
          >
            {t('v130Playbook.nlPreview')}
          </button>
          <button
            type="submit"
            className="study-primary"
            disabled={busy || !instruction.trim()}
          >
            <Target size={15} aria-hidden />
            {t(busy ? 'v130Playbook.nlApplying' : 'v130Playbook.nlApply')}
          </button>
        </div>
        {error && (
          <p role="alert" className="mt-2 text-xs font-medium text-danger-text">
            {t(error)}
          </p>
        )}
        {notice && (
          <p role="status" className="mt-2 text-xs font-medium text-success-foreground">
            {notice}
          </p>
        )}
        {preview && (
          <div
            data-nl-preview=""
            className="mt-2 rounded-md border border-primary/40 bg-card p-2.5 text-xs"
          >
            <p className="font-semibold text-foreground">{t('v130Playbook.nlPreviewHeading')}</p>
            <p className="mt-1 text-muted-foreground">{preview.summary}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {(preview.chapter_plan ?? []).map(row => (
                <span
                  key={row.chapter_id}
                  className={
                    row.status === 'focus'
                      ? 'rounded-md bg-info-surface px-2 py-0.5 font-medium text-info-foreground'
                      : row.status === 'skipped'
                        ? 'rounded-md bg-muted px-2 py-0.5 text-muted-foreground line-through'
                        : 'rounded-md bg-secondary px-2 py-0.5 text-secondary-foreground'
                  }
                >
                  {row.label}
                  {(row.allocated_minutes ?? 0) > 0 ? ` · ${row.allocated_minutes ?? 0}m` : ''}
                </span>
              ))}
            </div>
          </div>
        )}
      </form>
    </section>
  )
}
