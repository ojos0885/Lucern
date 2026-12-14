import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import ReadingRecall from '@/features/course-study/ReadingRecall'
import { NoteList } from '@/features/course-study/References'
import { updateProgress } from '@/features/course-study/progress'
import type { Material, Note } from '@/features/course-study/api'

vi.mock('@/features/course-study/progress', () => ({ updateProgress: vi.fn() }))
vi.mock('@/shared/ui/InlineMathText', () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}))
vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'en' } }),
}))

const course = { courseId: 'unit', workspaceId: 'test' }
const file: Material = {
  material_id: 'doc',
  title: 'Graph theory',
  role: 'lecture',
  revision: 1,
  status: 'ready',
  format: 'pdf',
  unit: 'page',
  unit_count: 20,
}
const source = {
  material_id: file.material_id,
  revision: 1,
  locator: 1,
  role: file.role,
  title: file.title,
  quote: 'A connected component is a maximal connected subgraph.',
  offset: 0,
}
const question = {
  before: 'A connected component is a ',
  after: ' connected subgraph.',
  citation: 0,
  options: ['maximal', 'maximum', 'minimal'],
}
const check = { card_id: 'card', version: 0, question, rating: null, attempts: 0 }
const note: Note = {
  note_id: 'one',
  question: 'What is a connected component?',
  text: 'My observation.',
  explanation: 'Personal explanation.',
  citations: [source],
  saved_at: 1,
  recall: check,
}
const latest = {
  ...check,
  version: 2,
  rating: 'remembered' as const,
  attempts: 1,
  recent: [{ selection: 'maximum', matches: false, saved_at: 10 }],
}
const props = {
  note,
  scope: course,
  navigate: vi.fn(),
  materials: [file],
  onJump: vi.fn(),
  apply: vi.fn(),
  refresh: vi.fn(),
}
const action = (name: string) =>
  fireEvent.click(screen.getByRole('button', { name: 'study.' + name }))
beforeEach(() => vi.resetAllMocks())

it('renders a closed card without its back and submits one scoped rating, never an exam answer', async () => {
  vi.mocked(updateProgress).mockResolvedValueOnce({
    version: 1,
    saved_at: 1,
    recall: { ...check, version: 1, rating: 'remembered' },
  })
  render(<ReadingRecall {...props} panel="card" />)
  expect(screen.getByText(note.question)).toBeTruthy()
  expect(screen.queryByText(note.text)).toBeNull()
  expect(screen.queryByText(source.quote)).toBeNull()
  action('flip')
  expect(screen.getByText(source.quote)).toBeTruthy()
  action('rate.remembered')
  await waitFor(() => expect(props.apply).toHaveBeenCalledOnce())
  expect(updateProgress).toHaveBeenCalledWith(course, {
    request_id: expect.any(String),
    base_version: 0,
    recall: { note_id: 'one', card_id: 'card', rating: 'remembered' },
  })
  expect(props.navigate).not.toHaveBeenCalled()
})

it('retains the selected answer across a dropped reply, replays the id and restores the checked citation', async () => {
  vi.mocked(updateProgress)
    .mockRejectedValueOnce(Error('offline'))
    .mockResolvedValueOnce({ version: 2, saved_at: 1, recall: latest })
  const { rerender } = render(<ReadingRecall {...props} panel="quiz" />)
  expect(screen.queryByText(source.quote)).toBeNull()
  const option = screen.getByRole('radio', { name: 'maximum' }) as HTMLInputElement
  fireEvent.click(option)
  action('checkQuote')
  await screen.findByRole('alert')
  expect(option.checked).toBe(true)
  expect(props.apply).not.toHaveBeenCalled()
  action('checkQuote')
  await waitFor(() => expect(props.navigate).toHaveBeenCalledWith('result'))
  expect(vi.mocked(updateProgress).mock.calls[0]).toEqual(vi.mocked(updateProgress).mock.calls[1])
  rerender(<ReadingRecall {...props} note={{ ...note, recall: latest }} panel="result" />)
  expect(screen.getByText('study.wordMismatch')).toBeTruthy()
  expect(screen.getByText('study.previousRating')).toBeTruthy()
  action('returnSource')
  expect(props.onJump).toHaveBeenCalledWith(source)
  expect(screen.getByText('study.wordMismatch')).toBeTruthy()
  rerender(
    <ReadingRecall {...props} note={{ ...note, recall: latest }} materials={[]} panel="result" />
  )
  expect(screen.queryByText('study.wordMismatch')).toBeNull()
  expect(screen.queryByText(source.quote)).toBeNull()
  expect(screen.getByRole('alert').textContent).toContain('study.noteHeld')
})

it('groups punctuation edits into a single card while keeping separate claims available', () => {
  const open = vi.fn()
  const entries = [
    { ...note, note_id: 'edit', text: 'My observation', recall: latest },
    note,
    {
      ...note,
      note_id: 'other',
      text: 'Not a fact',
      recall: { ...check, card_id: 'two', question: null },
    },
  ]
  render(<NoteList materials={[file]} notes={entries} onJump={vi.fn()} onReview={open} />)
  expect(screen.getAllByRole('button', { name: 'study.recallCard' })).toHaveLength(2)
  expect(screen.queryByRole('button', { name: 'study.tryQuote' })).toBeNull()
  action('reviewChoice')
  expect(open).toHaveBeenCalledWith(entries[0], 'result')
  expect(screen.getByText('study.sameReview')).toBeTruthy()
})

it('returns to the exact tested sentence below a heading using Unicode source offsets', () => {
  const prefix = '## 𠮷 Chapter title\n\n'
  const context = ' Maximal refers to inclusion.'
  const origin = {
    ...source,
    offset: 8,
    quote: prefix + source.quote + context + '\nAnother paragraph.',
  }
  render(
    <ReadingRecall
      {...props}
      note={{ ...note, citations: [origin], recall: latest }}
      panel="result"
    />
  )
  const passage = screen.getByText('maximal').closest('blockquote')!
  expect(passage.textContent).toBe(source.quote + context)
  expect(passage.querySelector('strong')?.textContent).toBe('maximal')
  action('returnSource')
  expect(props.onJump).toHaveBeenCalledWith({ ...source, offset: 8 + Array.from(prefix).length })
})

it('does not guess between repeated or conflicting passages', () => {
  const origin = { ...source, quote: source.quote + '\n' + source.quote }
  render(
    <ReadingRecall
      {...props}
      note={{ ...note, citations: [origin], recall: latest }}
      panel="result"
    />
  )
  action('returnSource')
  expect(props.onJump).toHaveBeenCalledWith(origin)
})
