import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { initI18n } from '@/i18n/init'
import CoursesShelf from '@/components/courses/CoursesShelf'
import CourseResources from '@/components/courses/CourseResources'
import ShelfProgress from '@/features/course-study/ShelfProgress'
import StudyResume from '@/features/course-study/StudyResume'
import type { StudyCourse } from '@/lib/courses-api'

initI18n('en')

const fixture = vi.hoisted(() => ({
  list: vi.fn(),
  update: vi.fn(),
  candidates: vi.fn(),
  request: vi.fn(),
  pointer: vi.fn(),
  owner: vi.fn(),
}))
vi.mock('@/lib/courses-api', () => ({
  listCourses: fixture.list,
  updateCourse: fixture.update,
  listCourseResourceCandidates: fixture.candidates,
  createCourse: vi.fn(),
}))
vi.mock('@/lib/session-api', () => ({ listAllSessions: async () => [] }))
vi.mock('@/shared/api/typed-client', () => ({ apiRequest: fixture.request }))
vi.mock('@/features/course-study/pointer', () => ({
  recentCourse: fixture.pointer,
  forgetCourse: vi.fn(),
}))
vi.mock('@/lib/recovery-principal', () => ({ recoveryPrincipal: fixture.owner }))
vi.mock('@/hooks/useRecoveryPrincipal', () => ({ useRecoveryPrincipal: fixture.owner }))
vi.mock('@/hooks/useSubjectFocusScope', () => ({
  useSubjectFocusScope: () => ({ subjectId: 'all' }),
}))
vi.mock('next/navigation', async original => ({
  ...(await original<typeof import('next/navigation')>()),
  useSearchParams: () => new URLSearchParams('dt_workspace=seminar'),
}))
const course = (id: string): StudyCourse => ({
  id,
  name: id,
  resources: [],
  agent_notes: '',
  archived_at: 0,
  created_at: 1,
  updated_at: 1,
  instructions: '',
  color: '',
  description: '',
  default_capability: '',
  default_persona: '',
  status: 'active',
  syllabus: [{ title: 'Graphs', id: 'section', covered: true, topics: [], position: 1 }],
})
const source = {
  title: 'Shared textbook',
  material_id: 'graph',
  revision: 2,
  unit: 'page',
  unit_count: 123,
  status: 'ready',
  role: 'textbook',
}
const progress = {
  reading: { material_id: 'graph', revision: 2, locator: 33 },
  read_at: 12,
  tasks: [],
  history: [],
  plan: {},
  counts: { independent: 15, originals_submitted: 3, originals_verified: 2 },
}
const overview = {
  course_id: 'Graphs',
  name: 'Graphs',
  strict: false,
  archived: false,
  materials: [source],
}
const button = (name: string) => screen.getByRole('button', { name })

beforeEach(() => {
  vi.resetAllMocks()
  fixture.owner.mockReturnValue('owner')
  fixture.pointer.mockReturnValue(null)
  fixture.list.mockResolvedValue([course('Graphs'), course('Matrices')])
  fixture.update.mockImplementation(async (id, status) => ({ ...course(id), ...status }))
})

it('reads just the expanded course and separates syllabus, originals and repeated attempts', async () => {
  fixture.request.mockResolvedValueOnce(overview).mockResolvedValueOnce(progress)
  render(<CoursesShelf />)
  await screen.findByRole('link', { name: 'Graphs' })
  expect(fixture.request).not.toHaveBeenCalled()
  expect(screen.queryByText('Nothing attached yet')).toBeNull()
  expect(screen.getAllByText('Lessons covered · 1 of 1')).toHaveLength(2)
  fireEvent.click(button('Sources and progress for Graphs'))
  await screen.findByText('Shared textbook')
  expect(fixture.request).toHaveBeenCalledTimes(2)
  expect(fixture.request.mock.calls[0][2]).toMatchObject({
    workspaceId: 'seminar',
    path: { course_id: 'Graphs' },
    query: { overview: true },
  })
  expect(fixture.request.mock.calls[1][2].query).toEqual({ offset: 0, limit: 1 })
  expect(screen.getByText('Original questions answered unaided · 3')).toBeTruthy()
  expect(screen.getByText('Verified originals · 2')).toBeTruthy()
  expect(screen.getByRole('link', { name: /33/ }).getAttribute('href')).toContain(
    'dt_workspace=seminar'
  )
})

it('archives by status only, keeps focus on undo, and restores the originating control', async () => {
  fixture.request.mockResolvedValueOnce(overview).mockResolvedValueOnce(progress)
  render(<CoursesShelf />)
  const initial = await screen.findByRole('button', { name: 'Archive course · Graphs' })
  initial.focus()
  fireEvent.click(initial)
  await waitFor(() => expect(document.activeElement).toBe(button('Undo')))
  expect(fixture.update).toHaveBeenCalledWith('Graphs', { status: 'archived' })
  expect(screen.getByRole('link', { name: 'Matrices' })).toBeTruthy()
  fireEvent.click(button('Undo'))
  await waitFor(() => expect(document.activeElement).toBe(button('Archive course · Graphs')))
  expect(fixture.update.mock.calls[1]).toEqual(['Graphs', { status: 'active' }])
  expect(fixture.update).toHaveBeenCalledTimes(2)
  await screen.findByText('Shared textbook')
})

it('does not remove a row or announce success when archiving fails', async () => {
  fixture.update.mockRejectedValue(Error('offline'))
  render(<CoursesShelf />)
  fireEvent.click(await screen.findByRole('button', { name: 'Archive course · Matrices' }))
  await screen.findByRole('alert')
  expect(screen.queryByRole('button', { name: 'Undo' })).toBeNull()
  expect(button('Archive course · Matrices')).toBeTruthy()
})

it('avoids a second progress query while independent, and ignores a late result after changing course', async () => {
  let reply!: (data: unknown) => void
  fixture.request
    .mockReturnValueOnce(
      new Promise(resolve => {
        reply = resolve
      })
    )
    .mockResolvedValueOnce({
      ...overview,
      course_id: 'Matrices',
      materials: [],
      active_attempt_id: 'independent',
    })
  const { rerender } = render(<ShelfProgress courseId="Graphs" />)
  await waitFor(() => expect(fixture.request).toHaveBeenCalledOnce())
  rerender(<ShelfProgress courseId="Matrices" />)
  await screen.findByRole('link')
  await act(async () => reply(overview))
  expect(fixture.request).toHaveBeenCalledTimes(2)
  expect(fixture.request.mock.calls[0][2].signal.aborted).toBe(true)
  expect(screen.queryByText('Shared textbook')).toBeNull()
  expect(screen.queryByText(/Available sources/)).toBeNull()
})

it('does not suggest an archived course on the home page', async () => {
  fixture.pointer.mockReturnValue('Graphs')
  fixture.request
    .mockResolvedValueOnce({ ...overview, archived: true })
    .mockResolvedValueOnce(progress)
  render(<StudyResume fallback={<span>Other work</span>} />)
  await waitFor(() => expect(fixture.request).toHaveBeenCalled())
  expect(fixture.request).toHaveBeenCalledOnce()
  expect(screen.getByText('Other work')).toBeTruthy()
  expect(screen.queryByRole('link')).toBeNull()
})

it('offers an explicit retry instead of an empty catalogue when chat links cannot load', async () => {
  fixture.candidates.mockRejectedValueOnce(Error('no connection')).mockResolvedValueOnce({})
  render(<CourseResources courseId="Graphs" resources={[]} onAttach={vi.fn()} onDetach={vi.fn()} />)
  fireEvent.click(button('Add'))
  expect((await screen.findByRole('alert')).textContent).toMatch(/Could not load sources/)
  expect(screen.queryByText(/Nothing made yet/)).toBeNull()
  fireEvent.click(button('Retry'))
  await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  expect(fixture.candidates).toHaveBeenCalledTimes(2)
})

it('keeps a direct link to the saved page even with a later exam review', async () => {
  fixture.request
    .mockResolvedValueOnce(overview)
    .mockResolvedValueOnce({
      ...progress,
      plan: { confirmed_at: 2300 },
      tasks: [{ today: true, reason: 'start' }],
    })
  render(<ShelfProgress courseId="Graphs" />)
  const links = await screen.findAllByRole('link')
  expect(links).toHaveLength(2)
  expect(links[0].textContent).toContain('33')
  expect(links[0].getAttribute('href')).not.toContain('mode=exam')
  expect(links[1].getAttribute('href')).toContain('mode=exam')
})
