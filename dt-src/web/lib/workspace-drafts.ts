import { activeWorkspaceId } from './workspace-scope'
import { fetchAuthStatus } from './auth'
import { browserStorage } from '@/shared/storage'

export type WorkspaceDraft = {
  text: string
  attachments: { filename: string; base64?: string; mimeType?: string }[]
}
const OWNER_CACHE_KEY = 'dt:draft-owner'

/**
 * Draft keys stay stable when identity is momentarily unavailable.
 *
 * The store exists so a half-written message survives a failure — and the most
 * likely failure is the session expiring while the learner is typing. Throwing
 * here (the old behaviour) silently disabled both saving and reading at exactly
 * that moment, so the draft died with the login. The last owner seen for this
 * browser is cached instead: still per-user, but never unreachable.
 */

export type WorkspaceDraftLocation = {
  workspaceId: string
  pathname: string
}

/**
 * Snapshot the scope a composer is writing into. Callers capture this at
 * typing time: by the time a deferred save or an unmount cleanup runs, the
 * URL may already point at the destination page, and the draft would land
 * under the wrong key.
 */
export function currentWorkspaceDraftLocation(): WorkspaceDraftLocation {
  return {
    workspaceId: activeWorkspaceId(),
    pathname: window.location.pathname,
  }
}

async function key(workspaceId = activeWorkspaceId(), pathname = window.location.pathname): Promise<string> {
  const location = `${workspaceId}:${pathname}`
  let owner = ''
  try {
    const status = await fetchAuthStatus()
    if (status && (!status.enabled || (status.authenticated && status.user_id))) {
      owner = status.user_id || 'local-admin'
      try {
        browserStorage.writeRaw('local', OWNER_CACHE_KEY, owner)
      } catch {
        /* private mode: the in-memory value is enough for this tab */
      }
    }
  } catch {
    /* expiry or an offline blip: fall through to the cached owner */
  }
  if (!owner) {
    try {
      owner = browserStorage.readRaw('local', OWNER_CACHE_KEY) || 'local-admin'
    } catch {
      owner = 'local-admin'
    }
  }
  return `${owner}:${location}`
}

async function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('deeptutor-workspace-drafts', 1)
    request.onupgradeneeded = () => request.result.createObjectStore('drafts')
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

export async function saveWorkspaceDraft(draft: WorkspaceDraft, workspaceId?: string, pathname?: string): Promise<void> {
  const draftKey = await key(workspaceId, pathname)
  const db = await database()
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction('drafts', 'readwrite')
      const store = tx.objectStore('drafts')
      if (draft.text || draft.attachments.length) store.put(draft, draftKey)
      else store.delete(draftKey)
      tx.oncomplete = () => resolve()
      tx.onerror = () => reject(tx.error)
      tx.onabort = () => reject(tx.error)
    })
  } finally {
    db.close()
  }
}

export async function readWorkspaceDraft(workspaceId?: string, pathname?: string): Promise<WorkspaceDraft | undefined> {
  const draftKey = await key(workspaceId, pathname)
  const db = await database()
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction('drafts', 'readonly')
      const store = tx.objectStore('drafts')
      const request = store.get(draftKey)
      tx.oncomplete = () => resolve(request.result)
      tx.onerror = () => reject(tx.error)
      tx.onabort = () => reject(tx.error)
    })
  } finally {
    db.close()
  }
}

/** Move the current unsent message with an explicit composer assignment. */
export async function transferWorkspaceDraft(destination: string): Promise<void> {
  const source = activeWorkspaceId()
  if (source === destination) return
  const draft = await readWorkspaceDraft()
  if (!draft || (!draft.text && !draft.attachments.length)) return
  const prior = await readWorkspaceDraft(destination, '/chat')
  await saveWorkspaceDraft({
    text: [prior?.text, draft.text].filter(Boolean).join('\n\n'),
    attachments: [...(prior?.attachments || []), ...draft.attachments],
  }, destination, '/chat')
  await saveWorkspaceDraft({ text: '', attachments: [] })
}
