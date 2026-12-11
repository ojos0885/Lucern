import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { TodayReviewCard } from '@/components/learning/TodayReviewCard'
import { apiFetch } from '@/lib/api'

vi.mock('@/lib/api', () => ({ apiFetch: vi.fn(), apiUrl: (path: string) => path }))
vi.mock('@/lib/use-animated-number', () => ({ useAnimatedNumber: (value: number) => value }))
vi.mock('react-i18next', () => ({ useTranslation: () => ({
  t: (key: string, values?: Record<string, unknown>) => key.replace(/\{\{(\w+)\}\}/g, (_, name: string) => String(values?.[name] ?? name)),
  i18n: { language: 'en' },
}) }))

const today = {
  date: '2026-10-30', total_due: 12, estimate_minutes: 30,
  minutes_per_question: 2.5, next_due_at: null,
  groups: [
    { key: 'mistakes', due: 10, overdue: 1, reason: 'Due mistakes', estimate_minutes: 25, paused: false },
    { key: 'mastery', due: 2, overdue: 0, reason: 'Due knowledge points', estimate_minutes: 5, paused: false },
  ],
}
const destination = { href: '', origin: 'http://localhost', search: '' }
let queueOk = true

beforeEach(() => {
  vi.resetAllMocks()
  destination.href = ''
  destination.search = ''
  queueOk = true
  // jsdom intentionally cannot perform full-page navigation. Capture only that
  // browser boundary, retaining the real window for DOM/event interactions.
  const browserWindow = window
  vi.stubGlobal('window', new Proxy(browserWindow, {
    get(target, key) {
      if (key === 'location') return destination
      const value = Reflect.get(target, key, target)
      return key === 'addEventListener' || key === 'removeEventListener'
        ? value.bind(target)
        : value
    },
  }))
  vi.mocked(apiFetch).mockImplementation(async input => {
    const url = new URL(String(input), 'http://localhost')
    if (url.pathname.endsWith('/practice/today')) return Response.json(today)
    if (url.pathname.endsWith('/practice/queue')) {
      return queueOk
        ? Response.json([{ entry: { prompt: 'Question A' } }, { entry: { prompt: 'Question B' } }])
        : new Response('', { status: 503 })
    }
    throw new Error(`Unexpected request: ${url.pathname}`)
  })
})
afterEach(() => vi.unstubAllGlobals())

function requestedLimits() {
  return vi.mocked(apiFetch).mock.calls
    .map(([input]) => new URL(String(input), 'http://localhost'))
    .filter(url => url.pathname.endsWith('/practice/queue'))
    .map(url => url.searchParams.get('limit'))
}

it('links the daily session to the workspace whose review is displayed', async () => {
  destination.search = '?dt_workspace=finance'
  render(<TodayReviewCard />)
  expect((await screen.findByRole('link', { name: 'closedLoop.todayReviewStartAllBtn' })).getAttribute('href'))
    .toBe('/learning/practice?autostart=daily&dt_workspace=finance')
})

it.each([3, 5, 10])('the first click on %i questions uses that count for both request and destination', async size => {
  render(<TodayReviewCard />)
  fireEvent.click(await screen.findByRole('button', { name: `Do ${size} questions` }))
  await waitFor(() => expect(destination.href).toBe(`/learning/practice?limit=${size}&queued=2`))
  expect(requestedLimits()).toEqual([String(size)])
})

it('the five-question group preview does not override a later practice choice', async () => {
  render(<TodayReviewCard />)
  fireEvent.click((await screen.findAllByRole('button', { name: 'Show the questions' }))[0])
  await screen.findByText('Question A')
  expect(destination.href).toBe('')
  expect(requestedLimits()).toEqual(['5'])
  fireEvent.click(screen.getByRole('button', { name: 'Do 10 questions' }))
  await waitFor(() => expect(destination.href).toBe('/learning/practice?limit=10&queued=2'))
  expect(requestedLimits()).toEqual(['5', '10'])
})

it('keeps the learner in place when the review queue could not be loaded', async () => {
  queueOk = false
  render(<TodayReviewCard />)
  fireEvent.click(await screen.findByRole('button', { name: 'Do 5 questions' }))
  await screen.findByRole('alert')
  expect(destination.href).toBe('')
  expect(requestedLimits()).toEqual(['5'])
})

it('recovers a failed group preview without leaving its questions loading forever', async () => {
  queueOk = false
  render(<TodayReviewCard />)
  fireEvent.click((await screen.findAllByRole('button', {name: 'Show the questions'}))[0])
  await screen.findByRole('alert')
  queueOk = true
  fireEvent.click(screen.getByRole('button', {name: 'Retry'}))
  fireEvent.click((await screen.findAllByRole('button', {name: 'Show the questions'}))[0])
  await screen.findByText('Question A')
  expect(screen.queryByText('Loading…')).not.toBeInTheDocument()
  expect(requestedLimits()).toEqual(['5', '5'])
})
