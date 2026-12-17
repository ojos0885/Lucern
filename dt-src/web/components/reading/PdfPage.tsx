"use client";

import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import { useTranslation } from "react-i18next";
import { loadPdfjs, outputScale, type PdfDocument } from "@/lib/pdfjs-loader";
import {
  cropLayout,
  measurePageInkBox,
  pageImageBoxes,
  type NormalisedBox,
} from "@/lib/pdf-page-geometry";
import { pdfVram } from "@/lib/pdf-vram-manager";
import { pdfScheduler } from "@/lib/pdf-render-scheduler";
import { pdfPageCache } from "@/lib/pdf-worker-pages";
import { extractPdfPageLinks, type PdfInternalLink } from "@/lib/pdf-links";
import { canvasPixelRatio } from "@/lib/reading-zoom";
import { fetchPageOcrBlocks } from "@/features/reading-patches/transport/ocr-blocks-client";
import type { AnnotationColor, AnnotationItem } from "@/lib/reading-api";
import { usePageAmberAnchors } from "@/lib/reading-amber-anchors";
import type { ReaderTheme } from "@/lib/reading-display-preferences";
import { AnnotationLayer } from "./AnnotationLayer";

const PANE_RESIZE_SETTLE_MS = 120;

export interface PdfPageProps {
  doc: PdfDocument;
  materialId?: string;
  locator: number;
  /** CSS width the page should occupy; height follows the page's aspect ratio. */
  width: number;
  /** Placeholder aspect ratio (height / width) until the real page is measured. */
  fallbackRatio: number;
  /** Sole owner of a mounted display canvas. */
  active: boolean;
  /** Already debounced by PdfDocumentView, separately from pane resizing. */
  committedZoom?: number;
  /** True while the user is actively wheel/trackpad scrolling. */
  isScrolling?: boolean;
  /** Wait to start low-priority work until scrolling has settled. */
  movingFast?: boolean;
  /** 0 current, 1 exposed neighbour, 2 citation, 3 prefetch, 4 retained. */
  priority?: number;
  /** Keep parsed data, completed text and a bounded CPU preview, never a canvas. */
  retain?: boolean;
  annotations: AnnotationItem[];
  highlightedAnnotationId?: string | null;
  /** Transient highlight from `reader_goto`, as normalised rects. */
  flashRects?: Array<[number, number, number, number]>;
  /** How `flashRects` was located (quote pass or bbox), for observability. */
  flashMode?: string;
  /** Semantic color synced with Concept Map / Knowledge Sheet node jumps. */
  flashColor?: AnnotationColor;
  /** Whether to pulse the semantic highlight on arrival. */
  flashPulse?: boolean;
  /** Number of concurrent split PDF panes sharing VRAM (1 or 2). */
  splitPaneCount?: number;
  /** Total page count used to clamp internal PDF link destinations. */
  totalPages?: number;
  /** Disable internal link clicks while marquee area-snip mode is active. */
  snipMode?: boolean;
  /** Callback when an internal PDF hyperlink (TOC, cross-ref, bib) is clicked. */
  onInternalLinkClick?: (target: {
    locator: number;
    sourceLocator: number;
    topFraction?: number;
  }) => void;
  readerTheme?: ReaderTheme;
  hideEmbeddedAnnotations?: boolean;
  resonant?: boolean;
  onAnnotationClick?: (annotation: AnnotationItem) => void;
  /** Trim whitespace margins around page ink when true (`Fit text`). */
  cropMargins?: boolean;
  /** Reports a page's cropped aspect ratio after its own ink measurement settles. */
  onCropRatio?: (locator: number, ratio: number) => void;
  /** Reports a picture the reader clicked, in page-normalised coordinates. */
  onImageClick?: (locator: number, box: NormalisedBox) => void;
  /** Cache key so material changes never reuse an earlier document's boxes. */
  inkKey?: string;
  /** Optional vector ink overlay mounted inside the uncropped page coordinate box. */
  renderInkOverlay?: (info: {
    canvasRef: RefObject<HTMLCanvasElement | null>;
    aspectRatio: number;
    active: boolean;
  }) => ReactNode;
}

/**
 * One rendered PDF page: canvas, selectable text layer, annotation overlay.
 *
 * Rendering is gated on `active` and every effect cancels its in-flight work,
 * because scrolling a long document mounts and unmounts pages faster than
 * pdf.js can finish: without cancellation the canvas of a page that scrolled
 * away keeps decoding, and a late `render` can paint over a newer one.
 *
 * The page keeps its measured height while inactive, so deactivating it does not
 * collapse the scroll container and yank the reader's position.
 */
export const PdfPage = memo(function PdfPage({
  doc,
  materialId,
  locator,
  width,
  fallbackRatio,
  active,
  committedZoom = 1,
  isScrolling = false,
  movingFast = false,
  retain,
  priority = 0,
  annotations,
  highlightedAnnotationId,
  flashRects,
  flashMode,
  flashColor,
  flashPulse = false,
  splitPaneCount = 1,
  totalPages,
  snipMode = false,
  onInternalLinkClick,
  readerTheme = "auto",
  hideEmbeddedAnnotations = false,
  resonant = false,
  onAnnotationClick,
  cropMargins = false,
  onCropRatio,
  onImageClick,
  inkKey = `${doc ? "doc" : "none"}:${locator}`,
  renderInkOverlay,
}: PdfPageProps) {
  const virtualized = retain !== undefined;
  const retained = active || Boolean(retain);
  const { t } = useTranslation();
  const { anchors: pageAmberAnchors, pulsingAnchorId } = usePageAmberAnchors(
    materialId,
    locator,
  );
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const scratchRef = useRef<HTMLCanvasElement | null>(null);
  const previewRef = useRef<ImageData | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const priorityRef = useRef(priority);
  const paintQueuedRef = useRef(false);
  const evictedRef = useRef(false);
  const retryCountRef = useRef(0);
  const textLayerRenderedKeyRef = useRef("");
  const textLayerInFlightKeyRef = useRef("");
  const textLayerControllerRef = useRef<AbortController | null>(null);
  const textLayerTaskRef = useRef<{ cancel: () => void } | null>(null);
  const [ratio, setRatio] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const [paintedKey, setPaintedKey] = useState("");
  const isPainted = paintedKey === inkKey;
  const [renderNonce, setRenderNonce] = useState(0);
  const [inkState, setInkState] = useState<{
    key: string;
    box: NormalisedBox | null;
  } | null>(null);
  const inkBox = inkState?.key === inkKey ? inkState.box : undefined;
  const awaitingInk = cropMargins && inkBox === undefined;
  const [imageState, setImageState] = useState<{
    key: string;
    boxes: NormalisedBox[];
  } | null>(null);
  const imageBoxes = imageState?.key === inkKey ? imageState.boxes : [];
  const [linkState, setLinkState] = useState<{
    key: string;
    links: PdfInternalLink[];
  } | null>(null);
  const internalLinks = linkState?.key === inkKey ? linkState.links : [];

  const layout = useMemo(
    () => cropLayout(width, ratio ?? fallbackRatio, inkBox, cropMargins),
    [width, ratio, fallbackRatio, inkBox, cropMargins],
  );
  // A zoom arriving from the document has already settled. Only raw pane
  // resizes need a local debounce, with the last pixels stretched via CSS.
  const [rasterSize, setRasterSize] = useState({
    width: layout.fullWidth, zoom: committedZoom,
  });
  const zoomCommitted = committedZoom !== rasterSize.zoom;
  const settledFullWidth = zoomCommitted ? layout.fullWidth : rasterSize.width;
  useEffect(() => {
    if (!zoomCommitted && layout.fullWidth === rasterSize.width) return;
    const commit = () => setRasterSize({ width: layout.fullWidth, zoom: committedZoom });
    if (zoomCommitted || !active || !canvasRef.current?.dataset.readerPdfPainted) {
      commit();
      return;
    }
    const timer = window.setTimeout(commit, PANE_RESIZE_SETTLE_MS);
    return () => window.clearTimeout(timer);
  }, [active, committedZoom, zoomCommitted, layout.fullWidth, rasterSize.width]);

  useLayoutEffect(() => {
    const prev = priorityRef.current;
    const promoted = priority < prev && priority <= 2;
    priorityRef.current = priority;
    pdfVram.setPriority(canvasRef.current, priority);
    pdfVram.setPriority(scratchRef.current, priority);
    // A queued or deferred neighbour can now run or evict lower priorities
    // without restarting an already running or finished paint.
    if (active && priority <= 2 && (evictedRef.current || (promoted && paintQueuedRef.current))) {
      evictedRef.current = false;
      retryCountRef.current = 0;
      setRenderNonce(n => n + 1);
    }
  }, [active, priority]);

  useLayoutEffect(() => {
    retryCountRef.current = 0;
    evictedRef.current = false;
  }, [doc, locator, active, settledFullWidth]);

  useEffect(() => {
    if (!ratio || !(width > 0) || (cropMargins && inkBox === undefined)) return;
    onCropRatio?.(locator, cropMargins ? layout.croppedRatio : ratio);
  }, [
    cropMargins,
    inkBox,
    width,
    locator,
    layout.croppedRatio,
    onCropRatio,
    ratio,
  ]);

  // Measure the page's ink box only inside the active render window when Fit text is active.
  useEffect(() => {
    if (!active || !cropMargins || inkBox !== undefined) return;
    let cancelled = false;
    const controller = new AbortController();
    pdfScheduler
      .run("idle", priorityRef.current, controller.signal, async () => {
        const page = await pdfPageCache(doc).get(locator);
        if (cancelled) return;
        const base = page.getViewport({ scale: 1 });
        if (base.width > 0 && !cancelled) {
          setRatio(base.height / base.width);
        }
        const box = await measurePageInkBox(page, undefined, controller.signal);
        if (!cancelled) setInkState({ key: inkKey, box });
      })
      .catch(() => {
        if (!cancelled) setInkState({ key: inkKey, box: null });
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [active, cropMargins, inkBox, doc, locator, inkKey]);

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!active || !canvas) return;
    if (previewRef.current) {
      pdfVram.showPreview(canvas, previewRef.current, priorityRef.current, () => {});
    }
    // Capture this node. React clears canvasRef before passive unmount effects.
    return () => {
      // A reversal can precede the first idle slot. Capture at most once
      // before dropping a painted surface, even if idle work is still gated.
      if (!previewRef.current && canvas.dataset.readerPdfPainted === "true") {
        previewRef.current = pdfVram.readPreview(canvas);
      }
      pdfVram.release(canvas);
    };
  }, [active, doc, materialId, locator, hideEmbeddedAnnotations]);

  // Invalidate the CPU preview on identity or rendering-policy changes.
  // Scaling does not change content. At 320px per edge this is ≤400 KiB/page.
  useLayoutEffect(() => () => {
    previewRef.current = null;
  }, [doc, materialId, locator, hideEmbeddedAnnotations, retained]);

  const readyToPaint = !awaitingInk && settledFullWidth > 0 && settledFullWidth === layout.fullWidth;

  // A job owns only its scratch surface. Priority changes, theme switches and
  // scrolling do not discard the displayed frame or restart a running job.
  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!active || !canvas || !readyToPaint) return;

    const controller = new AbortController();
    const { signal } = controller;
    let task: { cancel: () => void; promise: Promise<void> } | undefined;
    let scratch: HTMLCanvasElement | null = null;
    let retryTimer: number | undefined;
    const cancelPaint = () => {
      try {
        task?.cancel();
      } catch {
        // pdf.js can already have settled this task.
      }
      task = undefined;
      pdfVram.release(scratch);
      if (scratchRef.current === scratch) scratchRef.current = null;
      scratch = null;
    };
    const onEvict = () => {
      evictedRef.current = true;
      if (priorityRef.current <= 1 && canvasRef.current === canvas) {
        setRenderNonce(n => n + 1);
      }
    };

    setFailed(false);
    paintQueuedRef.current = true;
    void pdfScheduler.run("canvas", priorityRef.current, signal, async () => {
      paintQueuedRef.current = false;
      const page = await pdfPageCache(doc).get(locator);
      signal.throwIfAborted();
      const base = page.getViewport({ scale: 1 });
      if (base.width > 0) setRatio(base.height / base.width);
      const viewport = page.getViewport({ scale: settledFullWidth / base.width });
      // Two pages can be in view (or four in dual-viewport split mode). At high
      // zoom a single bitmap must not starve sibling pages of the shared budget.
      const unitBytes = viewport.width * viewport.height * 4;
      const paneFactor = Math.max(1, splitPaneCount);
      const maxDpr = virtualized
        ? Math.sqrt((pdfVram.limit * 0.99) / (5 * paneFactor * unitBytes))
        : Infinity;
      const desired = canvasPixelRatio(
        viewport.width,
        viewport.height,
        Math.min(outputScale(), maxDpr),
      );

      const surface = document.createElement("canvas");
      scratch = scratchRef.current = surface;
      const dpr = pdfVram.reservePaint(
        canvas, surface, viewport.width, viewport.height, desired, priorityRef.current,
        () => {
          controller.abort();
          cancelPaint();
          onEvict();
        },
      );
      if (!dpr) {
        cancelPaint();
        // A neighbour can be too expensive at high zoom. Preserve its parsed
        // page and retry on promotion instead of showing a false PDF error.
        if (priorityRef.current > 0) {
          evictedRef.current = true;
          return;
        }
        throw new Error("PDF canvas VRAM budget unavailable");
      }

      // Each task paints into a different surface. A late cancellation cannot
      // overwrite a newer paint or trip pdf.js's same-canvas check.
      task = page.render({
        canvas: surface,
        viewport,
        transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined,
        annotationMode: hideEmbeddedAnnotations ? 0 : 1,
      });
      await task.promise;
      task = undefined;
      signal.throwIfAborted();
      if (canvasRef.current !== canvas || scratch !== surface) return;
      if (!pdfVram.commitPaint(surface, canvas, onEvict)) {
        throw new Error("PDF paint lost its reservation");
      }
      scratch = scratchRef.current = null;
      canvas.dataset.readerPdfPainted = "true";
      setPaintedKey(inkKey);
      retryCountRef.current = 0;
      evictedRef.current = false;

      if (!previewRef.current) {
        // Prefer an idle readback and reuse it across later zooms.
        void pdfScheduler.run("idle", 3, signal, async () => {
          if (!signal.aborted && canvas.dataset.readerPdfPainted === "true") {
            previewRef.current = pdfVram.readPreview(canvas);
          }
        }).catch(() => {});
      }
    }).catch(() => {
      if (signal.aborted) return;
      // A scheduler timeout can precede pdf.js settling. Revoke the job and
      // free its reservation even when cancel() never resolves the promise.
      controller.abort();
      cancelPaint();
      if (retryCountRef.current >= 2) {
        setFailed(true);
        return;
      }
      retryCountRef.current += 1;
      pdfPageCache(doc).release(locator);
      retryTimer = window.setTimeout(() => {
        setRenderNonce(n => n + 1);
      }, 200 * retryCountRef.current);
    });

    return () => {
      paintQueuedRef.current = false;
      window.clearTimeout(retryTimer);
      controller.abort();
      cancelPaint();
    };
  }, [
    doc, materialId, locator, inkKey, active, virtualized, readyToPaint, settledFullWidth,
    hideEmbeddedAnnotations, renderNonce, splitPaneCount,
  ]);

  // Recover automatically if the canvas context is lost or its backing store
  // is dropped across Electron hide/restore while still the active primary page.
  useEffect(() => {
    if (!active) return;
    const canvas = canvasRef.current;
    if (!canvas) return;

    const tryRecover = (requireZeroBackingStore: boolean) => {
      if (
        !active ||
        priorityRef.current > 1 ||
        evictedRef.current ||
        retryCountRef.current >= 2 ||
        canvas.dataset.readerPdfPainted !== "true"
      ) {
        return;
      }
      if (requireZeroBackingStore && canvas.width > 0 && canvas.height > 0) {
        return;
      }
      retryCountRef.current += 1;

      delete canvas.dataset.readerPdfPainted;
      pdfPageCache(doc).release(locator);
      setRenderNonce(n => n + 1);
    };

    const onContextLost = (event: Event) => {
      event.preventDefault();
      tryRecover(false);
    };
    const onVisibilityChange = () => {
      if (document.hidden) return;
      tryRecover(true);
    };
    const onDesktopVisibility = (event: Event) => {
      const detail = (
        event as CustomEvent<{ state?: string; visible?: boolean }>
      ).detail;
      if (detail?.state === "hidden" || detail?.visible === false) return;
      tryRecover(true);
    };

    canvas.addEventListener("contextlost", onContextLost);
    canvas.addEventListener("webglcontextlost", onContextLost);
    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("lucern:desktop-visibility", onDesktopVisibility);
    return () => {
      canvas.removeEventListener("contextlost", onContextLost);
      canvas.removeEventListener("webglcontextlost", onContextLost);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener(
        "lucern:desktop-visibility",
        onDesktopVisibility,
      );
    };
  }, [active, doc, locator]);

  const textTargetKey = `${materialId ?? ""}:${locator}:${settledFullWidth}`;
  // A standalone active page owns its selection layer. Only a virtualized
  // document also mounts neighbours. Only the active page and pending citation own text.
  // Never discard a selection or restart an in-flight layer for a scheduler
  // priority change when there is no retained window.
  const isPrimaryTextTarget = active && (!virtualized || priority === 0 || priority === 2);

  // Completed text survives demotion. An unfinished layer (including OCR)
  // belongs only to this page, scale and document.
  const clearTextLayer = useCallback((container: HTMLDivElement | null) => {
    textLayerControllerRef.current?.abort();
    textLayerControllerRef.current = null;
    try {
      textLayerTaskRef.current?.cancel();
    } catch {
      // pdf.js may have already settled this task.
    }
    textLayerTaskRef.current = null;
    textLayerInFlightKeyRef.current = "";
    textLayerRenderedKeyRef.current = "";
    if (container) {
      container.replaceChildren();
      delete container.dataset.syntheticTextLayer;
      delete container.dataset.emptyTextLayer;
    }
  }, []);

  useLayoutEffect(() => {
    const container = textLayerRef.current;
    return () => clearTextLayer(container);
  }, [doc, textTargetKey, retained, awaitingInk, clearTextLayer]);

  useLayoutEffect(() => {
    if (!active && textLayerControllerRef.current) clearTextLayer(textLayerRef.current);
  }, [active, clearTextLayer]);

  // Trigger text layer rendering only on the primary visible (or jump target) page.
  useEffect(() => {
    if (
      !isPrimaryTextTarget ||
      !retained ||
      settledFullWidth <= 0 ||
      awaitingInk
    ) {
      return;
    }
    if (
      settledFullWidth !== layout.fullWidth &&
      canvasRef.current?.dataset.readerPdfPainted !== "true"
    ) {
      return;
    }
    if (
      textLayerRenderedKeyRef.current === textTargetKey ||
      textLayerInFlightKeyRef.current === textTargetKey
    ) {
      return;
    }
    if ((movingFast || isScrolling) && priority !== 2) return;

    const controller = new AbortController();
    textLayerControllerRef.current = controller;
    textLayerInFlightKeyRef.current = textTargetKey;
    const finishText = () => {
      if (controller.signal.aborted || textLayerControllerRef.current !== controller) return;
      textLayerRenderedKeyRef.current = textTargetKey;
      textLayerInFlightKeyRef.current = "";
      textLayerControllerRef.current = null;
      textLayerTaskRef.current = null;
    };

    void pdfScheduler
      .run("text", priorityRef.current, controller.signal, async () => {
        const pdfjs = await loadPdfjs();
        if (controller.signal.aborted) return;
        const page = await pdfPageCache(doc).get(locator);
        if (controller.signal.aborted) return;
        const base = page.getViewport({ scale: 1 });
        const scale = settledFullWidth / base.width;
        const viewport = page.getViewport({ scale });
        const textContent = await page.getTextContent();
        if (controller.signal.aborted) return;
        const container = textLayerRef.current;
        if (!container) return;
        container.replaceChildren();
        delete container.dataset.syntheticTextLayer;
        delete container.dataset.emptyTextLayer;
        container.style.setProperty("--total-scale-factor", String(scale));
        if (textContent.items.length === 0) {
          container.dataset.emptyTextLayer = "true";
          if (materialId) {
            // Keep the text lane free during the network request. The layer
            // becomes reusable only after its optional OCR has finished.
            void fetchPageOcrBlocks(materialId, locator, {
              signal: controller.signal,
            })
              .then((ocrRes) => {
                if (
                  controller.signal.aborted ||
                  textLayerRef.current !== container
                ) {
                  return;
                }
                if (!ocrRes.blocks.length) return;
                delete container.dataset.emptyTextLayer;
                container.dataset.syntheticTextLayer = "true";
                for (const block of ocrRes.blocks) {
                  const [x0, y0, x1, y1] = block.bbox;
                  const blockNormH = Math.max(0.5, y1 - y0);
                  const blockHeightPx = (blockNormH / 1000) * viewport.height;
                  const targetW = ((x1 - x0) / 1000) * viewport.width;
                  const isMultiLine = blockNormH > 45 || block.text.includes("\n");

                  const appendAlignedLineSpan = (
                    lineText: string,
                    topNorm: number,
                    normH: number,
                    maxFontPx: number,
                  ) => {
                    if (!lineText) return;
                    const lineHeightPx = (normH / 1000) * viewport.height;
                    const fontSizePx = Math.round(
                      Math.min(maxFontPx, Math.max(9, lineHeightPx * 0.85)),
                    );
                    const span = document.createElement("span");
                    span.textContent = lineText;
                    span.style.position = "absolute";
                    span.style.left = `${(x0 / 1000) * 100}%`;
                    span.style.top = `${(topNorm / 1000) * 100}%`;
                    span.style.height = `${Math.max(0.5, (normH / 1000) * 100)}%`;
                    span.style.color = "transparent";
                    span.style.userSelect = "text";
                    span.style.pointerEvents = "auto";
                    span.style.lineHeight = "1";
                    span.style.whiteSpace = "nowrap";
                    span.style.transformOrigin = "left top";
                    span.style.fontSize = `${fontSizePx}px`;
                    container.appendChild(span);
                    const measuredW = span.getBoundingClientRect().width;
                    if (targetW > 0 && measuredW > 0) {
                      span.style.transform = `scaleX(${targetW / measuredW})`;
                    }
                  };

                  if (!isMultiLine) {
                    appendAlignedLineSpan(block.text, y0, blockNormH, 28);
                  } else {
                    const explicitLines = block.text
                      .split(/\r?\n/)
                      .map((line) => line.trim())
                      .filter(Boolean);
                    let lines: string[];
                    if (explicitLines.length > 1) {
                      lines = explicitLines;
                    } else {
                      const clean = (explicitLines[0] ?? block.text).trim();
                      const estCount = Math.min(
                        clean.length,
                        Math.max(2, Math.round(Math.max(blockHeightPx / 20, blockNormH / 22))),
                      );
                      lines = [];
                      let cursor = 0;
                      for (let i = 0; i < estCount; i++) {
                        if (cursor >= clean.length) break;
                        if (i === estCount - 1) {
                          const tail = clean.slice(cursor).trim();
                          if (tail) lines.push(tail);
                          break;
                        }
                        const approxEnd = Math.round(((i + 1) * clean.length) / estCount);
                        let cut = Math.max(cursor + 1, approxEnd);
                        const spaceIdx = clean.indexOf(" ", Math.max(cursor + 1, cut - 6));
                        if (spaceIdx > cursor && spaceIdx <= cut + 6) {
                          cut = spaceIdx + 1;
                        }
                        const part = clean.slice(cursor, cut).trim();
                        if (part) lines.push(part);
                        cursor = cut;
                      }
                      if (lines.length === 0 && clean) {
                        lines = [clean];
                      }
                    }
                    const lineNormH = blockNormH / Math.max(1, lines.length);
                    lines.forEach((lineText, idx) => {
                      appendAlignedLineSpan(
                        lineText,
                        y0 + idx * lineNormH,
                        lineNormH,
                        20,
                      );
                    });
                  }
                }
              })
              .catch(() => {
                // An empty layer remains usable if OCR is unavailable.
              })
              .finally(finishText);
          } else {
            finishText();
          }
          return;
        }
        const layer = new pdfjs.TextLayer({
          textContentSource: textContent,
          container,
          viewport,
        });
        textLayerTaskRef.current = layer as unknown as { cancel: () => void };
        await layer.render();
        finishText();
      })
      .catch(() => {
        // Revoke a timed-out task before it can publish stale spans.
        if (textLayerControllerRef.current === controller) clearTextLayer(textLayerRef.current);
      });
  }, [
    doc,
    materialId,
    locator,
    settledFullWidth,
    layout.fullWidth,
    active,
    isPrimaryTextTarget,
    retained,
    awaitingInk,
    movingFast,
    isScrolling,
    priority,
    textTargetKey,
    clearTextLayer,
  ]);

  // Measure picture hotspots only for the settled primary active page so large
  // PDFs do not decode hundreds of operator lists during scroll or pre-render.
  const imageBoxesMeasured = imageState?.key === inkKey;
  useEffect(() => {
    if (!active || priority > 0 || movingFast || isScrolling || imageBoxesMeasured) return;
    let cancelled = false;
    const controller = new AbortController();
    pdfScheduler
      .run("idle", priorityRef.current, controller.signal, async () => {
        const pdfjs = await loadPdfjs();
        const page = await pdfPageCache(doc).get(locator);
        if (cancelled) return;
        const boxes = await pageImageBoxes(
          page,
          pdfjs.OPS as unknown as Record<string, number> | undefined,
          controller.signal,
        );
        if (!cancelled) setImageState({ key: inkKey, boxes });
      })
      .catch(() => {
        if (!cancelled) setImageState({ key: inkKey, boxes: [] });
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [doc, locator, inkKey, active, priority, movingFast, isScrolling, imageBoxesMeasured]);

  // Extract internal PDF hyperlinks (TOC, cross-refs, references — #3301) for the
  // settled active page without ever leaving the app or re-decoding on scroll.
  const linksMeasured = linkState?.key === inkKey;
  useEffect(() => {
    if (!onInternalLinkClick || !active || priority > 1 || movingFast || isScrolling || linksMeasured) {
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    pdfScheduler
      .run("idle", priorityRef.current, controller.signal, async () => {
        const page = await pdfPageCache(doc).get(locator);
        if (cancelled) return;
        const links = await extractPdfPageLinks(
          doc,
          page as unknown as Parameters<typeof extractPdfPageLinks>[1],
          locator,
          totalPages,
          controller.signal,
        );
        if (!cancelled) setLinkState({ key: inkKey, links });
      })
      .catch(() => {
        if (!cancelled) setLinkState({ key: inkKey, links: [] });
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [doc, locator, inkKey, active, priority, movingFast, isScrolling, linksMeasured, onInternalLinkClick, totalPages]);

  // Ref-count retained pages so dual split panes viewing the same locator never
  // prematurely clean up each other's shared PDF.js page proxy.
  useEffect(() => {
    if (!retained) return;
    const cache = pdfPageCache(doc);
    if (typeof cache.pin === "function") {
      cache.pin(locator);
      return () => cache.unpin?.(locator);
    }
    return () => cache.release(locator);
  }, [doc, locator, retained]);

  const pageAnnotations = useMemo(
    () => annotations.filter(a => a.locator === locator),
    [annotations, locator],
  );

  return (
    <div
      data-reader-unit={locator}
      data-reader-theme={readerTheme}
      className="dt-pdf-page relative mx-auto shrink-0 rounded-[6px] border border-[var(--border)] bg-[var(--card)] [contain:layout_style_paint]"
      style={{ width: layout.width, height: layout.height }}
    >
      <div
        data-reader-page-box="true"
        className="relative"
        style={{
          width: layout.fullWidth,
          height: layout.fullHeight,
          transform:
            layout.offsetX !== 0 || layout.offsetY !== 0
              ? `translate(${layout.offsetX}px, ${layout.offsetY}px)`
              : undefined,
        }}
      >
        {active && <canvas ref={canvasRef} width={0} height={0} className="block h-full w-full" />}
        {/* Picture hotspots sit UNDER the text layer so selectable text retains priority. */}
        {onImageClick && imageBoxes.length > 0 && (
          <div className="pointer-events-none absolute inset-0">
            {imageBoxes.map((box, index) => (
              <button
                key={`image-${index}`}
                type="button"
                aria-label={t("Zoom image")}
                onClick={event => {
                  event.stopPropagation();
                  onImageClick(locator, box);
                }}
                className="pointer-events-auto absolute cursor-zoom-in rounded-[3px] transition hover:bg-black/[0.05] hover:ring-1 hover:ring-primary/40"
                style={{
                  left: `${box.x0 * 100}%`,
                  top: `${box.y0 * 100}%`,
                  width: `${(box.x1 - box.x0) * 100}%`,
                  height: `${(box.y1 - box.y0) * 100}%`,
                }}
              />
            ))}
          </div>
        )}
        <div
          ref={textLayerRef}
          className="textLayer"
          // Let clicks on gaps/figures fall through to hotspots while text spans keep pointer-events: auto.
          style={{ pointerEvents: "none" }}
        />
        {/* Internal PDF hyperlink hotspots (#3301): TOC, cross-refs & citations jump in-app. */}
        {onInternalLinkClick && !snipMode && internalLinks.length > 0 && (
          <div
            data-pdf-link-layer="true"
            className="pointer-events-none absolute inset-0 z-base"
          >
            {internalLinks.map((link) => (
              <button
                key={link.id}
                type="button"
                data-pdf-internal-link={link.targetLocator}
                aria-label={
                  link.title
                    ? `${link.title} (p.${link.targetLocator})`
                    : t("Jump to page {{page}}", {
                        page: link.targetLocator,
                        defaultValue: `Jump to page ${link.targetLocator}`,
                      })
                }
                onMouseDown={(event) => {
                  event.stopPropagation();
                }}
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  onInternalLinkClick({
                    locator: link.targetLocator,
                    sourceLocator: locator,
                    topFraction: link.destTopFraction,
                  });
                }}
                className="pointer-events-auto absolute cursor-pointer rounded-[2px] transition-colors hover:bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] hover:ring-1 hover:ring-[color-mix(in_srgb,var(--primary)_45%,transparent)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                style={{
                  left: `${link.rect.x0 * 100}%`,
                  top: `${link.rect.y0 * 100}%`,
                  width: `${(link.rect.x1 - link.rect.x0) * 100}%`,
                  height: `${(link.rect.y1 - link.rect.y0) * 100}%`,
                }}
              />
            ))}
          </div>
        )}
        <AnnotationLayer
          annotations={pageAnnotations}
          amberAnchors={pageAmberAnchors}
          pulsingAmberAnchorId={pulsingAnchorId}
          highlightedAnnotationId={highlightedAnnotationId}
          flashRects={flashRects}
          flashMode={flashMode}
          flashColor={flashColor}
          flashPulse={flashPulse}
          readerTheme={readerTheme}
          resonant={resonant}
          onAnnotationClick={onAnnotationClick}
        />
        {renderInkOverlay?.({
          canvasRef,
          aspectRatio: ratio ?? fallbackRatio,
          active,
        })}
      </div>
      {!active && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <span className="font-mono text-[12px] text-[var(--muted-foreground)]">{locator}</span>
        </div>
      )}
      {active && !isPainted && !failed && (
        <div
          aria-hidden="true"
          data-testid="pdf-page-paint-skeleton"
          className="pointer-events-none absolute inset-0 flex flex-col gap-3.5 rounded-[6px] bg-[var(--card)] p-8"
        >
          <div className="flex items-center justify-between">
            <div className="h-4 w-1/3 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
            <span className="font-mono text-[12px] tabular-nums text-[var(--muted-foreground)]">
              {locator}
            </span>
          </div>
          <div className="space-y-2.5 pt-2">
            <div className="h-3 w-full animate-pulse rounded bg-[var(--muted)] opacity-75 motion-reduce:animate-none" />
            <div className="h-3 w-11/12 animate-pulse rounded bg-[var(--muted)] opacity-75 motion-reduce:animate-none" />
            <div className="h-3 w-4/5 animate-pulse rounded bg-[var(--muted)] opacity-75 motion-reduce:animate-none" />
          </div>
          <div className="my-2 h-20 w-full animate-pulse rounded-lg bg-[var(--secondary)] opacity-75 motion-reduce:animate-none" />
          <div className="space-y-2.5">
            <div className="h-3 w-10/12 animate-pulse rounded bg-[var(--muted)] opacity-75 motion-reduce:animate-none" />
            <div className="h-3 w-3/4 animate-pulse rounded bg-[var(--muted)] opacity-75 motion-reduce:animate-none" />
          </div>
        </div>
      )}
      {active && failed && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-[color-mix(in_srgb,var(--card)_92%,transparent)] px-6 text-center">
          <span className="text-[12px] text-[var(--muted-foreground)]">
            {t("This page could not be rendered.")}
          </span>
          <button
            type="button"
            onClick={() => {
              retryCountRef.current = 0;
              evictedRef.current = false;
              pdfPageCache(doc).release(locator);
              setFailed(false);
              setRenderNonce(n => n + 1);
            }}
            className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12px] font-medium text-[var(--foreground)] transition hover:bg-[var(--muted)]"
          >
            {t("Retry")}
          </button>
        </div>
      )}
    </div>
  );
});
