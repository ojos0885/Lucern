'use client'

import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileSearch,
  Flame,
  Zap,
} from 'lucide-react'
import { randomUuid } from '@/lib/random-uuid'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import type { Scope } from './api'
import { questionLabel, type Start, type Target } from './attempts'
import { studyError } from './core'
import type { PlaybookAnchor, RecognitionDrill } from './papers'
import { updateProgress, type RecognitionReceipt, type RecognitionStats } from './progress'

type Props = {
  scope: Scope
  deck: readonly RecognitionDrill[]
  initialStats?: RecognitionStats | null
  onBack: () => void
  onJumpPaper: (anchor: PlaybookAnchor) => void
  onLaunchPractice: (target: Target) => void
  onStatsUpdated?: () => void
}

const PACES = [3, 6, 10] as const

export default function StepZeroDrill({
  scope,
  deck,
  initialStats,
  onBack,
  onJumpPaper,
  onLaunchPractice,
  onStatsUpdated,
}: Props) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language.startsWith('zh') ? 'zh' : 'en'
  const [index, setIndex] = useState(0)
  const [paceSeconds, setPaceSeconds] = useState<(typeof PACES)[number]>(3)
  const [elapsedMs, setElapsedMs] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [receipt, setReceipt] = useState<RecognitionReceipt | null>(null)
  const [streak, setStreak] = useState(initialStats?.streak ?? 0)
  const [hasSubmitted, setHasSubmitted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const startedAt = useRef<number>(Date.now())

  const safeIndex = deck.length ? index % deck.length : 0
  const item = deck[safeIndex]
  const targetMs = paceSeconds * 1000
  const remainingSec = Math.max(0, (targetMs - elapsedMs) / 1000)
  const overtime = elapsedMs > targetMs

  useEffect(() => {
    if (!hasSubmitted && initialStats?.streak != null) {
      setStreak(initialStats.streak)
    }
  }, [hasSubmitted, initialStats?.streak])

  useEffect(() => {
    startedAt.current = Date.now()
    setElapsedMs(0)
    setSelectedId(null)
    setReceipt(null)
    setError('')
  }, [safeIndex, paceSeconds, item?.drill_id])

  useEffect(() => {
    if (!item || receipt || busy) return
    const timer = window.setInterval(() => {
      setElapsedMs(Date.now() - startedAt.current)
    }, 100)
    return () => window.clearInterval(timer)
  }, [item, receipt, busy])

  if (!deck.length || !item) {
    return (
      <section className="mx-auto max-w-2xl px-6 py-10">
        <p className="study-prose text-muted-foreground">{t('v130Playbook.drillEmpty')}</p>
        <button type="button" className="study-action mt-4" onClick={onBack}>
          <ArrowLeft size={16} aria-hidden />
          {t('v130Playbook.drillBack')}
        </button>
      </section>
    )
  }

  async function pickOption(optionId: string, patternName: string, firstMove: string) {
    if (busy || receipt) return
    const nowElapsed = Math.max(50, Date.now() - startedAt.current)
    setElapsedMs(nowElapsed)
    setSelectedId(optionId)
    setBusy(true)
    setError('')
    try {
      const res = await updateProgress(scope, {
        request_id: randomUuid(),
        base_version: 0,
        recognition: {
          drill_id: item.drill_id,
          source: {
            material_id: item.anchor.material_id,
            revision: item.anchor.revision,
            version: item.anchor.version ?? 1,
            item_id: item.anchor.item_id,
          },
          selected_pattern: patternName,
          selected_first_move: firstMove,
          elapsed_ms: nowElapsed,
          language: lang,
        },
      })
      if (res.recognition) {
        setReceipt(res.recognition)
        setHasSubmitted(true)
        setStreak(res.recognition.streak ?? 0)
        onStatsUpdated?.()
      }
    } catch (reason) {
      setError(studyError(reason, 'v130Playbook.drillSubmitError'))
      setSelectedId(null)
    } finally {
      setBusy(false)
    }
  }

  function enterPractice(mode: Start['mode']) {
    onLaunchPractice({
      start: {
        request_id: randomUuid(),
        mode,
        variant: 'original',
        language: lang,
        source: {
          material_id: item.anchor.material_id,
          revision: item.anchor.revision,
          version: item.anchor.version ?? 1,
          item_id: item.anchor.item_id,
        },
      },
    })
  }

  const fillPct = overtime
    ? 100
    : Math.max(0, Math.min(100, Math.round((remainingSec / paceSeconds) * 100)))

  return (
    <section
      data-step-zero-drill=""
      aria-label={t('v130Playbook.drillHeading')}
      className="study-scroll flex-1 bg-background px-4 py-5 sm:px-6"
    >
      <div className="mx-auto max-w-3xl">
        {/* Top bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="study-action" onClick={onBack}>
              <ArrowLeft size={16} aria-hidden />
              {t('v130Playbook.drillBack')}
            </button>
            <div>
              <h2 className="flex items-center gap-1.5 text-base font-semibold text-foreground">
                <Zap size={17} className="text-primary" aria-hidden />
                {t('v130Playbook.drillHeading')}
              </h2>
              <p className="study-meta text-xs">{t('v130Playbook.drillSubtitle')}</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-secondary px-2.5 py-1 text-xs font-medium text-secondary-foreground tabular-nums">
              {t('v130Playbook.drillProgress', { current: safeIndex + 1, total: deck.length })}
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-warning-surface px-2.5 py-1 text-xs font-semibold text-warning-foreground tabular-nums">
              <Flame size={13} aria-hidden />
              {t('v130Playbook.drillStreak', { n: streak })}
            </span>
          </div>
        </div>

        {/* Pace selector & countdown bar */}
        <div className="mt-4 rounded-xl border border-border bg-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={t('v130Playbook.drillPace')}>
              {PACES.map(sec => (
                <button
                  key={sec}
                  type="button"
                  aria-pressed={paceSeconds === sec}
                  className={
                    paceSeconds === sec
                      ? 'rounded-md border border-primary bg-primary/10 px-2.5 py-1 text-xs font-semibold text-primary'
                      : 'rounded-md border border-border bg-background px-2.5 py-1 text-xs text-muted-foreground hover:bg-muted'
                  }
                  onClick={() => setPaceSeconds(sec)}
                >
                  {t(`v130Playbook.drillPace${sec}`)}
                </button>
              ))}
            </div>
            <span
              role="timer"
              className={
                overtime
                  ? 'inline-flex items-center gap-1 text-xs font-semibold text-danger-text tabular-nums'
                  : 'inline-flex items-center gap-1 text-xs font-semibold text-primary tabular-nums'
              }
            >
              <Clock size={14} aria-hidden />
              {overtime
                ? t('v130Playbook.drillOvertime', { sec: (elapsedMs / 1000).toFixed(1) })
                : t('v130Playbook.drillTimer', { sec: remainingSec.toFixed(1) })}
            </span>
          </div>
          <div className="playbook-timer-track mt-2.5" aria-hidden>
            <div
              className="playbook-timer-fill"
              data-overtime={overtime}
              style={{ width: `${fillPct}%` }}
            />
          </div>

          {/* Real exam question stem (spoiler-free!) */}
          <div className="mt-4 rounded-lg border border-border bg-background p-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-medium text-muted-foreground">
                {item.anchor.paper_title} · {questionLabel(item.anchor.number, t)}
                {item.marks != null && item.marks > 0
                  ? ` · ${t('v130Playbook.marksUnit', { marks: item.marks })}`
                  : ''}
              </span>
              <button
                type="button"
                className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
                onClick={() => onJumpPaper(item.anchor)}
              >
                <FileSearch size={13} aria-hidden />
                {t('v130Playbook.drillLocatePaper', { page: item.anchor.page })}
              </button>
            </div>
            <div className="playbook-math-safe text-base leading-relaxed text-foreground">
              <InlineMathText text={item.stem_preview} />
            </div>
          </div>

          <p className="mt-4 text-sm font-semibold text-foreground">
            {t('v130Playbook.drillQuestionPrompt')}
          </p>

          {/* 4 recognition choices */}
          <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {item.options.map((opt, optIdx) => {
              const picked = selectedId === opt.option_id
              const revealCorrect = Boolean(receipt && opt.is_correct)
              const revealWrong = Boolean(receipt && picked && !opt.is_correct)
              return (
                <button
                  key={opt.option_id}
                  type="button"
                  data-drill-option={opt.option_id}
                  data-correct={opt.is_correct}
                  disabled={busy || Boolean(receipt)}
                  onClick={() => void pickOption(opt.option_id, opt.pattern_name, opt.first_move)}
                  className={
                    revealCorrect
                      ? 'flex flex-col items-start rounded-lg border-2 border-primary bg-success-surface p-3.5 text-left transition-colors'
                      : revealWrong
                        ? 'flex flex-col items-start rounded-lg border-2 border-destructive bg-destructive/10 p-3.5 text-left transition-colors'
                        : 'flex flex-col items-start rounded-lg border border-border bg-background p-3.5 text-left transition-colors hover:border-primary hover:bg-accent/40'
                  }
                >
                  <div className="flex w-full items-baseline justify-between gap-2">
                    <span className="text-sm font-semibold text-foreground">
                      {String.fromCharCode(65 + optIdx)}. <InlineMathText text={opt.pattern_name} />
                    </span>
                    {revealCorrect && (
                      <CheckCircle2 size={16} className="shrink-0 text-success-foreground" aria-hidden />
                    )}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
                    <InlineMathText text={opt.first_move} />
                  </p>
                </button>
              )
            })}
          </div>

          {error && (
            <p role="alert" className="mt-3 text-sm font-medium text-danger-text">
              {t(error)}
            </p>
          )}

          {/* Immediate grading feedback + seamless PracticeRoom handoff */}
          {receipt && (
            <div
              data-drill-feedback=""
              data-passed={receipt.correct}
              role="status"
              className={
                receipt.correct
                  ? 'mt-4 rounded-xl border border-primary/40 bg-success-surface p-4'
                  : 'mt-4 rounded-xl border border-destructive/40 bg-warning-surface p-4'
              }
            >
              <div className="flex items-center gap-2 font-semibold text-foreground">
                {receipt.correct ? (
                  <CheckCircle2 size={18} className="text-success-foreground" aria-hidden />
                ) : (
                  <AlertTriangle size={18} className="text-warning-foreground" aria-hidden />
                )}
                <span>
                  {receipt.correct
                    ? receipt.within_target
                      ? t('v130Playbook.drillCorrectFast')
                      : t('v130Playbook.drillCorrect')
                    : t('v130Playbook.drillWrong')}
                </span>
              </div>
              <p className="mt-2 text-sm leading-relaxed text-foreground">
                <InlineMathText text={receipt.feedback_reason} />
              </p>
              <div className="mt-2.5 flex flex-wrap gap-2 text-xs">
                <span className="rounded-md bg-card px-2 py-1 font-medium text-foreground">
                  {t('v130Playbook.drillCueLabel')}: <InlineMathText text={receipt.cue_highlight} />
                </span>
                <span className="rounded-md bg-card px-2 py-1 font-medium text-foreground">
                  {t('v130Playbook.drillExpectedMove')}:{' '}
                  <InlineMathText text={receipt.expected_first_move} />
                </span>
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-2">
                {receipt.correct ? (
                  receipt.ready_for_practice && (
                    <>
                      <button
                        type="button"
                        className="study-primary"
                        onClick={() => enterPractice('guided')}
                      >
                        {t('v130Playbook.drillEnterPractice')}
                        <ArrowRight size={16} aria-hidden />
                      </button>
                      <button
                        type="button"
                        className="study-action"
                        onClick={() => enterPractice('independent')}
                      >
                        {t('v130Playbook.drillEnterIndependent')}
                      </button>
                    </>
                  )
                ) : (
                  <>
                    <button
                      type="button"
                      className="study-primary"
                      onClick={() => {
                        startedAt.current = Date.now()
                        setElapsedMs(0)
                        setSelectedId(null)
                        setReceipt(null)
                        setError('')
                      }}
                    >
                      {t('v130Playbook.drillRetry')}
                    </button>
                    {receipt.ready_for_practice && (
                      <button
                        type="button"
                        className="study-action"
                        onClick={() => enterPractice('guided')}
                      >
                        {t('v130Playbook.drillPracticeWithGuide')}
                        <ArrowRight size={15} aria-hidden />
                      </button>
                    )}
                  </>
                )}
                {deck.length > 1 && (
                  <button
                    type="button"
                    className="study-action ml-auto"
                    onClick={() => setIndex(prev => (prev + 1) % deck.length)}
                  >
                    {t('v130Playbook.drillNext')}
                    <ArrowRight size={15} aria-hidden />
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
