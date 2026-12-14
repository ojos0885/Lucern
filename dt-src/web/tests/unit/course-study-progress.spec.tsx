import { act, fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { updateRecoveryPrincipal, BEFORE_FAMILY_CHANGE } from '@/lib/recovery-principal'
import { continueRoute, latestStudy, nextStudy } from '@/features/course-study/recent'
import { recentCourse, rememberCourse } from '@/features/course-study/pointer'
import type { Material, StudyView } from '@/features/course-study/api'
import type { Origin, Index } from '@/features/course-study/papers'
import { firstPage } from '@/features/course-study/ReadingRoom'
import { pointWriter, useProgress, useReadingPoint } from '@/features/course-study/useProgress'
import {
  practiceTarget,
  previousWork,
  selectedTasks,
  type Visit,
  type Task,
  type Progress,
} from '@/features/course-study/progress'
import { parseOmission, chapterOf } from '@/features/course-study/chapters'
import ReviewPlan, { estimate } from '@/features/course-study/ReviewPlan'
import PracticeHistory from '@/features/course-study/PracticeHistory'
import PracticeLauncher from '@/features/course-study/PracticeLauncher'

const api = vi.hoisted(() => vi.fn())
vi.mock('@/shared/api/typed-client', () => ({ apiRequest: api }))
vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'en' } }),
}))
vi.mock('@/features/course-study/SourceReader', () => ({ default: () => null }))
vi.mock('@/features/course-study/AskPane', () => ({ default: () => null }))
vi.mock('@/features/course-study/References', () => ({
  ReceiptList: () => null,
  NoteList: () => null,
}))
const scope = { workspaceId: 'desk', courseId: 'signals' }
const reading = { material_id: 'notes', revision: 2, zoom: 1.25, locator: 33 }
const source = { material_id: 'exam', revision: 1, version: 2, item_id: 'iii' }
const trace: Visit = {
  source,
  attempt_id: 'prior',
  number: '1 (Ⅲ)',
  status: 'submitted',
  first_exposure: true,
  mode: 'independent',
  variant: 'original',
  updated_at: 12,
  steps: 4,
  focus: 1,
  help_count: 0,
  can_carry: true,
  first_difference: 2,
}
const task: Task = {
  source,
  identity: 'q3',
  reason: 'review_error',
  minutes: 5,
  mode: 'guided',
  variant: 'original',
  latest: trace,
}
const next: Task = {
  ...task,
  source: { ...source, item_id: 'iv' },
  identity: 'q4',
  reason: 'start',
  mode: 'example',
  latest: null,
  minutes: 8,
}
const data: Progress = {
  budget: { minutes: 30 },
  reading,
  reading_version: 6,
  budget_version: 1,
  counts: { available: 2, opened: 1 },
  catalog_key: 'current',
  plan: { version: 2 },
  tasks: [task, next],
  history: [trace],
  history_count: 1,
  server_time: 200,
  today_minutes: 13,
}
const origin: Origin = {
  ...source,
  identity: 'q3',
  number: '1 (Ⅲ)',
  method: 'Test A',
  issues: [],
  ready: true,
  page: 1,
  concepts: [],
}
const child: Origin = {
  ...origin,
  identity: 'q4',
  number: '1 (Ⅳ)',
  item_id: 'iv',
  method: 'Test B',
  result_items: ['iii'],
}
const index: Index = {
  dated_count: 0,
  held_count: 0,
  paper_count: 1,
  ready_count: 2,
  unique_count: 2,
  years: [],
  papers: [
    {
      title: 'Exam',
      material_id: 'exam',
      role: 'paper',
      revision: 1,
      version: 2,
      origins: [origin, child],
    },
  ],
}
beforeEach(() => api.mockReset())
afterEach(() => vi.useRealTimers())

it('does not read history during a lock and discards a late response after a course switch', async () => {
  let release!: (snapshot: Progress) => void
  api
    .mockReturnValueOnce(
      new Promise<Progress>(ok => {
        release = ok
      })
    )
    .mockResolvedValueOnce({ ...data, history: [], history_count: 0 })
  const { result, rerender } = renderHook(({ s, allowed }) => useProgress(s, 1, allowed), {
    initialProps: { s: scope, allowed: false },
  })
  expect(api).not.toHaveBeenCalled()
  rerender({ s: scope, allowed: true })
  expect(api).toHaveBeenCalledOnce()
  expect(api.mock.calls[0][2]).toMatchObject({
    workspaceId: scope.workspaceId,
    path: { course_id: scope.courseId },
    cache: 'no-store',
  })
  const other = { workspaceId: 'other', courseId: 'math' }
  rerender({ s: other, allowed: true })
  expect(api.mock.calls[0][2].signal.aborted).toBe(true)
  await waitFor(() => expect(result.current.data?.history_count).toBe(0))
  await act(async () => release(data))
  expect(result.current.data?.history_count).toBe(0)
  rerender({ s: other, allowed: false })
  expect(api).toHaveBeenCalledTimes(2)
})

it('restores the exact material and zoom, clamps the locator, and ignores a stale edition', () => {
  const a: Material = {
    material_id: 'first',
    title: 'First',
    revision: 3,
    format: 'pdf',
    role: 'lecture',
    unit: 'page',
    unit_count: 90,
    status: 'ready',
  }
  const notes = { ...a, material_id: 'notes', revision: 2, unit_count: 40 }
  expect(firstPage([a, notes], data)).toMatchObject({
    material: 'notes',
    locator: 33,
    zoom: 1.25,
    jump: { locator: 33 },
  })
  expect(firstPage([a, { ...notes, unit_count: 24 }], data).locator).toBe(24)
  expect(firstPage([a, { ...notes, revision: 4 }], data)).toMatchObject({
    material: 'first',
    locator: 1,
    zoom: 1,
  })
  expect(
    firstPage([a, notes], data, { id: 'goal', title: 'Chapter', source: { ...notes, locator: 8 } })
      .locator
  ).toBe(8)
})

it('coalesces fast page changes and sends only the latest location after a slow acknowledgement', async () => {
  vi.useFakeTimers()
  let release!: (x: { version: number }) => void
  api
    .mockReturnValueOnce(
      new Promise<{ version: number }>(ok => {
        release = ok
      })
    )
    .mockResolvedValueOnce({ version: 8 })
  const writer = pointWriter(scope, data, vi.fn())
  writer.move(reading)
  await vi.advanceTimersByTimeAsync(700)
  expect(api).not.toHaveBeenCalled()
  writer.move({ ...reading, locator: 34 })
  writer.move({ ...reading, locator: 35 })
  const first = writer.flush()
  expect(api.mock.calls[0][2]).toMatchObject({
    keepalive: true,
    body: { base_version: 6, reading: { locator: 35 } },
  })
  writer.move({ ...reading, locator: 36 })
  writer.move({ ...reading, locator: 39, zoom: 2 })
  release({ version: 7 })
  await first
  expect(api).toHaveBeenCalledTimes(2)
  expect(api.mock.calls[1][2].body).toMatchObject({
    base_version: 7,
    reading: { locator: 39, zoom: 2 },
  })
  await writer.flush()
  expect(api).toHaveBeenCalledTimes(2)
})

it('retries a lost reading receipt before writing the later page and never changes the budget', async () => {
  api
    .mockRejectedValueOnce(new Error('reply lost'))
    .mockResolvedValueOnce({ version: 7 })
    .mockResolvedValueOnce({ version: 8 })
  const report = vi.fn()
  const writer = pointWriter(scope, data, report)
  writer.move({ ...reading, locator: 34 })
  await writer.flush()
  expect(report).toHaveBeenCalledWith('study.pageNotSaved')
  writer.move({ ...reading, locator: 38 })
  await writer.retry()
  expect(api.mock.calls[0][2].body).toEqual(api.mock.calls[1][2].body)
  expect(api.mock.calls[2][2].body).toMatchObject({ base_version: 7, reading: { locator: 38 } })
  expect(api.mock.calls[2][2].body).not.toHaveProperty('budget')
  expect(report).toHaveBeenLastCalledWith('')
})

it('never moves the reader on a hidden mount and flushes before the activity is hidden', async () => {
  vi.useFakeTimers()
  api.mockResolvedValue({ version: 7 })
  const { rerender, unmount } = renderHook(
    (show: boolean) => useReadingPoint(scope, data, { ...reading, locator: 38 }, show),
    { initialProps: false }
  )
  await act(async () => {
    await vi.advanceTimersByTimeAsync(700)
  })
  expect(api).not.toHaveBeenCalled()
  rerender(true)
  await act(async () => window.dispatchEvent(new Event('pagehide')))
  expect(api).toHaveBeenCalledOnce()
  unmount()
  expect(api).toHaveBeenCalledOnce()
})

it('opens the verified first difference only in guidance and resumes existing visits by ID', () => {
  expect(practiceTarget(task, 'zh-CN')).toMatchObject({
    focus: 1,
    start: { language: 'zh', source, mode: 'guided' },
  })
  expect(practiceTarget({ ...task, reason: 'compare', attempt_id: 'prior' }, 'en')).toEqual({
    id: 'prior',
  })
  expect(practiceTarget({ ...task, reason: 'waiting' }, 'en')).toBeUndefined()
  const independent = practiceTarget(
    { ...task, reason: 'transfer', mode: 'independent', variant: 'reverse' },
    'en'
  )
  expect(independent).not.toHaveProperty('focus')
  expect(independent).not.toHaveProperty('latest')
  expect(independent).toMatchObject({
    start: { source, language: 'en', mode: 'independent', variant: 'reverse' },
  })
})

it('offers only an explicit same-edition prerequisite, and only carries work after an opt-in', () => {
  const history = [
    { ...trace, superseded: true },
    { ...trace, variant: 'reverse' as const },
    { ...trace, status: 'working' as const },
    { ...trace, source: { ...source, version: 4 } },
    { ...trace, source: { ...source, material_id: 'other' } },
    trace,
    { ...trace, attempt_id: 'older' },
  ]
  expect(previousWork(origin, history)).toEqual([])
  expect(previousWork(child, history)).toEqual([trace])
  const start = vi.fn()
  render(
    <PracticeLauncher
      part={{ file: index.papers[0], origin: child }}
      scope={scope}
      progress={data}
      onClose={vi.fn()}
      onStart={start}
    />
  )
  const submit = screen.getByRole('button', { name: 'study.mode.independent' })
  fireEvent.click(submit)
  expect(start.mock.calls[0][0].start).not.toHaveProperty('prior_result_id')
  fireEvent.click(screen.getByLabelText('study.usePrevious'))
  fireEvent.click(submit)
  expect(start.mock.calls[1][0].start.prior_result_id).toBe('prior')
})

it('counts waiting and over-budget questions outside today even when their order is saved', () => {
  const scheduled = { ...data, plan: { plan_id: 'one', order: [next.source, task.source] } }
  expect(selectedTasks(scheduled)).toEqual([next, task])
  expect(estimate([next, task], 5)).toEqual(new Set(['q3']))
  expect(estimate([{ ...next, reason: 'waiting' }, task], 12)).toEqual(new Set(['q3']))
  expect(estimate([task, next], 0).size).toBe(0)
})

it('previews locally, submits in the edited order, then retries both original tokens on response loss', async () => {
  const onChange = vi.fn()
  const onClose = vi.fn()
  api
    .mockResolvedValueOnce({ version: 2 })
    .mockRejectedValueOnce(new Error('network'))
    .mockResolvedValueOnce({ version: 2 })
    .mockResolvedValueOnce(data)
  render(<ReviewPlan {...{ scope, index, data, onClose, onChange }} />)
  fireEvent.change(screen.getByRole('spinbutton'), { target: { value: '8' } })
  const row = screen.getAllByRole('listitem')[1]
  fireEvent.click(within(row).getByRole('button', { name: /study.moveEarlier/ }))
  expect(screen.getAllByRole('listitem')[0].textContent).toContain('Test B')
  expect(api).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'study.confirmOrder' }))
  await screen.findByRole('alert')
  expect(api.mock.calls[0][2].body).toMatchObject({
    budget: { minutes: 8, exam_on: null },
    base_version: 1,
  })
  expect(api.mock.calls[1][2].body).toMatchObject({
    catalog_key: 'current',
    base_version: 2,
    order: [next.source, task.source],
  })
  expect(onChange).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'study.confirmOrder' }))
  await waitFor(() => expect(onChange).toHaveBeenCalledWith(data))
  expect(api.mock.calls[2][2].body).toEqual(api.mock.calls[0][2].body)
  expect(api.mock.calls[3][2].body).toEqual(api.mock.calls[1][2].body)
  expect(onClose).toHaveBeenCalledOnce()
})

it('withdraws only after confirmation and never alters the submitted work', async () => {
  const onChange = vi.fn()
  const active = {
    ...data,
    plan: { plan_id: 'live', version: 7, order: [task.source] },
    tasks: [{ ...task, in_plan: true }, next],
  }
  api.mockResolvedValueOnce(data)
  render(
    <ReviewPlan scope={scope} index={index} data={active} onChange={onChange} onClose={vi.fn()} />
  )
  fireEvent.click(screen.getByRole('button', { name: 'study.withdraw' }))
  expect(api).not.toHaveBeenCalled()
  const confirm = screen.getByRole('dialog', { name: 'study.withdraw' })
  fireEvent.click(within(confirm).getByRole('button', { name: 'study.withdraw' }))
  await waitFor(() => expect(onChange).toHaveBeenCalledWith(data))
  expect(api).toHaveBeenCalledOnce()
  expect(api.mock.calls[0][2].body).toEqual({
    request_id: expect.any(String),
    base_version: 7,
    plan_id: 'live',
  })
})

it('shows actual denominators and no fabricated percent, then resumes an older draft', async () => {
  const first = { ...data, counts: { fresh: 2, fresh_verified: 1 }, history_count: 2 }
  const onStart = vi.fn()
  api.mockResolvedValueOnce({
    ...first,
    history: [{ ...trace, mode: 'guided', status: 'working', attempt_id: 'draft' }],
  })
  render(
    <PracticeHistory scope={scope} index={index} data={first} onStart={onStart} onClose={vi.fn()} />
  )
  expect(screen.getByText('1 / 2')).toBeTruthy()
  expect(screen.getAllByText('study.noAttempts')).toHaveLength(2)
  fireEvent.click(screen.getByRole('button', { name: 'study.olderRecords' }))
  fireEvent.click(await screen.findByRole('button', { name: /study.goOn/ }))
  expect(api.mock.calls[0][2].query).toEqual({ offset: 1, limit: 30 })
  expect(onStart).toHaveBeenCalledWith({ id: 'draft' })
})

const course: StudyView = {
  course_id: 'signals',
  name: 'Signals',
  version: 1,
  outline: {},
  strict: false,
  materials: [
    {
      ...reading,
      unit_count: 61,
      title: 'Slides',
      format: 'pdf',
      unit: 'page',
      status: 'ready',
      role: 'lecture',
    },
  ],
}

it('persists only a course pointer per resolved owner, workspace and subject', () => {
  updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: 'alice' })
  rememberCourse('user:alice', scope, 'physics')
  expect(recentCourse('user:alice', 'desk', 'physics')).toBe('signals')
  expect(recentCourse('user:alice', 'desk', 'all')).toBe('signals')
  expect(recentCourse('user:alice', 'desk', 'math')).toBeNull()
  expect(recentCourse('user:alice', 'elsewhere', 'physics')).toBeNull()
  updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: 'bob' })
  expect(recentCourse('user:bob', 'desk', 'physics')).toBeNull()
  expect(recentCourse('user:alice', 'desk', 'physics')).toBeNull()
  rememberCourse('user:alice', { ...scope, courseId: 'private' }, 'physics')
  updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: 'alice' })
  expect(recentCourse('user:alice', 'desk', 'physics')).toBe('signals')
  expect(continueRoute(scope, true, 'id')).toMatch(
    /study\/signals\?dt_workspace=desk&mode=exam&resume=id$/
  )
  updateRecoveryPrincipal(null)
})

it('requests only a title projection and no practice history during an independent or strict session', async () => {
  const locked = { ...course, materials: [], active_attempt_id: 'lock' }
  api.mockResolvedValueOnce(locked).mockResolvedValueOnce({ ...locked, strict: true })
  const signal = new AbortController().signal
  expect(nextStudy(await latestStudy(scope, signal), false).kind).toBe('independent')
  expect(nextStudy(await latestStudy(scope, signal), false).kind).toBe('locked')
  expect(api).toHaveBeenCalledTimes(2)
  expect(
    api.mock.calls.every(
      ([, url, options]) =>
        url.endsWith('/study') && options.query.overview && options.cache === 'no-store'
    )
  ).toBe(true)
})

it('resumes a draft over a reading position, with no shortcut to a superseded edition', () => {
  const draft = {
    ...task,
    reason: 'resume' as const,
    attempt_id: 'draft',
    latest: { ...trace, mode: 'guided' as const, status: 'working' as const, focus: 2 },
  }
  const progress = { ...data, tasks: [draft], read_at: 63 }
  expect(nextStudy({ course, progress }, false)).toMatchObject({
    kind: 'draft',
    id: 'draft',
    visit: { focus: 2 },
  })
  const stale = {
    ...progress,
    tasks: [{ ...draft, latest: { ...draft.latest, superseded: true } }],
  }
  expect(nextStudy({ course, progress: stale }, false)).toMatchObject({
    kind: 'reading',
    point: reading,
  })
  expect(nextStudy({ course, progress: stale }, true).kind).toBe('review')
})

it('finishes an outstanding page write before a household profile switch', async () => {
  let finish!: (x: { version: number }) => void
  api.mockReturnValueOnce(
    new Promise<{ version: number }>(ok => {
      finish = ok
    })
  )
  const { unmount } = renderHook(() =>
    useReadingPoint(scope, data, { ...reading, locator: 39 }, true)
  )
  const tasks: Promise<void>[] = []
  act(() => {
    window.dispatchEvent(new CustomEvent(BEFORE_FAMILY_CHANGE, { detail: tasks }))
  })
  expect(tasks).toHaveLength(1)
  expect(api).toHaveBeenCalledOnce()
  await act(async () => {
    finish({ version: 7 })
    await Promise.all(tasks)
  })
  unmount()
  expect(api).toHaveBeenCalledOnce()
})

it('recognizes only explicit chapter commands, including bilingual labels', () => {
  expect(parseOmission('今年不考第二章，但保留那道跨章题。')).toEqual({
    chapter: 2,
    keepShared: true,
  })
  expect(parseOmission('Exclude Chapter 2 but keep cross-chapter questions')).toEqual({
    chapter: 2,
    keepShared: true,
  })
  expect(parseOmission('跳过第十七章')).toEqual({ chapter: 17, keepShared: false })
  expect(chapterOf('第 二十 章 · 极限')).toBe(20)
  expect(chapterOf('Chapter 22: Stochastic processes')).toBe(22)
  for (const s of ['第二题', '第2章到第3章', 'Ⅲ', '第4页', 'Chapter 0', 'Chapter 1/2'])
    expect(chapterOf(s)).toBeUndefined()
  for (const s of [
    '排除第二章，保留第六题',
    '不考第2、3章',
    '不考第二章吗',
    'skip chapters 2–4',
    'exclude chapter 2 except the last test',
  ])
    expect(parseOmission(s)).toBeUndefined()
})

it('previews current and replacement work, protects the shared question, and never posts on cancel', async () => {
  const tagged = {
    ...index,
    papers: [
      {
        ...index.papers[0],
        origins: [
          { ...origin, concepts: ['第二章', '时间变换'] },
          { ...child, concepts: ['Chapter 2', '第三章'] },
        ],
      },
    ],
  }
  const props = {
    scope,
    index: tagged,
    data: { ...data, budget: { minutes: 8 } },
    onClose: vi.fn(),
    onChange: vi.fn(),
  }
  render(<ReviewPlan {...props} />)
  const show = () => fireEvent.click(screen.getByText('study.adjustChapters'))
  const input = () => {
    fireEvent.change(screen.getByRole('textbox', { name: 'study.chapterInput' }), {
      target: { value: '今年不考第二章，但保留那道跨章题' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'study.previewChanges' }))
  }
  const confirm = () =>
    screen.getByRole('button', { name: 'study.confirmOrder' }) as HTMLButtonElement
  show()
  input()
  expect(confirm().disabled).toBe(true)
  fireEvent.click(confirm())
  expect(api).not.toHaveBeenCalled()
  expect(screen.getByText('study.finishChapter')).toBeTruthy()
  expect(screen.getByText('study.noLongerToday').closest('li')?.textContent).toContain('Test A')
  expect(screen.getByText('study.newToday').closest('li')?.textContent).toContain('Test B')
  expect(screen.getByText('study.keepAcross').closest('li')?.textContent).toContain('第三章')
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(confirm().disabled).toBe(false)
  expect(screen.getAllByRole('checkbox').map(x => (x as HTMLInputElement).checked)).toEqual([
    true,
    true,
  ])
  show()
  input()
  fireEvent.click(screen.getByRole('button', { name: 'study.toDraft' }))
  expect(screen.getAllByRole('checkbox').map(x => (x as HTMLInputElement).checked)).toEqual([
    false,
    true,
  ])
  expect(api).not.toHaveBeenCalled()
  expect(data.tasks).toHaveLength(2)
  api.mockResolvedValueOnce(data)
  fireEvent.click(screen.getByRole('button', { name: 'study.confirmOrder' }))
  await waitFor(() => expect(props.onClose).toHaveBeenCalledOnce())
  expect(api).toHaveBeenCalledTimes(1)
  expect(api.mock.calls[0][2].body.order).toEqual([next.source])
})
