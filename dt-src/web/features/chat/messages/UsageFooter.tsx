'use client'

import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ChevronDown, Coins, DatabaseZap, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useAnimatedNumber } from '@/lib/use-animated-number'
import { resolveCacheDisplay, type UsageSummary } from './usage-summary'

export function UsageFooter({ turn, session }: { turn: UsageSummary; session: UsageSummary }) {
  const { t, i18n } = useTranslation()
  const [open, setOpen] = useState(false)
  const [scope, setScope] = useState<'turn' | 'session'>('turn')
  const anchor = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const id = useId()
  const [position, setPosition] = useState({ top: 0, left: 0 })
  const summary = scope === 'turn' ? turn : session
  const shown = summary
  const animatedTurnTokens = useAnimatedNumber(turn.total_tokens ?? 0)
  const calls = turn.call_details ?? []
  const requestStatus = (status?: string) => {
    switch (status) {
      case 'completed':
        return t('Completed')
      case 'failed':
        return t('Failed')
      case 'interrupted':
        return t('Interrupted')
      default:
        return t('Unknown')
    }
  }
  const number = (n?: number | null) => (n == null ? '—' : n.toLocaleString(i18n.language))
  const rate = (n?: number | null) => (n == null ? '—' : `${(n * 100).toFixed(1)}%`)
  const compact = new Intl.NumberFormat(i18n.language, {
    notation: 'compact',
    maximumFractionDigits: 1,
  })
  const tokenFigure = compact.format(turn.total_tokens ?? 0)
  const animatedTokenFigure = compact.format(animatedTurnTokens)
  const turnCache = resolveCacheDisplay(turn)
  const shownCache = resolveCacheDisplay(shown)
  const hitFigure =
    turnCache.kind === 'cold_miss'
      ? t('usage.coldCacheShort')
      : turnCache.kind === 'hit'
        ? rate(turn.cache_hit_rate)
        : '—'
  const seconds = (n?: number | null) =>
    n == null ? '—' : t('{{value}} s', { value: n.toFixed(2) })
  const cacheKnown = shownCache.kind !== 'unsupported'
  const inputTokensForCache =
    summary.cache_input_tokens && summary.cache_input_tokens > 0
      ? summary.cache_input_tokens
      : (summary.prompt_tokens ?? 0)
  const uncached = cacheKnown
    ? Math.max(
        0,
        inputTokensForCache -
          (shown.cache_read_input_tokens ?? 0) -
          (shown.cache_creation_input_tokens ?? 0)
      )
    : null

  useLayoutEffect(() => {
    if (!open) return
    const place = () => {
      const rect = anchor.current?.getBoundingClientRect()
      const box = panel.current?.getBoundingClientRect()
      if (!rect || !box) return
      const above = rect.top - box.height - 8
      setPosition({
        left: Math.max(12, Math.min(rect.right - box.width, window.innerWidth - box.width - 12)),
        top: Math.max(
          12,
          above >= 12 ? above : Math.min(rect.bottom + 8, window.innerHeight - box.height - 12)
        ),
      })
    }
    place()
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    return () => {
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
    }
  }, [open, scope, calls.length])

  useEffect(() => {
    if (!open) return
    const dismiss = (e: PointerEvent) => {
      if (!panel.current?.contains(e.target as Node) && !anchor.current?.contains(e.target as Node))
        setOpen(false)
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false)
        anchor.current?.focus()
      }
    }
    document.addEventListener('pointerdown', dismiss)
    document.addEventListener('keydown', escape)
    panel.current?.focus()
    return () => {
      document.removeEventListener('pointerdown', dismiss)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  const rows = [
    [t('Input tokens'), number(shown.prompt_tokens)],
    [t('Uncached input'), number(uncached)],
    [t('Cache read'), cacheKnown ? number(shown.cache_read_input_tokens ?? 0) : '—'],
    [
      t('Cache write'),
      number(summary.cache_write_reported_calls ? summary.cache_creation_input_tokens : null),
    ],
    [t('Output tokens'), number(shown.completion_tokens)],
    [t('Reasoning tokens'), number(shown.reasoning_tokens)],
    [
      t('Cache hit rate'),
      shownCache.kind === 'cold_miss'
        ? t('usage.coldCacheRate', { defaultValue: '0% (Cold start)' })
        : rate(shown.cache_hit_rate),
    ],
    [t('Model time'), seconds(shown.duration_seconds)],
    [t('TTFT'), seconds(shown.ttft_seconds)],
    [
      t('TPS'),
      shown.tokens_per_second == null
        ? '—'
        : t('{{value}} tok/s', { value: shown.tokens_per_second.toFixed(1) }),
    ],
  ]
  return (
    <>
      {/* Each figure carries its own icon. Where the row is narrow the words
          drop away and the two icons stand for them: the slot this sits in is
          the container measured, and the full wording stays the name. */}
      <button
        ref={anchor}
        type="button"
        aria-expanded={open}
        aria-controls={id}
        aria-haspopup="dialog"
        aria-label={`${tokenFigure} ${t('tokens')}, ${t('Cache hit rate')} ${hitFigure}`}
        onClick={() => setOpen(!open)}
        className="inline-flex shrink-0 items-center gap-2.5 whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] tabular-nums text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--primary)] [@container(max-width:240px)]:gap-2 [@container(max-width:240px)]:px-2"
      >
        <span className="inline-flex items-center gap-1">
          <Coins size={12} strokeWidth={1.8} aria-hidden="true" />
          <span aria-hidden="true">{animatedTokenFigure}</span>
          <span className="[@container(max-width:240px)]:hidden">{t('tokens')}</span>
        </span>
        <span className="inline-flex items-center gap-1">
          <DatabaseZap size={12} strokeWidth={1.8} aria-hidden="true" />
          <span className="[@container(max-width:240px)]:hidden">{t('Cache hit rate')}</span>
          {hitFigure}
        </span>
        <ChevronDown
          size={12}
          aria-hidden="true"
          className={`-ml-1 transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open &&
        createPortal(
          <div
            ref={panel}
            id={id}
            role="dialog"
            aria-label={t('Token usage and performance')}
            tabIndex={-1}
            style={position}
            className="fixed z-[100] w-[272px] max-w-[calc(100vw-24px)] max-h-[calc(100dvh-24px)] overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-xs text-[var(--foreground)] shadow-lg outline-none"
          >
            <div
              className="mb-3 flex items-center gap-1"
              role="group"
              aria-label={t('Statistics scope')}
            >
              {(['turn', 'session'] as const).map(value => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={scope === value}
                  onClick={() => {
                    setScope(value)
                  }}
                  className={`flex-1 rounded-md px-2 py-1 text-[11px] transition-colors ${scope === value ? 'bg-[var(--muted)] font-medium' : 'text-[var(--muted-foreground)] hover:bg-muted/50'}`}
                >
                  {value === 'turn' ? t('This turn') : t('This session')}
                </button>
              ))}
              <button
                type="button"
                aria-label={t('Close')}
                onClick={() => {
                  setOpen(false)
                  anchor.current?.focus()
                }}
                className="ml-1 rounded p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
              >
                <X size={13} />
              </button>
            </div>
            <div className="mb-2 flex items-baseline justify-between border-b border-[var(--border)] pb-2">
              <span className="font-medium">{t('Total tokens')}</span>
              <span className="text-base font-semibold tabular-nums">
                {number(shown.total_tokens)}
              </span>
            </div>
            <dl className="space-y-1.5">
              {rows.map(([label, value]) => (
                <div key={label} className="flex items-baseline justify-between gap-4">
                  <dt className="text-[11px] leading-4 text-[var(--muted-foreground)]">{label}</dt>
                  <dd className="shrink-0 text-[11px] leading-4 font-medium tabular-nums">
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
            {shownCache.kind === 'cold_miss' ? (
              <p
                data-testid="usage-cold-cache-hint"
                className="mt-2.5 rounded-lg bg-muted/50 px-2.5 py-1.5 text-[11px] leading-relaxed text-[var(--muted-foreground)]"
              >
                {t('usage.coldCacheExplain')}
              </p>
            ) : null}
            {scope === 'turn' ? (
              <section
                aria-label={t('Requests in this turn')}
                className="mt-3 border-t border-[var(--border)] pt-3"
              >
                <h3 className="font-medium">{t('Requests in this turn')}</h3>
                {calls.length > 0 ? (
                  <>
                    <p className="mt-1 text-[11px] text-[var(--muted-foreground)]">
                      {t('Each row is one recorded request, including failures and retries.')}
                    </p>
                    <ol className="mt-2 space-y-3">
                      {calls.map((call, index) => (
                        <li key={call.call_id || index} className="min-w-0 space-y-1">
                          <p className="font-medium">
                            {t('Request {{number}}', { number: index + 1 })}
                          </p>
                          <p className="break-all">
                            {t('Request model')}: {call.model?.trim() || t('Model not recorded')}
                          </p>
                          <p className="break-all">
                            {t('Provider')}: {call.provider?.trim() || t('Provider not recorded')}
                          </p>
                          <p>
                            {t('Status')}: {requestStatus(call.status)}
                          </p>
                          <p className="text-[11px] text-[var(--muted-foreground)]">
                            {number(call.total_tokens)} {t('tokens')} ·{' '}
                            {call.estimated === true
                              ? t('Estimated tokens')
                              : call.estimated === false
                                ? t('Reported tokens')
                                : t('Token measurement not recorded')}
                          </p>
                        </li>
                      ))}
                    </ol>
                  </>
                ) : (
                  <p className="mt-1 text-[11px] text-[var(--muted-foreground)]">
                    {t('Request details were not recorded for this reply.')}
                  </p>
                )}
              </section>
            ) : null}
          </div>,
          document.body
        )}
    </>
  )
}
