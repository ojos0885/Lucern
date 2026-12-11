import { act, renderHook, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { catalogTranslate, hydrateTopicSource, useTopicSourceLibrary } from '@/hooks/useTopicSourceLibrary'
import { ensureLanguage, initI18n } from '@/i18n/init'
import { apiFetch } from '@/lib/api'

vi.mock('@/lib/api', () => ({ apiUrl: (path: string) => path, apiFetch: vi.fn() }))
vi.mock('@/lib/notebook-api', () => ({
  listNotebookEntries: vi.fn(async () => ({ items: [
    { id: 41, question: 'Unreviewed free answer', is_correct: null },
    { id: 42, question: 'Wrong choice', is_correct: false },
  ], total: 2 })),
}))
const translate = (key: string) => key

it('distinguishes an ungraded answer from a wrong answer in the source picker', async () => {
  vi.mocked(apiFetch).mockImplementation(async () => new Response(JSON.stringify({ items: [], unavailable_workspaces: [] }), { status: 200 }))
  const { result } = renderHook(() => useTopicSourceLibrary(translate))
  await waitFor(() => expect(result.current.loading).toBe(false))
  await act(() => result.current.loadChildren({ key: 'category:3', kind: 'category', sourceId: '3', label: 'Saved questions', detail: '', available: true }))
  expect(result.current.childLists['category:3'].candidates.map(item => item.detail)).toEqual(['未判分', '答错过'])
})

it('pins file and notebook reads to their source and preserves an unavailable legacy book', async () => {
  window.history.replaceState({}, '', '/learning/books?dt_workspace=destination')
  const origin = { content_workspace_id: 'original', content_workspace_name: 'Original' }
  vi.mocked(apiFetch).mockImplementation(async url => {
    const path = new URL(String(url), 'http://localhost').pathname
    const data = path.endsWith('/files')
      ? { files: [{ name: 'lesson.pdf', type: 'file' }] }
      : path === '/api/notebooks/n1'
        ? { records: [{ title: 'Vectors', summary: 'Geometry' }] }
        : {
            items: path.endsWith('/knowledge')
              ? [{ id: 'workspace:original:kb:notes', name: 'notes', ...origin }]
              : path.endsWith('/notebooks')
                ? [{ id: 'n1', name: 'Vectors', ...origin }]
                : [],
            unavailable_workspaces: [],
          }
    return new Response(JSON.stringify(data), { status: 200 })
  })
  const { result } = renderHook(() => useTopicSourceLibrary(translate))
  await waitFor(() => expect(result.current.loading).toBe(false))
  const kb = result.current.library.knowledgeBases[0]
  await act(() => result.current.loadChildren(kb))
  expect(result.current.childLists[kb.key].error).toBe('')
  expect(result.current.childLists[kb.key].candidates[0]).toMatchObject({
    sourceId: 'lesson.pdf',
    content_workspace_id: 'original',
  })
  const notebook = await hydrateTopicSource(result.current.library.notebooks[0])
  expect(notebook).toMatchObject({ available: true, excerpt: 'Vectors\nGeometry\n', metadata: { content_workspace_id: 'original' } })
  const beforeBook = vi.mocked(apiFetch).mock.calls.length
  const book = await hydrateTopicSource({
    key: 'book:book1', kind: 'book', sourceId: 'book1', label: 'Vectors',
    detail: '', available: true, ...origin,
  })
  expect(book).toMatchObject({ available: false, source_id: 'book1', label: 'Vectors', excerpt: '',
    metadata: { content_workspace_id: 'original', unavailable_during_generation: true } })
  expect(vi.mocked(apiFetch)).toHaveBeenCalledTimes(beforeBook)
  const urls = vi
    .mocked(apiFetch)
    .mock.calls.map(call => new URL(String(call[0]), 'http://localhost'))
  expect(
    urls
      .filter(url => url.pathname.includes('source-library'))
      .every(url => url.searchParams.get('dt_workspace') === 'destination')
  ).toBe(true)
  expect(
    urls
      .filter(url => url.pathname.endsWith('/files') || url.pathname === '/api/notebooks/n1')
      .every(url => url.searchParams.get('dt_workspace') === 'original')
  ).toBe(true)
  expect(window.location.search).toBe('?dt_workspace=destination')
})

it('keeps fallback labels Chinese in Chinese and reads the catalog in English', async () => {
  const i18n = initI18n('en')
  await ensureLanguage('en')
  await ensureLanguage('zh')
  const t = i18n.getFixedT('en')
  const zh = catalogTranslate(t, true)
  const en = catalogTranslate(t, false)

  // Callers used to pass i18next's t, which read the Chinese text as the key and fell back to English.
  expect(zh('未命名题目', 'Untitled question')).toBe('未命名题目')
  expect(zh('未命名', 'Untitled')).toBe(i18n.getFixedT('zh')('Untitled'))
  expect(zh('{{count}} 条消息', '{{count}} messages', { count: 3 })).toBe('3 条消息')
  expect(en('未命名题目', 'Untitled question')).toBe('Untitled question')
  expect(en('{{name}} 中的文件', 'File in {{name}}', { name: 'notes' })).toContain('notes')
})
