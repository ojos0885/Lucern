import { momentumTotals, reviewTotals, reviewedCard } from "./fixtures/practice-records";
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { EditorialPartnerAvatar } from '@/components/partners/EditorialPartnerAvatar'
import { PracticeSession } from '@/components/learning/practice/PracticeSession'
import { ReviewHome } from '@/components/learning/practice/ReviewHome'
import { initI18n } from '@/i18n/init'
import { setFeedbackMode, setSelectedPartnerId } from '@/lib/feedback-experience'
import * as api from '@/lib/practice-api'
import * as workbenchApi from '@/features/review/transport/review-workbench-api'

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => '/learning/practice',
  useSearchParams: () => new URLSearchParams('limit=2'),
}))

vi.mock('@/hooks/useChatWorkspaces', () => ({
  useChatWorkspaces: () => ({
    workspaces: [{ workspace_id: 'w1', display_name: 'Linear Algebra' }],
  }),
}))

vi.mock('@/lib/workspace-scope', () => ({
  activeWorkspaceId: () => 'w1',
  scopedUrl: (url: string) => url,
  workspaceIdOf: () => null,
}))

vi.mock('@/lib/practice-api', () => ({
  appealPracticeReview: vi.fn(),
  checkPracticeAnswer: vi.fn(),
  getCardQualityAudit: vi.fn().mockResolvedValue({ items: [], flagged_count: 0, suspended_count: 0, total_audited: 0 }),
  getPersonalizedFsrsProfile: vi.fn().mockResolvedValue({
    active: false,
    valid_reviews: 0,
    min_reviews_required: 400,
    default_holdout_log_loss: null,
    personalized_holdout_log_loss: null,
    fitted_at: null,
    weights: [],
  }),
  getEvidenceGroups: vi.fn(),
  getEvidenceSummary: vi.fn(),
  getPracticeAnalytics: vi.fn().mockResolvedValue({
    days: 30,
    timezone: 'UTC',
    totals: { questions: 0, mistakes: 0, reviews: 0, graded: 0, correct: 0, revealed: 0 },
    daily: [{ date: '2026-04-01', questions: 0, mistakes: 0, reviews: 0 }],
    sources: [],
  }),
  getPracticeEvidence: vi.fn(),
  getPracticeHint: vi.fn(),
  getPracticeHintState: vi.fn(),
  getPracticeMomentum: vi.fn(),
  getPracticeQuestion: vi.fn(),
  getPracticeQueue: vi.fn(),
  getPracticeReference: vi.fn(),
  getPracticeRoundRecap: vi.fn(),
  getPracticeStepAudit: vi.fn(),
  getPracticeSummary: vi.fn(),
  getUnifiedTodayQueue: vi.fn().mockResolvedValue({ total_due: 0, daily_budget: 20, breakdown: { practice: 0, mastery: 0, sprint: 0 }, items: [], kc_mastery_summary: [] }),
  gradeRecallDraft: vi.fn().mockResolvedValue({ entry_id: 1, verdict: 'undetermined', matched_key: null }),
  listPracticeAppeals: vi.fn(),
  markPracticeMastery: vi.fn(),
  prepareDailySession: vi.fn(),
  savePracticeReview: vi.fn(),
  suspendPracticeCard: vi.fn().mockResolvedValue({ entry_id: 1, suspended: true }),
  undoPracticeReview: vi.fn(),
  updateLocalExperiment: vi.fn(),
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

vi.mock('@/features/review/transport/review-workbench-api', async (importOriginal) => ({
  ...(await importOriginal<typeof workbenchApi>()),
  getWorkbenchBootstrap: vi.fn(),
}))

function makeQuestion(id: number): api.PracticeQuestion {
  return {
    entry: {
      id,
      session_id: 's1',
      session_title: 'Lesson',
      turn_id: '',
      question_id: `q${id}`,
      difficulty: '',
      user_answer: '',
      source: 'deep_question',
      material_id: '',
      material_title: 'Calc',
      section_id: '',
      section_title: 'Limits',
      score_trend: 'new',
      is_correct: false,
      resolved: false,
      bookmarked: false,
      followup_session_id: '',
      created_at: 100,
      updated_at: 100,
      question: `Question ${id}`,
      options: { A: 'Wrong', B: 'Right' },
      question_type: 'single_choice',
    },
    state: { version: 1, review_count: 0, is_mistake: false, due_at: 100 },
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(workbenchApi.getWorkbenchBootstrap).mockRejectedValue({ status: 404 })
  window.localStorage.clear()
  initI18n('en')

  vi.mocked(api.getPracticeSummary).mockResolvedValue({
    total: 5,
    mistakes: 1,
    due: 2,
    overdue: 0,
    reviewed_today: 0,
    next_due_at: null,
    day_end: 100,
    timezone: 'UTC',
  })
  vi.mocked(api.getPracticeMomentum).mockResolvedValue({ ...momentumTotals,
    comboCount: 2,
    shieldAvailable: false,
    momentumTotal: 20,
    redeemedBounties: 0,
  })
  vi.mocked(api.getPracticeQueue).mockResolvedValue([
    { entry: { id: 1 } as never, state: {} as never, content_workspace_id: 'w1' },
  ])
  vi.mocked(api.getPracticeQuestion).mockImplementation(async id => makeQuestion(id))
  vi.mocked(api.checkPracticeAnswer).mockResolvedValue({ correct: true })
  vi.mocked(api.savePracticeReview).mockResolvedValue({ ...reviewedCard,
    due_at: 300000,
    is_mistake: false,
    correct: true,
    rating: 'good',
    reward_pulse: { ...reviewTotals,
      eventId: 'fb_1',
      tone: 'insight',
      momentumDelta: 15,
      comboCount: 3,
      shieldAvailable: true,
      shieldConsumed: false,
      bountyRedeemed: false,
      insight: { kind: 'zero_hint_breakthrough', label: 'Solo breakthrough' },
      partnerReaction: {
        partner_id: 'linyu',
        partner_name: '林屿',
        avatar_variant: 'linyu',
        mood: 'delight',
        hook_key: 'insight',
        utterance: 'Zero hints, sharp breakthrough.',
      },
    },
  })
  vi.mocked(api.undoPracticeReview).mockResolvedValue({
    undone: true,
    entry_id: 1,
    momentum_state: { ...momentumTotals,
      comboCount: 2,
      shieldAvailable: false,
      momentumTotal: 20,
      redeemedBounties: 0,
    },
  })
  vi.mocked(api.getPracticeStepAudit).mockResolvedValue({
    entry_id: 1,
    title: 'Step Audit',
    prompt: 'Check constraints',
    steps: ['Check x != 0', 'Divide safely'],
    claim: 'Pivot holds for nonzero x',
    expected_verdict: 'green',
    rationale: 'Both steps follow premise.',
  })
  vi.mocked(api.getPracticeRoundRecap).mockResolvedValue({
    total: 1,
    clearedCount: 1,
    againCount: 0,
    durationSec: 12,
    items: [
      {
        id: 1,
        question: 'Question 1',
        due_at: 300000,
        interval_days: 3,
        is_mistake: 0,
        streak: 1,
        review_count: 1,
      },
    ],
    momentum: { ...momentumTotals,
      comboCount: 3,
      shieldAvailable: true,
      momentumTotal: 35,
      redeemedBounties: 0,
    },
    partnerReaction: {
      partner_id: 'linyu',
      partner_name: '林屿',
      avatar_variant: 'linyu',
      mood: 'delight',
      hook_key: 'gate_clear',
      utterance: 'Clean round.',
    },
    fieldNoteDraft: {
      id: 'fn_1',
      partner_id: 'linyu',
      topic: 'Limits',
      observation: 'Solid premise check.',
      status: 'pending',
      created_at: 100,
      updated_at: 100,
    },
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
  vi.mocked(api.listPracticeAppeals).mockResolvedValue([])
  vi.mocked(api.getEvidenceSummary).mockResolvedValue({
    total: 0,
    counts: {},
    rates: {},
    denominator: 0,
  })
})

describe('Stage 1 EditorialPartnerAvatar 4-state rendering', () => {
  it.each(['linyu', 'suhe', 'artifact'] as const)(
    'renders portrait or SVG fallback for %s across mood transitions',
    variant => {
      const { container } = render(<EditorialPartnerAvatar variant={variant} mood="delight" />)
      const root = container.querySelector(`[data-variant="${variant}"][data-mood="delight"]`)
      expect(root).not.toBeNull()
      expect(container.querySelector('img, svg')).not.toBeNull()
    }
  )
})

describe('Stage 1 Opt-in Feedback Mode & Vertical Slice loop', () => {
  it('stays completely silent in default Pure focus mode without cluttered toolbar toggle', async () => {
    render(<ReviewHome />)
    fireEvent.click(await screen.findByRole('button', { name: 'Start 2-question round' }))
    await screen.findByText('Question 1')
    expect(screen.queryByTestId('feedback-mode-switcher')).toBeNull()
    expect(screen.queryByTestId('reward-pulse-banner')).toBeNull()
  })

  it('coerces retired partner mode to calm focus and plays full minimal vertical slice: step audit, breakthrough insight, undo sync, & honest recap', async () => {
    setFeedbackMode('partner')
    setSelectedPartnerId('linyu')

    // Retired partner mode permanently falls back to silent pure mode (zero combo/partner bubble)
    const { unmount } = render(<PracticeSession ids={[1, 2]} onClose={vi.fn()} fixedRound />)
    await screen.findByText('Question 1')
    expect(screen.queryByTestId('reward-pulse-banner')).toBeNull()
    expect(screen.queryByTestId('partner-reaction-bubble')).toBeNull()
    unmount()

    // Minimal mode shows calm milestone insights without gamified combos, shields, or companion bubbles
    setFeedbackMode('minimal')
    render(<PracticeSession ids={[1, 2]} onClose={vi.fn()} fixedRound />)
    await screen.findByText('Question 1')
    expect(screen.queryByTestId('partner-reaction-bubble')).toBeNull()

    // Trigger P0 Step Audit challenge card
    fireEvent.click(screen.getByRole('button', { name: 'Step audit check' }))
    expect(await screen.findByTestId('step-audit-card')).toHaveTextContent('Pivot holds for nonzero x')
    fireEvent.click(screen.getByRole('button', { name: 'Stamp sound' }))
    expect(screen.getByText('Both steps follow premise.')).toBeInTheDocument()

    // Answer & rate -> emits calm breakthrough insight (no combo/shield/partner chrome), then undo clears it
    fireEvent.click(screen.getByRole('radio', { name: 'B Right' }))
    fireEvent.click(screen.getByRole('button', { name: 'Check answer' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Mastered · Next question' }))

    await waitFor(() =>
      expect(screen.getByTestId('reward-pulse-banner')).toHaveTextContent('Solo breakthrough')
    )
    expect(screen.getByTestId('reward-pulse-banner')).not.toHaveTextContent('Combo')
    expect(screen.getByTestId('reward-pulse-banner')).not.toHaveTextContent('Shield')
    expect(screen.queryByTestId('partner-reaction-bubble')).toBeNull()

    fireEvent.click(screen.getByTestId('cross-card-undo-btn'))
    await waitFor(() =>
      expect(screen.queryByTestId('reward-pulse-banner')).toBeNull()
    )

    // Re-submit card 1 and finish card 2 to reach honest round recap (no retired companion memory prompt)
    fireEvent.click(await screen.findByRole('radio', { name: 'B Right' }))
    fireEvent.click(screen.getByRole('button', { name: 'Check answer' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Mastered · Next question' }))

    await screen.findByText('Question 2')
    fireEvent.click(screen.getByRole('button', { name: 'Skip for now' }))

    expect(await screen.findByTestId('honest-round-recap')).toHaveTextContent('3d')
    expect(screen.queryByRole('button', { name: 'Save to notebook memory' })).toBeNull()
  })

  it('recaps same-numbered reviews in their own workspaces and leaves a skipped item due', async () => {
    setFeedbackMode('minimal')
    render(<PracticeSession questions={[
      { id: 1, content_workspace_id: 'w1', content_workspace_name: 'Probability' },
      { id: 1, content_workspace_id: 'w2', content_workspace_name: 'Statistics' },
      { id: 2, content_workspace_id: 'w2', content_workspace_name: 'Statistics' },
    ]} onClose={vi.fn()} fixedRound />)

    for (let step = 0; step < 2; step++) {
      fireEvent.click(await screen.findByRole('radio', { name: 'B Right' }))
      fireEvent.click(await screen.findByRole('button', { name: 'Check answer' }))
      fireEvent.click(await screen.findByRole('button', { name: 'Mastered · Next question' }))
    }
    await screen.findByText('Question 2')
    fireEvent.click(screen.getByRole('button', { name: 'Skip for now' }))

    expect(await screen.findAllByTestId('honest-round-recap')).toHaveLength(2)
    expect(api.getPracticeRoundRecap).toHaveBeenCalledTimes(2)
    for (const scope of ['w1', 'w2']) {
      expect(api.getPracticeRoundRecap).toHaveBeenCalledWith(
        expect.objectContaining({ ids: [1], again_ids: [], capture_memory: false }),
        scope,
      )
    }
  })
})
