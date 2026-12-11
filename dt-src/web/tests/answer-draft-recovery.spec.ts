import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AnswerDraftController } from '@/lib/answer-draft-controller'
import { readAnswerDraft, saveAnswerDraft, type AnswerDraft } from '@/lib/answer-drafts'
vi.mock('@/lib/answer-drafts', () => ({ readAnswerDraft: vi.fn(), saveAnswerDraft: vi.fn() }))
const read = vi.mocked(readAnswerDraft), save = vi.mocked(saveAnswerDraft)
const row = (typed: string, updated_at = 1, status = ''): AnswerDraft => ({ scope: 'quiz', key: 'q:one', payload: { typed }, updated_at, status })
const controller = (workspace = 'book-a', owner: string | null = 'user:a') => new AnswerDraftController('quiz', 'q:one', workspace, owner)
const deferred = <T,>() => { let resolve!: (v: T) => void; const promise = new Promise<T>(r => { resolve = r }); return { promise, resolve } }
beforeEach(() => {
  localStorage.clear(); vi.useFakeTimers(); read.mockReset(); save.mockReset()
  read.mockResolvedValue(null)
  save.mockImplementation(async (scope, key, payload, status) => ({ scope, key, payload, status: status ?? '', updated_at: 2 }))
})
afterEach(() => { vi.useRealTimers() })
it('a slow read never deletes an existing draft or overwrites new typing', async () => {
  const response = deferred<AnswerDraft | null>(); read.mockReturnValue(response.promise)
  const c = controller(), loading = c.start()
  await vi.advanceTimersByTimeAsync(1000)
  expect(save).not.toHaveBeenCalled()
  c.update({ typed: 'new derivation' })
  response.resolve(row('old derivation')); await loading
  expect(c.getSnapshot()).toMatchObject({ phase: 'conflict', payload: { typed: 'new derivation' }, localSaved: true })
  expect(save).not.toHaveBeenCalled()
  await c.keepLocal()
  expect(save).toHaveBeenCalledWith('quiz', 'q:one', { typed: 'new derivation' }, '', 'book-a', 1)
  expect(c.getSnapshot().phase).toBe('saved')
})
it('failed hydration is distinct from an empty draft and leaves the server untouched', async () => {
  read.mockRejectedValueOnce(new Error('401'))
  const c = controller(); await c.start(); c.update({ typed: 'local work' })
  await vi.advanceTimersByTimeAsync(700)
  expect(save).not.toHaveBeenCalled()
  read.mockResolvedValue(null); await c.retry()
  expect(c.getSnapshot().phase).toBe('saved')
})
it('a failed PUT retains the latest draft across remount and retries without new typing', async () => {
  const c = controller(); await c.start(); c.update({ typed: 'unfinished proof' })
  save.mockRejectedValueOnce(new Error('500')); await c.flush()
  expect(c.getSnapshot()).toMatchObject({ phase: 'error', localSaved: true, savedAt: 0 })
  const restored = controller(); await restored.start()
  expect(restored.getSnapshot()).toMatchObject({ phase: 'saved', payload: { typed: 'unfinished proof' }, restored: true })
  expect(save).toHaveBeenCalledTimes(2)
})
it('serializes pending saves and only confirms the newest payload', async () => {
  const response = deferred<AnswerDraft>(); save.mockReturnValueOnce(response.promise)
  const c = controller(); await c.start(); c.update({ typed: 'first' }); const writing = c.flush()
  c.update({ typed: 'second' }); await vi.advanceTimersByTimeAsync(700)
  expect(save).toHaveBeenCalledTimes(1)
  response.resolve(row('first', 10)); await writing
  expect(save).toHaveBeenNthCalledWith(2, 'quiz', 'q:one', { typed: 'second' }, '', 'book-a', 10)
  expect(c.getSnapshot()).toMatchObject({ phase: 'saved', payload: { typed: 'second' } })
})
it('reconciles a lost response without writing or charging again', async () => {
  const c = controller(); await c.start(); c.update({ typed: 'proof' })
  save.mockRejectedValueOnce(new DOMException('timeout', 'TimeoutError')); await c.flush()
  read.mockResolvedValue(row('proof', 7)); await c.retry()
  expect(save).toHaveBeenCalledTimes(1)
  expect(c.getSnapshot()).toMatchObject({ phase: 'saved', savedAt: 7 })
})
it('restores queued newer text after a lost acknowledgement of the previous snapshot', async () => {
  const response = deferred<AnswerDraft>(); save.mockReturnValueOnce(response.promise)
  const c = controller(); await c.start(); c.update({ typed: 'first' }); const writing = c.flush()
  c.update({ typed: 'newest' }); response.resolve(row('wrong receipt', 6)); await writing
  read.mockResolvedValue(row('first', 7))
  const restored = controller(); await restored.start()
  expect(save).toHaveBeenLastCalledWith('quiz', 'q:one', { typed: 'newest' }, '', 'book-a', 7)
})
it('keeps workspace and account recovery separate, including late responses', async () => {
  const c = controller(); await c.start(); c.update({ typed: 'private answer' })
  window.history.replaceState({}, '', '/?dt_workspace=book-b')
  const other = controller('book-b'); await other.start()
  const otherUser = controller('book-a', 'user:b'); await otherUser.start()
  expect(other.getSnapshot().payload).toBeNull(); expect(otherUser.getSnapshot().payload).toBeNull()
  await c.flush(); expect(save.mock.calls[0][4]).toBe('book-a')
})
it('an acknowledged answer leaves a revision marker after the last pending write', async () => {
  const response = deferred<AnswerDraft>(); save.mockReturnValueOnce(response.promise)
  const c = controller(); await c.start(); c.update({ typed: 'proof' }); const writing = c.flush()
  c.complete(); response.resolve(row('proof', 5)); await writing
  expect(save).toHaveBeenLastCalledWith('quiz', 'q:one', {}, 'submitted', 'book-a', 5)
  read.mockResolvedValue({ ...row('', 6, 'submitted'), payload: {} })
  const reopened = controller(); await reopened.start(); expect(reopened.getSnapshot().payload).toBeNull()
})
it('flushes on leaving a card before debounce and never claims failed local storage is durable', async () => {
  const c = controller('book-a', null); await c.start(); c.update({ typed: 'proof' })
  save.mockRejectedValueOnce(new Error('offline')); c.stop(); await c.flush()
  expect(c.getSnapshot()).toMatchObject({ phase: 'error', localSaved: false })
})
it('never writes an old account draft with the next account credentials', async () => {
  const response = deferred<AnswerDraft | null>(); read.mockReturnValue(response.promise)
  let owned = true
  const c = new AnswerDraftController('quiz', 'q:one', 'book-a', 'user:a', () => owned)
  const loading = c.start(); c.update({ typed: 'private proof' }); owned = false
  response.resolve(null); await loading; c.stop(); await c.retry()
  expect(save).not.toHaveBeenCalled()
  expect(read).toHaveBeenCalledTimes(1)
})
