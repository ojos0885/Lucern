import { afterEach, expect, it, vi } from 'vitest'
import { readAnswerDraft, saveAnswerDraft } from '@/lib/answer-drafts'
import { setRuntimeAuthEnabled } from '@/shared/api/client'
afterEach(() => { vi.unstubAllGlobals(); setRuntimeAuthEnabled(false) })
it.each([401, 500])('surfaces HTTP %i instead of reporting an empty/saved draft', async (status) => {
  setRuntimeAuthEnabled(true)
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status })))
  await expect(readAnswerDraft('practice', 'entry:1', undefined, 'original')).rejects.toThrow()
  await expect(saveAnswerDraft('practice', 'entry:1', { answer: 'proof' }, '', 'original', 0)).rejects.toThrow()
})
it('sends a captured task scope and the revision on the wire', async () => {
  window.history.replaceState({}, '', '/?dt_workspace=different')
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ scope: 'practice', key: 'entry:1', payload: { answer: 'proof' }, status: '', updated_at: 2 })))
  vi.stubGlobal('fetch', fetcher)
  await saveAnswerDraft('practice', 'entry:1', { answer: 'proof' }, '', 'original', 1)
  expect(String(fetcher.mock.calls[0][0])).toContain('dt_workspace=original')
  expect(JSON.parse(fetcher.mock.calls[0][1].body)).toMatchObject({ expected_updated_at: 1 })
})
it('rejects malformed acknowledgement and interrupted network reads', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(new Response('{}')).mockRejectedValueOnce(new DOMException('timeout', 'TimeoutError')))
  await expect(saveAnswerDraft('quiz', 'q:1', { typed: 'proof' })).rejects.toThrow('Invalid draft receipt')
  await expect(readAnswerDraft('quiz', 'q:1')).rejects.toThrow()
})
