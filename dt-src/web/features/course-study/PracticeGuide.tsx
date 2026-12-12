'use client'

import Tooltip from '@/shared/ui/Tooltip'
import { lessonMath, type Experiment, type GuideTab } from './practiceContext'
import dynamic from 'next/dynamic'
import { useTranslation } from 'react-i18next'
import {
  ChevronRight,
  CircleCheck,
  Lightbulb,
  MessageCircleQuestion,
  MoveUpRight,
} from 'lucide-react'
import { textFromDomSelection } from '@/lib/selection-text'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import type { Selection } from './api'
import type { Guide, Step, Start } from './attempts'
import type { Practice } from './useAttempt'
import PracticeResult from './PracticeResult'

const MappingLab = dynamic(() => import('./MappingLab'), { ssr: false })

type Props = {
  practice: Practice
  tab: GuideTab
  onTab: (value: GuideTab) => void
  trial?: Experiment
  onMove: (offset: number, frame: number, guess: string) => void
  withMargin: boolean
  guide: Guide
  focus: number
  onFocus: (i: number) => void
  onAsk: (i: number, text: string) => void
  onJump: (s: Selection) => void
  onAgain: (mode: Start['mode'], variant: Start['variant']) => void
}

function GuideStep({
  step,
  index,
  active,
  practice,
  onFocus,
  onAsk,
}: Props & { step: Step; index: number; active: boolean }) {
  const { t } = useTranslation()
  const { work, view, busy, edit, send, error } = practice
  const key = step.step_id
  const response = work.responses?.[key] ?? ''
  const checking = view.status === 'working' && view.mode === 'guided'
  const check = step.latest_check
  const message = response === check?.observed ? check : null
  const title = t('study.stepAt', { n: index + 1 })
  return (
    <li className="practice-step" data-current={active} data-step={key}>
      <div className="flex items-start gap-x-3">
        <span className="practice-index tabular-nums" aria-hidden>
          {String(index + 1).padStart(2, '0')}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-x-1">
            <button
              id={`practice-step-${index}`}
              type="button"
              className="practice-step-title"
              aria-current={active ? 'step' : undefined}
              onClick={() => onFocus(index)}
            >
              <span className="sr-only">{title}</span>
              <InlineMathText text={step.prompt} />
              {message?.outcome === 'match' && (
                <CircleCheck
                  size={16}
                  className="ml-2 inline text-primary"
                  aria-label={t('study.matched')}
                />
              )}
            </button>
            <Tooltip label={t('study.askThisStep')} className="shrink-0">
              <button
                type="button"
                className="study-tool shrink-0 text-muted-foreground"

                aria-label={t('study.askAt', { n: index + 1 })}
                onMouseDown={e => e.preventDefault()}
                onClick={e => {
                  const range = window.getSelection()
                  const picked =
                    range?.anchorNode &&
                    range.focusNode &&
                    e.currentTarget.closest('li')?.contains(range.anchorNode) &&
                    e.currentTarget.closest('li')?.contains(range.focusNode)
                  // Pointer down preserves a selection. After capturing it, give
                  // both the dialog and the side panel a real return target.
                  const quote = picked ? textFromDomSelection(range).slice(0, 600) : ''
                  e.currentTarget.focus({ preventScroll: true })
                  onAsk(index, quote)
                }}
              >
                <MessageCircleQuestion size={17} aria-hidden />
              </button>
            </Tooltip>
          </div>
          {step.explanation && (
            <div className="dt-learning-prose study-prose whitespace-pre-line">
              <InlineMathText text={lessonMath(step.explanation)} />
            </div>
          )}
          {checking && (
            <>
              {step.hints.map((hint, i) => (
                <div key={i} className="mb-2 border-l-2 border-border pl-3">
                  <p className="study-meta">{t(`study.help.${i + 1}`)}</p>
                  <p className="study-prose dt-learning-prose whitespace-pre-line">
                    <InlineMathText text={lessonMath(hint)} />
                  </p>
                </div>
              ))}
              <textarea
                aria-label={t('study.stepWork', { n: index + 1 })}
                rows={3}
                className="study-field mt-2 block w-full resize-y"
                placeholder={t('study.stepPlaceholder')}
                maxLength={2000}
                onFocus={() => {
                  if (!active) onFocus(index)
                }}
                value={response}
                onChange={e =>
                  edit({ responses: { ...work.responses, [key]: e.currentTarget.value } })
                }
              />
              {message && (
                <p role="status" className="study-margin mt-2">
                  {message.message}
                </p>
              )}
            </>
          )}
          {checking && active && (
            <div className="practice-step-tools -ml-2 flex flex-wrap items-center">
              {message?.outcome === 'match' ? null : (
                <button
                  type="button"
                  className="study-action text-primary"
                  disabled={busy || !!error || !response.trim()}
                  onClick={() => void send({ action: 'save', work, check: key })}
                >
                  {t('study.checkStep')}
                </button>
              )}
              {message?.outcome !== 'match' && step.hints.length < 3 && (
                <button
                  type="button"
                  className="study-action"
                  disabled={busy || !!error}
                  onClick={() => void send({ action: 'hint', step: key })}
                >
                  <Lightbulb size={15} aria-hidden />
                  {t(`study.getHelp.${step.hints.length + 1}`)}
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </li>
  )
}

function GuidedNavigation({ guide, practice, focus, onFocus, onAgain }: Props) {
  const { t } = useTranslation()
  const { work, view, busy, error } = practice
  const { steps } = guide
  function state(step: Step) {
    const value = work.responses?.[step.step_id]
    if (!value?.trim()) return 'study.unfilled'
    const mark = step.latest_check
    return mark?.observed === value && mark.outcome === 'match' ? 'study.matched' : 'study.filled'
  }
  function jump(index: number) {
    onFocus(index)
    window.requestAnimationFrame(() => {
      const el = document.getElementById(`practice-step-${index}`)
      el?.focus({ preventScroll: true })
      el?.scrollIntoView({ block: 'nearest' })
    })
  }
  const firstBlank = steps.findIndex((s, i) => i < focus && state(s) === 'study.unfilled')
  const current = state(steps[focus])
  return (
    <footer className="border-t border-border pt-3">
      <div className="flex flex-wrap items-center gap-1">
        <button
          type="button"
          className="study-action"
          disabled={!focus}
          onClick={() => jump(focus - 1)}
        >
          {t('study.prevStep')}
        </button>
        <div className="flex flex-wrap" aria-label={t('study.walk')} role="group">
          {steps.map((step, i) => (
            <Tooltip label={t(state(step))} key={step.step_id}>
              <button
                type="button"

                className={
                  i === focus ? 'study-tool bg-muted font-semibold text-primary' : 'study-tool'
                }
                aria-current={i === focus ? 'step' : undefined}

                aria-label={`${t('study.editStep', { n: i + 1 })} · ${t(state(step))}`}
                onClick={() => jump(i)}
              >
                {state(step) === 'study.matched' && <CircleCheck size={14} aria-hidden />}
                {i + 1}
              </button>
            </Tooltip>
          ))}
        </div>
        {focus + 1 < steps.length ? (
          <button
            type="button"
            className="study-action ml-auto text-primary"
            onClick={() => jump(focus + 1)}
          >
            {t(
              current === 'study.unfilled'
                ? 'study.skipStep'
                : current === 'study.matched'
                  ? 'study.nextStep'
                  : 'study.laterStep'
            )}
            <ChevronRight size={15} aria-hidden />
          </button>
        ) : (
          firstBlank >= 0 && (
            <button
              type="button"
              className="study-action ml-auto text-primary"
              onClick={() => jump(firstBlank)}
            >
              {t('study.nextUnfilled', { n: firstBlank + 1 })}
            </button>
          )
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-x-3">
        <p className="study-meta">{t('study.guidedEnd')}</p>
        <button
          className="study-action"
          type="button"
          disabled={busy || !!error}
          onClick={() => onAgain('independent', view.variant)}
        >
          {t('study.tryAlone')}
          <ChevronRight size={15} aria-hidden />
        </button>
      </div>
    </footer>
  )
}

function ShortAnswer({ guide, onJump }: { guide: Guide; onJump: Props['onJump'] }) {
  const { t } = useTranslation()
  return (
    <div>
      {(['compact', 'alternate', 'variation'] as const).map(key =>
        guide[key] ? (
          <section className="mb-6" key={key}>
            <h3 className="study-subhead mb-2">{t(`study.answer.${key}`)}</h3>
            <p className="study-prose dt-learning-prose whitespace-pre-line">
              <InlineMathText text={lessonMath(guide[key])} />
            </p>
          </section>
        ) : null
      )}
      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
        {(['solution', 'rubric'] as const).map(key => {
          const ref = guide[key]
          return ref ? (
            <button
              type="button"
              key={key}
              className="study-action text-primary"
              onClick={() => onJump(ref)}
            >
              {t(`study.role.${key}`)} · {t('study.page', { n: ref.locator })}
              <MoveUpRight size={15} aria-hidden />
            </button>
          ) : null
        })}
        <p className="study-meta">{t(guide.rubric ? 'study.rubricOnly' : 'study.notScored')}</p>
      </div>
    </div>
  )
}

function Variants({ practice, guide, onAgain }: Props) {
  const { t } = useTranslation()
  const { view, busy, error } = practice
  return (
    <footer className="mt-6 border-t border-border pt-5">
      <h3 className="study-subhead mb-2">{t('study.testMyself')}</h3>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="study-action border border-border"
          disabled={busy || !!error}
          onClick={() => onAgain('guided', view.variant)}
        >
          {t('study.mode.guided')}
        </button>
        <button
          type="button"
          className="study-action text-primary"
          disabled={busy || !!error}
          onClick={() => onAgain('independent', view.variant)}
        >
          {t('study.tryAlone')}
          <ChevronRight size={16} aria-hidden />
        </button>
      </div>
      {guide.variants.includes('sibling') && (
        <div className="mt-4">
          <p className="study-meta">{t('study.freshVsTransfer')}</p>
          <div className="flex flex-wrap items-center gap-2">
            {(['sibling', 'reverse'] as const).map(variant => (
              <button
                type="button"
                key={variant}
                className="study-action"
                disabled={busy || !!error}
                onClick={() => onAgain('independent', variant)}
              >
                {t(`study.variant.${variant}`)}
                <ChevronRight size={16} aria-hidden />
              </button>
            ))}
          </div>
        </div>
      )}
    </footer>
  )
}

export default function PracticeGuide(props: Props) {
  const { t } = useTranslation()
  const { guide, practice, focus, onJump, onAgain } = props
  const { tab, onTab, onMove, withMargin } = props
  const full = !!guide.compact
  const { view, busy, error } = practice
  return (
    <section className="practice-lesson flex min-h-0 min-w-0 flex-col" aria-label={t('study.walk')}>
      <div className="practice-tabs flex min-h-12 flex-wrap items-center gap-x-4 border-b border-border px-6">
        {full ? (
          (['steps', 'short', 'figure'] as const).map(value =>
            value !== 'figure' || guide.diagram ? (
              <button
                className="study-tab"
                type="button"
                key={value}
                aria-pressed={tab === value}
                onClick={() => onTab(value)}
              >
                {t(`study.guide.${value}`)}
              </button>
            ) : null
          )
        ) : (
          <span className="study-meta" role="status">
            {t('study.guidedAt', { n: focus + 1, total: guide.steps.length })}
          </span>
        )}
        {view.mode === 'example' && (
          <button
            className="study-action ml-auto text-primary"
            type="button"
            disabled={busy || !!error}
            onClick={() => onAgain('guided', view.variant)}
          >
            {t('study.mode.guided')}
            <ChevronRight size={15} aria-hidden />
          </button>
        )}
      </div>
      <div hidden={tab !== 'steps'} className="study-scroll flex-1">
        <div className="practice-column">
          {view.result && <PracticeResult {...props} />}
          <header className="mb-5">
            <h2 className="study-heading">{guide.method}</h2>
            <p className="study-prose dt-learning-prose mt-3">
              <InlineMathText text={guide.goal} />
            </p>
            <p className="study-prose dt-learning-prose mt-2">
              <InlineMathText text={guide.distinguish} />
            </p>
            {(!withMargin || !full) && (
              <details className="study-margin mt-1">
                <summary className="min-h-11 cursor-pointer py-3 font-medium text-primary">
                  {t('study.whyMethod')}
                </summary>
                <p className="mb-4">
                  <InlineMathText text={guide.principle} />
                </p>
              </details>
            )}
          </header>
          <ol start={full ? 1 : focus + 1}>
            {guide.steps.map(
              (step, i) =>
                (full || focus === i) && (
                  <GuideStep
                    key={step.step_id}
                    step={step}
                    index={i}
                    active={focus === i}
                    {...props}
                  />
                )
            )}
          </ol>
          {full ? <Variants {...props} /> : <GuidedNavigation {...props} />}
        </div>
      </div>
      {full && (
        <div hidden={tab !== 'short'} className="study-scroll flex-1">
          <div className="practice-column">
            <ShortAnswer guide={guide} onJump={onJump} />
            <Variants {...props} />
          </div>
        </div>
      )}
      {guide.diagram && tab === 'figure' && (
        <div className="study-scroll flex-1">
          <div className="practice-column">
            <MappingLab diagram={guide.diagram} trial={props.trial} onMove={onMove} />
          </div>
        </div>
      )}
    </section>
  )
}
