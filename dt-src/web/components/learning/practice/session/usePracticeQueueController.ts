import { isImeComposing } from '@/lib/ime'
import { isTopLayerOverlayActive } from '@/lib/practice-keyboard'
import { useFeedbackPrefs, type MomentumState, type RewardPulse, type RoundRecap } from '@/lib/feedback-experience'
import { playFeedbackTone } from '@/lib/feedback-sound'
import { setDesktopTaskbarProgress } from '@/lib/desktop-bridge'
import { activeWorkspaceId } from '@/lib/workspace-scope'
import { randomUuid } from '@/lib/random-uuid'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { usePracticeQueueLinks } from './usePracticeQueueLinks'
import { usePocketScratchpadSession } from './usePocketScratchpadSession'
import { getPracticeMomentum, getPracticeRoundRecap, overridePracticeFluency, undoPracticeReview, type PracticeRef, type PracticeRating } from '@/lib/practice-api'
import { invalidatePrefetchedCard, useNextCardPrefetch } from '@/features/review/hooks/useNextCardPrefetch'
import { type LastSavedToast, type RestoredTurnState, type PracticeSessionProps } from './sessionTypes'

export function usePracticeQueueController({
  ids,
  questions,
  onClose,
  backLabel,
  fixedRound = false,
  cramOnly = false,
  phase2NewLesson = null,
  sessionSourceCounts = null,
}: PracticeSessionProps) {
  const sectionRef = useRef<HTMLElement | null>(null)
  const [queue, setQueue] = useState<PracticeRef[]>(
    () => questions ?? (ids ?? []).map(id => ({ id }))
  )
  const [total, setTotal] = useState(queue.length)
  const [skipped, setSkipped] = useState(0)
  const [againCount, setAgainCount] = useState(0)
  const [roundAgainCount, setRoundAgainCount] = useState(0)
  const { t, i18n } = useTranslation()
  const { mode, soundEnabled, partnerId } = useFeedbackPrefs()
  const [momentum, setMomentum] = useState<MomentumState>({
    comboCount: 0,
    shieldAvailable: false,
    momentumTotal: 0,
    redeemedBounties: 0,
  })
  const [latestPulse, setLatestPulse] = useState<RewardPulse | null>(null)
  const [solvedChallenges, setSolvedChallenges] = useState<string[]>([])
  const [sessionRunId, setSessionRunId] = useState(() => `run_${randomUuid()}`)
  const [sessionWorkspaceId] = useState(activeWorkspaceId)
  const linkFor = usePracticeQueueLinks(queue, sessionWorkspaceId || undefined)
  const outcomes = useRef(new Map<string, Map<number, PracticeRating[]>>())
  const startedAtRef = useRef<number>(0)
  useEffect(() => {
    startedAtRef.current = Date.now()
  }, [])
  const [roundRecaps, setRoundRecaps] = useState<Array<{ key: string; workspaceName?: string; recap: RoundRecap }>>([])
  const [recapFailed, setRecapFailed] = useState(false)
  const [recapAttempt, setRecapAttempt] = useState(0)
  const [index, setIndex] = useState(0)
  const questionWorkspaceId =
    queue[index]?.content_workspace_id ?? (sessionWorkspaceId || undefined)
  const queueIds = useMemo(() => queue.map(item => item.id), [queue])
  const resolveQueueItemWorkspace = useCallback(
    (_entryId: number, itemIndex: number) =>
      queue[itemIndex]?.content_workspace_id ?? (sessionWorkspaceId || undefined),
    [queue, sessionWorkspaceId],
  )
  const complete = index >= queue.length
  useNextCardPrefetch({
    queueIds,
    currentIndex: index,
    workspaceId: questionWorkspaceId,
    enabled: !complete && queue.length > 1,
    resolveWorkspaceId: resolveQueueItemWorkspace,
  })
  const rawPocket = usePocketScratchpadSession(questionWorkspaceId)
  const pocket = useMemo(() => {
    const wrapped = { ...rawPocket } as typeof rawPocket & { sessionRunId?: string }
    wrapped.sessionRunId = sessionRunId
    return wrapped
  }, [rawPocket, sessionRunId])
  useEffect(() => {
    if (index > 0) sectionRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })
  }, [index])
  useEffect(() => {
    if (mode === 'pure') return
    let active = true
    Promise.resolve(getPracticeMomentum?.(questionWorkspaceId))
      .then(res => {
        if (active && res && typeof res.comboCount === 'number') setMomentum(res)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [mode, questionWorkspaceId])
  const [saved, setSaved] = useState(0)
  const [saving, setSaving] = useState(false)
  const [nextDue, setNextDue] = useState<number | null>(null)
  const dueDates = useRef(new Map<string, number>())
  const [lastSavedToast, setLastSavedToast] = useState<LastSavedToast | null>(null)
  const [toastBusy, setToastBusy] = useState(false)
  const [toastError, setToastError] = useState('')
  const [restoredTurn, setRestoredTurn] = useState<RestoredTurnState | null>(null)
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const clearToastTimer = useCallback(() => {
    if (toastTimerRef.current !== null) {
      clearTimeout(toastTimerRef.current)
      toastTimerRef.current = null
    }
  }, [])
  const armToastTimer = useCallback(
    (ms = 8000) => {
      clearToastTimer()
      toastTimerRef.current = setTimeout(() => {
        toastTimerRef.current = null
        setLastSavedToast(null)
        setToastError('')
      }, ms)
    },
    [clearToastTimer]
  )
  useEffect(() => () => clearToastTimer(), [clearToastTimer])

  const handleUndoToast = useCallback(async () => {
    if (!lastSavedToast || toastBusy) return
    clearToastTimer()
    setToastBusy(true)
    setToastError('')
    try {
      const undone = await undoPracticeReview(
        lastSavedToast.entryId,
        lastSavedToast.requestId,
        lastSavedToast.workspaceId
      )
      setLatestPulse(null)
      if (undone?.momentum_state) setMomentum(undone.momentum_state)
      // R73 P3-3: Refresh growth overview after atomic undo so heatmap / weekly rhythm update immediately.
      void import('@/lib/study-style')
        .then(({ getStudyStyleMode }) => {
          if (getStudyStyleMode() === 'pure') return
          return import('@/lib/growth-api').then((m) =>
            m.getGrowthOverview(lastSavedToast.workspaceId).then((ov) => m.publishGrowthOverview(ov))
          )
        })
        .catch(() => {})
      const wsKey = lastSavedToast.workspaceId ?? ''
      const wsOutcomes = outcomes.current.get(wsKey)
      if (wsOutcomes) {
        const attempts = wsOutcomes.get(lastSavedToast.entryId) ?? []
        attempts.pop()
        if (attempts.length) wsOutcomes.set(lastSavedToast.entryId, attempts)
        else wsOutcomes.delete(lastSavedToast.entryId)
      }
      // Undo only this workspace's latest rating. An earlier pass of
      // the same card can still have a valid due date in this round.
      const dueKey = JSON.stringify([lastSavedToast.workspaceId, lastSavedToast.entryId])
      if (lastSavedToast.previousDue === undefined) dueDates.current.delete(dueKey)
      else dueDates.current.set(dueKey, lastSavedToast.previousDue)
      setNextDue(dueDates.current.size ? Math.min(...dueDates.current.values()) : null)
      if (lastSavedToast.appendedAgain) {
        setQueue(curr => curr.slice(0, -1))
        setRoundAgainCount(v => Math.max(0, v - 1))
      } else if (lastSavedToast.wasFixedAgain) {
        setAgainCount(v => Math.max(0, v - 1))
        setRoundAgainCount(v => Math.max(0, v - 1))
      } else {
        setSaved(v => Math.max(0, v - 1))
      }
      invalidatePrefetchedCard(lastSavedToast.entryId, lastSavedToast.workspaceId)
      setRestoredTurn({
        queueIndex: lastSavedToast.queueIndex,
        entryId: lastSavedToast.entryId,
        answer: lastSavedToast.previousAnswer,
        undoNote: t('Review undone — the previous review state is back.'),
        seq: Date.now(),
      })
      setIndex(lastSavedToast.queueIndex)
      setLastSavedToast(null)
    } catch (err) {
      setToastError(err instanceof Error ? err.message : String(err))
    } finally {
      setToastBusy(false)
    }
  }, [clearToastTimer, lastSavedToast, t, toastBusy])

  const handleOverrideToastFluency = useCallback(async () => {
    if (!lastSavedToast || toastBusy) return
    clearToastTimer()
    setToastBusy(true)
    setToastError('')
    try {
      const result = await overridePracticeFluency(
        lastSavedToast.entryId,
        lastSavedToast.requestId,
        lastSavedToast.workspaceId
      )
      const wsKey = lastSavedToast.workspaceId ?? ''
      const wsOutcomes = outcomes.current.get(wsKey)
      const attempts = wsOutcomes?.get(lastSavedToast.entryId)
      if (attempts && attempts.length > 0) {
        attempts[attempts.length - 1] = result.rating
      }
      if (result.due_at !== null && result.due_at !== undefined) {
        dueDates.current.set(
          JSON.stringify([lastSavedToast.workspaceId, lastSavedToast.entryId]),
          result.due_at
        )
        setNextDue(Math.min(...dueDates.current.values()))
      }
      setLastSavedToast(prev =>
        prev
          ? {
              ...prev,
              due: result.due_at,
              intervalDays: result.interval_days,
              rating: result.rating,
              fluencyModulated: result.fluency_modulated,
              fluencyOverridden: result.fluency_overridden,
            }
          : null
      )
      armToastTimer(8000)
    } catch (err) {
      setToastError(err instanceof Error ? err.message : String(err))
    } finally {
      setToastBusy(false)
    }
  }, [armToastTimer, clearToastTimer, lastSavedToast, toastBusy])

  useEffect(() => {
    if (!lastSavedToast || toastBusy) return
    const onUndoKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || isImeComposing(event)) return
      if (isTopLayerOverlayActive(event.target, sectionRef.current)) return
      if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey) return
      if (event.key.toLowerCase() !== 'z') return
      const target = event.target
      if (
        target instanceof Element &&
        target.closest('input:not([type="radio"]):not([type="checkbox"]), textarea, select, [contenteditable="true"]')
      ) {
        return
      }
      event.preventDefault()
      void handleUndoToast()
    }
    window.addEventListener('keydown', onUndoKey)
    return () => window.removeEventListener('keydown', onUndoKey)
  }, [handleUndoToast, lastSavedToast, toastBusy])
  const [examMode, setExamMode] = useState(false)
  const [examStartedAtMs, setExamStartedAtMs] = useState(0)
  const [examFinalSec, setExamFinalSec] = useState(0)
  const [examRecords, setExamRecords] = useState<
    Array<{
      id: number
      question: string
      correct: boolean | null
      answer: string
      content_workspace_id?: string
      content_workspace_name?: string
      persisted?: boolean
    }>
  >([])
  const [examFinished, setExamFinished] = useState(false)

  function drillExamMisses() {
    const missedIds = new Set(examRecords.filter(r => r.correct === false).map(r => r.id))
    const missedRefs: PracticeRef[] = []
    const seen = new Set<number>()
    for (const rec of examRecords) {
      if (!missedIds.has(rec.id) || seen.has(rec.id)) continue
      seen.add(rec.id)
      missedRefs.push({
        id: rec.id,
        content_workspace_id: rec.content_workspace_id,
        content_workspace_name: rec.content_workspace_name,
      })
    }
    if (!missedRefs.length) return
    setExamMode(false)
    setExamFinished(false)
    setExamRecords([])
    setExamStartedAtMs(0)
    setExamFinalSec(0)
    setQueue(missedRefs)
    setTotal(missedRefs.length)
    setIndex(0)
    setSaved(0)
    setSkipped(0)
    setAgainCount(0)
    setRoundAgainCount(0)
  }

  function toggleExamMode() {
    if (examMode) {
      setExamMode(false)
      setExamFinished(false)
      setExamRecords([])
      setExamStartedAtMs(0)
      setExamFinalSec(0)
    } else {
      setExamMode(true)
      setExamFinished(false)
      setExamRecords([])
      setExamStartedAtMs(Date.now())
      setExamFinalSec(0)
    }
  }
  function recordAnswer(rating: PracticeRating | null, replaceLast = false) {
    const item = queue[index]
    const wsKey = questionWorkspaceId ?? ''
    const workspaceOutcomes = outcomes.current.get(wsKey) ?? new Map<number, PracticeRating[]>()
    outcomes.current.set(wsKey, workspaceOutcomes)
    const attempts = workspaceOutcomes.get(item.id) ?? []
    if (!rating || replaceLast) attempts.pop()
    if (rating) attempts.push(rating)
    if (attempts.length) workspaceOutcomes.set(item.id, attempts)
    else workspaceOutcomes.delete(item.id)
  }
  const retryMistakes = useCallback(() => {
    const mistakeIds = new Set<number>()
    for (const [, wsMap] of outcomes.current) {
      for (const [entryId, attempts] of wsMap) {
        const last = attempts[attempts.length - 1]
        if (last === 'again' || last === 'hard') mistakeIds.add(entryId)
      }
    }
    for (const entry of roundRecaps) {
      for (const item of entry.recap.items) {
        const enriched = item as { is_correct?: boolean | null; rating?: string }
        if (enriched.is_correct === false || enriched.rating === 'again' || item.is_mistake) {
          mistakeIds.add(item.id)
        }
      }
    }
    const nextRefs = queue.filter((ref) => mistakeIds.has(ref.id))
    const deduped: PracticeRef[] = []
    const seen = new Set<string>()
    for (const ref of nextRefs) {
      const k = `${ref.content_workspace_id ?? ''}:${ref.id}`
      if (seen.has(k)) continue
      seen.add(k)
      deduped.push(ref)
    }
    if (!deduped.length) return
    outcomes.current.clear()
    dueDates.current.clear()
    startedAtRef.current = Date.now()
    setSessionRunId(`run_${randomUuid()}`)
    setQueue(deduped)
    setTotal(deduped.length)
    setIndex(0)
    setSaved(0)
    setSkipped(0)
    setAgainCount(0)
    setRoundAgainCount(0)
    setNextDue(null)
    setRoundRecaps([])
    setRecapFailed(false)
    setLastSavedToast(null)
    setRestoredTurn(null)
  }, [queue, roundRecaps])

  useEffect(() => {
    setDesktopTaskbarProgress(complete ? -1 : total > 0 ? saved / total : -1)
    return () => setDesktopTaskbarProgress(-1)
  }, [complete, saved, total])
  useEffect(() => {
    if (!complete || mode === 'pure') return
    let active = true
    const groups = Array.from(outcomes.current, ([workspaceId, ratings]) => {
      const workspaceName = queue.find(item =>
        (item.content_workspace_id ?? sessionWorkspaceId) === workspaceId
      )?.content_workspace_name
      return {
        workspaceId,
        workspaceName,
        entries: Array.from(ratings, ([id, attempts]) => [id, attempts[attempts.length - 1]] as const),
      }
    })
    const durationSec = Math.max(0, Math.round((Date.now() - startedAtRef.current) / 1000))
    const requests = groups.flatMap(({ workspaceId, workspaceName, entries }) => {
      const batches = []
      for (let offset = 0; offset < entries.length; offset += 100) {
        const batch = entries.slice(offset, offset + 100)
        const key = JSON.stringify([workspaceId, offset, partnerId])
        batches.push(getPracticeRoundRecap({
          ids: batch.map(([id]) => id),
          again_ids: batch.filter(([, rating]) => rating === 'again').map(([id]) => id),
          partner_id: partnerId,
          language: i18n.language,
          duration_sec: Math.min(86400, durationSec),
          capture_memory: mode === 'partner',
          session_run_id: sessionRunId,
        } as Parameters<typeof getPracticeRoundRecap>[0], workspaceId).then(recap => ({ key, workspaceName, recap })))
      }
      return batches
    })
    void Promise.allSettled(requests).then(results => {
      if (!active) return
      const completed = results.flatMap(result =>
        result.status === 'fulfilled' && result.value.recap?.items?.length ? [result.value] : []
      )
      setRoundRecaps(completed)
      setRecapFailed(results.some(result => result.status === 'rejected'))
      if (completed.length > 0) playFeedbackTone('gate_clear', soundEnabled)
    })
    return () => {
      active = false
    }
  }, [complete, i18n.language, mode, partnerId, queue, recapAttempt, sessionRunId, sessionWorkspaceId, soundEnabled])


  return {
    againCount,
    armToastTimer,
    backLabel,
    complete,
    cramOnly,
    drillExamMisses,
    dueDates,
    examFinalSec,
    examFinished,
    examMode,
    examRecords,
    examStartedAtMs,
    fixedRound,
    handleOverrideToastFluency,
    handleUndoToast,
    i18n,
    index,
    lastSavedToast,
    latestPulse,
    linkFor,
    mode,
    momentum,
    nextDue,
    onClose,
    partnerId,
    phase2NewLesson,
    pocket,
    questionWorkspaceId,
    questions,
    queue,
    recapFailed,
    recordAnswer,
    restoredTurn,
    retryMistakes,
    roundAgainCount,
    roundRecaps,
    saved,
    saving,
    sectionRef,
    sessionRunId,
    sessionSourceCounts,
    sessionWorkspaceId,
    setAgainCount,
    setExamFinalSec,
    setExamFinished,
    setExamRecords,
    setIndex,
    setLastSavedToast,
    setLatestPulse,
    setMomentum,
    setNextDue,
    setQueue,
    setRecapAttempt,
    setRestoredTurn,
    setRoundAgainCount,
    setSaved,
    setSaving,
    setSkipped,
    setSolvedChallenges,
    setToastError,
    skipped,
    solvedChallenges,
    soundEnabled,
    t,
    toastBusy,
    toastError,
    toggleExamMode,
    total,
  }
}

export type PracticeQueueState = ReturnType<typeof usePracticeQueueController>
