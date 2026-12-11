"use client";

/**
 * The citation → reader hand-off.
 *
 * Clicking a citation in a chat answer wants to open the reader on that page,
 * but the router drops the query string on the way there (`/reading/<ws>` and
 * `/reading/<ws>/sessions/<id>` are different route matches, and the citation
 * click lands on the collection route). So the click parks a small record in
 * sessionStorage and the reader consumes it on mount.
 *
 * Two rules live here rather than at the call sites:
 *
 * 1. **Storage goes through the shared boundary.** `window.sessionStorage`
 *    called directly from a component is what the architecture test forbids —
 *    the provider exists so tests and non-browser hosts can substitute another
 *    implementation.
 * 2. **A parked target is pending, not memory.** It expires quickly and is
 *    removed by whoever consumes it; a stale record would silently pin a later
 *    question to a page the learner has moved on from.
 */

import { browserStorage } from "@/shared/storage";

/** sessionStorage slot; the reader and the composer both read it. */
export const READER_TARGET_STORAGE_KEY = "dt:reader-target";

/**
 * How long a parked target stays meaningful. The reader consumes it within a
 * page load; anything older describes a click the learner has moved on from.
 */
export const READER_TARGET_FRESH_MS = 120_000;

export interface ReaderTarget {
  workspaceId?: string;
  materialId?: string;
  page?: number;
  bbox?: number[];
  /** Coordinate space of `bbox`; a visual slice is recorded on a 0–1000 grid. */
  bboxSpace?: "normalised";
  quote?: string;
  /** The citation carried neither text nor a rect: the reader only lands on the page. */
  locatorOnly?: boolean;
  from?: string;
  session?: string;
  /** The chat message the citation sat in. The reader's return bar carries it
   *  back so the learner lands on that answer instead of the top of the
   *  conversation. Older parked targets predate the field — treat as absent. */
  message?: number;
  /** T11: the question-bank entry this visit came from. */
  question?: string;
  /** Open the page-vs-parse panel on arrival (citation distortion note). */
  compare?: boolean;
  /** Content workspace (`dt_workspace`, normalized `""` for General). */
  contentWorkspaceId?: string;
  /** PDF file SHA-256 or 16-char prefix for anchor validation. */
  sha256?: string;
  /** `sha256(normalize_ws(fallback_quote))[:16]` for anchor fallback matching. */
  quoteHash?: string;
  /** Vertical scroll alignment on arrival. */
  scrollAlign?: "top" | "upper_third";
  /** When true, draw `bbox` on the first frame without waiting for text-layer polling. */
  preferBbox?: boolean;
  ts?: number;
}

/** Parse without judging freshness (callers may apply their own window). */
export function readReaderTargetRaw(): ReaderTarget | null {
  const raw = browserStorage.readRaw("session", READER_TARGET_STORAGE_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as ReaderTarget | null;
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

/** The page a parked target names, when it is still fresh enough to act on. */
export function parkedReaderPage(
  now = Date.now(),
  maxAgeMs = READER_TARGET_FRESH_MS,
): number | null {
  const parsed = readReaderTargetRaw();
  if (!parsed) return null;
  const page = Number(parsed.page);
  if (!Number.isFinite(page) || page <= 0) return null;
  const stamp = Number(parsed.ts ?? 0);
  if (!stamp || now - stamp > maxAgeMs) return null;
  return Math.floor(page);
}

/** Park a target for the reader to pick up on its next mount. */
export function writeReaderTarget(target: ReaderTarget): boolean {
  return browserStorage.writeRaw(
    "session",
    READER_TARGET_STORAGE_KEY,
    JSON.stringify(target),
  );
}

/**
 * Take the parked target, consuming it.
 *
 * The reader owns this: one mount may act on one citation click, and leaving
 * the record behind would re-apply it on the next ordinary visit to the
 * collection. Returns `null` when there is nothing fresh to apply.
 */
export function takeReaderTarget(now = Date.now(), workspaceId?: string): ReaderTarget | null {
  const parsed = readReaderTargetRaw();
  if (!parsed) return null;
  const page = Number(parsed.page);
  const stamp = Number(parsed.ts ?? 0);
  const fresh = Number.isFinite(page) && page > 0 && Number.isFinite(stamp) && stamp > 0 && now - stamp <= READER_TARGET_FRESH_MS;
  if (fresh && workspaceId && parsed.workspaceId && parsed.workspaceId !== workspaceId) return null;
  browserStorage.removeRaw("session", READER_TARGET_STORAGE_KEY);
  return fresh ? parsed : null;
}
