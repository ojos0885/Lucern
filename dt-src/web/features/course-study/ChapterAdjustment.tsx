'use client'

import { useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronDown } from 'lucide-react'
import {
  parseNaturalPlanCommand,
  parseOmission,
  previewNaturalPlan,
  previewOmission,
} from './chapters'
import { sourceId, type Task } from './progress'
import { questionLabel } from './attempts'
import type { Origin } from './papers'

export type NaturalPlanApply = {
  instruction: string
  nextChecked: Set<string>
  ordered: Task[]
  daysLimit?: number
  dailyMinutes?: number
}

type Props = {
  text: string
  setText: (value: string) => void
  selected: readonly Task[]
  allRows?: readonly Task[]
  origins: ReadonlyMap<string, Origin>
  files: ReadonlyMap<string, string>
  today: ReadonlySet<string>
  estimateAfter: (rows: readonly Task[]) => ReadonlySet<string>
  apply: (next: Set<string>) => void
  applyNatural?: (patch: NaturalPlanApply) => void
}

export default function ChapterAdjustment({
  text,
  setText,
  selected,
  allRows,
  origins,
  files,
  today,
  estimateAfter,
  apply,
  applyNatural,
}: Props) {
  const { t } = useTranslation()
  const hint = useId()
  const details = useRef<HTMLDetailsElement>(null)
  const [draft, setDraft] = useState<string>()
  const parsed = draft && parseOmission(draft)
  const preview = parsed && previewOmission(parsed, selected, origins)
  const natural = !parsed && draft && applyNatural ? parseNaturalPlanCommand(draft) : undefined
  const naturalPreview =
    natural && previewNaturalPlan(natural, allRows?.length ? allRows : selected, origins)
  const after = preview && estimateAfter(preview.next)
  const valid = !!preview && preview.removed.size > 0 && preview.next.length > 0
  const naturalSkippedAll = Boolean(naturalPreview && naturalPreview.skipped.size > 0 && naturalPreview.active.length === 0)
  const naturalValid = Boolean(natural && naturalPreview && naturalPreview.matchedAny && !naturalSkippedAll)

  function reset() {
    setDraft(undefined)
    setText('')
    const container = details.current
    if (container) {
      container.open = false
      container.querySelector('summary')?.focus()
    }
  }
  return (
    <details
      className="group border-b border-border"
      ref={details}
      onToggle={event => {
        if (!event.currentTarget.open) {
          setText('')
          setDraft(undefined)
        }
      }}
    >
      <summary className="study-margin flex min-h-11 cursor-pointer list-none items-center gap-2 text-primary">
        <ChevronDown size={16} className="group-open:rotate-180" aria-hidden />
        {t('study.adjustChapters')}
      </summary>
      <p className="study-meta mb-2" id={hint}>
        {t('study.chapterHelp')}
      </p>
      <form
        className="flex flex-wrap items-center gap-2 pb-2"
        onSubmit={e => {
          e.preventDefault()
          setDraft(text.trim())
        }}
      >
        <input
          type="text"
          className="study-field min-w-0 flex-1"
          maxLength={320}
          aria-label={t('study.chapterInput')}
          aria-describedby={hint}
          placeholder={t('v130Playbook.nlPlaceholder')}
          value={text}
          onChange={e => {
            setText(e.target.value)
            setDraft(undefined)
          }}
        />
        <button type="submit" className="study-action" disabled={!text.trim() || !selected.length}>
          {t('study.previewChanges')}
        </button>
      </form>
      {!draft && text.trim() && (
        <button className="study-action" type="button" onClick={reset}>
          {t('Cancel')}
        </button>
      )}
      {draft && (
        <div className="study-margin pb-2" data-chapter-preview="">
          {natural && naturalPreview ? (
            <>
              <p role="status" className="font-medium">
                {t('v130Playbook.nlPreviewHeading')}
              </p>
              <div className="mt-1 flex flex-wrap gap-2">
                {(natural.skippedChapters.length > 0 || natural.skippedKeywords.length > 0) && (
                  <span className="rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                    {t('v130Playbook.status.skipped')}:{' '}
                    {[
                      ...natural.skippedChapters.map(n => t('v130Playbook.chapterTag', { n })),
                      ...natural.skippedKeywords,
                    ].join(' · ')}
                  </span>
                )}
                {(naturalPreview.boostedChapters.length > 0 || natural.boostedKeywords.length > 0) && (
                  <span className="rounded-md bg-info-surface px-2 py-0.5 text-xs text-info-foreground">
                    {t('v130Playbook.status.focus')}:{' '}
                    {[
                      ...naturalPreview.boostedChapters.map(n => t('v130Playbook.chapterTag', { n })),
                      ...natural.boostedKeywords,
                    ].join(' · ')}
                  </span>
                )}
                {natural.daysLimit != null && (
                  <span className="rounded-md bg-warning-surface px-2 py-0.5 text-xs text-warning-foreground">
                    {t('v130Playbook.nlDaysBudget', { days: natural.daysLimit })}
                  </span>
                )}
              </div>
              {naturalSkippedAll && <p className="study-meta mt-1.5">{t('study.requireTask')}</p>}
              {!naturalPreview.matchedAny && (
                <p className="study-meta mt-1.5">{t('v130Playbook.nlNoMatch')}</p>
              )}
            </>
          ) : !preview || !parsed || !after ? (
            <p role="status">{t('study.chapterUnknown')}</p>
          ) : (
            <>
              <p role="status" className="font-medium">
                {t('study.chapterSummary', {
                  n: parsed.chapter,
                  removed: preview.removed.size,
                  kept: preview.retained.size,
                  unknown: preview.unknown,
                })}
              </p>
              {!preview.removed.size && !preview.retained.size && (
                <p className="study-meta">{t('study.noChapter')}</p>
              )}
              {!preview.next.length && <p className="study-meta">{t('study.requireTask')}</p>}
              <ul
                className="mt-1 max-h-52 divide-y divide-border overflow-y-auto"
                tabIndex={0}
                aria-label={t('study.chapterInput')}
              >
                {selected.map(task => {
                  const origin = origins.get(sourceId(task.source))
                  if (!origin) return null
                  const id = task.identity
                  const reason = preview.removed.has(id)
                    ? 'study.leaveOut'
                    : preview.retained.has(id)
                      ? 'study.keepAcross'
                      : null
                  const shift =
                    today.has(id) && !after.has(id)
                      ? 'study.noLongerToday'
                      : !today.has(id) && after.has(id)
                        ? 'study.newToday'
                        : null
                  if (!reason && !shift) return null
                  return (
                    <li key={id} className="py-2">
                      <p className="flex flex-wrap items-baseline gap-x-3">
                        <span className="mr-auto">
                          {origin.method} · {questionLabel(origin.number, t)}
                        </span>
                        {reason && <span className="font-semibold">{t(reason)}</span>}
                        {shift && <span className="font-medium text-primary">{t(shift)}</span>}
                      </p>
                      <p className="study-meta break-words">
                        {[files.get(origin.material_id), ...origin.concepts]
                          .filter(Boolean)
                          .join(' · ')}
                      </p>
                    </li>
                  )
                })}
              </ul>
              {valid && <p className="study-meta mt-2">{t('study.chapterDraft')}</p>}
            </>
          )}
          <div className="mt-1 flex flex-wrap items-center justify-end gap-3">
            <button type="button" className="study-action" onClick={reset}>
              {t('Cancel')}
            </button>
            {natural && naturalPreview && naturalValid && applyNatural && (
              <button
                type="button"
                className="study-action font-medium text-primary"
                onClick={() => {
                  applyNatural({
                    instruction: natural.instruction,
                    nextChecked: naturalPreview.nextChecked,
                    ordered: naturalPreview.ordered,
                    daysLimit: natural.daysLimit,
                    dailyMinutes: natural.dailyMinutes,
                  })
                  reset()
                }}
              >
                {t('v130Playbook.nlApplyToDraft')}
              </button>
            )}
            {preview && valid && (
              <button
                type="button"
                className="study-action font-medium text-primary"
                onClick={() => {
                  apply(new Set(preview.next.map(row => row.identity)))
                  reset()
                }}
              >
                {t('study.toDraft')}
              </button>
            )}
          </div>
        </div>
      )}
    </details>
  )
}
