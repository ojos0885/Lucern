import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ReviewTrail } from '@/components/space/learning/ReviewTrail'
import type { ReviewStrategy, TopicReview } from '@/lib/learning-api'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const base =
        typeof opts?.defaultValue === 'string' ? opts.defaultValue : key
      return opts
        ? base.replace(/\{\{(\w+)\}\}/g, (_, name: string) => String(opts[name] ?? `{{${name}}}`))
        : base
    },
    i18n: { language: 'en' },
  }),
}))

const preset: ReviewStrategy = {
  template_id: 'preset-exam-cramming',
  name: 'Exam Cramming',
  description: '',
  builtin: true,
  desired_retention: 0.95,
  intervals: {
    memory: [0, 1, 1, 2],
    concept: [1, 2, 3],
    procedure: [1, 2],
    design: [3],
  },
  created_at: 1,
  updated_at: 1,
}

const reviews: TopicReview[] = [
  {
    id: 'review-1',
    knowledge_point_id: 'kp-1',
    knowledge_point_name: 'KP 1',
    knowledge_type: 'memory',
    due_at: 1,
    priority: 1,
    due: true,
    forgetting_risk: 0.5,
    reason: 'scheduled',
    stability: 1,
    retrievability: 0.9,
    desired_retention: 0.9,
    lapse_count: 0,
    recent_failure: false,
  },
]

function renderTrail(overrides: Partial<Parameters<typeof ReviewTrail>[0]> = {}) {
  return render(
    <ReviewTrail
      reviews={reviews}
      desiredRetention={0.9}
      retentionBusy={false}
      retentionError={null}
      onRetentionChange={vi.fn()}
      strategies={[preset]}
      selectedStrategyId=""
      strategyLoading={false}
      strategyError={null}
      strategyBusy={false}
      onStrategyChange={vi.fn()}
      onRetryStrategies={vi.fn()}
      onStrategySave={vi.fn()}
      onStrategyDuplicate={vi.fn()}
      onStrategyDelete={vi.fn()}
      zh={false}
      onSelect={vi.fn()}
      onStartReview={vi.fn()}
      {...overrides}
    />,
  )
}

describe('ReviewTrail strategies (#1908)', () => {
  afterEach(() => {
    window.localStorage.clear()
  })
  it('shows the default empty state before a custom strategy exists', () => {
    renderTrail()

    expect(screen.getByText('No custom strategies yet')).toBeTruthy()
  })

  it('binds a selected strategy', () => {
    const onStrategyChange = vi.fn()
    renderTrail({ onStrategyChange })

    fireEvent.change(screen.getByLabelText('Strategy'), {
      target: { value: 'preset-exam-cramming' },
    })

    expect(onStrategyChange).toHaveBeenCalledWith('preset-exam-cramming')
  })

  it('rejects decreasing custom rounds before submission', async () => {
    const onStrategySave = vi.fn().mockResolvedValue(undefined)
    renderTrail({ onStrategySave })

    fireEvent.click(screen.getByRole('button', { name: 'Edit strategy' }))
    fireEvent.change(screen.getByLabelText('memory rounds (days)'), {
      target: { value: '0,2,1' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save as custom' }))

    expect(
      await screen.findByText(
        'Use 1-16 non-decreasing whole-day rounds from 0-365 in every row.',
      ),
    ).toBeTruthy()
    expect(onStrategySave).not.toHaveBeenCalled()
  })

  it('renders orthogonal pace presets + 93% recall target without subject-coupled labels', () => {
    const fourPresets: ReviewStrategy[] = [
      { ...preset, template_id: 'preset-daily-long-term', name: 'Daily Long-term Learning', desired_retention: 0.9 },
      { ...preset, template_id: 'preset-relaxed-long-term', name: 'Relaxed Long-term', desired_retention: 0.85 },
      { ...preset, template_id: 'preset-intensive-focus', name: 'Intensive Focus', desired_retention: 0.93 },
      { ...preset, template_id: 'preset-exam-cramming', name: 'Exam Cramming', desired_retention: 0.95 },
    ]
    renderTrail({
      strategies: fourPresets,
      selectedStrategyId: 'preset-intensive-focus',
    })

    const strategySelect = screen.getByLabelText('Strategy')
    expect(strategySelect).toHaveTextContent('Daily Long-term Learning')
    expect(strategySelect).toHaveTextContent('Relaxed Long-term')
    expect(strategySelect).toHaveTextContent('Intensive Focus')
    expect(strategySelect).toHaveTextContent('Exam Cramming')
    expect(strategySelect).not.toHaveTextContent('Language Subjects')
    expect(strategySelect).not.toHaveTextContent('Science Subjects')
    expect(screen.getByText(/93% recall/)).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '93%' })).toBeInTheDocument()
  })

  it('allows collapsing and expanding the review plan with persisted preference', () => {
    const { unmount } = renderTrail()

    expect(screen.getByText('Higher targets schedule reviews sooner.')).toBeInTheDocument()
    const toggleBtn = screen.getByTestId('review-plan-collapse-btn')
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'true')

    fireEvent.click(toggleBtn)
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('Higher targets schedule reviews sooner.')).not.toBeInTheDocument()
    expect(screen.getByText(/Default · 90%/)).toBeInTheDocument()
    expect(screen.getByText('1 due')).toBeInTheDocument()

    // Remounting preserves collapsed preference
    unmount()
    renderTrail()
    const restoredBtn = screen.getByTestId('review-plan-collapse-btn')
    expect(restoredBtn).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('Higher targets schedule reviews sooner.')).not.toBeInTheDocument()

    // Clicking again restores the body
    fireEvent.click(restoredBtn)
    expect(restoredBtn).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('Higher targets schedule reviews sooner.')).toBeInTheDocument()
  })
})
