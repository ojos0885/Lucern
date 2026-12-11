import { codeRanges } from "@/lib/reading-citations";
import { linkifyMediaTimestamps, mediaTimeFromHref } from "@/lib/reading-media-citations";

export const SIDECAR_SOURCE_HREF_PREFIX = "#dt-sidecar-source-";

export interface DualSourceCitation {
  source_id: string;
  material_id: string;
  workspace_id: string;
  locator: number;
  title: string;
  snippet: string;
  kind?: "material" | "video";
}

export type ParsedSidecarCitation =
  | { kind: "media_time"; seconds: number }
  | { kind: "material_source"; sourceId: string; locator: number };

const SOURCE_CITATION_RE = /\[(S\d+)(?:\s+p\.?\s*(\d+))?\]/gi;

/**
 * Linkify both `[mm:ss]` video timestamps and backend-verified `[S1 p.48]` material
 * citations into ordinary Markdown anchors without modifying shared `MarkdownRenderer`.
 *
 * Unverified `[S9 p.999]` hallucinations are left as plain text; fenced and inline code
 * blocks are skipped wholesale.
 */
export function linkifySidecarDualCitations(
  markdown: string,
  verifiedSources: DualSourceCitation[],
): string {
  if (!markdown) return "";
  const withTimes = linkifyMediaTimestamps(markdown);
  if (!verifiedSources || verifiedSources.length === 0) return withTimes;

  const byId = new Map<string, DualSourceCitation>();
  for (const src of verifiedSources) {
    if (src?.source_id) byId.set(src.source_id.toUpperCase(), src);
  }

  const skip = codeRanges(withTimes);
  return withTimes.replace(
    SOURCE_CITATION_RE,
    (raw: string, rawId: string, rawLoc: string | undefined, offset: number) => {
      if (skip.some(([from, to]) => offset >= from && offset < to)) return raw;
      if (withTimes[offset + raw.length] === "(") return raw;
      const key = rawId.toUpperCase();
      const match = byId.get(key);
      if (!match) return raw;
      const loc = rawLoc ? Number(rawLoc) : match.locator;
      if (!Number.isFinite(loc) || loc < 1) return raw;
      // Only rewrite when locator matches the verified citation (prevents fabricated page links)
      if (rawLoc && match.locator > 0 && loc !== match.locator) return raw;
      return `[${key} p.${match.locator}](${SIDECAR_SOURCE_HREF_PREFIX}${encodeURIComponent(key)}-${match.locator})`;
    },
  );
}

export function parseSidecarCitationHref(href: string | null | undefined): ParsedSidecarCitation | null {
  if (!href) return null;
  const mediaSec = mediaTimeFromHref(href);
  if (mediaSec !== null) {
    return { kind: "media_time", seconds: mediaSec };
  }
  if (!href.startsWith(SIDECAR_SOURCE_HREF_PREFIX)) return null;
  const rest = href.slice(SIDECAR_SOURCE_HREF_PREFIX.length);
  const m = /^(S\d+)-(\d+)$/i.exec(decodeURIComponent(rest));
  if (!m) return null;
  const locator = Number(m[2]);
  if (!Number.isSafeInteger(locator) || locator < 1) return null;
  return { kind: "material_source", sourceId: m[1].toUpperCase(), locator };
}
