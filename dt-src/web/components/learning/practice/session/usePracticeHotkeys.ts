import { isImeComposing } from '@/lib/ime'
import { flashKeycapEcho } from '@/lib/keycap-echo'
import {
  isEditableTextTarget,
  isNonChoiceInteractiveTarget,
  isTopLayerOverlayActive,
  resolveChoiceKeyIndex,
} from '@/lib/practice-keyboard'
import { useEffect, useLayoutEffect, useRef } from 'react'
import { RATINGS } from './turnStateMachine'
import { type PracticeTurnState } from './usePracticeTurn'

const useIsomorphicLayoutEffect =
  typeof window !== 'undefined' ? useLayoutEffect : useEffect

export function usePracticeHotkeys(
  params: Pick<
    PracticeTurnState,
    | 'activeRemediation'
    | 'answer'
    | 'appealOpen'
    | 'busy'
    | 'choices'
    | 'choicesHidden'
    | 'confidence'
    | 'conflict'
    | 'correct'
    | 'draft'
    | 'examMode'
    | 'handwrittenImg'
    | 'multi'
    | 'pocketOpen'
    | 'question'
    | 'rate'
    | 'reveal'
    | 'revealed'
    | 'setActiveRemediation'
    | 'setAnswer'
    | 'setAppealOpen'
    | 'setConfidence'
    | 'setPocketOpen'
    | 'submission'
    | 'submitExamTurn'
    | 'transferVerdict'
  >,
) {
  const latestRef = useRef(params)
  useIsomorphicLayoutEffect(() => {
    latestRef.current = params
  })

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const {
        activeRemediation,
        answer,
        appealOpen,
        busy,
        choices,
        choicesHidden,
        conflict,
        correct,
        draft,
        examMode,
        handwrittenImg,
        multi,
        pocketOpen,
        question,
        rate,
        reveal,
        revealed,
        setActiveRemediation,
        setAnswer,
        setAppealOpen,
        setConfidence,
        setPocketOpen,
        submission,
        submitExamTurn,
        transferVerdict,
      } = latestRef.current

      if (!question || busy) return
      if (event.defaultPrevented || isImeComposing(event)) return
      if (isTopLayerOverlayActive(event.target)) return

      const target = event.target
      const inTextInput = isEditableTextTarget(target)

      // 1) Choice & CBM confidence hotkeys before reveal
      if (!revealed && !event.metaKey && !event.ctrlKey) {
        const digit = /^Digit[1-3]$/.test(event.code) ? event.code.slice(5) : event.key
        const nextConfidence =
          digit === '1' ? 'certain' : digit === '2' ? 'unsure' : digit === '3' ? 'guess' : null
        if (
          nextConfidence &&
          (event.altKey || (!inTextInput && (!choices.length || event.shiftKey)))
        ) {
          event.preventDefault()
          setConfidence(prev => (prev === nextConfidence ? null : nextConfidence))
          return
        }
        if (!event.altKey && !inTextInput && !choicesHidden && choices.length > 0) {
          const choiceKeys = choices.map(([key]) => key)
          const idx = resolveChoiceKeyIndex(event.key, choiceKeys)
          if (idx >= 0 && idx < choices.length) {
            event.preventDefault()
            const choiceSelector = `[data-practice-choice-idx="${idx}"]`
            flashKeycapEcho(choiceSelector)
            const focusedEl = isNonChoiceInteractiveTarget(target)
              ? target
              : isNonChoiceInteractiveTarget(document.activeElement)
                ? document.activeElement
                : null
            if (focusedEl) {
              const choiceInput = document.querySelector<HTMLElement>(
                `${choiceSelector} input:not(:disabled), ${choiceSelector} button:not(:disabled)`,
              )
              if (choiceInput) choiceInput.focus({ preventScroll: true })
              if (document.activeElement === focusedEl && focusedEl instanceof HTMLElement) {
                focusedEl.blur()
              }
            }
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
            return
          }
        }
      }

      if (event.altKey) return
      const onInteractiveControl = isNonChoiceInteractiveTarget(target)

      // 2) Esc gracefully unwinds sub-layers or blurs an active input back to hotkey mode.
      if (event.key === 'Escape') {
        if (appealOpen) {
          event.preventDefault()
          setAppealOpen(false)
          return
        }
        if (activeRemediation !== 'none') {
          event.preventDefault()
          setActiveRemediation('none')
          return
        }
        if (pocketOpen) {
          event.preventDefault()
          setPocketOpen(false)
          return
        }
        if (inTextInput && target instanceof HTMLElement) {
          event.preventDefault()
          target.blur()
          return
        }
        return
      }

      const submitAnswer = examMode ? submitExamTurn : reveal

      // 3) Ctrl/Cmd+Enter submits even while focus is inside a multiline textarea.
      if (
        !revealed &&
        (event.ctrlKey || event.metaKey) &&
        event.key === 'Enter' &&
        (answer.trim() || handwrittenImg)
      ) {
        event.preventDefault()
        flashKeycapEcho('[data-practice-enter-target="true"]')
        void submitAnswer()
        return
      }
      if (event.ctrlKey || event.metaKey || inTextInput) return

      // 4) H requests the next progressive hint before reveal.
      if (!revealed && (event.key === 'h' || event.key === 'H')) {
        event.preventDefault()
        flashKeycapEcho('[data-hint-request]')
        window.dispatchEvent(new CustomEvent('dt-practice-hint-hotkey'))
        return
      }

      // 5) 1..4 rate revealed cards immediately (Again / Hard / Mastered / Easy).
      if (revealed && !conflict && /^[1-4]$/.test(event.key)) {
        const rating = RATINGS[Number(event.key) - 1]
        if (rating) {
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
            void rate(rating.value, false, isManual)
          }
          return
        }
      }

      if (onInteractiveControl) return

      // 6) Enter submits or advances; Space flips open flashcards (never hijacks radio/checkbox/switch toggle).
      const isSpace = event.key === ' ' || event.code === 'Space'
      const onChoiceControl =
        target instanceof Element &&
        Boolean(
          target.closest(
            'input[type="radio"], input[type="checkbox"], [role="radio"], [role="checkbox"], [role="switch"]',
          ),
        )
      if (event.key === 'Enter' || (isSpace && !onChoiceControl)) {
        if (!revealed) {
          const canSubmitWithEnter =
            event.key === 'Enter' &&
            (choices.length > 0 ? Boolean(answer) : Boolean(answer.trim() || handwrittenImg))
          const canFlipOpenCard = isSpace && choices.length === 0
          if (canSubmitWithEnter || canFlipOpenCard) {
            event.preventDefault()
            flashKeycapEcho('[data-practice-enter-target="true"]')
            void submitAnswer()
          }
        } else if (revealed && correct !== null && !conflict) {
          event.preventDefault()
          flashKeycapEcho('[data-practice-enter-target="true"]')
          void rate(correct && transferVerdict !== 'illusion_caught' ? 'good' : 'again')
        }
      }
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])
}
