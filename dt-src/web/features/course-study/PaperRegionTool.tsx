'use client'

import { useCallback, useRef, useState, type PointerEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, ScanLine, Trash2, X } from 'lucide-react'
import type { Region } from './papers'
import { validBox } from './partRules'

type Point = [number, number]
type Kind = NonNullable<Region['kind']>

function asPoint(e: PointerEvent<HTMLDivElement>): Point {
  const rect = e.currentTarget.getBoundingClientRect()
  const clamp = (value: number) => Math.max(0, Math.min(1, value))
  return [clamp((e.clientX - rect.left) / rect.width), clamp((e.clientY - rect.top) / rect.height)]
}

function fromCorners(a: Point, b: Point) {
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])]
}

function Frame({ area }: { area: Region }) {
  const [x, y, right, bottom] = area.box
  return (
    <div
      data-study-frame={area.kind ?? 'question'}
      className="pointer-events-none absolute z-10 border-2 border-primary"
      style={{
        left: `${x * 100}%`,
        width: `${(right - x) * 100}%`,
        top: `${y * 100}%`,
        height: `${(bottom - y) * 100}%`,
      }}
    />
  )
}

export function RegionOverlay({
  page,
  active,
  tool,
  onDraw,
}: {
  page: number
  active?: Region
  tool?: Kind
  onDraw: (region: Region) => void
}) {
  const origin = useRef<{ start: Point; pointer: number } | null>(null)
  const [temp, setTemp] = useState<Region>()
  const cancel = useCallback(() => {
    origin.current = null
    setTemp(undefined)
  }, [])
  const shown = temp ?? (active?.page === page ? active : undefined)

  return (
    <div aria-hidden className="absolute inset-0" data-study-area={page}>
      {shown && validBox(shown.box) && <Frame area={shown} />}
      {tool && (
        <div
          className="pointer-events-auto absolute inset-0 z-20 touch-none cursor-crosshair select-none"
          data-study-draw={page}
          onPointerDown={e => {
            if (e.button !== 0 || !e.isPrimary) return
            e.preventDefault()
            e.stopPropagation()
            e.currentTarget.setPointerCapture(e.pointerId)
            origin.current = { start: asPoint(e), pointer: e.pointerId }
          }}
          onPointerMove={e => {
            if (origin.current?.pointer !== e.pointerId) return
            setTemp({ page, kind: tool, box: fromCorners(origin.current.start, asPoint(e)) })
          }}
          onPointerUp={e => {
            if (origin.current?.pointer !== e.pointerId) return
            const box = fromCorners(origin.current.start, asPoint(e))
            cancel()
            if (validBox(box)) onDraw({ page, box, kind: tool })
          }}
          onLostPointerCapture={cancel}
          onPointerCancel={cancel}
        />
      )}
    </div>
  )
}

const edges = ['left', 'top', 'right', 'bottom'] as const
const kinds: Kind[] = ['figure', 'table', 'question']

export function BoundsEditor({
  area,
  pages,
  onCancel,
  onApply,
  onDelete,
}: {
  area: Region
  pages: number
  onCancel: () => void
  onApply: (area: Region) => void
  onDelete?: () => void
}) {
  const { t } = useTranslation()
  const [rect, setRect] = useState({
    page: String(area.page),
    kind: area.kind ?? 'question',
    box: area.box.map(n => String(Math.round(n * 1000) / 10)),
  })
  const box = rect.box.map(n => Number(n) / 100)
  const page = Number(rect.page)
  const valid = Number.isInteger(page) && page >= 1 && page <= pages && rect.box.every(Boolean) && validBox(box)
  return (
    <fieldset
      className="space-y-2 rounded-lg bg-muted p-3"
      onKeyDown={e => {
        if (e.key === 'Escape') {
          e.stopPropagation()
          onCancel()
        }
      }}
    >
      <legend className="sr-only">{t('study.regionTitle')}</legend>
      <p className="study-meta">{t('study.regionHint')}</p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex min-w-28 flex-1 flex-col gap-1">
          {t('study.regionTitle')}
          <select
            className="study-field"
            value={rect.kind}
            onChange={e => setRect({ ...rect, kind: e.target.value as Kind })}
          >
            {kinds.map(k => (
              <option value={k} key={k}>
                {t(`study.area.${k}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          {t('study.regionPage')}
          <input
            className="study-field w-24"
            type="number"
            min={1}
            max={pages}
            value={rect.page}
            onChange={e => setRect({ ...rect, page: e.target.value })}
          />
        </label>
      </div>
      <div className="grid grid-cols-2 gap-x-2 gap-y-1">
        {edges.map((name, index) => (
          <label key={name} className="flex items-center justify-between gap-1">
            {t(`study.edge.${name}`)}
            <input
              type="number"
              className="study-field w-24 max-w-full"
              min={0}
              max={100}
              step={0.1}
              value={rect.box[index]}
              onChange={e => setRect({ ...rect, box: rect.box.map((s, i) => (i === index ? e.target.value : s)) })}
            />
          </label>
        ))}
      </div>
      {!valid && (
        <p role="status" className="study-meta">
          {t('study.boundsInvalid')}
        </p>
      )}
      <div className="flex flex-wrap items-center justify-end gap-1">
        {onDelete && (
          <button
            type="button"
            className="study-tool mr-auto"
            aria-label={t('study.removeArea')}
            onClick={onDelete}
          >
            <Trash2 size={16} aria-hidden />
          </button>
        )}
        <button type="button" className="study-action" onClick={onCancel}>
          {t('Cancel')}
        </button>
        <button
          type="button"
          className="study-action text-primary"
          disabled={!valid}
          onClick={() => onApply({ box, page, kind: rect.kind })}
        >
          <Check size={16} aria-hidden />
          {t('study.applyArea')}
        </button>
      </div>
    </fieldset>
  )
}

export function RegionControls({
  active,
  enabled,
  onDraw,
  onCancel,
  onEdit,
}: {
  active?: Region
  enabled: boolean
  onDraw: () => void
  onCancel: () => void
  onEdit: () => void
}) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-wrap items-center gap-x-1">
      <button
        type="button"
        className="study-action text-primary"
        aria-pressed={enabled}
        onClick={enabled ? onCancel : onDraw}
      >
        {enabled ? <X size={16} aria-hidden /> : <ScanLine size={16} aria-hidden />}
        {t(enabled ? 'study.stopDraw' : 'study.drawFigure')}
      </button>
      <button type="button" className="study-action" onClick={onEdit}>
        {t(active ? 'study.editRegion' : 'study.manualRegion')}
      </button>
    </div>
  )
}
