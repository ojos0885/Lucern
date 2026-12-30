import { flashKeycapEcho } from '@/lib/keycap-echo'
import { playSubtleFoley } from '@/lib/feedback-sound'
import { extractImageOcclusion } from '../ImageOcclusionReviewCard'
import { gradeSubjectiveSubmission, type SubjectiveGradeResponse, type TransferVerifyResult } from '@/lib/closed-loop-api'
import { randomUuid } from '@/lib/random-uuid'
import { scopedUrl } from '@/lib/workspace-scope'
import { browserStorage } from '@/shared/storage'
import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useVoiceRecorder } from '@/hooks/useVoiceRecorder'
import { bookRoute } from '@/lib/learning-routes'
import { parseLectureSourceAnchor } from '@/lib/learning-browser'
import { practiceDraftKey } from '@/lib/answer-drafts'
import { useAnswerDraft } from '@/hooks/useAnswerDraft'
import { appealPracticeReview, getPracticeReference, listPracticeAppeals, getPracticeQuestion, PracticeRequestError, savePracticeReview, suspendPracticeCard, type AppealReason, type PracticeAppeal, type PracticeCheckMisconception, type PracticeCheckPrereqRootCause, type PracticeConfidence, type PracticeQuestion, type PracticeRating, type RecallDraftGradeResult } from '@/lib/practice-api'
import {
  invalidatePrefetchedCard,
  readPrefetchedPracticeAppeals,
  readPrefetchedPracticeQuestion,
} from '@/features/review/hooks/useNextCardPrefetch'
import { inferClientAssessmentModality, type AssessmentModality } from '@/lib/practice-source-clean'
import { type SavedToastMeta, type PracticeTurnProps } from './sessionTypes'
import { gradeWithPyodide } from './gradeWithPyodide'
import { parseVideoTimestampSectionId } from '@/lib/video-segment-hints'

function readImageAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Failed to read image'))
    reader.readAsDataURL(file)
  })
}

export function usePracticeTurn({
  links,
  pocket,
  id,
  workspaceId,
  restoredAnswer,
  restoredUndoNote,
  feedbackMode,
  partnerId,
  language,
  examMode = false,
  cramOnly = false,
  isLastExamQuestion = false,
  onExamSubmit,
  onPulse,
  solvedChallenges,
  onChallengeSolved,
  onSaved,
  onSkip,
  onBusy,
  onRecord,
}: PracticeTurnProps) {
  const { t, i18n } = useTranslation()
  const [question, setQuestion] = useState<PracticeQuestion | null>(null)
  const [answer, setAnswer] = useState(restoredAnswer ?? '')
  const answerInputRef = useRef<HTMLTextAreaElement | null>(null)
  const [revealed, setRevealed] = useState(false)
  const [reference, setReference] = useState<{ correct_answer: string; explanation: string } | null>(null)
  const [checkMisconception, setCheckMisconception] = useState<PracticeCheckMisconception | null>(null)
  const [checkPrereqRootCause, setCheckPrereqRootCause] = useState<PracticeCheckPrereqRootCause | null>(null)
  const [checkModality, setCheckModality] = useState<AssessmentModality | null>(null)
  const [activeRemediation, setActiveRemediation] = useState<'none' | 'micro' | 'transfer' | 'ladder'>('none')
  const [ladderCleared, setLadderCleared] = useState(false)
  const [leechSuspending, setLeechSuspending] = useState(false)
  const [correct, setCorrect] = useState<boolean | null>(null)
  const [spoilerRevealed, setSpoilerRevealed] = useState(false)
  const [optimisticPhase, setOptimisticPhase] = useState<'idle' | 'checking' | 'rating'>('idle')
  const [optimisticRating, setOptimisticRating] = useState<PracticeRating | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [conflict, setConflict] = useState(false)
  const [reload, setReload] = useState(0)
  const draftKey = practiceDraftKey(id)
  const restoreDraft = useCallback((payload: Record<string, unknown>) => {
    if (revealed) return
    setAnswer(typeof payload.answer === 'string' ? payload.answer : '')
  }, [revealed])
  const draft = useAnswerDraft('practice', draftKey, restoreDraft, workspaceId)
  function changeAnswer(value: string) {
    setAnswer(value)
    draft.controller?.update({ answer: value })
  }
  function insertSymbol(symbol: string) {
    if (revealed || busy) return
    const input = answerInputRef.current
    if (!input) {
      changeAnswer(answer + symbol)
      return
    }
    const start = input.selectionStart ?? answer.length
    const end = input.selectionEnd ?? answer.length
    const next = answer.slice(0, start) + symbol + answer.slice(end)
    changeAnswer(next)
    requestAnimationFrame(() => {
      input.focus()
      const cursor = start + symbol.length
      input.setSelectionRange(cursor, cursor)
    })
  }
  const pending = useRef(false)
  const cardActiveMsRef = useRef<number>(0)
  const cardResumeAtRef = useRef<number | null>(null)
  const pauseCardClock = useCallback(() => {
    if (cardResumeAtRef.current !== null) {
      cardActiveMsRef.current += Math.max(0, performance.now() - cardResumeAtRef.current)
      cardResumeAtRef.current = null
    }
    return Math.min(300_000, Math.max(0, Math.round(cardActiveMsRef.current)))
  }, [])
  const [confidence, setConfidence] = useState<PracticeConfidence | null>(null)
  const [recallFirstMode, setRecallFirstMode] = useState(false)
  const [recallDraft, setRecallDraft] = useState('')
  const [choicesUnlocked, setChoicesUnlocked] = useState(false)
  const [recallDraftResult, setRecallDraftResult] = useState<RecallDraftGradeResult | null>(null)
  const undoNote = restoredUndoNote ?? ''
  const mounted = useRef(false)
  // T15 appeal: the disputed answer/verdict is stored server-side.
  const [appealOpen, setAppealOpen] = useState(false)
  const [appealReason, setAppealReason] = useState<AppealReason>('calculation_error')
  const [appealNote, setAppealNote] = useState('')
  const [appealSaved, setAppealSaved] = useState<PracticeAppeal | null>(null)
  const [appealBusy, setAppealBusy] = useState(false)
  const [transferVerdict, setTransferVerdict] = useState<TransferVerifyResult['verdict'] | null>(null)
  const [handwrittenImg, setHandwrittenImg] = useState<{ name: string; dataUrl: string } | null>(null)
  const [handwrittenPages, setHandwrittenPages] = useState<Array<{ name: string; dataUrl: string }>>([])
  const {open: pocketOpen, setOpen: setPocketOpen, setListening: setPocketListening, register} = pocket
  const sessionRunId = (pocket as { sessionRunId?: string } | undefined)?.sessionRunId
  const [sourceMaterialState, setSourceMaterialState] = useState<{ entryId: number; href: string } | null>(null)
  const sourceMaterialHref = sourceMaterialState?.entryId === id ? sourceMaterialState.href : ''
  const handwrittenFileRef = useRef<HTMLInputElement | null>(null)
  const [rubricGrade, setRubricGrade] = useState<SubjectiveGradeResponse | null>(null)
  const [rubricBusy, setRubricBusy] = useState(false)
  const voiceDictation = useVoiceRecorder(
    useCallback(
      (spoken: string) => {
        const clean = spoken.trim()
        if (!clean) return
        setAnswer(prev => {
          const next = prev.trim() ? `${prev.trim()} ${clean}` : clean
          draft.controller?.update({ answer: next })
          return next
        })
      },
      [draft.controller],
    ),
  )
  // Changing recorder state must not reset the current question.
  const stopDictation = useEffectEvent(() => voiceDictation.stop())
  const [pyodideSandboxReport, setPyodideSandboxReport] = useState<{
    passed: boolean | null
    testsRun: number
    counterexample: { input: string; expected: string; actual: string } | null
    error?: string
  } | null>(null)
  const examSubmission = useRef<{
    typedAnswer: string
    image: string
    displayAnswer: string
    review: Parameters<typeof savePracticeReview>[1]
  } | null>(null)

  async function attachHandwrittenFile(file?: File) {
    if (!file || !file.type.startsWith('image/')) return
    setError('')
    try {
      const dataUrl = await readImageAsDataUrl(file)
      const nextItem = { name: file.name || 'scratchpad.png', dataUrl }
      setHandwrittenImg(nextItem)
      setHandwrittenPages(prev => [...prev, nextItem].slice(-6))
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  useEffect(() => register(JSON.stringify([workspaceId, id]), shots => {
    setHandwrittenPages(previous => [...previous, ...shots].slice(-6))
    setHandwrittenImg(shots[shots.length - 1])
  }), [id, register, workspaceId])

  const entryMaterialId = question?.entry.material_id || ''
  useEffect(() => {
    if (!entryMaterialId) return
    const mat = links?.material
        if (!mat || mat.status !== 'ok') {
          setSourceMaterialState({ entryId: id, href: '' })
          return
        }
        if (mat.kind === 'book') {
          setSourceMaterialState({
            entryId: id,
            href: scopedUrl(bookRoute(mat.material_id, mat.section_id, workspaceId), workspaceId),
          })
          return
        }
        if (!mat.workspace_id) {
          setSourceMaterialState({ entryId: id, href: '' })
          return
        }
        const q = new URLSearchParams()
        if (mat.material_id) q.set('material', mat.material_id)
        const videoSec = parseVideoTimestampSectionId(
          mat.section_id || question?.entry.section_id,
        )
        if (videoSec !== null) {
          q.set('at', String(videoSec))
          q.set('videoStart', String(videoSec))
        } else if (mat.page) {
          q.set('unit', String(mat.page))
        }
        if (mat.bbox && mat.bbox.length === 4) {
          q.set('bbox', mat.bbox.join(','))
          q.set('bboxSpace', 'normalised')
        }
        q.set('from', 'practice')
        q.set('question', String(id))
        setSourceMaterialState({
          entryId: id,
          href: scopedUrl(`/learning/reading/${encodeURIComponent(mat.workspace_id)}?${q.toString()}`, workspaceId),
        })
  }, [entryMaterialId, id, links, question?.entry.section_id, workspaceId])

  function handleAnswerPaste(event: React.ClipboardEvent<HTMLTextAreaElement>) {
    const items = event.clipboardData?.items
    if (!items) return
    for (const item of Array.from(items)) {
      if (item.type.startsWith('image/')) {
        const file = item.getAsFile()
        if (file) {
          event.preventDefault()
          void attachHandwrittenFile(file)
          return
        }
      }
    }
  }

  async function gradeWithRubric() {
    if (pending.current || rubricBusy || !question) return
    if (!answer.trim() && !handwrittenImg) return
    pending.current = true
    pauseCardClock()
    setRubricBusy(true)
    setBusy(true)
    onBusy(true)
    setError('')
    try {
      const res = await gradeSubjectiveSubmission(
        id,
        {
          user_answer: answer,
          image_base64: handwrittenImg?.dataUrl || '',
          language: language || 'zh',
        },
        workspaceId
      )
      setRubricGrade(res)
      setCorrect(res.passed)
      setRevealed(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      pending.current = false
      setRubricBusy(false)
      setBusy(false)
      onBusy(false)
    }
  }

  async function submitExamTurn() {
    if (pending.current || !question || !onExamSubmit || conflict) return
    pending.current = true
    const examRtMs = pauseCardClock()
    setBusy(true)
    onBusy(true)
    setError('')
    try {
      const image = handwrittenImg?.dataUrl || ''
      let prepared = examSubmission.current
      if (prepared && (prepared.typedAnswer !== answer || prepared.image !== image)) {
        prepared = null
        examSubmission.current = null
      }
      let verdictBool: boolean | null = null
      let displayAnswer = prepared?.displayAnswer ?? answer
      if (!prepared) {
        let gradeToken: string | undefined
        if (image) {
          const grade = await gradeSubjectiveSubmission(
            id,
            { user_answer: answer, image_base64: image, language: language || 'zh', exam_mode: true },
            workspaceId
          )
          verdictBool = grade.passed
          gradeToken = grade.grade_token
          if (!answer.trim() && grade.transcribed_steps?.length) {
            displayAnswer = grade.transcribed_steps.join('\n')
          }
        } else {
          const { verdict } = await gradeWithPyodide(id, answer, workspaceId, language || 'zh')
          verdictBool = verdict.correct
        }
        if (verdictBool !== null) {
          prepared = {
            typedAnswer: answer,
            image,
            displayAnswer,
            review: {
              request_id: randomUuid(),
              version: question.state.version,
              rating: verdictBool ? 'good' : 'again',
              answer,
              response_time_ms: examRtMs,
              ...(gradeToken ? { grade_token: gradeToken } : {}),
              ...(confidence ? { confidence } : {}),
              ...(sessionRunId ? { session_run_id: sessionRunId } : {}),
              ...(cramOnly ? { cram_only: true } : {}),
              language: language || 'zh',
            },
          }
          // A lost response can follow a successful commit. Retry the original
          // payload and grade token so the server returns the same receipt.
          examSubmission.current = prepared
        }
      }

      if (prepared) {
        const saved = await savePracticeReview(id, prepared.review, workspaceId)
        verdictBool = saved.correct
        draft.controller?.complete()
        onRecord?.(saved.rating)
        examSubmission.current = null
      }

      onExamSubmit({
        id,
        question: question.entry.question,
        correct: verdictBool,
        answer: displayAnswer,
        persisted: prepared !== null,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      if (err instanceof PracticeRequestError && err.status === 409) setConflict(true)
    } finally {
      pending.current = false
      setBusy(false)
      onBusy(false)
    }
  }
  const submission = useRef<{
    request_id: string
    version: number
    rating: PracticeRating
    answer: string
    self_report?: boolean
    grade_token?: string
    confidence?: PracticeConfidence
    response_time_ms?: number
    manual_rating?: boolean
  } | null>(null)
  useEffect(() => {
    if (!question || revealed || busy || conflict) return
    const updateClock = () => {
      if (document.hidden || !document.hasFocus() || pending.current) {
        pauseCardClock()
      } else {
        cardResumeAtRef.current ??= performance.now()
      }
    }
    updateClock()
    document.addEventListener('visibilitychange', updateClock)
    window.addEventListener('blur', pauseCardClock)
    window.addEventListener('focus', updateClock)
    return () => {
      pauseCardClock()
      document.removeEventListener('visibilitychange', updateClock)
      window.removeEventListener('blur', pauseCardClock)
      window.removeEventListener('focus', updateClock)
    }
  }, [busy, conflict, pauseCardClock, question, revealed])
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])
  // An appeal recorded in an earlier visit is shown again rather than hidden.
  useEffect(() => {
    let active = true
    if (reload === 0 && restoredUndoNote === undefined) {
      const prefetchedAppeals = readPrefetchedPracticeAppeals(id, workspaceId) as
        | PracticeAppeal[]
        | undefined
      if (prefetchedAppeals !== undefined) {
        if (prefetchedAppeals.length > 0) setAppealSaved(prefetchedAppeals[0])
        return () => {
          active = false
        }
      }
    }
    void listPracticeAppeals(id, workspaceId)
      .then(rows => {
        if (active && rows.length > 0) setAppealSaved(rows[0])
      })
      .catch(() => {
        // No appeals endpoint/offline: the question still works.
      })
    return () => {
      active = false
    }
  }, [id, reload, restoredUndoNote, workspaceId])
  useEffect(() => {
    let active = true
    setTransferVerdict(null)
    setConfidence(null)
    setRecallDraft('')
    setRecallDraftResult(null)
    setChoicesUnlocked(false)
    setCheckMisconception(null)
    setCheckPrereqRootCause(null)
    setCheckModality(null)
    setActiveRemediation('none')
    setLadderCleared(false)
    setHandwrittenImg(null)
    setHandwrittenPages([])
    stopDictation()

    const applyQuestion = (result: PracticeQuestion) => {
      if (!active) return
      setQuestion(result)
      cardActiveMsRef.current = 0
      cardResumeAtRef.current = null
      const pref = browserStorage.readRaw('local', 'dt_recall_first_pref')
      if (pref === 'on') {
        setRecallFirstMode(true)
        setChoicesUnlocked(false)
      } else {
        setRecallFirstMode(false)
        setChoicesUnlocked(true)
      }
    }

    if (reload === 0 && restoredUndoNote === undefined) {
      const prefetched = readPrefetchedPracticeQuestion(id, workspaceId)
      if (prefetched) {
        applyQuestion(prefetched)
        return () => {
          active = false
        }
      }
    }

    void getPracticeQuestion(id, workspaceId)
      .then(applyQuestion)
      .catch(err => {
        if (active) setError(String(err.message || err))
      })
    return () => {
      active = false
    }
  }, [id, reload, restoredUndoNote, workspaceId])

  async function reveal() {
    if (handwrittenImg) {
      await gradeWithRubric()
      return
    }
    if (pending.current || !question) return
    pending.current = true
    pauseCardClock()
    // <16ms local optimistic tactile + checking feedback before server roundtrip.
    flashKeycapEcho('[data-practice-enter-target="true"]')
    setOptimisticPhase('checking')
    setBusy(true)
    onBusy(true)
    setError('')
    try {
      const { verdict, report } = await gradeWithPyodide(id, answer, workspaceId, language || 'zh')
      setPyodideSandboxReport(report)
      setCorrect(verdict.correct)
      setSpoilerRevealed(verdict.correct === true)
      if (verdict.correct_answer !== undefined || verdict.explanation !== undefined) {
        setReference({
          correct_answer: verdict.correct_answer ?? '',
          explanation: verdict.explanation ?? '',
        })
      }
      setCheckMisconception(verdict.misconception ?? null)
      setCheckPrereqRootCause(verdict.prerequisite_root_cause ?? null)
      setCheckModality(
        (verdict.assessment_modality as AssessmentModality | undefined) ??
          (question?.assessment_modality as AssessmentModality | undefined) ??
          inferClientAssessmentModality(question?.entry),
      )
      setRevealed(true)
      playSubtleFoley('card_flip')
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      pending.current = false
      setOptimisticPhase('idle')
      setBusy(false)
      onBusy(false)
    }
  }
  function retryWrongAnswer() {
    if (pending.current) return
    setRevealed(false)
    setCorrect(null)
    setSpoilerRevealed(false)
    setReference(null)
    setCheckMisconception(null)
    setCheckPrereqRootCause(null)
    setError('')
    setOptimisticPhase('idle')
    setOptimisticRating(null)
    submission.current = null
  }
  async function showReference() {
    if (reference) {
      setSpoilerRevealed(true)
      return
    }
    if (pending.current) return
    pending.current = true
    setBusy(true)
    onBusy(true)
    setError('')
    try {
      setReference(await getPracticeReference(id, workspaceId, 'post_attempt_flip'))
      setSpoilerRevealed(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      pending.current = false
      setBusy(false)
      onBusy(false)
    }
  }
  async function handleSuspendLeech() {
    if (pending.current || leechSuspending) return
    pending.current = true
    setLeechSuspending(true)
    setBusy(true)
    onBusy(true)
    setError('')
    try {
      await suspendPracticeCard(id, true, workspaceId)
      onSkip()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      pending.current = false
      setLeechSuspending(false)
      setBusy(false)
      onBusy(false)
    }
  }
  async function rate(rating: PracticeRating, selfReport = false, manualRating = false) {
    if (pending.current || !question || conflict) return
    pending.current = true
    const netRtMs = pauseCardClock()
    // <16ms local optimistic rating highlight while server persists review.
    setOptimisticPhase('rating')
    setOptimisticRating(rating)
    setBusy(true)
    onBusy(true)
    setError('')
    // Retrying a lost response must reuse its ID and exact payload.
    const effectiveAnswer =
      answer.trim() || (rubricGrade?.transcribed_steps?.length ? rubricGrade.transcribed_steps.join('\n') : answer)
    submission.current ??= {
      request_id: randomUuid(),
      version: question.state.version,
      rating,
      answer: effectiveAnswer,
      self_report: selfReport,
      response_time_ms: netRtMs,
      ...(manualRating ? { manual_rating: true } : {}),
      ...(rubricGrade?.grade_token ? { grade_token: rubricGrade.grade_token } : {}),
      ...(confidence ? { confidence } : {}),
      ...(sessionRunId ? { session_run_id: sessionRunId } : {}),
      ...(cramOnly ? { cram_only: true } : {}),
      ...(feedbackMode && feedbackMode !== 'pure'
        ? { language: language || 'zh' }
        : {}),
    }
    try {
      const result = await savePracticeReview(id, submission.current, workspaceId)
      invalidatePrefetchedCard(id, workspaceId)
      // The graded answer is now authoritative: the draft must not linger as a
      // second, staler copy of the same attempt.
      draft.controller?.complete()
      onRecord?.(result.rating ?? rating)
      if (cramOnly) {
        onSaved(null, result.rating ?? rating, undefined)
        return
      }
      onPulse?.(result.reward_pulse)
      const toastMeta: SavedToastMeta = {
        requestId: submission.current.request_id,
        due: result.due_at ?? null,
        intervalDays: result.interval_days ?? undefined,
        rating: result.rating,
        previousAnswer: effectiveAnswer,
        fireCreditedLabels: result.fire_credited_labels,
        luckyGuessIntercepted: result.lucky_guess_intercepted,
        familiarSkip: Boolean(result.familiar_skip || selfReport),
        pendingConfirmation: Boolean(result.pending_confirmation),
        confirmedAfterDelay: Boolean(result.confirmed_after_delay),
        generativeRecall: Boolean(result.generative_recall),
        fluencyModulated: Boolean(result.fluency_modulated),
        fluencyOverridden: Boolean(result.fluency_overridden),
      }
      // Round 72 D2: 0-latency instant advance into the next card while keeping an 8s cross-card
      // Ctrl+Z undo & fluency-override bar in PracticeSession!
      onSaved(result.due_at ?? null, result.rating, toastMeta)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      if (err instanceof PracticeRequestError && err.status === 409) setConflict(true)
    } finally {
      pending.current = false
      setOptimisticPhase('idle')
      setOptimisticRating(null)
      setBusy(false)
      onBusy(false)
    }
  }
  async function submitAppeal() {
    if (appealBusy || pending.current) return
    setAppealBusy(true)
    onBusy(true)
    setError('')
    try {
      const saved = await appealPracticeReview(
        id,
        {
          reason: appealReason,
          note: appealNote,
          answer,
          request_id: submission.current?.request_id ?? '',
        },
        workspaceId
      )
      setAppealSaved(saved)
      setAppealOpen(false)
      setAppealNote('')
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setAppealBusy(false)
      onBusy(false)
    }
  }
  function reset() {
    invalidatePrefetchedCard(id, workspaceId)
    setQuestion(null)
    if (!examMode) changeAnswer('')
    setRevealed(false)
    setCorrect(null)
    setSpoilerRevealed(false)
    setOptimisticPhase('idle')
    setOptimisticRating(null)
    setReference(null)
    setError('')
    setConflict(false)
    setAppealOpen(false)
    submission.current = null
    examSubmission.current = null
    setReload(value => value + 1)
  }
  const entry = question?.entry
  const assessmentModality: AssessmentModality =
    checkModality ??
    (question?.assessment_modality as AssessmentModality | undefined) ??
    inferClientAssessmentModality(entry)
  const multi =
    entry?.question_type === 'multi_choice' || entry?.question_type === 'multiple_select'
  const imageOcclusion = useMemo(
    () => extractImageOcclusion(entry?.options as Record<string, unknown> | undefined),
    [entry?.options],
  )
  const choices = useMemo(
    () =>
      Object.entries(entry?.options || {}).filter(
        ([k, v]) =>
          k !== '__lucern_image_occlusion__' &&
          k !== '__tarn_image_occlusion__' &&
          typeof v === 'string',
      ) as Array<[string, string]>,
    [entry?.options],
  )
  const choicesHidden = recallFirstMode && !choicesUnlocked && !examMode
  const practiceStage = appealSaved
    ? 'appealed'
    : busy
      ? 'checking'
      : revealed
        ? 'graded'
        : 'draft'

  const lectureSourceAnchor = parseLectureSourceAnchor(reference?.explanation)
  const hasSourceContext = Boolean(
    entry?.material_title || entry?.section_title || entry?.session_title || lectureSourceAnchor,
  )


  return {
    activeRemediation,
    answer,
    answerInputRef,
    appealBusy,
    appealNote,
    appealOpen,
    appealReason,
    appealSaved,
    assessmentModality,
    attachHandwrittenFile,
    busy,
    changeAnswer,
    checkMisconception,
    checkModality,
    checkPrereqRootCause,
    choices,
    choicesHidden,
    choicesUnlocked,
    confidence,
    conflict,
    correct,
    draft,
    entry,
    entryMaterialId,
    error,
    examMode,
    feedbackMode,
    gradeWithRubric,
    handleAnswerPaste,
    handleSuspendLeech,
    handwrittenFileRef,
    handwrittenImg,
    handwrittenPages,
    hasSourceContext,
    i18n,
    id,
    imageOcclusion,
    insertSymbol,
    isLastExamQuestion,
    ladderCleared,
    language,
    lectureSourceAnchor,
    leechSuspending,
    multi,
    onChallengeSolved,
    onSkip,
    optimisticPhase,
    optimisticRating,
    pending,
    pocket,
    pocketOpen,
    practiceStage,
    pyodideSandboxReport,
    question,
    rate,
    recallDraft,
    recallDraftResult,
    recallFirstMode,
    reference,
    reset,
    retryWrongAnswer,
    reveal,
    revealed,
    rubricBusy,
    rubricGrade,
    setActiveRemediation,
    setAnswer,
    setAppealNote,
    setAppealOpen,
    setAppealReason,
    setChoicesUnlocked,
    setConfidence,
    setCorrect,
    setHandwrittenImg,
    setHandwrittenPages,
    setLadderCleared,
    setPocketListening,
    setPocketOpen,
    setRecallDraft,
    setRecallDraftResult,
    setRecallFirstMode,
    setRevealed,
    setSpoilerRevealed,
    setTransferVerdict,
    showReference,
    solvedChallenges,
    sourceMaterialHref,
    spoilerRevealed,
    submission,
    submitAppeal,
    submitExamTurn,
    t,
    transferVerdict,
    undoNote,
    voiceDictation,
    workspaceId,
  }
}

export type PracticeTurnState = ReturnType<typeof usePracticeTurn>
