'use client'

import { ChevronDown } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { SegmentedChoice } from '@/shared/ui/SegmentedChoice'
import type { Lesson, Material, Selection } from './api'
import { selection, sourceTitle } from './core'
import { linkedFile, spanFor, validSpan, type LessonSpan } from './lessonPlan'

export function PageChoice({
  file,
  span,
  room,
  onChange,
}: {
  file: Material
  span: LessonSpan | null
  room: number
  onChange: (next: LessonSpan | null) => void
}) {
  const { t } = useTranslation()
  const valid = !span || validSpan(file, span, room)
  return (
    <section className="mt-2 border-t border-border pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SegmentedChoice<'catalog' | 'pages'>
          label={t('study.lessonOrder')}
          value={span ? 'pages' : 'catalog'}
          onChange={method => onChange(method === 'pages' ? (span ?? spanFor(file, room)) : null)}
          options={[
            { value: 'catalog', label: t('study.byOutline') },
            {
              value: 'pages',
              label: t(
                file.unit === 'page'
                  ? 'study.byPage'
                  : file.unit === 'slide'
                    ? 'study.bySlide'
                    : 'study.byUnit'
              ),
            },
          ]}
        />
        <span className="study-meta">
          {t('study.lastLocation', { where: sourceTitle(t, file, file.unit_count) })}
        </span>
      </div>
      {span && (
        <>
          <div className="mt-3 flex flex-wrap gap-x-6 gap-y-2">
            {(['first', 'last'] as const).map(name => (
              <label
                key={name}
                className="study-margin flex flex-1 items-center justify-between gap-2"
              >
                {t(name === 'first' ? 'study.rangeStart' : 'study.rangeEnd')}
                <input
                  className="study-field w-24 tabular-nums"
                  type="number"
                  min={1}
                  max={file.unit_count}
                  step={1}
                  value={span[name]}
                  aria-invalid={!valid}
                  onChange={e => onChange({ ...span, [name]: e.target.value })}
                />
              </label>
            ))}
          </div>
          {valid ? (
            <p className="study-meta mt-2" role="status">
              {t('study.willPropose', { n: Number(span.last) - Number(span.first) + 1 })}
            </p>
          ) : (
            <p className="study-margin mt-2 text-destructive" role="alert">
              {t('study.invalidSpan', { n: room, limit: file.unit_count })}
            </p>
          )}
        </>
      )}
    </section>
  )
}

export function LessonSource({
  materials,
  row,
  n,
  onChange,
  disabled,
}: {
  materials: readonly Material[]
  row: Lesson
  n: number
  onChange: (s: Selection | null) => void
  disabled: boolean
}) {
  const { t } = useTranslation()
  const files = materials.filter(
    x =>
      x.status === 'ready' &&
      (['lecture', 'textbook'].includes(x.role) || row.source?.material_id === x.material_id)
  )
  const file = linkedFile(files, row.source)
  const page = row.source?.locator
  if (!files.length) return <p className="study-meta ml-8">{t('study.goalOnly')}</p>
  return (
    <details className="group ml-8 mt-1">
      <summary className="study-meta flex min-h-11 cursor-pointer list-none items-center gap-2 text-left hover:text-primary">
        <ChevronDown size={15} aria-hidden className="shrink-0 group-open:rotate-180" />
        <span className="min-w-0 break-words">
          {file ? (
            <>
              {file.title} ·{' '}
              {page
                ? sourceTitle(t, file, page)
                : t(page === 0 ? 'study.positionNeeded' : 'study.wholeFile')}
            </>
          ) : (
            t('study.connectPage')
          )}
        </span>
      </summary>
      <fieldset disabled={disabled} className="mt-1 flex flex-wrap items-baseline gap-2 pb-2">
        <select
          className="study-field min-w-40 max-w-full flex-1 truncate bg-card"
          aria-label={t('study.linkLesson', { n })}
          value={file?.material_id ?? ''}
          onChange={e => {
            const next = files.find(x => x.material_id === e.target.value)
            onChange(next ? { ...selection(next), locator: 0 } : null)
          }}
        >
          <option value="">{t('study.goalOnly')}</option>
          {files.map(f => (
            <option key={f.material_id} value={f.material_id}>
              {f.title}
            </option>
          ))}
        </select>
        {file && (
          <label className="study-margin flex flex-wrap items-center gap-2">
            {t('study.startAt')}
            <input
              className="study-field w-20 tabular-nums"
              aria-label={t('study.lessonPage', { n })}
              type="number"
              min={1}
              max={file.unit_count}
              step={1}
              value={page || ''}
              placeholder={page === 0 ? undefined : t('study.wholeFile')}
              aria-invalid={
                page != null && (!Number.isInteger(page) || page < 1 || page > file.unit_count)
              }
              onChange={e => onChange({ ...selection(file), locator: Number(e.target.value) })}
            />
            <span className="study-meta">/ {file.unit_count}</span>
          </label>
        )}
      </fieldset>
    </details>
  )
}
