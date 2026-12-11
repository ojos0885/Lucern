"use client";

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { BookOpen, CalendarClock, CheckCircle2 } from 'lucide-react'
import { apiFetch, apiUrl } from '@/lib/api'
import { subscribeFocusRevalidate } from '@/lib/focus-revalidate'
import { useAnimatedNumber } from '@/lib/use-animated-number'
import { scopedUrl } from '@/lib/workspace-scope'
import { InlineMathText } from '@/shared/ui/InlineMathText'

type Group = {
  key: 'mistakes' | 'mastery'
  due: number
  overdue: number
  reason: string
  estimate_minutes: number
  paused: boolean
}

type Today = {
  date: string
  groups: Group[]
  total_due: number
  estimate_minutes: number
  minutes_per_question: number
  next_due_at: number | null
}

const QUEUE_SIZES = [3, 5, 10]

/**
 * "今天复习多少我说了算".
 *
 * The schedule already existed on the server; what was missing was a surface
 * that says what is due, why, roughly how long it takes, and lets the learner
 * change it on the spot. Every action re-reads ``/practice/today`` so the
 * numbers on screen are the numbers the server holds.
 */
export function TodayReviewCard() {
  const { t, i18n } = useTranslation()
  const [data, setData] = useState<Today | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  // Which group is open. One at a time: the card sits above the composer and
  // two open groups would push the input off a 390px screen.
  const [expanded, setExpanded] = useState<'mistakes' | 'mastery' | null>(null)
  const mistakesDue = data?.groups.find(group => group.key === 'mistakes')?.due ?? 0
  const masteryDue = data?.groups.find(group => group.key === 'mastery')?.due ?? 0
  const animatedTotal = useAnimatedNumber(mistakesDue + masteryDue)
  const animatedMistakes = useAnimatedNumber(mistakesDue)
  const animatedMastery = useAnimatedNumber(masteryDue)
  const [queue, setQueue] = useState<Array<{ prompt: string; overdue: boolean }> | null>(null)

  const load = useCallback(async () => {
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
      const response = await apiFetch(apiUrl(`/api/question-notebook/practice/today?timezone=${encodeURIComponent(tz)}`), { signal: AbortSignal.timeout(10000) })
      if (!response.ok) throw new Error('failed')
      setData(await response.json())
      setError(false)
    } catch {
      setError(true)
    }
  }, [])

  useEffect(() => {
    void load()
    return subscribeFocusRevalidate('today-review-card', () => load(), { cooldownMs: 60_000 })
  }, [load])

  // The questions a group would ask, in the order the server would ask them.
  // The summary endpoint only carries counts; the queue endpoint already
  // exists, so the expansion reads it rather than inventing a second source.
  const openGroup = useCallback(
    async (key: 'mistakes' | 'mastery') => {
      setExpanded(current => (current === key ? null : key))
      if (key !== 'mistakes' || queue) return
      try {
        const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
        const response = await apiFetch(apiUrl(`/api/question-notebook/practice/queue?timezone=${encodeURIComponent(tz)}&limit=5`))
        if (!response.ok) throw new Error('Queue unavailable')
        const rows = (await response.json()) as Array<{
          entry?: { prompt?: string; front?: string; title?: string; question?: string }
          state?: { due_at?: number }
        }>
        setQueue(
          rows.map(row => ({
            prompt: row.entry?.prompt || row.entry?.front || row.entry?.title || row.entry?.question || '—',
            overdue: Boolean(row.state?.due_at && row.state.due_at < Date.now() / 1000 - 86400),
          })),
        )
      } catch {
        setExpanded(null)
        setError(true)
      }
    },
    [queue],
  )

  const act = useCallback(
    async (path: string, body?: unknown) => {
      setBusy(true)
      try {
        const response = await apiFetch(apiUrl(path), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body ?? {}),
        })
        if (!response.ok) throw new Error('Review change failed')
        await load()
      } catch {
        setError(true)
      } finally {
        setBusy(false)
      }
    },
    [load],
  )

  const startPractice = useCallback(async (count: number) => {
    setBusy(true)
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
      const response = await apiFetch(
        apiUrl(`/api/question-notebook/practice/queue?timezone=${encodeURIComponent(tz)}&limit=${count}`),
      )
      if (!response.ok) throw new Error('Queue unavailable')
      const rows = await response.json()
      window.location.href = `/learning/practice?limit=${count}&queued=${Array.isArray(rows) ? rows.length : 0}`
    } catch {
      setError(true)
    } finally {
      setBusy(false)
    }
  }, [])

  if (error) return <div role="alert" className="py-4 text-sm text-foreground"><p>{t('Review data could not be loaded. Please try again.')}</p><button type="button" onClick={() => { setExpanded(null); setQueue(null); void load() }} className="mt-2 min-h-11 rounded-lg px-3 py-2 text-primary hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring">{t('Retry')}</button></div>
  if (!data) return <p role="status" className="py-4 text-sm text-muted-foreground">{t('Loading…')}</p>

  const mistakes = data.groups.find(group => group.key === 'mistakes')
  const mastery = data.groups.find(group => group.key === 'mastery')
  const dueTotal = (mistakes?.due ?? 0) + (mastery?.due ?? 0)
  const next = data.next_due_at
    ? new Date(data.next_due_at * 1000).toLocaleString(i18n.language, {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    : ''

  const row = (group: Group | undefined, icon: typeof BookOpen, title: string, animatedDue: number) => {
    const due = group?.due ?? 0
    const overdue = group?.overdue ?? 0
    const key = group?.key ?? 'mistakes'
    const open = expanded === key
    return (
      <div className="rounded-xl border border-[var(--border)] bg-muted/25 px-3 py-2.5">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 text-[var(--primary)]" aria-hidden="true">{icon === BookOpen ? <BookOpen size={15} /> : <CheckCircle2 size={15} />}</span>
        <div className="min-w-0 flex-1">
          <div className="text-[13px] font-medium text-[var(--foreground)]">
            {title}：<span className="sr-only">{due}</span><span aria-hidden="true" className="tabular-nums">{animatedDue}</span>
            {overdue > 0 && (
              <span className="ml-1 text-[12px] text-[var(--muted-foreground)]">
                （{t('overdue')} <span className="tabular-nums">{overdue}</span>）
              </span>
            )}
          </div>
          <div className="mt-0.5 text-xs text-[var(--muted-foreground)]">
            <InlineMathText text={group?.reason || t('Nothing due today')} inlineDisplayMath />
            {due > 0 && group && (
              <> · {t('About {{mins}} min', { mins: group.estimate_minutes })}</>
            )}
          </div>
        </div>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={`today-review-${key}`}
          onClick={() => void openGroup(key)}
          className="shrink-0 self-center rounded-md px-1.5 py-0.5 text-xs font-medium text-[var(--primary)] hover:bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)]"
        >
          {open ? t('Collapse') : t('Show the questions')}
        </button>
      </div>
      {open ? (
        <div id={`today-review-${key}`} className="mt-2 space-y-1.5 border-t border-[var(--border)] pt-2">
          <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
            <InlineMathText text={group?.reason || t('Nothing due today')} inlineDisplayMath />
          </p>
          {key === 'mistakes' ? (
            queue === null ? (
              <p role="status" className="text-xs text-[var(--muted-foreground)]">{t('Loading...')}</p>
            ) : queue.length === 0 ? (
              <p className="text-xs text-[var(--muted-foreground)]">{t('This group has no questions due today.')}</p>
            ) : (
              <ol className="space-y-1">
                {queue.map((item, index) => (
                  <li key={`${key}-${index}`} className="flex items-start gap-2 text-xs text-[var(--foreground)]">
                    <span className="tabular-nums text-[var(--muted-foreground)]">{index + 1}.</span>
                    <span className="min-w-0 flex-1">
                      <InlineMathText text={item.prompt} inlineDisplayMath />
                    </span>
                    {item.overdue ? (
                      <span className="shrink-0 text-xs text-[var(--muted-foreground)]">{t('overdue')}</span>
                    ) : null}
                  </li>
                ))}
              </ol>
            )
          ) : (
            <p className="text-xs text-[var(--muted-foreground)]">
              {t('Knowledge points are scheduled per mastery path; open the path to see each due date.')}
            </p>
          )}
        </div>
      ) : null}
      </div>
    )
  }

  return (
    <section aria-label={t("Today's review")} className="mb-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-3">
      <header className="mb-2 flex items-center gap-2">
        <CalendarClock size={15} className="text-[var(--primary)]" aria-hidden="true" />
        <h2 className="text-[13.5px] font-semibold text-[var(--foreground)]">{t("Today's review")}</h2>
        {dueTotal > 0 ? (
          <span className="text-xs text-[var(--muted-foreground)]">
            <span aria-hidden="true">
              {t('{{count}} due · about {{mins}} min (estimated, ~2.5 min each)', {
                count: animatedTotal,
                mins: data.estimate_minutes,
              })}
            </span>
            <span className="sr-only">
              {t('{{count}} due · about {{mins}} min (estimated, ~2.5 min each)', {
                count: dueTotal,
                mins: data.estimate_minutes,
              })}
            </span>
          </span>
        ) : (
          <span className="text-xs text-[var(--muted-foreground)]">{t('Nothing due today')}</span>
        )}
      </header>

      {dueTotal === 0 && (
        <p className="mb-2 text-[12px] text-[var(--muted-foreground)]">
          {t('Nothing due today')}
          {next && <> · {t('Next due {{when}}', { when: next })}</>}
        </p>
      )}
      <div className="grid gap-2 sm:grid-cols-2">
        {row(mistakes, BookOpen, t('Due mistakes'), animatedMistakes)}
        {row(mastery, CheckCircle2, t('Due knowledge points'), animatedMastery)}
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-2">
        <Link
          href={scopedUrl('/learning/practice?autostart=daily')}
          prefetch={false}
          data-testid="today-review-start-daily-btn"
          aria-disabled={busy}
          tabIndex={busy ? -1 : undefined}
          onClick={event => {
            if (busy) event.preventDefault()
          }}
          className={
            dueTotal > 0
              ? 'rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-92 aria-disabled:opacity-50'
              : 'rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)] aria-disabled:opacity-50'
          }
        >
          {t('closedLoop.todayReviewStartAllBtn')}
        </Link>
        {QUEUE_SIZES.map(size => (
          <button
            key={size}
            type="button"
            disabled={busy}
            onClick={() => void startPractice(size)}
            className="rounded-lg border border-[var(--border)] px-2.5 py-1 text-xs hover:bg-[var(--muted)] disabled:opacity-50"
          >
            {t('Do {{n}} questions', { n: size })}
          </button>
        ))}
        <button
          type="button"
          disabled={busy}
          onClick={() => void act('/api/question-notebook/practice/defer', { group: 'mistakes', days: 1 })}
          className="rounded-lg border border-[var(--border)] px-2.5 py-1 text-xs hover:bg-[var(--muted)] disabled:opacity-50"
        >
          {/* The two controls below are hard-wired to `group: 'mistakes'`
              (the knowledge-point calendar lives in the mastery path), so the
              label names the group. The old "Pause this group" was ambiguous
              next to a 知识点 row and promised something the endpoint does not
              do. */}
          {t('Snooze mistakes to tomorrow')}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => void act('/api/question-notebook/practice/pause', { group: 'mistakes' })}
          className="rounded-lg border border-[var(--border)] px-2.5 py-1 text-xs hover:bg-[var(--muted)] disabled:opacity-50"
        >
          {t('Pause mistake review')}
        </button>
      </div>
      <p className="mt-1.5 text-xs text-[var(--muted-foreground)]">
        {t('Snooze and pause apply to the due mistakes group only; knowledge points follow their mastery path.')}
      </p>
      <p className="mt-1.5 text-xs text-[var(--muted-foreground)]">
        {t('Estimated at about 2.5 minutes per question.')}
      </p>
    </section>
  )
}

export default TodayReviewCard
