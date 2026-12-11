/** Pure virtualization math & O(log N) timed cue lookup for 20,000+ segment transcripts (V09). */

export const ESTIMATED_CUE_HEIGHT = 36;
export const VIRTUALIZE_THRESHOLD = 80;

export interface TranscriptWindow {
  virtualized: boolean;
  start: number;
  end: number;
  topPadding: number;
  bottomPadding: number;
  totalHeight: number;
}

/**
 * Compute the mounted slice for the transcript scroll container.
 *
 * Small transcripts (<= VIRTUALIZE_THRESHOLD) mount all rows directly so
 * compact lectures and unit tests incur zero indirection; large courses keep
 * DOM size constant (~40-60 rows) across 20,000+ cues.
 */
export function computeTranscriptWindow(options: {
  total: number;
  scrollTop: number;
  viewportHeight: number;
  rowHeight?: number;
  overscan?: number;
}): TranscriptWindow {
  const rowHeight = Math.max(20, options.rowHeight ?? ESTIMATED_CUE_HEIGHT);
  const overscan = Math.max(2, options.overscan ?? 16);
  const total = Math.max(0, options.total);
  const totalHeight = total * rowHeight;

  if (total <= VIRTUALIZE_THRESHOLD) {
    return {
      virtualized: false,
      start: 0,
      end: total,
      topPadding: 0,
      bottomPadding: 0,
      totalHeight,
    };
  }

  const viewportHeight = options.viewportHeight > 0 ? options.viewportHeight : 380;
  const scrollTop = Math.max(0, Math.min(options.scrollTop, totalHeight));
  const rawStart = Math.floor(scrollTop / rowHeight) - overscan;
  const rawEnd = Math.ceil((scrollTop + viewportHeight) / rowHeight) + overscan;
  const start = Math.max(0, Math.min(total, rawStart));
  const end = Math.max(start, Math.min(total, rawEnd));

  return {
    virtualized: true,
    start,
    end,
    topPadding: start * rowHeight,
    bottomPadding: Math.max(0, (total - end) * rowHeight),
    totalHeight,
  };
}

/** Binary search the latest reference whose timestamp is <= seconds (+0.05s tolerance). */
export function findTimedLocatorAtTime(
  timedRefs: readonly { locator: number; time: number | null }[],
  seconds: number,
): number {
  if (!timedRefs.length) return 1;
  const cutoff = seconds + 0.05;
  let lo = 0;
  let hi = timedRefs.length - 1;
  let best = timedRefs[0].locator;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const t = Number(timedRefs[mid].time);
    if (t <= cutoff) {
      best = timedRefs[mid].locator;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return best;
}

export function centeredScrollTopForIndex(
  index: number,
  viewportHeight: number,
  total: number,
  rowHeight = ESTIMATED_CUE_HEIGHT,
): number {
  const height = viewportHeight > 0 ? viewportHeight : 380;
  const maxScroll = Math.max(0, total * rowHeight - height);
  const target = index * rowHeight - height / 2 + rowHeight / 2;
  return Math.max(0, Math.min(maxScroll, target));
}
