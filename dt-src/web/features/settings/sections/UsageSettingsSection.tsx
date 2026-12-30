'use client'

import { useEffect, useState } from 'react'
import { ChevronDown, ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react'
import { useRouter, useSearchParams } from 'next/navigation'
import { useTranslation } from 'react-i18next'
import { SettingsPageHeader } from '@/components/settings/shared'
import { fetchUsageStatistics, usageYear, type UsageStatistics } from '@/lib/usage-statistics'
import UsageActivity from '../components/UsageActivity'
import { isApiError } from '@/shared/api/errors'
import LearningBilling from '@/components/settings/LearningBilling'
import StudyDuration from '@/components/settings/StudyDuration'
import { resolveCacheDisplay } from '@/features/chat/messages/usage-summary'
import { useDataSaverMode, writeDataSaverMode } from '@/shared/storage/data-saver'
import {
  readTokenTelemetryPreference,
  TokenSavingsTrustPill,
  writeTokenTelemetryPreference,
} from '@/shared/ui/TokenSavingsTrustPill'

type UsageMetricsExt = {
  reasoning_tokens?: number | null
  cache_status?: string | null
  implicit_cache_supported?: boolean | null
}

export default function UsageSettingsSection() {
  const { t, i18n } = useTranslation()
  const router = useRouter()
  const search = useSearchParams()
  const currentYear = new Date().getFullYear()
  const dataSaverMode = useDataSaverMode()
  const [showLearningTokenPill, setShowLearningTokenPill] = useState(() =>
    readTokenTelemetryPreference(),
  )
  const year = usageYear(search.get('year'), currentYear)
  const [snapshot, setSnapshot] = useState<{
    key: string
    data: UsageStatistics | null
    error: string | null
  } | null>(null)
  const [revision, setRevision] = useState(0)
  const requestKey = `${year}:${revision}`
  const data = snapshot?.data
  const loading = snapshot?.key !== requestKey
  const error = !loading && Boolean(snapshot?.error)
  useEffect(() => {
    const controller = new AbortController()
    fetchUsageStatistics(year, controller.signal)
      .then(value => {
        if (!controller.signal.aborted) setSnapshot({ key: requestKey, data: value, error: null })
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted)
          setSnapshot(previous => ({
            key: requestKey,
            data: previous?.data ?? null,
            error: failure instanceof Error
              ? `${failure.message}${isApiError(failure) && failure.status ? ` (HTTP ${failure.status})` : ''}`
              : 'Unable to load usage statistics.',
          }))
      })
    return () => controller.abort()
  }, [year, requestKey])
  const changeYear = (next: number) => {
    const query = new URLSearchParams(search.toString())
    query.set('year', String(next))
    router.push(`/settings/usage?${query}`, { scroll: false })
  }
  const n = (value?: number | null) => (value == null ? '—' : value.toLocaleString(i18n.language))
  const formatCacheText = (metrics?: (UsageMetricsExt & {
    cache_hit_rate?: number | null
    cache_reported_calls?: number | null
    cache_read_input_tokens?: number | null
  }) | null) => {
    const cache = resolveCacheDisplay(metrics)
    if (cache.kind === 'hit' && cache.ratePercent != null) {
      return `${cache.ratePercent.toFixed(1)}%`
    }
    if (cache.kind === 'cold_miss') {
      return t('usage.coldCacheInline', { defaultValue: '0% · Cold miss' })
    }
    return '—'
  }
  const visible = data?.year === year ? data : null
  const stats = visible?.totals
  const statsExt = stats as (typeof stats & UsageMetricsExt) | undefined
  const statsReasoning = statsExt?.reasoning_tokens
  const statsCache = resolveCacheDisplay(statsExt)
  const models = visible?.models.filter(model => model.model) ?? []
  const historical = visible?.models.filter(model => !model.model) ?? []
  const todayKey = (() => {
    const now = new Date()
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
  })()
  const todayUsage =
    visible && year === currentYear
      ? (visible.days.find(day => day.date === todayKey) ?? {
          date: todayKey,
          total_tokens: 0,
          total_calls: 0,
          turns: 0,
          tracked_turns: 0,
        })
      : null
  return (
    <div>
      <SettingsPageHeader
        title={t('Usage statistics')}
        description={t('Model usage across conversations, personalized learning, and background tasks.')}
      />
      <div className="mb-6 flex items-center justify-between gap-3">
        <div className="inline-flex items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] px-1.5 py-1">
          <button
            type="button"
            aria-label={t('Previous year')}
            disabled={year <= 1970}
            onClick={() => changeYear(year - 1)}
            className="rounded-md p-1.5 hover:bg-[var(--muted)] disabled:opacity-30"
          >
            <ChevronLeft size={15} />
          </button>
          <span className="min-w-12 text-center text-sm font-medium tabular-nums">{year}</span>
          <button
            type="button"
            aria-label={t('Next year')}
            disabled={year >= currentYear}
            onClick={() => changeYear(year + 1)}
            className="rounded-md p-1.5 hover:bg-[var(--muted)] disabled:opacity-30"
          >
            <ChevronRight size={15} />
          </button>
        </div>
        <button
          type="button"
          aria-label={t('Refresh usage')}
          disabled={loading}
          onClick={() => setRevision(value => value + 1)}
          className="rounded-lg p-2 text-[var(--muted-foreground)] hover:bg-[var(--muted)] disabled:opacity-40"
        >
          <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
        </button>
      </div>
      <div
        data-testid="usage-byok-data-saver-bar"
        className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-3 text-xs"
      >
        <div className="space-y-0.5">
          <div className="font-medium text-foreground">{t('dataSaver.toggleTitle')}</div>
          <p className="text-muted-foreground">{t('dataSaver.toggleDescription')}</p>
          {todayUsage && (
            <p
              data-testid="usage-today-summary"
              className="tabular-nums text-muted-foreground"
            >
              {t('dataSaver.todayUsageCompact', {
                tokens: n(todayUsage.total_tokens),
                calls: n(todayUsage.total_calls),
              })}
            </p>
          )}
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={dataSaverMode}
          data-testid="usage-data-saver-toggle"
          onClick={() => writeDataSaverMode(!dataSaverMode)}
          className={`shrink-0 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
            dataSaverMode
              ? 'border-primary bg-primary text-primary-foreground'
              : 'border-border bg-background text-foreground hover:bg-muted'
          }`}
        >
          {dataSaverMode ? t('dataSaver.enabledState') : t('dataSaver.disabledState')}
        </button>
      </div>
      <div
        data-testid="usage-token-pill-setting"
        className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3"
      >
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-sm font-medium text-[var(--foreground)]">
              {t('usage.learningTokenPillTitle', {
                defaultValue: '在学习区显示省流提示',
              })}
            </p>
            <TokenSavingsTrustPill
              surface="settings"
              mode="local_zero_token"
              engineLabel="SymPy"
            />
          </div>
          <p className="text-xs text-[var(--muted-foreground)]">
            {t('usage.learningTokenPillDesc', {
              defaultValue: '默认在白板与对话中隐藏技术统计，仅在此处或开启后可见。',
            })}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={showLearningTokenPill}
          data-testid="usage-token-pill-toggle"
          onClick={() => {
            const next = !showLearningTokenPill
            setShowLearningTokenPill(next)
            writeTokenTelemetryPreference(next)
          }}
          className={`shrink-0 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
            showLearningTokenPill
              ? 'border-primary bg-primary text-primary-foreground'
              : 'border-border bg-background text-foreground hover:bg-muted'
          }`}
        >
          {showLearningTokenPill ? t('dataSaver.enabledState') : t('dataSaver.disabledState')}
        </button>
      </div>
      {error && (
        <div
          role="alert"
          className="mb-5 flex items-center justify-between rounded-lg bg-destructive/5 px-3 py-2 text-xs text-[var(--destructive)]"
        >
          <span>
            {t('Unable to load usage statistics.')}
            {snapshot?.error && <span className="mt-1 block break-words">{t(snapshot.error)}</span>}
          </span>
          <button
            type="button"
            onClick={() => setRevision(value => value + 1)}
            className="px-2 py-1 font-medium"
          >
            {t('Retry')}
          </button>
        </div>
      )}
      {loading && !visible && (
        <div role="status" className="py-16 text-center text-sm text-[var(--muted-foreground)]">
          {t('Loading usage…')}
        </div>
      )}
      {visible && (
        <div className="space-y-6" aria-busy={loading}>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
              <dt className="mb-1 text-xs text-[var(--muted-foreground)]">{t('Total tokens')}</dt>
              <dd className="text-xl font-semibold tracking-tight tabular-nums">
                {visible.tracked_turns ? n(stats?.total_tokens) : '—'}
              </dd>
            </div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
              <dt className="mb-1 text-xs text-[var(--muted-foreground)]">{t('Input tokens')}</dt>
              <dd className="text-xl font-semibold tracking-tight tabular-nums">
                {visible.tracked_turns ? n(stats?.prompt_tokens) : '—'}
              </dd>
            </div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
              <dt className="mb-1 text-xs text-[var(--muted-foreground)]">{t('Output tokens')}</dt>
              <dd className="text-xl font-semibold tracking-tight tabular-nums">
                {visible.tracked_turns ? n(stats?.completion_tokens) : '—'}
              </dd>
              {visible.tracked_turns && statsReasoning != null && (
                <p
                  data-testid="usage-summary-reasoning"
                  className="mt-1 text-xs text-[var(--muted-foreground)] tabular-nums"
                >
                  {t('usage.includingReasoning', {
                    defaultValue: 'incl. {{tokens}} reasoning',
                    tokens: n(statsReasoning),
                  })}
                </p>
              )}
            </div>
            <div
              className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
              title={
                statsCache.kind === 'unsupported'
                  ? t('usage.cacheUnsupportedTooltip', {
                      defaultValue: 'This model channel does not report prefix cache hits',
                    })
                  : undefined
              }
            >
              <dt className="mb-1 text-xs text-[var(--muted-foreground)]">{t('Cache hit rate')}</dt>
              <dd
                data-testid="usage-summary-cache-rate"
                className="text-xl font-semibold tracking-tight tabular-nums"
              >
                {statsCache.kind === 'hit' && statsCache.ratePercent != null
                  ? `${statsCache.ratePercent.toFixed(1)}%`
                  : statsCache.kind === 'cold_miss'
                    ? '0%'
                    : '—'}
              </dd>
              {statsCache.kind === 'cold_miss' && (
                <p
                  data-testid="usage-summary-cold-cache"
                  className="mt-1 text-xs text-[var(--muted-foreground)]"
                >
                  {t('usage.coldCacheInline', { defaultValue: '0% · Cold miss' })}
                </p>
              )}
            </div>
          </dl>
          <UsageActivity
            key={year}
            days={visible.days}
            year={year}
            activeDays={visible.active_days}
            turns={visible.turns}
          />
          <section aria-label={t('Usage by model')}>
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-sm font-medium">{t('Usage by model')}</h2>
              <span className="text-xs text-[var(--muted-foreground)]">
                {t('{{calls}} LLM calls · {{sessions}} sessions', {
                  calls: n(stats?.total_calls),
                  sessions: n(visible.sessions),
                })}
              </span>
            </div>
            {models.length ? (
              <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
                <table className="w-full min-w-[720px] text-xs tabular-nums">
                  <thead>
                    <tr className="border-b border-[var(--border)] bg-muted/40 text-[11px] text-[var(--muted-foreground)]">
                      {[
                        t('Model'),
                        t('Total tokens'),
                        t('Input tokens'),
                        t('Output tokens'),
                        t('Reasoning tokens'),
                        t('Cache hit rate'),
                        t('LLM calls'),
                        t('TTFT'),
                        t('TPS'),
                      ].map((label, index) => (
                        <th
                          key={label}
                          scope="col"
                          className={`px-3 py-3 font-medium ${index ? 'text-right' : 'text-left'}`}
                        >
                          {label}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {models.map(model => {
                      const modelExt = model as typeof model & UsageMetricsExt
                      return (
                      <tr
                        key={JSON.stringify([model.provider, model.model])}
                        className="border-b border-border/60 last:border-0 hover:bg-muted/30"
                      >
                        <th
                          scope="row"
                          className="max-w-[220px] break-words px-3 py-3 text-left font-medium"
                        >
                          <span className="block">{model.model}</span>
                          {model.provider && (
                            <span className="mt-1 block text-xs font-normal text-[var(--muted-foreground)]">
                              {model.provider}
                            </span>
                          )}
                        </th>
                        <td className="px-3 py-3 text-right font-medium">
                          {n(model.total_tokens)}
                        </td>
                        <td className="px-3 py-3 text-right">{n(model.prompt_tokens)}</td>
                        <td className="px-3 py-3 text-right">{n(model.completion_tokens)}</td>
                        <td className="px-3 py-3 text-right">{n(modelExt.reasoning_tokens)}</td>
                        <td className="px-3 py-3 text-right">{formatCacheText(modelExt)}</td>
                        <td className="px-3 py-3 text-right">{n(model.total_calls)}</td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {model.ttft_seconds == null
                            ? '—'
                            : t('{{value}} s', { value: model.ttft_seconds.toFixed(2) })}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {model.tokens_per_second == null
                            ? '—'
                            : t('{{value}} tok/s', { value: model.tokens_per_second.toFixed(1) })}
                        </td>
                      </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-[var(--border)] px-5 py-10 text-center text-sm text-[var(--muted-foreground)]">
                {t('No recorded model usage for this year.')}
              </div>
            )}
            {historical.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
                <span>{t('Historical usage without recoverable model details')}</span>
                <span className="tabular-nums">{n(historical.reduce((sum, model) => sum + model.total_tokens, 0))} {t('tokens')}</span>
              </div>
            )}
          </section>
        </div>
      )}

      <details className="group mt-8 rounded-2xl border border-[var(--border)] bg-[var(--card)] px-5 py-4">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 rounded-md text-sm font-semibold text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">
          <div>
            <span>{t('Cost estimates, study duration & monthly bill')}</span>
            <span className="ml-2 text-xs font-normal text-[var(--muted-foreground)]">
              {t('Compare price snapshots, budget reminders, and call-by-call billing')}
            </span>
          </div>
          <ChevronDown
            size={16}
            className="shrink-0 text-[var(--muted-foreground)] transition-transform group-open:rotate-180"
          />
        </summary>
        <div className="mt-5 border-t border-border/60 pt-5">
          <StudyDuration />
          <LearningBilling />
        </div>
      </details>
    </div>
  )
}
