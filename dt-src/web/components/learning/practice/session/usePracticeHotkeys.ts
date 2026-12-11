import { flashKeycapEcho } from '@/lib/keycap-echo'
import { useEffect, useRef } from 'react'
import { RATINGS } from './turnStateMachine'
import { type PracticeTurnState } from './usePracticeTurn'

export function usePracticeHotkeys({
  answer,
  busy,
  choices,
  choicesHidden,
  confidence,
  conflict,
  correct,
  draft,
  examMode,
  handwrittenImg,
  multi,
  question,
  rate,
  reveal,
  revealed,
  setAnswer,
  setConfidence,
  submission,
  submitExamTurn,
  transferVerdict,
}: Pick<PracticeTurnState, 'answer' | 'busy' | 'choices' | 'choicesHidden' | 'confidence' | 'conflict' | 'correct' | 'draft' | 'examMode' | 'handwrittenImg' | 'multi' | 'question' | 'rate' | 'reveal' | 'revealed' | 'setAnswer' | 'setConfidence' | 'submission' | 'submitExamTurn' | 'transferVerdict'>) {
  useEffect(() => {
    if (!question || revealed || busy) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.metaKey || event.ctrlKey) return
      const target = event.target
      const inInput =
        target instanceof Element &&
        Boolean(target.closest('input, textarea, select, [contenteditable="true"]'))

      // Alt+1/2/3 (even in inputs) or Shift+1/2/3 / bare 1/2/3 outside choices toggle optional CBM confidence.
      const digit = /^Digit[1-3]$/.test(event.code) ? event.code.slice(5) : event.key
      const nextConfidence = digit === '1' ? 'certain' : digit === '2' ? 'unsure' : digit === '3' ? 'guess' : null
      if (nextConfidence && (event.altKey || (!inInput && (!choices.length || event.shiftKey)))) {
        event.preventDefault()
        setConfidence(prev => (prev === nextConfidence ? null : nextConfidence))
        return
      }
      if (event.altKey || inInput) return

      if (choicesHidden) return
      const idx = /^[1-9]$/.test(event.key)
        ? Number(event.key) - 1
        : choices.findIndex(([key]) => key.toLowerCase() === event.key.toLowerCase())
      if (idx < 0 || idx >= choices.length) return
      event.preventDefault()
      flashKeycapEcho(`[data-practice-choice-idx="${idx}"]`)
      const [key] = choices[idx]
      const current = answer
      const selected = multi ? current.split(',').includes(key) : current === key
      const next = multi
        ? (selected
            ? current.split(',').filter(value => value !== key)
            : [...current.split(',').filter(Boolean), key]
          )
            .sort()
            .join(',')
        : key
      setAnswer(next)
      draft.controller?.update({ answer: next })
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [answer, busy, choices, choicesHidden, draft.controller, multi, question, revealed, setConfidence])

  const flowActionsRef = useRef({ submitAnswer: reveal, rate })
  useEffect(() => {
    flowActionsRef.current = { submitAnswer: examMode ? submitExamTurn : reveal, rate }
  }, [examMode, submitExamTurn, reveal, rate])

  useEffect(() => {
    if (!question || busy) return
    const onFlowKey = (event: KeyboardEvent) => {
      if (event.isComposing || event.defaultPrevented || event.altKey) return
      const target = event.target
      const inTextInput =
        target instanceof Element &&
        Boolean(target.closest('input:not([type="radio"]):not([type="checkbox"]), textarea, select, [contenteditable="true"]'))
      const onInteractiveControl =
        target instanceof Element &&
        Boolean(target.closest('button, a, summary'))

      if (!revealed && (event.ctrlKey || event.metaKey) && event.key === 'Enter' && (answer.trim() || handwrittenImg)) {
        event.preventDefault()
        flashKeycapEcho('[data-practice-enter-target="true"]')
        void flowActionsRef.current.submitAnswer()
        return
      }
      if (event.ctrlKey || event.metaKey || inTextInput) return

      if (!revealed && (event.key === 'h' || event.key === 'H')) {
        event.preventDefault()
        window.dispatchEvent(new CustomEvent('dt-practice-hint-hotkey'))
        return
      }
      if (revealed && !conflict && /^[1-4]$/.test(event.key)) {
        const rating = RATINGS[Number(event.key) - 1]
        if (rating) {
          // On objective misses, only allow `1` (again); on passes or open cards, full 1..4 FSRS ratings!
          const allowRating =
            correct === null
              ? true
              : correct && transferVerdict !== 'illusion_caught'
                ? true
                : rating.value === 'again'
          if (allowRating && (!submission.current || submission.current.rating === rating.value)) {
            event.preventDefault()
            flashKeycapEcho(`[data-practice-rating-idx="${Number(event.key) - 1}"]`)
            const isManual = correct === null || rating.value !== 'good'
            void flowActionsRef.current.rate(rating.value, false, isManual)
          }
          return
        }
      }
      if (onInteractiveControl) return
      if (event.key === 'Enter' || (revealed && !conflict && (event.key === ' ' || event.code === 'Space'))) {
        if (!revealed && (choices.length > 0 ? Boolean(answer) : Boolean(answer.trim() || handwrittenImg))) {
          event.preventDefault()
          flashKeycapEcho('[data-practice-enter-target="true"]')
          void flowActionsRef.current.submitAnswer()
        } else if (revealed && correct !== null && !conflict) {
          event.preventDefault()
          flashKeycapEcho('[data-practice-enter-target="true"]')
          void flowActionsRef.current.rate(
            correct && transferVerdict !== 'illusion_caught' ? 'good' : 'again'
          )
        }
      }
    }
    window.addEventListener('keydown', onFlowKey)
    return () => window.removeEventListener('keydown', onFlowKey)
  }, [answer, busy, choices.length, conflict, correct, handwrittenImg, question, revealed, transferVerdict])
}
