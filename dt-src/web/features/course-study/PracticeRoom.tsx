'use client'

import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, Check, CircleHelp, PanelRight, Send } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { randomUuid } from '@/lib/random-uuid'
import { getStudy, type Material, type Scope, type Selection, type StudyView } from './api'
import {
  isIndependent,
  openAttempt,
  questionLabel,
  releaseUnavailable,
  type Attempt,
  type Start,
  type Target,
} from './attempts'
import { practiceContext, type GuideTab, type Experiment } from './practiceContext'
import { studyError } from './core'
import { useAttempt } from './useAttempt'
import type { useQuestions } from './useQuestions'
import StudyDialog from './StudyDialog'
import AskPane from './AskPane'
import IndependentWork from './IndependentWork'
import PracticeSource from './PracticeSource'
import PracticeGuide from './PracticeGuide'
import './practice.css'

type Props = {
  scope: Scope
  target: Target
  course: StudyView
  onStart: (target: Target) => void
  onBack: () => void
  questions: ReturnType<typeof useQuestions>
}

function useColumns() {
  const panel = useRef<HTMLDivElement>(null)
  const [aside, setAside] = useState(false)
  const [wide, setWide] = useState(false)
  const [single, setSingle] = useState(false)
  useEffect(() => {
    const el = panel.current
    if (!el) return
    const observe = new ResizeObserver(([e]) => {
      const full = e.contentRect.width >= 1180
      setWide(full)
      setSingle(e.contentRect.width < 770)
    })
    observe.observe(el)
    return () => observe.disconnect()
  }, [])
  return { panel, wide, single, aside, setAside }
}

function PracticeSession({
  scope,
  course,
  onBack,
  onStart,
  questions,
  initial,
}: Props & { initial: Attempt }) {
  const { t, i18n } = useTranslation()
  const practice = useAttempt(scope, initial)
  const { view, work, edit, dirty, send, error, busy, flush } = practice
  const independent = isIndependent(view)
  const guided = view.status === 'working' && view.mode === 'guided'
  const { guide, question, source } = view
  const [confirm, setConfirm] = useState<'leave' | 'submit' | 'back'>()
  const [selected, setSelected] = useState(work.focus ?? 0)
  const [sources, setSources] = useState<readonly Material[]>(course.materials)
  const [failure, setFailure] = useState('')
  const [reload, setReload] = useState(0)
  const [ref, setRef] = useState<Selection | null>(null)
  const { panel, wide, single, aside, setAside } = useColumns()
  const [sourceOpen, setSourceOpen] = useState(false)
  const title = useRef<HTMLHeadingElement>(null)
  const side = useRef<HTMLElement>(null)
  const back = useRef<HTMLElement | null>(null)
  const focus = Math.min(selected, (guide?.steps.length ?? 1) - 1)
  const [tab, setTab] = useState<GuideTab>('steps')
  const [trial, setTrial] = useState<Experiment>()
  const showAsk = !!guide && aside
  const titleKey =
    tab === 'figure'
      ? 'study.labDiscuss'
      : tab === 'short'
        ? 'study.shortDiscuss'
        : 'study.askThisStep'
  const location =
    tab === 'figure'
      ? t(trial?.frame ? 'study.labFrame' : 'study.labPredict', { n: trial?.frame })
      : tab === 'short'
        ? t('study.guide.short')
        : t('study.stepAt', { n: focus + 1 })
  const showSource = !single || sourceOpen
  const hasWork = !!(
    work.final?.trim() ||
    work.reasoning?.trim() ||
    Object.values(work.responses ?? {}).some(row => row.trim())
  )
  const label = questionLabel(question.number, t)
  const context = (index: number) => practiceContext(view, tab, index, trial, location)
  const ctx = context(focus)
  const here = ctx.initial
  const query = questions.forContext(ctx)
  const uiBlocked = busy || !!error

  useEffect(() => {
    title.current?.focus({ preventScroll: true })
    if (view.status !== 'working') {
      window.requestAnimationFrame(() =>
        panel.current?.querySelector('.practice-lesson .study-scroll')?.scrollTo({ top: 0 })
      )
    }
  }, [view.status, panel])
  useEffect(() => {
    // A refresh during an independent attempt returned no course material.
    // Only request the active references again after the server releases it.
    if (independent || sources.length) return
    const controller = new AbortController()
    void getStudy(scope, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) {
          setSources(data.materials)
          if (!data.materials.length) setFailure('study.changed')
        }
      })
      .catch(reason => {
        if (!controller.signal.aborted) setFailure(studyError(reason))
      })
    return () => controller.abort()
  }, [independent, sources.length, scope, reload])
  function setFocus(n: number) {
    setSelected(n)
    if (view.status === 'working') edit({ focus: n })
  }
  function openAsk() {
    if (document.activeElement instanceof HTMLElement) back.current = document.activeElement
    setAside(true)
    if (wide)
      window.requestAnimationFrame(() =>
        side.current?.querySelector<HTMLTextAreaElement>('[data-study-question]')?.focus()
      )
  }
  function closeAsk() {
    setAside(false)
    if (wide) back.current?.focus()
  }
  function ask(index: number, quote: string) {
    setFocus(index)
    if (quote) {
      const entry = questions.forContext(context(index))
      if (!entry.entry.pending)
        entry.patch({
          text: `${entry.entry.text ?? ''}${entry.entry.text ? '\n' : ''}“${quote}”\n`.slice(
            0,
            1000
          ),
          explain: false,
          retry: undefined,
        })
    }
    openAsk()
  }
  function jump(point: Selection) {
    if (!wide) setAside(false)
    setSourceOpen(true)
    setRef(point)
  }
  async function again(mode: Start['mode'], variant: Start['variant']) {
    if (await flush())
      onStart({
        start: {
          source,
          mode,
          variant,
          language: i18n.language.startsWith('zh') ? 'zh' : 'en',
          request_id: randomUuid(),
        },
      })
  }
  async function goBack() {
    if (error) {
      setConfirm('back')
      return
    }
    if (await flush()) onBack()
  }
  async function finish() {
    if (confirm === 'back') {
      onBack()
      return
    }
    if (confirm && (await send({ action: confirm, work }))) setSourceOpen(false)
    setConfirm(undefined)
  }
  const margin = guide && (
    <div className="study-scroll flex-1 px-4">
      <AskPane
        anchor={here}
        materials={sources}
        questions={query}
        onJump={jump}
        contextLabel={`${label} · ${location}`}
        guidance={{ step: ctx.step, reason: guide.compact ? guide.principle : undefined, tab }}
      />
    </div>
  )
  return (
    <div
      ref={panel}
      className="practice-room flex min-h-0 flex-1 flex-col"
      data-practice-mode={view.mode}
      data-phase={view.status}
      onKeyDown={e => {
        if (e.defaultPrevented || e.nativeEvent.isComposing || confirm) return
        if (e.key === 'Escape' && showAsk && wide) {
          closeAsk()
          e.preventDefault()
        }
        if (
          (e.ctrlKey || e.metaKey) &&
          e.key === 'Enter' &&
          !uiBlocked &&
          hasWork &&
          (independent || guided) &&
          !e.currentTarget.querySelector('[role=dialog]')
        ) {
          e.preventDefault()
          setConfirm('submit')
        }
      }}
    >
      <header className="practice-head flex flex-wrap items-center gap-x-3 border-b border-border bg-card px-3">
        {independent ? (
          <button
            type="button"
            className="study-action"
            onClick={() => setConfirm('leave')}
            disabled={uiBlocked}
          >
            <ArrowLeft size={15} aria-hidden />
            {t('study.leaveAlone')}
          </button>
        ) : (
          <button
            type="button"
            className="study-action"
            onClick={() => void goBack()}
            disabled={busy}
          >
            <ArrowLeft size={15} aria-hidden />
            {t('study.methods')}
          </button>
        )}
        <h1
          ref={title}
          tabIndex={-1}
          className="min-w-0 truncate font-semibold outline-none"
          title={label}
        >
          {label}
        </h1>
        <span className="study-meta">
          {view.variant === 'original'
            ? t(`study.mode.${view.mode}`)
            : t(`study.variant.${view.variant}`)}
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-1">
          {view.status === 'working' && (
            <span role="status" className="study-meta inline-flex items-center gap-1 px-2">
              {!error && !busy && !dirty && <Check aria-hidden size={14} />}
              {t(
                error
                  ? 'study.notSaved'
                  : busy
                    ? 'study.saving'
                    : dirty
                      ? 'study.draftChanged'
                      : 'study.autosaved'
              )}
            </span>
          )}
          {single && (
            <button
              className="study-action"
              type="button"
              onClick={() => setSourceOpen(!sourceOpen)}
            >
              {t(sourceOpen ? (independent ? 'study.backWork' : 'study.backGuide') : 'study.stem')}
            </button>
          )}
          {guide && (
            <button
              type="button"
              className="study-action"
              aria-expanded={showAsk}
              onClick={showAsk ? closeAsk : openAsk}
            >
              <PanelRight aria-hidden size={16} />
              {t('study.discuss')}
            </button>
          )}
          {(independent || guided) && (
            <button
              disabled={uiBlocked || !hasWork}
              className={
                guided && focus + 1 < (guide?.steps.length ?? 0) ? 'study-action' : 'study-primary'
              }
              type="button"
              onClick={() => setConfirm('submit')}
            >
              <Send size={15} aria-hidden />
              {t('study.submitWork')}
            </button>
          )}
        </div>
      </header>
      {(error || failure) && (
        <div role="alert" className="study-margin border-b border-border bg-card px-5">
          {t(error || failure)}
          <button
            className="study-action text-primary"
            type="button"
            disabled={busy}
            onClick={() =>
              error ? void practice.retry() : (setFailure(''), setReload(n => n + 1))
            }
          >
            {t('Retry')}
          </button>
          {error && (
            <button type="button" className="study-action" onClick={() => setConfirm('back')}>
              {t('study.restoreSaved')}
            </button>
          )}
        </div>
      )}
      {view.superseded && (
        <p className="study-meta border-b border-border px-6 py-2" role="status">
          {t('study.oldVersion', { n: source.version })}
        </p>
      )}
      {view.status === 'left' && (
        <p className="study-meta border-b border-border px-6 py-2" role="status">
          {t('study.leftHelp')}
        </p>
      )}
      <div
        className="practice-grid"
        data-alone={independent}
        data-margin={showAsk && wide}
        data-single={single}
      >
        <div className={showSource ? 'flex min-h-0 min-w-0 flex-col' : 'hidden'}>
          <PracticeSource
            attempt={view}
            scope={scope}
            materials={sources}
            target={ref}
            onReturn={() => setRef(null)}
            onSelect={s => {
              query.select(s)
              openAsk()
            }}
          />
        </div>
        <div className={single && sourceOpen ? 'hidden' : 'flex min-h-0 min-w-0 flex-col'}>
          {independent ? (
            <IndependentWork practice={practice} />
          ) : (
            guide && (
              <PracticeGuide
                {...{ guide, focus, practice, tab }}
                onTab={setTab}
                onMove={(offset, frame) => setTrial({ offset, frame })}
                withMargin={
                  showAsk &&
                  wide &&
                  !query.entry.reply &&
                  query.sources.some(
                    s =>
                      s.material_id === here.material_id &&
                      !s.quote &&
                      (!s.locator || s.locator === here.locator)
                  )
                }
                onFocus={setFocus}
                onAsk={ask}
                onAgain={again}
                onJump={jump}
              />
            )
          )}
        </div>
        {showAsk &&
          (wide ? (
            <aside className="study-margin-pane" ref={side}>
              <h2 className="flex min-h-12 items-center gap-2 border-b border-border px-4 font-semibold">
                <CircleHelp size={16} aria-hidden />
                {t(titleKey)}
              </h2>
              {margin}
            </aside>
          ) : (
            <StudyDialog title={t(titleKey)} onClose={closeAsk}>
              {margin}
            </StudyDialog>
          ))}
      </div>
      {confirm && (
        <StudyDialog
          title={t(`study.confirm.${confirm}`)}
          busy={busy}
          onClose={() => setConfirm(undefined)}
          footer={
            <>
              <button
                type="button"
                className="study-action"
                disabled={busy}
                onClick={() => setConfirm(undefined)}
              >
                {t('Cancel')}
              </button>
              <button
                type="button"
                className="study-primary"
                disabled={busy}
                onClick={() => void finish()}
              >
                {t(`study.accept.${confirm}`)}
              </button>
            </>
          }
        >
          <p className="study-margin">{t(`study.notice.${confirm}`)}</p>
        </StudyDialog>
      )}
    </div>
  )
}

export default function PracticeRoom(props: Props) {
  const { scope, target, course, onBack } = props
  const { t } = useTranslation()
  const [initial, setInitial] = useState<Attempt>()
  const [error, setError] = useState('')
  const [nonce, setNonce] = useState(0)
  const [release, setRelease] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    void openAttempt(scope, target, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setInitial(data)
      })
      .catch(reason => {
        if (!controller.signal.aborted) setError(studyError(reason, 'study.openFailed'))
      })
    return () => controller.abort()
  }, [scope, target, nonce])
  if (error)
    return (
      <div className="p-5" role="alert">
        <p>{t(error)}</p>
        <button
          type="button"
          className="study-action text-primary"
          onClick={() => {
            setNonce(n => n + 1)
            setError('')
          }}
        >
          {t('Retry')}
        </button>
        {!course.active_attempt_id ? (
          <button type="button" className="study-action" onClick={onBack}>
            {t('study.methods')}
          </button>
        ) : (
          <button type="button" className="study-action" onClick={() => setRelease(true)}>
            {t('study.leaveAlone')}
          </button>
        )}
        {release && (
          <StudyDialog
            title={t('study.confirm.leave')}
            onClose={() => setRelease(false)}
            footer={
              <button
                type="button"
                className="study-primary"
                onClick={() => {
                  if (course.active_attempt_id)
                    void releaseUnavailable(scope, course.active_attempt_id)
                      .then(onBack)
                      .catch(reason => {
                        setRelease(false)
                        setError(studyError(reason))
                      })
                }}
              >
                {t('study.accept.leave')}
              </button>
            }
          >
            <p>{t('study.releaseHelp')}</p>
          </StudyDialog>
        )}
      </div>
    )
  if (!initial)
    return (
      <p className="study-meta p-6" role="status">
        {t('study.loadingWork')}
      </p>
    )
  return <PracticeSession {...props} initial={initial} />
}
