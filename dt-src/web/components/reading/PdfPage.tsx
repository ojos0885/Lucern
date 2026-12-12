"use client";

import {
  memo,
  useEffect,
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
import { canvasPixelRatio } from "@/lib/reading-zoom";
import { fetchPageOcrBlocks } from "@/features/reading-patches/transport/ocr-blocks-client";
import type { AnnotationItem } from "@/lib/reading-api";
import type { ReaderTheme } from "@/lib/reading-display-preferences";
import { AnnotationLayer } from "./AnnotationLayer";

export interface PdfPageProps {
  doc: PdfDocument;
  materialId?: string;
  locator: number;
  /** CSS width the page should occupy; height follows the page's aspect ratio. */
  width: number;
  /** Placeholder aspect ratio (height / width) until the real page is measured. */
  fallbackRatio: number;
  /** False while the page is far outside the viewport — keeps memory bounded. */
  active: boolean;
  /** Keep mounted canvas, VRAM, and parsed worker page resident while near viewport. */
  keepAlive?: boolean;
  /** True while the user is actively wheel/trackpad scrolling. */
  isScrolling?: boolean;
  /** False when pre-rendering off-screen adjacent pages should be deferred. */
  shouldPrefetch?: boolean;
  /** Wait to start low-priority work until scrolling has settled. */
  movingFast?: boolean;
  /** 0 current, 1 exposed neighbour, 2 citation, 3 prefetch, 4 retained. */
  priority?: number;
  /**
   * Keep pdf.js's parsed copy of the page while it is near, even off-canvas:
   * scrolling back a page or two then repaints instead of parsing again.
   * Further away it is handed back. Defaults to ``active``.
   */
  retain?: boolean;
  annotations: AnnotationItem[];
  highlightedAnnotationId?: string | null;
  /** Transient highlight from `reader_goto`, as normalised rects. */
  flashRects?: Array<[number, number, number, number]>;
  /** How `flashRects` was located (quote pass or bbox), for observability. */
  flashMode?: string;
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
  keepAlive,
  isScrolling = false,
  shouldPrefetch = true,
  movingFast = false,
  retain,
  priority = 0,
  annotations,
  highlightedAnnotationId,
  flashRects,
  flashMode,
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
  const effectiveKeep = keepAlive ?? retain ?? active;
  const virtualized = keepAlive !== undefined || retain !== undefined;
  const { t } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const mountedCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const priorityRef = useRef(priority);
  const readerThemeRef = useRef(readerTheme);
  const pendingRenderRef = useRef<Promise<void> | null>(null);
  const evictedRef = useRef(false);
  const retryCountRef = useRef(0);
  const canvasPaintedKeyRef = useRef("");
  const canvasInFlightKeyRef = useRef("");
  const canvasControllerRef = useRef<AbortController | null>(null);
  const canvasRenderTaskRef = useRef<{ cancel: () => void; promise?: Promise<void> } | null>(null);
  const canvasRetryTimerRef = useRef<number | undefined>(undefined);
  const prevCanvasScopeRef = useRef<{ doc: PdfDocument; locator: number } | null>(null);
  const textLayerRenderedKeyRef = useRef("");
  const textLayerInFlightKeyRef = useRef("");
  const textLayerControllerRef = useRef<AbortController | null>(null);
  const textLayerTaskRef = useRef<{ cancel: () => void } | null>(null);
  const prevTextScopeRef = useRef<{ doc: PdfDocument; locator: number } | null>(null);
  const [canvasMounted, setCanvasMounted] = useState(() => active && effectiveKeep);
  const [prevCanvasMountScope, setPrevCanvasMountScope] = useState(() => ({
    doc,
    materialId,
    locator,
  }));
  if (
    prevCanvasMountScope.doc !== doc ||
    prevCanvasMountScope.materialId !== materialId ||
    prevCanvasMountScope.locator !== locator
  ) {
    setPrevCanvasMountScope({ doc, materialId, locator });
    setCanvasMounted(active && effectiveKeep);
  } else if (!effectiveKeep && canvasMounted) {
    setCanvasMounted(false);
  } else if (active && effectiveKeep && !canvasMounted) {
    setCanvasMounted(true);
  }
  const showCanvas = active || (effectiveKeep && canvasMounted);
  // Whether this page was ever drawn, ink-measured, or measured for pictures, so only those are handed back.
  const renderedRef = useRef(false);
  const measuredRef = useRef(false);
  const picturesMeasuredRef = useRef(false);
  const [ratio, setRatio] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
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

  const layout = useMemo(
    () => cropLayout(width, ratio ?? fallbackRatio, inkBox, cropMargins),
    [width, ratio, fallbackRatio, inkBox, cropMargins],
  );
  const [settledFullWidth, setSettledFullWidth] = useState<number>(() =>
    layout.fullWidth > 0 ? layout.fullWidth : 0,
  );

  useEffect(() => {
    if (layout.fullWidth <= 0) return;
    if (
      settledFullWidth === 0 ||
      canvasRef.current?.dataset.readerPdfPainted !== "true"
    ) {
      setSettledFullWidth(layout.fullWidth);
      return;
    }
    if (settledFullWidth === layout.fullWidth) return;
    const timer = window.setTimeout(() => {
      setSettledFullWidth(layout.fullWidth);
    }, 120);
    return () => window.clearTimeout(timer);
  }, [layout.fullWidth, settledFullWidth]);

  useEffect(() => {
    priorityRef.current = priority;
    pdfVram.setPriority(mountedCanvasRef.current ?? canvasRef.current, priority);
    if (active && evictedRef.current && priority <= 0) {
      evictedRef.current = false;
      retryCountRef.current = 0;
      setRenderNonce(n => n + 1);
    }
  }, [active, priority]);

  useEffect(() => {
    readerThemeRef.current = readerTheme;
  }, [readerTheme]);

  useEffect(() => {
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
    measuredRef.current = true;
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

  const canvasTargetKey = `${materialId ?? ""}:${locator}:${settledFullWidth}:${hideEmbeddedAnnotations ? 1 : 0}:${renderNonce}`;

  // Effect A: lifecycle owner for the canvas render task & VRAM; never tears down on active/isScrolling/movingFast/priority toggles.
  useEffect(() => {
    const prev = prevCanvasScopeRef.current;
    if (prev && (prev.doc !== doc || prev.locator !== locator)) {
      canvasPaintedKeyRef.current = "";
    }
    prevCanvasScopeRef.current = { doc, locator };

    if (!effectiveKeep || settledFullWidth <= 0) {
      canvasPaintedKeyRef.current = "";
      canvasInFlightKeyRef.current = "";
      if (canvasRetryTimerRef.current !== undefined) {
        window.clearTimeout(canvasRetryTimerRef.current);
        canvasRetryTimerRef.current = undefined;
      }
      canvasControllerRef.current?.abort();
      canvasControllerRef.current = null;
      try {
        canvasRenderTaskRef.current?.cancel();
      } catch {
        // Already settled.
      }
      canvasRenderTaskRef.current = null;
      const target = mountedCanvasRef.current ?? canvasRef.current;
      if (target) delete target.dataset.readerPdfPainted;
      pdfVram.release(target);
      mountedCanvasRef.current = null;
      return;
    }

    if (
      canvasPaintedKeyRef.current &&
      canvasPaintedKeyRef.current !== canvasTargetKey
    ) {
      canvasPaintedKeyRef.current = "";
    }

    return () => {
      if (canvasRetryTimerRef.current !== undefined) {
        window.clearTimeout(canvasRetryTimerRef.current);
        canvasRetryTimerRef.current = undefined;
      }
      canvasControllerRef.current?.abort();
      canvasControllerRef.current = null;
      try {
        canvasRenderTaskRef.current?.cancel();
      } catch {
        // Already settled.
      }
      canvasRenderTaskRef.current = null;
      canvasInFlightKeyRef.current = "";
      const target = mountedCanvasRef.current ?? canvasRef.current;
      if (target) delete target.dataset.readerPdfPainted;
      pdfVram.release(target);
      mountedCanvasRef.current = null;
    };
  }, [
    doc,
    materialId,
    locator,
    settledFullWidth,
    hideEmbeddedAnnotations,
    renderNonce,
    effectiveKeep,
    canvasTargetKey,
  ]);

  // Effect B: start canvas render when active and ready; active/isScrolling/movingFast/priority never cancel painted or in-flight work.
  useEffect(() => {
    if (!active || !effectiveKeep || settledFullWidth <= 0 || awaitingInk) return;
    if (
      settledFullWidth !== layout.fullWidth &&
      canvasRef.current?.dataset.readerPdfPainted !== "true"
    ) {
      return;
    }
    if (
      canvasPaintedKeyRef.current === canvasTargetKey ||
      canvasInFlightKeyRef.current === canvasTargetKey
    ) {
      return;
    }
    const alreadyPainted = canvasRef.current?.dataset.readerPdfPainted === "true";
    if (isScrolling) {
      if (priority > 0) return;
      if (alreadyPainted || movingFast) return;
    }
    if (shouldPrefetch === false && priority !== 0 && priority !== 2) return;

    const controller = new AbortController();
    canvasControllerRef.current = controller;
    canvasInFlightKeyRef.current = canvasTargetKey;
    const paintTarget = canvasRef.current;
    if (paintTarget) {
      mountedCanvasRef.current = paintTarget;
      delete paintTarget.dataset.readerPdfPainted;
    }
    setFailed(false);

    const isAborted = () =>
      controller.signal.aborted || canvasControllerRef.current !== controller;

    (async () => {
      try {
        const page = await pdfPageCache(doc).get(locator);
        renderedRef.current = true;
        if (isAborted()) return;

        const base = page.getViewport({ scale: 1 });
        if (base.width > 0) {
          setRatio(base.height / base.width);
        }
        const scale = settledFullWidth / base.width;
        const viewport = page.getViewport({ scale });

        const paintCanvas = async () => {
          const canvas = canvasRef.current;
          if (!canvas || isAborted()) return;
          // Wait briefly for a previously cancelled render to unwind so VRAM stays
          // bounded; because each pdf.js render() targets its own isolated scratch
          // canvas, overlapping renders can never corrupt the visible page canvas or
          // trigger pdf.js's "Cannot use the same canvas" error.
          if (pendingRenderRef.current) {
            await Promise.race([
              pendingRenderRef.current,
              new Promise<void>(resolve => window.setTimeout(resolve, 250)),
            ]);
          }
          if (isAborted() || canvasRef.current !== canvas) return;
          const multiplier = readerThemeRef.current !== "auto" ||
            document.documentElement.matches('[data-pdf-ink="adaptive"][data-theme-mode="dark"]') ? 2 : 1;
          // Two pages can be in view. At high zoom a single bitmap must
          // not consume the other page's share of the device budget.
          const unitBytes = viewport.width * viewport.height * 4 * multiplier;
          const maxDpr = virtualized ? Math.sqrt(pdfVram.limit / (2 * unitBytes)) : Infinity;
          const desired = canvasPixelRatio(
            viewport.width, viewport.height, Math.min(outputScale(), maxDpr),
          );
          const currentPriority = priorityRef.current;
          const dpr = pdfVram.reserve(
            canvas,
            viewport.width,
            viewport.height,
            desired,
            multiplier,
            currentPriority,
            () => {
              canvasRenderTaskRef.current?.cancel();
              delete canvas.dataset.readerPdfPainted;
              canvasPaintedKeyRef.current = "";
              evictedRef.current = true;
            },
          );
          if (!dpr) {
            // A speculative render can wait until promotion. Retrying
            // now competes with the visible pair and reports a false error.
            if (currentPriority >= 3) return "deferred";
            throw new Error("PDF canvas VRAM budget unavailable");
          }
          const targetWidth = Math.max(1, Math.floor(viewport.width * dpr));
          const targetHeight = Math.max(1, Math.floor(viewport.height * dpr));
          const scratch = document.createElement("canvas");
          scratch.width = targetWidth;
          scratch.height = targetHeight;
          // `canvas` only, never alongside `canvasContext`: pdf.js documents the
          // context parameter as backwards-compatibility requiring
          // `canvas: null`, and passing both is an unsupported combination.
          const task = page.render({
            canvas: scratch,
            viewport,
            transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined,
            annotationMode: hideEmbeddedAnnotations ? 0 : 1,
          }) as unknown as { cancel: () => void; promise: Promise<void> };
          canvasRenderTaskRef.current = task;
          const settled = task.promise.then(
            () => undefined,
            () => undefined,
          );
          pendingRenderRef.current = settled;
          try {
            await task.promise;
            if (!isAborted() && canvasRef.current === canvas) {
              canvas.width = targetWidth;
              canvas.height = targetHeight;
              canvas.style.width = "100%";
              canvas.style.height = "100%";
              const ctx = canvas.getContext("2d", { alpha: false });
              if (ctx && typeof ctx.drawImage === "function") {
                if (typeof ctx.fillRect === "function") {
                  ctx.fillStyle = "#ffffff";
                  ctx.fillRect(0, 0, targetWidth, targetHeight);
                }
                ctx.drawImage(scratch, 0, 0);
              }
              evictedRef.current = false;
              canvas.dataset.readerPdfPainted = "true";
              canvasPaintedKeyRef.current = canvasTargetKey;
            }
          } finally {
            // Release offscreen scratch backing store immediately.
            scratch.width = 0;
            scratch.height = 0;
            if (pendingRenderRef.current === settled) {
              pendingRenderRef.current = null;
            }
          }
        };

        const currentPriority = priorityRef.current;
        const [canvasOutcome] = await Promise.allSettled([
          pdfScheduler.run("canvas", currentPriority, controller.signal, paintCanvas),
        ]);
        if (isAborted()) return;
        if (canvasOutcome.status === "fulfilled" && canvasOutcome.value === "deferred") return;
        const canvasPainted =
          canvasOutcome.status === "fulfilled" &&
          canvasRef.current?.dataset.readerPdfPainted === "true";
        if (canvasPainted) {
          retryCountRef.current = 0;
          evictedRef.current = false;
          setFailed(false);
          return;
        }
        const reasonName =
          canvasOutcome.status === "rejected"
            ? ((canvasOutcome.reason as { name?: string } | null)?.name ?? "")
            : "";
        if (reasonName === "RenderingCancelledException") {
          // If evicted while still the primary visible page, schedule a clean repaint.
          if (evictedRef.current && priorityRef.current <= 0 && retryCountRef.current < 2) {
            retryCountRef.current += 1;
            canvasRetryTimerRef.current = window.setTimeout(() => {
              canvasRetryTimerRef.current = undefined;
              if (!controller.signal.aborted) setRenderNonce(n => n + 1);
            }, 180 * retryCountRef.current);
          }
          return;
        }
        if (retryCountRef.current < 2) {
          retryCountRef.current += 1;
          pdfPageCache(doc).release(locator);
          canvasRetryTimerRef.current = window.setTimeout(() => {
            canvasRetryTimerRef.current = undefined;
            if (!controller.signal.aborted) setRenderNonce(n => n + 1);
          }, 200 * retryCountRef.current);
          return;
        }
        setFailed(true);
      } catch (error) {
        // pdf.js throws RenderingCancelledException on a cancelled task — that
        // is the normal path when scrolling, not a failure to report.
        const name = (error as { name?: string } | null)?.name ?? "";
        if (!isAborted() && name !== "RenderingCancelledException") {
          if (retryCountRef.current < 2) {
            retryCountRef.current += 1;
            pdfPageCache(doc).release(locator);
            canvasRetryTimerRef.current = window.setTimeout(() => {
              canvasRetryTimerRef.current = undefined;
              if (!controller.signal.aborted) setRenderNonce(n => n + 1);
            }, 200 * retryCountRef.current);
          } else {
            setFailed(true);
          }
        }
      } finally {
        if (canvasInFlightKeyRef.current === canvasTargetKey) {
          canvasInFlightKeyRef.current = "";
        }
        if (canvasControllerRef.current === controller) {
          canvasControllerRef.current = null;
          canvasRenderTaskRef.current = null;
        }
      }
    })();
  }, [
    doc,
    materialId,
    locator,
    active,
    effectiveKeep,
    virtualized,
    isScrolling,
    shouldPrefetch,
    movingFast,
    priority,
    awaitingInk,
    settledFullWidth,
    layout.fullWidth,
    hideEmbeddedAnnotations,
    renderNonce,
    canvasTargetKey,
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
        priorityRef.current > 0 ||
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
      canvasPaintedKeyRef.current = "";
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

  const textTargetKey = `${materialId ?? ""}:${locator}:${settledFullWidth}:${renderNonce}`;
  // A standalone active page owns its selection layer. Only a virtualized
  // document also mounts neighbours. Only the active page and pending citation own text.
  // Never discard a selection or restart an in-flight layer for a scheduler
  // priority change when there is no retained window.
  const isPrimaryTextTarget = active && (!virtualized || priority === 0 || priority === 2);

  // Primary-only .textLayer cleanup: non-primary pages cancel in-flight text work and clear DOM spans.
  useEffect(() => {
    if (isPrimaryTextTarget) return;
    textLayerControllerRef.current?.abort();
    textLayerControllerRef.current = null;
    try {
      textLayerTaskRef.current?.cancel();
    } catch {
      // Already settled.
    }
    textLayerTaskRef.current = null;
    textLayerInFlightKeyRef.current = "";
    textLayerRenderedKeyRef.current = "";
    const container = textLayerRef.current;
    if (container) {
      container.replaceChildren();
      delete container.dataset.syntheticTextLayer;
      delete container.dataset.emptyTextLayer;
    }
  }, [isPrimaryTextTarget]);

  // Lifecycle owner for the text layer: cancels in-flight work ONLY when scope, width, or keepAlive state changes.
  useEffect(() => {
    const prev = prevTextScopeRef.current;
    if (prev && (prev.doc !== doc || prev.locator !== locator)) {
      textLayerRenderedKeyRef.current = "";
    }
    prevTextScopeRef.current = { doc, locator };

    if (!effectiveKeep || awaitingInk || settledFullWidth <= 0) {
      textLayerRenderedKeyRef.current = "";
      textLayerControllerRef.current?.abort();
      textLayerControllerRef.current = null;
      try {
        textLayerTaskRef.current?.cancel();
      } catch {
        // Already settled.
      }
      textLayerTaskRef.current = null;
      textLayerInFlightKeyRef.current = "";
      return;
    }

    if (
      textLayerRenderedKeyRef.current &&
      textLayerRenderedKeyRef.current !== textTargetKey
    ) {
      textLayerRenderedKeyRef.current = "";
    }

    return () => {
      textLayerControllerRef.current?.abort();
      textLayerControllerRef.current = null;
      try {
        textLayerTaskRef.current?.cancel();
      } catch {
        // Already settled.
      }
      textLayerTaskRef.current = null;
      textLayerInFlightKeyRef.current = "";
    };
  }, [
    doc,
    materialId,
    locator,
    settledFullWidth,
    effectiveKeep,
    awaitingInk,
    renderNonce,
    textTargetKey,
  ]);

  // Trigger text layer rendering only on the primary visible (or jump target) page.
  useEffect(() => {
    if (
      !isPrimaryTextTarget ||
      !effectiveKeep ||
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

    void pdfScheduler
      .run("text", priorityRef.current, controller.signal, async () => {
        const pdfjs = await loadPdfjs();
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
          if (
            !controller.signal.aborted &&
            textLayerControllerRef.current === controller
          ) {
            textLayerRenderedKeyRef.current = textTargetKey;
          }
          if (materialId) {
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
                // Ignore aborted OCR fetch.
              });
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
        if (
          !controller.signal.aborted &&
          textLayerControllerRef.current === controller
        ) {
          textLayerRenderedKeyRef.current = textTargetKey;
        }
      })
      .catch(() => {
        // Ignore cancelled text layer task during rapid scrolling
      })
      .finally(() => {
        if (textLayerInFlightKeyRef.current === textTargetKey) {
          textLayerInFlightKeyRef.current = "";
        }
        if (textLayerControllerRef.current === controller) {
          textLayerControllerRef.current = null;
          textLayerTaskRef.current = null;
        }
      });
  }, [
    doc,
    materialId,
    locator,
    settledFullWidth,
    layout.fullWidth,
    active,
    isPrimaryTextTarget,
    effectiveKeep,
    awaitingInk,
    movingFast,
    isScrolling,
    priority,
    renderNonce,
    textTargetKey,
  ]);

  // Measure picture hotspots only for the settled primary active page so large
  // PDFs do not decode hundreds of operator lists during scroll or pre-render.
  const imageBoxesMeasured = imageState?.key === inkKey;
  useEffect(() => {
    if (!active || priority > 0 || movingFast || isScrolling || imageBoxesMeasured) return;
    let cancelled = false;
    picturesMeasuredRef.current = true;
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

  // Free the canvas bitmap and text layer only when the page leaves the keepAlive window.
  useEffect(() => {
    if (effectiveKeep) return;
    canvasPaintedKeyRef.current = "";
    pdfVram.release(mountedCanvasRef.current ?? canvasRef.current);
    mountedCanvasRef.current = null;
    textLayerRenderedKeyRef.current = "";
    const container = textLayerRef.current;
    if (container) {
      container.replaceChildren();
      delete container.dataset.syntheticTextLayer;
      delete container.dataset.emptyTextLayer;
    }
  }, [effectiveKeep]);

  // The bitmap is only half of it: pdf.js keeps each page's decoded images
  // and operator list until told to let go — tens of MB a page for a scan.
  useEffect(() => {
    // `cleanup` waits for a cancelled render to settle before it frees.
    // Only pages that were drawn or measured: asking for the rest would load them.
    if (
      effectiveKeep ||
      !(
        renderedRef.current ||
        measuredRef.current ||
        picturesMeasuredRef.current
      )
    ) {
      return;
    }
    pdfPageCache(doc).release(locator);
    renderedRef.current =
      measuredRef.current =
      picturesMeasuredRef.current =
        false;
  }, [effectiveKeep, doc, locator]);

  useEffect(
    () => () => {
      if (canvasRetryTimerRef.current !== undefined) {
        window.clearTimeout(canvasRetryTimerRef.current);
        canvasRetryTimerRef.current = undefined;
      }
      canvasControllerRef.current?.abort();
      canvasControllerRef.current = null;
      try {
        canvasRenderTaskRef.current?.cancel();
      } catch {
        // Already settled.
      }
      canvasRenderTaskRef.current = null;
      canvasPaintedKeyRef.current = "";
      canvasInFlightKeyRef.current = "";
      textLayerRenderedKeyRef.current = "";
      textLayerControllerRef.current?.abort();
      textLayerControllerRef.current = null;
      try {
        textLayerTaskRef.current?.cancel();
      } catch {
        // Already settled.
      }
      textLayerTaskRef.current = null;
      textLayerInFlightKeyRef.current = "";
      pdfVram.release(mountedCanvasRef.current ?? canvasRef.current);
      mountedCanvasRef.current = null;
      if (
        renderedRef.current ||
        measuredRef.current ||
        picturesMeasuredRef.current
      ) {
        pdfPageCache(doc).release(locator);
        renderedRef.current =
          measuredRef.current =
          picturesMeasuredRef.current =
            false;
      }
    },
    [doc, locator],
  );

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
        {showCanvas && <canvas ref={canvasRef} className="block h-full w-full" />}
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
        <AnnotationLayer
          annotations={pageAnnotations}
          highlightedAnnotationId={highlightedAnnotationId}
          flashRects={flashRects}
          flashMode={flashMode}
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
      {!showCanvas && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <span className="font-mono text-[12px] text-[var(--muted-foreground)]">{locator}</span>
        </div>
      )}
      {failed && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-[color-mix(in_srgb,var(--card)_92%,transparent)] px-6 text-center">
          <span className="text-[12px] text-[var(--muted-foreground)]">
            {t("This page could not be rendered.")}
          </span>
          <button
            type="button"
            onClick={() => {
              retryCountRef.current = 0;
              evictedRef.current = false;
              canvasPaintedKeyRef.current = "";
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
