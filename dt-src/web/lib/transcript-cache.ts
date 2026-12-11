/** Bounded LRU cache and progressive page merger for revision-bound transcripts (V09). */

export interface CachedTranscriptCue {
  locator: number;
  title: string;
  text: string;
  sourceHref: string;
  loaded?: boolean;
}

export interface CachedTranscriptEntry {
  scope: string;
  materialId: string;
  revision: number;
  unitCount: number;
  rows: CachedTranscriptCue[];
  loadedRanges: Array<[number, number]>;
  complete: boolean;
}

const MAX_CACHED_TRANSCRIPTS = 6;
const transcriptCache = new Map<string, CachedTranscriptEntry>();

export function transcriptCacheKey(scope: string, materialId: string, revision: number): string {
  return JSON.stringify([scope, materialId, revision]);
}

export function getCachedTranscript(
  scope: string,
  materialId: string,
  revision: number,
): CachedTranscriptEntry | null {
  const key = transcriptCacheKey(scope, materialId, revision);
  const entry = transcriptCache.get(key);
  if (!entry) return null;
  // Refresh LRU order on read.
  transcriptCache.delete(key);
  transcriptCache.set(key, entry);
  return entry;
}

export function setCachedTranscript(entry: CachedTranscriptEntry): void {
  const key = transcriptCacheKey(entry.scope, entry.materialId, entry.revision);
  if (transcriptCache.has(key)) transcriptCache.delete(key);
  transcriptCache.set(key, entry);
  while (transcriptCache.size > MAX_CACHED_TRANSCRIPTS) {
    const oldest = transcriptCache.keys().next().value;
    if (!oldest) break;
    transcriptCache.delete(oldest);
  }
}

export function clearTranscriptCache(scope?: string, materialId?: string): void {
  if (scope === undefined) {
    transcriptCache.clear();
    return;
  }
  for (const [key, entry] of transcriptCache) {
    if (entry.scope === scope && entry.materialId === materialId) transcriptCache.delete(key);
  }
}

export function mergeTranscriptRanges(
  ranges: ReadonlyArray<readonly [number, number]>,
  nextRange: readonly [number, number],
): Array<[number, number]> {
  const all = [...ranges.map((r) => [r[0], r[1]] as [number, number]), [nextRange[0], nextRange[1]] as [number, number]]
    .filter(([a, b]) => b >= a)
    .sort((a, b) => a[0] - b[0]);
  const merged: Array<[number, number]> = [];
  for (const [start, end] of all) {
    const last = merged[merged.length - 1];
    if (!last || start > last[1] + 1) {
      merged.push([start, end]);
    } else {
      last[1] = Math.max(last[1], end);
    }
  }
  return merged;
}

export function isLocatorRangeLoaded(
  ranges: ReadonlyArray<readonly [number, number]>,
  first: number,
  last: number,
): boolean {
  for (const [a, b] of ranges) {
    if (a <= first && b >= last) return true;
  }
  return false;
}

export function nextMissingLocator(
  ranges: ReadonlyArray<readonly [number, number]>,
  unitCount: number,
  fromLocator = 1,
): number | null {
  let cursor = Math.max(1, fromLocator);
  for (const [a, b] of ranges) {
    if (b < cursor) continue;
    if (a <= cursor) {
      cursor = b + 1;
      continue;
    }
    return cursor <= unitCount ? cursor : null;
  }
  return cursor <= unitCount ? cursor : null;
}

export function createPlaceholderTranscript(
  unitCount: number,
  unitRefs: ReadonlyArray<{ locator: number; title?: string; source_href?: string }> = [],
): CachedTranscriptCue[] {
  const refsByLocator = new Map<number, { title?: string; source_href?: string }>();
  for (const ref of unitRefs) {
    refsByLocator.set(ref.locator, ref);
  }
  const rows: CachedTranscriptCue[] = new Array(unitCount);
  for (let i = 0; i < unitCount; i += 1) {
    const locator = i + 1;
    const ref = refsByLocator.get(locator);
    rows[i] = {
      locator,
      title: ref?.title || `${locator}`,
      text: "",
      sourceHref: ref?.source_href || "",
      loaded: false,
    };
  }
  return rows;
}
