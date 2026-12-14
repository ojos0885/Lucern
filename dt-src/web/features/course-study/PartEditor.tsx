'use client'

import { useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, ChevronRight, Combine, Scissors, Trash2 } from 'lucide-react'
import type { Material, Selection } from './api'
import type { Part } from './papers'
import type { RefIssue } from './partRules'
import PartDetails, { type Update } from './PartDetails'

export default function PartEditor({
  items,
  part,
  shared,
  files,
  reasons,
  last,
  canMerge,
  canDelete,
  update,
  onNext,
  onInspect,
  onSplit,
  onMerge,
  onDelete,
  children,
}: {
  items: readonly Part[]
  part: Part
  shared: boolean
  files: readonly Material[]
  reasons: RefIssue[]
  last: boolean
  canMerge: boolean
  canDelete: boolean
  update: Update
  onNext: () => void
  onInspect: (target: Selection) => void
  onSplit: (cursor: number) => void
  onMerge: () => void
  onDelete: () => void
  children: ReactNode
}) {
  const { t } = useTranslation()
  const prompt = useRef<HTMLTextAreaElement>(null)
  const [splitError, setSplitError] = useState(false)
  const doubts = reasons.filter(code => code !== 'unchecked')
  const methods = Array.from(new Set(items.map(i => i.method).filter(Boolean)))
  const [details, setDetails] = useState(reasons.includes('difficulty') || reasons.includes('tags'))

  function split() {
    const offset = prompt.current?.selectionStart ?? 0
    if (!part.prompt.slice(0, offset).trim() || !part.prompt.slice(offset).trim()) {
      setSplitError(true)
      prompt.current?.focus()
      return
    }
    onSplit(offset)
  }

  return (
    <>
      <div className="study-scroll flex-1 space-y-3 px-5 py-4">
        <div className="study-question-fields" data-shared={shared}>
          <label className="flex min-w-0 flex-col gap-1">
            {t('study.itemNumber')}
            <input
              className="study-field"
              value={part.number}
              maxLength={60}
              onChange={e => update({ number: e.target.value })}
            />
          </label>
          {!shared && (
            <label className="flex min-w-0 flex-col gap-1">
              {t('study.method')}
              <input
                list="study-methods"
                className="study-field min-w-0"
                maxLength={120}
                value={part.method ?? ''}
                onChange={e => update({ method: e.target.value })}
                placeholder={t('study.methodHint')}
              />
              <datalist id="study-methods">
                {methods.map(value => (
                  <option key={value} value={value} />
                ))}
              </datalist>
            </label>
          )}
          <label className="flex min-w-0 flex-col gap-1">
            {t(shared ? 'study.totalMarks' : 'study.marks')}
            <input
              type="number"
              className="study-field"
              min={0}
              max={1000}
              step="any"
              defaultValue={part.marks ?? ''}
              placeholder={t('study.unknown')}
              onChange={e => update({ marks: e.target.value ? Number(e.target.value) : null })}
            />
          </label>
        </div>
        <label className="flex flex-col gap-1">
          <span>{t(shared ? 'study.premise' : 'study.prompt')}</span>
          <textarea
            ref={prompt}
            className="study-field study-margin min-h-28 w-full resize-y"
            rows={5}
            value={part.prompt}
            spellCheck={false}
            maxLength={16000}
            onChange={e => {
              update({ prompt: e.target.value })
              setSplitError(false)
            }}
          />
        </label>
        {children}
        <details
          className="border-y border-border"
          open={details}
          onToggle={e => setDetails(e.currentTarget.open)}
        >
          <summary className="min-h-11 cursor-pointer py-3 font-medium">
            {t('study.partDetails')}
            {!!part.dependencies?.length && (
              <span className="study-meta ml-1">
                {t('study.linkedCount', { n: part.dependencies.length })}
              </span>
            )}
          </summary>
          <PartDetails items={items} row={part} sources={files} {...{ update, onInspect }} />
        </details>
        <div>
          <div className="flex flex-wrap items-center gap-1">
            <button
              type="button"
              className="study-action"
              onClick={split}
              disabled={items.length >= 400}
            >
              <Scissors size={15} aria-hidden />
              {t('study.split')}
            </button>
            <button type="button" className="study-action" onClick={onMerge} disabled={!canMerge}>
              <Combine size={15} aria-hidden />
              {t('study.merge')}
            </button>
            <button
              className="study-tool ml-auto"
              disabled={!canDelete}
              type="button"
              onClick={onDelete}
              aria-label={t('study.dropPart')}
            >
              <Trash2 size={15} aria-hidden />
            </button>
          </div>
          {splitError && (
            <p className="study-meta" role="alert">
              {t('study.splitHint')}
            </p>
          )}
          <p className="study-meta">{t('study.splitPolicy')}</p>
        </div>
      </div>
      <div className="study-part-foot border-t border-border px-5 py-3">
        {doubts.length > 0 && (
          <p role="status" className="study-meta mb-2">
            {doubts.map(code => t(`study.issue.${code}`)).join(' · ')}
          </p>
        )}
        <div className="flex flex-wrap items-center justify-between gap-x-2">
          <label className="flex min-h-11 cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              className="study-check"
              checked={part.checked ?? false}
              onChange={e => update({ checked: e.target.checked })}
            />
            {t('study.verified')}
          </label>
          <button type="button" className="study-primary" onClick={onNext}>
            {part.checked && <Check size={16} aria-hidden />}
            {t(
              last
                ? 'study.previewSave'
                : part.checked || doubts.length
                  ? 'study.nextPart'
                  : 'study.checkNext'
            )}
            {!last && <ChevronRight size={16} aria-hidden />}
          </button>
        </div>
      </div>
    </>
  )
}
