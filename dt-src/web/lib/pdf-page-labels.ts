/**
 * Logical PDF /PageLabels formatting and jump resolution.
 *
 * Displays logical printed book labels alongside physical PDF page numbers
 * (e.g., `p.231 (245 / 525)` or `p.xii (12 / 525)`) and lets learners jump
 * directly by logical page label or physical page number.
 */

export interface FormattedPageIndicator {
  /** Primary display text, e.g. `p.231 (245 / 525)` when a distinct label exists. */
  display: string;
  /** Trimmed logical label when present and distinct from the physical page. */
  logicalLabel: string | null;
  physicalPage: number;
  unitCount: number;
}

export function logicalLabelForPage(
  physicalPage: number,
  pageLabels?: readonly string[] | null,
): string | null {
  if (!pageLabels || physicalPage < 1 || physicalPage > pageLabels.length) {
    return null;
  }
  const raw = (pageLabels[physicalPage - 1] ?? "").trim();
  if (!raw) return null;
  return raw;
}

export function formatLogicalPageDisplay(
  physicalPage: number,
  unitCount: number,
  pageLabels?: readonly string[] | null,
  fallbackFormatted?: string,
): FormattedPageIndicator {
  const safePage = Math.max(1, Math.trunc(physicalPage || 1));
  const safeTotal = Math.max(1, Math.trunc(unitCount || 1));
  const label = logicalLabelForPage(safePage, pageLabels);
  const isDistinct = Boolean(label && label !== String(safePage));

  if (isDistinct && label) {
    return {
      display: `p.${label} (${safePage} / ${safeTotal})`,
      logicalLabel: label,
      physicalPage: safePage,
      unitCount: safeTotal,
    };
  }

  return {
    display: fallbackFormatted ?? `${safePage} / ${safeTotal}`,
    logicalLabel: null,
    physicalPage: safePage,
    unitCount: safeTotal,
  };
}

/**
 * Resolve a user-typed page jump value to a 1-based physical page locator.
 *
 * Resolution order:
 * 1. Explicit physical prefix (`#245` or `pdf:245`) jumps straight to physical page.
 * 2. Exact case-insensitive match against PDF `/PageLabels` (stripping optional `p.` / `第` / `页`).
 * 3. Plain 1-based physical page integer within `1..unitCount`.
 */
export function resolvePageJumpInput(
  rawInput: string,
  unitCount: number,
  pageLabels?: readonly string[] | null,
): number | null {
  const total = Math.max(0, Math.trunc(unitCount || 0));
  if (total < 1) return null;
  const trimmed = (rawInput || "").trim();
  if (!trimmed) return null;

  // Explicit physical page override: `#245` or `pdf:245`
  const physicalOverride = /^(?:#|pdf\s*[:#]?\s*)(\d+)$/i.exec(trimmed);
  if (physicalOverride) {
    const n = Number.parseInt(physicalOverride[1], 10);
    return Number.isInteger(n) && n >= 1 && n <= total ? n : null;
  }

  const matchPageLabel = (needle: string): number | null => {
    if (!pageLabels || pageLabels.length === 0 || !needle) return null;
    const wantedLower = needle.toLowerCase();
    for (let index = 0; index < pageLabels.length && index < total; index += 1) {
      const candidate = (pageLabels[index] ?? "").trim();
      if (candidate && candidate.toLowerCase() === wantedLower) {
        return index + 1;
      }
    }
    return null;
  };

  // Match exact logical label first so labels starting with `P` (e.g. `P-1`, `P1`,
  // `Preface`) are never mangled before prefix stripping.
  const exactMatch = matchPageLabel(trimmed);
  if (exactMatch !== null) return exactMatch;

  // Normalize common page decorations (`p.231`, `P. xii`, `第231页`)
  const cleaned = trimmed
    .replace(/^p\.?\s*/i, "")
    .replace(/^第\s*/, "")
    .replace(/\s*页$/, "")
    .trim();
  if (!cleaned) return null;

  const cleanedMatch = matchPageLabel(cleaned);
  if (cleanedMatch !== null) return cleanedMatch;

  if (/^\d+$/.test(cleaned)) {
    const n = Number.parseInt(cleaned, 10);
    return Number.isInteger(n) && n >= 1 && n <= total ? n : null;
  }

  return null;
}
