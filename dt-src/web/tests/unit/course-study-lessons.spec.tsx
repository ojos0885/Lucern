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
import LessonStart from '@/features/course-study/LessonStart'
import LessonBar from '@/features/course-study/LessonBar'
import { confirmOutline, previewOutline } from '@/features/course-study/api'

vi.mock('@/shared/ui/InlineMathText', () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}))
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

it('requires a real position when linking a goal, and keeps a whole-file reference distinct', async () => {
  const goal = { id: 'undecided', title: 'Test my understanding' }
  const whole = { ...lesson, source: { material_id: file.material_id, revision: file.revision } }
  const entry = { ...view, outline: { ...view.outline, lessons: [goal, whole] } }
  render(
    <CourseOutline
      scope={scope}
      view={entry}
      onClose={vi.fn()}
      onSaved={vi.fn()}
      onOpen={vi.fn()}
    />
  )
  fireEvent.click(screen.getByRole('button', { name: 'study.editOutline' }))
  const details = screen.getByText('study.connectPage').closest('details')!
  fireEvent.click(details.querySelector('summary')!)
  fireEvent.change(screen.getByLabelText('study.linkLesson 1'), {
    target: { value: file.material_id },
  })
  const page = screen.getByLabelText('study.lessonPage 1') as HTMLInputElement
  const save = screen.getByRole('button', { name: 'study.confirmOutline' }) as HTMLButtonElement
  expect(page.value).toBe('')
  expect(save.disabled).toBe(true)
  expect((screen.getByLabelText('study.lessonPage 2') as HTMLInputElement).value).toBe('')
  fireEvent.change(page, { target: { value: '2' } })
  expect(save.disabled).toBe(false)
  fireEvent.change(page, { target: { value: '' } })
  expect(save.disabled).toBe(true)
  fireEvent.change(screen.getByLabelText('study.linkLesson 1'), { target: { value: '' } })
  expect(save.disabled).toBe(false)
})

it('keeps a confirmed outline visible before there is a source and passes the chosen lesson into file selection', () => {
  const items = [
    { id: 'intent', title: 'Learn to spot aliasing' },
    { id: 'second', title: 'Check an example' },
  ]
  const choose = vi.fn(),
    open = vi.fn()
  const props = { lessons: items, onChoose: choose, onMaterials: open }
  const { rerender } = render(<LessonStart {...props} />)
  expect((screen.getByRole('radio', { name: /Learn to spot/ }) as HTMLInputElement).checked).toBe(
    true
  )
  fireEvent.click(screen.getByRole('radio', { name: /Check an example/ }))
  expect(choose).toHaveBeenCalledWith(items[1])
  expect(open).not.toHaveBeenCalled()
  rerender(<LessonStart {...props} current={items[1]} />)
  fireEvent.click(screen.getByRole('button', { name: 'study.chooseMaterials' }))
  expect(choose).toHaveBeenLastCalledWith(items[1])
  expect(open).toHaveBeenCalledOnce()
})

it("opens a whole document without treating its first page as the lesson's anchor", () => {
  const link = vi.fn(),
    whole = { ...lesson, source: { material_id: 'doc', revision: 2 } }
  render(
    <LessonBar
      lesson={whole}
      lessons={[whole]}
      here={at(9)}
      onOpen={vi.fn()}
      onReturn={vi.fn()}
      onLink={link}
    />
  )
  expect(screen.getByText('study.wholeLesson')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'study.backLesson' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'study.bindCurrent' }))
  expect(link).toHaveBeenCalledWith({ ...whole, source: at(9) })
})
