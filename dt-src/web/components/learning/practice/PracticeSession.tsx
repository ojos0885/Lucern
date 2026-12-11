'use client'

import { RewardPulseBanner } from './RewardPulseBanner'
import { type PracticeSessionProps } from './session/sessionTypes'
import { usePracticeQueueController } from './session/usePracticeQueueController'
import { PracticeSessionHeader } from './session/PracticeSessionHeader'
import { PracticeUndoBar } from './session/PracticeUndoBar'
import { PracticeExamReport } from './session/PracticeExamReport'
import { PracticeCompletion } from './session/PracticeCompletion'
import { CurrentPracticeQuestion } from './session/CurrentPracticeQuestion'

export function PracticeSession(props: PracticeSessionProps) {
  const model = usePracticeQueueController(props)
  const { complete, examFinished, examMode, latestPulse, mode, momentum, partnerId, sectionRef } = model
  return (
    <section ref={sectionRef} className="mx-auto w-full max-w-5xl">
      <PracticeSessionHeader {...model} />
      <PracticeUndoBar {...model} />

      {!complete && !examMode && (
        <RewardPulseBanner
          mode={mode}
          partnerId={partnerId}
          momentum={momentum}
          pulse={latestPulse}
        />
      )}
      {examMode && examFinished ? (
        <PracticeExamReport {...model} />
      ) : complete ? (
        <PracticeCompletion {...model} />
      ) : (
        <CurrentPracticeQuestion {...model} />
      )}
    </section>
  )
}
