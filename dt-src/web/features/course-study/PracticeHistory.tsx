'use client'

import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowRight } from 'lucide-react'
import type { Scope } from './api'
import { type Target, questionLabel } from './attempts'
import { studyError } from './core'
import type { Index } from './papers'
import { asTime, getProgress, type Progress, type Visit } from './progress'
import StudyDialog from './StudyDialog'

type Props = {
  scope: Scope
  index: Index
  data: Progress
  onStart: (target: Target) => void
  onClose: () => void
}

function Evidence({ counts }: Pick<Progress, 'counts'>) {
  const { t } = useTranslation()
  const rows = [
    ['study.independentCount', counts.verified, counts.independent],
    ['study.freshCount', counts.fresh_verified, counts.fresh],
    ['study.laterCount', counts.delayed_verified, counts.delayed],
  ] as const
  return (
    <section aria-label={t('study.evidence')} className="pb-4">
      <p className="study-margin">
        {t('study.openedAll', {
          opened: counts.opened ?? 0,
          total: counts.available ?? 0,
          passed: counts.originals_verified ?? 0,
        })}
      </p>
      <dl className="my-4 flex flex-wrap gap-x-8 gap-y-3">
        {rows.map(([name, yes, total]) => (
          <div key={name} className="min-w-36 flex-1">
            <dt className="study-meta">{t(name)}</dt>
            <dd className="study-subhead mt-1 tabular-nums">
              {total ? `${yes ?? 0} / ${total}` : t('study.noAttempts')}
            </dd>
          </div>
        ))}
      </dl>
      <p className="study-margin">
        {t('study.seenCount', {
          examples: counts.examples ?? 0,
          help: counts.with_help ?? 0,
          hints: counts.used_hints ?? 0,
          transfer: counts.transfer_verified ?? 0,
        })}
      </p>
      <p className="study-meta mt-2">{t('study.evidencePolicy')}</p>
    </section>
  )
}

function VisitRow({
  visit,
  title,
  onStart,
}: {
  visit: Visit
  title: string
  onStart: Props['onStart']
}) {
  const { t, i18n } = useTranslation()
  const resume = visit.status === 'working' && visit.mode === 'guided'
  const stage = resume
    ? t('study.resumeStep', { n: visit.focus + 1, total: visit.steps })
    : visit.status === 'left'
      ? t('study.leftPractice')
      : visit.outcome
        ? t(`study.outcome.${visit.outcome}`)
        : t('study.readExample')
  const label = questionLabel(visit.number, t)
  const action = t(resume ? 'study.goOn' : 'study.reopen')
  const date = asTime(visit.updated_at, i18n.language, true)
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3">
      <div className="min-w-48 flex-1">
        <p className="study-margin font-medium">
          {label} · {t(`study.variant.${visit.variant}`)}
          {visit.mode === 'example' && <span className="study-meta ml-3 font-normal">{stage}</span>}
          {visit.superseded && (
            <span className="study-meta ml-2">
              {t('study.olderEdition', { n: visit.source.version })}
            </span>
          )}
        </p>
        <p className="study-meta mt-1">
          {title} · {date}
        </p>
        {visit.mode !== 'example' && (
          <p className="study-margin mt-1">
            {t(`study.mode.${visit.mode}`)} · {stage}
            {!!visit.help_count && <> · {t('study.hintCount', { n: visit.help_count })}</>}
            {!!visit.first_difference && (
              <> · {t('study.checkStepAt', { n: visit.first_difference })}</>
            )}
            {visit.decision && <> · {t(`study.decision.${visit.decision}`)}</>}
          </p>
        )}
      </div>
      <button
        type="button"
        className="study-action text-primary"
        aria-label={`${action} · ${title} · ${label} · ${date}`}
        onClick={() => onStart({ id: visit.attempt_id })}
      >
        {action}
        <ArrowRight size={15} aria-hidden />
      </button>
    </li>
  )
}

export default function PracticeHistory({ scope, index, data, onStart, onClose }: Props) {
  const { t } = useTranslation()
  const [entries, setEntries] = useState(data.history)
  const [count, setCount] = useState(data.history_count)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [])
  async function next() {
    pending.current?.abort()
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    setError('')
    try {
      const page = await getProgress(scope, controller.signal, entries.length)
      if (controller.signal.aborted) return
      if (page.catalog_key !== data.catalog_key || page.history_count !== count) {
        setEntries([])
        setCount(0)
        setError('study.historyChanged')
        return
      }
      const merged = new Map([...entries, ...page.history].map(v => [v.attempt_id, v]))
      setEntries([...merged.values()])
      if (merged.size === entries.length) {
        setCount(merged.size)
        setError('study.historyChanged')
      }
    } catch (reason) {
      if (!controller.signal.aborted) setError(studyError(reason, 'study.progressFailed'))
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  const files = new Map(index.papers.map(p => [p.material_id, p.title]))
  return (
    <StudyDialog wide title={t('study.record')} onClose={onClose}>
      {error !== 'study.historyChanged' && <Evidence counts={data.counts} />}
      <ol className="divide-y divide-border border-t border-border">
        {entries.map(visit => (
          <VisitRow
            key={visit.attempt_id}
            visit={visit}
            onStart={onStart}
            title={files.get(visit.source.material_id) ?? t('study.changed')}
          />
        ))}
      </ol>
      {error && (
        <p role="alert" className="study-margin py-3">
          {t(error)}
        </p>
      )}
      {!error && !count && <p className="study-margin py-4">{t('study.noHistory')}</p>}
      {entries.length < count && (
        <button
          type="button"
          className="study-action text-primary"
          disabled={busy}
          onClick={() => void next()}
        >
          {busy
            ? t('study.restoring')
            : t('study.olderRecords', { n: entries.length, total: count })}
        </button>
      )}
    </StudyDialog>
  )
}
