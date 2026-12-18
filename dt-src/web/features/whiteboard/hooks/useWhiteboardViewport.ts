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
  /** Initial canvas anti-accidental-touch lock state (uncontrolled mode). */
  initialLocked?: boolean;
  /** Controlled canvas lock state; when provided, overrides internal state. */
  locked?: boolean;
  /** Callback fired when lock state changes. */
  onLockedChange?: (locked: boolean) => void;
  /** When true, primary pointer dragging only pans while Space is held. */
  requireSpaceToPan?: boolean;
}

export interface FloatingPoint {
  x: number;
  y: number;
}

export interface FloatingSize {
  width: number;
  height: number;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function sanitizeFinite(value: number, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function sanitizeCoord(value: number, fallback: number): number {
  if (typeof value !== "number" || Number.isNaN(value)) return fallback;
  if (value === Number.POSITIVE_INFINITY) return Number.MAX_SAFE_INTEGER;
  if (value === Number.NEGATIVE_INFINITY) return -Number.MAX_SAFE_INTEGER;
  return value;
}

/**
 * Clamp a floating toolbar/pill coordinate strictly inside the visible viewport
 * with symmetric safe margins so floating controls can never be dragged off-screen.
 */
export function clampFloatingPosition(
  pos: FloatingPoint,
  panelSize: FloatingSize,
  viewportSize: FloatingSize,
  margin = 12,
): FloatingPoint {
  const safeMargin = Math.max(0, sanitizeFinite(margin, 12));
  const vpW = Math.max(0, sanitizeFinite(viewportSize.width, 0));
  const vpH = Math.max(0, sanitizeFinite(viewportSize.height, 0));
  const panelW = Math.max(0, sanitizeFinite(panelSize.width, 0));
  const panelH = Math.max(0, sanitizeFinite(panelSize.height, 0));
  const rawX = sanitizeCoord(pos.x, safeMargin);
  const rawY = sanitizeCoord(pos.y, safeMargin);

  const availW = Math.max(0, vpW - panelW);
  const availH = Math.max(0, vpH - panelH);
  const minX = Math.min(safeMargin, availW);
  const maxX = Math.max(minX, vpW - panelW - safeMargin);
  const minY = Math.min(safeMargin, availH);
  const maxY = Math.max(minY, vpH - panelH - safeMargin);

  return {
    x: clamp(rawX, minX, maxX),
    y: clamp(rawY, minY, maxY),
  };
}

function toElement(target: EventTarget | null): Element | null {
  if (!target) return null;
  if (target instanceof Element) return target;
  if (target instanceof Node) return target.parentElement;
  return null;
}

function isEditableElement(target: EventTarget | null): boolean {
  const el = toElement(target);
  if (!el) return false;
  if (el instanceof HTMLElement && el.isContentEditable) return true;
  const tag = el.tagName.toUpperCase();
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (
    el.closest(
      "input, textarea, select, [role='textbox'], [role='searchbox'], [role='combobox']",
    )
  ) {
    return true;
  }
  let cur: Element | null = el;
  while (cur) {
    if (cur.hasAttribute("contenteditable")) {
      const val = (cur.getAttribute("contenteditable") ?? "").trim().toLowerCase();
      if (val === "" || val === "true" || val === "plaintext-only") return true;
      if (val === "false") return false;
    }
    cur = cur.parentElement;
  }
  return false;
}

function isNativeSpaceControl(target: EventTarget | null): boolean {
  const el = toElement(target);
  if (!el) return false;
  return Boolean(
    el.closest(
      "button, a[href], summary, [role='button'], [role='tab'], [role='slider'], [role='checkbox'], [role='switch'], [role='radio']",
    ),
  );
}

export function useWhiteboardViewport({
  minZoom = 0.5,
  maxZoom = 2.0,
  step = 0.15,
  initialLocked = false,
  locked: controlledLocked,
  onLockedChange,
  requireSpaceToPan = false,
}: UseWhiteboardViewportOptions = {}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const [viewport, setViewport] = useState<WhiteboardViewportState>({
    tx: 0,
    ty: 0,
    zoom: 1,
    isPanning: false,
  });
  const [internalLocked, setInternalLocked] = useState<boolean>(initialLocked);
  const [isSpacePressed, setIsSpacePressed] = useState<boolean>(false);

  const locked = controlledLocked !== undefined ? controlledLocked : internalLocked;

  // Reset transient Space/panning state immediately when controlled `locked` transitions to true
  const [prevLocked, setPrevLocked] = useState<boolean>(locked);
  if (prevLocked !== locked) {
    setPrevLocked(locked);
    if (locked) {
      if (isSpacePressed) setIsSpacePressed(false);
      if (viewport.isPanning) {
        setViewport((prev) => (prev.isPanning ? { ...prev, isPanning: false } : prev));
      }
    }
  }

  const activePointersRef = useRef<Map<number, { x: number; y: number }>>(new Map());
  const panOriginRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    origTx: number;
    origTy: number;
  } | null>(null);

  const viewportRef = useRef(viewport);
  const lockedRef = useRef(locked);
  const spacePressedRef = useRef(isSpacePressed);
  const onLockedChangeRef = useRef(onLockedChange);

  useEffect(() => {
    viewportRef.current = viewport;
  }, [viewport]);

  useEffect(() => {
    lockedRef.current = locked;
    if (locked) {
      panOriginRef.current = null;
      activePointersRef.current.clear();
      spacePressedRef.current = false;
    }
  }, [locked]);

  useEffect(() => {
    spacePressedRef.current = isSpacePressed && !locked;
  }, [isSpacePressed, locked]);

  useEffect(() => {
    onLockedChangeRef.current = onLockedChange;
  }, [onLockedChange]);

  const setLocked = useCallback(
    (next: boolean | ((prev: boolean) => boolean)) => {
      const resolved =
        typeof next === "function" ? next(lockedRef.current) : Boolean(next);
      if (resolved) {
        panOriginRef.current = null;
        activePointersRef.current.clear();
        spacePressedRef.current = false;
        setIsSpacePressed(false);
        setViewport((prev) => (prev.isPanning ? { ...prev, isPanning: false } : prev));
      }
      if (controlledLocked === undefined) {
        setInternalLocked(resolved);
      }
      onLockedChangeRef.current?.(resolved);
    },
    [controlledLocked],
  );

  const toggleLocked = useCallback(() => {
    setLocked((prev) => !prev);
  }, [setLocked]);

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

  // Space-to-pan keyboard listeners (ignored inside text inputs, native focused controls, or when locked)
  useEffect(() => {
    if (typeof window === "undefined") return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.code !== "Space" && event.key !== " ") return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (lockedRef.current) return;
      const activeEl = typeof document !== "undefined" ? document.activeElement : null;
      if (
        isEditableElement(event.target) ||
        isEditableElement(activeEl) ||
        isNativeSpaceControl(event.target) ||
        isNativeSpaceControl(activeEl)
      ) {
        return;
      }
      event.preventDefault();
      if (!spacePressedRef.current) {
        spacePressedRef.current = true;
        setIsSpacePressed(true);
      }
    };
    const releaseSpace = () => {
      if (spacePressedRef.current) {
        spacePressedRef.current = false;
        setIsSpacePressed(false);
      }
    };
    const onKeyUp = (event: KeyboardEvent) => {
      if (event.code !== "Space" && event.key !== " ") return;
      releaseSpace();
    };
    const onVisibilityChange = () => {
      if (typeof document !== "undefined" && document.hidden) {
        releaseSpace();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", releaseSpace);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibilityChange);
    }
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", releaseSpace);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibilityChange);
      }
    };
  }, []);

  const handlePointerDown = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      if (lockedRef.current) return;
      if (event.button !== 0 && event.pointerType === "mouse") return;

      const spaceMode = spacePressedRef.current;
      if (requireSpaceToPan && !spaceMode) return;

      const targetEl = toElement(event.target);
      if (spaceMode) {
        if (
          isEditableElement(targetEl) ||
          (targetEl && targetEl.closest("[data-wb-lock-exempt='true']"))
        ) {
          return;
        }
        event.preventDefault();
      } else if (
        isEditableElement(targetEl) ||
        (targetEl &&
          targetEl.closest(
            "button, a, [role='button'], [role='tab'], [data-wb-interactive='true']",
          ))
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
    },
    [requireSpaceToPan],
  );

  const handlePointerMove = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (lockedRef.current) return;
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
      if (lockedRef.current) return;
      const targetEl = toElement(event.target);
      if (
        isEditableElement(targetEl) ||
        (targetEl && targetEl.closest("button, a, [data-wb-interactive='true']"))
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
      if (lockedRef.current) return;
      const delta = event.deltaY < 0 ? 0.1 : -0.1;
      zoomAt(viewportRef.current.zoom + delta, event.clientX, event.clientY);
    };
    container.addEventListener("wheel", onWheel, { passive: false });
    return () => container.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  const effectiveSpacePressed = !locked && isSpacePressed;
  const effectiveViewport: WhiteboardViewportState =
    locked && viewport.isPanning ? { ...viewport, isPanning: false } : viewport;

  const panCursor: "default" | "grab" | "grabbing" = locked
    ? "default"
    : effectiveViewport.isPanning
      ? "grabbing"
      : effectiveSpacePressed
        ? "grab"
        : "default";

  return {
    containerRef,
    canvasRef,
    viewport: effectiveViewport,
    locked,
    setLocked,
    toggleLocked,
    isSpacePressed: effectiveSpacePressed,
    panCursor,
    zoomIn,
    zoomOut,
    zoomAt,
    resetViewport,
    centerOnElement,
    containerStyle: {
      cursor: panCursor,
    },
    canvasStyle: {
      transform: `translate3d(${effectiveViewport.tx}px, ${effectiveViewport.ty}px, 0) scale(${effectiveViewport.zoom})`,
    },
    bindContainerProps: {
      onPointerDown: handlePointerDown,
      onPointerMove: handlePointerMove,
      onPointerUp: endPan,
      onPointerCancel: endPan,
      onDoubleClick: handleDoubleClick,
      "data-wb-locked": locked ? "true" : "false",
      "data-wb-space-pan": effectiveSpacePressed ? "true" : "false",
      "data-wb-panning": effectiveViewport.isPanning ? "true" : "false",
    },
  };
}
