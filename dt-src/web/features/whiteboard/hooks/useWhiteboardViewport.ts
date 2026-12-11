"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export interface WhiteboardViewportState {
  tx: number;
  ty: number;
  zoom: number;
  isPanning: boolean;
}

export interface UseWhiteboardViewportOptions {
  minZoom?: number;
  maxZoom?: number;
  step?: number;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function useWhiteboardViewport({
  minZoom = 0.5,
  maxZoom = 2.0,
  step = 0.15,
}: UseWhiteboardViewportOptions = {}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const [viewport, setViewport] = useState<WhiteboardViewportState>({
    tx: 0,
    ty: 0,
    zoom: 1,
    isPanning: false,
  });

  const activePointersRef = useRef<Map<number, { x: number; y: number }>>(new Map());
  const panOriginRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    origTx: number;
    origTy: number;
  } | null>(null);

  const viewportRef = useRef(viewport);
  useEffect(() => {
    viewportRef.current = viewport;
  }, [viewport]);

  const zoomAt = useCallback(
    (nextZoomRaw: number, clientX?: number, clientY?: number) => {
      const container = containerRef.current;
      setViewport((prev) => {
        const nextZoom = clamp(Math.round(nextZoomRaw * 100) / 100, minZoom, maxZoom);
        if (nextZoom === prev.zoom) return prev;
        if (!container || clientX === undefined || clientY === undefined) {
          return { ...prev, zoom: nextZoom };
        }
        const rect = container.getBoundingClientRect();
        const px = clientX - rect.left;
        const py = clientY - rect.top;
        const scaleRatio = nextZoom / prev.zoom;
        const nextTx = px - (px - prev.tx) * scaleRatio;
        const nextTy = py - (py - prev.ty) * scaleRatio;
        return {
          ...prev,
          zoom: nextZoom,
          tx: Math.round(nextTx),
          ty: Math.round(nextTy),
        };
      });
    },
    [maxZoom, minZoom],
  );

  const zoomIn = useCallback(() => {
    const container = containerRef.current;
    const rect = container?.getBoundingClientRect();
    const cx = rect ? rect.left + rect.width / 2 : undefined;
    const cy = rect ? rect.top + rect.height / 2 : undefined;
    zoomAt(viewportRef.current.zoom + step, cx, cy);
  }, [step, zoomAt]);

  const zoomOut = useCallback(() => {
    const container = containerRef.current;
    const rect = container?.getBoundingClientRect();
    const cx = rect ? rect.left + rect.width / 2 : undefined;
    const cy = rect ? rect.top + rect.height / 2 : undefined;
    zoomAt(viewportRef.current.zoom - step, cx, cy);
  }, [step, zoomAt]);

  const resetViewport = useCallback(() => {
    setViewport({ tx: 0, ty: 0, zoom: 1, isPanning: false });
  }, []);

  const centerOnElement = useCallback((el: HTMLElement | null) => {
    const container = containerRef.current;
    if (!container || !el) return;
    const cRect = container.getBoundingClientRect();
    const eRect = el.getBoundingClientRect();
    const dx = cRect.left + cRect.width / 2 - (eRect.left + eRect.width / 2);
    const dy = cRect.top + cRect.height / 2 - (eRect.top + eRect.height / 2);
    setViewport((prev) => ({
      ...prev,
      tx: Math.round(prev.tx + dx),
      ty: Math.round(prev.ty + dy),
    }));
  }, []);

  const handlePointerDown = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 && event.pointerType === "mouse") return;
    const target = event.target as HTMLElement | null;
    if (
      target &&
      target.closest(
        "button, a, input, textarea, select, [role='button'], [role='tab'], [data-wb-interactive='true']",
      )
    ) {
      return;
    }

    activePointersRef.current.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });
    if (activePointersRef.current.size > 1) {
      panOriginRef.current = null;
      setViewport((prev) => (prev.isPanning ? { ...prev, isPanning: false } : prev));
      return;
    }

    try {
      event.currentTarget.setPointerCapture(event.pointerId);
    } catch {
      /* synthetic test pointer events may not support capture */
    }
    panOriginRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      origTx: viewportRef.current.tx,
      origTy: viewportRef.current.ty,
    };
    setViewport((prev) => ({ ...prev, isPanning: true }));
  }, []);

  const handlePointerMove = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (activePointersRef.current.has(event.pointerId)) {
      activePointersRef.current.set(event.pointerId, {
        x: event.clientX,
        y: event.clientY,
      });
    }
    if (activePointersRef.current.size > 1) return;
    const origin = panOriginRef.current;
    if (!origin || origin.pointerId !== event.pointerId) return;
    const dx = event.clientX - origin.startX;
    const dy = event.clientY - origin.startY;
    setViewport((prev) => ({
      ...prev,
      tx: Math.round(origin.origTx + dx),
      ty: Math.round(origin.origTy + dy),
    }));
  }, []);

  const endPan = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    activePointersRef.current.delete(event.pointerId);
    if (panOriginRef.current?.pointerId === event.pointerId) {
      panOriginRef.current = null;
    }
    try {
      if (event.currentTarget.hasPointerCapture(event.pointerId)) {
        event.currentTarget.releasePointerCapture(event.pointerId);
      }
    } catch {
      /* ignore */
    }
    setViewport((prev) => (prev.isPanning ? { ...prev, isPanning: false } : prev));
  }, []);

  const handleDoubleClick = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        target.closest("button, a, input, textarea, select, [data-wb-interactive='true']")
      ) {
        return;
      }
      resetViewport();
    },
    [resetViewport],
  );

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const onWheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      const delta = event.deltaY < 0 ? 0.1 : -0.1;
      zoomAt(viewportRef.current.zoom + delta, event.clientX, event.clientY);
    };
    container.addEventListener("wheel", onWheel, { passive: false });
    return () => container.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  return {
    containerRef,
    canvasRef,
    viewport,
    zoomIn,
    zoomOut,
    zoomAt,
    resetViewport,
    centerOnElement,
    canvasStyle: {
      transform: `translate3d(${viewport.tx}px, ${viewport.ty}px, 0) scale(${viewport.zoom})`,
    },
    bindContainerProps: {
      onPointerDown: handlePointerDown,
      onPointerMove: handlePointerMove,
      onPointerUp: endPan,
      onPointerCancel: endPan,
      onDoubleClick: handleDoubleClick,
    },
  };
}
