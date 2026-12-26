import { type MomentumState, type RewardPulse } from '@/lib/feedback-experience'
import { usePocketScratchpadSession } from './usePocketScratchpadSession'
import type { EntryLinks } from '@/lib/notebook-api'
import { type PracticeRef, type PracticeRating, type Phase2LessonInfo } from '@/lib/practice-api'

export interface SavedToastMeta {
  requestId: string
  rating: PracticeRating
  due: number | null
  intervalDays?: number
  previousAnswer: string
  fireCreditedLabels?: string[]
  luckyGuessIntercepted?: boolean
  familiarSkip?: boolean
  pendingConfirmation?: boolean
  confirmedAfterDelay?: boolean
  generativeRecall?: boolean
  fluencyModulated?: boolean
  fluencyOverridden?: boolean
}

export interface LastSavedToast extends SavedToastMeta {
  entryId: number
  workspaceId: string | undefined
  queueIndex: number
  appendedAgain: boolean
  wasFixedAgain: boolean
  previousDue?: number
}

export interface RestoredTurnState {
  queueIndex: number
  entryId: number
  answer: string
  undoNote: string
  seq: number
}


export interface PracticeSessionProps {
  ids?: number[]
  questions?: PracticeRef[]
  onClose: () => void
  backLabel?: string
  fixedRound?: boolean
  cramOnly?: boolean
  phase2NewLesson?: Phase2LessonInfo | null
  sessionSourceCounts?: { practice: number; mastery: number; sprint: number } | null
}

export interface PracticeTurnProps {
  links?: EntryLinks
  pocket: ReturnType<typeof usePocketScratchpadSession>
  id: number
  workspaceId?: string
  restoredAnswer?: string
  restoredUndoNote?: string
  feedbackMode?: 'pure' | 'minimal' | 'partner'
  partnerId?: string
  language?: string
  examMode?: boolean
  cramOnly?: boolean
  isLastExamQuestion?: boolean
  onExamSubmit?: (record: {
    id: number
    question: string
    correct: boolean | null
    answer: string
    persisted?: boolean
  }) => void
  onPulse?: (pulse: RewardPulse | null | undefined) => void
  solvedChallenges?: string[]
  onChallengeSolved?: (reward: { key: string; bonus: number; label: string }) => void
  onUndoMomentum?: (nextState: MomentumState | undefined) => void
  onSaved: (due: number | null, rating: PracticeRating, toastMeta?: SavedToastMeta) => void
  onSkip: () => void
  onDeferCard?: () => void
  onBusy: (busy: boolean) => void
  onRecord?: (rating: PracticeRating | null, replaceLast?: boolean) => void
  canGoPrev?: boolean
  onPrevCard?: () => void
  sessionCorrectCount?: number
  sessionIncorrectCount?: number
}
