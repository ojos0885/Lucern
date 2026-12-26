'use client'

import { playFeedbackTone } from '@/lib/feedback-sound'
import { ArrowRight } from 'lucide-react'
import { reviewTransition } from './turnStateMachine'
import { type PracticeQueueState } from './usePracticeQueueController'
import { PracticeTurn } from './PracticeTurn'

export function CurrentPracticeQuestion({
  armToastTimer,
  cramOnly,
  dueDates,
  examMode,
  examStartedAtMs,
  fixedRound,
  handleUndoToast,
  i18n,
  index,
  lastSavedToast,
  linkFor,
  mode,
  partnerId,
  phase2NewLesson,
  pocket,
  questionWorkspaceId,
  queue,
  recordAnswer,
  restoredTurn,
  roundAgainCount,
  saved,
  saving,
  sessionSourceCounts,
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
  setRestoredTurn,
  setRoundAgainCount,
  setSaved,
  setSaving,
  setSkipped,
  setSolvedChallenges,
  setToastError,
  solvedChallenges,
  soundEnabled,
  t,
  toastBusy,
}: Pick<PracticeQueueState, 'armToastTimer' | 'cramOnly' | 'dueDates' | 'examMode' | 'examStartedAtMs' | 'fixedRound' | 'handleUndoToast' | 'i18n' | 'index' | 'lastSavedToast' | 'linkFor' | 'mode' | 'partnerId' | 'phase2NewLesson' | 'pocket' | 'questionWorkspaceId' | 'queue' | 'recordAnswer' | 'restoredTurn' | 'roundAgainCount' | 'saved' | 'saving' | 'sessionSourceCounts' | 'setAgainCount' | 'setExamFinalSec' | 'setExamFinished' | 'setExamRecords' | 'setIndex' | 'setLastSavedToast' | 'setLatestPulse' | 'setMomentum' | 'setNextDue' | 'setQueue' | 'setRestoredTurn' | 'setRoundAgainCount' | 'setSaved' | 'setSaving' | 'setSkipped' | 'setSolvedChallenges' | 'setToastError' | 'solvedChallenges' | 'soundEnabled' | 't' | 'toastBusy'>) {
  return (
    <>
      <>
        {(phase2NewLesson ||
          (sessionSourceCounts &&
            sessionSourceCounts.practice +
              sessionSourceCounts.mastery +
              sessionSourceCounts.sprint >
              0)) &&
          !examMode && (
          <div
            data-testid="daily-session-phase-banner"
            className="mb-3.5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-primary/25 bg-primary/[0.04] px-3.5 py-2 text-xs"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-primary/15 px-2 py-0.5 font-semibold text-primary">
                {t('closedLoop.phase1BannerBadge')}
              </span>
              {sessionSourceCounts && (
                <span className="tabular-nums text-muted-foreground">
                  {t('closedLoop.phase1SourceMix', {
                    practice: sessionSourceCounts.practice,
                    mastery: sessionSourceCounts.mastery,
                    sprint: sessionSourceCounts.sprint,
                  })}
                </span>
              )}
              {phase2NewLesson && (
                <span className="text-muted-foreground">
                  {t('closedLoop.phase2PreviewLabel', { kp: phase2NewLesson.kp_name })}
                </span>
              )}
            </div>
            {phase2NewLesson && (
              <button
                type="button"
                data-testid="skip-to-phase2-btn"
                disabled={saving}
                onClick={() => {
                  setSkipped(prev => prev + Math.max(0, queue.length - index))
                  setIndex(queue.length)
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-border bg-background px-2.5 py-1 text-[11px] font-medium text-foreground transition hover:bg-muted disabled:opacity-45"
              >
                <span>{t('closedLoop.skipToPhase2Btn')}</span>
                <ArrowRight size={11.5} aria-hidden="true" />
              </button>
            )}
          </div>
        )}
        <PracticeTurn
        links={linkFor(questionWorkspaceId,queue[index].id)}
        pocket={pocket}
          key={`${index}:${queue[index].content_workspace_id}:${queue[index].id}:${restoredTurn && restoredTurn.queueIndex === index && restoredTurn.entryId === queue[index].id ? restoredTurn.seq : 0}`}
          id={queue[index].id}
        workspaceId={questionWorkspaceId}
        restoredAnswer={
          restoredTurn && restoredTurn.queueIndex === index && restoredTurn.entryId === queue[index].id
            ? restoredTurn.answer
            : undefined
        }
        restoredUndoNote={
          restoredTurn && restoredTurn.queueIndex === index && restoredTurn.entryId === queue[index].id
            ? restoredTurn.undoNote
            : undefined
        }
        feedbackMode={examMode ? 'pure' : mode}
        partnerId={partnerId}
        language={i18n.language}
        examMode={examMode}
        isLastExamQuestion={index >= queue.length - 1}
        onExamSubmit={record => {
          setExamRecords(prev => [
            ...prev,
            {
              ...record,
              content_workspace_id: queue[index]?.content_workspace_id,
              content_workspace_name: queue[index]?.content_workspace_name,
            },
          ])
          if (index >= queue.length - 1) {
            setExamFinalSec(
              examStartedAtMs > 0
                ? Math.max(0, Math.floor((Date.now() - examStartedAtMs) / 1000))
                : 0,
            )
            setExamFinished(true)
          } else {
            setIndex(i => i + 1)
          }
        }}
        onPulse={pulse => {
          if (mode === 'pure' || !pulse) return
          setLatestPulse(pulse)
          setMomentum(prev => ({
            comboCount: 0,
            shieldAvailable: false,
            momentumTotal: 0,
            redeemedBounties: prev.redeemedBounties + (pulse.bountyRedeemed ? 1 : 0),
          }))
          playFeedbackTone(pulse.tone, soundEnabled, undefined, {
            comboCount: 0,
          })
        }}
        solvedChallenges={solvedChallenges}
        onChallengeSolved={reward => {
          setSolvedChallenges(prev => (prev.includes(reward.key) ? prev : [...prev, reward.key]))
          if (mode === 'pure') return
          setLatestPulse(prev => ({
            eventId: `lab_${reward.key}`,
            tone: 'insight',
            momentumDelta: 0,
            comboCount: 0,
            shieldAvailable: false,
            shieldConsumed: false,
            bountyRedeemed: false,
            insight: { kind: 'lab_clear', label: reward.label },
            partnerReaction: prev?.partnerReaction ?? null,
          }))
        }}
        onUndoMomentum={nextState => {
          setLatestPulse(null)
          if (nextState) setMomentum(nextState)
        }}
        cramOnly={cramOnly}
        canGoPrev={Boolean(lastSavedToast && lastSavedToast.queueIndex === index - 1) && !saving && !toastBusy}
        onPrevCard={() => {
          if (!lastSavedToast || lastSavedToast.queueIndex !== index - 1 || saving || toastBusy) return
          void handleUndoToast()
        }}
        sessionCorrectCount={saved}
        sessionIncorrectCount={roundAgainCount}
        onBusy={setSaving}
        onRecord={recordAnswer}
        onSaved={(due, rating, toastMeta) => {
          const { appendedAgain, wasFixedAgain } = reviewTransition(rating, fixedRound)
          if (appendedAgain) {
            setQueue(current => [...current, current[index]])
            setRoundAgainCount(value => value + 1)
          } else if (wasFixedAgain) {
            setAgainCount(value => value + 1)
            setRoundAgainCount(value => value + 1)
          } else {
            setSaved(value => value + 1)
          }
          const dueKey = JSON.stringify([questionWorkspaceId, queue[index].id])
          const previousDue = dueDates.current.get(dueKey)
          if (due === null) dueDates.current.delete(dueKey)
          else dueDates.current.set(dueKey, due)
          setNextDue(dueDates.current.size ? Math.min(...dueDates.current.values()) : null)
          setRestoredTurn(null)
          if (toastMeta) {
            setToastError('')
            setLastSavedToast({
              ...toastMeta,
              previousDue,
              entryId: queue[index].id,
              workspaceId: questionWorkspaceId,
              queueIndex: index,
              appendedAgain,
              wasFixedAgain,
            })
            armToastTimer(8000)
          }
          setIndex(value => value + 1)
        }}
        onDeferCard={() => {
          setRestoredTurn(null)
          if (index < queue.length - 1) {
            const currentCard = queue[index]
            if (currentCard) {
              setQueue(current => [...current, currentCard])
            }
            setIndex(value => value + 1)
          } else {
            setSkipped(value => value + 1)
            setIndex(value => value + 1)
          }
        }}
        onSkip={() => {
          setRestoredTurn(null)
          setSkipped(value => value + 1)
          setIndex(value => value + 1)
        }}
      />
      </>
    </>
  )
}
