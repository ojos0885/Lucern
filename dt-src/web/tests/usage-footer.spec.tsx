import React from 'react'
import { render, screen, fireEvent, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { UsageFooter } from '@/features/chat/messages/UsageFooter'
import {
  combineUsage,
  cumulativeMessageUsage,
  messageUsage,
  resolveCacheDisplay,
  type UsageSummary,
} from '@/features/chat/messages/usage-summary'
import type { StreamEvent } from '@/features/chat/model/protocol'
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      key.replace(/{{(.*?)}}/g, (_, k) => String(vars?.[k] ?? k)),
    i18n: { language: 'en' },
  }),
}))
const turn: UsageSummary = {
  total_tokens: 140,
  prompt_tokens: 100,
  completion_tokens: 40,
  total_calls: 1,
  cache_read_input_tokens: 80,
  cache_input_tokens: 100,
  cache_reported_calls: 1,
  cache_hit_rate: 0.8,
  ttft_seconds: 2,
  ttft_calls: 1,
  generation_seconds: 2,
  timed_completion_tokens: 40,
  tokens_per_second: 20,
  call_details: [
    {
      model: 'glm-5.3-flash',
      provider: 'zhipu',
      total_tokens: 140,
      prompt_tokens: 100,
      completion_tokens: 40,
      cache_read_input_tokens: 80,
      cache_hit_rate: 0.8,
      ttft_seconds: 2,
      tokens_per_second: 20,
    },
  ],
}
const other = {
  ...turn,
  total_tokens: 1040,
  prompt_tokens: 1000,
  cache_input_tokens: 1000,
  cache_read_input_tokens: 100,
  cache_hit_rate: 0.1,
  ttft_seconds: 4,
  ttft_calls: 2,
  generation_seconds: 8,
  timed_completion_tokens: 160,
}
const event = (type: string, metadata: Record<string, unknown>) =>
  ({ type, metadata }) as StreamEvent
it('weights cache and TPS by tokens/time, TTFT by calls', () => {
  const all = combineUsage([turn, other])
  expect(all.cache_hit_rate).toBeCloseTo(180 / 1100)
  expect(all.ttft_seconds).toBeCloseTo(10 / 3)
  expect(all.tokens_per_second).toBe(20)
})
it('counts snapshots once, preserves merged turns and old usage', () => {
  expect(
    messageUsage([
      event('result', { metadata: { usage_summary: turn } }),
      event('done', { usage_summary: turn }),
      event('result', { metadata: { usage_summary: other } }),
      event('done', { usage_summary: other }),
    ])?.total_tokens
  ).toBe(1180)
  const old = messageUsage([
    event('result', { metadata: { cost_summary: { total_tokens: 200, total_calls: 2 } } }),
  ])
  expect(old?.total_tokens).toBe(200)
  expect(old?.cache_hit_rate).toBeNull()
})
it('opens details, switches scope and requests, dismisses with Escape', () => {
  render(<UsageFooter turn={turn} session={combineUsage([turn, other])} />)
  const trigger = screen.getByRole('button', { name: /140 tokens/ })
  expect(trigger).not.toHaveTextContent('$')
  fireEvent.click(trigger)
  const panel = screen.getByRole('dialog')
  expect(within(panel).getByText('140')).toBeVisible()
  expect(within(panel).getByText('20.0 tok\/s')).toBeVisible()
  fireEvent.click(within(panel).getByRole('button', { name: 'This session' }))
  expect(within(panel).getByText('1,180')).toBeVisible()
  expect(within(panel).queryByRole('combobox')).toBeNull()
  expect(panel).not.toHaveTextContent('Cache hits are weighted')
  expect(within(panel).getAllByRole('term')).toHaveLength(10)
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(trigger).toHaveFocus()
})
it('keeps unknown cache unknown and closes on outside pointer', () => {
  render(<UsageFooter turn={{ total_tokens: 50 }} session={{ total_tokens: 50 }} />)
  fireEvent.click(screen.getByRole('button', { name: /50 tokens/ }))
  expect(screen.getAllByText('—').length).toBeGreaterThan(0)
  fireEvent.pointerDown(document.body)
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('cumulative totals stop at the selected reply, not the last session reply', () => {
  const messages = [turn, other, turn].map(usage => ({
    role: 'assistant',
    events: [event('done', { usage_summary: usage })],
  }))
  const totals = cumulativeMessageUsage(messages)
  expect(totals.map(usage => usage.total_tokens)).toEqual([140, 1180, 1320])
  expect(totals[0].cache_hit_rate).toBe(0.8)
})

it('keeps failed requests and retries separate, including the same model from different providers', () => {
  const usage: UsageSummary = {
    total_tokens: 35,
    call_details: [
      { call_id: 'first', model: 'shared-model', provider: 'provider-a', status: 'failed', estimated: true, total_tokens: 5 },
      { call_id: 'retry', model: 'shared-model', provider: 'provider-b', status: 'completed', estimated: false, total_tokens: 20 },
      { call_id: 'check', model: 'review-model', provider: 'provider-b', status: 'interrupted', total_tokens: 10 },
    ],
  }
  render(<UsageFooter turn={usage} session={usage} />)
  fireEvent.click(screen.getByRole('button', { name: /35 tokens/ }))
  const requests = within(screen.getByRole('region', { name: 'Requests in this turn' })).getAllByRole('listitem')
  expect(requests).toHaveLength(3)
  expect(requests[0]).toHaveTextContent('Request model: shared-model')
  expect(requests[0]).toHaveTextContent('Provider: provider-a')
  expect(requests[0]).toHaveTextContent('Status: Failed')
  expect(requests[0]).toHaveTextContent('5 tokens · Estimated tokens')
  expect(requests[1]).toHaveTextContent('Request model: shared-model')
  expect(requests[1]).toHaveTextContent('Provider: provider-b')
  expect(requests[1]).toHaveTextContent('Status: Completed')
  expect(requests[1]).toHaveTextContent('20 tokens · Reported tokens')
  expect(requests[2]).toHaveTextContent('Request model: review-model')
  expect(requests[2]).toHaveTextContent('Status: Interrupted')
  expect(requests[2]).toHaveTextContent('Token measurement not recorded')
})

it('does not infer request details for legacy replies from aggregate usage', () => {
  const usage = { total_tokens: 50, total_calls: 4 }
  render(<UsageFooter turn={usage} session={usage} />)
  fireEvent.click(screen.getByRole('button', { name: /50 tokens/ }))
  expect(screen.getByText('Request details were not recorded for this reply.')).toBeVisible()
  expect(screen.queryByRole('listitem')).toBeNull()
})

it('shows absent identifiers and measurement provenance without inventing values', () => {
  const usage: UsageSummary = { total_tokens: 0, call_details: [{ model: ' ', status: 'future-status' }] }
  render(<UsageFooter turn={usage} session={usage} />)
  fireEvent.click(screen.getByRole('button', { name: /0 tokens/ }))
  const request = screen.getByRole('listitem')
  expect(request).toHaveTextContent('Request model: Model not recorded')
  expect(request).toHaveTextContent('Provider: Provider not recorded')
  expect(request).toHaveTextContent('Status: Unknown')
  expect(request).toHaveTextContent('— tokens · Token measurement not recorded')
})

it('keeps per-turn requests out of the cumulative session view', () => {
  render(<UsageFooter turn={turn} session={{ total_tokens: 200, call_details: [] }} />)
  fireEvent.click(screen.getByRole('button', { name: /140 tokens/ }))
  expect(screen.getByText('Request model: glm-5.3-flash')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'This session' }))
  expect(screen.queryByRole('region', { name: 'Requests in this turn' })).toBeNull()
  expect(screen.getByRole('dialog')).not.toHaveTextContent('glm-5.3-flash')
  fireEvent.click(screen.getByRole('button', { name: 'This turn' }))
  expect(screen.getByText('Request model: glm-5.3-flash')).toBeVisible()
})

it('bounds the expanded receipt in a simulated 390px viewport and restores focus on close', () => {
  vi.stubGlobal('innerWidth', 390)
  vi.stubGlobal('innerHeight', 844)
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    return (this.getAttribute('role') === 'dialog'
      ? { top: 0, left: 0, right: 272, bottom: 700, width: 272, height: 700 }
      : { top: 700, left: 300, right: 385, bottom: 720, width: 85, height: 20 }) as DOMRect
  })
  try {
    const usage: UsageSummary = {
      total_tokens: 2,
      call_details: [{ model: 'very-long-model-name-'.repeat(15), provider: 'provider-'.repeat(20) }],
    }
    render(<UsageFooter turn={usage} session={usage} />)
    const trigger = screen.getByRole('button', { name: /2 tokens/ })
    fireEvent.click(trigger)
    const panel = screen.getByRole('dialog')
    expect(Number.parseFloat(panel.style.left)).toBeGreaterThanOrEqual(12)
    expect(Number.parseFloat(panel.style.left) + 272).toBeLessThanOrEqual(378)
    expect(Number.parseFloat(panel.style.top)).toBeGreaterThanOrEqual(12)
    expect(Number.parseFloat(panel.style.top) + 700).toBeLessThanOrEqual(832)
    expect(screen.getByText(/Request model: very-long/)).toHaveClass('break-all')
    expect(panel).toHaveClass('overflow-y-auto')
    fireEvent.click(within(panel).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(trigger).toHaveFocus()
  } finally {
    vi.unstubAllGlobals()
  }
})

it('repositions an open receipt when a later usage snapshot adds requests', () => {
  vi.stubGlobal('innerWidth', 390)
  vi.stubGlobal('innerHeight', 844)
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const height = this.querySelectorAll('li').length > 1 ? 700 : 200
    return (this.getAttribute('role') === 'dialog'
      ? { top: 0, left: 0, right: 272, bottom: height, width: 272, height }
      : { top: 700, left: 300, right: 385, bottom: 720, width: 85, height: 20 }) as DOMRect
  })
  try {
    const view = render(<UsageFooter turn={turn} session={turn} />)
    fireEvent.click(screen.getByRole('button', { name: /140 tokens/ }))
    const panel = screen.getByRole('dialog')
    expect(Number.parseFloat(panel.style.top)).toBe(492)
    const next = { ...turn, call_details: [...turn.call_details!, { model: 'second-request' }] }
    view.rerender(<UsageFooter turn={next} session={next} />)
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
    expect(Number.parseFloat(panel.style.top)).toBe(132)
    expect(Number.parseFloat(panel.style.top) + 700).toBeLessThanOrEqual(832)
  } finally {
    vi.unstubAllGlobals()
  }
})

it('preserves undefined reasoning_tokens in combineUsage and displays multi-call Gemini reasoning & cold-start cache', () => {
  const combinedNoReasoning = combineUsage([{ total_tokens: 100, prompt_tokens: 80, completion_tokens: 20 }])
  expect(combinedNoReasoning.reasoning_tokens).toBeUndefined()

  const combinedWithReasoning = combineUsage([
    { total_tokens: 200, reasoning_tokens: 40 },
    { total_tokens: 300 },
  ])
  expect(combinedWithReasoning.reasoning_tokens).toBe(40)

  expect(resolveCacheDisplay({ cache_reported_calls: 0, cache_hit_rate: null })).toEqual({
    kind: 'unsupported',
    ratePercent: null,
  })
  expect(resolveCacheDisplay({ cache_reported_calls: 2, cache_hit_rate: 0 })).toEqual({
    kind: 'cold_miss',
    ratePercent: 0,
  })
  expect(resolveCacheDisplay({ cache_reported_calls: 0, cache_hit_rate: null, cache_status: 'cold_start' })).toEqual({
    kind: 'cold_miss',
    ratePercent: 0,
  })

  const multiCallGemini: UsageSummary = {
    total_tokens: 27012,
    prompt_tokens: 25079,
    completion_tokens: 490,
    reasoning_tokens: 1443,
    total_calls: 2,
    cache_reported_calls: 2,
    cache_input_tokens: 25079,
    cache_read_input_tokens: 0,
    cache_hit_rate: 0,
  }
  render(<UsageFooter turn={multiCallGemini} session={multiCallGemini} />)
  const trigger = screen.getByRole('button', { name: /27K tokens/i })
  expect(trigger).toHaveTextContent('usage.coldCacheShort')
  fireEvent.click(trigger)
  const panel = screen.getByRole('dialog')
  expect(within(panel).getAllByRole('term')).toHaveLength(10)
  expect(within(panel).getByText('1,443')).toBeVisible()
  expect(within(panel).getByText('usage.coldCacheRate')).toBeVisible()
  expect(screen.getByTestId('usage-cold-cache-hint')).toBeVisible()
})

it('renders — for unreported reasoning_tokens coming through messageUsage', () => {
  const summary = messageUsage([
    event('done', {
      usage_summary: {
        total_tokens: 120,
        prompt_tokens: 100,
        completion_tokens: 20,
        total_calls: 1,
      },
    }),
  ])!
  expect(summary.reasoning_tokens).toBeUndefined()
  render(<UsageFooter turn={summary} session={summary} />)
  fireEvent.click(screen.getByRole('button', { name: /120 tokens/i }))
  const panel = screen.getByRole('dialog')
  const reasoningTerm = within(panel).getByText('Reasoning tokens')
  expect(reasoningTerm.parentElement).toHaveTextContent('—')
})

it('preserves cache_hit_rate: 0 in combineUsage when cache_input_tokens is omitted, without breaking weighted hits or unsupported', () => {
  const coldTurn: UsageSummary = {
    total_calls: 3,
    cache_reported_calls: 1,
    cache_hit_rate: 0,
    prompt_tokens: 1000,
    completion_tokens: 200,
    total_tokens: 1200,
  }

  const combined = combineUsage([coldTurn])
  expect(combined.cache_hit_rate).toBe(0)
  expect(resolveCacheDisplay(combined)).toEqual({ kind: 'cold_miss', ratePercent: 0 })

  const viaMessage = messageUsage([event('done', { usage_summary: coldTurn })])!
  expect(viaMessage.cache_hit_rate).toBe(0)
  expect(resolveCacheDisplay(viaMessage)).toEqual({ kind: 'cold_miss', ratePercent: 0 })

  const cumulative = cumulativeMessageUsage([
    { role: 'assistant', events: [event('done', { usage_summary: coldTurn })] },
  ])[0]
  expect(cumulative.cache_hit_rate).toBe(0)
  expect(resolveCacheDisplay(cumulative)).toEqual({ kind: 'cold_miss', ratePercent: 0 })

  const mixed = combineUsage([coldTurn, turn])
  expect(mixed.cache_hit_rate).toBeCloseTo(0.8)
  expect(resolveCacheDisplay(mixed)).toEqual({ kind: 'hit', ratePercent: 80 })

  const unsupported = combineUsage([
    { total_calls: 1, cache_hit_rate: 0, cache_status: 'unsupported' },
  ])
  expect(unsupported.cache_hit_rate).toBeNull()
  expect(resolveCacheDisplay(unsupported)).toEqual({ kind: 'unsupported', ratePercent: null })
})

it('returns unsupported when implicit_cache_supported is false and cache_reported_calls is 0 even with cache_hit_rate 0', () => {
  expect(
    resolveCacheDisplay({
      cache_reported_calls: 0,
      cache_hit_rate: 0,
      cache_status: undefined,
      implicit_cache_supported: false,
    })
  ).toEqual({ kind: 'unsupported', ratePercent: null })

  const combinedUnsupported = combineUsage([
    {
      total_calls: 1,
      cache_reported_calls: 0,
      cache_hit_rate: 0,
      implicit_cache_supported: false,
      prompt_tokens: 500,
      completion_tokens: 100,
      total_tokens: 600,
    },
  ])
  expect(resolveCacheDisplay(combinedUnsupported)).toEqual({
    kind: 'unsupported',
    ratePercent: null,
  })
})

it('renders prompt_tokens as Uncached input when cache_input_tokens is 0 on cold_start', () => {
  const coldStartZeroCacheInput: UsageSummary = {
    total_tokens: 27012,
    prompt_tokens: 25079,
    completion_tokens: 490,
    reasoning_tokens: 1443,
    total_calls: 1,
    cache_reported_calls: 0,
    cache_input_tokens: 0,
    cache_read_input_tokens: 0,
    cache_hit_rate: 0,
    cache_status: 'cold_start',
    implicit_cache_supported: true,
  }
  render(<UsageFooter turn={coldStartZeroCacheInput} session={coldStartZeroCacheInput} />)
  fireEvent.click(screen.getByRole('button', { name: /27K tokens/i }))
  const panel = screen.getByRole('dialog')
  const uncachedTerm = within(panel).getByText('Uncached input')
  expect(uncachedTerm.parentElement).toHaveTextContent('25,079')
})

it('preserves cold_start cache_status in combineUsage when combining omitted-status cold miss with unsupported turn', () => {
  const combined = combineUsage([
    { total_calls: 2, cache_reported_calls: 1, cache_hit_rate: 0 },
    {
      total_calls: 1,
      cache_hit_rate: 0,
      cache_status: 'unsupported',
      implicit_cache_supported: false,
    },
  ])
  expect(combined.cache_hit_rate).toBe(0)
  expect(combined.cache_status).toBe('cold_start')
  expect(resolveCacheDisplay(combined)).toEqual({
    kind: 'cold_miss',
    ratePercent: 0,
  })
})

it('coalesces viewport changes and cancels pending measurements on close', () => {
  const frames = new Map<number, FrameRequestCallback>()
  let next = 0
  vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => {
    frames.set(++next, cb)
    return next
  })
  vi.stubGlobal('cancelAnimationFrame', (id: number) => frames.delete(id))
  try {
    const { unmount } = render(<UsageFooter turn={turn} session={turn} />)
    fireEvent.click(screen.getByRole('button', { name: /140 tokens/ }))
    const panel = screen.getByRole('dialog')
    expect(panel).toHaveFocus()
    const initial = frames.size
    fireEvent.scroll(panel)
    expect(frames.size).toBe(initial)
    fireEvent.scroll(window)
    fireEvent.scroll(window)
    fireEvent.resize(window)
    expect(frames.size).toBe(initial + 1)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(frames.size).toBe(initial)
    unmount()
    fireEvent.resize(window)
    expect(frames.size).toBe(0)
  } finally {
    vi.unstubAllGlobals()
  }
})
