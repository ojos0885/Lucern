import { requestJson } from '@/shared/api/client'
import { scopedUrl } from '@/lib/workspace-scope'

/**
 * T14: a half-written derivation must survive leaving the card.
 *
 * These helpers talk to `/api/question-notebook/practice/drafts`, whose rows
 * live in the same SQLite database as the review state (so they survive a page
 * reload, a different window and an application restart, not just a re-render).
 * The payload shape belongs to the caller: practice stores `{answer}`, the quiz
 * card stores `{typed}`.
 */
export type DraftScope = 'practice' | 'quiz'

export interface AnswerDraft {
  scope: string
  key: string
  payload: Record<string, unknown>
  status: string
  updated_at: number
}

const ROOT = '/api/question-notebook/practice/drafts'

export async function readAnswerDraft(
  scope: DraftScope,
  key: string,
  signal?: AbortSignal,
  workspaceId?: string,
): Promise<AnswerDraft | null> {
  const body = await requestJson<{ item: AnswerDraft | null }>(
    scopedUrl(`${ROOT}/${scope}?key=${encodeURIComponent(key)}`, workspaceId),
    { cache: 'no-store', signal: signal ?? AbortSignal.timeout(15_000), skipAuthRedirect: true },
  )
  if (!Object.hasOwn(body, 'item')) throw new Error('Invalid draft receipt')
  return body.item
}

export async function saveAnswerDraft(
  scope: DraftScope,
  key: string,
  payload: Record<string, unknown>,
  status = '',
  workspaceId?: string,
  expectedUpdatedAt?: number,
): Promise<AnswerDraft> {
  const saved = await requestJson<AnswerDraft>(scopedUrl(ROOT, workspaceId), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scope, key, payload, status, expected_updated_at: expectedUpdatedAt }),
      signal: AbortSignal.timeout(15_000),
      skipAuthRedirect: true,
  })
  if (saved.scope !== scope || saved.key !== key || !Number.isFinite(saved.updated_at) || saved.updated_at <= 0)
    throw new Error('Invalid draft receipt')
  return saved
}

export async function deleteAnswerDraft(scope: DraftScope, key: string, workspaceId?: string): Promise<void> {
  await requestJson(scopedUrl(`${ROOT}/${scope}?key=${encodeURIComponent(key)}`, workspaceId), {
    method: 'DELETE', signal: AbortSignal.timeout(15_000), skipAuthRedirect: true,
  })
}

/** Stable identity of one quiz card: a turn plus the positional question key. */
export function quizDraftKey(
  sessionId: string | null | undefined,
  turnId: string | null | undefined,
  questionKey: string
): string | null {
  if (!sessionId || !turnId || !questionKey) return null
  // The server restricts keys to a URL-safe alphabet; turn/quiz ids already are.
  return `q:${sessionId}:${turnId}:${questionKey}`.slice(0, 200)
}

export function practiceDraftKey(entryId: number): string {
  return `entry:${entryId}`
}
