import { apiFetch, apiUrl } from "@/lib/api";
import {
  invalidateClientCache,
  invalidateClientCacheEntry,
  readClientCache,
  withClientCache,
} from "@/lib/client-cache";
import { activeWorkspaceId } from "@/lib/workspace-scope";

export interface LearningOrigin {
  content_workspace_id?: string;
  content_workspace_name?: string;
}

export interface LearningLibraryPayload<T extends LearningOrigin> {
  items: T[];
  unavailable_workspaces: string[];
  can_create: boolean;
  limit?: number;
  offset?: number;
  total?: number;
  has_more?: boolean;
}

const LEARNING_LIBRARY_CACHE_PREFIX = "learning-library:";

function libraryCacheScope(): string {
  return activeWorkspaceId() || "general";
}

function scopedLibraryCacheKey(kind: string): string {
  return `${LEARNING_LIBRARY_CACHE_PREFIX}${kind}`;
}

function pagePrefix(kind: string): string {
  return scopedLibraryCacheKey(kind) + ":page:" + encodeURIComponent(libraryCacheScope()) + ":";
}

export const libraryItemKey = (row: LearningOrigin, id: string | number) =>
  JSON.stringify([row.content_workspace_id ?? "", id]);

export function readCachedLearningLibrary<T extends LearningOrigin>(
  kind: string,
): LearningLibraryPayload<T> | undefined {
  return readClientCache<LearningLibraryPayload<T>>(
    scopedLibraryCacheKey(kind),
    { allowStale: true, scope: libraryCacheScope() },
  );
}

export function invalidateLearningLibraryCache(kind?: string): void {
  if (kind) {
    invalidateClientCache(pagePrefix(kind));
    invalidateClientCacheEntry(scopedLibraryCacheKey(kind), {
      scope: libraryCacheScope(),
    });
    return;
  }
  invalidateClientCache(LEARNING_LIBRARY_CACHE_PREFIX);
}

export async function learningLibrary<T extends LearningOrigin>(
  kind: string,
  options?: { force?: boolean; limit?: number; offset?: number; search?: string },
): Promise<LearningLibraryPayload<T>> {
  const params = new URLSearchParams();
  for (const key of ["limit", "offset", "search"] as const) {
    const value = options?.[key];
    if (value !== undefined) params.set(key, String(value));
  }
  const query = params.size ? "?" + params : "";
  return withClientCache<LearningLibraryPayload<T>>(
    query ? pagePrefix(kind) + query : scopedLibraryCacheKey(kind),
    async () => {
      const response = await apiFetch(
        apiUrl(`/api/dashboard/learning-library/${kind}` + query),
        { cache: "no-store" },
      );
      if (!response.ok) {
        throw new Error(`Could not load learning library (${response.status})`);
      }
      return (await response.json()) as LearningLibraryPayload<T>;
    },
    { ttlMs: 30_000, force: options?.force, scope: libraryCacheScope() },
  );
}
