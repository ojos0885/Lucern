/** Pure validator and extractor for locally verified textbook/KB figures (#1268). */

import type { CitationEvent } from "@/lib/citation-sources";

export interface VerifiedRagFigure {
  key: string;
  url: string;
  caption: string;
  title: string;
  kbName: string;
  page: number | null;
}

const MAX_FIGURES_PER_TURN = 8;

// Strictly allow ONLY verified local knowledge-base visual-asset and source-page API routes.
// External URLs (http://, https://, //, data:, javascript:, file:, blob:) and traversal
// segments are 100% rejected to maintain Lucern's "External image blocked" security baseline.
const VERIFIED_LOCAL_FIGURE_PATH_RE =
  /^\/api\/(?:workspaces\/[A-Za-z0-9._-]+\/)?knowledge-bases\/[^/?#\\]+\/(?:visual-assets\/[A-Za-z0-9._-]+|source-page)$/;
const SAFE_ASSET_ID_RE = /^[A-Za-z0-9._-]+$/;
const UNVERIFIED_STATUSES = new Set([
  "unverified",
  "failed",
  "blocked",
  "missing",
  "invalid",
  "rejected",
]);

const EXTERNAL_SCHEME_RE = /(?:https?|ftp|javascript|data|blob|file):/i;

function hasPathTraversalOrControlChars(raw: string): boolean {
  if (/[\u0000-\u001f\u007f\\]/u.test(raw)) return true;
  if (/(?:^|\/)\.\.(?:\/|$)/.test(raw)) return true;
  const lowered = raw.toLowerCase();
  if (
    lowered.includes("%2e%2e") ||
    lowered.includes("%2f") ||
    lowered.includes("%5c") ||
    lowered.includes("%00")
  ) {
    return true;
  }
  return false;
}

function hasUnsafeQueryParam(query: string): boolean {
  if (/[\u0000-\u001f\u007f\\]/u.test(query)) return true;
  const lowered = query.toLowerCase();
  if (
    lowered.includes("%2e%2e") ||
    lowered.includes("%5c") ||
    lowered.includes("%00")
  ) {
    return true;
  }
  if (EXTERNAL_SCHEME_RE.test(query)) return true;

  let params: URLSearchParams;
  try {
    params = new URLSearchParams(query);
  } catch {
    return true;
  }
  for (const [, value] of params) {
    if (/[\u0000-\u001f\u007f\\]/u.test(value)) return true;
    if (/(?:^|\/)\.\.(?:\/|$)/.test(value)) return true;
    if (value.trim().startsWith("//")) return true;
    if (EXTERNAL_SCHEME_RE.test(value)) return true;
  }
  return false;
}

/**
 * Validate that a figure URL strictly targets a local, access-checked KB visual route.
 * Never permits external origins, protocol-relative URLs, data URIs, or path traversal.
 */
export function isVerifiedLocalFigureUrl(rawUrl: unknown): boolean {
  if (typeof rawUrl !== "string") return false;
  const trimmed = rawUrl.trim();
  if (!trimmed) return false;
  if (!trimmed.startsWith("/") || trimmed.startsWith("//")) return false;

  const qIdx = trimmed.indexOf("?");
  const hashIdx = trimmed.indexOf("#");
  if (hashIdx >= 0) return false;
  const pathname = qIdx >= 0 ? trimmed.slice(0, qIdx) : trimmed;
  if (hasPathTraversalOrControlChars(pathname)) return false;
  if (!VERIFIED_LOCAL_FIGURE_PATH_RE.test(pathname)) return false;

  // Allow subdirectory relative `source_path` values (e.g. `chapters%2Fch01.pdf`)
  // emitted by `source_visuals.py`, while strictly rejecting traversal and any
  // raw or percent-encoded external URL schemes.
  if (qIdx >= 0) {
    const query = trimmed.slice(qIdx + 1);
    if (hasUnsafeQueryParam(query)) return false;
  }
  return true;
}

function positivePage(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null;
  const n = Number(value);
  return Number.isSafeInteger(n) && n > 0 ? n : null;
}

function isSourceExplicitlyUnverified(source: Record<string, unknown>): boolean {
  if (source.verified === false) return true;
  for (const field of [
    "source_locator_status",
    "verification_status",
    "visual_status",
  ] as const) {
    const val = String(source[field] ?? "").trim().toLowerCase();
    if (val && UNVERIFIED_STATUSES.has(val)) return true;
  }
  return false;
}

function resolveVerifiedFigureUrl(source: Record<string, unknown>): string | null {
  if (isSourceExplicitlyUnverified(source)) return null;

  // 1. Prefer explicit `visual_asset_url` emitted by backend RAG visual pipeline.
  const explicitUrl = source.visual_asset_url;
  if (typeof explicitUrl === "string" && explicitUrl.trim()) {
    return isVerifiedLocalFigureUrl(explicitUrl) ? explicitUrl.trim() : null;
  }

  // 2. Fall back to constructing the local KB visual-assets route from `(kb_name, visual_asset_id)`.
  const kbName = String(source.kb_name ?? "").trim();
  const assetId = String(source.visual_asset_id ?? "").trim();
  if (
    kbName &&
    assetId &&
    SAFE_ASSET_ID_RE.test(assetId) &&
    !hasPathTraversalOrControlChars(kbName) &&
    !kbName.includes("/")
  ) {
    const candidate = `/api/knowledge-bases/${encodeURIComponent(kbName)}/visual-assets/${encodeURIComponent(assetId)}`;
    return isVerifiedLocalFigureUrl(candidate) ? candidate : null;
  }

  return null;
}

/**
 * Extract deduplicated, locally verified textbook/KB figures from turn `sources` events.
 * Any external or unverified image URL is strictly excluded.
 */
export function extractVerifiedRagFigures(
  events: CitationEvent[],
): VerifiedRagFigure[] {
  const figures: VerifiedRagFigure[] = [];
  const seenUrls = new Set<string>();

  for (const event of events) {
    if (event?.type !== "sources") continue;
    const sources = event.metadata?.sources;
    if (!Array.isArray(sources)) continue;

    for (const raw of sources) {
      if (!raw || typeof raw !== "object") continue;
      const source = raw as Record<string, unknown>;
      // Mastery teaching/reveal cards are rendered by MasterySourcePresentation.
      if (source.presentation === "teaching" || source.presentation === "reveal") {
        continue;
      }
      const url = resolveVerifiedFigureUrl(source);
      if (!url || seenUrls.has(url)) continue;
      seenUrls.add(url);

      const title = String(
        source.title ||
          source.file_name ||
          source.source ||
          source.document_key ||
          "",
      ).trim();
      const caption = String(
        source.caption || source.figure_caption || source.figure_title || "",
      ).trim();
      const kbName = String(source.kb_name ?? "").trim();
      const page =
        positivePage(source.physical_page) ??
        positivePage(source.page) ??
        positivePage(source.locator);

      figures.push({
        key: `${url}::${page ?? ""}`,
        url,
        caption,
        title,
        kbName,
        page,
      });
      if (figures.length >= MAX_FIGURES_PER_TURN) {
        return figures;
      }
    }
  }

  return figures;
}

/** Fast O(n) pre-check so non-figure turns avoid mounting the component chunk. */
export function hasCandidateRagFigures(events: CitationEvent[]): boolean {
  for (const event of events) {
    if (event?.type !== "sources") continue;
    const sources = event.metadata?.sources;
    if (!Array.isArray(sources)) continue;
    for (const raw of sources) {
      if (!raw || typeof raw !== "object") continue;
      const source = raw as Record<string, unknown>;
      if (source.presentation === "teaching" || source.presentation === "reveal") {
        continue;
      }
      if (resolveVerifiedFigureUrl(source) !== null) {
        return true;
      }
    }
  }
  return false;
}
