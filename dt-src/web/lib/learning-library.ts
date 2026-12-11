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
}

const LEARNING_LIBRARY_CACHE_PREFIX = "learning-library:";

function libraryCacheScope(): string {
  return activeWorkspaceId() || "general";
}

function scopedLibraryCacheKey(kind: string): string {
  return `${LEARNING_LIBRARY_CACHE_PREFIX}${kind}`;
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
    invalidateClientCacheEntry(scopedLibraryCacheKey(kind), {
      scope: libraryCacheScope(),
    });
    return;
  }
  invalidateClientCache(LEARNING_LIBRARY_CACHE_PREFIX);
}

export async function learningLibrary<T extends LearningOrigin>(
  kind: string,
  options?: { force?: boolean },
): Promise<LearningLibraryPayload<T>> {
  return withClientCache<LearningLibraryPayload<T>>(
    scopedLibraryCacheKey(kind),
    async () => {
      const response = await apiFetch(
        apiUrl(`/api/dashboard/learning-library/${kind}`),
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
