import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { BankMasteryPanel } from '@/components/space/question-bank/BankMasteryPanel'
import { getEvidenceGroups, type EvidenceGroupedSummary } from '@/lib/practice-api'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
vi.mock('@/lib/practice-api', () => ({ getEvidenceGroups: vi.fn() }))
beforeEach(() => vi.resetAllMocks())
const summary = (label: string): EvidenceGroupedSummary => ({
  group_by: 'chapter', total: 1, denominator: 1, counts: { independent: 1 }, rates: { independent: 1 },
  groups: [{ key: label, label, total: 1, denominator: 1, counts: { independent: 1 }, rates: { independent: 1 } }],
})

it('does not label a prior grouping summary as the new grouping while it loads', async () => {
  let finish!: (value: EvidenceGroupedSummary) => void
  vi.mocked(getEvidenceGroups).mockResolvedValueOnce(summary('Chapter result'))
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  render(<BankMasteryPanel workspaceId="a" />)
  await screen.findByText('Chapter result')
  fireEvent.click(screen.getByRole('tab', { name: 'Knowledge point' }))
  expect(screen.queryByText('Chapter result')).toBeNull()
  expect(screen.getByRole('status')).toHaveTextContent('Loading…')
  await act(async () => finish(summary('Topic result')))
  expect(screen.getByText('Topic result')).toBeInTheDocument()
})

it('drops a previous workspace error and ignores its late response', async () => {
  let oldResult!: (value: EvidenceGroupedSummary) => void
  let newResult!: (value: EvidenceGroupedSummary) => void
  vi.mocked(getEvidenceGroups)
    .mockRejectedValueOnce(new Error('Unavailable'))
    .mockImplementationOnce(() => new Promise(resolve => { oldResult = resolve }))
    .mockImplementationOnce(() => new Promise(resolve => { newResult = resolve }))
  const { rerender } = render(<BankMasteryPanel workspaceId="a" />)
  await screen.findByRole('alert')
  rerender(<BankMasteryPanel workspaceId="b" />)
  expect(screen.queryByRole('alert')).toBeNull()
  rerender(<BankMasteryPanel workspaceId="c" />)
  await act(async () => oldResult(summary('Stale workspace')))
  expect(screen.queryByText('Stale workspace')).toBeNull()
  await act(async () => newResult(summary('Current workspace')))
  expect(screen.getByText('Current workspace')).toBeInTheDocument()
})

it('filters out unrelated cross-subject evidence when scoped and hides when empty', async () => {
  const onSelectGroup = vi.fn()
  vi.mocked(getEvidenceGroups).mockResolvedValue({
    group_by: 'chapter',
    total: 2,
    denominator: 2,
    counts: { independent: 1, unmastered: 1 },
    rates: { independent: 0.5 },
    groups: [
      {
        key: 'Calculus\u0000Limits',
        label: '《Calculus》§Limits',
        total: 1,
        denominator: 1,
        counts: { independent: 1 },
        rates: { independent: 1 },
      },
      {
        key: 'Junior Math\u0000Linear',
        label: '《Junior Math》§Linear',
        total: 1,
        denominator: 1,
        counts: { unmastered: 1 },
        rates: { independent: 0 },
      },
    ],
  })

  const { rerender } = render(
    <BankMasteryPanel
      scopeActive
      scopeLoading={false}
      scopedItems={[{ material_title: 'Junior Math', section_title: 'Linear', knowledge_point_id: '' }]}
      onSelectGroup={onSelectGroup}
    />
  )

  const toggle = await screen.findByTestId('bank-mastery-toggle-btn')
  fireEvent.click(toggle)
  expect(screen.queryByText('《Calculus》§Limits')).toBeNull()
  const btn = screen.getByText('《Junior Math》§Linear').closest('button')
  expect(btn).not.toBeNull()
  fireEvent.click(btn!)
  expect(onSelectGroup).toHaveBeenCalledWith({
    groupBy: 'chapter',
    key: 'Junior Math\u0000Linear',
    label: '《Junior Math》§Linear',
  })

  rerender(
    <BankMasteryPanel
      scopeActive
      scopeLoading={false}
      scopedItems={[]}
      onSelectGroup={onSelectGroup}
    />
  )
  expect(document.querySelector('[data-mastery-groups="true"]')).toBeNull()
})

it('keeps scoped panel mounted with loading state when switching Chapter -> Knowledge point while expanded', async () => {
  let resolveTopics!: (value: EvidenceGroupedSummary) => void
  vi.mocked(getEvidenceGroups)
    .mockResolvedValueOnce({
      group_by: 'chapter',
      total: 1,
      denominator: 1,
      counts: { independent: 1 },
      rates: { independent: 1 },
      groups: [
        {
          key: 'Junior Math\u0000Linear',
          label: '《Junior Math》§Linear',
          total: 1,
          denominator: 1,
          counts: { independent: 1 },
          rates: { independent: 1 },
        },
      ],
    })
    .mockImplementationOnce(() => new Promise(resolve => { resolveTopics = resolve }))

  render(
    <BankMasteryPanel
      scopeActive
      scopeLoading={false}
      scopedItems={[{ material_title: 'Junior Math', section_title: 'Linear', knowledge_point_id: '' }]}
      onSelectGroup={vi.fn()}
    />
  )

  const toggle = await screen.findByTestId('bank-mastery-toggle-btn')
  fireEvent.click(toggle)
  expect(screen.getByText('《Junior Math》§Linear')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('tab', { name: 'Knowledge point' }))
  expect(document.querySelector('[data-mastery-groups="true"]')).not.toBeNull()
  expect(screen.getByRole('status')).toHaveTextContent('Loading…')
  expect(screen.getByRole('tab', { name: 'Chapter' })).toBeInTheDocument()

  await act(async () =>
    resolveTopics({
      group_by: 'topic',
      total: 1,
      denominator: 1,
      counts: { independent: 1 },
      rates: { independent: 1 },
      groups: [],
    })
  )
  expect(document.querySelector('[data-mastery-groups="true"]')).not.toBeNull()
  expect(screen.getByText('No graded answers yet')).toBeInTheDocument()
})
