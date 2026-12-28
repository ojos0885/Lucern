"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Crosshair,
  Eye,
  EyeOff,
  GripVertical,
  Lock,
  Unlock,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  clampFloatingPosition,
  type FloatingPoint,
} from "../hooks/useWhiteboardViewport";
import "../whiteboard-paper-surface.css";

export type WhiteboardPaperSurface =
  | "warm-parchment"
  | "warm-grid"
  | "dark-study-grid";

export const WHITEBOARD_PAPER_SURFACES: readonly WhiteboardPaperSurface[] = [
  "warm-parchment",
  "warm-grid",
  "dark-study-grid",
] as const;

export const WHITEBOARD_CANVAS_I18N_CATALOG = {
  "whiteboard.canvas.controlsToolbarAria": {
    en: "Whiteboard canvas controls",
    zh: "白板画布控制栏",
  },
  "whiteboard.canvas.dragHandleAria": {
    en: "Drag canvas control bar",
    zh: "拖动控制胶囊位置",
  },
  "whiteboard.canvas.resetZoomAria": {
    en: "Reset canvas zoom to 100%",
    zh: "重置画布缩放至 100%",
  },
  "whiteboard.canvas.centerAria": {
    en: "Center canvas view",
    zh: "画布居中对齐",
  },
  "whiteboard.canvas.centerLabel": {
    en: "Center",
    zh: "居中",
  },
  "whiteboard.canvas.answerEyeHideAria": {
    en: "Hide all answer layers on this page for self-testing",
    zh: "一键遮隐整页答案层进入自测",
  },
  "whiteboard.canvas.answerEyeRevealAria": {
    en: "Reveal all answer layers on this page",
    zh: "一键掀开整页答案层",
  },
  "whiteboard.canvas.answerEyeHideLabel": {
    en: "Hide Answers",
    zh: "遮答案",
  },
  "whiteboard.canvas.answerEyeRevealLabel": {
    en: "Show Answers",
    zh: "掀答案",
  },
  "whiteboard.canvas.paperGroupAria": {
    en: "Paper surface texture",
    zh: "纸面底纹切换",
  },
  "whiteboard.canvas.paperParchment": {
    en: "Warm Parchment",
    zh: "暖羊皮纸",
  },
  "whiteboard.canvas.paperWarmGrid": {
    en: "Warm Grid",
    zh: "细方格本",
  },
  "whiteboard.canvas.paperDarkStudyGrid": {
    en: "Dark Study Grid",
    zh: "护眼深蓝灰网格",
  },
  "whiteboard.canvas.lockAria": {
    en: "Lock canvas against accidental drag and zoom",
    zh: "锁定画布防止误触拖拽与缩放",
  },
  "whiteboard.canvas.unlockAria": {
    en: "Unlock canvas panning and zooming",
    zh: "解除画布防误触锁定",
  },
  "whiteboard.canvas.lockedLabel": {
    en: "Locked",
    zh: "已锁定",
  },
  "whiteboard.canvas.unlockedLabel": {
    en: "Lock",
    zh: "锁定",
  },
  "whiteboard.canvas.derivationExpand": {
    en: "Show Derivation",
    zh: "展开推导",
  },
  "whiteboard.canvas.derivationCollapse": {
    en: "Hide Derivation",
    zh: "收起推导",
  },
  "whiteboard.canvas.pitfallDefaultTitle": {
    en: "Pitfall Note",
    zh: "避坑便签",
  },
} as const;

export type WhiteboardCanvasI18nKey = keyof typeof WHITEBOARD_CANVAS_I18N_CATALOG;

function useCanvasText() {
  const { t, i18n } = useTranslation();
  const isEn = String(i18n.language || "zh").toLowerCase().startsWith("en");
  return useCallback(
    (key: WhiteboardCanvasI18nKey): string => {
      const entry = WHITEBOARD_CANVAS_I18N_CATALOG[key];
      return String(t(key, { defaultValue: isEn ? entry.en : entry.zh }));
    },
    [isEn, t],
  );
}

const PAPER_I18N_KEY: Record<WhiteboardPaperSurface, WhiteboardCanvasI18nKey> = {
  "warm-parchment": "whiteboard.canvas.paperParchment",
  "warm-grid": "whiteboard.canvas.paperWarmGrid",
  "dark-study-grid": "whiteboard.canvas.paperDarkStudyGrid",
};

export interface WhiteboardCanvasControlsPillProps {
  /** Omit viewport tools for a static, scroll-only lecture. */
  zoom?: number;
  onResetZoom?: () => void;
  onCenter?: () => void;
  answersHidden: boolean;
  onToggleAnswersHidden: (nextHidden: boolean) => void;
  paperSurface: WhiteboardPaperSurface;
  onPaperSurfaceChange: (surface: WhiteboardPaperSurface) => void;
  locked?: boolean;
  onToggleLocked?: (nextLocked: boolean) => void;
  /** Optional draggable repositioning clamped cleanly inside the viewport. */
  draggable?: boolean;
  /** Default "fixed" pins to viewport bottom-right; "inline" sits in a dedicated row without overlapping sibling audio bars. */
  positioning?: "fixed" | "inline";
  viewportMargin?: number;
  className?: string;
}

export function WhiteboardCanvasControlsPill({
  zoom = 1,
  onResetZoom,
  onCenter,
  answersHidden,
  onToggleAnswersHidden,
  paperSurface,
  onPaperSurfaceChange,
  locked = false,
  onToggleLocked,
  draggable = false,
  positioning = "fixed",
  viewportMargin = 12,
  className = "",
}: WhiteboardCanvasControlsPillProps) {
  const tr = useCanvasText();
  const pillRef = useRef<HTMLDivElement | null>(null);
  const [floatingPos, setFloatingPos] = useState<FloatingPoint | null>(null);
  const dragOriginRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  } | null>(null);

  const zoomPercent = `${Math.round((Number.isFinite(zoom) ? zoom : 1) * 100)}%`;

  const hasFloatingPos = floatingPos !== null;

  // Re-clamp dragged pill position whenever the viewport resizes
  useEffect(() => {
    if (!draggable || !hasFloatingPos || typeof window === "undefined") return;
    const onResize = () => {
      const el = pillRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      setFloatingPos((prev) =>
        prev
          ? clampFloatingPosition(
              prev,
              {
                width: rect.width > 0 ? rect.width : 320,
                height: rect.height > 0 ? rect.height : 44,
              },
              { width: window.innerWidth, height: window.innerHeight },
              viewportMargin,
            )
          : prev,
      );
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [draggable, hasFloatingPos, viewportMargin]);

  const handleDragPointerDown = useCallback(
    (event: React.PointerEvent<HTMLButtonElement>) => {
      if (!draggable || typeof window === "undefined") return;
      if (event.pointerType === "mouse" && event.button !== 0) return;
      const el = pillRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      try {
        event.currentTarget.setPointerCapture(event.pointerId);
      } catch {
        /* ignore synthetic events */
      }
      dragOriginRef.current = {
        pointerId: event.pointerId,
        startX: event.clientX,
        startY: event.clientY,
        origX: rect.left,
        origY: rect.top,
      };
    },
    [draggable],
  );

  const handleDragPointerMove = useCallback(
    (event: React.PointerEvent<HTMLButtonElement>) => {
      const origin = dragOriginRef.current;
      if (!origin || origin.pointerId !== event.pointerId || typeof window === "undefined") {
        return;
      }
      const el = pillRef.current;
      const rect = el?.getBoundingClientRect();
      const next = clampFloatingPosition(
        {
          x: origin.origX + (event.clientX - origin.startX),
          y: origin.origY + (event.clientY - origin.startY),
        },
        {
          width: rect && rect.width > 0 ? rect.width : 320,
          height: rect && rect.height > 0 ? rect.height : 44,
        },
        { width: window.innerWidth, height: window.innerHeight },
        viewportMargin,
      );
      setFloatingPos(next);
    },
    [viewportMargin],
  );

  const handleDragPointerEnd = useCallback(
    (event: React.PointerEvent<HTMLButtonElement>) => {
      if (dragOriginRef.current?.pointerId === event.pointerId) {
        dragOriginRef.current = null;
      }
      try {
        if (event.currentTarget.hasPointerCapture(event.pointerId)) {
          event.currentTarget.releasePointerCapture(event.pointerId);
        }
      } catch {
        /* ignore */
      }
    },
    [],
  );

  const positionStyle = floatingPos
    ? {
        position: "fixed" as const,
        left: `${Math.round(floatingPos.x)}px`,
        top: `${Math.round(floatingPos.y)}px`,
        right: "auto",
        bottom: "auto",
      }
    : undefined;

  const handlePaperKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLButtonElement>, idx: number) => {
      let nextIdx: number | null = null;
      if (event.key === "ArrowRight" || event.key === "ArrowDown") {
        nextIdx = (idx + 1) % WHITEBOARD_PAPER_SURFACES.length;
      } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
        nextIdx =
          (idx - 1 + WHITEBOARD_PAPER_SURFACES.length) %
          WHITEBOARD_PAPER_SURFACES.length;
      }
      if (nextIdx === null) return;
      event.preventDefault();
      const nextSurface = WHITEBOARD_PAPER_SURFACES[nextIdx];
      onPaperSurfaceChange(nextSurface);
      const nextBtn = pillRef.current?.querySelector<HTMLButtonElement>(
        `[data-testid="wb-pill-paper-${nextSurface}"]`,
      );
      nextBtn?.focus();
    },
    [onPaperSurfaceChange],
  );

  return (
    <div
      ref={pillRef}
      role="toolbar"
      data-testid="wb-canvas-controls-pill"
      data-positioning={positioning}
      data-wb-interactive="true"
      data-wb-lock-exempt="true"
      data-paper-surface={paperSurface}
      data-answers-hidden={answersHidden ? "true" : "false"}
      data-canvas-locked={locked ? "true" : "false"}
      aria-label={tr("whiteboard.canvas.controlsToolbarAria")}
      style={positionStyle}
      className={`wb-canvas-controls-pill ${
        floatingPos
          ? "z-30"
          : positioning === "inline"
            ? "relative z-10"
            : "fixed right-4 bottom-4 z-30"
      } ${className}`.trim()}
    >
      {draggable ? (
        <button
          type="button"
          data-testid="wb-pill-drag-handle"
          aria-label={tr("whiteboard.canvas.dragHandleAria")}
          onPointerDown={handleDragPointerDown}
          onPointerMove={handleDragPointerMove}
          onPointerUp={handleDragPointerEnd}
          onPointerCancel={handleDragPointerEnd}
          className="wb-canvas-pill-btn cursor-grab px-1"
        >
          <GripVertical className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      ) : null}

      {onResetZoom && onCenter ? (
        <>
          <button
            type="button"
            data-testid="wb-pill-zoom-reset"
            aria-label={tr("whiteboard.canvas.resetZoomAria")}
            onClick={onResetZoom}
            className="wb-canvas-pill-btn font-mono tabular-nums"
          >
            {zoomPercent}
          </button>

          <button
            type="button"
            data-testid="wb-pill-center"
            aria-label={tr("whiteboard.canvas.centerAria")}
            onClick={onCenter}
            className="wb-canvas-pill-btn"
          >
            <Crosshair className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{tr("whiteboard.canvas.centerLabel")}</span>
          </button>

          <span className="wb-canvas-controls-sep" aria-hidden="true" />
        </>
      ) : null}

      <button
        type="button"
        data-testid="wb-pill-answer-eye"
        aria-pressed={answersHidden}
        aria-label={
          answersHidden
            ? tr("whiteboard.canvas.answerEyeRevealAria")
            : tr("whiteboard.canvas.answerEyeHideAria")
        }
        onClick={() => onToggleAnswersHidden(!answersHidden)}
        className="wb-canvas-pill-btn"
      >
        {answersHidden ? (
          <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <Eye className="h-3.5 w-3.5" aria-hidden="true" />
        )}
        <span>
          {answersHidden
            ? tr("whiteboard.canvas.answerEyeRevealLabel")
            : tr("whiteboard.canvas.answerEyeHideLabel")}
        </span>
      </button>

      <span className="wb-canvas-controls-sep" aria-hidden="true" />

      <div
        role="radiogroup"
        data-testid="wb-pill-paper-group"
        aria-label={tr("whiteboard.canvas.paperGroupAria")}
        className="inline-flex items-center gap-1"
      >
        {WHITEBOARD_PAPER_SURFACES.map((surface, idx) => {
          const active = paperSurface === surface;
          const label = tr(PAPER_I18N_KEY[surface]);
          return (
            <button
              key={surface}
              type="button"
              role="radio"
              tabIndex={active ? 0 : -1}
              aria-checked={active}
              aria-label={label}
              data-testid={`wb-pill-paper-${surface}`}
              onClick={() => onPaperSurfaceChange(surface)}
              onKeyDown={(ev) => handlePaperKeyDown(ev, idx)}
              className="wb-canvas-pill-btn"
            >
              <span
                className="wb-paper-swatch-dot"
                data-swatch={surface}
                aria-hidden="true"
              />
            </button>
          );
        })}
      </div>

      {onToggleLocked ? (
        <>
          <span className="wb-canvas-controls-sep" aria-hidden="true" />

          <button
            type="button"
            data-testid="wb-pill-lock"
            aria-pressed={locked}
            aria-label={
              locked
                ? tr("whiteboard.canvas.unlockAria")
                : tr("whiteboard.canvas.lockAria")
            }
            onClick={() => onToggleLocked(!locked)}
            className="wb-canvas-pill-btn"
          >
            {locked ? (
              <Lock className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <Unlock className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>
              {locked
                ? tr("whiteboard.canvas.lockedLabel")
                : tr("whiteboard.canvas.unlockedLabel")}
            </span>
          </button>
        </>
      ) : null}
    </div>
  );
}

export interface CollapsibleDerivationDividerProps {
  /** Custom button label when collapsed; defaults to localized derivation label. */
  label?: string;
  /** Controlled open state. */
  open?: boolean;
  /** Initial uncontrolled open state (default false). */
  defaultOpen?: boolean;
  /** Syncs with whole-page Answer Layer eye toggle; flipping to true veils/collapses locally. */
  globalAnswersHidden?: boolean;
  onOpenChange?: (open: boolean) => void;
  children: ReactNode;
  className?: string;
}

/**
 * Natural card-internal 1px dashed divider with a corner eye toggle to reveal/hide
 * step-by-step derivation content without adding heavy card chrome.
 */
export function CollapsibleDerivationDivider({
  label,
  open: controlledOpen,
  defaultOpen = false,
  globalAnswersHidden = false,
  onOpenChange,
  children,
  className = "",
}: CollapsibleDerivationDividerProps) {
  const tr = useCanvasText();
  const bodyId = useId();
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const [localPeekDuringGlobalHide, setLocalPeekDuringGlobalHide] = useState(false);

  const [prevGlobalHidden, setPrevGlobalHidden] = useState(globalAnswersHidden);
  if (prevGlobalHidden !== globalAnswersHidden) {
    setPrevGlobalHidden(globalAnswersHidden);
    if (localPeekDuringGlobalHide) {
      setLocalPeekDuringGlobalHide(false);
    }
  }

  const baseOpen = controlledOpen !== undefined ? controlledOpen : internalOpen;
  const effectiveOpen = globalAnswersHidden
    ? localPeekDuringGlobalHide
    : baseOpen;

  const handleToggle = () => {
    if (globalAnswersHidden) {
      const next = !localPeekDuringGlobalHide;
      setLocalPeekDuringGlobalHide(next);
      onOpenChange?.(next);
      return;
    }
    const next = !baseOpen;
    if (controlledOpen === undefined) {
      setInternalOpen(next);
    }
    onOpenChange?.(next);
  };

  const buttonText =
    label ||
    (effectiveOpen
      ? tr("whiteboard.canvas.derivationCollapse")
      : tr("whiteboard.canvas.derivationExpand"));

  return (
    <div
      data-testid="wb-derivation-divider"
      data-open={effectiveOpen ? "true" : "false"}
      className={`wb-derivation-section ${className}`.trim()}
    >
      <div className="wb-derivation-divider-bar">
        <hr className="wb-derivation-dashed-rule" aria-hidden="true" />
        <button
          type="button"
          data-testid="wb-derivation-eye-toggle"
          data-wb-interactive="true"
          aria-expanded={effectiveOpen}
          aria-controls={bodyId}
          onClick={handleToggle}
          className="wb-derivation-eye-btn"
        >
          {effectiveOpen ? (
            <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <Eye className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          <span>{buttonText}</span>
        </button>
      </div>
      {effectiveOpen ? (
        <div
          id={bodyId}
          data-testid="wb-derivation-body"
          data-local-reveal={localPeekDuringGlobalHide ? "true" : "false"}
          className="wb-derivation-body"
        >
          {children}
        </div>
      ) : null}
    </div>
  );
}

export interface WashiPitfallStickyProps {
  title?: string;
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  children: ReactNode;
  className?: string;
}

/**
 * Collapsible Warm Paper pitfall sticky note decorated with a muted washi-tape strip.
 */
export function WashiPitfallSticky({
  title,
  open: controlledOpen,
  defaultOpen = true,
  onOpenChange,
  children,
  className = "",
}: WashiPitfallStickyProps) {
  const tr = useCanvasText();
  const bodyId = useId();
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const isOpen = controlledOpen !== undefined ? controlledOpen : internalOpen;

  const handleToggle = () => {
    const next = !isOpen;
    if (controlledOpen === undefined) {
      setInternalOpen(next);
    }
    onOpenChange?.(next);
  };

  const resolvedTitle = title || tr("whiteboard.canvas.pitfallDefaultTitle");

  return (
    <aside
      data-testid="wb-washi-pitfall-sticky"
      data-open={isOpen ? "true" : "false"}
      className={`wb-washi-sticky ${className}`.trim()}
    >
      <div className="wb-washi-tape-strip" aria-hidden="true" />
      <button
        type="button"
        data-testid="wb-washi-pitfall-toggle"
        data-wb-interactive="true"
        aria-expanded={isOpen}
        aria-controls={bodyId}
        onClick={handleToggle}
        className="wb-washi-sticky-trigger"
      >
        <span className="inline-flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{resolvedTitle}</span>
        </span>
        {isOpen ? (
          <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />
        ) : (
          <ChevronRight className="h-4 w-4 shrink-0" aria-hidden="true" />
        )}
      </button>
      {isOpen ? (
        <div
          id={bodyId}
          data-testid="wb-washi-pitfall-body"
          className="wb-washi-sticky-body"
        >
          {children}
        </div>
      ) : null}
    </aside>
  );
}

export default WhiteboardCanvasControlsPill;
