import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AssistantActivity } from '@/features/chat/trace'
import type { StreamEvent } from '@/features/chat/model/protocol'
import AssistantResponse from '@/components/common/AssistantResponse'
import { PracticeSession } from '@/components/learning/practice/PracticeSession'
import { ReadingProvider } from '@/context/ReadingContext'
import { initI18n } from '@/i18n/init'
import { stabilizeStreamingMarkdown, STREAMING_MATH_PLACEHOLDER } from '@/lib/markdown-display'
import * as api from '@/lib/practice-api'

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => '/learning/practice',
  useSearchParams: () => new URLSearchParams(),
}))

vi.mock('@/lib/practice-api', () => ({
  appealPracticeReview: vi.fn(),
  checkPracticeAnswer: vi.fn(),
  getPracticeEvidence: vi.fn(),
  getPracticeHint: vi.fn(),
  getPracticeHintState: vi.fn(),
  getPracticeQuestion: vi.fn(),
  getPracticeQueue: vi.fn(),
  getPracticeReference: vi.fn(),
  getPracticeSummary: vi.fn(),
  listPracticeAppeals: vi.fn(),
  markPracticeMastery: vi.fn(),
  savePracticeReview: vi.fn(),
  undoPracticeReview: vi.fn(),
  PracticeRequestError: class extends Error {
    constructor(
      message: string,
      public status: number,
      public code?: string,
      public retryable?: boolean
    ) {
      super(message)
    }
  },
}))

beforeEach(() => {
  vi.clearAllMocks()
  initI18n('en')
})

describe('Stage 0.5 Round 2 streaming markdown stabilization', () => {
  it('closes balanced trailing display math and avoids raw diagram flicker during stream', () => {
    const balancedMath = 'Result:\n\n$$\nx^2 + y^2 = r^2'
    expect(stabilizeStreamingMarkdown(balancedMath)).toBe('Result:\n\n$$\nx^2 + y^2 = r^2\n$$')

    const unbalancedMath = 'Derive:\n\n$$\n\\frac{1}{'
    const safeMath = stabilizeStreamingMarkdown(unbalancedMath)
    expect(safeMath.trimEnd().endsWith(STREAMING_MATH_PLACEHOLDER)).toBe(true)
    expect(safeMath).not.toContain('\\frac')
    expect(safeMath).not.toContain('$$')

    const partialMermaid = 'Diagram:\n```mermaid\nflowchart TD\nA --> '
    const safeDiagram = stabilizeStreamingMarkdown(partialMermaid)
    expect(safeDiagram).toContain('```text\nflowchart TD\nA --> \n```')
    expect(safeDiagram).not.toContain('```mermaid')
  })

  it('renders AssistantResponse cleanly while streaming partial display math', async () => {
    const { container } = render(
      <ReadingProvider>
        <AssistantResponse content={'Step 1:\n\n$$\n\\frac{a}{'} isStreaming />
      </ReadingProvider>
    )
    await waitFor(() => expect(container.querySelector('.dt-math-streaming')).toBeInTheDocument())
    expect(container.textContent).not.toContain('\\frac')
    expect(container.querySelector('blockquote')).toBeNull()
    expect(container.querySelector('.katex-error')).toBeNull()
  })
})

describe('Stage 0.5 Round 2 trace noise reduction', () => {
  it('keeps raw non-process streaming tool traces collapsed by default while showing status header', () => {
    const events = [
      {
        type: 'tool_call',
        stage: 'exploring',
        content: 'searching knowledge base',
        metadata: {
          call_id: 'tool-1',
          call_kind: 'tool_planning',
          trace_group: 'tool_call',
          tool_name: 'rag',
        },
        timestamp: 1000,
      },
    ] as unknown as StreamEvent[]

    render(<AssistantActivity events={events} content="" isStreaming />)
    const button = screen.getByRole('button')
    expect(button).toHaveAttribute('aria-expanded', 'false')
  })
})

describe('Stage 0.5 Round 2 live math formula draft preview', () => {
  it('shows live formula preview below textarea when free-response answer contains LaTeX', async () => {
    vi.mocked(api.getPracticeQuestion).mockResolvedValue({
      entry: {
        id: 77,
        session_id: 's1',
        session_title: 'Calc',
        turn_id: '',
        question_id: 'q77',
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
        question: 'Evaluate $\\int_0^1 x\\,dx$.',
        options: {},
        question_type: 'short_answer',
      },
      state: { version: 1, review_count: 0, is_mistake: false, due_at: 100 },
    })
    vi.mocked(api.getPracticeEvidence).mockResolvedValue({
      entry_id: 77,
      state: 'unattempted',
      explanation_question: false,
      question_type: 'short_answer',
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
    vi.mocked(api.listPracticeAppeals).mockResolvedValue([])

    render(<PracticeSession ids={[77]} onClose={vi.fn()} />)
    const textarea = await screen.findByLabelText('Your answer')
    expect(screen.queryByTestId('practice-math-preview')).toBeNull()

    fireEvent.change(textarea, { target: { value: '$\\frac{1}{2}$' } })
    const preview = await screen.findByTestId('practice-math-preview')
    expect(preview).toHaveTextContent('Formula preview')
  })
})
