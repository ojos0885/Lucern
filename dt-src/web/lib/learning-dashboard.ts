import { scopedUrl } from '@/lib/workspace-scope'
import type { Book } from '@/lib/book-types'
import type { MasteryTopic } from '@/lib/learning-api'
import type { ReadingWorkspace } from '@/lib/reading-workspace-api'
import type { SessionSummary } from '@/lib/session-api'
import {
  bookRoute,
  masteryTopicRoute,
  readingCollectionRoute,
  practiceRoute,
} from '@/lib/learning-routes'
import { bookPageOf, masteryPathIdOf, readingWorkspaceIdOf, sessionRoute } from '@/lib/mastery-session'
import { sessionWorkspaceId } from '@/lib/session-api'

export type LearningKind = 'books' | 'mastery' | 'reading' | 'watching' | 'practice'
export type Located<T> = T & { content_workspace_id?: string; content_workspace_name?: string }
export interface LearningSources {
  books: Located<Book>[]
  mastery: Located<MasteryTopic>[]
  reading: Located<ReadingWorkspace>[]
  practice?: Located<{ id: number; question: string; created_at: number; updated_at: number }>[]
  watching: SessionSummary[]
}
export interface LearningActivity {
  workspaceName?: string;
  key: string
  kind: LearningKind
  title: string
  subtitleDetail?: string
  href: string
  updatedAt: number
  createdAt: number
  progress?: number
}

const READING_DOC_EXTENSION_RE =
  /\.(?:pdf|epub|docx?|pptx?|markdown|md|txt|html?|mp4|mov|m4v|webm|mkv|mp3|wav|m4a|aac|ogg)$/i

function normalizeReadingTitle(title?: string): string {
  const compact = String(title ?? '').trim().replace(/\s+/g, ' ')
  if (!compact) return ''
  const stripped = compact.replace(READING_DOC_EXTENSION_RE, '').trim()
  return (stripped || compact).toLocaleLowerCase()
}

function canonicalMaterialSignature(workspace: ReadingWorkspace): string {
  const ids = new Set<string>()
  for (const tab of workspace.tabs ?? []) {
    const material = tab?.material
    if (!material) continue
    const ident = String(material.content_id || material.material_id || '').trim()
    if (ident) ids.add(ident)
  }
  return Array.from(ids).sort().join('|')
}

function hasActiveReadingTab(workspace: ReadingWorkspace): boolean {
  const activeId = String(workspace.active_material_id || '').trim()
  if (!activeId) return false
  return (workspace.tabs ?? []).some(tab => tab?.material?.material_id === activeId)
}

function preferReadingWorkspace(
  candidate: Located<ReadingWorkspace>,
  incumbent: Located<ReadingWorkspace>,
): boolean {
  const updatedDiff = Number(candidate.updated_at || 0) - Number(incumbent.updated_at || 0)
  if (updatedDiff !== 0) return updatedDiff > 0
  const studiedDiff = Number(candidate.last_studied_at || 0) - Number(incumbent.last_studied_at || 0)
  if (studiedDiff !== 0) return studiedDiff > 0
  const activeDiff = Number(hasActiveReadingTab(candidate)) - Number(hasActiveReadingTab(incumbent))
  if (activeDiff !== 0) return activeDiff > 0
  const tabDiff = (candidate.tabs?.length ?? 0) - (incumbent.tabs?.length ?? 0)
  if (tabDiff !== 0) return tabDiff > 0
  return String(candidate.workspace_id || '').localeCompare(String(incumbent.workspace_id || '')) < 0
}

function deduplicateReadingWorkspaces(
  workspaces: readonly Located<ReadingWorkspace>[],
): Located<ReadingWorkspace>[] {
  if (workspaces.length <= 1) return [...workspaces]
  const kept: Located<ReadingWorkspace>[] = []
  const byExactId = new Map<string, number>()
  const byCanonical = new Map<string, number>()

  for (const workspace of workspaces) {
    const scope = workspace.content_workspace_id || ''
    const exactId = `${scope}\0${workspace.workspace_id}`
    const exactSlot = byExactId.get(exactId)
    if (exactSlot !== undefined) {
      if (preferReadingWorkspace(workspace, kept[exactSlot])) {
        kept[exactSlot] = workspace
      }
      continue
    }

    const sig = canonicalMaterialSignature(workspace)
    if (!sig) {
      byExactId.set(exactId, kept.length)
      kept.push(workspace)
      continue
    }

    const canonicalKey = `${scope}\0${sig}\0${normalizeReadingTitle(workspace.title)}`
    const canonicalSlot = byCanonical.get(canonicalKey)
    if (canonicalSlot === undefined) {
      byCanonical.set(canonicalKey, kept.length)
      byExactId.set(exactId, kept.length)
      kept.push(workspace)
    } else if (preferReadingWorkspace(workspace, kept[canonicalSlot])) {
      kept[canonicalSlot] = workspace
      byExactId.set(exactId, canonicalSlot)
    }
  }

  return kept
}

function readingSubtitleDetail(
  workspace: Located<ReadingWorkspace>,
  collides: boolean,
): string | undefined {
  const normTitle = normalizeReadingTitle(workspace.title)
  const activeTab =
    (workspace.tabs ?? []).find(
      tab => tab?.material?.material_id && tab.material.material_id === workspace.active_material_id,
    ) ?? workspace.tabs?.[0]
  const activeTitle = String(activeTab?.material?.title || activeTab?.material?.filename || '').trim()
  const normActive = normalizeReadingTitle(activeTitle)
  const differsFromMaterial = Boolean(normActive && normActive !== normTitle)
  const tabCount = workspace.tabs?.length ?? 0

  if (!collides && !differsFromMaterial) return undefined

  const parts: string[] = []
  const wsName = workspace.content_workspace_name?.trim()
  if (collides && wsName) parts.push(wsName)
  if (activeTitle && (differsFromMaterial || collides)) {
    const label = tabCount > 1 ? `${activeTitle} (+${tabCount - 1})` : activeTitle
    if (!parts.includes(label)) parts.push(label)
  } else if (collides && tabCount > 0) {
    parts.push(`${tabCount}`)
  }
  if (collides && !parts.length && workspace.workspace_id) {
    parts.push(workspace.workspace_id.slice(-6))
  }
  return parts.length ? parts.join(' · ') : undefined
}
export function isWatchingSession(session: SessionSummary): boolean {
  return (
    session.preferences?.workspace_mode === 'immersive_watching' ||
    session.preferences?.capability === 'immersive_watching'
  )
}
/** Every activity across the surfaces, newest first. Archived paths are not work in progress. */
export function allLearningActivity(sources: LearningSources): LearningActivity[] {
  const dedupedReading = deduplicateReadingWorkspaces(sources.reading)
  const readingTitleCounts = new Map<string, number>()
  for (const workspace of dedupedReading) {
    const norm = normalizeReadingTitle(workspace.title)
    if (norm) readingTitleCounts.set(norm, (readingTitleCounts.get(norm) ?? 0) + 1)
  }

  const combined: LearningActivity[] = [
    ...(sources.practice ?? []).map(entry => ({
      key: `practice:${entry.content_workspace_id || ''}:${entry.id}`,
      kind: 'practice' as const,
      title: entry.question,
      href: scopedUrl(
        practiceRoute(new URLSearchParams({ question: String(entry.id) }), ''),
        entry.content_workspace_id || ''
      ),
      updatedAt: entry.updated_at || entry.created_at,
      createdAt: entry.created_at || entry.updated_at,
    })),
    ...sources.books.map(book => ({
      key: `book:${book.content_workspace_id || ''}:${book.id}`,
      kind: 'books' as const,
      title: book.title,
      href: scopedUrl(bookRoute(book.id, null, ''), book.content_workspace_id || ''),
      updatedAt: book.updated_at,
      createdAt: book.created_at || book.updated_at,
      progress: (book.reading?.percent ?? 0) / 100,
    })),
    ...sources.mastery
      .filter(topic => topic.metadata.status === 'active')
      .map(topic => ({
        key: `topic:${topic.content_workspace_id || ''}:${topic.path_id}`,
        kind: 'mastery' as const,
        title: topic.name || topic.metadata.goal,
        href: scopedUrl(masteryTopicRoute(topic.path_id, ''), topic.content_workspace_id || ''),
        updatedAt: topic.updated_at,
        createdAt: topic.metadata.created_at || topic.updated_at,
        progress: topic.map.counts.total ? topic.map.counts.mastered / topic.map.counts.total : 0,
      })),
    ...dedupedReading.map(workspace => {
      const norm = normalizeReadingTitle(workspace.title)
      const collides = Boolean(norm && (readingTitleCounts.get(norm) ?? 0) > 1)
      const subtitleDetail = readingSubtitleDetail(workspace, collides)
      return {
        key: `reading:${workspace.content_workspace_id || ''}:${workspace.workspace_id}`,
        kind: 'reading' as const,
        title: workspace.title,
        ...(subtitleDetail ? { subtitleDetail } : {}),
        href: scopedUrl(
          readingCollectionRoute(workspace.workspace_id, ''),
          workspace.content_workspace_id || ''
        ),
        updatedAt: workspace.updated_at,
        createdAt: workspace.created_at || workspace.updated_at,
      }
    }),
    ...sources.watching.filter(isWatchingSession).map(session => ({
      key: `session:${session.content_workspace_id || ''}:${session.session_id}`,
      kind: 'watching' as const,
      title: session.title,
      href: sessionRoute(session),
      updatedAt: session.updated_at,
      createdAt: session.created_at || session.updated_at,
    })),
  ].sort((a, b) => b.updatedAt - a.updatedAt || a.key.localeCompare(b.key))

  const seenKeys = new Set<string>()
  const seenReadingHrefs = new Set<string>()
  return combined.filter(item => {
    if (seenKeys.has(item.key)) return false
    seenKeys.add(item.key)
    if (item.kind === 'reading') {
      if (seenReadingHrefs.has(item.href)) return false
      seenReadingHrefs.add(item.href)
    }
    return true
  })
}
/**
 * The learning record a conversation was held in — its path, collection or
 * book — keyed like ``allLearningActivity``, or null for one that names none.
 * The same links its route follows, so a conversation is filed exactly where
 * clicking it would take you.
 */
export function learningRecordKeyOf(session: SessionSummary): string | null {
  const workspace = sessionWorkspaceId(session)
  const pathId = masteryPathIdOf(session)
  if (pathId) return `topic:${workspace}:${pathId}`
  const collectionId = readingWorkspaceIdOf(session)
  if (collectionId) return `reading:${workspace}:${collectionId}`
  const book = bookPageOf(session)
  if (book) return `book:${workspace}:${book.bookId}`
  return null
}

/**
 * Learning conversations filed under the records they belong to. A
 * conversation whose record is not listed (an archived path, a deleted
 * collection) stands on its own rather than disappearing with it; one that
 * *is* a record (a legacy watching session) is not repeated.
 */
export function fileLearningSessions(records: readonly LearningActivity[], sessions: readonly SessionSummary[]) {
  const keys = new Set(records.map(record => record.key))
  const children = new Map<string, SessionSummary[]>()
  const loose: SessionSummary[] = []
  for (const session of sessions) {
    if (keys.has(`session:${sessionWorkspaceId(session)}:${session.session_id}`)) continue
    const key = learningRecordKeyOf(session)
    if (key && keys.has(key)) children.set(key, [...(children.get(key) ?? []), session])
    else loose.push(session)
  }
  return { children, loose }
}

export function recentLearningActivity(sources: LearningSources): LearningActivity[] {
  return allLearningActivity(sources).slice(0, 6)
}

/** Resources remain available after learning records are cleared. */
export function learningLibrary(sources: LearningSources): LearningActivity[] {
  return allLearningActivity(sources).filter(item => item.kind === 'books' || item.kind === 'reading')
}

/** Only persisted study belongs in history; import dates are never study dates. */
export function learningHistory(sources: LearningSources): LearningActivity[] {
  const studied: LearningSources = {
    ...sources,
    books: sources.books.filter(book => (book.reading?.visited_pages ?? 0) > 0)
      .map(book => ({ ...book, updated_at: 0 })),
    reading: sources.reading.filter(workspace => (workspace.last_studied_at ?? 0) > 0)
      .map(workspace => ({ ...workspace, updated_at: workspace.last_studied_at! })),
  }
  return allLearningActivity(studied)
}
/**
 * What each surface holds right now: how much, and the one piece of it the
 * learner touched last. The hub's surface cards lead with that title, so a
 * surface they already use names their own work rather than a bare count.
 */
export function learningSurfaceStats(
  sources: LearningSources
): Record<LearningKind, { count: number; latest?: LearningActivity }> {
  const stats: Record<LearningKind, { count: number; latest?: LearningActivity }> = {
    books: { count: 0 },
    mastery: { count: 0 },
    reading: { count: 0 },
    watching: { count: 0 },
    practice: { count: 0 },
  }
  // Sorted newest first, so the first activity seen for a kind is its latest.
  for (const activity of allLearningActivity(sources)) {
    const stat = stats[activity.kind]
    stat.count += 1
    stat.latest ??= activity
  }
  return stats
}
export function learningTodos(sources: LearningSources) {
  return {
    reviews: sources.mastery.filter(
      topic => topic.metadata.status === 'active' && topic.reviews.some(review => review.due)
    ),
    books: sources.books
      .filter(book => book.status === 'paused' || book.status === 'compiling')
      .sort(
        (a, b) =>
          Number(b.status === 'paused') - Number(a.status === 'paused') ||
          b.updated_at - a.updated_at
      ),
  }
}
