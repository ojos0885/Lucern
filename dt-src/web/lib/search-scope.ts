"use client";

/**
 * "Only this section of what I gave you" — the per-turn retrieval scope.
 *
 * The learner picks one of four answers to "what may this question search?",
 * and the choice travels with the turn instead of being re-derived by the
 * model: the backend injects it into the turn's system context and the RAG
 * tool filters pages by it. Three properties matter here:
 *
 * 1. The chip is a *view* of stored state, not the state itself. It is read
 *    from localStorage on mount (never during render, so SSR output matches
 *    the first client render) and written back the moment the learner picks.
 * 2. Only "section" carries pages. The other scopes are whole-corpus choices
 *    and sending a stale page range with them would silently narrow the search
 *    the learner asked to widen.
 * 3. A missing page range is not an error to paper over. When the reader is
 *    closed or shows a book whose units are not PDF pages, the turn goes out
 *    as `{ scope: "section" }` with no bounds; the backend then asks which
 *    pages rather than quietly searching the whole book.
 */

import { browserStorage } from "@/shared/storage";
import { parkedReaderPage } from "@/lib/reader-target";
import type { OutlineRow } from "@/lib/reading-api";
import type { SelectedReadingReference } from "@/lib/reading-references";

/** The learner's answer to "what may this turn search?". */
export type SearchScopeKind = "book" | "section" | "selected" | "web";

/** localStorage slot; stable across reloads and across chat surfaces. */
export const SEARCH_SCOPE_STORAGE_KEY = "dt:search-scope";

/** Where a citation click parks the reader's target (see CitationSources). */
export { READER_TARGET_STORAGE_KEY } from "@/lib/reader-target";

/**
 * How long an unconsumed hand-off may still name "the page in view" for the
 * chip. The reader itself consumes the record much sooner (see
 * `lib/reader-target.ts`); this longer window only keeps the label honest when
 * the reader never mounted.
 */
export const READER_TARGET_MAX_AGE_MS = 30 * 60 * 1000;

/**
 * A section is a handful of pages in a textbook. Without a following heading
 * there is no way to know where it ends; the remainder of a 573-page book is
 * not "this section", and sending it would be exactly the silent widening this
 * selector exists to prevent.
 */
export const MAX_SECTION_PAGES = 24;

/**
 * A chapter is a real, publisher-defined span (it ends where the next chapter
 * starts), so the section cap does not apply. The bound only stops a derived
 * outline with a missing successor from turning "this chapter" into the rest of
 * the book: longer than this is treated as unresolved, not silently widened.
 */
export const MAX_CHAPTER_PAGES = 80;

export interface SearchScopeRange {
  pageFrom: number;
  pageTo: number;
}

/** The wire shape the backend's `search_scope` field accepts. */
export interface SearchScopePayload {
  scope: SearchScopeKind;
  page_from?: number;
  page_to?: number;
}

export const SEARCH_SCOPE_KINDS: readonly SearchScopeKind[] = [
  "book",
  "section",
  "selected",
  "web",
];

export function normalizeSearchScopeKind(value: unknown): SearchScopeKind {
  const raw = typeof value === "string" ? value.trim().toLowerCase() : "";
  return (SEARCH_SCOPE_KINDS as readonly string[]).includes(raw)
    ? (raw as SearchScopeKind)
    : "book";
}

/**
 * The stored choice, or "book" — the scope a chat turn behaved like before the
 * selector existed, so an untouched browser keeps its old answers rather than
 * silently narrowing them.
 */
export function readSearchScope(): SearchScopeKind {
  if (typeof window === "undefined") return "book";
  const stored = normalizeSearchScopeKind(
    browserStorage.readRaw("local", SEARCH_SCOPE_STORAGE_KEY),
  );
  if (stored === 'section' || stored === 'selected') {
    writeSearchScope('book');
    return 'book';
  }
  return stored;
}

export function writeSearchScope(kind: SearchScopeKind): void {
  if (typeof window === "undefined") return;
  browserStorage.writeRaw("local", SEARCH_SCOPE_STORAGE_KEY, kind);
}

function positivePage(value: unknown): number | null {
  const page = typeof value === "number" ? Math.floor(value) : Number.NaN;
  return Number.isSafeInteger(page) && page > 0 ? page : null;
}

/**
 * The page a citation click is waiting to open, if it is still fresh.
 *
 * Read once per send rather than held in React state: it is written by another
 * component's click and consumed by this one, so a subscription would only
 * turn a one-shot hand-off into a re-render source.
 */
export function readReaderTargetPage(now = Date.now()): number | null {
  if (typeof window === "undefined") return null;
  return parkedReaderPage(now, READER_TARGET_MAX_AGE_MS);
}

/**
 * Page bounds of the reading material the learner mounted in the composer.
 *
 * Only `unit === "page"` materials address pages by locator; a chapter or a
 * transcript segment is numbered in its own units, and treating those numbers
 * as PDF pages would filter the search to an unrelated range.
 */
export function pageRangeFromReadingReferences(
  references: readonly SelectedReadingReference[],
): SearchScopeRange | null {
  const pages: number[] = [];
  for (const reference of references) {
    if (reference?.unit !== "page") continue;
    for (const unit of reference.units ?? []) {
      const page = positivePage(unit?.locator);
      if (page) pages.push(page);
    }
  }
  if (!pages.length) return null;
  return { pageFrom: Math.min(...pages), pageTo: Math.max(...pages) };
}

/**
 * The outline entry the reader is inside, and the page its section ends on.
 *
 * A section starts at its own heading and ends the page before the next
 * heading; the deepest heading at or before the current page is the one being
 * read (a subsection is still "this section" to the person looking at it).
 * Returns null when that span is unknown or too wide to honestly call a
 * section — see MAX_SECTION_PAGES.
 */
export function sectionPageRangeFromOutline(
  outline: readonly OutlineRow[],
  locator: number,
  unitCount: number,
): SearchScopeRange | null {
  const current = positivePage(locator);
  if (!current) return null;
  const starts = outline
    .map((row) => positivePage(row?.locator))
    .filter((page): page is number => page !== null && page <= current)
    .sort((a, b) => a - b);
  if (!starts.length) return null;
  // The *deepest* heading at or before the page is the section being read; the
  // first entry would be the chapter (or the whole book) above it.
  const start = starts[starts.length - 1];
  // The rows are split into "at or before" and "after" by start points, so the
  // next section is simply the first start greater than this one.
  const nextStart =
    outline
      .map((row) => positivePage(row?.locator))
      .filter((page): page is number => page !== null && page > start)
      .sort((a, b) => a - b)[0] ?? null;
  const lastPage = positivePage(unitCount);
  const end = nextStart !== null ? nextStart - 1 : lastPage;
  if (!end || end < start) return null;
  const span = end - start + 1;
  if (span > MAX_SECTION_PAGES) return null;
  return { pageFrom: start, pageTo: end };
}

/**
 * The chapter whose start page the reader is standing on, if any.
 *
 * Tapping a chapter in the contents tree lands on that chapter's first page.
 * The deepest-section rule then reads "this section" as the remainder of the
 * start page (the first 考点 begins on the next page), which is not what
 * 「只问这一章」 means. This returns the publisher's own span instead: from this
 * chapter's start to the page before the next chapter's start. Anywhere else
 * (mid-chapter, or in a document without level-1 rows) it returns null and the
 * section rule applies.
 */
export function chapterPageRangeFromOutline(
  outline: readonly OutlineRow[],
  locator: number,
  unitCount: number,
): SearchScopeRange | null {
  const current = positivePage(locator);
  if (!current) return null;
  const starts = outline
    .filter((row) => Math.max(1, Number(row?.level) || 1) === 1)
    .map((row) => positivePage(row?.locator))
    .filter((page): page is number => page !== null)
    .sort((a, b) => a - b);
  if (!starts.includes(current)) return null;
  const nextStart = starts.find((page) => page > current) ?? null;
  const lastPage = positivePage(unitCount);
  const end = nextStart !== null ? nextStart - 1 : lastPage;
  if (!end || end < current) return null;
  if (end - current + 1 > MAX_CHAPTER_PAGES) return null;
  return { pageFrom: current, pageTo: end };
}

/**
 * Pick the best available page range for "this section", if there is one.
 *
 * Order: the chapter the reader tapped into (only when standing on its start
 * page), the outline entry the reader is inside (a real section span), then the
 * pages mounted in the composer, then the current page itself.
 */
export function resolveSectionPageRange(sources: {
  outline?: readonly OutlineRow[] | null;
  locator?: number | null;
  unitCount?: number | null;
  readerTargetPage?: number | null;
  readingRange?: SearchScopeRange | null;
  headerRange?: SearchScopeRange | null;
  chapterRange?: SearchScopeRange | null;
}): SearchScopeRange | null {
  // A tapped chapter owns the range even when a section heading starts on the
  // same page: the learner named the chapter, so the chapter is the section.
  if (sources.chapterRange) return sources.chapterRange;
  const fromOutline = sectionPageRangeFromOutline(
    sources.outline ?? [],
    sources.locator ?? 0,
    sources.unitCount ?? 0,
  );
  if (fromOutline) return fromOutline;
  // The book's own running header, when the server could read one: a real
  // section span beats a single page and does not depend on the outline.
  if (sources.headerRange) return sources.headerRange;
  if (sources.readingRange) return sources.readingRange;
  // No usable table of contents for this document (a scanned book has none, and
  // a merged one carries a single cover entry). The page in view is then the
  // only section boundary the reader actually has: narrowing to it is honest,
  // where inventing a span around it would not be.
  const known = positivePage(sources.readerTargetPage) ?? positivePage(sources.locator);
  return known ? { pageFrom: known, pageTo: known } : null;
}

/**
 * The `search_scope` value for one turn.
 *
 * Pages are attached only for "section": the backend treats their presence as
 * "the learner said which pages", and every other scope must be free to search
 * its whole corpus.
 */
export function buildSearchScopePayload(
  kind: SearchScopeKind,
  range?: SearchScopeRange | null,
): SearchScopePayload {
  if (kind !== "section") return { scope: kind };
  if (!range || range.pageFrom <= 0 || range.pageTo < range.pageFrom) {
    return { scope: kind };
  }
  return { scope: kind, page_from: range.pageFrom, page_to: range.pageTo };
}
