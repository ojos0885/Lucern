import React from 'react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

const mockGenerateMicroCheck = vi.fn()
const mockCommitMicroCheck = vi.fn()

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string) => {
      const map: Record<string, string> = {
        'closedLoop.microCheckBtn': '⚡ 15 秒自测验真',
        'closedLoop.microCheckTitle': '15 秒主动提取验真',
        'closedLoop.generativeSubmit': '提交核验',
        'closedLoop.microCheckPassed': '核验通过，已排入间隔巩固',
      }
      return map[key] || key
    },
    i18n: { language: 'zh' },
  }),
}))

vi.mock('@/components/common/MarkdownRenderer', () => ({
  default: ({ content }: { content: string }) => <span>{content}</span>,
}))

vi.mock('@/components/common/math/MathRecallField', () => ({
  MathRecallField: ({
    testId,
    value,
    onChange,
    placeholder,
  }: {
    testId?: string
    value: string
    onChange: (v: string) => void
    placeholder?: string
  }) => (
    <input
      data-testid={testId}
      value={value}
      placeholder={placeholder}
      onChange={e => onChange(e.target.value)}
    />
  ),
}))

vi.mock('@/components/learning/practice/WorkedExampleLadderCard', () => ({
  WorkedExampleLadderCard: () => <div data-testid="ladder-mock" />,
}))

vi.mock('@/shared/ui/Tooltip', () => ({
  default: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))

vi.mock('@/lib/closed-loop-api', () => ({
  usePedagogyMode: () => ['auto', vi.fn()],
  generateMicroCheck: (...args: unknown[]) => mockGenerateMicroCheck(...args),
  commitMicroCheck: (...args: unknown[]) => mockCommitMicroCheck(...args),
  captureTurnAsMistake: vi.fn(),
}))

import {
  TurnMicroCheckBar,
  shouldShowTurnPedagogyBar,
} from '@/features/chat/messages/TurnMicroCheckBar'

describe('Round 69 P0.2 — Concept Explanation Collapsed 15s Micro-Check Bar', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('activates collapsed 15s micro-check bar on concise "什么是..." concept turns and verifies inline', async () => {
    const prompt = '什么是幂等性？'
    const reply = '[原文] 幂等性是指同一操作执行一次与连续执行多次所产生的系统状态完全一致 [p.42]。'
    expect(shouldShowTurnPedagogyBar(prompt, reply)).toBe(true)

    mockGenerateMicroCheck.mockResolvedValue({
      check_id: 'mc_fast_1',
      question_mode: 'generative',
      blindspot_tag: '幂等性与状态一致性',
      question: '同一请求重复执行多次与执行一次对系统状态影响相同，这一性质称为 ____',
      options: {},
      prompt_hint: '15 秒主动回忆核心概念…',
    })
    mockCommitMicroCheck.mockResolvedValue({
      check_id: 'mc_fast_1',
      is_correct: true,
      correct_answer: '幂等性',
      explanation: 'HTTP PUT / DELETE 通常满足幂等性。',
      entry_id: 12,
      scheduled_in_days: 3,
    })

    render(
      <TurnMicroCheckBar
        userPrompt={prompt}
        assistantAnswer={reply}
        sessionId="s_concept"
        turnId="turn_fast_1"
      />
    )

    // Starts collapsed so continuous reading is never interrupted
    expect(screen.queryByTestId('turn-micro-check-card')).toBeNull()
    const trigger = screen.getByTestId('turn-micro-check-trigger')
    expect(trigger.textContent).toContain('⚡ 15 秒自测验真')

    fireEvent.click(trigger)
    const input = await screen.findByTestId('micro-check-generative-input')
    fireEvent.change(input, { target: { value: '幂等性' } })
    fireEvent.click(screen.getByTestId('micro-check-generative-submit'))

    const verdict = await screen.findByTestId('micro-check-verdict')
    await waitFor(() => {
      expect(verdict.textContent).toContain('核验通过')
    })
  })
})
