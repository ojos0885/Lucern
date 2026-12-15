'use client'

import { type ReactNode, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { questionLabel } from './attempts'
import { ChevronRight, Compass, FilePlus2, FileSearch, PanelsLeftRight } from 'lucide-react'
import { methodGroups } from './partRules'
import type { Count, Index, Origin } from './papers'

export type PickOrigin = { file: Count; origin: Origin }

type Props = {
  index: Index
  review?: ReactNode
  onManage: () => void
  onOpen: (file: Count, item?: string) => void
  onCompare: (parts: PickOrigin[]) => void
  onPractice?: (item: PickOrigin) => void
  onOpenPlaybook?: () => void
}

function PaperRow({
  file,
  onOpen,
  onManage,
}: Pick<Props, 'onOpen' | 'onManage'> & { file: Count }) {
  const { t } = useTranslation()
  const origins = file.origins ?? []
  const ready = origins.filter(item => item.ready).length
  const available = file.available !== false
  return (
    <div className="study-list-row flex flex-wrap items-center justify-between gap-2">
      <div className="min-w-40 flex-1">
        <h3 className="truncate font-medium" title={file.title}>
          {available ? file.title : t('study.blockedSource')}
        </h3>
        <p className="study-meta mt-1 flex flex-wrap items-center gap-x-3">
          {available && (
            <>
              <span>
                {file.role === 'assignment'
                  ? t('study.role.assignment')
                  : (file.year ?? t('study.undated'))}
              </span>
              {!!file.duplicate_of && <span>{t('study.duplicateFile')}</span>}
              {!!file.version && (
                <>
                  <span>{t('study.checkedParts', { n: ready, total: origins.length })}</span>
                  {file.total_marks != null && (
                    <span>
                      {t(file.complete_marks ? 'study.allPoints' : 'study.somePoints', {
                        n: file.total_marks,
                      })}
                    </span>
                  )}
                  <span>{t('study.edition', { n: file.version })}</span>
                </>
              )}
            </>
          )}
        </p>
      </div>
      <button
        type="button"
        className="study-action text-primary"
        data-study-review={file.material_id}
        onClick={() => (available ? onOpen(file) : onManage)}
      >
        {t(!available ? 'study.manage' : file.version ? 'study.reviewAgain' : 'study.previewPaper')}
        <ChevronRight aria-hidden size={16} />
      </button>
    </div>
  )
}

function MethodRow({
  method,
  rows,
  index,
  onOpen,
  onCompare,
  onPractice,
}: Omit<Props, 'onManage'> & {
  method: string
  rows: Origin[]
}) {
  const { t } = useTranslation()
  const available = rows.filter(row => row.ready)
  const exams = available.filter(row =>
    index.papers.some(p => p.material_id === row.material_id && p.role === 'paper')
  )
  const occurrences = new Set(exams.map(e => e.material_id)).size
  const [compare, setCompare] = useState<PickOrigin[]>([])
  const distinct = new Set(available.map(row => row.identity)).size
  const tags = Array.from(new Set(available.flatMap(item => item.concepts)))
  return (
    <details className="study-method group border-b border-border last:border-b-0">
      <summary className="flex min-h-16 cursor-pointer list-none flex-wrap items-center gap-x-4 gap-y-1 rounded-md px-2 py-3 hover:bg-muted">
        <ChevronRight size={16} aria-hidden className="shrink-0 group-open:rotate-90" />
        <span className="min-w-36 flex-1 font-semibold">
          {method}
          {tags.length > 0 && (
            <span className="study-meta mt-1 block font-normal">{tags.join(' · ')}</span>
          )}
        </span>
        {occurrences > 0 && (
          <span className="study-meta">
            {t('study.methodCoverage', { n: occurrences, total: index.paper_count })}
          </span>
        )}
        <span className="study-meta">
          {t('study.methodCount', { n: distinct, held: rows.length - available.length })}
        </span>
      </summary>
      <div className="mb-3 ml-4 border-l border-border pl-3">
        {rows.map(origin => {
          const file = index.papers.find(row => row.material_id === origin.material_id)
          if (!file) return null
          const selected = compare.some(c => c.origin === origin)
          return (
            <div
              key={`${file.material_id}.${origin.item_id}`}
              className="flex flex-wrap items-center gap-2 py-1"
            >
              <label className="flex min-h-11 min-w-40 flex-1 items-center gap-3">
                {rows.length >= 2 && (
                  <input
                    type="checkbox"
                    className="study-check"
                    checked={selected}
                    disabled={compare.length >= 2 && !selected}
                    onChange={e =>
                      setCompare(
                        e.target.checked
                          ? [...compare, { file, origin }]
                          : compare.filter(c => c.origin !== origin)
                      )
                    }
                  />
                )}
                <span>
                  <span className="font-medium">{questionLabel(origin.number, t)}</span>
                  <span className="study-meta ml-2">{t('study.page', { n: origin.page })}</span>
                  <span className="study-meta block">
                    {file.title} ·{' '}
                    {file.role === 'assignment'
                      ? t('study.role.assignment')
                      : (file.year ?? t('study.undated'))}
                  </span>
                </span>
              </label>
              {!origin.ready && (
                <span className="study-meta">{t(`study.issue.${origin.issues[0]}`)}</span>
              )}
              <button
                className="study-action"
                type="button"
                onClick={() => onOpen(file, origin.item_id)}
              >
                {t(origin.ready ? 'study.seeOriginal' : 'study.reviewPart')}
              </button>
              {onPractice && origin.ready && (
                <button
                  type="button"
                  className="study-action text-primary"
                  onClick={() => onPractice({ origin, file })}
                >
                  {t('study.learnPart')}
                </button>
              )}
            </div>
          )
        })}
        {rows.length >= 2 && (
          <button
            type="button"
            className="study-action text-primary"
            disabled={compare.length !== 2}
            onClick={() => onCompare(compare)}
          >
            <PanelsLeftRight size={16} aria-hidden />
            {t('study.compare', { n: compare.length })}
          </button>
        )}
      </div>
    </details>
  )
}

export default function PaperShelf({
  index,
  review,
  onManage,
  onOpen,
  onCompare,
  onPractice,
  onOpenPlaybook,
}: Props) {
  const { t } = useTranslation()
  const methods = useMemo(() => methodGroups(index), [index])
  const [filter, setFilter] = useState('')
  const terms = filter.trim().toLocaleLowerCase()
  const shown = methods.filter(
    ([method, rows]) =>
      !terms ||
      [method, ...rows.flatMap(row => [row.number, ...row.concepts])].some(term =>
        term.toLocaleLowerCase().includes(terms)
      )
  )

  if (!index.papers.length)
    return (
      <div className="study-scroll flex flex-1 items-center">
        <section className="mx-auto w-full max-w-2xl px-8 py-10">
          <FileSearch className="mb-6 text-primary" size={28} aria-hidden />
          <h2 className="study-heading">{t('study.firstExam')}</h2>
          <p className="study-prose dt-learning-prose mt-3">{t('study.examStart')}</p>
          <button className="study-primary mt-6" type="button" onClick={onManage}>
            <FilePlus2 size={16} aria-hidden />
            {t('study.choosePaper')}
          </button>
        </section>
      </div>
    )

  return (
    <div className="study-scroll flex-1" data-paper-shelf="">
      <div className="mx-auto max-w-6xl px-6 py-5">
        <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="study-heading">
            {t(methods.length ? 'study.methods' : 'study.inspectFirst')}
          </h2>
          {onOpenPlaybook && (index.playbook?.chapters?.length ?? 0) > 0 && (
            <button type="button" className="study-primary" onClick={onOpenPlaybook}>
              <Compass size={16} aria-hidden />
              {t('v130Playbook.openPlaybook')}
            </button>
          )}
        </header>
        {review}
        <div className="study-shelf" data-indexed={methods.length > 0}>
          {methods.length > 0 && (
            <section aria-label={t('study.methods')}>
              <input
                type="search"
                className="study-field mb-2 w-full"
                value={filter}
                aria-label={t('study.searchMethods')}
                placeholder={t('study.searchMethods')}
                onChange={e => setFilter(e.target.value)}
              />
              {shown.length === 0 && <p className="study-meta mt-4">{t('study.noMethod')}</p>}
              {shown.map(([method, rows]) => (
                <MethodRow
                  key={method}
                  {...{ index, method, rows, onOpen, onCompare, onPractice }}
                />
              ))}
            </section>
          )}
          <section className="min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-x-1 border-b border-border pb-2">
              <h2 className="study-subhead">{t('study.papers')}</h2>
              <button className="study-action" type="button" onClick={onManage}>
                <FilePlus2 size={16} aria-hidden />
                {t('study.choosePaper')}
              </button>
            </div>
            {index.papers.map(file => (
              <PaperRow key={file.material_id} {...{ file, onOpen, onManage }} />
            ))}
            <p className="study-meta mt-3">
              {index.paper_count
                ? t('study.paperCounts', {
                    papers: index.paper_count,
                    origins: index.ready_count,
                    unique: index.unique_count,
                    held: index.held_count,
                  })
                : methods.length
                  ? t('study.noExamCount')
                  : t('study.inspectAdvice')}
            </p>
            {index.paper_count > 0 && (
              <p className="study-meta mt-2">
                {t('study.dated', {
                  n: index.dated_count,
                  total: index.paper_count,
                  years: index.years.join(', ') || '—',
                })}
              </p>
            )}
            <p className="study-meta mt-2">{t('study.originalOnly')}</p>
          </section>
        </div>
      </div>
    </div>
  )
}
