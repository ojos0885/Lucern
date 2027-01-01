"use client";

import dynamic from "next/dynamic";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import { notify } from "@/lib/notifications";
import type { NormalisedRect } from "@/lib/reading-api";
import { READER_CLEAR_FLASH_EVENT } from "@/lib/reading-reader-action";
import { pdfVram } from "@/lib/pdf-vram-manager";
import { pdfPageCache } from "@/lib/pdf-worker-pages";
import type { PdfDocument } from "@/lib/pdfjs-loader";

import type { PdfAreaSnipOverlayProps, SnipCapture } from "./pdf-snip-types";

const PdfSnipActions = dynamic(
  () => import("./PdfSnipActions").then(m => m.PdfSnipActions),
  {
    ssr: false,
  },
);

export type { PdfAreaSnipOverlayProps, SnipCapture } from "./pdf-snip-types";

async function renderVectorCropToDataUrl(
  doc: PdfDocument,
  locator: number,
  rect: NormalisedRect,
): Promise<string | null> {
  const out = document.createElement("canvas");
  let reserved = false;
  try {
    const page = await pdfPageCache(doc).get(locator);
    const baseViewport = page.getViewport({ scale: 1 });
    if (!baseViewport.width || !baseViewport.height) return null;
    const [left, top, right, bottom] = rect;
    const cropX = left * baseViewport.width;
    const cropY = top * baseViewport.height;
    const cropW = Math.max(1, (right - left) * baseViewport.width);
    const cropH = Math.max(1, (bottom - top) * baseViewport.height);
    let scale = Math.min(3.5, Math.max(2.8, 1600 / cropW));
    if (cropH * scale < 480) {
      scale = Math.min(4.5, 480 / cropH);
    }
    if (cropW * scale > 2048) {
      scale = 2048 / cropW;
    }
    if (cropH * scale > 2048) {
      scale = Math.min(scale, 2048 / cropH);
    }
    const outWidth = Math.max(1, Math.min(2048, Math.round(cropW * scale)));
    const outHeight = Math.max(1, Math.min(2048, Math.round(cropH * scale)));
    const vramScale = pdfVram.reserve(out, outWidth, outHeight, 1, 1, -2, () => {});
    if (!vramScale) return null;
    reserved = true;
    out.width = Math.max(1, Math.floor(outWidth * vramScale));
    out.height = Math.max(1, Math.floor(outHeight * vramScale));
    const effScale = scale * vramScale;
    const task = page.render({
      canvas: out,
      viewport: baseViewport,
      transform: [effScale, 0, 0, effScale, -cropX * effScale, -cropY * effScale],
    }) as unknown as { promise: Promise<void> };
    await task.promise;
    const blob = await new Promise<Blob | null>((resolve) =>
      out.toBlob(resolve, "image/png"),
    );
    if (!blob) return null;
    return await new Promise<string | null>((resolve) => {
      const reader = new FileReader();
      reader.onload = () =>
        resolve(typeof reader.result === "string" ? reader.result : null);
      reader.onerror = () => resolve(null);
      reader.readAsDataURL(blob);
    });
  } catch {
    return null;
  } finally {
    if (reserved) pdfVram.release(out);
  }
}

async function sliceCanvasToDataUrl(
  pageEl: HTMLElement,
  rect: NormalisedRect,
): Promise<string | null> {
  const source = pageEl.querySelector<HTMLCanvasElement>(
    "canvas[data-reader-pdf-painted]",
  );
  if (!source?.width || !source.height) return null;
  const [left, top, right, bottom] = rect;
  const x = Math.floor(left * source.width),
    y = Math.floor(top * source.height);
  const width = Math.ceil(right * source.width) - x,
    height = Math.ceil(bottom * source.height) - y;
  const out = document.createElement("canvas");
  const scale = pdfVram.reserve(out, width, height, 1, 1, -2, () => {}, source);
  if (!scale) return null;
  try {
    out.width = Math.max(1, Math.floor(width * scale));
    out.height = Math.max(1, Math.floor(height * scale));
    const ctx = out.getContext("2d");
    if (!ctx) return null;
    ctx.drawImage(source, x, y, width, height, 0, 0, out.width, out.height);
    const blob = await new Promise<Blob | null>(resolve =>
      out.toBlob(resolve, "image/png"),
    );
    if (!blob) return null;
    return await new Promise<string | null>(resolve => {
      const reader = new FileReader();
      reader.onload = () =>
        resolve(typeof reader.result === "string" ? reader.result : null);
      reader.onerror = () => resolve(null);
      reader.readAsDataURL(blob);
    });
  } catch {
    return null;
  } finally {
    pdfVram.release(out);
  }
}

export interface PdfMarqueeLayerExtendedProps extends PdfAreaSnipOverlayProps {
  doc?: PdfDocument | null;
  lockedHighlight?: boolean;
  workspaceId?: string;
  onSnipActivityChange?: (active: boolean) => void;
}

export function PdfMarqueeLayer({
  scrollRef,
  doc = null,
  materialId,
  materialTitle = "",
  materialKind = "general",
  snipMode = false,
  lockedHighlight = false,
  workspaceId,
  onExitSnipMode,
  onSaveExcerpt,
  onSnipActivityChange,
}: PdfMarqueeLayerExtendedProps) {
  const { t } = useTranslation();
  const generation = useRef(0);
  const [prevSnipMode, setPrevSnipMode] = useState(snipMode);
  const [dragBox, setDragBox] = useState<{
    mode: "snip" | "highlight";
    locator: number;
    pointerId: number;
    pageEl: HTMLElement;
    originAnnotationEl: HTMLButtonElement | null;
    startX: number;
    startY: number;
    curX: number;
    curY: number;
  } | null>(null);
  const [capture, setCapture] = useState<SnipCapture | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const modalOpenRef = useRef(false);
  const handleModalOpenChange = useCallback((open: boolean) => {
    modalOpenRef.current = open;
    setModalOpen(open);
  }, []);
  useEffect(() => {
    onSnipActivityChange?.(Boolean(dragBox || capture || modalOpen));
  }, [capture, dragBox, modalOpen, onSnipActivityChange]);
  if (prevSnipMode !== snipMode) {
    setPrevSnipMode(snipMode);
    if (prevSnipMode && !snipMode && !modalOpen) {
      setCapture(null);
      setDragBox(null);
    }
  }
  const dismiss = useCallback(() => {
    generation.current++;
    modalOpenRef.current = false;
    setModalOpen(false);
    setCapture(null);
    setDragBox(null);
  }, []);
  useEffect(() => {
    if (!snipMode) {
      generation.current++;
    }
  }, [snipMode]);
  useEffect(() => {
    if (!capture) return;
    const onOutsidePointerDown = (event: PointerEvent) => {
      if (event.button !== 0) return;
      if (modalOpenRef.current) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest('[data-snip-action-bar], [data-dialog-layer], [aria-modal="true"]')) return;
      if (
        (snipMode || event.altKey) &&
        scrollRef.current?.contains(target) &&
        target?.closest("[data-reader-unit]")
      ) {
        return;
      }
      dismiss();
    };
    window.addEventListener("pointerdown", onOutsidePointerDown, {
      capture: true,
    });
    return () =>
      window.removeEventListener("pointerdown", onOutsidePointerDown, {
        capture: true,
      });
  }, [capture, dismiss, scrollRef, snipMode]);
  useEffect(() => {
    const root = scrollRef.current;
    if (!root) return;
    // Invalidate pending crops before the scroll element changes or unmounts.
    const invalidateCrop = () => { generation.current++; };
    const onScroll = () => {
      if (modalOpenRef.current) return;
      invalidateCrop();
      setCapture(null);
    };
    root.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      invalidateCrop();
      root.removeEventListener("scroll", onScroll);
    };
  }, [scrollRef, materialId]);
  useEffect(() => {
    const root = scrollRef.current;
    if (!root) return;

    const resolveSnipPageEl = (
      target: HTMLElement | null,
      clientY: number,
      allowMarginFallback: boolean,
    ): HTMLElement | null => {
      const direct = target?.closest<HTMLElement>("[data-reader-unit]");
      if (direct) return direct;
      if (!allowMarginFallback) return null;
      const pages = root.querySelectorAll<HTMLElement>("[data-reader-unit]");
      let best: HTMLElement | null = null;
      let bestDist = 96;
      for (const candidate of pages) {
        const rect = candidate.getBoundingClientRect();
        if (rect.height <= 0 || rect.width <= 0) continue;
        if (clientY >= rect.top && clientY <= rect.bottom) return candidate;
        const dist = clientY < rect.top ? rect.top - clientY : clientY - rect.bottom;
        if (dist < bestDist) {
          bestDist = dist;
          best = candidate;
        }
      }
      return best;
    };

    const onPointerDown = (event: PointerEvent) => {
      if (event.button !== 0) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("[data-snip-action-bar]")) return;

      const isSnipTrigger = snipMode || event.altKey;
      const pageEl = resolveSnipPageEl(target, event.clientY, isSnipTrigger);
      if (!pageEl) {
        if (isSnipTrigger) {
          event.preventDefault();
          window.getSelection()?.removeAllRanges();
        }
        return;
      }
      const locator = Number(pageEl.dataset.readerUnit || "0");
      if (!locator) return;

      const textLayer = pageEl.querySelector<HTMLElement>(".textLayer");
      const isPureImagePage =
        textLayer?.dataset.emptyTextLayer === "true" ||
        (textLayer !== null && textLayer.childElementCount === 0);
      const isLockedHighlightRect = Boolean(
        !isSnipTrigger && lockedHighlight && isPureImagePage && onSaveExcerpt,
      );
      if (!isSnipTrigger && !isLockedHighlightRect) return;

      const originAnnotationEl =
        target?.closest<HTMLButtonElement>("button[data-reader-annotation]") ??
        null;

      event.preventDefault();
      event.stopPropagation();
      generation.current++;
      setCapture(null);
      window.getSelection()?.removeAllRanges();
      window.dispatchEvent(new CustomEvent(READER_CLEAR_FLASH_EVENT));
      setDragBox({
        mode: isLockedHighlightRect ? "highlight" : "snip",
        locator,
        pointerId: event.pointerId,
        pageEl,
        originAnnotationEl,
        startX: event.clientX,
        startY: event.clientY,
        curX: event.clientX,
        curY: event.clientY,
      });
    };

    const onSelectStart = (event: Event) => {
      if (!snipMode) return;
      const target = event.target as Node | null;
      if (target instanceof HTMLElement && target.closest("[data-snip-action-bar]")) return;
      if (!target || root.contains(target)) {
        event.preventDefault();
      }
    };

    root.addEventListener("pointerdown", onPointerDown, { capture: true });
    document.addEventListener("selectstart", onSelectStart, { capture: true });
    return () => {
      root.removeEventListener("pointerdown", onPointerDown, { capture: true });
      document.removeEventListener("selectstart", onSelectStart, { capture: true });
    };
  }, [lockedHighlight, onSaveExcerpt, scrollRef, snipMode]);

  useEffect(() => {
    if (!dragBox) return;
    const onSelectStartDuringDrag = (event: Event) => {
      event.preventDefault();
    };
    document.addEventListener("selectstart", onSelectStartDuringDrag, { capture: true });
    return () => {
      document.removeEventListener("selectstart", onSelectStartDuringDrag, { capture: true });
    };
  }, [dragBox]);

  useEffect(() => {
    if (!dragBox) return;

    const onMove = (event: PointerEvent) => {
      if (event.pointerId !== dragBox.pointerId) return;
      setDragBox(prev =>
        prev ? { ...prev, curX: event.clientX, curY: event.clientY } : null,
      );
    };

    const onUp = async (event: PointerEvent) => {
      if (event.pointerId !== dragBox.pointerId) return;
      setDragBox(null);
      if (!dragBox.pageEl.isConnected) return;
      // "Fit text" clips the translated full-page canvas inside this frame.
      const frame = dragBox.pageEl.getBoundingClientRect();
      const leftPx = Math.max(
        frame.left,
        Math.min(dragBox.startX, event.clientX),
      );
      const rightPx = Math.min(
        frame.right,
        Math.max(dragBox.startX, event.clientX),
      );
      const topPx = Math.max(
        frame.top,
        Math.min(dragBox.startY, event.clientY),
      );
      const bottomPx = Math.min(
        frame.bottom,
        Math.max(dragBox.startY, event.clientY),
      );
      const widthPx = rightPx - leftPx;
      const heightPx = bottomPx - topPx;

      if (widthPx < 10 || heightPx < 10) {
        if (dragBox.originAnnotationEl?.isConnected) {
          dragBox.originAnnotationEl.click();
        }
        return;
      }

      const coordBox =
        dragBox.pageEl.querySelector<HTMLElement>("[data-reader-page-box]") ??
        dragBox.pageEl;
      const bounds = coordBox.getBoundingClientRect();
      if (!bounds.width || !bounds.height) return;

      const normLeft = Math.max(
        0,
        Math.min(1, (leftPx - bounds.left) / bounds.width),
      );
      const normTop = Math.max(
        0,
        Math.min(1, (topPx - bounds.top) / bounds.height),
      );
      const normRight = Math.max(
        0,
        Math.min(1, (rightPx - bounds.left) / bounds.width),
      );
      const normBottom = Math.max(
        0,
        Math.min(1, (bottomPx - bounds.top) / bounds.height),
      );
      if (normRight <= normLeft || normBottom <= normTop) return;

      const normRect: NormalisedRect = [
        normLeft,
        normTop,
        normRight,
        normBottom,
      ];
      const bbox: [number, number, number, number] = [
        Math.round(normLeft * 1000),
        Math.round(normTop * 1000),
        Math.round(normRight * 1000),
        Math.round(normBottom * 1000),
      ];
      if (bbox[0] === bbox[2] || bbox[1] === bbox[3]) return;
      if (dragBox.mode === "highlight") {
        void onSaveExcerpt?.({
          locator: dragBox.locator,
          rects: [normRect],
          bbox,
        });
        return;
      }
      const currentRequest = ++generation.current;
      const dataUrl =
        (doc ? await renderVectorCropToDataUrl(doc, dragBox.locator, normRect) : null) ??
        (await sliceCanvasToDataUrl(dragBox.pageEl, normRect));
      if (currentRequest !== generation.current || !dragBox.pageEl.isConnected)
        return;
      if (!dataUrl) {
        notify(t("Still loading…"), { tone: "info" });
        return;
      }

      setCapture({
        locator: dragBox.locator,
        screenRect: {
          left: leftPx,
          top: topPx,
          width: widthPx,
          height: heightPx,
        },
        normRect,
        bbox,
        dataUrl,
      });
    };

    const onCancel = (event: PointerEvent) => {
      if (event.pointerId === dragBox.pointerId) setDragBox(null);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel);
    };
  }, [doc, dragBox, onSaveExcerpt, t]);

  useEffect(() => {
    if (!capture && !snipMode) return;
    const onKey = (event: KeyboardEvent) => {
      if (
        event.isComposing ||
        modalOpenRef.current ||
        (event.target instanceof Element &&
          event.target.closest('[data-dialog-layer], [aria-modal="true"]'))
      )
        return;
      if (event.key === "Escape") {
        dismiss();
        window.dispatchEvent(new CustomEvent(READER_CLEAR_FLASH_EVENT));
        onExitSnipMode?.();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [capture, dismiss, onExitSnipMode, snipMode]);

  const activeBox = dragBox
    ? {
        left: Math.min(dragBox.startX, dragBox.curX),
        top: Math.min(dragBox.startY, dragBox.curY),
        width: Math.abs(dragBox.curX - dragBox.startX),
        height: Math.abs(dragBox.curY - dragBox.startY),
      }
    : (capture?.screenRect ?? null);

  if (!snipMode && !activeBox) return null;

  return (
    <>
      {snipMode && !activeBox && (
        <div
          data-testid="pdf-area-snip-banner"
          className="pointer-events-none sticky top-2 z-30 mx-auto mb-2 flex w-fit items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--background)] px-3 py-1 text-[12.5px] font-medium text-[var(--foreground)] shadow-sm"
        >
          <span>
            {t("snip_mode_hint", {
              defaultValue:
                "框选模式已开启：在页面上拖拽框选公式、例题或图表（按 Esc 退出）",
            })}
          </span>
        </div>
      )}

      {activeBox && (
        <div
          data-testid="pdf-area-snip-box"
          style={{
            position: "fixed",
            left: activeBox.left,
            top: activeBox.top,
            width: activeBox.width,
            height: activeBox.height,
          }}
          className="pointer-events-none z-40 rounded-md border-2 border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_12%,transparent)]"
        />
      )}

      {capture && (
        <PdfSnipActions
          initialCapture={capture}
          scrollRef={scrollRef}
          materialId={materialId}
          materialTitle={materialTitle}
          materialKind={materialKind}
          workspaceId={workspaceId}
          onExitSnipMode={onExitSnipMode}
          onSaveExcerpt={onSaveExcerpt}
          onModalOpenChange={handleModalOpenChange}
          onDismiss={dismiss}
        />
      )}
    </>
  );
}
