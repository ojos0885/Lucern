import type { ComponentProps } from 'react'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { PracticeHintsAndSources } from '@/components/learning/practice/session/PracticeHintsAndSources'
import { QuestionPrompt } from '@/components/learning/practice/session/QuestionPrompt'

vi.mock('@/components/learning/practice/session/PracticeEvidenceBadge', () => ({
  EvidenceBadge: () => <div>Previous attempt</div>,
}))
vi.mock('@/components/learning/practice/HintPanel', () => ({
  HintPanel: () => <button>Before answering</button>,
}))

afterEach(cleanup)

const entry = { material_title: 'Chapters on inference', question: 'Explain one detail.' }
const t = (key: string) => key

it('retains the source but removes pre-answer actions and stale evidence after a check', () => {
  const props = {
    entry, id: 7, hasSourceContext: true, feedbackMode: 'pure', revealed: false, t,
  } as unknown as ComponentProps<typeof PracticeHintsAndSources>
  const { rerender } = render(<PracticeHintsAndSources {...props} />)
  expect(screen.getByText('Previous attempt')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Before answering' })).toBeVisible()
  rerender(<PracticeHintsAndSources {...props} revealed />)
  expect(screen.getByText(/Chapters on inference/, { selector: 'summary' })).toBeVisible()
  expect(screen.queryByText('Previous attempt')).toBeNull()
  expect(screen.queryByText('Before answering')).toBeNull()
  rerender(<PracticeHintsAndSources {...props} examMode />)
  expect(screen.queryByRole('complementary')).toBeNull()
})

it('does not call an unconfirmed self-assessment complete', () => {
  const props = {
    entry, id: 7, practiceStage: 'graded', correct: null, t,
  } as unknown as ComponentProps<typeof QuestionPrompt>
  const { rerender } = render(<QuestionPrompt {...props} />)
  expect(screen.queryByText('Completed')).toBeNull()
  rerender(<QuestionPrompt {...props} correct />)
  expect(screen.getByText('Completed')).toBeVisible()
  rerender(<QuestionPrompt {...props} practiceStage="checking" />)
  expect(screen.getByText('Checking…')).toBeVisible()
})
