import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import type { Material, StudyView } from '@/features/course-study/api'
import ReadingRoom from '@/features/course-study/ReadingRoom'
import type { Selection } from '@/features/course-study/api'
import type { Questions } from '@/features/course-study/useQuestions'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: { n: number }) => (vars?.n ? key + ' ' + vars.n : key),
    i18n: { language: 'en' },
  }),
}))
vi.mock('@/features/course-study/useProgress', () => ({ useReadingPoint: () => ({}) }))
vi.mock('@/features/course-study/SourceReader', () => ({
  default: ({
    onPage,
    onSelect,
    file,
    titleBar,
  }: {
    onPage: (n: number) => void
    onSelect: (s: Selection) => void
    file: Material
    titleBar: React.ReactNode
  }) => (
    <div>
      {titleBar}
      <button onClick={() => onPage(34)}>turn</button>
      <button
        onClick={() =>
          onSelect({
            material_id: file.material_id,
            revision: file.revision,
            locator: 34,
            quote: 'v6',
          })
        }
      >
        quote
      </button>
    </div>
  ),
}))
vi.mock('@/features/course-study/AskPane', () => ({
  default: ({ questions: q, onJump }: { questions: Questions; onJump: (s: Selection) => void }) => (
    <div>
      <p data-testid="scope">{JSON.stringify(q.sources)}</p>
      <input
        aria-label="ask"
        value={q.entry.text ?? ''}
        onChange={e => q.patch({ text: e.target.value })}
      />
      <button onClick={() => onJump({ material_id: 'B', revision: 1, locator: 5 })}>inspect</button>
    </div>
  ),
}))
const a = { material_id: 'A', revision: 1, locator: 33 }
function renderRoom() {
  const view: StudyView = {
    course_id: 'math',
    name: 'Graphs',
    strict: false,
    version: 2,
    outline: {},
    materials: ['A', 'B'].map((id): Material => ({
      material_id: id,
      revision: 1,
      role: 'lecture',
      status: 'ready',
      title: id,
      unit: 'page',
      unit_count: 50,
      format: 'pdf',
    })),
  }
  render(
    <ReadingRoom
      ref={null}
      compact={false}
      scope={{ courseId: 'math', workspaceId: 'work' }}
      view={view}
      lesson={{ id: 'L', title: 'Graphs', source: a }}
      active
      marginOpen
      openMargin={vi.fn()}
      closeMargin={vi.fn()}
      onRestore={vi.fn()}
      onNote={vi.fn()}
      onRefresh={vi.fn()}
    />
  )
}
const context = () => JSON.parse(screen.getByTestId('scope').textContent || '[]')
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const draft = () => screen.getByLabelText('ask') as HTMLInputElement

it('pins the exact discussion independently of the page being read and explicitly resumes following', () => {
  renderRoom()
  fireEvent.change(draft(), { target: { value: 'Where is v5?' } })
  click('study.pinDiscussion')
  click('turn')
  expect(context()).toEqual([a])
  expect(draft().value).toBe('Where is v5?')
  click('inspect')
  click('study.return')
  expect(context()).toEqual([a])
  click('study.follow')
  expect(context()).toEqual([{ ...a, locator: 34 }])
  expect(draft().value).toBe('')
})
it('keeps the pin across file navigation, then lets a new explicit passage take over', () => {
  renderRoom()
  click('study.pinDiscussion')
  fireEvent.change(screen.getByLabelText('study.switchSource'), { target: { value: 'B' } })
  expect(context()).toEqual([a])
  click('quote')
  expect(context()).toEqual([{ material_id: 'B', revision: 1, locator: 34, quote: 'v6' }])
  expect(screen.getByRole('button', { name: 'study.pinDiscussion' })).toBeTruthy()
})
it('temporarily holds the starting point while inspecting a citation and releases it on return', () => {
  renderRoom()
  click('inspect')
  expect(context()).toEqual([a])
  click('study.return')
  click('turn')
  expect(context()).toEqual([{ ...a, locator: 34 }])
})
