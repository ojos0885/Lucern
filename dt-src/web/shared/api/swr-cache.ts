/**
 * Ultra-lightweight TanStack-Query-inspired client SWR + Optimistic Cache.
 *
 * Designed specifically for Next.js / Electron desktop navigation with zero
 * external bundle overhead:
 * - In-flight request deduplication (concurrent callers share one network call)
 * - Stale-While-Revalidate freshness window (instant 0ms route switches)
 * - Hover prefetching (`prefetchSwr`)
 * - Optimistic mutation with deterministic rollback on error
 */

export interface SwrEntry<T = unknown> {
  data: T | undefined;
  error: unknown;
  updatedAt: number;
  isFetching: boolean;
}

type Listener = () => void;

const EMPTY_ENTRY: SwrEntry<undefined> = Object.freeze({
  data: undefined,
  error: undefined,
  updatedAt: 0,
  isFetching: false,
});

const cache = new Map<string, SwrEntry<unknown>>();
const inflight = new Map<string, Promise<unknown>>();
const listeners = new Map<string, Set<Listener>>();

function emit(key: string): void {
  const subs = listeners.get(key);
  if (!subs) return;
  for (const fn of subs) {
    try {
      fn();
    } catch {
      // Ignore subscriber errors so cache integrity stays intact.
    }
  }
}

export function getSwrSnapshot<T>(key: string): SwrEntry<T> {
  const existing = cache.get(key);
  return (existing as SwrEntry<T> | undefined) ?? (EMPTY_ENTRY as SwrEntry<T>);
}

export function subscribeSwr(key: string, listener: Listener): () => void {
  let subs = listeners.get(key);
  if (!subs) {
    subs = new Set();
    listeners.set(key, subs);
  }
  subs.add(listener);
  return () => {
    const current = listeners.get(key);
    if (!current) return;
    current.delete(listener);
    if (current.size === 0) listeners.delete(key);
  };
}

export function setSwrData<T>(key: string, data: T): SwrEntry<T> {
  const next: SwrEntry<T> = {
    data,
    error: undefined,
    updatedAt: Date.now(),
    isFetching: false,
  };
  cache.set(key, next);
  emit(key);
  return next;
}

export function invalidateSwr(keyOrPrefix: string, options: { prefix?: boolean } = {}): void {
  if (options.prefix) {
    for (const key of cache.keys()) {
      if (key.startsWith(keyOrPrefix)) {
        const current = cache.get(key);
        if (current) {
          cache.set(key, { ...current, updatedAt: 0 });
          emit(key);
        }
      }
    }
    return;
  }
  const current = cache.get(keyOrPrefix);
  if (current) {
    cache.set(keyOrPrefix, { ...current, updatedAt: 0 });
    emit(keyOrPrefix);
  }
}

export function clearSwrCache(): void {
  const keys = Array.from(cache.keys());
  cache.clear();
  inflight.clear();
  for (const key of keys) emit(key);
}

/**
 * Fetch with Stale-While-Revalidate + in-flight promise deduplication.
 * When `fresh` cached data exists within `staleTimeMs`, resolves immediately
 * without hitting the network unless `force` is true.
 */
export async function swrQuery<T>(
  key: string,
  fetcher: () => Promise<T>,
  options: { staleTimeMs?: number; force?: boolean } = {},
): Promise<T> {
  const { staleTimeMs = 15_000, force = false } = options;
  const now = Date.now();
  const current = cache.get(key) as SwrEntry<T> | undefined;

  if (!force && current && current.data !== undefined && now - current.updatedAt < staleTimeMs) {
    return current.data;
  }

  const running = inflight.get(key) as Promise<T> | undefined;
  if (running) return running;

  cache.set(key, {
    data: current?.data,
    error: undefined,
    updatedAt: current?.updatedAt ?? 0,
    isFetching: true,
  });
  emit(key);

  const task = Promise.resolve()
    .then(fetcher)
    .then((result) => {
      cache.set(key, {
        data: result,
        error: undefined,
        updatedAt: Date.now(),
        isFetching: false,
      });
      emit(key);
      return result;
    })
    .catch((err) => {
      const latest = cache.get(key);
      cache.set(key, {
        data: latest?.data,
        error: err,
        updatedAt: latest?.updatedAt ?? 0,
        isFetching: false,
      });
      emit(key);
      throw err;
    })
    .finally(() => {
      inflight.delete(key);
    });

  inflight.set(key, task);
  return task;
}

/** Fire-and-forget hover/focus route prefetch that swallows network errors. */
export function prefetchSwr<T>(
  key: string,
  fetcher: () => Promise<T>,
  staleTimeMs = 20_000,
): void {
  void swrQuery(key, fetcher, { staleTimeMs }).catch(() => {});
}

/**
 * Applies an optimistic update to cached state immediately (0ms UI feedback),
 * commits asynchronously, and automatically rolls back to the prior snapshot
 * if the server rejects the mutation.
 */
export async function mutateSwrOptimistic<T, R = T>(
  key: string,
  optimisticUpdater: (prev: T | undefined) => T,
  commit: () => Promise<R>,
  reconcile?: (serverResult: R, optimistic: T) => T,
): Promise<R> {
  const prior = cache.get(key) as SwrEntry<T> | undefined;
  const optimisticData = optimisticUpdater(prior?.data);
  cache.set(key, {
    data: optimisticData,
    error: undefined,
    updatedAt: Date.now(),
    isFetching: true,
  });
  emit(key);

  try {
    const serverResult = await commit();
    const settled = reconcile
      ? reconcile(serverResult, optimisticData)
      : (serverResult as unknown as T);
    cache.set(key, {
      data: settled,
      error: undefined,
      updatedAt: Date.now(),
      isFetching: false,
    });
    emit(key);
    return serverResult;
  } catch (err) {
    if (prior) {
      cache.set(key, { ...prior, error: err, isFetching: false });
    } else {
      cache.delete(key);
    }
    emit(key);
    throw err;
  }
}
