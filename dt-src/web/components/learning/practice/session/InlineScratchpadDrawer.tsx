"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Eraser, GripHorizontal, PenLine, RotateCcw, Type, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { browserStorage } from "@/shared/storage";

export const SCRATCHPAD_STORAGE_PREFIX = "dt.practice.inlineScratchpad.v1:";
const MIN_DRAWER_HEIGHT = 140;
const MAX_DRAWER_HEIGHT = 440;
const DEFAULT_DRAWER_HEIGHT = 200;

export interface ScratchpadPoint {
  x: number;
  y: number;
}

export type ScratchpadStroke = ScratchpadPoint[];

export interface ScratchpadDraftPayload {
  text: string;
  strokes: ScratchpadStroke[];
  updatedAt: number;
}

export interface InlineScratchpadDrawerProps {
  cardId: string | number;
  open: boolean;
  onOpenChange?: (nextOpen: boolean) => void;
  debounceMs?: number;
  initialHeight?: number;
  onDraftChange?: (payload: ScratchpadDraftPayload) => void;
  className?: string;
}

function scratchpadKey(cardId: string | number): string {
  const normalized =
    cardId === null || cardId === undefined || cardId === ""
      ? "active"
      : String(cardId);
  return `${SCRATCHPAD_STORAGE_PREFIX}${normalized}`;
}

function roundCoord(value: number): number {
  return Math.round(Math.max(0, Math.min(1, value)) * 10000) / 10000;
}

function resolveCanvasInkColor(canvas: HTMLCanvasElement): string {
  if (typeof window !== "undefined") {
    const color = getComputedStyle(canvas).color;
    if (color && color !== "currentColor") return color;
  }
  return "CanvasText";
}

function readStoredDraft(cardId: string | number): ScratchpadDraftPayload {
  const key = scratchpadKey(cardId);
  const raw = browserStorage.readRaw("session", key);
  if (!raw) return { text: "", strokes: [], updatedAt: 0 };
  try {
    const parsed = JSON.parse(raw) as Partial<ScratchpadDraftPayload>;
    const text = typeof parsed.text === "string" ? parsed.text : "";
    const strokes = Array.isArray(parsed.strokes)
      ? parsed.strokes.filter(
          (stroke): stroke is ScratchpadStroke =>
            Array.isArray(stroke) &&
            stroke.every(
              (pt) =>
                pt &&
                typeof pt === "object" &&
                typeof (pt as ScratchpadPoint).x === "number" &&
                typeof (pt as ScratchpadPoint).y === "number",
            ),
        )
      : [];
    return {
      text,
      strokes,
      updatedAt: typeof parsed.updatedAt === "number" ? parsed.updatedAt : 0,
    };
  } catch {
    return { text: "", strokes: [], updatedAt: 0 };
  }
}

function clampHeight(height: number): number {
  return Math.max(MIN_DRAWER_HEIGHT, Math.min(MAX_DRAWER_HEIGHT, Math.round(height)));
}

function InlineScratchpadDrawerBody({
  cardId,
  onOpenChange,
  debounceMs = 250,
  initialHeight = DEFAULT_DRAWER_HEIGHT,
  onDraftChange,
  className = "",
}: Omit<InlineScratchpadDrawerProps, "open">) {
  const { t, i18n } = useTranslation();
  const isEn = (i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase().startsWith("en");
  const textareaId = useId();

  const [mode, setMode] = useState<"text" | "sketch">("text");
  const [height, setHeight] = useState<number>(() => clampHeight(initialHeight));
  const [canvasWidth, setCanvasWidth] = useState<number>(720);
  const [initialDraft] = useState<ScratchpadDraftPayload>(() => readStoredDraft(cardId));
  const [text, setText] = useState<string>(() => initialDraft.text);
  const [strokes, setStrokes] = useState<ScratchpadStroke[]>(() => initialDraft.strokes);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved">("idle");

  const workspaceRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const activeStrokeRef = useRef<ScratchpadStroke | null>(null);
  const dragStartRef = useRef<{ y: number; height: number } | null>(null);
  const dragCleanupRef = useRef<(() => void) | null>(null);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingDraftRef = useRef<{ text: string; strokes: ScratchpadStroke[] } | null>(null);
  const onDraftChangeRef = useRef(onDraftChange);

  useEffect(() => {
    onDraftChangeRef.current = onDraftChange;
  }, [onDraftChange]);

  const writeDraftToStorage = useCallback(
    (nextText: string, nextStrokes: ScratchpadStroke[]) => {
      const payload: ScratchpadDraftPayload = {
        text: nextText,
        strokes: nextStrokes,
        updatedAt: Date.now(),
      };
      if (!nextText && nextStrokes.length === 0) {
        browserStorage.removeRaw("session", scratchpadKey(cardId));
      } else {
        browserStorage.writeRaw("session", scratchpadKey(cardId), JSON.stringify(payload));
      }
      onDraftChangeRef.current?.(payload);
    },
    [cardId],
  );

  const flushPersist = useCallback(
    (nextText: string, nextStrokes: ScratchpadStroke[]) => {
      pendingDraftRef.current = null;
      writeDraftToStorage(nextText, nextStrokes);
      setSaveState("saved");
    },
    [writeDraftToStorage],
  );

  const schedulePersist = useCallback(
    (nextText: string, nextStrokes: ScratchpadStroke[]) => {
      setSaveState("saving");
      pendingDraftRef.current = { text: nextText, strokes: nextStrokes };
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      debounceTimerRef.current = setTimeout(() => {
        debounceTimerRef.current = null;
        flushPersist(nextText, nextStrokes);
      }, Math.max(0, debounceMs));
    },
    [debounceMs, flushPersist],
  );

  // Flush any pending debounced draft and clean up active resize drag listeners on unmount/card-switch
  useEffect(() => {
    return () => {
      dragCleanupRef.current?.();
      dragCleanupRef.current = null;
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = null;
      }
      if (pendingDraftRef.current) {
        const pending = pendingDraftRef.current;
        pendingDraftRef.current = null;
        writeDraftToStorage(pending.text, pending.strokes);
      }
    };
  }, [writeDraftToStorage]);

  // Keep canvas internal bitmap width matched to container width so horizontal resizes stay crisp
  useEffect(() => {
    if (mode !== "sketch") return;
    const host = workspaceRef.current;
    if (!host) return;
    const syncWidth = () => {
      const nextWidth = Math.max(240, Math.round(host.clientWidth || 720));
      setCanvasWidth((prev) => (Math.abs(prev - nextWidth) >= 2 ? nextWidth : prev));
    };
    syncWidth();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(syncWidth);
    observer.observe(host);
    return () => observer.disconnect();
  }, [mode]);

  // Redraw canvas strokes cleanly whenever sketch mode or dimensions change
  useEffect(() => {
    if (mode !== "sketch") return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext("2d");
    } catch {
      ctx = null;
    }
    if (!ctx) return;

    const width = canvas.width;
    const canvasHeight = canvas.height;
    ctx.clearRect(0, 0, width, canvasHeight);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.lineWidth = 2;
    const inkColor = resolveCanvasInkColor(canvas);
    ctx.strokeStyle = inkColor;
    ctx.fillStyle = inkColor;

    for (const stroke of strokes) {
      if (stroke.length === 0) continue;
      if (stroke.length === 1) {
        ctx.beginPath();
        ctx.arc(stroke[0].x * width, stroke[0].y * canvasHeight, 1.25, 0, Math.PI * 2);
        ctx.fill();
        continue;
      }
      ctx.beginPath();
      ctx.moveTo(stroke[0].x * width, stroke[0].y * canvasHeight);
      for (let i = 1; i < stroke.length; i += 1) {
        ctx.lineTo(stroke[i].x * width, stroke[i].y * canvasHeight);
      }
      ctx.stroke();
    }
  }, [mode, strokes, height, canvasWidth]);

  function handleTextChange(nextValue: string) {
    setText(nextValue);
    schedulePersist(nextValue, strokes);
  }

  function relativeCanvasPoint(e: React.PointerEvent<HTMLCanvasElement>): ScratchpadPoint {
    const rect = e.currentTarget.getBoundingClientRect();
    const w = Math.max(1, rect.width);
    const h = Math.max(1, rect.height);
    return {
      x: roundCoord((e.clientX - rect.left) / w),
      y: roundCoord((e.clientY - rect.top) / h),
    };
  }

  function handleCanvasPointerDown(e: React.PointerEvent<HTMLCanvasElement>) {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    const pt = relativeCanvasPoint(e);
    activeStrokeRef.current = [pt];
    const canvas = canvasRef.current;
    if (!canvas) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext("2d");
    } catch {
      ctx = null;
    }
    if (!ctx) return;
    ctx.fillStyle = resolveCanvasInkColor(canvas);
    ctx.beginPath();
    ctx.arc(pt.x * canvas.width, pt.y * canvas.height, 1.25, 0, Math.PI * 2);
    ctx.fill();
  }

  function handleCanvasPointerMove(e: React.PointerEvent<HTMLCanvasElement>) {
    if (!activeStrokeRef.current) return;
    const pt = relativeCanvasPoint(e);
    activeStrokeRef.current.push(pt);
    const canvas = canvasRef.current;
    if (!canvas) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext("2d");
    } catch {
      ctx = null;
    }
    if (!ctx) return;
    const pts = activeStrokeRef.current;
    if (pts.length >= 2) {
      const prev = pts[pts.length - 2];
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.lineWidth = 2;
      ctx.strokeStyle = resolveCanvasInkColor(canvas);
      ctx.beginPath();
      ctx.moveTo(prev.x * canvas.width, prev.y * canvas.height);
      ctx.lineTo(pt.x * canvas.width, pt.y * canvas.height);
      ctx.stroke();
    }
  }

  function handleCanvasPointerUp() {
    if (!activeStrokeRef.current) return;
    const finished = activeStrokeRef.current;
    activeStrokeRef.current = null;
    if (finished.length === 0) return;
    const nextStrokes = [...strokes, finished];
    setStrokes(nextStrokes);
    schedulePersist(text, nextStrokes);
  }

  function handleUndoStroke() {
    if (strokes.length === 0) return;
    const nextStrokes = strokes.slice(0, -1);
    setStrokes(nextStrokes);
    schedulePersist(text, nextStrokes);
  }

  function handleClear() {
    setText("");
    setStrokes([]);
    schedulePersist("", []);
  }

  function handleResizePointerDown(e: React.PointerEvent<HTMLButtonElement>) {
    e.preventDefault();
    dragCleanupRef.current?.();
    dragStartRef.current = { y: e.clientY, height };
    const onMove = (ev: PointerEvent) => {
      if (!dragStartRef.current) return;
      const delta = dragStartRef.current.y - ev.clientY;
      setHeight(clampHeight(dragStartRef.current.height + delta));
    };
    const cleanup = () => {
      dragStartRef.current = null;
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", cleanup);
      window.removeEventListener("pointercancel", cleanup);
      if (dragCleanupRef.current === cleanup) {
        dragCleanupRef.current = null;
      }
    };
    dragCleanupRef.current = cleanup;
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", cleanup);
    window.addEventListener("pointercancel", cleanup);
  }

  function handleResizeKeyDown(e: React.KeyboardEvent<HTMLButtonElement>) {
    if (e.key === "ArrowUp") {
      e.preventDefault();
      setHeight((prev) => clampHeight(prev + 24));
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setHeight((prev) => clampHeight(prev - 24));
    }
  }

  const titleLabel = t("boost7c.scratchpad.title", {
    defaultValue: isEn ? "Calculation scratchpad" : "演算草稿板",
  });
  const textTabLabel = t("boost7c.scratchpad.modeText", {
    defaultValue: isEn ? "Notes" : "键入演算",
  });
  const sketchTabLabel = t("boost7c.scratchpad.modeSketch", {
    defaultValue: isEn ? "Sketch" : "手绘草稿",
  });
  const savedLabel =
    saveState === "saving"
      ? t("boost7c.scratchpad.saving", {
          defaultValue: isEn ? "Syncing draft…" : "暂存中…",
        })
      : saveState === "saved"
        ? t("boost7c.scratchpad.saved", {
            defaultValue: isEn ? "Auto-saved" : "已自动暂存",
          })
        : t("boost7c.scratchpad.autoSaveHint", {
            defaultValue: isEn ? "Auto-saved locally" : "自动暂存，无需手动保存",
          });

  return (
    <section
      data-testid="inline-scratchpad-drawer"
      data-card-id={String(cardId)}
      data-mode={mode}
      aria-label={titleLabel}
      className={`overflow-hidden rounded-xl border border-border bg-card text-foreground ${className}`}
    >
      {/* Top drag-to-resize handle */}
      <div className="flex items-center justify-center border-b border-border bg-secondary/60 py-1">
        <button
          type="button"
          role="separator"
          data-testid="scratchpad-resize-handle"
          aria-orientation="horizontal"
          aria-label={t("boost7c.scratchpad.resizeAria", {
            defaultValue: isEn ? "Resize scratchpad height" : "拖拽调节草稿板高度",
          })}
          aria-valuemin={MIN_DRAWER_HEIGHT}
          aria-valuemax={MAX_DRAWER_HEIGHT}
          aria-valuenow={height}
          onPointerDown={handleResizePointerDown}
          onKeyDown={handleResizeKeyDown}
          className="inline-flex h-4 w-16 cursor-row-resize items-center justify-center rounded-full text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          <GripHorizontal size={14} aria-hidden="true" />
        </button>
      </div>

      {/* Compact scratchpad toolbar (no manual Save button!) */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-background px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
            <PenLine size={13} aria-hidden="true" className="text-primary" />
            <span>{titleLabel}</span>
          </span>
          <div
            role="group"
            aria-label={t("boost7c.scratchpad.modeGroupAria", {
              defaultValue: isEn ? "Scratchpad input mode" : "草稿板输入方式",
            })}
            className="inline-flex rounded-lg border border-border bg-secondary p-0.5"
          >
            <button
              type="button"
              data-testid="scratchpad-mode-text"
              aria-pressed={mode === "text"}
              onClick={() => setMode("text")}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium transition-colors duration-short motion-reduce:transition-none ${
                mode === "text"
                  ? "bg-card text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <Type size={12} aria-hidden="true" />
              <span>{textTabLabel}</span>
            </button>
            <button
              type="button"
              data-testid="scratchpad-mode-sketch"
              aria-pressed={mode === "sketch"}
              onClick={() => setMode("sketch")}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium transition-colors duration-short motion-reduce:transition-none ${
                mode === "sketch"
                  ? "bg-card text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <PenLine size={12} aria-hidden="true" />
              <span>{sketchTabLabel}</span>
            </button>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span
            role="status"
            data-testid="scratchpad-autosave-status"
            className="text-xs text-muted-foreground"
          >
            {savedLabel}
          </span>
          {mode === "sketch" && strokes.length > 0 ? (
            <button
              type="button"
              data-testid="scratchpad-undo-stroke-btn"
              onClick={handleUndoStroke}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <RotateCcw size={12} aria-hidden="true" />
              <span>
                {t("boost7c.scratchpad.undoStroke", {
                  defaultValue: isEn ? "Undo" : "撤回",
                })}
              </span>
            </button>
          ) : null}
          <button
            type="button"
            data-testid="scratchpad-clear-btn"
            onClick={handleClear}
            disabled={!text && strokes.length === 0}
            className="inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-45"
          >
            <Eraser size={12} aria-hidden="true" />
            <span>
              {t("boost7c.scratchpad.clearBtn", {
                defaultValue: isEn ? "Clear" : "清空",
              })}
            </span>
          </button>
          {onOpenChange ? (
            <button
              type="button"
              data-testid="scratchpad-close-btn"
              aria-label={t("boost7c.scratchpad.closeAria", {
                defaultValue: isEn ? "Close scratchpad" : "收起草稿板",
              })}
              onClick={() => onOpenChange(false)}
              className="inline-flex h-6 w-6 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <X size={13} aria-hidden="true" />
            </button>
          ) : null}
        </div>
      </div>

      {/* Body: warm grid-ruled workspace */}
      <div
        ref={workspaceRef}
        data-testid="scratchpad-workspace"
        style={{
          height: `${height}px`,
          backgroundImage:
            "linear-gradient(to right, color-mix(in oklab, var(--border) 45%, transparent) 1px, transparent 1px), linear-gradient(to bottom, color-mix(in oklab, var(--border) 45%, transparent) 1px, transparent 1px)",
          backgroundSize: "20px 20px",
        }}
        className="relative bg-background"
      >
        {mode === "text" ? (
          <div className="flex h-full flex-col">
            <label htmlFor={textareaId} className="sr-only">
              {titleLabel}
            </label>
            <textarea
              id={textareaId}
              data-testid="scratchpad-textarea"
              value={text}
              onChange={(e) => handleTextChange(e.target.value)}
              placeholder={t("boost7c.scratchpad.placeholder", {
                defaultValue: isEn
                  ? "Jot down intermediate equations, substitutions, or sanity checks…"
                  : "随手写下中间公式、代入验算或思路草稿（自动暂存）…",
              })}
              className="h-full w-full resize-none bg-transparent p-3 font-mono text-sm leading-relaxed text-foreground placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--ring)]"
            />
          </div>
        ) : (
          <canvas
            ref={canvasRef}
            data-testid="scratchpad-canvas"
            width={canvasWidth}
            height={Math.max(140, height)}
            aria-label={t("boost7c.scratchpad.canvasAria", {
              defaultValue: isEn ? "Freehand calculation sketchpad" : "手绘演算画布",
            })}
            onPointerDown={handleCanvasPointerDown}
            onPointerMove={handleCanvasPointerMove}
            onPointerUp={handleCanvasPointerUp}
            onPointerCancel={handleCanvasPointerUp}
            className="block h-full w-full cursor-crosshair touch-none text-foreground"
          />
        )}
      </div>
    </section>
  );
}

/**
 * Resizable inline calculation scratchpad drawer (Lucern v1.4.0 Boost #7C).
 *
 * Supports typed derivation notes and freehand sketch strokes with automatic
 * debounced persistence to `sessionStorage` and local callback — zero manual Save button.
 */
export function InlineScratchpadDrawer({
  open,
  cardId,
  ...rest
}: InlineScratchpadDrawerProps) {
  if (!open) return null;
  return <InlineScratchpadDrawerBody key={String(cardId)} cardId={cardId} {...rest} />;
}

export default InlineScratchpadDrawer;
