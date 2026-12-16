'use client'

import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowUp, ArrowDown, Undo2 } from 'lucide-react'
import Tooltip from '@/shared/ui/Tooltip'
import { Slider } from '@/shared/ui/Slider'
import { randomUuid } from '@/lib/random-uuid'
import type { Scope } from './api'
import { questionLabel } from './attempts'
import { studyError } from './core'
import type { Index } from './papers'
import {
  asTime,
  confirmPlan,
  findOrigins,
  getProgress,
  selectedTasks,
  sourceId,
  updateProgress,
  withdrawPlan,
  type Progress,
  type Task,
} from './progress'
import StudyDialog from './StudyDialog'
import ChapterAdjustment, { type NaturalPlanApply } from './ChapterAdjustment'

type Props = {
  scope: Scope
  index: Index
  data: Progress
  onClose: () => void
  onChange: (data: Progress) => void
}
type Action = 'save' | 'withdraw' | 'reload'

export function estimate(today: readonly Task[], remaining: number) {
  const chosen = new Set<string>()
  for (const task of today) {
    if (task.reason === 'waiting' || task.minutes > remaining) continue
    chosen.add(task.identity)
    remaining -= task.minutes
  }
  return chosen
}

function PlanEditor({ scope, index, data, onChange, onClose }: Props) {
  const { t, i18n } = useTranslation()
  const { budget, plan } = data
  const [chapterRequest, setChapterRequest] = useState('')
  const [naturalDirective, setNaturalDirective] = useState<string>('')
  const pending = Boolean(chapterRequest.trim())
  const [minutes, setMinutes] = useState(String(budget.minutes ?? 30))
  const [date, setDate] = useState(budget.exam_on ?? '')
  const [rows, setRows] = useState(data.tasks)
  const [checked, setChecked] = useState(() => new Set(selectedTasks(data).map(x => x.identity)))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState<'close' | 'withdraw' | 'reload'>()
  const [partial, setPartial] = useState(false)
  const [visible, setVisible] = useState(24)
  const action = useRef<{ key: string; run: () => Promise<Progress> } | null>(null)
  const origins = findOrigins(index)
  const files = new Map(index.papers.map(file => [file.material_id, file.title]))
  const selection = rows.filter(x => checked.has(x.identity))
  const amount = Number(minutes)
  const valid =
    minutes.trim() !== '' &&
    Number.isInteger(amount) &&
    amount >= 0 &&
    amount <= 720 &&
    (!date || (date >= '1900-01-01' && date <= '2200-12-31'))
  const proposed = estimate(selection, valid ? amount : 0)
  const used = selection.reduce((n, x) => n + (proposed.has(x.identity) ? x.minutes : 0), 0)
  const budgetChanged = amount !== (budget.minutes ?? 30) || date !== (budget.exam_on ?? '')
  const edited =
    selection.map(x => x.identity).join('/') !==
    selectedTasks(data)
      .map(x => x.identity)
      .join('/')
  const changed = edited || budgetChanged || Boolean(naturalDirective)
  const changeList = selection.length > 0 && (!plan.plan_id || edited || plan.needs_review)
  const canSave =
    valid &&
    (!selection.length
      ? !rows.length && (budgetChanged || Boolean(naturalDirective))
      : changeList || budgetChanged || Boolean(naturalDirective))

  function applyNaturalDraft(patch: NaturalPlanApply) {
    setRows(patch.ordered)
    setChecked(patch.nextChecked)
    setNaturalDirective(patch.instruction)
    if (patch.dailyMinutes != null) {
      setMinutes(String(patch.dailyMinutes))
    }
    if (patch.daysLimit != null) {
      const target = new Date()
      target.setDate(target.getDate() + patch.daysLimit)
      const iso = `${target.getFullYear()}-${String(target.getMonth() + 1).padStart(2, '0')}-${String(target.getDate()).padStart(2, '0')}`
      setDate(iso)
    }
  }
  function move(from: number, to: number) {
    if (to < 0 || to >= rows.length) return
    const next = [...rows]
    ;[next[from], next[to]] = [next[to], next[from]]
    setRows(next)
    if (to >= visible) setVisible(to + 24)
  }
  function prepare(kind: Action) {
    const request_id = randomUuid()
    const key = randomUuid()
    const nlRequestId = randomUuid()
    const base_version = plan.version ?? 0
    return async () => {
      if (kind === 'reload') return getProgress(scope)
      if (kind === 'withdraw' && plan.plan_id)
        return withdrawPlan(scope, { request_id, base_version, plan_id: plan.plan_id })
      let nextBudgetVersion = data.budget_version
      if (naturalDirective) {
        const nlReceipt = await updateProgress(scope, {
          request_id: nlRequestId,
          base_version: data.plan_adjustment_version ?? 0,
          plan_adjustment: {
            instruction: naturalDirective,
            language: i18n.language.startsWith('zh') ? 'zh' : 'en',
          },
        })
        setPartial(true)
        if (
          nlReceipt.plan_adjustment?.days_limit != null ||
          nlReceipt.plan_adjustment?.daily_minutes != null
        ) {
          // Backend plan_adjustment also persists budget; fetch fresh version before applying manual override.
          const latest = await getProgress(scope)
          nextBudgetVersion = latest.budget_version
        }
      }
      if (budgetChanged) {
        await updateProgress(scope, {
          request_id: key,
          base_version: nextBudgetVersion,
          budget: { minutes: amount, exam_on: date || null },
        })
        setPartial(true)
      }
      if (!changeList) return getProgress(scope)
      return confirmPlan(scope, {
        request_id,
        base_version,
        catalog_key: data.catalog_key,
        order: selection.map(x => x.source),
      })
    }
  }
  async function persist(kind: Action) {
    setConfirm(undefined)
    setBusy(true)
    setError('')
    const key = JSON.stringify([kind, minutes, date, naturalDirective, selection.map(x => x.identity)])
    if (kind === 'reload' || action.current?.key !== key)
      action.current = { key, run: prepare(kind) }
    try {
      const receipt = await action.current.run()
      onChange(receipt)
      onClose()
    } catch (reason) {
      setError(studyError(reason, 'study.planFailed'))
    } finally {
      setBusy(false)
    }
  }
  function close() {
    if (changed || partial || pending) setConfirm('close')
    else onClose()
  }
  const title = plan.plan_id ? 'study.allocate' : 'study.allocatePreview'

  return (
    <>
      <StudyDialog
        title={t(title)}
        wide
        onClose={close}
        busy={busy}
        footer={
          <>
            {error && (
              <div
                role="alert"
                className="study-margin flex max-w-full flex-wrap items-center gap-x-2"
              >
                {partial && t('study.timeSaved')} {t(error)}
                <button
                  className="study-action text-primary"
                  type="button"
                  disabled={busy}
                  onClick={() => setConfirm('reload')}
                >
                  {t('study.reloadPlan')}
                </button>
              </div>
            )}
            <span className="study-meta mr-auto" role="status">
              {pending
                ? t('study.finishChapter')
                : valid
                  ? t('study.estimate', { used, n: proposed.size, total: selection.length })
                  : t('study.invalidBudget')}
            </span>
            {plan.plan_id && (
              <button
                type="button"
                className="study-action"
                disabled={busy || changed || pending}
                onClick={() => setConfirm('withdraw')}
              >
                <Undo2 size={16} aria-hidden />
                {t('study.withdraw')}
              </button>
            )}
            <button
              type="button"
              className="study-primary"
              disabled={busy || !canSave || pending}
              onClick={() => void persist('save')}
            >
              {t(busy ? 'study.saving' : changeList ? 'study.confirmOrder' : 'study.saveTime')}
            </button>
          </>
        }
      >
        <fieldset disabled={busy || (partial && !!error)} className="min-w-0">
          <div className="flex flex-wrap items-end gap-x-7 gap-y-3">
            <div className="min-w-52 flex-1">
              <label className="flex flex-wrap items-center gap-x-3 font-medium">
                {t('study.todayBudget')}
                <input
                  type="number"
                  min={0}
                  max={720}
                  step={1}
                  className="study-field ml-auto w-24 tabular-nums"
                  value={minutes}
                  onChange={e => setMinutes(e.target.value)}
                />
              </label>
              <div className="flex h-11 items-center">
                <Slider
                  aria-label={t('study.pickMinutes')}
                  className="w-full"
                  min={0}
                  max={720}
                  step={1}
                  value={valid ? amount : 0}
                  onChange={e => setMinutes(e.target.value)}
                />
              </div>
            </div>
            <label className="mb-3 flex min-h-11 flex-wrap items-center gap-3 font-medium">
              {t('study.examOn')}
              <input
                type="date"
                className="study-field tabular-nums"
                min="1900-01-01"
                max="2200-12-31"
                value={date}
                onChange={e => setDate(e.target.value)}
              />
            </label>
          </div>
          <p className="study-meta mb-3">{t('study.planPolicy')}</p>
          {data.days_left != null && date === budget.exam_on && (
            <p className="study-margin mb-3">
              {t(
                data.days_left < 0
                  ? 'study.afterExam'
                  : data.days_left === 0
                    ? 'study.examToday'
                    : 'study.untilExam',
                { n: data.days_left }
              )}
            </p>
          )}
          {plan.needs_review && (
            <p role="status" className="study-margin mb-2">
              {t('study.planChanged')}
            </p>
          )}
          {rows.length > 0 && (
            <ChapterAdjustment
              selected={selection}
              allRows={rows}
              origins={origins}
              files={files}
              today={proposed}
              estimateAfter={next => estimate(next, valid ? amount : 0)}
              apply={setChecked}
              applyNatural={applyNaturalDraft}
              text={chapterRequest}
              setText={setChapterRequest}
            />
          )}
          <div className="flex flex-wrap items-center justify-between gap-x-4 border-b border-border">
            <h3 className="font-semibold">{t('study.reviewOrder')}</h3>
            <button
              className="study-action text-primary"
              type="button"
              onClick={() =>
                setChecked(
                  checked.size ? new Set() : new Set(rows.slice(0, 500).map(x => x.identity))
                )
              }
            >
              {t(checked.size ? 'study.clearOrder' : 'study.selectOrder')}
            </button>
          </div>
          {checked.size >= 500 && rows.length > 500 && (
            <p role="status" className="study-meta">
              {t('study.planLimit')}
            </p>
          )}
          <ol className="divide-y divide-border">
            {rows.slice(0, visible).map((task, i) => {
              const origin = origins.get(sourceId(task.source))
              const chosen = checked.has(task.identity)
              const label = origin ? questionLabel(origin.number, t) : t('study.changed')
              const file = files.get(task.source.material_id)
              const name = file ? `${file} · ${label}` : label
              return (
                <li key={task.identity} className="flex flex-wrap items-center gap-x-3 py-2">
                  <label className="flex min-h-11 min-w-44 flex-1 items-center gap-3">
                    <input
                      className="study-check"
                      type="checkbox"
                      checked={chosen}
                      disabled={!origin || (!chosen && selection.length >= 500)}
                      onChange={e => {
                        const value = new Set(checked)
                        if (e.target.checked) value.add(task.identity)
                        else value.delete(task.identity)
                        setChecked(value)
                      }}
                    />
                    <span className="study-margin">
                      <span className="font-semibold">{origin?.method}</span>
                      <span className="study-meta mt-1 block">{name}</span>
                    </span>
                  </label>
                  <span className="study-meta min-w-28">
                    {proposed.has(task.identity) && (
                      <span className="mr-2 font-medium text-primary">{t('study.today')}</span>
                    )}
                    {task.reason === 'waiting'
                      ? task.due_at
                        ? t('study.dueTimeShort', { when: asTime(task.due_at, i18n.language) })
                        : t('study.next.waiting')
                      : t('study.minutes', { n: task.minutes })}
                  </span>
                  <span className="flex">
                    {[
                      { shift: -1, Icon: ArrowUp, label: 'study.moveEarlier' },
                      { shift: 1, Icon: ArrowDown, label: 'study.moveLater' },
                    ].map(({ shift, Icon, label }) => (
                      <Tooltip key={label} label={t(label)}>
                        <button
                          type="button"
                          className="study-tool"
                          disabled={!rows[i + shift]}
                          onClick={() => move(i, i + shift)}
                          aria-label={`${t(label)} · ${name}`}
                        >
                          <Icon size={16} aria-hidden />
                        </button>
                      </Tooltip>
                    ))}
                  </span>
                </li>
              )
            })}
          </ol>
          {visible < rows.length && (
            <button type="button" className="study-action" onClick={() => setVisible(n => n + 24)}>
              {t('study.moreTasks')}
            </button>
          )}
        </fieldset>
      </StudyDialog>
      {confirm && (
        <StudyDialog
          title={t(confirm === 'withdraw' ? 'study.withdraw' : 'study.dropPlanEdits')}
          onClose={() => setConfirm(undefined)}
          footer={
            <>
              <button type="button" className="study-action" onClick={() => setConfirm(undefined)}>
                {t('Cancel')}
              </button>
              <button
                type="button"
                className="study-primary"
                onClick={() => (confirm === 'close' ? onClose() : void persist(confirm))}
              >
                {t(
                  confirm === 'withdraw'
                    ? 'study.withdraw'
                    : confirm === 'reload'
                      ? 'study.reloadPlan'
                      : 'study.dropPlanEdits'
                )}
              </button>
            </>
          }
        >
          <p className="study-margin">
            {t(confirm === 'withdraw' ? 'study.undoPolicy' : 'study.dropPolicy')}
          </p>
        </StudyDialog>
      )}
    </>
  )
}

export default PlanEditor
