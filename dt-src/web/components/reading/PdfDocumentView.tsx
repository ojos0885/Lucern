"use client";

import dynamic from "next/dynamic";
import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  pdfjsCMapUrl,
  pdfjsWasmUrl,
  type PdfDocument,
} from "@/lib/pdfjs-loader";
import { acquireSharedPdfDocument } from "@/lib/pdf-shared-document";
import type {
  AnnotationColor,
  AnnotationItem,
  NormalisedRect,
  ReadingTextSelector,
} from "@/lib/reading-api";
import type { ReaderTheme } from "@/lib/reading-display-preferences";
import { domMatchForQuote, type QuoteRange } from "@/lib/reading-quote-locator";
import {
  cleanQuote,
  selectionTextWithoutLineNumbers,
  locatorOfSelection,
  normaliseRects,
} from "@/lib/reading-selection";
import type { NormalisedBox } from "@/lib/pdf-page-geometry";
import { clampPdfZoom, stepPdfZoom } from "@/lib/reading-zoom";
import {
  extractHoverReferenceTarget,
  shouldAllowHoverPeek,
} from "@/lib/pdf-hover-peek";
const PdfImageZoomOverlay = dynamic(
  () => import("./PdfImageZoomOverlay").then(m => m.PdfImageZoomOverlay),
  { ssr: false },
);
const PdfRegionPatchOverlay = dynamic(
  () =>
    import("@/features/reading-patches/components/PdfRegionPatchOverlay").then(
      m => m.PdfRegionPatchOverlay,
    ),
  { ssr: false },
);
import { PageLayoutIndex } from "@/lib/pdf-layout-index";
import { pdfScheduler } from "@/lib/pdf-render-scheduler";
import { pdfPageCache } from "@/lib/pdf-worker-pages";
import { READER_CLEAR_FLASH_EVENT } from "@/lib/reading-reader-action";
import { normalizeBboxTo01 } from "@/shared/reading/pdf-precise-anchor";
import { PdfPage } from "./PdfPage";

import { PdfMarqueeLayer } from "./PdfMarqueeLayer";

// Work scheduling, independent of UI animation durations and reduced motion.
const ZOOM_SETTLE_MS = 140;
const EMPTY_ANNOTATIONS: AnnotationItem[] = [];
const PAGE_GAP = 16;

export interface SelectionPayload {
  locator: number;
  quote: string;
  /**
   * The quote as reading text, when the page put something that is not text
   * into it (margin line numbers). Questions carry this; marks keep `quote`.
   */
  text?: string;
  rects: NormalisedRect[];
  sourceAnchor?: string;
  selectors?: ReadingTextSelector[];
  /** Viewport coordinates of the selection, for popover placement. */
  anchor: { x: number; y: number };
}

export interface JumpRequest {
  locator: number;
  quote?: string;
  /** Code point offset in a verified reflowed source, not a PDF coordinate. */
  quoteOffset?: number;
  /** Rect to highlight after landing: PDF points, or MinerU's 0–1000 grid. */
  bbox?: number[];
  /** The rect's coordinate space when the caller already knows it. */
  bboxSpace?: "normalised";
  /** Vertical scroll alignment on arrival (`"upper_third"` places target `y0` at 1/3 viewport height). */
  scrollAlign?: "top" | "upper_third";
  /** When true and `bbox` is provided, render bbox highlight immediately without polling `.textLayer`. */
  preferBbox?: boolean;
  /** The caller already draws a region frame. Use the box for positioning only. */
  positionOnly?: boolean;
  /** Semantic color synced with Concept Map / Knowledge Sheet node clicks. */
  flashColor?: AnnotationColor;
  /** Play a same-color pulse animation on arrival. */
  pulse?: boolean;
  /** Changes on every request so repeats of the same target still fire. */
  nonce: number;
}

/**
 * Compute target `scrollTop` for a destination page and optional normalized
 * `[0..1]` bbox, shared by both `scrollToLocator()` and
 * `acknowledgeDestination()` so arrival alignment never snaps back to page top.
 */
export function computeTargetScrollTop(
  root: HTMLElement,
  pageEl: HTMLElement,
  bboxNorm01?: [number, number, number, number] | null,
  scrollAlign?: "top" | "upper_third",
): number {
  const maxScroll = Math.max(0, root.scrollHeight - root.clientHeight);
  const rootTop = root.getBoundingClientRect().top;
  if (scrollAlign === "upper_third" && bboxNorm01 && bboxNorm01.length === 4) {
    const box =
      pageEl.querySelector<HTMLElement>("[data-reader-page-box]") ?? pageEl;
    const boxRect = box.getBoundingClientRect();
    if (boxRect.height > 0) {
      const y0 = Math.max(
        0,
        Math.min(1, Math.min(bboxNorm01[1], bboxNorm01[3])),
      );
      const targetInBox =
        boxRect.top - rootTop + root.scrollTop + y0 * boxRect.height;
      const expected = targetInBox - root.clientHeight / 3;
      return Math.max(0, Math.min(maxScroll, expected));
    }
  }
  const expected =
    pageEl.getBoundingClientRect().top - rootTop + root.scrollTop - PAGE_GAP;
  return Math.max(0, Math.min(maxScroll, expected));
}

type BboxSpace = "auto" | "page" | "normalised";

function fullPageBounds(page: HTMLElement) {
  const coordinateBox =
    page.querySelector<HTMLElement>("[data-reader-page-box]") ?? page;
  return coordinateBox.getBoundingClientRect();
}

/**
 * Split a citation excerpt into needles the rendered text layer can match.
 *
 * A visual slice is stored by the loader as
 *
 *   `[Source visual] <file>: <caption>\nContext: <surrounding text>`
 *
 * and the card wraps that onto one line. Searching the whole string can never
 * succeed — the marker and the file name are not printed on the page — but the
 * caption is, and its figure label (`Fig. 3.1 …`) still matches the text layer
 * even when the maths inside the caption was transcribed differently. So the
 * caption is tried first, then the shortened label.
 */
export interface QuoteTarget {
  /** Needles to try against the text layer, strongest first. */
  needles: string[];
  /** True when the excerpt is a visual (figure/table) slice. */
  visual: boolean;
}

const VISUAL_MARKER = /^\s*\[source\s+(?:visual|figure|table|image)\]\s*/i;
const FILE_PREFIX = /^[^:\n]{1,160}\.(?:pdf|epub|docx?|md|txt|html?):\s*/i;
/** The loader's placeholder for an uncaptioned figure — never printed. */
const GENERIC_CAPTION = /^source\s+(?:figure|table|image|visual)\b/i;
/** A caption's label, which is usually its most reliably printed part. */
const CAPTION_LABEL =
  /^(?:fig(?:ure)?\.?|table|tab\.?|eq(?:uation)?\.?|example|图|表)\s*\(?\d+(?:[.\-\u2013]\d+)?\)?/i;

export function quoteTarget(quote: string | undefined): QuoteTarget {
  const raw = (quote ?? "").trim();
  if (!raw) return { needles: [], visual: false };
  const marker = VISUAL_MARKER.exec(raw);
  if (!marker) return { needles: [raw], visual: false };

  let rest = raw.slice(marker[0].length).trim();
  const file = FILE_PREFIX.exec(rest);
  if (file) rest = rest.slice(file[0].length).trim();
  // `Context:` is the loader's surrounding prose, often from another page.
  const contextAt = rest.search(/\bContext\s*:/i);
  const caption = (contextAt >= 0 ? rest.slice(0, contextAt) : rest).trim();
  const needles: string[] = [];
  if (caption && !GENERIC_CAPTION.test(caption)) {
    needles.push(caption);
    const label = CAPTION_LABEL.exec(caption);
    if (label && label[0].length < caption.length) needles.push(label[0]);
  }
  return { needles, visual: true };
}

/** Visual blocks are recorded on a 0–1000 grid over the page by MinerU. */
function fitsGrid(values: number[]): boolean {
  return values.every(
    value => Number.isFinite(value) && value >= -1 && value <= 1001,
  );
}

async function bboxRects(
  doc: PdfDocument,
  locator: number,
  bbox: number[],
  space: BboxSpace = "auto",
): Promise<NormalisedRect[] | null> {
  try {
    // Use the shared page cache without calling raw `cleanup()` directly so
    // dual split panes viewing the same page never tear down each other's proxy.
    const page = await pdfPageCache(doc).get(locator);
    const viewport = page.getViewport({ scale: 1 });
    if (!viewport.width || !viewport.height) return null;
    const [x0, y0, x1, y1] = bbox;
    const width = viewport.width;
    const height = viewport.height;
    let left = Math.min(x0, x1);
    let right = Math.max(x0, x1);
    let top = Math.min(y0, y1);
    let bottom = Math.max(y0, y1);
    const slack = Math.max(4, width * 0.02);
    const finite = [left, top, right, bottom].every(value =>
      Number.isFinite(value),
    );
    if (!finite) return null;
    // The retrieval layer records visual blocks on a 0–1000 grid, not in
    // points: `[217, 171, 697, 227]` on a 612×792 page has x=697 "out of" 612.
    // That is a normalised rect, not an off-page one, so scale it instead of
    // discarding it — discarding is exactly what left citation jumps landing on
    // a page with no mark at all. A rect that genuinely overflows the page is
    // still rejected below, after scaling.
    const outOfPage = right > width + slack || bottom > height + slack;
    const grid = fitsGrid([left, top, right, bottom]);
    const scale =
      space === "normalised" || (space === "auto" && grid && outOfPage);
    if (scale) {
      if (!grid) return null;
      left = (left / 1000) * width;
      right = (right / 1000) * width;
      top = (top / 1000) * height;
      bottom = (bottom / 1000) * height;
    }
    // A mark that lands off-page is worse than no mark: it clips into a line at
    // the page edge and looks like a highlighting bug, so a rect is only
    // trusted when it provably fits this page's box (after any conversion).
    const ordered = right > left && bottom > top;
    const inside =
      left >= -slack &&
      top >= -slack &&
      right <= width + slack &&
      bottom <= height + slack;
    const area = (right - left) * (bottom - top);
    // A box covering most of the page is a mis-scaled whole page, not a passage.
    const plausible = area > 0 && area <= width * height * 0.6;
    if (!ordered || !inside || !plausible) return null;
    // [left, top, right, bottom] in page fractions — the same edge-based shape
    // `normaliseRects` produces for quote marks; `AnnotationLayer` subtracts the
    // edges to get a size, so returning [x, y, w, h] here collapsed the mark to
    // zero height.
    return [
      [
        Math.max(0, left) / width,
        Math.max(0, top) / height,
        Math.min(width, right) / width,
        Math.min(height, bottom) / height,
      ],
    ];
  } catch {
    return null;
  }
}

export interface PdfDocumentViewProps {
  materialId: string;
  materialTitle?: string;
  materialKind?: "general" | "paper";
  unitCount: number;
  annotations: AnnotationItem[];
  jump: JumpRequest | null;
  onJumpSettled?: (nonce: number) => void;
  highlightedAnnotationId?: string | null;
  readerTheme?: ReaderTheme;
  hideEmbeddedAnnotations?: boolean;
  cropMargins?: boolean;
  /** User-controlled zoom multiplier (0.75–2.25; 1 = fit width). */
  zoomScale?: number;
  onZoomChange?: (nextScale: number) => void;
  resonantPage?: number | null;
  snipMode?: boolean;
  lockedHighlight?: boolean;
  onExitSnipMode?: () => void;
  inkMode?: boolean;
  onInkModeChange?: (enabled: boolean) => void;
  scratchpadOpen?: boolean;
  onScratchpadOpenChange?: (open: boolean) => void;
  onSaveAreaExcerpt?: (payload: {
    locator: number;
    rects: NormalisedRect[];
    bbox: [number, number, number, number];
  }) => Promise<boolean>;
  onSelection: (payload: SelectionPayload | null) => void;
  onAnnotationClick?: (annotation: AnnotationItem) => void;
  onVisibleLocatorChange?: (locator: number) => void;
  hoverPeekEnabled?: boolean;
  onHoverPeek?: (payload: {
    locator: number;
    quote: string;
    anchor: { x: number; y: number };
  }) => void;
  onDismissHoverPeek?: () => void;
  workspaceId?: string;
  materialRevision?: number;
  onRegionPatchApplied?: (revision: number) => void;
  /** Additional tools use the same virtual page bounds and zoom as the canvas. */
  pageOverlay?: (page: number) => ReactNode;
  /** Identifies the viewport when Zotero-style split screen is active. */
  paneId?: "primary" | "secondary";
  /** Strict render window radius (pages mounted on each side of visible page; default ±2). */
  renderWindowRadius?: number;
  /** Number of concurrent split panes sharing VRAM (1 or 2). */
  splitPaneCount?: number;
  /** Notifies ReaderPane when the user focuses/scrolls/clicks inside this viewport. */
  onPaneActivate?: () => void;
  /** Notifies ReaderPane when an internal PDF hyperlink is clicked. */
  onInternalLinkJump?: (target: {
    locator: number;
    sourceLocator: number;
    topFraction?: number;
  }) => void;
  /** Optional callback delivering PDF.js `/PageLabels` when backend manifest lacked them. */
  onPageLabelsDetected?: (labels: string[]) => void;
}

/**
 * Scrolling PDF view with windowed rendering.
 *
 * Every page is laid out at its real height from the start (measured from page
 * one and refined as pages render), so the scrollbar is honest and jumping to a
 * locator lands in the right place without rendering the pages in between. Only
 * pages near the viewport hold a canvas — a 600-page book would otherwise
 * exhaust canvas memory long before the user reached the end.
 */
export const PdfDocumentView = memo(function PdfDocumentView({
  materialId,
  materialTitle,
  materialKind = "general",
  unitCount,
  annotations,
  jump,
  onJumpSettled,
  highlightedAnnotationId,
  readerTheme = "auto",
  hideEmbeddedAnnotations = false,
  cropMargins = false,
  zoomScale = 1,
  onZoomChange,
  resonantPage = null,
  snipMode = false,
  lockedHighlight = false,
  onExitSnipMode,
  inkMode = false,
  onInkModeChange,
  scratchpadOpen = false,
  onScratchpadOpenChange,
  onSaveAreaExcerpt,
  onSelection,
  onAnnotationClick,
  onVisibleLocatorChange,
  hoverPeekEnabled = true,
  onHoverPeek,
  onDismissHoverPeek,
  workspaceId,
  materialRevision,
  onRegionPatchApplied,
  pageOverlay,
  paneId = "primary",
  renderWindowRadius,
  splitPaneCount = 1,
  onPaneActivate,
  onInternalLinkJump,
  onPageLabelsDetected,
}: PdfDocumentViewProps) {
  const effectiveRenderWindowRadius =
    renderWindowRadius ?? (splitPaneCount > 1 ? 2 : 3);
  const { t } = useTranslation();
  const tRef = useRef(t);
  useEffect(() => {
    tRef.current = t;
  }, [t]);
  const onJumpSettledRef = useRef(onJumpSettled);
  useEffect(() => {
    onJumpSettledRef.current = onJumpSettled;
  }, [onJumpSettled]);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const ignoreVelocityUntilRef = useRef(0);
  // Loaded document and load error are both tagged with the material they
  // belong to, so switching documents invalidates them by derivation instead of
  // by a synchronous reset inside the effect (which would cascade a render).
  const [loaded, setLoaded] = useState<{
    materialId: string;
    doc: PdfDocument;
    ratio: number;
  } | null>(null);
  const [loadError, setLoadError] = useState<{
    materialId: string;
    message: string;
  } | null>(null);
  const [pageWidth, setPageWidth] = useState(0);
  const committedWidthRef = useRef(0);
  const previewRef = useRef<HTMLDivElement | null>(null);
  const resizeAnchorRef = useRef<{
    doc: PdfDocument;
    locator: number;
    fraction: number;
    viewportOffset: number;
  } | null>(null);
  const [visibleLocator, setVisibleLocator] = useState(1);
  const [exposedNeighbour, setExposedNeighbour] = useState<number | null>(null);
  const [settledVisibleLocator, setSettledVisibleLocator] = useState(1);
  const [movingFast, setMovingFast] = useState(false);
  const isScrollingRef = useRef(false);
  const [background, setBackground] = useState(false);
  const [layoutRevision, setLayoutRevision] = useState(0);
  const annotationsByPage = useMemo(() => {
    const pages = new Map<number, AnnotationItem[]>();
    for (const item of annotations) {
      const list = pages.get(item.locator);
      if (list) list.push(item);
      else pages.set(item.locator, [item]);
    }
    return pages;
  }, [annotations]);
  // A picture the reader clicked, awaiting the full-screen preview.
  const [zoomTarget, setZoomTarget] = useState<{
    locator: number;
    box: NormalisedBox;
  } | null>(null);
  const onImageClick = useCallback(
    (locator: number, box: NormalisedBox) => setZoomTarget({ locator, box }),
    [],
  );
  // Tagged with the jump's nonce for the same reason: a stale flash cannot
  // outlive the request that produced it.
  const [flash, setFlash] = useState<{
    nonce: number;
    locator: number;
    rects: NormalisedRect[];
    /** How the mark was located; exposed for tests and the reader's a11y tree. */
    mode?: QuoteRange["mode"] | "bbox" | "semantic";
    color?: AnnotationColor;
    pulse?: boolean;
  } | null>(null);
  const [fallbackNotice, setFallbackNotice] = useState<{
    nonce: number;
    locator: number;
  } | null>(null);
  // Survives the jump's cleanup so an in-flight bbox measurement can still land.
  const flashNonceRef = useRef(0);
  const activeScrollBboxRef = useRef<[number, number, number, number] | null>(
    null,
  );
  const clearFlash = useCallback(() => {
    flashNonceRef.current += 1;
    setFlash(null);
    setFallbackNotice(null);
  }, []);

  useEffect(() => {
    const onClearFlash = (event: Event) => {
      const targetLocator = (event as CustomEvent<{ locator?: number }>).detail
        ?.locator;
      setFlash(current => {
        if (!current) return current;
        if (targetLocator !== undefined && current.locator !== targetLocator) {
          return current;
        }
        flashNonceRef.current += 1;
        return null;
      });
      setFallbackNotice(current => {
        if (!current) return current;
        if (targetLocator !== undefined && current.locator !== targetLocator) {
          return current;
        }
        return null;
      });
    };
    window.addEventListener(READER_CLEAR_FLASH_EVENT, onClearFlash);
    return () =>
      window.removeEventListener(READER_CLEAR_FLASH_EVENT, onClearFlash);
  }, []);

  // Make Escape available in the same commit that exposes the highlight.
  const canDismissFlash = Boolean(flash || fallbackNotice);
  useLayoutEffect(() => {
    if (!canDismissFlash) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || event.key !== "Escape") return;
      if (
        event.target instanceof Element &&
        event.target.closest(
          'input, textarea, select, [contenteditable="true"], [role="dialog"]',
        )
      ) {
        return;
      }
      clearFlash();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [canDismissFlash, clearFlash]);

  const shownFallbackNonceRef = useRef<number | null>(null);
  const activeFallbackNotice =
    fallbackNotice && fallbackNotice.locator === visibleLocator
      ? fallbackNotice
      : null;

  useEffect(() => {
    if (!fallbackNotice) {
      shownFallbackNonceRef.current = null;
      return;
    }
    if (visibleLocator === fallbackNotice.locator) {
      shownFallbackNonceRef.current = fallbackNotice.nonce;
    } else if (shownFallbackNonceRef.current === fallbackNotice.nonce) {
      const clearTimer = window.setTimeout(() => {
        setFallbackNotice((curr) =>
          curr?.nonce === fallbackNotice.nonce ? null : curr,
        );
      }, 0);
      return () => window.clearTimeout(clearTimer);
    }
    const timer = window.setTimeout(() => {
      setFallbackNotice((curr) =>
        curr?.nonce === fallbackNotice.nonce ? null : curr,
      );
    }, 4500);
    return () => window.clearTimeout(timer);
  }, [fallbackNotice, visibleLocator]);

  const doc = loaded?.materialId === materialId ? loaded.doc : null;
  const fallbackRatio =
    loaded?.materialId === materialId ? loaded.ratio : 1.414; // A4 until measured
  const error = loadError?.materialId === materialId ? loadError.message : null;

  const onPageLabelsDetectedRef = useRef(onPageLabelsDetected);
  useEffect(() => {
    onPageLabelsDetectedRef.current = onPageLabelsDetected;
  }, [onPageLabelsDetected]);

  // -- document ------------------------------------------------------------

  useEffect(() => {
    let cancelled = false;
    const handle = acquireSharedPdfDocument(materialId, {
      revision: materialRevision,
      wasmUrl: pdfjsWasmUrl(),
      cMapUrl: pdfjsCMapUrl(),
      cMapPacked: true,
      disableAutoFetch: true,
      disableStream: true,
      rangeChunkSize: 1 << 20,
      canvasMaxAreaInBytes: 64 * 1024 * 1024,
    });

    void handle.promise
      .then((opened) => {
        if (cancelled) return;
        if (opened.pageLabels && opened.pageLabels.length > 0) {
          onPageLabelsDetectedRef.current?.(opened.pageLabels);
        }
        setLoaded({
          materialId,
          doc: opened.doc,
          ratio: opened.ratio,
        });
      })
      .catch((caught) => {
        if (cancelled) return;
        setLoadError({
          materialId,
          message:
            caught instanceof Error
              ? caught.message
              : tRef.current("This document could not be opened."),
        });
      });

    return () => {
      cancelled = true;
      // Release this pane's reference; destroys the worker task once the last pane closes.
      handle.release();
    };
  }, [materialId, materialRevision]);

  // -- width ---------------------------------------------------------------

  const safeZoom = clampPdfZoom(zoomScale);
  const [committedZoom, setCommittedZoom] = useState(safeZoom);
  const effectivePageWidth =
    pageWidth > 0 ? Math.max(240, Math.round(pageWidth * committedZoom)) : 0;
  // Measurements are document-specific. Switching between Fit text and Fit
  // page must never reuse cropped ratios as full-page geometry or vice versa.
  const measurements = useMemo(() => ({
    pageKey: (locator: number) => materialId + ":" + locator,
    full: new Map<number, number>(),
    cropped: new Map<number, number>(),
  }), [materialId]);
  const measuredRatios = cropMargins ? measurements.cropped : measurements.full;
  const layoutIndex = useMemo(
    () => new PageLayoutIndex(unitCount, effectivePageWidth, fallbackRatio, PAGE_GAP, measuredRatios),
    [unitCount, effectivePageWidth, fallbackRatio, measuredRatios],
  );
  const layoutIndexRef = useRef(layoutIndex);
  useLayoutEffect(() => {
    layoutIndexRef.current = layoutIndex;
  }, [layoutIndex]);
  const onPageRatio = useCallback(
    (locator: number, ratio: number) => {
      const root = scrollRef.current;
      const anchor =
        root && layoutIndex.locatorAt(Math.max(0, root.scrollTop - PAGE_GAP));
      const delta = layoutIndex.setRatio(locator, ratio);
      if (!delta) return;
      if (root && anchor && locator < anchor) root.scrollTop += delta;
      setLayoutRevision(n => n + 1);
    },
    [layoutIndex],
  );
  useEffect(() => {
    let timeout: number | undefined;
    const onVisibility = () => {
      clearTimeout(timeout);
      if (document.hidden)
        timeout = window.setTimeout(() => setBackground(true), 30000);
      else setBackground(false);
    };
    onVisibility();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearTimeout(timeout);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);
  useEffect(() => {
    if (doc && background) pdfPageCache(doc).retainOnly(visibleLocator);
  }, [doc, background, visibleLocator]);

  const captureAnchor = useCallback(() => {
    const root = scrollRef.current;
    if (!root || !doc || resizeAnchorRef.current) return;
    const anchor = layoutIndexRef.current.anchorAt(root.scrollTop, root.clientHeight);
    if (anchor) resizeAnchorRef.current = { doc, ...anchor };
  }, [doc]);

  // Preview and commit around the same line on the active page. Read
  // the old layout again at commit in case the user scrolled during zoom.
  useLayoutEffect(() => {
    const preview = previewRef.current;
    const root = scrollRef.current;
    if (!preview || !root || safeZoom === committedZoom) return;
    const anchor = layoutIndexRef.current.anchorAt(root.scrollTop, root.clientHeight);
    const origin = root.scrollTop - PAGE_GAP + (anchor?.viewportOffset ?? 0);
    preview.style.transformOrigin = `center ${origin}px`;
    return () => { preview.style.transformOrigin = ""; };
  }, [safeZoom, committedZoom, doc, effectivePageWidth]);
  useEffect(() => {
    if (safeZoom === committedZoom) return;
    const timer = window.setTimeout(() => {
      captureAnchor();
      setCommittedZoom(safeZoom);
    }, ZOOM_SETTLE_MS);
    return () => window.clearTimeout(timer);
  }, [safeZoom, committedZoom, captureAnchor]);

  const safeZoomRef = useRef(safeZoom);
  useLayoutEffect(() => {
    safeZoomRef.current = safeZoom;
  }, [safeZoom]);
  const modifierHeldRef = useRef(false);

  useEffect(() => {
    if (!onZoomChange) {
      modifierHeldRef.current = false;
      return;
    }
    const element = scrollRef.current;
    if (!element) return;

    let ctrlWheelAttached = false;
    let pinchAcc = 0;
    let pinchResetTimer: number | null = null;

    const normalizeWheelDeltaY = (event: WheelEvent) => {
      if (event.deltaMode === 1) return event.deltaY * 32;
      if (event.deltaMode === 2) return event.deltaY * 400;
      return event.deltaY;
    };

    const applyZoomDelta = (event: WheelEvent) => {
      const normalizedDeltaY = normalizeWheelDeltaY(event);
      if (normalizedDeltaY === 0) return;

      const absDelta = Math.abs(normalizedDeltaY);
      if (absDelta >= 40) {
        // Discrete mouse wheel notch or full synthetic pinch tick: step immediately.
        pinchAcc = 0;
        onZoomChange(stepPdfZoom(safeZoomRef.current, normalizedDeltaY < 0 ? 1 : -1));
        return;
      }

      // Smooth high-frequency trackpad pinch: accumulate until crossing step threshold.
      if (Math.sign(pinchAcc) !== 0 && Math.sign(pinchAcc) !== Math.sign(normalizedDeltaY)) {
        pinchAcc = 0;
      }
      pinchAcc += normalizedDeltaY;
      if (pinchResetTimer !== null) window.clearTimeout(pinchResetTimer);
      pinchResetTimer = window.setTimeout(() => {
        pinchAcc = 0;
        pinchResetTimer = null;
      }, 220);

      const PINCH_STEP_THRESHOLD = 38;
      if (Math.abs(pinchAcc) >= PINCH_STEP_THRESHOLD) {
        const direction = pinchAcc < 0 ? 1 : -1;
        pinchAcc -= Math.sign(pinchAcc) * PINCH_STEP_THRESHOLD;
        onZoomChange(stepPdfZoom(safeZoomRef.current, direction));
      }
    };

    const onCtrlWheel = (event: WheelEvent) => {
      if ((!event.ctrlKey && !event.metaKey) || event.deltaY === 0) return;
      event.preventDefault();
      applyZoomDelta(event);
    };

    const onPinchWheel = (event: WheelEvent) => {
      if (modifierHeldRef.current) return;
      if ((!event.ctrlKey && !event.metaKey) || event.deltaY === 0) return;
      applyZoomDelta(event);
    };

    const attachCtrlWheel = () => {
      modifierHeldRef.current = true;
      if (!ctrlWheelAttached) {
        element.addEventListener("wheel", onCtrlWheel, { passive: false });
        ctrlWheelAttached = true;
      }
    };

    const detachCtrlWheel = () => {
      modifierHeldRef.current = false;
      if (ctrlWheelAttached) {
        element.removeEventListener("wheel", onCtrlWheel);
        ctrlWheelAttached = false;
      }
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Control" || event.key === "Meta") {
        attachCtrlWheel();
      }
    };

    const onKeyUp = (event: KeyboardEvent) => {
      if (event.key === "Control" || event.key === "Meta") {
        if (!event.ctrlKey && !event.metaKey) {
          detachCtrlWheel();
        }
      }
    };

    const onBlur = () => {
      detachCtrlWheel();
    };

    const onVisibilityChange = () => {
      if (document.hidden) detachCtrlWheel();
    };

    // Keep zero passive:false wheel listeners on mount for true 60fps scrolling;
    // attach passive:false only while physical Control/Meta is held.
    element.addEventListener("wheel", onPinchWheel, { passive: true });
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    document.addEventListener("visibilitychange", onVisibilityChange);

    return () => {
      element.removeEventListener("wheel", onPinchWheel);
      detachCtrlWheel();
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      if (pinchResetTimer !== null) window.clearTimeout(pinchResetTimer);
    };
  }, [onZoomChange]);

  useLayoutEffect(() => {
    // ResizeObserver measures the available width before user zoom.
    committedWidthRef.current = pageWidth;
    const anchor = resizeAnchorRef.current;
    resizeAnchorRef.current = null;
    const root = scrollRef.current;
    if (!root || !anchor || anchor.doc !== doc || anchor.locator > layoutIndex.count) return;
    ignoreVelocityUntilRef.current = performance.now() + 250;
    root.scrollTop = Math.max(
      0,
      PAGE_GAP + layoutIndex.tops[anchor.locator] +
        anchor.fraction * layoutIndex.height(anchor.locator) - anchor.viewportOffset,
    );
  }, [doc, layoutIndex, pageWidth, committedZoom]);

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    let frame: number | null = null;
    let lastWidth = -1;
    let lastHeight = -1;
    const measure = () => {
      frame = null;
      const { clientWidth, clientHeight } = element;
      if (clientWidth === lastWidth && clientHeight === lastHeight) return;
      lastWidth = clientWidth;
      lastHeight = clientHeight;
      // Leave room for the scrollbar gutter and the page's own margin.
      const available = clientWidth - 48;
      const index = layoutIndexRef.current;
      const centre = index.locatorAt(element.scrollTop + element.clientHeight / 2 - PAGE_GAP);
      setExposedNeighbour(index.exposedNeighbour(centre, element.scrollTop, element.clientHeight));
      const nextWidth = Math.max(240, Math.min(1100, available));
      if (
        committedWidthRef.current > 0 &&
        Math.abs(nextWidth - committedWidthRef.current) <= 2
      ) {
        resizeAnchorRef.current = null;
        return;
      }
      captureAnchor();
      setPageWidth(nextWidth);
    };
    measure();
    // React's layout writes may themselves resize this surface. Read at most once
    // in the next frame, outside the observer's synchronous delivery loop.
    const observer = new ResizeObserver(() => {
      if (frame === null) frame = requestAnimationFrame(measure);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      if (frame !== null) cancelAnimationFrame(frame);
    };
  }, [captureAnchor]);

  // -- which page is on screen --------------------------------------------
  // Note: read via layoutIndexRef instead of useEffectEvent because React 19
  // SimpleMemoComponent (memo(fn)) skips updateQueue.events on re-renders.
  const readVisibleLocator = useCallback(
    (root: HTMLElement) =>
      layoutIndexRef.current.locatorAt(
        root.scrollTop + root.clientHeight / 2 - PAGE_GAP,
      ),
    [],
  );

  /**
   * Track the page on screen from scroll position, measured directly.
   *
   * Deliberately not an `IntersectionObserver`. That was the first
   * implementation and it does not fire at all in some embedded browsers — which
   * silently froze the render window at page 1, so scrolling to page 10 showed a
   * blank placeholder forever. Rect maths on a throttled scroll event has no
   * such dependency, and "which page covers the most of the viewport" is a
   * question it answers directly.
   */
  useEffect(() => {
    const root = scrollRef.current;
    if (!root || !doc) return;

    let frame = 0;
    let settle: number | undefined;
    let scrollSettle: number | undefined;
    let lastTop = root.scrollTop;
    let lastTime = performance.now();
    const measure = () => {
      frame = 0;
      const now = performance.now();
      const locator = readVisibleLocator(root);
      setExposedNeighbour(layoutIndex.exposedNeighbour(locator, root.scrollTop, root.clientHeight));
      const distance =
        Math.abs(root.scrollTop - lastTop) /
        Math.max(1, layoutIndex.height(locator));
      if (
        now >= ignoreVelocityUntilRef.current &&
        distance &&
        (distance * 1000) / Math.max(1, now - lastTime) > 2.5
      ) {
        setMovingFast(true);
        clearTimeout(settle);
        settle = window.setTimeout(() => setMovingFast(false), 80);
      }
      lastTop = root.scrollTop;
      lastTime = now;
      setVisibleLocator(prev => (prev === locator ? prev : locator));
      if (!isScrollingRef.current) {
        setSettledVisibleLocator(prev => (prev === locator ? prev : locator));
      }
    };
    const onScroll = () => {
      if (performance.now() >= ignoreVelocityUntilRef.current) {
        isScrollingRef.current = true;
        pdfScheduler.setScrolling(true);
        clearTimeout(scrollSettle);
        scrollSettle = window.setTimeout(() => {
          scrollSettle = undefined;
          isScrollingRef.current = false;
          pdfScheduler.setScrolling(false);
          const currentRoot = scrollRef.current;
          if (currentRoot) {
            const settled = readVisibleLocator(currentRoot);
            setSettledVisibleLocator(prev =>
              prev === settled ? prev : settled,
            );
          }
        }, 160);
      }
      if (!frame) frame = window.requestAnimationFrame(measure);
    };
    measure();
    root.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      root.removeEventListener("scroll", onScroll);
      clearTimeout(settle);
      clearTimeout(scrollSettle);
      setMovingFast(false);
      isScrollingRef.current = false;
      pdfScheduler.setScrolling(false);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [doc, layoutIndex, readVisibleLocator]);

  useEffect(() => {
    // A same-page citation still needs an arrival report to release the
    // parent's pending-position gate. Report the measured page, never the
    // requested target: a different-page jump may not have landed yet.
    onVisibleLocatorChange?.(visibleLocator);
  }, [visibleLocator, onVisibleLocatorChange, jump?.nonce]);

  const [settledJump, setSettledJump] = useState<number | null>(null);
  const jumpAnchor =
    jump && jump.nonce !== settledJump
      ? Math.min(unitCount, Math.max(1, jump.locator))
      : undefined;
  // PageLayoutIndex.window retains geometry, finished text and parsed pages
  // for ±3 and the jump target. At most three of them can own a canvas.
  const activePages = useMemo(() => {
    const pages = new Set([visibleLocator]);
    if (background || zoomTarget) return pages;
    // Search a pending citation before the scroll reaches its destination.
    if (jumpAnchor !== undefined) pages.add(jumpAnchor);
    if (movingFast) return pages;
    if (jumpAnchor !== undefined && Math.abs(jumpAnchor - visibleLocator) > 1) {
      pages.add(visibleLocator + Math.sign(jumpAnchor - visibleLocator));
    } else {
      pages.add(visibleLocator - 1);
      pages.add(visibleLocator + 1);
    }
    return pages;
  }, [background, movingFast, visibleLocator, jumpAnchor, zoomTarget]);

  // -- jumping -------------------------------------------------------------

  const scrollToLocator = useCallback(
    (
      locator: number,
      bboxNorm01?: [number, number, number, number] | null,
      scrollAlign?: "top" | "upper_third",
    ) => {
      const root = scrollRef.current;
      if (!root) return false;
      const target = root.querySelector<HTMLElement>(
        `[data-reader-unit="${locator}"]`,
      );
      if (!target) return false;
      // Assigned, never animated. Programmatic smooth scrolling is silently a
      // no-op in some embedded browsers, and `scroll-behavior` in CSS would make
      // this assignment inherit that failure — a citation jump that does nothing
      // is far worse than one that does not glide.
      ignoreVelocityUntilRef.current = performance.now() + 250;
      root.scrollTop = computeTargetScrollTop(
        root,
        target,
        bboxNorm01,
        scrollAlign,
      );
      return true;
    },
    [],
  );

  const annotationsByPageRef = useRef(annotationsByPage);
  useLayoutEffect(() => {
    annotationsByPageRef.current = annotationsByPage;
  }, [annotationsByPage]);

  const handleInternalLink = useCallback(
    (target: { locator: number; sourceLocator: number; topFraction?: number }) => {
      onPaneActivate?.();
      if (onInternalLinkJump) {
        onInternalLinkJump(target);
        return;
      }
      const clamped = Math.min(Math.max(1, target.locator), unitCount);
      if (!scrollToLocator(clamped)) {
        const root = scrollRef.current;
        if (root && unitCount > 1) {
          const index = layoutIndexRef.current;
          ignoreVelocityUntilRef.current = performance.now() + 250;
          root.scrollTop =
            index.totalHeight > 0
              ? Math.max(0, index.tops[clamped])
              : Math.max(
                  0,
                  ((clamped - 1) / (unitCount - 1)) *
                    (root.scrollHeight - root.clientHeight),
                );
        }
      }
      setVisibleLocator(clamped);
      setSettledVisibleLocator(clamped);
    },
    [onInternalLinkJump, onPaneActivate, scrollToLocator, unitCount],
  );

  useEffect(() => {
    if (!jump || !doc) return;
    const locator = Math.min(Math.max(1, jump.locator), unitCount);
    const nonce = jump.nonce;
    const flashColor = jump.flashColor;
    const flashPulse = Boolean(jump.pulse ?? Boolean(flashColor));
    flashNonceRef.current = nonce;
    const target = quoteTarget(jump.quote);
    const applySemanticAnchorFallback = (): boolean => {
      if (!flashColor || flashNonceRef.current !== nonce) return false;
      const pageAnns = annotationsByPageRef.current.get(locator) ?? [];
      const sameColorRects = pageAnns
        .filter((ann) => ann.color === flashColor && ann.rects.length > 0)
        .flatMap((ann) => ann.rects);
      const anyAnnRects =
        sameColorRects.length > 0
          ? sameColorRects
          : pageAnns.filter((ann) => ann.rects.length > 0).flatMap((ann) => ann.rects);
      const rects: NormalisedRect[] =
        anyAnnRects.length > 0 ? anyAnnRects.slice(0, 6) : [[0.04, 0.03, 0.96, 0.11]];
      setFallbackNotice(null);
      setFlash({
        nonce,
        locator,
        rects,
        mode: "semantic",
        color: flashColor,
        pulse: flashPulse,
      });
      return true;
    };
    const syncNormBbox =
      jump.bbox &&
      jump.bbox.length === 4 &&
      (jump.bboxSpace === "normalised" ||
        jump.bbox.every((value) => Number.isFinite(value) && value >= 0 && value <= 1))
        ? normalizeBboxTo01(jump.bbox)
        : null;
    activeScrollBboxRef.current = syncNormBbox;
    let cancelled = false;
    let timer: number | undefined;
    let positionTimer: number | undefined;
    let positionFrame = 0;

    // Scrolling and searching both wait a frame: the jump may have just widened
    // the render window, and the target page needs to exist in the DOM first.
    let scrollTries = 0;
    const run = () => {
      if (cancelled) return;
      if (!scrollToLocator(locator, activeScrollBboxRef.current, jump.scrollAlign)) {
        // The page div may not be mounted yet because the document only keeps a
        // render window around the viewport. Scrolling proportionally first
        // brings the target into that window, which is what actually mounts it;
        // waiting alone never does, however long the retry budget is.
        const root = scrollRef.current;
        if (root && unitCount > 1 && scrollTries === 0) {
          const index = layoutIndexRef.current;
          ignoreVelocityUntilRef.current = performance.now() + 250;
          root.scrollTop =
            index.totalHeight > 0
              ? Math.max(0, index.tops[locator])
              : Math.max(
                  0,
                  ((locator - 1) / (unitCount - 1)) *
                    (root.scrollHeight - root.clientHeight),
                );
        }
        // The page div may not be in the DOM for a frame after a jump widens the
        // render window. Bounded, so a locator that never appears (a truncated
        // document, say) cannot spin forever.
        scrollTries += 1;
        if (scrollTries <= 60) timer = window.setTimeout(run, 150);
        return;
      }
      // Assigning `scrollTop` is not proof it stayed assigned: the reader can
      // remount the scroll container (or re-lay out every page) right after a
      // far jump, which silently puts the view back at the top. Re-measure on
      // the next frame and jump again until it sticks, bounded.
      scrollTries += 1;
      if (scrollTries > 60) return;
      let scrollSettled = false;
      let highlightSettled =
        Boolean(jump.preferBbox && jump.bbox?.length === 4) ||
        !target.needles.length;
      const notifySettledIfReady = () => {
        if (!cancelled && scrollSettled && highlightSettled) {
          onJumpSettledRef.current?.(nonce);
        }
      };
      const acknowledgeDestination = () => {
        const check = scrollRef.current;
        if (cancelled || !check) return false;
        const still = check.querySelector<HTMLElement>(
          `[data-reader-unit="${String(locator)}"]`,
        );
        if (!still) return false;
        const targetTop = computeTargetScrollTop(
          check,
          still,
          activeScrollBboxRef.current,
          jump.scrollAlign,
        );
        if (Math.abs(check.scrollTop - targetTop) > 4) return false;
        // A scroll event may still be queued when this frame runs. Install the
        // measured viewport before unpinning, so the destination stays mounted.
        const measuredLocator = readVisibleLocator(check);
        setVisibleLocator(prev =>
          prev === measuredLocator ? prev : measuredLocator,
        );
        setSettledVisibleLocator(prev =>
          prev === measuredLocator ? prev : measuredLocator,
        );
        setSettledJump(nonce);
        scrollSettled = true;
        notifySettledIfReady();
        return true;
      };
      window.cancelAnimationFrame(positionFrame);
      window.clearTimeout(positionTimer);
      positionFrame = window.requestAnimationFrame(() => {
        if (!acknowledgeDestination() && !cancelled) {
          // A remount can invalidate the first scroll assignment. Retry only
          // while the destination is unconfirmed, so later scrolling belongs
          // to the reader.
          positionTimer = window.setTimeout(() => {
            if (!acknowledgeDestination() && !cancelled) run();
          }, 260);
        }
      });
      // Highlight order follows what the data actually proves: the chunk's own
      // text is matched against the rendered text layer first, because that is
      // the passage the answer was built from. The recorded rect is only a
      // fallback for passages the text layer cannot find (scans, figures) — and
      // for a visual slice the rect is in MinerU's 0–1000 page grid, which
      // `bboxRects` converts before judging it.
      const applyBbox = async (): Promise<boolean> => {
        if (!jump.bbox || jump.bbox.length !== 4) return false;
        const bbox = jump.bbox;
        const rects = await bboxRects(
          doc,
          locator,
          bbox,
          jump.bboxSpace ?? (target.visual ? "normalised" : "auto"),
        );
        if (rects && rects.length && flashNonceRef.current === nonce) {
          activeScrollBboxRef.current = rects[0];
          if (jump.scrollAlign === "upper_third") {
            scrollToLocator(locator, rects[0], jump.scrollAlign);
          }
          setFallbackNotice(null);
          setFlash({
            nonce,
            locator,
            rects,
            mode: "bbox",
            ...(flashColor ? { color: flashColor, pulse: flashPulse } : {}),
          });
          return true;
        }
        return false;
      };
      // Visual captions and semantic mind-map arrivals fall back briskly instead
      // of waiting 3 full seconds on a title that is not verbatim on the page.
      const maxAttempts = target.visual ? 10 : flashColor ? 6 : 25;
      let attempts = 0;
      const findQuote = () => {
        if (cancelled) return;
        attempts += 1;
        const root = scrollRef.current;
        const page = root?.querySelector<HTMLElement>(
          `[data-reader-unit="${locator}"]`,
        );
        const layer = page?.querySelector<HTMLElement>(".textLayer");
        if (page && layer && layer.childElementCount > 0) {
          const pageBounds = fullPageBounds(page);
          for (const needle of target.needles) {
            const match = domMatchForQuote(layer, needle);
            if (match) {
              const rawRects = normaliseRects(
                [...match.range.getClientRects()],
                pageBounds,
              );
              const filteredRects = rawRects.filter(
                ([x0, y0, x1]) => !(x0 < 0.44 && x1 > 0.56 && y0 > 0.12),
              );
              const rects = filteredRects.length ? filteredRects : rawRects;
              if (rects.length) {
                activeScrollBboxRef.current = rects[0];
                if (jump.scrollAlign === "upper_third") {
                  scrollToLocator(locator, rects[0], jump.scrollAlign);
                }
                setFallbackNotice(null);
                setFlash({
                  nonce,
                  locator,
                  rects,
                  mode: match.mode,
                  ...(flashColor ? { color: flashColor, pulse: flashPulse } : {}),
                });
                highlightSettled = true;
                notifySettledIfReady();
                return;
              }
            }
          }
        }
        // Keep trying on a miss rather than giving up: a text layer is populated
        // progressively, so "has some children" does not mean "has all of them"
        // — a quote spanning a not-yet-rendered span would be lost forever if
        // the first non-empty poll were treated as final. Bounded, so a quote
        // that genuinely is not on the page (an image caption, a scan) stops
        // polling and hands over to the rect; the page is still scrolled into
        // view either way, which is the useful part of the request.
        if (attempts < maxAttempts) timer = window.setTimeout(findQuote, 120);
        else {
          void applyBbox().then((applied) => {
            if (!applied && flashNonceRef.current === nonce) {
              if (!applySemanticAnchorFallback()) {
                setFallbackNotice({ nonce, locator });
              }
            }
            highlightSettled = true;
            notifySettledIfReady();
          });
        }
      };

      if (jump.positionOnly) {
        setFallbackNotice(null);
        setFlash(null);
        highlightSettled = true;
        notifySettledIfReady();
        return;
      }

      if (jump.preferBbox && jump.bbox?.length === 4) {
        // First-frame bbox draw: skip the 3s `.textLayer` polling loop.
        void applyBbox().then((applied) => {
          if (!applied && !cancelled) {
            if (target.needles.length) {
              highlightSettled = false;
              timer = window.setTimeout(findQuote, 60);
              return;
            }
            if (flashNonceRef.current === nonce) {
              setFallbackNotice({ nonce, locator });
            }
          }
          highlightSettled = true;
          notifySettledIfReady();
        });
        return;
      }

      if (!target.needles.length) {
        // A page number by itself is complete for navigation, including
        // initial open, resume and a table-of-contents jump. Only report a
        // degraded citation if someone actually asked for a highlight.
        if (!jump.quote?.trim() && !jump.bbox?.length) {
          if (!applySemanticAnchorFallback()) {
            setFallbackNotice(null);
          }
          highlightSettled = true;
          notifySettledIfReady();
          return;
        }
        // A visual slice without a printed caption: geometry is the only locator.
        void applyBbox().then((applied) => {
          if (!applied && flashNonceRef.current === nonce) {
            if (!applySemanticAnchorFallback()) {
              setFallbackNotice({ nonce, locator });
            }
          }
          highlightSettled = true;
          notifySettledIfReady();
        });
        return;
      }

      timer = window.setTimeout(findQuote, 140);
    };
    timer = window.setTimeout(run, 0);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      window.clearTimeout(positionTimer);
      window.cancelAnimationFrame(positionFrame);
    };
  }, [jump, doc, unitCount, scrollToLocator, readVisibleLocator]);

  // Tagged with the nonce that produced it, so the previous jump's highlight is
  // superseded by derivation — no timer, and no way for a stale highlight to
  // outlive the request behind it. The mark itself persists until then; see the
  // `dt-reader-flash` rules for why it does not fade out.
  // Deliberately not tied to `jump`: the reader clears `jump` once the target is
  // reached, and a highlight that disappears the moment it succeeds is useless.
  const activeFlash = flash;

  // -- selection -----------------------------------------------------------

  const pointerDownPosRef = useRef<{ x: number; y: number } | null>(null);

  const handleMouseDown = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      if (event.button !== 0) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest('button, a, input, textarea, [role="dialog"]')) {
        pointerDownPosRef.current = null;
        return;
      }
      pointerDownPosRef.current = { x: event.clientX, y: event.clientY };
      if (event.detail === 1) {
        clearFlash();
      }
      // Clicking blank space / canvas (outside a textLayer span) does not clear
      // DOM text selection automatically in Chromium when .textLayer has pointer-events: none.
      if (event.detail === 1 && !target?.closest(".textLayer span")) {
        const sel = window.getSelection();
        if (sel && !sel.isCollapsed) {
          sel.removeAllRanges();
        }
        onSelection(null);
      }
    },
    [clearFlash, onSelection],
  );

  const handlePointerUp = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      const down = pointerDownPosRef.current;
      pointerDownPosRef.current = null;
      const selection = window.getSelection();
      if (!selection || selection.isCollapsed || selection.rangeCount === 0) {
        onSelection(null);
        return;
      }
      // A plain single-click without dragging (<4px) should clear an accidental
      // or stale selection instead of boomerang-reopening the popover.
      if (
        down &&
        event.detail === 1 &&
        Math.hypot(event.clientX - down.x, event.clientY - down.y) < 4
      ) {
        selection.removeAllRanges();
        onSelection(null);
        return;
      }
      const range = selection.getRangeAt(0);
      const root = scrollRef.current;
      if (!root || !root.contains(range.commonAncestorContainer)) {
        onSelection(null);
        return;
      }
      const quote = cleanQuote(selection.toString());
      if (!quote) {
        onSelection(null);
        return;
      }

      // Attribute the selection to the page it started on, and measure against
      // that page's box so the rects are in its own normalised space.
      const startElement =
        range.startContainer.nodeType === Node.ELEMENT_NODE
          ? (range.startContainer as HTMLElement)
          : range.startContainer.parentElement;
      const page = startElement?.closest<HTMLElement>("[data-reader-unit]");
      const locator = locatorOfSelection([
        Number(page?.dataset.readerUnit ?? "0") || null,
      ]);
      if (!page || !locator) {
        onSelection(null);
        return;
      }

      // Measure against the full (uncropped) page coordinate box so saved
      // annotations align across both Fit page and Fit text modes.
      const clientRects = [...range.getClientRects()];
      const rects = normaliseRects(clientRects, fullPageBounds(page));
      if (!rects.length) {
        onSelection(null);
        return;
      }
      const last = clientRects[clientRects.length - 1];
      const text = selectionTextWithoutLineNumbers(range);
      onSelection({
        locator,
        quote,
        ...(text ? { text } : {}),
        rects,
        anchor: { x: last.left + last.width / 2, y: last.top },
      });
    },
    [onSelection],
  );

  // R90 (RT-07 / RT-15): 350ms PDF Hover Peek strictly yielding to Ink/Snip/Alt+Drag/Apple Pencil/touch.
  const hoverPeekTimerRef = useRef<number | null>(null);
  const lastHoverKeyRef = useRef<string>("");
  const snipActiveRef = useRef(false);

  const cancelHoverPeek = useCallback(() => {
    if (hoverPeekTimerRef.current !== null) {
      window.clearTimeout(hoverPeekTimerRef.current);
      hoverPeekTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (inkMode || snipMode || !hoverPeekEnabled) {
      cancelHoverPeek();
      lastHoverKeyRef.current = "";
      if (inkMode || snipMode) {
        onDismissHoverPeek?.();
      }
    }
    return cancelHoverPeek;
  }, [cancelHoverPeek, hoverPeekEnabled, inkMode, onDismissHoverPeek, snipMode]);

  const handleDeskPointerMove = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      if (
        !onHoverPeek ||
        !shouldAllowHoverPeek({
          inkMode,
          snipMode,
          hoverPeekEnabled,
          pointerType: event.pointerType || "",
          altKey: event.altKey,
          snipActive: snipActiveRef.current,
        })
      ) {
        cancelHoverPeek();
        return;
      }
      if (
        typeof window !== "undefined" &&
        window.getSelection()?.toString().trim()
      ) {
        cancelHoverPeek();
        return;
      }
      const targetEl = event.target as HTMLElement | null;
      if (targetEl?.closest("[data-snip-action-bar]")) {
        cancelHoverPeek();
        return;
      }
      const textLayer = targetEl?.closest(".textLayer");
      if (!textLayer || !targetEl) {
        cancelHoverPeek();
        lastHoverKeyRef.current = "";
        return;
      }
      const match = extractHoverReferenceTarget(targetEl.textContent || "");
      if (!match) {
        cancelHoverPeek();
        lastHoverKeyRef.current = "";
        return;
      }
      const pageEl = targetEl.closest<HTMLElement>("[data-reader-unit]");
      const loc = Math.max(
        1,
        Number(pageEl?.dataset.readerUnit || visibleLocator || 1),
      );
      const key = `${loc}:${match.target}`;
      if (lastHoverKeyRef.current === key) return;
      cancelHoverPeek();
      const x = event.clientX;
      const y = event.clientY;
      hoverPeekTimerRef.current = window.setTimeout(() => {
        hoverPeekTimerRef.current = null;
        lastHoverKeyRef.current = key;
        onHoverPeek({ locator: loc, quote: match.target, anchor: { x, y } });
      }, 350);
    },
    [
      cancelHoverPeek,
      hoverPeekEnabled,
      inkMode,
      onHoverPeek,
      snipMode,
      visibleLocator,
    ],
  );

  // -- render --------------------------------------------------------------

  if (error) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 px-8 text-center">
        <p className="text-[13px] font-medium text-[var(--foreground)]">
          {t("This document could not be opened.")}
        </p>
        <p className="max-w-[420px] text-[12px] text-[var(--muted-foreground)]">
          {error}
        </p>
      </div>
    );
  }

  return (
    <div className="relative flex h-full min-h-0 w-full">
      <div
        ref={scrollRef}
        tabIndex={0}
        data-reader-theme={readerTheme}
        data-pdf-pane={paneId}
        data-snip-mode={snipMode ? "true" : undefined}
        onFocus={onPaneActivate}
        onWheel={onPaneActivate}
        onMouseDown={(event) => {
          onPaneActivate?.();
          handleMouseDown(event);
        }}
        onMouseUp={handlePointerUp}
        onPointerMove={onHoverPeek ? handleDeskPointerMove : undefined}
        onPointerLeave={cancelHoverPeek}
        onPointerDownCapture={(e) => {
          cancelHoverPeek();
          if (snipMode || e.altKey || snipActiveRef.current) {
            onDismissHoverPeek?.();
          }
        }}
        // The desk the pages lie on. This was `bg-muted/40`, which
        // compiles to nothing here — a var() colour has no channels for the
        // `/NN` modifier to reach into, so the rule was dropped and the desk
        // rendered the same white as the paper on it. `--secondary` is the
        // token for exactly this: one step back from the page.
        className={`dt-reader-desk dt-reader-scroll min-w-0 flex-1 h-full overflow-auto overscroll-contain bg-[var(--secondary)] px-6 py-4 ${
          snipMode ? "cursor-crosshair select-none" : ""
        }`}
      >
        {!doc ? (
          <div
            data-testid="pdf-document-loading-skeleton"
            className="mx-auto flex h-full w-full max-w-[720px] flex-col items-center justify-start py-4"
          >
            <div className="relative flex w-full flex-1 flex-col gap-4 rounded-[6px] border border-[var(--border)] bg-[var(--card)] p-8 shadow-xs">
              <div className="flex items-center gap-2 text-[12px] text-[var(--muted-foreground)]">
                <Loader2 size={14} className="animate-spin text-[var(--primary)]" />
                <span>{t("Opening document…")}</span>
              </div>
              <div className="h-5 w-2/5 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
              <div className="space-y-2.5 pt-2">
                <div className="h-3 w-full animate-pulse rounded bg-[var(--muted)] opacity-80 motion-reduce:animate-none" />
                <div className="h-3 w-11/12 animate-pulse rounded bg-[var(--muted)] opacity-80 motion-reduce:animate-none" />
                <div className="h-3 w-4/5 animate-pulse rounded bg-[var(--muted)] opacity-80 motion-reduce:animate-none" />
              </div>
              <div className="my-2 h-24 w-full animate-pulse rounded-lg bg-[var(--secondary)] opacity-85 motion-reduce:animate-none" />
              <div className="space-y-2.5">
                <div className="h-3 w-full animate-pulse rounded bg-[var(--muted)] opacity-80 motion-reduce:animate-none" />
                <div className="h-3 w-5/6 animate-pulse rounded bg-[var(--muted)] opacity-80 motion-reduce:animate-none" />
                <div className="h-3 w-3/4 animate-pulse rounded bg-[var(--muted)] opacity-80 motion-reduce:animate-none" />
              </div>
            </div>
          </div>
        ) : (
          <div
            className="relative min-w-full"
            ref={previewRef}
            data-layout-revision={layoutRevision}
            style={{
              height: layoutIndex.totalHeight,
              width: effectivePageWidth,
              transform:
                safeZoom !== committedZoom
                  ? "scale(" + safeZoom / committedZoom + ")"
                  : undefined,
            }}
          >
            {layoutIndex.window(visibleLocator, jumpAnchor, effectiveRenderWindowRadius).map((locator) => {
              const pageActive = activePages.has(locator);
              const pageKey = measurements.pageKey(locator);
              // Keep text on the primary and citation pages. Only the
              // priorities of canvas-only neighbours change at a page edge.
              let priority = pageActive ? 3 : 4;
              if (locator === visibleLocator) priority = 0;
              else if (locator === jumpAnchor) priority = 2;
              else if (locator === exposedNeighbour) priority = 1;
              return (
                <div
                  key={pageKey}
                  className="absolute left-0 right-0"
                  style={{
                    top: layoutIndex.tops[locator],
                  }}
                >
                  <PdfPage
                    doc={doc}
                    materialId={materialId}
                    locator={locator}
                    width={effectivePageWidth}
                    fallbackRatio={fallbackRatio}
                    active={pageActive}
                    committedZoom={committedZoom}
                    movingFast={movingFast}
                    priority={priority}
                    retain={!background}
                    splitPaneCount={splitPaneCount}
                    totalPages={unitCount}
                    snipMode={snipMode}
                    onInternalLinkClick={handleInternalLink}
                    onCropRatio={onPageRatio}
                    annotations={
                      annotationsByPage.get(locator) ?? EMPTY_ANNOTATIONS
                    }
                    highlightedAnnotationId={highlightedAnnotationId}
                    flashRects={
                      activeFlash?.locator === locator
                        ? activeFlash.rects
                        : undefined
                    }
                    flashMode={
                      activeFlash?.locator === locator
                        ? activeFlash.mode
                        : undefined
                    }
                    flashColor={
                      activeFlash?.locator === locator
                        ? activeFlash.color
                        : undefined
                    }
                    flashPulse={
                      activeFlash?.locator === locator
                        ? Boolean(activeFlash.pulse)
                        : false
                    }
                    readerTheme={readerTheme}
                    hideEmbeddedAnnotations={hideEmbeddedAnnotations}
                    cropMargins={cropMargins}
                    resonant={resonantPage === locator}
                    onAnnotationClick={onAnnotationClick}
                    inkKey={pageKey}
                    onImageClick={onImageClick}
                  />
                  {pageOverlay && !cropMargins && (
                    <div className="pointer-events-none absolute inset-y-0 inset-x-0 mx-auto"
                      style={{ width: effectivePageWidth }}>
                      {pageOverlay(locator)}
                    </div>
                  )}
                  {/* A review tool owns this page's hit targets and framing. The
                      separate repair layer stays available in the full reader. */}
                  {!pageOverlay && locator === settledVisibleLocator && (
                    <PdfRegionPatchOverlay
                      materialId={materialId}
                      locator={locator}
                      workspaceId={workspaceId}
                      materialRevision={materialRevision}
                      onApplied={onRegionPatchApplied}
                    />
                  )}
                </div>
              );
            })}
          </div>
        )}
        {zoomTarget && doc && (
          <PdfImageZoomOverlay
            key={`${zoomTarget.locator}:${zoomTarget.box.x0}:${zoomTarget.box.y0}:${zoomTarget.box.x1}:${zoomTarget.box.y1}`}
            doc={doc}
            locator={zoomTarget.locator}
            box={zoomTarget.box}
            onClose={() => setZoomTarget(null)}
          />
        )}
        <PdfMarqueeLayer
          scrollRef={scrollRef}
          doc={doc}
          materialId={materialId}
          materialTitle={materialTitle}
          materialKind={materialKind}
          snipMode={snipMode}
          lockedHighlight={lockedHighlight}
          onExitSnipMode={onExitSnipMode}
          onSaveExcerpt={onSaveAreaExcerpt}
          onSnipActivityChange={(active) => {
            snipActiveRef.current = active;
            if (active) {
              cancelHoverPeek();
              onDismissHoverPeek?.();
            }
          }}
        />
      </div>
      {activeFallbackNotice ? (
        <div
          role="status"
          data-testid="pdf-anchor-fallback-notice"
          className="pointer-events-auto absolute bottom-3 left-4 z-20 flex w-fit max-w-[min(420px,calc(100%-2rem))] items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] text-[var(--foreground-secondary)] shadow-sm"
        >
          <span>
            {t("v1_1_wiki.reader.pageOnlyNotice", {
              page: activeFallbackNotice.locator,
              defaultValue:
                "Located page {{page}}; exact line coordinates are unavailable for this page.",
            })}
          </span>
          <button
            type="button"
            onClick={() => setFallbackNotice(null)}
            aria-label={t("Close", { defaultValue: "Close" })}
            className="rounded px-1.5 py-0.5 text-[12.5px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          >
            ×
          </button>
        </div>
      ) : null}
    </div>
  );
});
