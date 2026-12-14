import { act, fireEvent, render, renderHook, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useAttempt } from '@/features/course-study/useAttempt'
import { getArea, isIndependent, openAttempt, type Attempt } from '@/features/course-study/attempts'
import { useQuestions } from '@/features/course-study/useQuestions'
import { consult } from '@/features/course-study/api'
import { Transcript, Worksheet } from '@/features/course-study/PracticeSource'
import PracticeGuide from '@/features/course-study/PracticeGuide'
import { lessonMath, practiceContext } from '@/features/course-study/practiceContext'
import MappingLab, { mapPoints } from '@/features/course-study/MappingLab'

const api = vi.hoisted(() => vi.fn<(...args: unknown[]) => Promise<Attempt>>())
vi.mock('@/shared/api/typed-client', () => ({ apiRequest: api }))
vi.mock('@/features/course-study/api', async orig => ({
  ...(await orig<typeof import('@/features/course-study/api')>()),
  consult: vi.fn(),
}))
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
vi.mock('@/shared/ui/InlineMathText', () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}))

const scope = { courseId: 'course', workspaceId: 'desk' }
const sample: Attempt = {
  attempt_id: 'id',
  source: { material_id: 'A', item_id: 'iii', revision: 2, version: 3 },
  work: {},
  version: 1,
  status: 'working',
  updated_at: 0,
  mode: 'independent',
  variant: 'original',
  question: { number: '1 (Ⅲ)', page: 9, prompt: 'x(t)', conditions: '', given: [], areas: [] },
}
beforeEach(() => {
  api.mockReset()
})
afterEach(() => {
  vi.useRealTimers()
})

it('requests only the attempt and its fixed image identifier for an independent sheet', async () => {
  api.mockResolvedValueOnce(sample)
  const signal = new AbortController().signal
  const view = await openAttempt(scope, { id: sample.attempt_id }, signal)
  expect(isIndependent(view)).toBe(true)
  expect(isIndependent({ ...view, status: 'submitted' })).toBe(false)
  await getArea(scope, view.attempt_id, 'figure', signal)
  expect(api.mock.calls).toEqual([
    [
      'get',
      '/api/courses/{course_id}/study/attempts/{attempt_id}',
      {
        path: { course_id: 'course', attempt_id: 'id' },
        workspaceId: 'desk',
        cache: 'no-store',
        signal,
      },
    ],
    [
      'get',
      '/api/courses/{course_id}/study/attempts/{attempt_id}/areas/{area_id}',
      {
        path: { course_id: 'course', attempt_id: 'id', area_id: 'figure' },
        workspaceId: 'desk',
        cache: 'no-store',
        signal,
      },
    ],
  ])
})

it('queues a new answer behind a slow save without reverting it or sending a stale base', async () => {
  let resolve!: (view: Attempt) => void
  api.mockImplementationOnce(
    () =>
      new Promise<Attempt>(ok => {
        resolve = ok
      })
  )
  const { result } = renderHook(() => useAttempt(scope, sample))
  let one!: Promise<boolean>, two!: Promise<boolean>
  await act(async () => {
    result.current.edit({ reasoning: 'first' })
    one = result.current.flush()
  })
  await act(async () => {
    result.current.edit({ reasoning: 'second' })
    two = result.current.flush()
  })
  expect(api).toHaveBeenCalledTimes(1)
  api.mockResolvedValueOnce({ ...sample, version: 3, work: { reasoning: 'second' } })
  await act(async () => {
    resolve({ ...sample, version: 2, work: { reasoning: 'first' } })
    await one
    await two
  })
  expect(api.mock.calls[1][2]).toMatchObject({
    body: { base_version: 2, work: { reasoning: 'second' } },
  })
  expect(result.current.dirty).toBe(false)
  expect(result.current.work.reasoning).toBe('second')
})

it('preserves whitespace and retries the identical receipt on a lost response', async () => {
  vi.useFakeTimers()
  const { result } = renderHook(() => useAttempt(scope, sample))
  const work = { reasoning: '  f(u) = g((1-u)/2) \n' }
  api.mockRejectedValueOnce(new Error('timeout'))
  act(() => result.current.edit(work))
  await act(async () => {
    await vi.advanceTimersByTimeAsync(700)
  })
  expect(result.current.work).toEqual(work)
  expect(result.current.dirty).toBe(true)
  expect(result.current.error).toBe('study.writeProblem')
  api.mockResolvedValueOnce({ ...sample, work, version: 2 })
  await act(async () => {
    await result.current.retry()
  })
  expect(api.mock.calls[1]).toEqual(api.mock.calls[0])
  expect(result.current.dirty).toBe(false)
  expect(result.current.error).toBe('')
})

it('keeps drafts apart across same-number items and omits unselected step text', async () => {
  const a = {
    initial: { material_id: 'a', revision: 1, locator: 4 },
    step: 'private A',
    questionId: 'question-A',
    key: 'A.iii',
  }
  const b = { initial: { material_id: 'b', revision: 1, locator: 4 }, step: 'B', key: 'B.iii' }
  const { result } = renderHook(() => useQuestions(scope, vi.fn()))
  const at = () => result.current.forContext(a)
  act(() => at().patch({ text: 'partly written' }))
  expect(result.current.forContext(b).entry.text).toBeUndefined()
  expect(at().entry.text).toBe('partly written')
  act(() => at().patch({ text: 'Why?', sources: [b.initial], explain: true }))
  vi.mocked(consult).mockRejectedValueOnce(new Error('offline'))
  await act(async () => {
    await at().ask('en')
  })
  const sent = vi.mocked(consult).mock.calls.at(-1)?.[1]
  expect(sent?.step).toBeUndefined()
  expect(sent?.question_id).toBeUndefined()
  expect(sent?.sources).toEqual([b.initial])
  expect(JSON.stringify(sent)).not.toContain('private A')
})

it('plots the same points as its table after prediction, reverse step and reset', () => {
  const points: [[number, number], [number, number], [number, number]] = [
    [0, 0],
    [1, 2],
    [3, 0],
  ]
  expect(mapPoints(points, 1, -2)).toEqual([
    [1, 0],
    [-1, 2],
    [-5, 0],
  ])
  render(
    <MappingLab diagram={{ points, offset: 1, factor: -2, given_axis: 'g', target_axis: 'f' }} />
  )
  expect(screen.queryByRole('table')).toBeNull()
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '−1' } })
  fireEvent.click(screen.getByText('study.tryPeak'))
  expect(screen.getByText(/study.guessGood/)).toBeTruthy()
  const table = () => screen.getByRole('table')
  expect(table().textContent).toContain('-1')
  expect(table().textContent).not.toContain('-5')
  for (let i = 0; i < 3; i++) fireEvent.click(screen.getByText('study.nextStep'))
  expect(table().textContent).toContain('-5')
  expect(document.querySelectorAll('polyline')).toHaveLength(2)
  fireEvent.click(screen.getByText('study.prevStep'))
  expect(document.querySelectorAll('polyline')).toHaveLength(1)
  fireEvent.change(screen.getByRole('slider'), { target: { value: '3' } })
  expect(screen.queryByRole('table')).toBeNull()
  expect(screen.getByText('study.trialInput')).toBeTruthy()
  fireEvent.click(screen.getByText('study.resetGraph'))
  expect((screen.getByRole('slider') as HTMLInputElement).value).toBe('1')
})

const guide = {
  method: 'time',
  goal: 'read',
  distinguish: 'direction',
  principle: 'inputs',
  steps: [
    { step_id: 'one', prompt: 'start here', hints: [] },
    { step_id: 'two', prompt: 'second step', hints: [] },
  ],
  variants: [],
}

it('shows only the current prompt in a guided attempt, including after a skip', () => {
  const { result } = renderHook(() => useAttempt(scope, { ...sample, guide, mode: 'guided' }))
  const onFocus = vi.fn()
  const view = (focus: number) => (
    <PracticeGuide
      practice={result.current}
      onFocus={onFocus}
      guide={guide}
      focus={focus}
      tab="steps"
      withMargin={false}
      onTab={vi.fn()}
      onAsk={vi.fn()}
      onMove={vi.fn()}
      onJump={vi.fn()}
      onAgain={vi.fn()}
    />
  )
  const { rerender } = render(view(0))
  expect(screen.getByText('start here')).toBeTruthy()
  expect(screen.queryByText('second step')).toBeNull()
  fireEvent.click(screen.getByText('study.skipStep'))
  expect(onFocus).toHaveBeenCalledWith(1)
  rerender(view(1))
  expect(screen.queryByText('start here')).toBeNull()
  expect(screen.getByText('second step')).toBeTruthy()
  expect(screen.getByText('study.nextUnfilled')).toBeTruthy()
  expect(screen.queryByText('study.guide.short')).toBeNull()
  const trigger = screen.getByRole('button', { name: 'study.askAt' })
  fireEvent.mouseDown(trigger)
  fireEvent.click(trigger)
  expect(document.activeElement).toBe(trigger)
})

it('keeps graph questions and answers apart across parameters, frames and written work', () => {
  const view: Attempt = {
    ...sample,
    mode: 'example',
    guide: {
      ...guide,
      diagram: {
        points: [
          [0, 0],
          [1, 2],
          [3, 0],
        ],
        offset: 1,
        factor: -2,
        given_axis: 'g',
        target_axis: 'f',
      },
    },
  }
  const original = practiceContext(view, 'steps', 0, undefined, 'start')
  const plot = (offset: number, frame: number) =>
    practiceContext(view, 'figure', 0, { offset, frame }, 'plot')
  expect(new Set([original, plot(1, 0), plot(2, 0), plot(2, 1)].map(x => x.key)).size).toBe(4)
  expect(plot(2, 1).step).toContain('f(2-2t)')
  expect(plot(2, 1).step).not.toContain('start here')
  expect(original.step).toBe('start here')
})

it('formats numeric lists from old guides without rewriting prose prices', () => {
  expect(lessonMath('$0, 1, 3$')).toBe('$0,1,3$')
  expect(lessonMath('$200 or $300')).toBe('$200 or $300')
})

it('lifts a short item heading without interpreting a formula or a line of the question as a title', () => {
  const { rerender } = render(<Transcript text={'Ⅲ. 反求原图\n已知 g(t) = f(1−2t)'} />)
  expect(screen.getByRole('heading').textContent).toBe('Ⅲ. 反求原图')
  expect(screen.getByText('已知 g(t) = f(1−2t)')).toBeTruthy()
  rerender(<Transcript text={'1. x[n] = 1\nfind y[n].'} />)
  expect(screen.queryByRole('heading')).toBeNull()
})

it('records a requested wrong step before any typing and refuses a focus on an independent sheet', async () => {
  const guided: Attempt = {
    ...sample,
    mode: 'guided',
    guide: {
      distinguish: '',
      goal: '',
      method: '',
      principle: '',
      variants: [],
      steps: ['a', 'b', 'c'].map(step_id => ({ step_id, prompt: '', hints: [] })),
    },
  }
  const saved = { ...guided, version: 2, work: { focus: 2 } }
  api.mockResolvedValueOnce(saved)
  const view = renderHook(() => useAttempt(scope, guided, 2))
  expect(view.result.current.work.focus).toBe(2)
  expect(view.result.current.dirty).toBe(true)
  await act(async () => {
    await view.result.current.flush()
  })
  expect(api.mock.calls[0][2]).toMatchObject({
    keepalive: true,
    body: { base_version: 1, work: { focus: 2 } },
  })
  expect(view.result.current.dirty).toBe(false)
  view.unmount()
  const off = renderHook(() => useAttempt(scope, sample, 2))
  expect(off.result.current.work.focus).toBeUndefined()
  expect(off.result.current.dirty).toBe(false)
})

it('waits for an unsent practice draft before a workspace switch and blocks the switch on error', async () => {
  api.mockRejectedValueOnce(new Error('lost connection'))
  const view = renderHook(() => useAttempt(scope, sample))
  act(() => view.result.current.edit({ reasoning: 'a line still being typed' }))
  const tasks: Promise<void>[] = []
  await act(async () => {
    window.dispatchEvent(new CustomEvent('deeptutor:before-workspace-switch', { detail: tasks }))
    expect(tasks).toHaveLength(1)
    await expect(tasks[0]).rejects.toThrow('unsaved_study_work')
  })
  expect(view.result.current.dirty).toBe(true)
  expect(view.result.current.error).toBe('study.writeProblem')
  api.mockResolvedValueOnce({ ...sample, work: view.result.current.work, version: 2 })
  await act(async () => {
    await view.result.current.retry()
  })
  expect(api.mock.calls[0]).toEqual(api.mock.calls[1])
  expect(view.result.current.dirty).toBe(false)
})

it('keeps an explicit return target for a partially written question and never copies its text to the next paper', () => {
  const paperA = { ...sample, mode: 'example' as const, guide }
  const paperB = { ...paperA, source: { ...sample.source, material_id: 'B' }, attempt_id: 'second' }
  const location = practiceContext(paperA, 'steps', 1, undefined, 'Part III')
  const other = practiceContext(paperB, 'steps', 1, undefined, 'Part III')
  const { result } = renderHook(() => useQuestions(scope, vi.fn()))
  act(() => result.current.forContext(location).patch({ text: 'Half a sentence' }))
  const atB = () => result.current.forContext(other)
  expect(atB().entry.text).toBeUndefined()
  expect(atB().practiceDrafts).toMatchObject([
    {
      key: location.key,
      location: { id: paperA.attempt_id, focus: 1, tab: 'steps' },
      anchor: location.initial,
    },
  ])
  expect(JSON.stringify(atB().practiceDrafts)).not.toContain('Half a sentence')
  act(() => result.current.forContext(location).patch({ text: '' }))
  expect(atB().practiceDrafts).toEqual([])
})
it('remembers which graph and trial to reopen, without merging different attempts', () => {
  const view: Attempt = {
    ...sample,
    mode: 'example',
    guide: {
      ...guide,
      diagram: {
        points: [
          [0, 0],
          [1, 2],
          [3, 0],
        ],
        offset: 1,
        factor: -2,
        given_axis: 'g',
        target_axis: 'f',
      },
    },
  }
  const trial = { offset: 3, frame: 1, guess: '-1' }
  const ctx = practiceContext(view, 'figure', 0, trial, 'frame 1')
  const newer = practiceContext({ ...view, attempt_id: 'new' }, 'figure', 0, trial, 'frame 1')
  expect(ctx.key).not.toBe(newer.key)
  expect(ctx.location).toMatchObject({ id: view.attempt_id, tab: 'figure', trial })
  expect(ctx.step).toContain('f(3-2t)')
  expect(ctx.step).not.toContain('-1')
})

it('prints only an independent prompt, without carried work or incomplete figures', () => {
  const question: Attempt['question'] = {
    ...sample.question,
    given: [
      { number: '1', use: 'shared', prompt: 'Same premises', conditions: 'n>0' },
      {
        number: '2',
        use: 'result',
        prompt: 'Calculate earlier value',
        conditions: '',
        carried: 'old mistake',
      },
    ],
    areas: [
      { area_id: 'a', page: 9, kind: 'figure' },
      { area_id: 'b', page: 10, kind: 'table' },
    ],
  }
  const fig = 'data:image/png;base64,AA=='
  const page = (q: Attempt['question'] | undefined, figures: Record<string, string>) => (
    <Worksheet question={q} figures={figures} version={3} original />
  )
  const { rerender, unmount } = render(page(undefined, {}))
  const sheet = () => document.body.querySelector('body > .study-worksheet')!
  expect(sheet().textContent).toBe('study.printMode')
  rerender(page(question, { a: fig }))
  expect(sheet().textContent).toBe('study.printPending')
  expect(sheet().querySelector('img')).toBeNull()
  rerender(page(question, { b: fig, a: fig }))
  expect(sheet().hasAttribute('hidden')).toBe(true)
  expect(sheet().querySelectorAll('img')).toHaveLength(2)
  expect(Array.from(sheet().querySelectorAll('img'), i => i.alt)).toEqual([
    'study.area.figure',
    'study.area.table',
  ])
  expect(sheet().querySelector('button,input,textarea,iframe,canvas')).toBeNull()
  expect(sheet().textContent).toContain('Same premises')
  expect(sheet().textContent).toContain('n>0')
  expect(sheet().textContent).toContain('Calculate earlier value')
  expect(sheet().textContent).toContain('x(t)')
  expect(sheet().textContent).toContain('study.answerSpace')
  expect(sheet().textContent).not.toContain('old mistake')
  expect(api).not.toHaveBeenCalled()
  unmount()
  expect(sheet()).toBeNull()
})
