import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { initI18n } from '@/i18n/init'
import { MemoryMastery } from '@/components/memory/MemoryMastery'
import { memoryRequest } from '@/lib/memory-hub-api'

vi.mock('@/lib/memory-hub-api', () => ({ memoryRequest: vi.fn() }))
initI18n('en')

it('loads the verified acquisition and retention scores when the learner opens mastery', async () => {
  vi.mocked(memoryRequest).mockResolvedValue({entities: [
    {id: 'optics', label: 'Refraction', metadata: {verified_attempts: 2, acquisition_score: 0.83, live_mastery: 0.41}},
    {id: 'unattempted', label: 'Unattempted topic', metadata: {verified_attempts: 0, acquisition_score: 0.05, live_mastery: 0}},
  ]})
  render(<MemoryMastery epoch={0} />)
  expect(memoryRequest).not.toHaveBeenCalled()
  const toggle = screen.getByRole('button', { name: 'Expand · Concept mastery' })
  fireEvent.click(toggle)
  expect(toggle).toHaveAccessibleName('Collapse · Concept mastery')
  expect(await screen.findByText('Acquisition 83%')).toBeVisible()
  expect(screen.getByText('Retention 41%')).toBeVisible()
  expect(screen.queryByText('Unattempted topic')).toBeNull()
  expect(memoryRequest).toHaveBeenCalledWith('snapshot/mastery', 'GET', undefined, expect.any(AbortSignal))
})
