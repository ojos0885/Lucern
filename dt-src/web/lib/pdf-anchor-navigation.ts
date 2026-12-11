import {
  READING_MATERIALS,
  readingMaterialRoute,
} from "@/lib/learning-routes";
import { writeReaderTarget, type ReaderTarget } from "@/lib/reader-target";
import {
  activeWorkspaceId,
  navigateTask,
  scopedUrl,
} from "@/lib/workspace-scope";
import {
  clampFallbackQuote,
  normalizeBboxTo1000,
  normalizeWorkspaceId,
  type PdfPreciseAnchor,
} from "@/shared/reading/pdf-precise-anchor";

function appendQueryParam(path: string, key: string, value: string): string {
  const origin =
    typeof window === "undefined"
      ? "http://workspace.local"
      : window.location.origin;
  const url = new URL(path, origin);
  url.searchParams.set(key, value);
  return `${url.pathname}${url.search}${url.hash}`;
}

/**
 * Open a `PdfPreciseAnchor` in the PDF reader, preserving both
 * `content_workspace_id` (content store / `dt_workspace`) and
 * `reading_collection_id` (`/learning/reading/[workspaceId]`), scaling `[0..1]`
 * `bbox_norm` to the `0..1000` grid, and requesting `upper_third` scroll
 * alignment with first-frame bbox rendering.
 */
export function openPdfPreciseAnchor(
  anchor: PdfPreciseAnchor,
  push: (path: string) => void,
): string {
  const contentWs = normalizeWorkspaceId(anchor.content_workspace_id);
  const collectionId = (anchor.reading_collection_id ?? "").trim();
  const materialId = (anchor.material_id ?? "").trim();
  const page = Math.max(1, Math.floor(Number(anchor.page_1based) || 1));
  const bbox1000 = normalizeBboxTo1000(anchor.bbox_norm) ?? undefined;
  const quote = clampFallbackQuote(anchor.fallback_quote, 200);
  const preferBbox = Boolean(bbox1000);

  writeReaderTarget({
    ...(collectionId ? { workspaceId: collectionId } : {}),
    contentWorkspaceId: contentWs,
    materialId,
    page,
    ...(bbox1000 ? { bbox: bbox1000, bboxSpace: "normalised" as const } : {}),
    ...(quote ? { quote } : {}),
    ...(anchor.sha256 ? { sha256: anchor.sha256 } : {}),
    ...(anchor.quote_hash ? { quoteHash: anchor.quote_hash } : {}),
    ...(anchor.source_kind === "locator_only" && !bbox1000 && !quote
      ? { locatorOnly: true }
      : {}),
    scrollAlign: "upper_third",
    preferBbox,
    ts: Date.now(),
  });

  const baseRoute = collectionId
    ? readingMaterialRoute(collectionId, materialId, contentWs)
    : `${READING_MATERIALS}?material=${encodeURIComponent(materialId)}`;
  const withUnit = appendQueryParam(baseRoute, "unit", String(page));
  const targetUrl = scopedUrl(withUnit, contentWs);

  navigateTask(targetUrl, push);
  return targetUrl;
}

/** Reject a parked handoff if it explicitly targets a different content workspace. */
export function filterHandoffForWorkspace(
  handoff: ReaderTarget | null,
  currentWorkspaceId = activeWorkspaceId(),
): ReaderTarget | null {
  if (!handoff) return null;
  if (
    handoff.contentWorkspaceId !== undefined &&
    normalizeWorkspaceId(handoff.contentWorkspaceId) !==
      normalizeWorkspaceId(currentWorkspaceId)
  ) {
    return null;
  }
  return handoff;
}

/** Resolve `scrollAlign` and `preferBbox` jump options from URL query or parked handoff. */
export function resolveAnchorJumpOptions(
  query: string,
  handoff: ReaderTarget | null,
  requestedBbox?: number[],
  requestedBboxSpace?: "normalised",
): { scrollAlign?: "top" | "upper_third"; preferBbox: boolean } {
  const sp = new URLSearchParams(query);
  const fromQueryAlign = sp.get("scrollAlign")?.trim();
  const scrollAlign =
    fromQueryAlign === "upper_third" || fromQueryAlign === "top"
      ? fromQueryAlign
      : handoff?.scrollAlign === "upper_third" || handoff?.scrollAlign === "top"
        ? handoff.scrollAlign
        : undefined;
  const preferBbox =
    sp.get("preferBbox") === "1"
      ? true
      : handoff?.preferBbox !== undefined
        ? Boolean(handoff.preferBbox)
        : Boolean(
            requestedBbox?.length === 4 && requestedBboxSpace === "normalised",
          );
  return { scrollAlign, preferBbox };
}
