import { reviewedCard } from "./fixtures/practice-records";
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import SimpleMarkdownRenderer from '@/components/common/SimpleMarkdownRenderer'
import RichMarkdownRenderer from '@/components/common/RichMarkdownRenderer'
import { ReviewHome } from '@/components/learning/practice/ReviewHome'
import { PracticeSession } from '@/components/learning/practice/PracticeSession'
import { initI18n } from '@/i18n/init'
import * as api from '@/lib/practice-api'
import * as workbenchApi from '@/features/review/transport/review-workbench-api'
import { activeWorkspaceId, registerWorkspaceNavigator, rememberWorkspaceId } from '@/lib/workspace-scope'

let mockSearch = 'limit=3&queued=3'
const push = vi.fn()

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push }),
  usePathname: () => '/learning/practice',
  useSearchParams: () => new URLSearchParams(mockSearch),
}))

vi.mock('next/dynamic', () => ({
  default:
    () =>
    ({ content }: { content: string }) => <div>{content}</div>,
}))

vi.mock('@/hooks/useChatWorkspaces', () => ({
  useChatWorkspaces: () => ({ workspaces: [] }),
}))

vi.mock('@/components/learning/LibraryWorkspace', () => ({
  useLearningCreation: () => ({ begin: vi.fn(), dialog: null }),
}))

vi.mock('@/components/learning/create-request', () => ({
  useCreateRequest: vi.fn(),
}))

vi.mock('@/components/learning/practice/PracticeInsights', () => ({
  PracticeInsights: () => <div data-testid="practice-insights" />,
}))

vi.mock('@/components/learning/practice/MasteryEvidenceStrip', () => ({
  MasteryEvidenceStrip: () => <div data-testid="mastery-evidence-strip" />,
}))

vi.mock('@/lib/practice-api', async importOriginal => ({
  ...(await importOriginal<typeof api>()),
  getPracticeSummary: vi.fn(),
  getPracticeQueue: vi.fn(),
  getPracticeQuestion: vi.fn(),
  checkPracticeAnswer: vi.fn(),
  savePracticeReview: vi.fn(),
  getPracticeReference: vi.fn(),
  getPracticeEvidence: vi.fn(),
  getPracticeHintState: vi.fn(),
  getPracticeHint: vi.fn(),
  listPracticeAppeals: vi.fn(),
  prepareDailySession: vi.fn(),
}))

vi.mock('@/features/review/transport/review-workbench-api', async (importOriginal) => ({
  ...(await importOriginal<typeof workbenchApi>()),
  getWorkbenchBootstrap: vi.fn(),
}))

function makeQuestion(
  id: number,
  questionType: 'single_choice' | 'short_answer' = 'single_choice'
): api.PracticeQuestion {
  return {
    entry: {
      id,
      session_id: 'lesson',
      session_title: 'Lesson',
      turn_id: '',
      question_id: `q${id}`,
      difficulty: '',
      user_answer: '',
      source: 'deep_question',
      material_id: '',
      material_title: '',
      section_id: '',
      section_title: '',
      score_trend: 'new',
      is_correct: false,
      resolved: false,
      bookmarked: false,
      followup_session_id: '',
      created_at: 100,
      updated_at: 100,
      question: `Question ${id}`,
      options: (questionType === 'single_choice' ? { A: 'First', B: 'Second' } : {}) as Record<
        string,
        string
      >,
      question_type: questionType,
    },
    state: { version: 1, review_count: 0, is_mistake: false, due_at: 100 },
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(workbenchApi.getWorkbenchBootstrap).mockRejectedValue({ status: 404 })
  initI18n('en')
  mockSearch = 'limit=3&queued=3'

  vi.mocked(api.getPracticeSummary).mockResolvedValue({
    total: 10,
    mistakes: 4,
    due: 5,
    overdue: 1,
    reviewed_today: 0,
    next_due_at: null,
    day_end: 100,
    timezone: 'UTC',
  })
  vi.mocked(api.getPracticeQueue).mockResolvedValue([
    { entry: { id: 1 } as never, state: {} as never, content_workspace_id: 'w1' },
    { entry: { id: 2 } as never, state: {} as never, content_workspace_id: 'w1' },
    { entry: { id: 3 } as never, state: {} as never, content_workspace_id: 'w1' },
  ])
  vi.mocked(api.getPracticeQuestion).mockImplementation(async id => makeQuestion(id))
  vi.mocked(api.checkPracticeAnswer).mockReset().mockResolvedValue({ correct: true })
  vi.mocked(api.savePracticeReview).mockReset().mockResolvedValue({ ...reviewedCard,
    due_at: 200000,
    is_mistake: false,
    correct: true,
    rating: 'good',
  })
  vi.mocked(api.getPracticeEvidence).mockResolvedValue({
    entry_id: 1,
    state: 'unattempted',
    explanation_question: false,
    question_type: 'single_choice',
    attempts: 0,
    hint_level_used: 0,
    answer_revealed: false,
    correct: null,
    rating: null,
    reviewed_at: null,
    self_marked_mastered: false,
    marked_at: null,
  })
  vi.mocked(api.getPracticeHintState).mockResolvedValue({
    hint_level_used: 0,
    hint_used_at: null,
    answer_revealed: false,
    answer_revealed_at: null,
    requests: 0,
    hints: {},
  })
  vi.mocked(api.getPracticeHint).mockResolvedValue({
    level: 1,
    content: 'Think about the base case.',
    cached: false,
    created_at: 100,
    model: 'test',
    prompt_version: 'v1',
    hint_level_used: 1,
  })
  vi.mocked(api.listPracticeAppeals).mockResolvedValue([])
})

describe('Stage 0.5 typography & callouts', () => {
  it.each([SimpleMarkdownRenderer, RichMarkdownRenderer])(
    'renders semantic callouts and non-italic readable quotes consistently',
    Renderer => {
      const md = [
        '> [!KEY] Condition matters most.',
        '',
        '> [!TIP] Imagine slicing the sample space in half.',
        '',
        '> [!WARN] Do not drop the negative sign.',
        '',
        '> Plain readable quote.',
      ].join('\n')
      const { container } = render(<Renderer content={md} variant="prose" />)

      const keyBox = container.querySelector('blockquote[data-callout="key"]')
      const tipBox = container.querySelector('blockquote[data-callout="tip"]')
      const warnBox = container.querySelector('blockquote[data-callout="warn"]')
      const quoteBox = container.querySelector('blockquote.dt-quote')

      expect(keyBox).toHaveTextContent('Key takeaway')
      expect(keyBox).toHaveTextContent('Condition matters most.')
      expect(tipBox).toHaveTextContent('Intuition')
      expect(warnBox).toHaveTextContent('Common pitfall')
      expect(quoteBox).toHaveTextContent('Plain readable quote.')
      expect(quoteBox).toHaveClass('not-italic')
      expect(quoteBox).not.toHaveClass('italic')
    }
  )

  it('uses dt-learning-prose and font-sans for compact variant instead of forced serif', () => {
    const { container } = render(<SimpleMarkdownRenderer content="Short note" variant="compact" />)
    expect(container.firstElementChild).toHaveClass('dt-learning-prose')
    expect(container.firstElementChild).toHaveClass('font-sans')
    expect(container.firstElementChild).not.toHaveClass('font-serif')
  })
})

describe('Daily learning with no due reviews', () => {
  beforeEach(() => {
    mockSearch = ''
    vi.mocked(api.getPracticeSummary).mockResolvedValue({
      total: 0,
      mistakes: 0,
      due: 0,
      overdue: 0,
      reviewed_today: 0,
      next_due_at: null,
      day_end: 100,
      timezone: 'UTC',
    })
  })

  it('opens the available lesson in its own workspace without loading the old queue', async () => {
    const previousWorkspace = activeWorkspaceId()
    rememberWorkspaceId('different-workspace')
    const unregister = registerWorkspaceNavigator(push)
    const href = '/learning/mastery/determinants?dt_workspace='
    vi.mocked(api.prepareDailySession).mockResolvedValueOnce({
      entry_ids: [],
      questions: [],
      counts: { practice: 0, mastery: 0, sprint: 0, new_bank: 0 },
      total_due: 0,
      daily_budget: 20,
      phase2_new_lesson: {
        path_id: 'determinants',
        path_name: 'Linear Algebra',
        kp_id: 'determinant',
        kp_name: 'Determinants',
        href,
      },
    })
    try {
      render(<ReviewHome />)
      const start = screen.getByTestId('start-daily-learning-btn')
      await waitFor(() => expect(start).toBeEnabled())
      fireEvent.click(start)
      await waitFor(() => expect(push).toHaveBeenCalledWith(href))
      expect(api.getPracticeQueue).not.toHaveBeenCalled()
    } finally {
      unregister()
      rememberWorkspaceId(previousWorkspace)
    }
  })

  it('keeps the caught-up notice and warmup available when there is no lesson', async () => {
    vi.mocked(api.prepareDailySession).mockResolvedValueOnce({
      entry_ids: [],
      questions: [],
      counts: { practice: 0, mastery: 0, sprint: 0, new_bank: 0 },
      total_due: 0,
      daily_budget: 20,
      phase2_new_lesson: null,
    })
    vi.mocked(api.getPracticeQueue).mockResolvedValueOnce([])
    render(<ReviewHome />)
    const start = screen.getByTestId('start-daily-learning-btn')
    await waitFor(() => expect(start).toBeEnabled())
    fireEvent.click(start)
    expect(await screen.findByText('You are caught up. Come back when your next reviews are due.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Start 3-question warmup' })).not.toBeInTheDocument()
    expect(screen.getByTestId('start-daily-learning-btn')).toBeEnabled()
    expect(push).not.toHaveBeenCalled()
  })
})

describe('Stage 0.5 fixed-round queue & practice keyboard flow', () => {
  it('passes ?limit=3 from ReviewHome into getPracticeQueue and finishes fixed round even with again', async () => {
    render(<ReviewHome />)
    const startBtn = await screen.findByRole('button', { name: 'Start 3-question round' })
    fireEvent.click(startBtn)

    await waitFor(() => expect(api.getPracticeQueue).toHaveBeenCalledWith('', '*', 3))
    expect(api.prepareDailySession).not.toHaveBeenCalled()
    expect(await screen.findByText('Question 1')).toBeInTheDocument()

    // Mark question 1 as incorrect so rating triggers 'again'
    vi.mocked(api.checkPracticeAnswer).mockResolvedValueOnce({ correct: false })
    vi.mocked(api.savePracticeReview).mockResolvedValueOnce({ ...reviewedCard,
      due_at: 100,
      is_mistake: true,
      correct: false,
      rating: 'again',
    })

    fireEvent.click(screen.getByRole('radio', { name: 'A First' }))
    fireEvent.click(screen.getByRole('button', { name: 'Check answer' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Practice again' }))

    expect(await screen.findByText('Question 2')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: 'A First' }))
    fireEvent.click(screen.getByRole('button', { name: 'Check answer' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Mastered · Next question' }))

    expect(await screen.findByText('Question 3')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: 'A First' }))
    fireEvent.click(screen.getByRole('button', { name: 'Check answer' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Mastered · Next question' }))

    expect(await screen.findByText('Practice complete')).toBeInTheDocument()
    expect(screen.getByText('Marked for another pass: 1')).toBeInTheDocument()
    expect(screen.getByText('Ratings saved: 3')).toBeInTheDocument()
  })

  it('supports H hint hotkey, 1-4 rating hotkeys, and Enter to submit/advance', async () => {
    vi.mocked(api.getPracticeQuestion).mockResolvedValue(makeQuestion(11, 'short_answer'))
    vi.mocked(api.checkPracticeAnswer).mockResolvedValue({ correct: null })

    render(<PracticeSession ids={[11]} onClose={vi.fn()} />)
    await screen.findByText('Question 11')

    // Insert math symbol via quick-bar
    const textarea = screen.getByLabelText('Your answer')
    fireEvent.click(screen.getByRole('button', { name: 'Insert symbol ∑' }))
    expect(textarea).toHaveValue('∑')

    // Press H outside textarea to request hint level 1
    await screen.findByRole('button', { name: 'Get a hint' })
    fireEvent.keyDown(document.body, { key: 'h' })
    await waitFor(() => expect(api.getPracticeHint).toHaveBeenCalledWith(11, 1, undefined))
    expect(await screen.findByText('Think about the base case.')).toBeInTheDocument()

    // Ctrl+Enter inside textarea checks answer immediately (D1: zero CBM hard-block)
    fireEvent.keyDown(textarea, { key: 'Enter', ctrlKey: true })
    await waitFor(() => expect(api.checkPracticeAnswer).toHaveBeenCalledWith(11, '∑', undefined))
    expect(await screen.findByText('How well did you remember?')).toBeInTheDocument()

    // Press '3' to pick rating 'good' -> advances instantaneously (D2) with cross-card Undo bar
    fireEvent.keyDown(document.body, { key: '3' })
    await waitFor(() =>
      expect(api.savePracticeReview).toHaveBeenCalledWith(
        11,
        expect.objectContaining({ rating: 'good', answer: '∑' }),
        undefined
      )
    )
    expect(await screen.findByText('Practice complete')).toBeInTheDocument()
    expect(screen.getByTestId('cross-card-undo-btn')).toBeInTheDocument()
  })
})
