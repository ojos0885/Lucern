'use client'

import { useEffect, useState, useRef } from 'react'
import type { Scope } from './api'
import { asTime, getProgress, previousWork, type Progress } from './progress'
import { studyError } from './core'
import { useTranslation } from 'react-i18next'
import { BookOpen, ChevronRight, ListChecks, PenLine } from 'lucide-react'
import { randomUuid } from '@/lib/random-uuid'
import { type Start, type Target, questionLabel } from './attempts'
import type { PickOrigin } from './PaperShelf'
import StudyDialog from './StudyDialog'

const choices = [
  { mode: 'example', Icon: BookOpen },
  { mode: 'guided', Icon: ListChecks },
  { mode: 'independent', Icon: PenLine },
] as const

export default function PracticeLauncher({
  part,
  scope,
  progress,
  onStart,
  onClose,
}: {
  part: PickOrigin
  scope: Scope
  progress?: Progress
  onStart: (target: Target) => void
  onClose: () => void
}) {
  const { t, i18n } = useTranslation()
  const { origin, file } = part
  const [history, setHistory] = useState(progress?.history ?? [])
  const [prior, setPrior] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])
  const canCarry = previousWork(origin, history)
  const more =
    (origin.result_items?.length ?? 0) > canCarry.length &&
    history.length < (progress?.history_count ?? 0)
  async function earlier() {
    setBusy(true)
    setError('')
    const controller = new AbortController()
    request.current = controller
    try {
      const page = await getProgress(scope, controller.signal, history.length, 100)
      if (controller.signal.aborted) return
      if (
        page.catalog_key !== progress?.catalog_key ||
        page.history_count !== progress.history_count ||
        !page.history.length
      ) {
        setError('study.historyChanged')
        return
      }
      setHistory([...history, ...page.history])
    } catch (reason) {
      if (!controller.signal.aborted) setError(studyError(reason, 'study.progressFailed'))
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  function begin(mode: Start['mode']) {
    const { material_id, revision, item_id, version } = origin
    onStart({
      start: {
        mode,
        language: i18n.language.startsWith('zh') ? 'zh' : 'en',
        request_id: randomUuid(),
        ...(prior ? { prior_result_id: prior } : {}),
        source: { material_id, revision, item_id, version },
      },
    })
  }
  return (
    <StudyDialog title={origin.method} onClose={onClose}>
      <p className="study-meta mb-4">
        {file.title} · {questionLabel(origin.number, t)} · {t('study.page', { n: origin.page })}
      </p>
      {!!origin.result_items?.length && (
        <fieldset className="study-margin mb-3">
          <legend className="font-medium">{t('study.prerequisite')}</legend>
          <label className="flex min-h-11 items-center gap-3">
            <input
              type="radio"
              name="carry"
              className="study-check"
              checked={!prior}
              onChange={() => setPrior('')}
            />
            {t('study.recalculate')}
          </label>
          {canCarry.map(visit => (
            <label className="flex min-h-11 items-center gap-3" key={visit.attempt_id}>
              <input
                type="radio"
                name="carry"
                className="study-check"
                checked={visit.attempt_id === prior}
                onChange={() => setPrior(visit.attempt_id)}
              />
              {t('study.usePrevious', {
                part: questionLabel(visit.number, t),
                when: asTime(visit.updated_at, i18n.language),
              })}
            </label>
          ))}
          {more && (
            <button
              type="button"
              className="study-action"
              onClick={() => void earlier()}
              disabled={busy}
            >
              {t('study.findPrevious')}
            </button>
          )}
          {error && <p role="alert">{t(error)}</p>}
          <p className="study-meta">
            {t(prior ? 'study.previousPolicy' : 'study.recomputePolicy')}
          </p>
        </fieldset>
      )}
      <div className="divide-y divide-border border-y border-border">
        {choices.map(({ mode, Icon }) => (
          <button
            type="button"
            className="flex w-full items-center gap-x-4 px-2 py-4 text-left hover:bg-muted"
            key={mode}
            disabled={busy}
            onClick={() => begin(mode)}
            aria-label={t(`study.mode.${mode}`)}
          >
            <Icon size={19} className="shrink-0 text-primary" aria-hidden />
            <span className="flex-1">
              <span className="block font-semibold">{t(`study.mode.${mode}`)}</span>
              <span className="study-margin mt-1 block text-muted-foreground">
                {t(`study.modeDetail.${mode}`)}
              </span>
            </span>
            <ChevronRight className="shrink-0" size={15} aria-hidden />
          </button>
        ))}
      </div>
    </StudyDialog>
  )
}
