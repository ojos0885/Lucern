"use client";

import { useEffect, useRef, useState } from "react";
import {
  getPracticeQuestion,
  listPracticeAppeals,
  type PracticeQuestion,
} from "@/lib/practice-api";
import {
  invalidateClientCache,
  readClientCache,
  withClientCache,
} from "@/lib/client-cache";

const PREFETCH_QUESTION_PREFIX = "practice:prefetch-question:";
const PREFETCH_APPEALS_PREFIX = "practice:prefetch-appeals:";
const PREFETCH_TTL_MS = 60_000;

export interface UseNextCardPrefetchOptions {
  queueIds: readonly number[];
  currentIndex: number;
  workspaceId?: string;
  enabled?: boolean;
  lookahead?: number;
  includeAppeals?: boolean;
  resolveWorkspaceId?: (entryId: number, index: number) => string | undefined;
  prefetchQuestion?: (
    entryId: number,
    workspaceId?: string,
    signal?: AbortSignal,
  ) => Promise<PracticeQuestion>;
  prefetchAppeals?: (
    entryId: number,
    workspaceId?: string,
    signal?: AbortSignal,
  ) => Promise<unknown>;
}

export interface UseNextCardPrefetchResult {
  prefetchedIds: number[];
  isPrefetching: boolean;
}

function prefetchCacheScope(workspaceId?: string): string {
  return `ws=${workspaceId ?? ""}`;
}

export function prefetchedQuestionCacheKey(entryId: number): string {
  return `${PREFETCH_QUESTION_PREFIX}${entryId}`;
}

export function prefetchedAppealsCacheKey(entryId: number): string {
  return `${PREFETCH_APPEALS_PREFIX}${entryId}`;
}

export function readPrefetchedPracticeQuestion(
  entryId: number,
  workspaceId?: string,
): PracticeQuestion | undefined {
  if (!Number.isFinite(entryId) || entryId <= 0) return undefined;
  return readClientCache<PracticeQuestion>(prefetchedQuestionCacheKey(entryId), {
    scope: prefetchCacheScope(workspaceId),
  });
}

export function readPrefetchedPracticeAppeals(
  entryId: number,
  workspaceId?: string,
): unknown[] | undefined {
  if (!Number.isFinite(entryId) || entryId <= 0) return undefined;
  return readClientCache<unknown[]>(prefetchedAppealsCacheKey(entryId), {
    scope: prefetchCacheScope(workspaceId),
  });
}

export function clearNextCardPrefetchCache(): void {
  invalidateClientCache(PREFETCH_QUESTION_PREFIX);
  invalidateClientCache(PREFETCH_APPEALS_PREFIX);
}

export function invalidatePrefetchedCard(
  entryId: number,
  workspaceId?: string,
): void {
  if (!Number.isFinite(entryId) || entryId <= 0) return;
  const scope = prefetchCacheScope(workspaceId);
  invalidateClientCache(`${prefetchedQuestionCacheKey(entryId)}:${scope}`);
  invalidateClientCache(`${prefetchedAppealsCacheKey(entryId)}:${scope}`);
}

function scheduleIdlePrefetch(task: () => void): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }
  const win = window as Window & {
    requestIdleCallback?: (
      cb: () => void,
      opts?: { timeout?: number },
    ) => number;
    cancelIdleCallback?: (id: number) => void;
  };
  if (typeof win.requestIdleCallback === "function") {
    const idleId = win.requestIdleCallback(task, { timeout: 250 });
    return () => {
      win.cancelIdleCallback?.(idleId);
    };
  }
  const timer = window.setTimeout(task, 0);
  return () => {
    window.clearTimeout(timer);
  };
}

export function practicePrefetchQueue(
  items: readonly { kind: string; id: string; content_workspace_id?: string | null }[],
  scope: string,
) {
  const ids: number[] = [];
  const workspaces: string[] = [];
  const seen = new Set<string>();
  for (const item of items) {
    if (item.kind !== "practice") continue;
    const id = Number(String(item.id).replace(/^(?:practice|entry)[:_-]/, ""));
    const ws = item.content_workspace_id?.trim() || scope.trim();
    if (!Number.isSafeInteger(id) || id <= 0 || !ws || ws === "*") continue;
    const key = JSON.stringify([ws, id]);
    if (seen.has(key)) continue;
    seen.add(key);
    ids.push(id);
    workspaces.push(ws);
  }
  return { ids, workspaces };
}

export function useNextCardPrefetch({
  queueIds,
  currentIndex,
  workspaceId,
  enabled = true,
  lookahead = 2,
  includeAppeals = true,
  resolveWorkspaceId,
  prefetchQuestion,
  prefetchAppeals,
}: UseNextCardPrefetchOptions): UseNextCardPrefetchResult {
  const [prefetchedIds, setPrefetchedIds] = useState<number[]>([]);
  const [isPrefetching, setIsPrefetching] = useState(false);

  const inFlightRef = useRef<Set<string>>(new Set());
  const abortRef = useRef<AbortController | null>(null);
  const resolveWsRef = useRef(resolveWorkspaceId);
  const fetchQuestionRef = useRef(prefetchQuestion);
  const fetchAppealsRef = useRef(prefetchAppeals);

  resolveWsRef.current = resolveWorkspaceId;
  fetchQuestionRef.current = prefetchQuestion;
  fetchAppealsRef.current = prefetchAppeals;

  const queueSignature = JSON.stringify(
    queueIds.map((id, index) => [id, resolveWorkspaceId?.(id, index) ?? workspaceId]),
  );
  const clampedLookahead = Math.max(1, Math.min(3, Math.floor(lookahead || 2)));

  useEffect(() => {
    abortRef.current?.abort();
    inFlightRef.current.clear();
    setPrefetchedIds([]);
    setIsPrefetching(false);
  }, [queueSignature, workspaceId]);

  useEffect(() => {
    if (!enabled || queueIds.length === 0) {
      abortRef.current?.abort();
      setIsPrefetching(false);
      return;
    }

    const startIdx = Math.max(0, currentIndex + 1);
    const endIdx = Math.min(queueIds.length, startIdx + clampedLookahead);
    const targets: Array<{ id: number; ws: string | undefined }> = [];
    for (let idx = startIdx; idx < endIdx; idx += 1) {
      const id = queueIds[idx];
      if (!Number.isInteger(id) || id <= 0) continue;
      const ws = resolveWsRef.current
        ? resolveWsRef.current(id, idx)
        : workspaceId;
      targets.push({ id, ws });
    }

    if (targets.length === 0) {
      setIsPrefetching(false);
      return;
    }

    const controller = new AbortController();
    abortRef.current?.abort();
    abortRef.current = controller;

    let cancelled = false;
    const cancelIdle = scheduleIdlePrefetch(() => {
      if (cancelled || controller.signal.aborted) return;

      const questionFetcher =
        fetchQuestionRef.current ??
        ((entryId: number, ws?: string) => getPracticeQuestion(entryId, ws));
      const appealsFetcher =
        fetchAppealsRef.current ??
        ((entryId: number, ws?: string) => listPracticeAppeals(entryId, ws));

      const pendingRuns: Array<Promise<void>> = [];

      for (const { id, ws } of targets) {
        const dedupeKey = `${ws ?? ""}:${id}`;
        const scope = prefetchCacheScope(ws);
        const alreadyCached = Boolean(
          readClientCache<PracticeQuestion>(prefetchedQuestionCacheKey(id), {
            scope,
          }),
        );
        if (alreadyCached) {
          setPrefetchedIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
          continue;
        }
        if (inFlightRef.current.has(dedupeKey)) continue;

        inFlightRef.current.add(dedupeKey);
        const run = (async () => {
          try {
            if (controller.signal.aborted || cancelled) return;
            await withClientCache(
              prefetchedQuestionCacheKey(id),
              async () => {
                const res = await questionFetcher(id, ws, controller.signal);
                if (controller.signal.aborted) {
                  throw new DOMException("Prefetch aborted", "AbortError");
                }
                return res;
              },
              { ttlMs: PREFETCH_TTL_MS, scope },
            );
            if (!controller.signal.aborted && !cancelled && includeAppeals) {
              void withClientCache(
                prefetchedAppealsCacheKey(id),
                async () => {
                  const rows = await appealsFetcher(id, ws, controller.signal);
                  if (controller.signal.aborted) {
                    throw new DOMException("Prefetch aborted", "AbortError");
                  }
                  return Array.isArray(rows) ? rows : [];
                },
                { ttlMs: PREFETCH_TTL_MS, scope },
              ).catch(() => {});
            }
            if (!controller.signal.aborted && !cancelled) {
              setPrefetchedIds((prev) =>
                prev.includes(id) ? prev : [...prev, id],
              );
            }
          } catch {
            /* Speculative prefetch silently ignores network/abort failures */
          } finally {
            inFlightRef.current.delete(dedupeKey);
          }
        })();
        pendingRuns.push(run);
      }

      if (pendingRuns.length > 0) {
        setIsPrefetching(true);
        void Promise.allSettled(pendingRuns).finally(() => {
          if (!cancelled && !controller.signal.aborted) {
            setIsPrefetching(false);
          }
        });
      }
    });

    return () => {
      cancelled = true;
      cancelIdle();
      controller.abort();
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
    };
  }, [
    clampedLookahead,
    currentIndex,
    enabled,
    includeAppeals,
    queueIds,
    queueSignature,
    workspaceId,
  ]);

  return { prefetchedIds, isPrefetching };
}
