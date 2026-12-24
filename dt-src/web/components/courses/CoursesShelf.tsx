'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import dynamic from 'next/dynamic'
import Link from 'next/link'
import {
  Archive,
  ArchiveRestore,
  ArrowRight,
  ChevronDown,
  CircleAlert,
  Plus,
  SlidersHorizontal,
  Undo2,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { PageHeader, pageActionClass } from '@/components/layout/FeaturePage'
import { useActiveWorkspaceId } from '@/hooks/useActiveWorkspaceId'
import { useRecoveryPrincipal } from '@/hooks/useRecoveryPrincipal'
import { createCourse, listCourses, updateCourse, type StudyCourse } from '@/lib/courses-api'
import { studyRoute } from '@/lib/learning-routes'
import { scopedUrl } from '@/lib/workspace-scope'
import { formatRelativeTime } from '@/lib/relative-time'
import { listAllSessions, type SessionSummary } from '@/lib/session-api'
import { recentCourse } from '@/features/course-study/pointer'

const CourseDialog = dynamic(() => import('./CourseDialog'), { ssr: false })
const ShelfProgress = dynamic(() => import('@/features/course-study/ShelfProgress'), { ssr: false })

type Change = { course: StudyCourse; undone: boolean; focus: boolean }
const action =
  'inline-flex min-h-11 max-w-full items-center justify-center gap-1.5 rounded-lg px-3 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-wait'

export default function CoursesShelf({ embedded = false }: { embedded?: boolean } = {}) {
  const workspaceId = useActiveWorkspaceId()
  const owner = useRecoveryPrincipal()
  return (
    <Shelf
      key={JSON.stringify([workspaceId, owner])}
      workspaceId={workspaceId}
      recent={owner ? recentCourse(owner, workspaceId, 'all') : null}
      embedded={embedded}
    />
  )
}

// The ordinary reference list includes notebooks, workspaces and paths.
// It cannot answer how many originals are available to read or practice.
// Fetch one answer-free overview only for the course in focus.
function Shelf({
  workspaceId,
  recent,
  embedded = false,
}: {
  workspaceId: string
  recent: string | null
  embedded?: boolean
}) {
  const { t, i18n } = useTranslation()
  const [courses, setCourses] = useState<StudyCourse[]>()
  const [sessions, setSessions] = useState<SessionSummary[] | null>([])
  const [loadError, setError] = useState<string | null>(null)
  const [version, reload] = useState(0)
  const [creating, setCreating] = useState(false)
  const [open, expand] = useState<string | null>(recent)
  const [moving, setMoving] = useState('')
  const [failed, fail] = useState(false)
  const [change, confirm] = useState<Change>()
  const buttons = useRef(new Map<string, HTMLButtonElement>())
  const undo = useRef<HTMLButtonElement>(null)
  const saved = useRef<HTMLDetailsElement>(null)
  const saving = useRef(false)

  useEffect(() => {
    let current = true
    void listCourses({ force: true })
      .then(data => {
        if (current) setCourses(data)
      })
      .catch((error: unknown) => {
        if (current) setError(error instanceof Error ? error.message : '')
      })
    // Missing conversation metadata must never masquerade as a lost library.
    void listAllSessions({ force: true })
      .then(rows => {
        if (current) setSessions(rows)
      })
      .catch(() => {
        if (current) setSessions(null)
      })
    return () => {
      current = false
    }
  }, [version])

  const conversations = useMemo(() => {
    const result = new Map<string, { count: number; at: number }>()
    for (const row of sessions ?? []) {
      const pref = row.preferences
      const id = pref?.course_id
      if (!pref || !id || pref.archived || pref.parent_session_id) continue
      const { count, at } = result.get(id) ?? { count: 0, at: 0 }
      result.set(id, { count: count + 1, at: Math.max(at, Number(row.updated_at ?? 0)) })
    }
    return result
  }, [sessions])

  useEffect(() => {
    if (!change?.focus) return
    if (!change.undone) {
      undo.current?.focus()
      return
    }
    if (change.course.status === 'archived' && saved.current) saved.current.open = true
    buttons.current.get(change.course.id)?.focus()
  }, [change])

  async function move(course: StudyCourse, undone = false) {
    if (saving.current) return
    const trigger = document.activeElement
    saving.current = true
    setMoving(course.id)
    fail(false)
    const status = course.status === 'archived' ? 'active' : 'archived'
    try {
      const result = await updateCourse(course.id, { status })
      if (result.id !== course.id || result.status !== status)
        throw new Error('Course status not confirmed')
      setCourses(rows => rows?.map(row => (row.id === course.id ? result : row)))
      if (status === 'active') expand(course.id)
      confirm({ course: result, undone, focus: document.activeElement === trigger })
    } catch {
      fail(true)
    } finally {
      saving.current = false
      setMoving('')
    }
  }

  const active = (courses ?? []).filter(course => course.status !== 'archived')
  const archived = (courses ?? []).filter(course => course.status === 'archived')
  function entry(course: StudyCourse) {
    const isArchived = course.status === 'archived'
    const peek = !isArchived && open === course.id
    const title = course.name
    const session = conversations.get(course.id)
    const units = course.syllabus ?? []
    const details = scopedUrl('/courses/' + encodeURIComponent(course.id), workspaceId)
    const primaryHref = isArchived ? details : studyRoute(course.id, workspaceId)
    const panel = 'progress-' + course.id
    const StatusIcon = isArchived ? ArchiveRestore : Archive
    return (
      <li key={course.id} data-course-row={course.id} className="min-w-0 py-2.5">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1">
          <div className="min-w-0 flex-1 basis-60">
            <h3 className="text-base font-semibold leading-relaxed">
              <Link
                prefetch={false}
                href={primaryHref}
                className="inline-flex min-h-11 max-w-full items-center gap-3 rounded-md hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                <span
                  aria-hidden
                  className="size-2 shrink-0 rounded-full"
                  style={{ backgroundColor: course.color }}
                />
                <span className="min-w-0 break-words">{title}</span>
              </Link>
            </h3>
            <div className="mb-1 ml-5 flex flex-wrap gap-x-4 gap-y-1 text-sm leading-relaxed text-muted-foreground">
              {course.description && (
                <span className="line-clamp-2 max-w-prose break-words">{course.description}</span>
              )}
              {units.length > 0 && (
                <span className="tabular-nums">
                  {t('study.shelfCovered', {
                    n: units.filter(u => u.covered).length,
                    total: units.length,
                  })}
                </span>
              )}
              {!!course.resources.length && (
                <span>{t('study.shelfRefs', { n: course.resources.length })}</span>
              )}
              {session && (
                <span>
                  {t('study.shelfChats', { n: session.count })}
                  {session.at > 0 && ' · ' + formatRelativeTime(session.at, i18n.language)}
                </span>
              )}
              {isArchived && course.archived_at > 0 && (
                <span>
                  {t('Archived')} · {formatRelativeTime(course.archived_at, i18n.language)}
                </span>
              )}
            </div>
          </div>
          <div className="flex max-w-full flex-wrap items-center gap-1">
            {!isArchived && (
              <>
                <Link
                  href={studyRoute(course.id, workspaceId)}
                  prefetch={false}
                  className={action + ' text-primary'}
                  aria-label={t('study.shelfOpen', { title })}
                >
                  {t('study.enter')}
                  <ArrowRight size={15} aria-hidden />
                </Link>
                <button
                  type="button"
                  className={action}
                  aria-expanded={peek}
                  aria-controls={panel}
                  aria-label={t('study.shelfShow', { title })}
                  onClick={() => expand(peek ? null : course.id)}
                >
                  {t('study.shelfProgress')}
                  <ChevronDown aria-hidden className={peek ? 'rotate-180' : ''} size={15} />
                </button>
                <Link
                  href={details}
                  prefetch={false}
                  className={action}
                  aria-label={t('Course settings')}
                >
                  <SlidersHorizontal size={15} aria-hidden />
                  <span>{t('Course settings')}</span>
                </Link>
              </>
            )}
            <button
              className={action}
              type="button"
              ref={node => {
                if (node) buttons.current.set(course.id, node)
                else buttons.current.delete(course.id)
              }}
              aria-disabled={!!moving}
              aria-label={t(isArchived ? 'study.shelfRestore' : 'study.shelfArchive', { title })}
              onClick={() => void move(course)}
            >
              <StatusIcon aria-hidden size={15} />
              {moving === course.id
                ? t('study.saving')
                : t(isArchived ? 'study.shelfBringBack' : 'Archive')}
            </button>
          </div>
        </div>
        {!isArchived && (
          <div id={panel} hidden={!peek} className="mb-1 mt-1 rounded-lg bg-muted/50 px-4 py-2">
            {peek && <ShelfProgress courseId={course.id} />}
          </div>
        )}
      </li>
    )
  }

  const createAction = courses ? (
    <button
      type="button"
      onClick={() => setCreating(true)}
      className={pageActionClass(courses.length ? 'secondary' : 'primary') + ' min-h-11'}
    >
      <Plus aria-hidden size={16} />
      {t(courses.length ? 'New course' : 'Create your first course')}
    </button>
  ) : null

  return (
    <section aria-labelledby="courses-shelf-title">
      {embedded ? (
        <div
          data-testid="courses-shelf-embedded-header"
          className="mb-4 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="min-w-0">
            <h2
              id="courses-shelf-title"
              className="text-[15px] font-semibold text-[var(--foreground)]"
            >
              {t('My courses')}
            </h2>
            <p className="mt-0.5 text-[13px] text-[var(--muted-foreground)]">
              {t('study.shelfHint')}
            </p>
          </div>
          {createAction}
        </div>
      ) : (
        <PageHeader
          titleId="courses-shelf-title"
          title={t('My courses')}
          description={t('study.shelfHint')}
          action={createAction}
        />
      )}
      {loadError !== null ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 text-sm">
          <CircleAlert size={18} aria-hidden />
          {loadError || t('Courses could not load')}
          <button
            type="button"
            className={action}
            onClick={() => {
              setError(null)
              reload(n => n + 1)
            }}
          >
            {t('Retry')}
          </button>
        </div>
      ) : !courses ? (
        <p role="status" className="py-5 text-sm">
          {t('Loading...')}
        </p>
      ) : (
        <>
          {!sessions && (
            <p role="status" className="my-2 text-sm text-muted-foreground">
              {t('study.shelfChatsUnavailable')}
            </p>
          )}
          {failed && (
            <p role="alert" className="mb-2 text-sm">
              {t('study.shelfFailed')}
              <button
                type="button"
                className={action}
                onClick={() => {
                  fail(false)
                  confirm(undefined)
                  setCourses(undefined)
                  reload(n => n + 1)
                }}
              >
                {t('study.shelfReload')}
              </button>
            </p>
          )}
          {change && (
            <div
              className="mb-4 flex flex-wrap items-center justify-between gap-x-3 rounded-lg bg-muted px-4 text-sm"
              data-course-move=""
            >
              <p role="status" className="min-w-0 flex-1 basis-48 break-words py-3">
                {t(
                  change.course.status === 'archived'
                    ? 'study.shelfArchived'
                    : 'study.shelfRestored',
                  { title: change.course.name }
                )}
              </p>
              {!change.undone && (
                <button
                  type="button"
                  ref={undo}
                  className={action}
                  aria-disabled={!!moving}
                  onClick={() => void move(change.course, true)}
                >
                  <Undo2 size={15} aria-hidden />
                  {t('Undo')}
                </button>
              )}
            </div>
          )}
          {active.length ? (
            <>
              <h2 className="mb-2 text-sm font-medium text-muted-foreground">
                {t('study.shelfActive', { n: active.length })}
              </h2>
              <ul className="divide-y divide-border border-y border-border">{active.map(entry)}</ul>
            </>
          ) : (
            <p className="py-5 text-sm text-muted-foreground">
              {t(archived.length ? 'study.shelfAllArchived' : 'study.shelfStart')}
            </p>
          )}
          {!!archived.length && (
            <details ref={saved} className="group mt-4">
              <summary className="flex min-h-11 w-fit cursor-pointer list-none items-center gap-2 rounded-md pr-3 text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
                <Archive size={16} aria-hidden />
                {t('Archived courses')} {archived.length}
                <ChevronDown aria-hidden size={15} className="group-open:rotate-180" />
              </summary>
              <ul className="divide-y divide-border border-y border-border">
                {archived.map(entry)}
              </ul>
            </details>
          )}
          {creating && (
            <CourseDialog
              open
              onClose={() => setCreating(false)}
              onSave={async input => {
                const row = await createCourse(input)
                setCourses(items => [row, ...(items ?? [])])
                expand(row.id)
              }}
            />
          )}
        </>
      )}
    </section>
  )
}
