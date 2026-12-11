import React from 'react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'

const mockSavePracticeReview = vi.fn()
const mockOverridePracticeFluency = vi.fn()
const mockCheckPracticeAnswer = vi.fn()
const mockGetPracticeQuestion = vi.fn()

vi.mock('next/link', () => ({
  default: ({ children, href, ...rest }: { children: React.ReactNode; href: string }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}))

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (key === 'closedLoop.kpDecayWarningBadge') return '记忆衰减·待巩固'
      if (key === 'closedLoop.fluencyModulatedNotice') return '答对但思考较久，已适度缩短巩固间隔'
      if (key === 'closedLoop.fluencyOverrideNormalBtn') return '按正常间隔记录'
      if (key === 'closedLoop.fluencyOverriddenSaved') return '已按正常熟练间隔记录'
      if (key === 'Next review: {{date}}') return `Next review: ${opts?.date}`
      if (key === 'Module {{n}}') return `模块 ${opts?.n}`
      return key
    },
    i18n: { language: 'zh' },
  }),
}))

vi.mock('@/lib/feedback-experience', () => ({
  useFeedbackPrefs: () => ({ mode: 'pure', soundEnabled: false, partnerId: 'linyu' }),
}))

vi.mock('@/lib/feedback-sound', () => ({
  playFeedbackTone: vi.fn(),
}))

vi.mock('@/lib/desktop-bridge', () => ({
  setDesktopTaskbarProgress: vi.fn(),
}))

vi.mock('@/hooks/useAnswerDraft', () => ({
  useAnswerDraft: () => ({
    controller: { update: vi.fn(), complete: vi.fn() },
    state: { phase: 'idle' },
  }),
}))

vi.mock('@/components/learning/practice/HintPanel', () => ({
  HintPanel: () => <div data-testid="hint-panel-mock" />,
}))

vi.mock('@/components/learning/practice/IsomorphicTransferCard', () => ({
  IsomorphicTransferCard: () => null,
}))

vi.mock('@/components/learning/practice/TargetedMicroRemediationCard', () => ({
  TargetedMicroRemediationCard: () => null,
}))

vi.mock('@/lib/practice-api', () => ({
  PracticeRequestError: class PracticeRequestError extends Error {
    status = 400
  },
  getPracticeQuestion: (...args: unknown[]) => mockGetPracticeQuestion(...args),
  checkPracticeAnswer: (...args: unknown[]) => mockCheckPracticeAnswer(...args),
  savePracticeReview: (...args: unknown[]) => mockSavePracticeReview(...args),
  overridePracticeFluency: (...args: unknown[]) => mockOverridePracticeFluency(...args),
  getPracticeEvidence: vi.fn().mockResolvedValue(null),
  getPracticeReference: vi.fn().mockResolvedValue({ correct_answer: 'A', explanation: '解析' }),
  listPracticeAppeals: vi.fn().mockResolvedValue([]),
  appealPracticeReview: vi.fn(),
  undoPracticeReview: vi.fn(),
  getPracticeMomentum: vi.fn().mockResolvedValue({
    comboCount: 0,
    shieldAvailable: false,
    momentumTotal: 0,
    redeemedBounties: 0,
  }),
  getPracticeRoundRecap: vi.fn().mockResolvedValue(null),
  markPracticeMastery: vi.fn(),
  gradeRecallDraft: vi.fn(),
}))

import { ModuleOutline } from '@/components/space/learning/ModuleOutline'
import { PracticeSession } from '@/components/learning/practice/PracticeSession'
import type { MasteryTopic } from '@/lib/learning-api'

describe('Round 69 P1: 2-tier review decay badge + response-time fluency & 1-click override', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders amber decay warning on 1st-lapse Chapter 1 KP without hijacking forward Next pointer', () => {
    const mockTopic = {
      path_id: 'path_calc_r69',
      name: '高等数学进阶',
      goal: '高等数学',
      description: '',
      emoji: '📐',
      status: 'active',
      session_count: 1,
      created_at: 1780000000,
      updated_at: 1780000000,
      sources: [],
      next: {
        action: 'probe',
        module_id: 'mod_2',
        module_name: '第二章 多元微分',
        knowledge_point_id: 'kp_ch2_forward',
        knowledge_point_name: '多元偏导数与链式法则',
        knowledge_point_type: 'procedure',
        status: 'new',
        gate: 'quantitative',
        mastery: 0,
        threshold: 0.9,
        reason: '',
        forgetting_risk: 0,
        pending_prompt: '',
        pending_question: null,
        session_id: '',
      },
      map: {
        name: '高等数学进阶',
        counts: { mastered: 1, learning: 0, new: 1, total: 2 },
        due_reviews: 0,
        complete: false,
        modules: [
          {
            id: 'mod_1',
            name: '第一章 积分',
            objective: '掌握定积分换元计算',
            order: 1,
            mastered: 1,
            total: 1,
            knowledge_points: [
              {
                id: 'kp_ch1_proc',
                name: '定积分换元法计算',
                type: 'procedure',
                prerequisite_ids: [],
                topic_source_ids: [],
                status: 'mastered',
                mastery: 0.95,
                live_mastery: 0.82,
                retention_state: 'decay_warning',
                decay_warning: true,
                review_lapse_streak: 1,
                mastery_source: 'system',
                override_note: '',
                deferred: false,
              },
            ],
          },
          {
            id: 'mod_2',
            name: '第二章 多元微分',
            objective: '掌握偏导数链式法则',
            order: 2,
            mastered: 0,
            total: 1,
            knowledge_points: [
              {
                id: 'kp_ch2_forward',
                name: '多元偏导数与链式法则',
                type: 'procedure',
                prerequisite_ids: [],
                topic_source_ids: [],
                status: 'new',
                mastery: 0,
                mastery_source: '',
                override_note: '',
                deferred: false,
              },
            ],
          },
        ],
      },
    } as unknown as MasteryTopic

    render(
      <ModuleOutline
        topic={mockTopic}
        revision={1}
        selectedId={null}
        zh={true}
        onSelect={vi.fn()}
        onOverride={vi.fn()}
      />
    )

    expect(screen.getByTestId('kp-decay-warning-badge')).toHaveTextContent('记忆衰减·待巩固')
    expect(screen.getByText('Next')).toBeTruthy()
  })

  it('captures response_time_ms, shows fluency modulation notice, and waits for the interval override', async () => {
    mockGetPracticeQuestion.mockResolvedValue({
      entry: {
        id: 101,
        question: '若矩阵 A 可逆，则 det(A) 满足什么条件？',
        question_type: 'choice',
        options: { A: '不等于 0', B: '等于 0' },
        material_title: '线性代数',
        section_title: '行列式',
      },
      state: {
        version: 1,
        review_count: 2,
        is_mistake: false,
        due_at: 1780000000,
      },
    })
    mockCheckPracticeAnswer.mockResolvedValue({ correct: true })
    mockSavePracticeReview.mockResolvedValue({
      due_at: 1780200000,
      interval_days: 2.3,
      correct: true,
      rating: 'hard',
      requested_rating: 'good',
      is_mistake: false,
      fluency_modulated: true,
      fluency_state: 'slow_correct',
      normal_interval_days: 6.5,
      normal_due_at: 1780561600,
    })
    let completeOverride!: (result: unknown) => void
    mockOverridePracticeFluency.mockReturnValue(new Promise(resolve => { completeOverride = resolve }))

    render(<PracticeSession ids={[101]} onClose={vi.fn()} />)

    const optRadio = await screen.findByDisplayValue('A')
    fireEvent.click(optRadio)

    // Round 72 D1: Zero-block Check answer (CBM is optional, never blocks submission)
    fireEvent.click(screen.getByRole('button', { name: 'Check answer' }))

    const saveBtn = await screen.findByRole('button', { name: 'Mastered · Next question' })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      await act(async () => { fireEvent.click(saveBtn) })
      expect(mockSavePracticeReview).toHaveBeenCalledTimes(1)
      const [, sentPayload] = mockSavePracticeReview.mock.calls[0]
      expect(typeof sentPayload.response_time_ms).toBe('number')
      expect(sentPayload.response_time_ms).toBeGreaterThanOrEqual(0)

      expect(screen.getByTestId('fluency-modulated-banner')).toHaveTextContent('答对但思考较久，已适度缩短巩固间隔')
      fireEvent.click(screen.getByTestId('fluency-override-normal-btn'))
      expect(mockOverridePracticeFluency).toHaveBeenCalledTimes(1)
      act(() => { vi.advanceTimersByTime(8001) })
      expect(screen.getByTestId('fluency-override-normal-btn')).toBeDisabled()

      await act(async () => {
        completeOverride({
          due_at: 1780561600,
          interval_days: 6.5,
          rating: 'good',
          fluency_modulated: false,
          fluency_overridden: true,
          fluency_state: 'fluent_override',
        })
      })
      expect(screen.getByTestId('fluency-overridden-pill')).toHaveTextContent('已按正常熟练间隔记录')
      act(() => { vi.advanceTimersByTime(8001) })
      expect(screen.getByText('Practice complete')).toBeInTheDocument()
      const nextReview = new Date(1780561600 * 1000).toLocaleDateString()
      expect(screen.getByText(`Next review: ${nextReview}`)).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('excludes blurred time and the grading request from an exam answer duration', async () => {
    mockGetPracticeQuestion.mockResolvedValue({
      entry: { id: 101, question: 'Which option?', question_type: 'choice', options: { A: 'First' } },
      state: { version: 1, review_count: 2 },
    })
    let gradeAnswer!: (result: { correct: boolean }) => void
    mockCheckPracticeAnswer.mockReturnValue(new Promise(resolve => { gradeAnswer = resolve }))
    mockSavePracticeReview.mockResolvedValue({ due_at: 1780200000, correct: true, rating: 'good' })
    let now = 1_000
    let focused = true
    const wallClock = vi.spyOn(Date, 'now').mockImplementation(() => now)
    const monotonicClock = vi.spyOn(performance, 'now').mockImplementation(() => now)
    const focus = vi.spyOn(document, 'hasFocus').mockImplementation(() => focused)
    try {
      render(<PracticeSession ids={[101]} onClose={vi.fn()} />)
      await screen.findByDisplayValue('A')
      fireEvent.click(screen.getByTestId('exam-mode-toggle'))
      now += 1_000
      focused = false
      fireEvent.blur(window)
      fireEvent(document, new Event('visibilitychange'))
      now += 20_000
      focused = true
      fireEvent.focus(window)
      now += 1_000
      fireEvent.click(screen.getByDisplayValue('A'))
      fireEvent.click(screen.getByTestId('exam-mode-submit-btn'))
      now += 10_000
      await act(async () => { gradeAnswer({ correct: true }) })
      await waitFor(() => expect(mockSavePracticeReview).toHaveBeenCalledWith(
        101, expect.objectContaining({ response_time_ms: 2_000 }), undefined,
      ))
    } finally {
      wallClock.mockRestore()
      monotonicClock.mockRestore()
      focus.mockRestore()
    }
  })
})
