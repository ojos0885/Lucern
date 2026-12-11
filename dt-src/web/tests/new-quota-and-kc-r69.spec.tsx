import React from 'react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'

const mockGetPracticeSummary = vi.fn()
const mockGetUnifiedTodayQueue = vi.fn()
const mockUpdatePracticeStudyTarget = vi.fn()

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(''),
}))

vi.mock('react-i18next', () => {
  const t = (key: string, opts?: Record<string, unknown>) => {
    if (key === 'closedLoop.newQuotaActivePill') {
      return `今日新题配额 ${opts?.available} / ${opts?.limit}（题库待学 ${opts?.bank}）`
    }
    if (key === 'closedLoop.newQuotaThrottledPill') {
      return `今日已暂缓塞新题（优先清到期复习 · 题库储备 ${opts?.bank}）`
    }
    if (key === 'closedLoop.boostExtraNewBtn') {
      return `+加练 ${opts?.count} 道新题`
    }
    if (key === 'closedLoop.startTodayNewQuota') {
      return `开始今日 ${opts?.count} 道新题`
    }
    return key
  }
  return { useTranslation: () => ({ t, i18n: { language: 'zh' } }) }
})

vi.mock('@/hooks/useChatWorkspaces', () => ({
  useChatWorkspaces: () => ({ workspaces: [] }),
}))


vi.mock('@/lib/practice-api', () => ({
  getPracticeMomentum: vi.fn().mockResolvedValue({
    comboCount: 0,
    shieldAvailable: false,
    momentumTotal: 0,
    redeemedBounties: 0,
  }),
  getPracticeSummary: (...args: unknown[]) => mockGetPracticeSummary(...args),
  getUnifiedTodayQueue: (...args: unknown[]) => mockGetUnifiedTodayQueue(...args),
  getPracticeQueue: vi.fn().mockResolvedValue([]),
  prepareDailySession: vi.fn().mockResolvedValue(null),
  updatePracticeStudyTarget: (...args: unknown[]) => mockUpdatePracticeStudyTarget(...args),
}))

vi.mock('@/lib/closed-loop-api', () => ({
  fetchStagedCards: vi.fn().mockResolvedValue({
    items: [],
    pending_count: 0,
    auto_enqueued_items: [],
    auto_enqueued_count: 0,
    acceptance_rate_pct: null,
  }),
  fetchReviewReminderPrefs: vi.fn().mockResolvedValue({
    enabled: false,
    reminder_time: '20:00',
    asked_once: true,
    timezone: 'Asia/Shanghai',
    calendar_event_id: '',
  }),
  setUnifiedDueCount: vi.fn(),
  decideStagedCard: vi.fn(),
  batchDecideStagedCards: vi.fn(),
  undoAutoEnqueuedCard: vi.fn(),
  updateReviewReminderPrefs: vi.fn(),
  syncReviewReminderCalendar: vi.fn(),
}))

vi.mock('@/components/learning/LearningShell', () => ({
  LearningShell: ({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) => (
    <div>
      {action}
      {children}
    </div>
  ),
  LearningErrorState: ({ message }: { message: string }) => <div>{message}</div>,
}))



vi.mock('@/components/learning/LibraryWorkspace', () => ({
  useLearningCreation: () => ({ begin: vi.fn(), dialog: null }),
}))

vi.mock('@/components/learning/create-request', () => ({
  useCreateRequest: () => {},
}))

vi.mock('@/components/learning/practice/PracticeSession', () => ({
  PracticeSession: () => <div data-testid="session-mock" />,
}))

vi.mock('@/components/learning/practice/PracticeImport', () => ({
  PracticeImport: () => <div data-testid="import-mock" />,
}))

vi.mock('@/components/learning/practice/PracticeInsights', () => ({
  PracticeInsights: () => <div data-testid="insights-mock" />,
}))

vi.mock('@/components/learning/practice/MasteryEvidenceStrip', () => ({
  MasteryEvidenceStrip: () => <div data-testid="evidence-strip-mock" />,
}))

import { ReviewHome } from '@/components/learning/practice/ReviewHome'

describe('Round 69 P0.1 — New Quota Pill, Honest Zero Due & +15 Boost', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows due=0 without fake backlog, renders 15/15 new quota pill for 200 bank cards, and unlocks +15 extra new', async () => {
    mockGetPracticeSummary.mockResolvedValue({
      total: 200,
      mistakes: 0,
      due: 0,
      overdue: 0,
      reviewed_today: 0,
      unseen_bank_total: 200,
      new_cards_per_day: 15,
      new_completed_today: 0,
      extra_new_today: 0,
      new_available: 15,
      new_throttled_by_reviews: false,
      next_due_at: null,
      day_end: 1780086400,
      timezone: 'Asia/Shanghai',
      daily_budget: 20,
      desired_retention: 0.9,
    })
    mockGetUnifiedTodayQueue.mockResolvedValue({
      total_due: 0,
      daily_budget: 20,
      new_available: 15,
      unseen_bank_total: 200,
      estimated_minutes: 0,
      breakdown: { practice: 0, mastery: 0, sprint: 0 },
      items: [],
      kc_mastery_summary: [],
    })
    mockUpdatePracticeStudyTarget.mockResolvedValue({
      exam_date: null,
      exam_source: 'none',
      days_to_exam: null,
      daily_budget: 20,
      new_cards_per_day: 15,
      extra_new_today: 15,
      desired_retention: 0.9,
    })

    render(<ReviewHome />)

    const pill = await screen.findByTestId('review-new-quota-pill')
    expect(pill.textContent).toContain('今日新题配额 15 / 15（题库待学 200）')

    const startBtn = screen.getByTestId('start-daily-learning-btn')
    expect(startBtn.textContent).toContain('开始今日 15 道新题')

    const boostBtn = screen.getByTestId('boost-extra-new-btn')
    fireEvent.click(boostBtn)
    await waitFor(() => {
      expect(mockUpdatePracticeStudyTarget).toHaveBeenCalledWith(
        { add_extra_new_today: 15 },
        '*'
      )
    })
  })

  it('ignores a completed quota increase from a previous review scope', async () => {
    const summary = { total: 20, mistakes: 0, due: 0, unseen_bank_total: 20, new_cards_per_day: 15, daily_budget: 20 }
    mockGetPracticeSummary.mockImplementation(async (_course: string, scope: string) => ({
      ...summary, new_available: scope === '*' ? 15 : 2,
    }))
    mockGetUnifiedTodayQueue.mockResolvedValue({
      total_due: 0, breakdown: { practice: 0, mastery: 0, sprint: 0 }, items: [], kc_mastery_summary: [],
    })
    let finishBoost!: () => void
    mockUpdatePracticeStudyTarget.mockReturnValue(new Promise<void>(resolve => { finishBoost = resolve }))

    render(<ReviewHome />)
    fireEvent.click(await screen.findByTestId('boost-extra-new-btn'))
    fireEvent.click(screen.getByRole('combobox', { name: 'Review scope' }))
    fireEvent.click(await screen.findByRole('option', { name: 'Default workspace' }))
    await waitFor(() => expect(screen.getByTestId('start-daily-learning-btn')).toHaveTextContent('开始今日 2 道新题'))
    mockGetPracticeSummary.mockClear()

    await act(async () => { finishBoost() })

    expect(mockGetPracticeSummary).not.toHaveBeenCalledWith('', '*')
    expect(screen.getByTestId('start-daily-learning-btn')).toHaveTextContent('开始今日 2 道新题')
  })

  it('preserves the quota being edited when the summary refreshes on focus', async () => {
    mockGetPracticeSummary.mockResolvedValue({ due: 0, daily_budget: 20, new_cards_per_day: 15 })
    mockGetUnifiedTodayQueue.mockResolvedValue(null)
    render(<ReviewHome />)
    fireEvent.click(await screen.findByTestId('study-target-toggle'))
    const quota = screen.getByTestId('study-target-new-per-day-select')
    expect(quota).toHaveValue('15')
    fireEvent.change(quota, { target: { value: '30' } })

    const nowSpy = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 120_000)
    try {
      await act(async () => { fireEvent.focus(window) })
      await waitFor(() => expect(mockGetPracticeSummary).toHaveBeenCalledTimes(2))
    } finally {
      nowSpy.mockRestore()
    }
    expect(quota).toHaveValue('30')
  })
})
