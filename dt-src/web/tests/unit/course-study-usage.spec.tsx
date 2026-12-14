import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { initI18n } from '@/i18n/init'
import type { Schema } from '@/features/course-study/api'
import { Meter, ReceiptList } from '@/features/course-study/References'

initI18n('en')

const base: Schema['StudyReceipt'] = {
  lookup_id: 'private-lookup',
  created_at: 100,
  status: 'unavailable',
}

it('shows exact token counts, small fee ranges, free local calls and unknown prices separately', () => {
  render(
    <Meter
      complete
      usage={[
        { status: 'ok', tokens: 1234567, local: true, currency: 'CNY', cost_low: 0, cost_high: 0 },
        {
          status: 'ok',
          tokens: 51,
          estimated: true,
          currency: 'USD',
          cost_low: 0.000053,
          cost_high: 0.000082,
        },
        { status: 'ok', tokens: 7, has_price: false },
        { status: 'failed', has_price: true },
      ]}
    />
  )
  for (const label of [
    '1,234,567 tokens',
    'Local model',
    'CNY 0',
    'About 51 tokens',
    'USD 0.000053–0.000082',
    'Price unknown',
    'Usage unknown',
    'Insufficient data to estimate cost',
  ])
    expect(screen.getByText(label)).toBeTruthy()
  expect(screen.queryByText('Usage report incomplete')).toBeNull()
})

it.each([
  ['monthly_limit', /monthly spending limit/],
  ['operation_limit', /per-request spending limit/],
  ['need_rate', /price is missing/],
  ['check_budget', /budget could not be checked/],
  ['provider_quota', /no quota remaining/],
  ['rate_limited', /limiting requests/],
] as const)('explains %s without implying an unrecorded charge', (stopped_by, label) => {
  render(<ReceiptList receipts={[{ ...base, stopped_by }]} />)
  expect(screen.getByText(label)).toBeTruthy()
  expect(
    screen.queryByText(/Usage report incomplete|Price unknown|private-lookup|CNY 0/)
  ).toBeNull()
})

it('keeps partial usage visible when a later call is stopped', () => {
  render(
    <ReceiptList
      receipts={[{ ...base, stopped_by: 'rate_limited', usage: [{ status: 'ok', tokens: 63 }] }]}
    />
  )
  expect(screen.getByText(/limiting requests/)).toBeTruthy()
  expect(screen.getByText('63 tokens')).toBeTruthy()
  expect(screen.getByText('Usage report incomplete')).toBeTruthy()
  expect(screen.getByText('Price unknown')).toBeTruthy()
})

it('does not infer local or free from an old receipt without billing details', () => {
  render(<ReceiptList receipts={[base]} />)
  expect(screen.getByText('Usage report incomplete')).toBeTruthy()
  expect(screen.queryByText(/Local model|0 tokens|CNY 0/)).toBeNull()
})
