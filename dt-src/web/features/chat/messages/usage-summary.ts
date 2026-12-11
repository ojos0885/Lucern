import type { StreamEvent } from '@/features/chat/model/protocol'

export interface UsageSummary {
  total_tokens?: number
  prompt_tokens?: number
  completion_tokens?: number
  cache_read_input_tokens?: number
  cache_creation_input_tokens?: number
  reasoning_tokens?: number
  reasoning_reported_calls?: number
  total_calls?: number
  cache_write_reported_calls?: number
  cache_reported_calls?: number
  cache_input_tokens?: number
  cache_hit_rate?: number | null
  cache_status?: 'hit' | 'cold_start' | 'miss' | 'unsupported' | null
  implicit_cache_supported?: boolean | null
  ttft_seconds?: number | null
  ttft_calls?: number
  duration_seconds?: number
  generation_seconds?: number | null
  timed_completion_tokens?: number
  tokens_per_second?: number | null
  estimated_calls?: number
  call_details?: CallUsage[]
}
export interface CallUsage extends UsageSummary {
  call_id?: string
  model?: string
  provider?: string
  estimated?: boolean
  status?: string
}

export type CacheDisplayKind = 'hit' | 'cold_miss' | 'unsupported'
export interface CacheDisplayState {
  kind: CacheDisplayKind
  ratePercent: number | null
}

export function resolveCacheDisplay(
  input?: {
    cache_hit_rate?: number | null
    cache_reported_calls?: number | null
    cache_read_input_tokens?: number | null
    cache_status?: string | null
    implicit_cache_supported?: boolean | null
  } | null
): CacheDisplayState {
  if (!input) return { kind: 'unsupported', ratePercent: null }
  if (typeof input.cache_hit_rate === 'number' && input.cache_hit_rate > 0) {
    return { kind: 'hit', ratePercent: input.cache_hit_rate * 100 }
  }
  if (input.cache_status === 'unsupported') {
    return { kind: 'unsupported', ratePercent: null }
  }
  if (
    ((input.cache_reported_calls ?? 0) > 0 && input.cache_hit_rate === 0) ||
    input.cache_status === 'cold_start' ||
    input.cache_status === 'miss' ||
    (input.implicit_cache_supported === true &&
      (input.cache_hit_rate === 0 || input.cache_hit_rate == null))
  ) {
    return { kind: 'cold_miss', ratePercent: 0 }
  }
  return { kind: 'unsupported', ratePercent: null }
}

export function combineUsage(summaries: UsageSummary[]): UsageSummary {
  const sum = (key: keyof UsageSummary) =>
    summaries.reduce((n, s) => n + (typeof s[key] === 'number' ? (s[key] as number) : 0), 0)
  const cacheInput = sum('cache_input_tokens')
  const cacheRead = sum('cache_read_input_tokens')
  const ttftCalls = sum('ttft_calls')
  const generation = sum('generation_seconds')
  const hasReasoning = summaries.some(
    s =>
      typeof s.reasoning_tokens === 'number' ||
      Boolean(s.call_details?.some(c => typeof c.reasoning_tokens === 'number'))
  )
  const reasoningTokens = summaries.reduce(
    (n, s) =>
      n +
      (typeof s.reasoning_tokens === 'number'
        ? s.reasoning_tokens
        : (s.call_details?.reduce(
            (cn, c) => cn + (typeof c.reasoning_tokens === 'number' ? c.reasoning_tokens : 0),
            0
          ) ?? 0)),
    0
  )
  const implicitSupported = summaries.some(s => s.implicit_cache_supported === true)
    ? true
    : summaries.some(s => s.implicit_cache_supported === false)
      ? false
      : undefined
  const hasReportedZeroCacheHit = summaries.some(
    s =>
      s.cache_hit_rate === 0 &&
      s.cache_status !== 'unsupported' &&
      s.implicit_cache_supported !== false &&
      ((s.cache_reported_calls ?? 0) > 0 ||
        s.cache_status === 'cold_start' ||
        s.cache_status === 'miss' ||
        s.implicit_cache_supported === true)
  )
  const cacheHitRate = cacheInput
    ? cacheRead / cacheInput
    : hasReportedZeroCacheHit
      ? 0
      : null
  const cacheStatus =
    cacheHitRate != null && cacheHitRate > 0
      ? 'hit'
      : hasReportedZeroCacheHit ||
          (cacheHitRate === 0 && sum('cache_reported_calls') > 0) ||
          summaries.some(s => s.cache_status === 'cold_start' || s.cache_status === 'miss')
        ? 'cold_start'
        : summaries.some(s => s.cache_status === 'unsupported')
          ? 'unsupported'
          : undefined
  return {
    total_tokens: sum('total_tokens'),
    prompt_tokens: sum('prompt_tokens'),
    completion_tokens: sum('completion_tokens'),
    total_calls: sum('total_calls'),
    cache_read_input_tokens: cacheRead,
    cache_creation_input_tokens: sum('cache_creation_input_tokens'),
    reasoning_tokens: hasReasoning ? reasoningTokens : undefined,
    cache_input_tokens: cacheInput,
    cache_reported_calls: sum('cache_reported_calls'),
    cache_write_reported_calls: summaries.reduce(
      (n, s) =>
        n +
        (s.cache_write_reported_calls ??
          s.call_details?.filter(c => c.cache_creation_input_tokens != null).length ??
          0),
      0
    ),
    cache_hit_rate: cacheHitRate,
    ...(cacheStatus ? { cache_status: cacheStatus } : {}),
    ...(implicitSupported !== undefined ? { implicit_cache_supported: implicitSupported } : {}),
    ttft_calls: ttftCalls,
    ttft_seconds: ttftCalls
      ? summaries.reduce((n, s) => n + (s.ttft_seconds ?? 0) * (s.ttft_calls ?? 0), 0) / ttftCalls
      : null,
    duration_seconds: sum('duration_seconds'),
    generation_seconds: generation,
    timed_completion_tokens: sum('timed_completion_tokens'),
    tokens_per_second: generation ? sum('timed_completion_tokens') / generation : null,
    estimated_calls: sum('estimated_calls'),
    call_details: summaries.flatMap(s => s.call_details ?? []),
  }
}

/** Results are snapshots; DONE supersedes them. Research bubbles may contain
 * multiple backend turns, each delimited by its own DONE. */
export function messageUsage(events?: StreamEvent[]): UsageSummary | null {
  const turns: UsageSummary[] = []
  let pending: UsageSummary | null = null
  for (const event of events ?? []) {
    const meta = event.metadata as Record<string, unknown> | undefined
    if (event.type === 'result') {
      const payload = meta?.metadata as Record<string, unknown> | undefined
      const value = payload?.usage_summary ?? payload?.cost_summary
      if (value && typeof value === 'object') pending = value as UsageSummary
    }
    if (event.type === 'done') {
      const value = meta?.usage_summary as UsageSummary | undefined
      if (value || pending) turns.push(value || pending!)
      pending = null
    }
  }
  if (pending) turns.push(pending)
  return turns.length ? combineUsage(turns) : null
}

/** Prefix totals on the visible branch, including this reply but never later replies. */
export function cumulativeMessageUsage(
  messages: { role: string; events?: StreamEvent[] }[]
): UsageSummary[] {
  let running: UsageSummary = {}
  return messages.map(message => {
    const usage = message.role === 'assistant' ? messageUsage(message.events) : null
    if (usage) running = { ...combineUsage([running, usage]), call_details: [] }
    return running
  })
}
