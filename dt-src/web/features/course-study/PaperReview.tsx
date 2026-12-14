'use client'

import Tooltip from '@/shared/ui/Tooltip'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { questionLabel } from './attempts'
import { ArrowLeft, BookOpen, Check, CircleDashed, FileCheck2, Plus, RotateCcw } from 'lucide-react'
import type { Scope, Selection, StudyView } from './api'
import type { Paper, Part, Region } from './papers'
import { issuesFor, mergeParts, newPart, partLabel, recheckRelated, splitPart } from './partRules'
import { BoundsEditor, RegionControls, RegionOverlay } from './PaperRegionTool'
import PartEditor from './PartEditor'
import PaperSummary from './PaperSummary'
import SourceReader from './SourceReader'
import StudyDialog from './StudyDialog'

import { areaTarget } from './PartSource'

function PaperList({
  items,
  active,
  pick,
  review,
}: {
  items: readonly Part[]
  active: Part
  pick: (row: Part) => void
  review: ReturnType<typeof issuesFor>
}) {
  const { t } = useTranslation()
  const list = useRef<HTMLElement>(null)
  useEffect(() => {
    list.current?.querySelector('[aria-current=true]')?.scrollIntoView({ block: 'nearest' })
  }, [active.item_id])

  return (
    <nav
      className="study-paper-list study-scroll border-r border-border bg-card px-2 py-3"
      aria-label={t('study.partList')}
      ref={list}
    >
      <p className="study-meta mb-3 px-2">
        {t('study.checkedParts', { n: review.ready, total: review.leaves })}
      </p>
      {items.map(row => {
        const shared = review.groups.has(row.item_id)
        const issues = review.issues.get(row.item_id) ?? []
        const Icon = row.checked ? Check : CircleDashed
        return (
          <button
            type="button"
            key={row.item_id}
            onClick={() => pick(row)}
            aria-current={row === active}
            data-study-item={row.item_id}
            className={`flex min-h-11 w-full items-start gap-2 rounded-md px-2 py-2 text-left border-l-2 border-transparent hover:bg-muted ${row.parent_id ? 'pl-5' : ''}`}
          >
            <Icon className="mt-1 shrink-0" size={14} aria-hidden />
            <span className="min-w-0 flex-1">
              <span className="flex items-baseline justify-between gap-1">
                <span className="truncate font-medium">{partLabel(row, items) || '—'}</span>
                <span className="study-meta shrink-0">
                  {t('study.page', { n: row.regions[0].page })}
                </span>
              </span>
              <span className="study-meta line-clamp-2">
                {shared ? t('study.premise') : row.method || row.prompt}
              </span>
              <span className="sr-only">
                {t(issues.length ? `study.issue.${issues[0]}` : 'study.verified')}
              </span>
            </span>
          </button>
        )
      })}
    </nav>
  )
}

type Dialog = 'summary' | 'discard' | 'drop' | 'merge' | 'reset'
type Props = {
  paper: Paper
  target?: string
  scope: Scope
  view: StudyView
  onBack: () => void
  onSaved: (paper: Paper) => void
  onBusy: (busy: boolean) => void
}

export default function PaperReview({
  paper,
  target,
  scope,
  view,
  onBack,
  onSaved,
  onBusy,
}: Props) {
  const { t } = useTranslation()
  const [items, setItems] = useState<readonly Part[]>(() =>
    paper.items.length ? paper.items : [newPart(1)]
  )
  const [id, setId] = useState(target ?? items[0].item_id)
  const [slot, setSlot] = useState(0)
  const at = Math.max(
    0,
    items.findIndex(row => row.item_id === id)
  )
  const part = items[at]
  const area = part.regions[slot] ?? part.regions[0]
  const [drawing, setDrawing] = useState(false)
  const [edit, setEdit] = useState<Region>()
  const [replace, setReplace] = useState(false)
  const [source, setSource] = useState<Selection>()
  const [page, setPage] = useState(area.page)
  const [zoom, setZoom] = useState(1)
  const [jump, setJump] = useState(() => areaTarget(area, 1))
  const [dialog, setDialog] = useState<Dialog>()
  const [viewOriginal, setViewOriginal] = useState(false)
  const review = useMemo(() => issuesFor(items), [items])
  const parent = items.find(row => row.item_id === part.parent_id)
  const shared = review.groups.has(part.item_id)
  const problems = review.issues.get(part.item_id) ?? []
  const canMerge = mergeParts(items, at)
  const canDelete =
    items.length > 1 &&
    !shared &&
    !items.some(row => row.dependencies?.some(d => d.item_id === part.item_id))
  const dirty = items !== paper.items
  const material = view.materials.find(
    m => m.material_id === (source?.material_id ?? paper.material_id)
  )
  const pdf = material?.format === 'pdf'

  useEffect(() => {
    onBusy(dirty)
    if (!dirty) return
    const alert = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', alert)
    return () => {
      window.removeEventListener('beforeunload', alert)
      onBusy(false)
    }
  }, [dirty, onBusy])

  function navigate(n: number) {
    setPage(n)
    setJump(prev => ({ locator: n, nonce: prev.nonce + 1 }))
  }

  function pick(row: Part, index = 0, target = row.regions[index]) {
    setId(row.item_id)
    setSlot(index)
    setSource(undefined)
    setDrawing(false)
    setEdit(undefined)
    setPage(target.page)
    setJump(prev => areaTarget(target, prev.nonce + 1))
    setDialog(undefined)
  }

  function update(patch: Partial<Part>) {
    const next = { ...part, checked: false, ...patch }
    const changed = items.map(row => (row === part ? next : row))
    const revisesPremise = Object.keys(patch).some(key =>
      ['prompt', 'conditions', 'regions', 'parent_id', 'dependencies', 'needs_figure'].includes(key)
    )
    setItems(revisesPremise ? recheckRelated(changed, part.item_id) : changed)
    return next
  }

  function apply(rect: Region, overwrite: boolean) {
    const regions = [...part.regions]
    const to = overwrite ? slot : regions.length
    regions[to] = rect
    const next = update({ regions, ...(rect.kind !== 'question' && { needs_figure: true }) })
    pick(next, to)
    setViewOriginal(false)
  }

  const draw = useCallback((rect: Region) => {
    setEdit(rect)
    setReplace(false)
    setDrawing(false)
    setViewOriginal(false)
  }, [])
  const frame = edit ?? (!drawing ? area : undefined)
  const overlay = useCallback(
    (n: number) => (
      <RegionOverlay page={n} active={frame} tool={drawing ? 'figure' : undefined} onDraw={draw} />
    ),
    [drawing, draw, frame]
  )

  function finish() {
    if (!review.blockers.length) setDialog('summary')
    else pick(review.blockers[0])
  }

  function advance() {
    const last = at === items.length - 1
    if (problems.length === 1 && problems[0] === 'unchecked' && !last) update({ checked: true })
    if (last) finish()
    else pick(items[at + 1])
  }

  function add() {
    const row = newPart(page, shared ? part.item_id : part.parent_id)
    setItems([...items.slice(0, at + 1), row, ...items.slice(at + 1)])
    pick(row)
    setViewOriginal(false)
  }

  function confirmAction() {
    if (dialog === 'discard') return onBack()
    if (dialog === 'merge' && canMerge) {
      setItems(canMerge)
      pick(canMerge[at])
    } else if (dialog === 'reset') {
      setItems(paper.items)
      pick(paper.items[0])
    } else if (dialog === 'drop' && canDelete) {
      const next = items.filter(row => row !== part)
      setItems(next)
      pick(next[Math.min(at, next.length - 1)])
    }
    setDialog(undefined)
  }

  if (!material || material.status !== 'ready')
    return (
      <div role="alert" className="p-4">
        {t('study.changed')}
        <button className="study-action" onClick={onBack} type="button">
          {t('Back')}
        </button>
      </div>
    )

  return (
    <div className="study-review flex min-h-0 flex-1 flex-col" data-view-paper={viewOriginal}>
      <header className="flex items-center gap-x-1 border-b border-border bg-card px-3 py-1">
        <button
          type="button"
          className="study-action"
          aria-label={t('study.papers')}
          onClick={() => (dirty ? setDialog('discard') : onBack())}
        >
          <ArrowLeft size={16} aria-hidden />
          <span className="study-crumb">{t('study.papers')}</span>
        </button>
        <h2
          className="study-paper-title min-w-28 flex-1 truncate font-semibold"
          title={paper.title}
        >
          {paper.title}
        </h2>
        <span className="study-paper-title study-meta">
          {paper.year ?? t(paper.role === 'assignment' ? 'study.role.assignment' : 'study.undated')}
        </span>
        <div className="study-review-tabs min-w-0 flex-1 items-center gap-1">
          <select
            className="study-field min-w-0 flex-1 truncate"
            aria-label={t('study.pickQuestion')}
            value={part.item_id}
            onChange={e => pick(items.find(row => row.item_id === e.target.value) ?? part)}
          >
            {items.map(row => (
              <option key={row.item_id} value={row.item_id}>
                {partLabel(row, items)} ·{' '}
                {review.groups.has(row.item_id)
                  ? t('study.premise')
                  : row.method || row.prompt.slice(0, 36)}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="study-action study-see-paper"
            onClick={() => setViewOriginal(!viewOriginal)}
          >
            <BookOpen size={16} aria-hidden />
            {t(viewOriginal ? 'study.backEdit' : 'study.seeOriginal')}
          </button>
        </div>
        <Tooltip label={t('study.resetReview')}>
          <button
            className="study-tool"
            type="button"
            aria-label={t('study.resetReview')}
            disabled={!dirty || !paper.items.length}
            onClick={() => setDialog('reset')}
          >
            <RotateCcw size={16} aria-hidden />
          </button>
        </Tooltip>
        <button
          type="button"
          className="study-action text-primary"
          disabled={!dirty}
          aria-label={t('study.previewSave')}
          onClick={finish}
        >
          <FileCheck2 size={16} aria-hidden />
          <span className="study-crumb">{t('study.previewSave')}</span>
        </button>
      </header>
      {!paper.items.length && (
        <p role="status" className="study-meta px-4 py-1">
          {t('study.manualOnly')}
        </p>
      )}
      {!!paper.unlinked_references && (
        <p role="status" className="study-meta px-4 py-1">
          {t('study.unlinked')}
        </p>
      )}
      <div
        className="study-proof-grid min-h-0 flex-1"
        onKeyDown={e => {
          if (e.key === 'Escape' && drawing) setDrawing(false)
        }}
      >
        <PaperList items={items} active={part} review={review} pick={r => pick(r)} />
        <section
          aria-label={t('study.original')}
          className="study-proof-source flex min-h-0 min-w-0 flex-col"
        >
          {source && (
            <button
              type="button"
              className="study-action self-start text-primary"
              onClick={() => pick(part, slot)}
            >
              <ArrowLeft size={16} aria-hidden />
              {t('study.backToQuestion')} · {material.title}
            </button>
          )}
          {drawing && (
            <p
              role="status"
              className="study-meta flex flex-wrap items-center justify-between bg-card px-3"
            >
              {t('study.dragHint')}
              <button
                type="button"
                className="study-action"
                onClick={() => {
                  setDrawing(false)
                  setViewOriginal(false)
                }}
              >
                {t('Cancel')}
              </button>
            </p>
          )}
          <div className="min-h-0 flex-1">
            <SourceReader
              key={material.material_id}
              file={material}
              workspaceId={scope.workspaceId}
              {...{ jump, zoom }}
              onZoom={setZoom}
              onPage={setPage}
              onNavigate={navigate}
              pageOverlay={source ? undefined : overlay}
              hideFullLink
            />
          </div>
        </section>
        <section
          className="study-proof-edit flex min-h-0 min-w-0 flex-col border-l border-border bg-card"
          aria-label={t('study.reviewPart')}
        >
          <div className="study-part-head flex flex-wrap items-center gap-x-2 border-b border-border px-5">
            <h3 className="min-w-0 flex-1 truncate font-semibold" aria-live="polite">
              {questionLabel(partLabel(part, items) || '—', t)}
            </h3>
            {parent && (
              <button className="study-action" type="button" onClick={() => pick(parent)}>
                {t('study.premise')}
              </button>
            )}
            <button
              type="button"
              className="study-action"
              disabled={items.length >= 400 || !!source}
              onClick={add}
            >
              <Plus size={16} aria-hidden />
              {t('study.addPart')}
            </button>
          </div>
          <PartEditor
            key={part.item_id}
            files={view.materials}
            reasons={problems}
            last={at === items.length - 1}
            canMerge={!!canMerge}
            {...{ items, part, update, shared, canDelete }}
            onNext={advance}
            onSplit={cursor => {
              const split = splitPart(items, at, cursor, area.page)
              if (split) {
                setItems(split)
                pick(split[at + 1])
              }
            }}
            onInspect={link => {
              setEdit(undefined)
              setDrawing(false)
              setSource(link)
              setViewOriginal(true)
              navigate(link.locator ?? 1)
            }}
            onDelete={() => setDialog('drop')}
            onMerge={() => setDialog('merge')}
          >
            <div className="flex flex-wrap items-center gap-x-2">
              {part.regions.map((a, i) => (
                <button
                  key={i}
                  type="button"
                  aria-pressed={i === slot && !source}
                  className="study-tab"
                  onClick={() => {
                    pick(part, i)
                    setViewOriginal(true)
                  }}
                >
                  {t(`study.area.${a.kind ?? 'question'}`)} · {t('study.page', { n: a.page })}
                </button>
              ))}
            </div>
            {!source && (
              <>
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <label className="flex min-h-11 cursor-pointer items-center gap-2">
                    <input
                      className="study-check"
                      type="checkbox"
                      checked={!!part.needs_figure}
                      onChange={e => update({ needs_figure: e.target.checked })}
                    />
                    {t('study.requiresFigure')}
                  </label>
                  {pdf && !edit && part.regions.length < 48 && (
                    <RegionControls
                      enabled={drawing}
                      active={!drawing ? area : undefined}
                      onCancel={() => setDrawing(false)}
                      onDraw={() => {
                        setDrawing(true)
                        setViewOriginal(true)
                      }}
                      onEdit={() => {
                        setReplace(!drawing)
                        setEdit(
                          drawing ? { page, kind: 'figure', box: [0.1, 0.25, 0.9, 0.75] } : area
                        )
                        setDrawing(false)
                      }}
                    />
                  )}
                </div>
                {!pdf && part.needs_figure && (
                  <p className="study-meta">{t('study.imageSource')}</p>
                )}
                {edit && (
                  <BoundsEditor
                    area={edit}
                    pages={paper.pages}
                    onCancel={() => setEdit(undefined)}
                    onApply={rect => apply(rect, replace)}
                    onDelete={
                      replace && part.regions.length > 1
                        ? () => {
                            const next = update({
                              regions: part.regions.filter((_, i) => i !== slot),
                            })
                            pick(next)
                          }
                        : undefined
                    }
                  />
                )}
              </>
            )}
          </PartEditor>
        </section>
      </div>
      {dialog === 'summary' && (
        <PaperSummary
          paper={paper}
          rows={items}
          {...{ scope, onSaved }}
          onClose={() => setDialog(undefined)}
          onEdit={row => pick(row)}
        />
      )}
      {dialog && dialog !== 'summary' && (
        <StudyDialog
          title={t(`study.action.${dialog}`)}
          onClose={() => setDialog(undefined)}
          footer={
            <>
              <button type="button" className="study-action" onClick={() => setDialog(undefined)}>
                {t('Cancel')}
              </button>
              <button type="button" className="study-primary" onClick={confirmAction}>
                {t(`study.action.${dialog}`)}
              </button>
            </>
          }
        >
          <p>
            {t(`study.policy.${dialog}`, {
              number: partLabel(part, items),
              next: items[at + 1]?.number,
            })}
          </p>
        </StudyDialog>
      )}
    </div>
  )
}
