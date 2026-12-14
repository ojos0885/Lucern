import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import QuizViewer from '@/components/quiz/QuizViewer'
import type { QuizQuestion } from '@/lib/quiz-types'
import { initI18n } from '@/i18n/init'
import { localProfile } from './fixtures/resolved-local-profile'
import { updateRecoveryPrincipal } from '@/lib/recovery-principal'
import { lookupNotebookEntry, upsertNotebookEntry, listCategories } from '@/lib/notebook-api'
import { recordQuizResults } from '@/lib/session-api'
import { readAnswerDraft, saveAnswerDraft } from '@/lib/answer-drafts'
vi.mock('@/lib/notebook-api', () => ({ lookupNotebookEntry: vi.fn(), upsertNotebookEntry: vi.fn(), listCategories: vi.fn(), updateNotebookEntry: vi.fn(), addEntryToCategory: vi.fn(), createCategory: vi.fn() }))
vi.mock('@/lib/session-api', () => ({ recordQuizResults: vi.fn() }))
vi.mock('@/lib/practice-api', () => ({getPracticeHintState: vi.fn().mockResolvedValue({answer_revealed:false}), getPracticeReference:vi.fn()}))
vi.mock('@/lib/answer-drafts', async original => ({ ...await original<typeof import('@/lib/answer-drafts')>(), readAnswerDraft: vi.fn(), saveAnswerDraft: vi.fn() }))
vi.mock('@/context/QuizFollowupContext', () => ({ useQuizFollowupController: () => ({}), useAllFollowupThreads: () => ({}) }))
vi.mock('@/components/common/MarkdownRenderer', () => ({ default: ({ content }: { content: string }) => <>{content}</> }))
initI18n('en')
const question: QuizQuestion = { question_id: 'q_1', question: 'Standardize X', question_type: 'short_answer', correct_answer: '(X-mu)/sigma', explanation: '' }
beforeEach(() => {
  localStorage.clear(); updateRecoveryPrincipal(localProfile)
  vi.mocked(lookupNotebookEntry).mockResolvedValue(null); vi.mocked(listCategories).mockResolvedValue([])
  vi.mocked(recordQuizResults).mockResolvedValue(); vi.mocked(readAnswerDraft).mockResolvedValue(null)
  vi.mocked(saveAnswerDraft).mockImplementation(async (scope, key, payload, status) => ({ scope, key, payload, status: status ?? '', updated_at: 2 }))
})
it('retains the answer and prevents double submission until durable acknowledgement', async () => {
  let finish!: (value: Awaited<ReturnType<typeof upsertNotebookEntry>>) => void
  vi.mocked(upsertNotebookEntry).mockImplementation(() => new Promise(resolve => { finish = resolve }))
  render(<QuizViewer questions={[question]} sessionId="lesson" turnId="turn1" />)
  await act(async () => {})
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '(X-mu)/sigma' } })
  const button = screen.getByRole('button', { name: 'Check Answer' })
  fireEvent.click(button); fireEvent.click(button)
  expect(upsertNotebookEntry).toHaveBeenCalledTimes(1)
  expect(screen.getByRole('textbox')).toHaveValue('(X-mu)/sigma')
  expect(recordQuizResults).not.toHaveBeenCalled()
  expect(screen.queryByRole('link', {name:'Practice this question step by step'})).toBeNull()
  expect(screen.getByRole('button', { name: 'Saving…' })).toBeDisabled()
  expect(vi.mocked(saveAnswerDraft).mock.calls.some(call => call[3] === 'submitted')).toBe(false)
  await act(async () => { finish({ id: 1, bookmarked: false, user_answer_images: [] } as unknown as Awaited<ReturnType<typeof upsertNotebookEntry>>) })
  await waitFor(() => expect(recordQuizResults).toHaveBeenCalledTimes(1))
  expect(screen.getByRole('link', {name:'Practice this question step by step'})).toHaveAttribute('href', expect.stringContaining('question=1'))
  expect(vi.mocked(saveAnswerDraft).mock.calls.some(call => call[3] === 'submitted')).toBe(true)
})
it('keeps failed submissions editable and retryable, without reporting completion', async () => {
  vi.mocked(upsertNotebookEntry).mockRejectedValueOnce(new Error('500'))
  render(<QuizViewer questions={[question]} sessionId="lesson" turnId="turn1" />)
  await act(async () => {})
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'unfinished' } })
  fireEvent.click(screen.getByRole('button', { name: 'Check Answer' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('not confirmed saved')
  expect(recordQuizResults).not.toHaveBeenCalled()
  expect(screen.getByRole('textbox')).toHaveValue('unfinished')
  expect(screen.getByRole('textbox')).not.toBeDisabled()
  expect(screen.getByRole('button', { name: 'Check Answer' })).not.toBeDisabled()
})
it('does not replace a new derivation with a late historical answer', async () => {
  let finish!: (value: Awaited<ReturnType<typeof lookupNotebookEntry>>) => void
  vi.mocked(lookupNotebookEntry).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  render(<QuizViewer questions={[question]} sessionId="lesson" turnId="turn1" />)
  await act(async () => {})
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'new derivation' } })
  await act(async () => { finish({ id: 1, user_answer: 'old answer' } as Awaited<ReturnType<typeof lookupNotebookEntry>>) })
  expect(screen.getByRole('textbox')).toHaveValue('new derivation')
  expect(screen.getByRole('textbox')).not.toBeDisabled()
  expect(recordQuizResults).not.toHaveBeenCalled()
})
