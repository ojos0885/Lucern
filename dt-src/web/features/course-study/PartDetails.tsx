'use client'

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowUpRight, Plus, X } from 'lucide-react'
import type { Material, Selection } from './api'
import { selection } from './core'
import { partLabel, partPath, withDependency } from './partRules'
import type { Part } from './papers'

export type Update = (change: Partial<Part>) => void

function KeyPicker({
  role,
  sources,
  row,
  update,
  onInspect,
}: {
  role: 'solution' | 'rubric'
  sources: readonly Material[]
  row: Part
  update: Update
  onInspect: (source: Selection) => void
}) {
  const { t } = useTranslation()
  const options = sources.filter(i => i.role === role && i.status === 'ready')
  const linked = row[role]
  const file = options.find(
    m => m.material_id === linked?.material_id && m.revision === linked.revision
  )
  if (!options.length) return null
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label className="flex min-w-32 flex-1 flex-col gap-1">
        {t(`study.role.${role}`)}
        <select
          value={file?.material_id ?? ''}
          className="study-field min-w-0 truncate"
          onChange={e => {
            const target = options.find(m => m.material_id === e.target.value)
            update({ [role]: target ? selection(target, 1) : null })
          }}
        >
          <option value="">{t('study.notLinked')}</option>
          {options.map(m => (
            <option key={m.material_id} value={m.material_id}>
              {m.title}
            </option>
          ))}
        </select>
      </label>
      {file && linked && (
        <>
          <label className="flex flex-col gap-1">
            {t('study.regionPage')}
            <input
              type="number"
              min={1}
              max={file.unit_count}
              className="study-field w-24"
              aria-label={t('study.keyPage', { role: t(`study.role.${role}`) })}
              key={file.material_id}
              defaultValue={linked.locator ?? 1}
              onChange={e => {
                const n = e.currentTarget.valueAsNumber
                if (Number.isInteger(n) && n >= 1 && n <= file.unit_count)
                  update({ [role]: selection(file, n) })
              }}
              onBlur={e => {
                e.target.value = String(linked.locator ?? 1)
              }}
            />
          </label>
          <button
            type="button"
            className="study-tool"
            onClick={() => onInspect(linked)}
            aria-label={t('study.inspectKey', { role: t(`study.role.${role}`) })}
          >
            <ArrowUpRight size={16} aria-hidden />
          </button>
        </>
      )}
    </div>
  )
}

const levels = ['basic', 'standard', 'advanced'] as const
type Level = (typeof levels)[number]
type EdgeType = 'given' | 'result'

function Prerequisites({
  row,
  items,
  before,
  update,
}: {
  row: Part
  items: readonly Part[]
  before: readonly Part[]
  update: Update
}) {
  const { t } = useTranslation()
  const [target, setTarget] = useState('')
  const [use, setUse] = useState<EdgeType>('given')
  const parents = row.dependencies ?? []
  const stem = new Set(partPath(row, items))
  const options = before.filter(r => !stem.has(r) && !parents.some(p => p.item_id === r.item_id))
  if (!parents.length && !options.length) return null

  function edgeType(value: EdgeType, change: (next: EdgeType) => void, label: string) {
    return (
      <select
        className="study-field max-w-full flex-1"
        value={value}
        aria-label={label}
        onChange={e => change(e.target.value as EdgeType)}
      >
        <option value="given">{t('study.given')}</option>
        <option value="result">{t('study.result')}</option>
      </select>
    )
  }
  return (
    <fieldset className="space-y-2">
      <legend className="mb-1 font-medium">{t('study.earlierParts')}</legend>
      {parents.map(edge => {
        const prev = before.find(p => edge.item_id === p.item_id)
        if (!prev) return null
        const label = partLabel(prev, items)
        return (
          <div className="flex flex-wrap items-center gap-1" key={edge.item_id}>
            <span>{label}</span>
            {edgeType(
              edge.use,
              type => update({ dependencies: withDependency(row, edge.item_id, type) }),
              t('study.edgeType', { label })
            )}
            <button
              type="button"
              className="study-tool"
              aria-label={t('study.unlinkPart', { label })}
              onClick={() => update({ dependencies: withDependency(row, edge.item_id, '') })}
            >
              <X size={16} aria-hidden />
            </button>
          </div>
        )
      })}
      {options.length > 0 && parents.length < 12 && (
        <div className="flex flex-wrap items-center gap-1">
          <select
            className="study-field max-w-36"
            aria-label={t('study.choosePart')}
            value={target}
            onChange={e => setTarget(e.target.value)}
          >
            <option value="">{t('study.choosePart')}</option>
            {options.map(r => (
              <option value={r.item_id} key={r.item_id}>
                {partLabel(r, items)}
              </option>
            ))}
          </select>
          {edgeType(use, setUse, t('study.connection'))}
          <button
            type="button"
            className="study-tool"
            disabled={!target}
            aria-label={t('study.linkPart')}
            onClick={() => {
              update({ dependencies: withDependency(row, target, use) })
              setTarget('')
            }}
          >
            <Plus size={16} aria-hidden />
          </button>
        </div>
      )}
      <p className="study-meta">{t('study.givenHint')}</p>
    </fieldset>
  )
}

export default function PartDetails({
  items,
  row,
  sources,
  update,
  onInspect,
}: {
  items: readonly Part[]
  row: Part
  sources: readonly Material[]
  update: Update
  onInspect: (source: Selection) => void
}) {
  const { t } = useTranslation()
  const before = items.slice(0, items.indexOf(row))
  const parents = before.filter(
    item => !row.dependencies?.some(edge => edge.item_id === item.item_id)
  )
  return (
    <div className="space-y-3 pt-1 pb-3">
      {parents.length > 0 && (
        <label className="flex items-center justify-between gap-2">
          {t('study.belongsTo')}
          <select
            className="study-field max-w-[65%] truncate"
            value={row.parent_id ?? ''}
            onChange={e => update({ parent_id: e.target.value || null })}
          >
            <option value="">{t('study.isRoot')}</option>
            {parents.map(r => (
              <option key={r.item_id} value={r.item_id}>
                {partLabel(r, items)} · {r.prompt.slice(0, 38)}
              </option>
            ))}
          </select>
        </label>
      )}
      <Prerequisites {...{ row, items, before, update }} />
      <label className="flex flex-col gap-1">
        {t('study.conditions')}
        <textarea
          className="study-field"
          rows={2}
          value={row.conditions ?? ''}
          maxLength={1500}
          placeholder={t('study.conditionsHint')}
          onChange={e => update({ conditions: e.target.value })}
        />
      </label>
      <label className="flex flex-col gap-1">
        {t('study.secondary')}
        <input
          className="study-field"
          placeholder={t('study.chapterTags')}
          defaultValue={(row.concepts ?? []).join(', ')}
          onChange={e =>
            update({
              concepts: Array.from(
                new Set(
                  e.target.value
                    .split(/[,，、]/)
                    .map(s => s.trim())
                    .filter(Boolean)
                )
              ),
            })
          }
        />
      </label>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1">
          {t('study.level')}
          <select
            value={row.level ?? ''}
            className="study-field"
            onChange={e =>
              update({
                level: (e.target.value || null) as Level | null,
                ...(!e.target.value && { level_reason: '' }),
              })
            }
          >
            <option value="">{t('study.unspecified')}</option>
            {levels.map(level => (
              <option key={level} value={level}>
                {t(`study.level.${level}`)}
              </option>
            ))}
          </select>
        </label>
        {row.level && (
          <label className="flex min-w-32 flex-1 flex-col gap-1">
            {t('study.reason')}
            <input
              className="study-field"
              value={row.level_reason ?? ''}
              maxLength={300}
              placeholder={t('study.reasonHint')}
              onChange={e => update({ level_reason: e.target.value })}
            />
          </label>
        )}
      </div>
      <KeyPicker role="solution" {...{ row, sources, update, onInspect }} />
      <KeyPicker role="rubric" {...{ row, sources, update, onInspect }} />
    </div>
  )
}
