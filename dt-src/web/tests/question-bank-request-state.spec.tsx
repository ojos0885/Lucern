import { act, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import QuestionBankSection from '@/components/space/question-bank/QuestionBankSection'

const mock = vi.hoisted(() => ({ items: [{ id: 1 }], evidence: vi.fn(), links: vi.fn() }))
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn() }), useSearchParams: () => new URLSearchParams() }))
vi.mock('@/lib/practice-api', () => ({ EVIDENCE_BATCH_LIMIT: 200, getEvidenceBatch: mock.evidence }))
vi.mock('@/lib/notebook-api', () => ({ getEntryLinks: mock.links }))
vi.mock('@/lib/courses-api', () => ({ listCourses: vi.fn(async () => []) }))
vi.mock('@/components/space/SpaceSectionHeader', () => ({ default: () => null }))
vi.mock('@/components/space/question-bank/BankScopeRail', () => ({ default: () => null }))
vi.mock('@/components/space/question-bank/BankSelectionBar', () => ({ default: () => null }))
vi.mock('@/components/space/question-bank/BankToolbar', () => ({ default: () => null }))
vi.mock('@/components/space/question-bank/CategoryManager', () => ({ default: () => null }))
vi.mock('@/components/space/question-bank/BankMasteryPanel', () => ({ BankMasteryPanel: () => null }))
vi.mock('@/components/space/question-bank/QuestionCard', () => ({ default: ({ entry, evidence, links }: {
  entry: { id: number }; evidence?: { state: string }; links?: { entry_id: number }
}) => <li data-testid={`question-${entry.id}`} data-state={evidence?.state || ''} data-source={links?.entry_id ?? ''} /> }))
vi.mock('@/components/space/question-bank/useQuestionBank', () => ({ useQuestionBank: () => ({
  items: mock.items, loading: false, refreshing: false, error: '', searchInput: '',
  stats: { total: mock.items.length }, total: mock.items.length, page: 0,
  scope: { kind: 'all' }, selectedIds: new Set(), pendingIds: new Set(), categories: [], materials: [],
}) }))

beforeEach(() => {
  vi.resetAllMocks()
  mock.items = [{ id: 1 }]
})

it('empty pages discard pending evidence and links before another page can use them', async () => {
  let firstEvidence!: (value: unknown) => void
  let secondEvidence!: (value: unknown) => void
  let firstLinks!: (value: unknown) => void
  let secondLinks!: (value: unknown) => void
  mock.evidence.mockImplementationOnce(() => new Promise(resolve => { firstEvidence = resolve }))
    .mockImplementationOnce(() => new Promise(resolve => { secondEvidence = resolve }))
  mock.links.mockImplementationOnce(() => new Promise(resolve => { firstLinks = resolve }))
    .mockImplementationOnce(() => new Promise(resolve => { secondLinks = resolve }))
  const { rerender } = render(<QuestionBankSection embedded />)
  mock.items = []
  rerender(<QuestionBankSection embedded />)
  expect(screen.queryByTestId('question-1')).toBeNull()
  expect(mock.evidence).toHaveBeenCalledTimes(1)
  expect(mock.links).toHaveBeenCalledTimes(1)
  mock.items = [{ id: 1 }]
  rerender(<QuestionBankSection embedded />)
  await act(async () => {
    firstEvidence({ items: [{ entry_id: 1, state: 'independent' }] })
    firstLinks({ 1: { entry_id: 99 } })
  })
  expect(screen.getByTestId('question-1')).toHaveAttribute('data-state', '')
  expect(screen.getByTestId('question-1')).toHaveAttribute('data-source', '')
  await act(async () => {
    secondEvidence({ items: [{ entry_id: 1, state: 'hinted' }] })
    secondLinks({ 1: { entry_id: 1 } })
  })
  await waitFor(() => expect(screen.getByTestId('question-1')).toHaveAttribute('data-state', 'hinted'))
  expect(screen.getByTestId('question-1')).toHaveAttribute('data-source', '1')
})
