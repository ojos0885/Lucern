import { act, renderHook, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { useReadingWorkspace } from '@/components/reading/workspace/useReadingWorkspace'
import { getReadingWorkspace, listReadingConversations } from '@/lib/reading-workspace-api'
const chat = vi.hoisted(() => ({ state: { sessionId: null as string | null }, loadSession: vi.fn(), configureSession: vi.fn(), newSession: vi.fn() }))
const reading = vi.hoisted(() => ({ material: null, annotations: [], openMaterial: vi.fn(), closeMaterial: vi.fn(), reportViewport: vi.fn() }))
const translate = vi.hoisted(() => (key: string) => key)
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: translate }) }))
vi.mock('@/features/chat/ChatStateAdapter', () => ({ useChatStateAdapter: () => chat }))
vi.mock('@/context/ReadingContext', () => ({ useReading: () => reading }))
vi.mock('@/lib/reading-workspace-api', () => ({ getReadingWorkspace: vi.fn(), listReadingConversations: vi.fn(), activateReadingMaterial: vi.fn(), generateMasteryPathFromReading: vi.fn(), organizeReadingNotes: vi.fn(), removeReadingWorkspaceMaterial: vi.fn(), updateReadingWorkspace: vi.fn() }))
const value = (id: string): Awaited<ReturnType<typeof getReadingWorkspace>> => ({ workspace: {
  workspace_id: id, tabs: [], active_material_id: '', title: id, description: '', created_at: 1, updated_at: 1,
}, sessions: [] })
beforeEach(() => {
  chat.state.sessionId = null; chat.loadSession.mockReset().mockResolvedValue([])
  vi.mocked(getReadingWorkspace).mockReset().mockImplementation(async id => value(id))
  vi.mocked(listReadingConversations).mockReset().mockResolvedValue([])
  window.history.replaceState({}, '', '/learning/reading/a/sessions/lesson-a')
})
it('ignores stale workspace hydration after switching learning tasks', async () => {
  let finish!: (v: ReturnType<typeof value>) => void
  vi.mocked(getReadingWorkspace).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  const view = renderHook(({ id }) => useReadingWorkspace(id, `lesson-${id}`), { initialProps: { id: 'a' } })
  view.rerender({ id: 'b' })
  await waitFor(() => expect(view.result.current.workspace?.workspace_id).toBe('b'))
  await act(async () => { finish(value('a')) })
  expect(view.result.current.workspace?.workspace_id).toBe('b')
  expect(chat.loadSession.mock.calls.every(call => call[0] === 'lesson-b')).toBe(true)
})
it('cancels the old session load and never configures it after navigation', async () => {
  let finish!: (v: unknown[]) => void
  chat.loadSession.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  const view = renderHook(({ session }) => useReadingWorkspace('a', session), { initialProps: { session: 'one' } })
  await waitFor(() => expect(chat.loadSession).toHaveBeenCalledTimes(1))
  const signal = chat.loadSession.mock.calls[0][1].signal as AbortSignal
  view.rerender({ session: 'two' })
  await waitFor(() => expect(chat.configureSession).toHaveBeenCalledWith(expect.anything(), 'two'))
  expect(signal.aborted).toBe(true)
  await act(async () => { finish([]) })
  expect(chat.configureSession.mock.calls.some(call => call[1] === 'one')).toBe(false)
})
it('can retry the same task after a failed session load', async () => {
  chat.loadSession.mockRejectedValueOnce(new Error('offline'))
  const view = renderHook(() => useReadingWorkspace('a', 'same-task'))
  await waitFor(() => expect(view.result.current.error).toBe('offline'))
  await act(async () => { await view.result.current.refresh() })
  await waitFor(() => expect(chat.loadSession).toHaveBeenCalledTimes(2))
  expect(chat.configureSession).toHaveBeenCalledWith(expect.anything(), 'same-task')
  expect(chat.newSession).not.toHaveBeenCalled()
})
it('does not replace the new collection URL with an unrelated previous session', async () => {
  chat.state.sessionId = 'previous-task'
  window.history.replaceState({}, '', '/learning/reading/a')
  const view = renderHook(() => useReadingWorkspace('a', null))
  expect(window.location.pathname).toBe('/learning/reading/a')
  view.unmount()
  await act(async () => {})
})
it('a chapter resume selects its saved material even when the collection last opened another book', async () => {
  const data = value('a');
  const material = (id: string) => ({material_id: id, title: id, status: 'ready' as const});
  data.workspace.tabs = [
    {material: material('other'), tab_order: 0}, {material: material('probability'), tab_order: 1},
  ] as typeof data.workspace.tabs;
  data.workspace.active_material_id = 'other';
  vi.mocked(getReadingWorkspace).mockResolvedValue(data);
  const view = renderHook(() => useReadingWorkspace('a', 'session_one', '', 'probability'));
  await waitFor(() => expect(view.result.current.activeTab?.material.material_id).toBe('probability'));
  expect(reading.openMaterial).toHaveBeenLastCalledWith('probability');
  vi.mocked(getReadingWorkspace).mockResolvedValue({...data, workspace: {...data.workspace, active_material_id: 'other'}});
  await act(async () => {await view.result.current.refresh()});
  expect(view.result.current.activeTab?.material.material_id).toBe('probability');
});
it('a removed chapter material raises a restore error instead of silently opening a different book', async () => {
  const view = renderHook(() => useReadingWorkspace('a', 'session_one', '', 'missing'));
  await waitFor(() => expect(view.result.current.error).toBe('The saved chapter material is no longer in this collection.'));
  expect(view.result.current.workspace).toBeNull();
});
