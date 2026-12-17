/**
 * Extract internal PDF hyperlink hotspots from a PDF.js page (#3301).
 *
 * Textbook tables of contents, cross-references (Theorem / Section / Figure),
 * and bibliography pointers are encoded as PDF `Link` annotations with either
 * an explicit destination array, a named destination string, or a named PDF
 * action (`NextPage`, `PrevPage`, `FirstPage`, `LastPage`).
 *
 * External URIs are intentionally NOT turned into in-app navigations so
 * clicking inside the reader never hijacks or leaves the application.
 */

import type { NormalisedBox } from "./pdf-page-geometry";
import type { PdfDocument, PdfPageProxy } from "./pdfjs-loader";

export interface PdfInternalLink {
  id: string;
  rect: NormalisedBox;
  /** 1-based physical destination page. */
  targetLocator: number;
  /** Optional vertical destination fraction [0..1] from top of target page. */
  destTopFraction?: number;
  title?: string;
}

interface PdfLinkAnnotationLike {
  id?: string;
  subtype?: string;
  rect?: number[];
  dest?: string | unknown[] | null;
  action?: string | null;
  url?: string | null;
  unsafeUrl?: string | null;
  title?: string | null;
}

interface ViewportLike {
  width: number;
  height: number;
  transform?: number[];
  convertToViewportRectangle?: (rect: number[]) => number[];
}

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(1, value));
}

function pdfRectToNormalisedBox(
  rect: readonly number[],
  viewport: ViewportLike,
): NormalisedBox | null {
  if (!rect || rect.length !== 4 || !rect.every((v) => Number.isFinite(v))) {
    return null;
  }
  const width = viewport.width;
  const height = viewport.height;
  if (!(width > 0) || !(height > 0)) return null;

  let vx1: number;
  let vy1: number;
  let vx2: number;
  let vy2: number;

  if (typeof viewport.convertToViewportRectangle === "function") {
    const converted = viewport.convertToViewportRectangle([...rect]);
    if (!converted || converted.length !== 4) return null;
    [vx1, vy1, vx2, vy2] = converted;
  } else if (Array.isArray(viewport.transform) && viewport.transform.length === 6) {
    const [a, b, c, d, e, f] = viewport.transform;
    const [rx1, ry1, rx2, ry2] = rect;
    vx1 = a * rx1 + c * ry1 + e;
    vy1 = b * rx1 + d * ry1 + f;
    vx2 = a * rx2 + c * ry2 + e;
    vy2 = b * rx2 + d * ry2 + f;
  } else {
    // Fallback standard bottom-left PDF user-space to top-left viewport space.
    const [rx1, ry1, rx2, ry2] = rect;
    vx1 = rx1;
    vx2 = rx2;
    vy1 = height - ry2;
    vy2 = height - ry1;
  }

  const x0 = clamp01(Math.min(vx1, vx2) / width);
  const x1 = clamp01(Math.max(vx1, vx2) / width);
  const y0 = clamp01(Math.min(vy1, vy2) / height);
  const y1 = clamp01(Math.max(vy1, vy2) / height);
  if (x1 - x0 <= 0.001 || y1 - y0 <= 0.001) return null;
  return { x0, y0, x1, y1 };
}

function namedActionTarget(
  action: string,
  currentLocator: number,
  totalPages: number,
): number | null {
  const safeTotal = Math.max(1, totalPages);
  switch (action) {
    case "NextPage":
      return Math.min(safeTotal, currentLocator + 1);
    case "PrevPage":
      return Math.max(1, currentLocator - 1);
    case "FirstPage":
      return 1;
    case "LastPage":
      return safeTotal;
    default:
      return null;
  }
}

function extractDestTopUserCoord(explicit: unknown[]): number | null {
  const modeRaw = explicit[1];
  const mode =
    typeof modeRaw === "string"
      ? modeRaw
      : modeRaw && typeof modeRaw === "object" && "name" in modeRaw
        ? String((modeRaw as { name?: unknown }).name ?? "")
        : "";
  let candidate: unknown = null;
  if (mode === "XYZ") candidate = explicit[3];
  else if (mode === "FitH" || mode === "FitBH") candidate = explicit[2];
  else if (mode === "FitR") candidate = explicit[5];
  return typeof candidate === "number" && Number.isFinite(candidate)
    ? candidate
    : null;
}

function topFractionFromUserY(
  topY: number,
  viewport: ViewportLike | null | undefined,
): number | undefined {
  if (!viewport || !(viewport.height > 0)) return undefined;
  let vy: number;
  if (typeof viewport.convertToViewportRectangle === "function") {
    const converted = viewport.convertToViewportRectangle([0, topY, 1, topY]);
    if (!converted || converted.length !== 4 || !Number.isFinite(converted[1])) {
      return undefined;
    }
    vy = Math.min(converted[1], converted[3]);
  } else if (Array.isArray(viewport.transform) && viewport.transform.length === 6) {
    const [, , , d, , f] = viewport.transform;
    vy = d * topY + f;
  } else {
    vy = viewport.height - topY;
  }
  const frac = vy / viewport.height;
  if (!Number.isFinite(frac)) return undefined;
  return clamp01(frac);
}

export async function resolvePdfDestinationPage(
  doc: Pick<PdfDocument, "getDestination" | "getPageIndex" | "numPages">,
  dest: string | unknown[] | null | undefined,
  action: string | null | undefined,
  currentLocator: number,
  totalPages?: number,
  fallbackViewport?: ViewportLike | null,
): Promise<{ locator: number; topFraction?: number } | null> {
  const maxPages = Math.max(1, totalPages || doc.numPages || 1);

  if (typeof action === "string" && action.trim()) {
    const target = namedActionTarget(action.trim(), currentLocator, maxPages);
    if (target !== null) return { locator: target };
  }

  if (!dest) return null;

  try {
    let explicit: unknown[] | null = null;
    if (typeof dest === "string") {
      if (typeof doc.getDestination !== "function") return null;
      const resolved = await doc.getDestination(dest);
      if (Array.isArray(resolved)) explicit = resolved;
    } else if (Array.isArray(dest)) {
      explicit = dest;
    }
    if (!explicit || explicit.length === 0) return null;

    const pageRef = explicit[0];
    let pageIndex = -1;
    if (typeof pageRef === "number" && Number.isInteger(pageRef)) {
      pageIndex = pageRef;
    } else if (
      pageRef &&
      typeof pageRef === "object" &&
      typeof doc.getPageIndex === "function"
    ) {
      pageIndex = await doc.getPageIndex(pageRef as Parameters<PdfDocument["getPageIndex"]>[0]);
    }
    if (!Number.isInteger(pageIndex) || pageIndex < 0) return null;

    const locator = Math.min(maxPages, Math.max(1, pageIndex + 1));
    const topUserY = extractDestTopUserCoord(explicit);
    const topFraction =
      topUserY !== null ? topFractionFromUserY(topUserY, fallbackViewport) : undefined;
    return topFraction !== undefined ? { locator, topFraction } : { locator };
  } catch {
    return null;
  }
}

export async function extractPdfPageLinks(
  doc: Pick<PdfDocument, "getDestination" | "getPageIndex" | "numPages">,
  page: Pick<PdfPageProxy, "getViewport"> & {
    getAnnotations?: (params?: { intent?: string }) => Promise<unknown[]>;
  },
  locator: number,
  totalPages?: number,
  signal?: AbortSignal,
): Promise<PdfInternalLink[]> {
  if (signal?.aborted) return [];
  if (typeof page.getAnnotations !== "function") return [];

  let annotations: unknown[];
  try {
    annotations = await page.getAnnotations({ intent: "display" });
  } catch {
    return [];
  }
  if (signal?.aborted || !Array.isArray(annotations) || annotations.length === 0) {
    return [];
  }

  const viewport = page.getViewport({ scale: 1 }) as unknown as ViewportLike;
  const links: PdfInternalLink[] = [];
  const destCache = new Map<string, { locator: number; topFraction?: number } | null>();

  for (let i = 0; i < annotations.length; i += 1) {
    if (signal?.aborted) return [];
    const raw = annotations[i] as PdfLinkAnnotationLike | null;
    if (!raw || raw.subtype !== "Link") continue;
    // Skip external-only links so clicking never leaves the app.
    if (!raw.dest && !raw.action) continue;
    if (!Array.isArray(raw.rect) || raw.rect.length !== 4) continue;

    const box = pdfRectToNormalisedBox(raw.rect, viewport);
    if (!box) continue;

    let resolved: { locator: number; topFraction?: number } | null = null;
    if (typeof raw.dest === "string") {
      if (destCache.has(raw.dest)) {
        resolved = destCache.get(raw.dest) ?? null;
      } else {
        resolved = await resolvePdfDestinationPage(
          doc,
          raw.dest,
          raw.action,
          locator,
          totalPages,
          viewport,
        );
        destCache.set(raw.dest, resolved);
      }
    } else {
      resolved = await resolvePdfDestinationPage(
        doc,
        raw.dest,
        raw.action,
        locator,
        totalPages,
        viewport,
      );
    }

    if (signal?.aborted) return [];
    if (!resolved) continue;

    links.push({
      id: raw.id ? String(raw.id) : `link-${locator}-${i}`,
      rect: box,
      targetLocator: resolved.locator,
      ...(resolved.topFraction !== undefined
        ? { destTopFraction: resolved.topFraction }
        : {}),
      ...(typeof raw.title === "string" && raw.title.trim()
        ? { title: raw.title.trim() }
        : {}),
    });
  }

  return links;
}
