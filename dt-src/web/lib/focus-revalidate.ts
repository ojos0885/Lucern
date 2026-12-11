"use client";

/**
 * R73 P4-1: Shared focus / visibility revalidation governor & in-flight fetch deduplicator.
 *
 * Prevents Alt-Tab storms (where `visibilitychange` + `focus` fire back-to-back across 8-12
 * mounted listeners) by:
 * 1. Registering a single global `focus` + `visibilitychange` listener while subscribers exist.
 * 2. Batching rapid focus/visibility bursts within 300ms into a single tick.
 * 3. Enforcing a per-key cooldown (default 60s) and skipping when `document.hidden`.
 * 4. Deduplicating concurrent in-flight promises per key.
 */

export interface FocusRevalidateOptions {
  /** Minimum milliseconds between revalidations for the same key (default 60s). */
  cooldownMs?: number;
  /** Optional predicate; if it returns false the revalidation is skipped (e.g. SSE already OPEN). */
  when?: () => boolean;
}

interface Entry {
  key: string;
  callback: () => void | Promise<unknown>;
  cooldownMs: number;
  when?: () => boolean;
}

const DEFAULT_BATCH_MS = 300;
const DEFAULT_COOLDOWN_MS = 60_000;

const entries = new Set<Entry>();
const lastRunAt = new Map<string, number>();
const inFlightFocus = new Map<string, Promise<unknown>>();
let batchTimer: ReturnType<typeof setTimeout> | null = null;
let listenersAttached = false;

function runDueEntries(): void {
  if (typeof document !== "undefined" && document.hidden) return;
  const now = Date.now();
  const dispatchedKeys = new Set<string>();
  for (const entry of [...entries]) {
    if (dispatchedKeys.has(entry.key)) continue;
    if (entry.when && !entry.when()) continue;
    if (inFlightFocus.has(entry.key)) continue;
    const prev = lastRunAt.get(entry.key) ?? 0;
    if (now - prev < entry.cooldownMs) continue;

    dispatchedKeys.add(entry.key);
    lastRunAt.set(entry.key, now);
    try {
      const result = entry.callback();
      if (result && typeof (result as Promise<unknown>).then === "function") {
        const promise = Promise.resolve(result).finally(() => {
          if (inFlightFocus.get(entry.key) === promise) {
            inFlightFocus.delete(entry.key);
          }
        });
        inFlightFocus.set(entry.key, promise);
      }
    } catch {
      // Individual subscriber errors must never break the batch.
    }
  }
}

function scheduleBatch(): void {
  if (typeof document !== "undefined" && document.hidden) return;
  if (batchTimer !== null) return;
  batchTimer = setTimeout(() => {
    batchTimer = null;
    runDueEntries();
  }, DEFAULT_BATCH_MS);
}

function attachGlobalListeners(): void {
  if (listenersAttached || typeof window === "undefined") return;
  listenersAttached = true;
  window.addEventListener("focus", scheduleBatch);
  document.addEventListener("visibilitychange", scheduleBatch);
}

function detachGlobalListenersIfEmpty(): void {
  if (!listenersAttached || entries.size > 0 || typeof window === "undefined") return;
  listenersAttached = false;
  window.removeEventListener("focus", scheduleBatch);
  document.removeEventListener("visibilitychange", scheduleBatch);
  if (batchTimer !== null) {
    clearTimeout(batchTimer);
    batchTimer = null;
  }
}

/**
 * Mark `key` as freshly fetched (e.g. right after initial mount load) so an immediate Alt-Tab
 * within the cooldown window skips redundant refetches.
 */
export function markFocusRevalidated(key: string, at: number = Date.now()): void {
  lastRunAt.set(key, at);
}

export function subscribeFocusRevalidate(
  key: string,
  callback: () => void | Promise<unknown>,
  options: FocusRevalidateOptions = {},
): () => void {
  const entry: Entry = {
    key,
    callback,
    cooldownMs: options.cooldownMs ?? DEFAULT_COOLDOWN_MS,
    when: options.when,
  };
  if (!lastRunAt.has(key)) {
    lastRunAt.set(key, Date.now());
  }
  entries.add(entry);
  attachGlobalListeners();
  return () => {
    entries.delete(entry);
    detachGlobalListenersIfEmpty();
  };
}

// ── Short-TTL + In-Flight Fetch Deduplicator ───────────────────────────────

interface CachedFetch {
  expiresAt: number;
  value: unknown;
}

const inflightFetches = new Map<string, Promise<unknown>>();
const fetchCache = new Map<string, CachedFetch>();

/**
 * Deduplicate concurrent requests for the same key and serve a short TTL cache (default 5s)
 * so multiple mounted widgets (e.g. TodayReviewCard + PracticeReminderRuntime + ReviewHome)
 * collapse into 1 HTTP request.
 */
export function dedupedFetch<T>(
  key: string,
  fetcher: () => Promise<T>,
  ttlMs: number = 5_000,
): Promise<T> {
  const now = Date.now();
  const cached = fetchCache.get(key);
  if (cached && cached.expiresAt > now) {
    return Promise.resolve(cached.value as T);
  }
  const existing = inflightFetches.get(key);
  if (existing) {
    return existing as Promise<T>;
  }
  const promise = fetcher()
    .then((value) => {
      if (ttlMs > 0) {
        fetchCache.set(key, { expiresAt: Date.now() + ttlMs, value });
      }
      return value;
    })
    .finally(() => {
      if (inflightFetches.get(key) === promise) {
        inflightFetches.delete(key);
      }
    });
  inflightFetches.set(key, promise);
  return promise;
}

export function invalidateDedupedFetch(prefix?: string): void {
  if (!prefix) {
    fetchCache.clear();
    return;
  }
  for (const key of [...fetchCache.keys()]) {
    if (key.startsWith(prefix)) fetchCache.delete(key);
  }
}

// R73 P4-1 Gate B: Clear short-TTL fetch caches immediately on account or workspace switch
// so data never bleeds across tenant or workspace boundaries.
if (typeof window !== "undefined") {
  const clearAllCaches = () => {
    fetchCache.clear();
    inflightFetches.clear();
  };
  window.addEventListener("deeptutor:recovery-principal-changed", clearAllCaches);
  window.addEventListener("deeptutor:before-workspace-switch", clearAllCaches);
}

/** Test-only reset helper. */
export function resetFocusRevalidateForTest(): void {
  entries.clear();
  lastRunAt.clear();
  inFlightFocus.clear();
  inflightFetches.clear();
  fetchCache.clear();
  detachGlobalListenersIfEmpty();
}
