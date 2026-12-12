import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import {
  addLessons,
  shortLecture,
  spanFor,
  validLesson,
  validSpan,
} from '@/features/course-study/lessonPlan'
import type { Lesson, Material, StudyView } from '@/features/course-study/api'
import CourseOutline from '@/features/course-study/CourseOutline'
import { confirmOutline, previewOutline } from '@/features/course-study/api'

vi.mock('@/features/course-study/api', () => ({ confirmOutline: vi.fn(), previewOutline: vi.fn() }))
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, args?: { n: number }) => (args?.n ? key + ' ' + args.n : key),
    i18n: { language: 'zh' },
  }),
}))
vi.mock('@/features/course-study/StudyDialog', () => ({
  default: ({ children, footer }: { children: React.ReactNode; footer: React.ReactNode }) => (
    <div>
      {children}
      {footer}
    </div>
  ),
}))
const file: Material = {
  role: 'lecture',
  title: 'Lecture',
  material_id: 'doc',
  revision: 2,
  unit: 'page',
  format: 'pdf',
  unit_count: 10,
  status: 'ready',
}
const at = (n: number) => ({ material_id: 'doc', revision: 2, locator: n })
const lesson = { title: 'Lesson nine', source: at(9), id: 'abc', covered: true } satisfies Lesson
const scope = { courseId: 'c', workspaceId: 'house' }
const view: StudyView = {
  materials: [file],
  course_id: 'c',
  name: 'Math',
  strict: false,
  version: 1,
  outline: { version: 1, syllabus_version: 's', lessons: [lesson] },
}

it('previews short slides by default and checks long ranges against both the file and remaining lesson capacity', () => {
  expect(shortLecture(file)).toBe(true)
  expect(spanFor(file, 20)).toEqual({ first: '1', last: '10' })
  expect(shortLecture({ ...file, role: 'textbook' })).toBe(false)
  expect(shortLecture({ ...file, unit_count: 150 })).toBe(false)
  expect(validSpan(file, { first: '9', last: '10' }, 2)).toBe(true)
  for (const [first, last] of [
    ['9', '8'],
    ['', '3'],
    ['7', '11'],
    ['1.5', '3'],
    ['8', '10'],
  ])
    expect(validSpan(file, { first, last }, 2)).toBe(false)
})
it('keeps reviewed titles by source revision and position, preserving independent passages and not guessing pages', () => {
  const next = { ...lesson, id: 'new', source: at(10) }
  const section = { ...lesson, id: 'passage', source: { ...at(9), quote: 'short' } }
  expect(
    addLessons([lesson], [{ ...lesson, id: 'dup', title: 'New' }, next, next, section])
  ).toEqual([next, section])
  expect(validLesson(lesson, [file])).toBe(true)
  expect(validLesson({ ...lesson, source: at(11) }, [file])).toBe(false)
  expect(validLesson({ ...lesson, source: at(0) }, [file])).toBe(false)
  expect(validLesson(lesson, [{ ...file, revision: 3 }])).toBe(false)
  expect(validLesson({ ...lesson, source: null }, [])).toBe(true)
})
it('merges new pages only on explicit confirmation and does not write a cancelled plan', async () => {
  const next = { ...lesson, id: 'next', title: 'Lesson ten', source: at(10), covered: false }
  const reply = { ...view.outline, lessons: [lesson, next] }
  vi.mocked(previewOutline).mockResolvedValue(reply)
  vi.mocked(confirmOutline).mockResolvedValue(reply)
  const onSaved = vi.fn()
  render(
    <CourseOutline scope={scope} view={view} onClose={vi.fn()} onSaved={onSaved} onOpen={vi.fn()} />
  )
  const click = (key: string) =>
    fireEvent.click(screen.getByRole('button', { name: 'study.' + key }))
  fireEvent.click(screen.getByRole('checkbox', { name: 'Lecture' }))
  fireEvent.change(screen.getByRole('spinbutton', { name: 'study.rangeStart' }), {
    target: { value: '9' },
  })
  click('propose')
  await screen.findByText('study.draftCount 2')
  expect(previewOutline).toHaveBeenCalledWith(
    scope,
    {
      goal: '',
      language: 'zh',
      sources: [{ material_id: 'doc', revision: 2 }],
      page_range: { first: 9, last: 10 },
    },
    expect.any(AbortSignal)
  )
  click('cancelDraft')
  expect(confirmOutline).not.toHaveBeenCalled()
  click('propose')
  await screen.findByText('study.draftCount 2')
  fireEvent.change(screen.getByRole('textbox', { name: 'study.lessonName 2' }), {
    target: { value: 'Edited title' },
  })
  click('confirmOutline')
  await waitFor(() => expect(onSaved).toHaveBeenCalledOnce())
  expect(vi.mocked(confirmOutline).mock.calls[0][1].lessons).toEqual([
    lesson,
    { ...next, title: 'Edited title' },
  ])
})
