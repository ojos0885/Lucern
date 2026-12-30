"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import { Code2, CornerDownLeft, Grid3X3, RotateCcw, Search, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/composer-keyboard";
import {
  buildMatrixLatex,
  loadRecentMathIds,
  MATH_CATEGORIES,
  MATH_ITEMS,
  MATH_ITEMS_BY_ID,
  recordRecentMathId,
  sanitizeMathliveLatex,
  toMathliveSnippet,
  type MathCategoryKey,
  type MathInsertMode,
  type MathSymbolItem,
} from "@/lib/math-input";
import {
  collectProtectedSubmitRects,
  computeSafeFloatingPosition,
  toRectLike,
} from "@/shared/ui/floating-collision";
import type { TooltipSide } from "@/shared/ui/tooltip-position";
import {
  MathVisualField,
  type MathVisualFieldHandle,
} from "./MathVisualField";

export interface MathFormulaEditTarget {
  latex: string;
  displayMode: boolean;
  start: number;
  end: number;
}

export interface MathSymbolPaletteProps {
  /** Called for 1-click symbol insertion (used in Unicode symbol mode or legacy fallback). */
  onInsert: (
    item: MathSymbolItem,
    options: { mode: MathInsertMode; forceBlock: boolean },
  ) => void;
  /** Called when the user commits a visually composed formula from the WYSIWYG canvas. */
  onInsertRawLatex?: (
    latex: string,
    options: {
      forceBlock: boolean;
      replaceRange?: { start: number; end: number } | null;
    },
  ) => void;
  /** Optional existing formula clicked from the preview strip to edit visually in place. */
  editTarget?: MathFormulaEditTarget | null;
  onClose: () => void;
  placement?: "above" | "below";
  align?: "left" | "right";
  /** Optional trigger element ref so the palette renders via portal and clamps inside the viewport. */
  anchorRef?: RefObject<HTMLElement | null>;
}

const PALETTE_MAX_WIDTH = 448;
const PALETTE_MAX_HEIGHT = 620;
const GRID_CARD_HEIGHT = 58;
const GRID_ROW_GAP = 8;
const GRID_PAD_Y = 8;
const GRID_ROW_STEP = GRID_CARD_HEIGHT + GRID_ROW_GAP; // 66px per full row
const GRID_MIN_VISIBLE_HEIGHT = GRID_PAD_Y + GRID_ROW_STEP; // 74px = exact 1 full row + top/bottom padding

export function computeSnappedGridMaxHeight(availHeight: number, maxRows = 4): number {
  const fullRows = Math.floor((availHeight - GRID_PAD_Y) / GRID_ROW_STEP);
  const clampedRows = Math.max(1, Math.min(maxRows, fullRows));
  return GRID_PAD_Y + clampedRows * GRID_ROW_STEP;
}

export default function MathSymbolPalette({
  onInsert,
  onInsertRawLatex,
  editTarget = null,
  onClose,
  placement = "above",
  align = "left",
  anchorRef,
}: MathSymbolPaletteProps) {
  const { t } = useTranslation();
  const [activeCategory, setActiveCategory] = useState<MathCategoryKey>("common");
  const [insertMode, setInsertMode] = useState<MathInsertMode>("latex");
  const [forceBlock, setForceBlock] = useState<boolean>(
    Boolean(editTarget?.displayMode),
  );
  const [draftLatex, setDraftLatex] = useState<string>(editTarget?.latex ?? "");
  const [showRawSource, setShowRawSource] = useState(false);
  const [query, setQuery] = useState("");
  const [recentIds, setRecentIds] = useState<string[]>(() => loadRecentMathIds());
  const [matrixRows, setMatrixRows] = useState(2);
  const [matrixCols, setMatrixCols] = useState(2);
  const [matrixBracket, setMatrixBracket] = useState<
    "pmatrix" | "bmatrix" | "vmatrix"
  >("pmatrix");

  const visualFieldRef = useRef<MathVisualFieldHandle | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const gridScrollRef = useRef<HTMLDivElement | null>(null);
  const [gridMaxHeight, setGridMaxHeight] = useState<number | undefined>(
    GRID_PAD_Y + 3 * GRID_ROW_STEP,
  );
  const [tightBodyScroll, setTightBodyScroll] = useState(false);
  const [portalStyle, setPortalStyle] = useState<{
    top?: number;
    bottom?: number;
    left: number;
    maxHeight: number;
    side: TooltipSide;
  } | null>(null);

  useLayoutEffect(() => {
    const anchor = anchorRef?.current;
    if (!anchor || typeof window === "undefined") {
      return;
    }
    const updatePosition = () => {
      const rect = toRectLike(anchor.getBoundingClientRect());
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const panelW = Math.min(PALETTE_MAX_WIDTH, vw - 24);
      const topMargin = 58;
      const bottomMargin = 12;
      const preferredSide: TooltipSide = placement === "below" ? "bottom" : "top";
      const mappedAlign = align === "right" ? "end" : "start";
      const avoidRects = collectProtectedSubmitRects(dialogRef.current);

      const placed = computeSafeFloatingPosition({
        anchor: rect,
        panel: {
          width: panelW,
          height: PALETTE_MAX_HEIGHT,
          minHeight: 240,
        },
        preferredSide,
        align: mappedAlign,
        viewport: { width: vw, height: vh },
        gap: 8,
        margin: 12,
        topMargin,
        bottomMargin,
        avoidRects,
      });

      const cappedMaxH = Math.min(PALETTE_MAX_HEIGHT, placed.maxHeight);
      const canAnchorAbove =
        placed.side === "top" && rect.top - 8 - topMargin >= 120;
      if (canAnchorAbove) {
        const bottom = Math.max(
          bottomMargin,
          Math.min(vh - topMargin - 72, Math.ceil(vh - rect.top + 8)),
        );
        const availAbove = Math.max(48, Math.floor(vh - bottom - topMargin));
        setPortalStyle({
          bottom,
          left: placed.left,
          maxHeight: Math.min(cappedMaxH, availAbove),
          side: placed.side,
        });
      } else {
        const top = Math.max(topMargin, placed.top);
        const availBelow = Math.max(48, Math.floor(vh - top - bottomMargin));
        setPortalStyle({
          top,
          left: placed.left,
          maxHeight: Math.min(cappedMaxH, availBelow),
          side: placed.side,
        });
      }
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [align, anchorRef, placement]);

  const isCompactHeight = portalStyle != null && portalStyle.maxHeight <= 360;

  // Snap the scrollable symbol grid height to exact integer rows (8 + 66*N px) when space permits,
  // and stay strictly within the clamped panel budget so header, grid, and footer are never clipped.
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    const body = bodyRef.current;
    const grid = gridScrollRef.current;
    if (!dialog || !body || !grid || typeof window === "undefined") {
      return;
    }
    const measureHeight = (el: Element): number =>
      (el as HTMLElement).offsetHeight || el.getBoundingClientRect().height;

    const recalcGridHeight = () => {
      const fallbackMaxH = Math.min(
        PALETTE_MAX_HEIGHT,
        Math.max(240, window.innerHeight - 96),
      );
      const maxPanelH = portalStyle?.maxHeight ?? fallbackMaxH;
      let chromeHeight = 2; // top + bottom 1px border
      for (const child of Array.from(dialog.children)) {
        if (child !== body) {
          chromeHeight += measureHeight(child);
        }
      }
      for (const child of Array.from(body.children)) {
        if (child !== grid) {
          chromeHeight += measureHeight(child);
        }
      }
      const rawAvailForGrid = maxPanelH - chromeHeight;
      const hasInlineCompactRecent =
        isCompactHeight && !query.trim() && recentIds.length > 0;
      const minRowVisibilityBudget =
        GRID_CARD_HEIGHT + GRID_PAD_Y + (hasInlineCompactRecent ? 38 : 0);
      if (rawAvailForGrid >= GRID_MIN_VISIBLE_HEIGHT && rawAvailForGrid >= minRowVisibilityBudget) {
        const nextHeight = computeSnappedGridMaxHeight(rawAvailForGrid, 4);
        setTightBodyScroll((prev) => (prev ? false : prev));
        setGridMaxHeight((prev) => (prev === nextHeight ? prev : nextHeight));
      } else if (rawAvailForGrid >= minRowVisibilityBudget) {
        const clampedHeight = Math.floor(rawAvailForGrid);
        setTightBodyScroll((prev) => (prev ? false : prev));
        setGridMaxHeight((prev) => (prev === clampedHeight ? prev : clampedHeight));
      } else {
        setTightBodyScroll((prev) => (prev ? prev : true));
        setGridMaxHeight((prev) => (prev === undefined ? prev : undefined));
      }
    };

    recalcGridHeight();
    window.addEventListener("resize", recalcGridHeight);
    if (typeof ResizeObserver === "undefined") {
      return () => window.removeEventListener("resize", recalcGridHeight);
    }
    const observer = new ResizeObserver(recalcGridHeight);
    for (const child of Array.from(dialog.children)) {
      if (child !== body) {
        observer.observe(child);
      }
    }
    for (const child of Array.from(body.children)) {
      if (child !== grid) {
        observer.observe(child);
      }
    }
    return () => {
      window.removeEventListener("resize", recalcGridHeight);
      observer.disconnect();
    };
  }, [
    portalStyle?.maxHeight,
    isCompactHeight,
    insertMode,
    showRawSource,
    recentIds.length,
    query,
    activeCategory,
  ]);

  const [prevEditTarget, setPrevEditTarget] = useState<MathFormulaEditTarget | null>(editTarget);
  if (editTarget !== prevEditTarget) {
    setPrevEditTarget(editTarget);
    if (editTarget) {
      setInsertMode("latex");
      setDraftLatex(editTarget.latex);
      setForceBlock(editTarget.displayMode);
    }
  }

  useEffect(() => {
    if (editTarget) {
      visualFieldRef.current?.setLatex(editTarget.latex);
      visualFieldRef.current?.focus();
    }
  }, [editTarget]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (isImeComposing(e)) return;
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [onClose]);

  const recentItems = useMemo(
    () =>
      recentIds
        .map((id) => MATH_ITEMS_BY_ID.get(id))
        .filter((item): item is MathSymbolItem => Boolean(item))
        .slice(0, 8),
    [recentIds],
  );

  const filteredItems = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    if (!trimmed) {
      return MATH_ITEMS.filter((item) => item.category === activeCategory);
    }
    return MATH_ITEMS.filter((item) => {
      const label = t(item.labelKey).toLowerCase();
      const cmd = item.command.toLowerCase().replace(/^\\+/, "");
      const aliases = item.aliases ?? [];
      return (
        cmd.includes(trimmed) ||
        item.id.toLowerCase().includes(trimmed) ||
        label.includes(trimmed) ||
        item.glyph.toLowerCase().includes(trimmed) ||
        aliases.some((alias) => alias.toLowerCase().includes(trimmed))
      );
    });
  }, [activeCategory, query, t]);

  const handleCommitFormula = () => {
    const raw = visualFieldRef.current?.getLatex() ?? draftLatex;
    const clean = sanitizeMathliveLatex(raw);
    if (!clean) return;
    if (onInsertRawLatex) {
      onInsertRawLatex(clean, {
        forceBlock,
        replaceRange: editTarget
          ? { start: editTarget.start, end: editTarget.end }
          : null,
      });
    } else {
      onInsert(
        {
          id: "custom_visual_formula",
          category: activeCategory,
          glyph: "Σ",
          labelKey: "Formula",
          latex: clean,
          command: clean,
        },
        { mode: "latex", forceBlock },
      );
    }
    setDraftLatex("");
    visualFieldRef.current?.clear();
    onClose();
  };

  const handlePick = (item: MathSymbolItem) => {
    setRecentIds(recordRecentMathId(item.id));
    if (insertMode === "unicode") {
      onInsert(item, { mode: "unicode", forceBlock: false });
      return;
    }
    // Visual WYSIWYG mode: insert interactive dotted-box template (#?) into <math-field>.
    if (item.blockPreferred) {
      setForceBlock(true);
    }
    const snippet = toMathliveSnippet(item);
    visualFieldRef.current?.insertSnippet(snippet);
  };

  const handleInsertCustomMatrix = () => {
    const item = buildMatrixLatex(matrixRows, matrixCols, matrixBracket);
    if (insertMode === "unicode") {
      setInsertMode("latex");
    }
    if (item.blockPreferred) {
      setForceBlock(true);
    }
    const snippet = toMathliveSnippet(item);
    visualFieldRef.current?.insertSnippet(snippet);
  };

  const canCommit = sanitizeMathliveLatex(draftLatex).length > 0;
  const usePortal = anchorRef != null && typeof document !== "undefined";

  const recentStrip =
    !query.trim() && recentItems.length > 0 ? (
      <div
        className={
          isCompactHeight
            ? "mb-2 flex items-center gap-2 border-b border-border/50 pb-1.5"
            : "flex shrink-0 items-center gap-2 border-b border-border/50 px-3 py-1.5"
        }
      >
        <span className="shrink-0 text-[10.5px] font-medium text-[var(--muted-foreground)]">
          {t("Recently used")}
        </span>
        <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto py-0.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          {recentItems.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => handlePick(item)}
              aria-label={t(item.labelKey)}
              className="inline-flex min-h-[26px] shrink-0 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 font-serif text-[12.5px] leading-tight text-[var(--foreground)] transition-colors hover:border-primary/50 hover:bg-primary/[0.06] hover:text-[var(--primary)]"
            >
              {insertMode === "unicode" && item.unicode
                ? item.unicode
                : item.glyph}
            </button>
          ))}
        </div>
      </div>
    ) : null;

  const dialogNode = (
    <div
      ref={dialogRef}
      role="dialog"
      aria-label={t("STEM formula and symbol palette")}
      data-math-symbol-palette="true"
      data-math-floating=""
      data-side={portalStyle?.side ?? (placement === "below" ? "bottom" : "top")}
      data-align={align === "right" ? "end" : "start"}
      onMouseDown={(e) => {
        const tag = (e.target as HTMLElement).tagName;
        // Allow native focus inside inputs, selects, and MathLive's <math-field>.
        if (
          tag !== "INPUT" &&
          tag !== "SELECT" &&
          tag !== "TEXTAREA" &&
          tag !== "MATH-FIELD" &&
          !(e.target as HTMLElement).closest("math-field")
        ) {
          e.preventDefault();
        }
      }}
      style={
        usePortal
          ? portalStyle
            ? {
                position: "fixed",
                top: portalStyle.top,
                bottom: portalStyle.bottom,
                left: portalStyle.left,
                maxHeight: portalStyle.maxHeight,
                zIndex: 120,
              }
            : {
                position: "fixed",
                bottom: 56,
                left: 12,
                maxHeight: PALETTE_MAX_HEIGHT,
                zIndex: 120,
              }
          : undefined
      }
      className={`flex w-[448px] max-w-[calc(100vw-24px)] flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--popover)] shadow-[var(--dt-shadow-md)] ${
        usePortal
          ? ""
          : `absolute z-popover max-h-[min(620px,calc(100vh-96px))] ${
              placement === "below" ? "top-full mt-2" : "bottom-full mb-2"
            } ${align === "right" ? "right-0" : "left-0"}`
      }`}
    >
      {/* Top header: title + visual/symbol mode switch + close */}
      <div
        data-math-palette-header="true"
        className={`flex shrink-0 items-center justify-between gap-2 border-b border-border/70 px-3 ${
          isCompactHeight ? "py-1.5" : "py-2"
        }`}
      >
        <div className="flex items-center gap-1.5">
          <span className="inline-flex h-5 w-5 items-center justify-center rounded-md bg-primary/[0.12] font-serif text-[13px] font-semibold text-[var(--primary)]">
            {"Σ"}
          </span>
          <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
            {editTarget
              ? t("Edit formula visually")
              : t("Formulas & STEM Symbols")}
          </span>
        </div>

        <div className="flex items-center gap-1">
          <div
            role="group"
            aria-label={t("Insertion format")}
            className="inline-flex rounded-lg bg-[var(--muted)] p-0.5 text-[11px]"
          >
            <button
              type="button"
              data-math-mode="latex"
              aria-pressed={insertMode === "latex"}
              onClick={() => setInsertMode("latex")}
              className={`rounded-md px-2 py-0.5 font-medium transition-colors ${
                insertMode === "latex"
                  ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              {t("Visual formula")}
            </button>
            <button
              type="button"
              data-math-mode="unicode"
              aria-pressed={insertMode === "unicode"}
              onClick={() => setInsertMode("unicode")}
              className={`rounded-md px-2 py-0.5 font-medium transition-colors ${
                insertMode === "unicode"
                  ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              {t("Symbol")}
            </button>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label={t("Close formula palette")}
            className="inline-flex h-6 w-6 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={14} />
          </button>
        </div>
      </div>

      {/* Middle body: flex-1 min-h-0 so header & footer stay pinned without ever clipping */}
      <div
        ref={bodyRef}
        data-math-palette-body="true"
        className={`flex min-h-0 flex-1 flex-col ${
          tightBodyScroll ? "overflow-y-auto overscroll-contain" : "overflow-hidden"
        }`}
      >
        {/* WYSIWYG Visual Formula Canvas (Desmos / Word / Feishu style with visible placeholder slots) */}
        {insertMode === "latex" && (
          <div
            data-math-visual-canvas="true"
            className={`shrink-0 border-b border-border/70 bg-transparent px-3 ${
              isCompactHeight ? "py-1" : "py-2"
            }`}
          >
            <MathVisualField
              ref={visualFieldRef}
              value={draftLatex}
              onChange={setDraftLatex}
              onCommit={handleCommitFormula}
              onEscape={onClose}
            />

            <div className={`${isCompactHeight ? "mt-1.5" : "mt-2"} flex flex-wrap items-center justify-between gap-1.5`}>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  data-math-block-toggle="true"
                  aria-pressed={forceBlock}
                  onClick={() => setForceBlock((prev) => !prev)}
                  className={`rounded-lg border px-2 py-1 font-mono text-[10.5px] transition-colors ${
                    forceBlock
                      ? "border-primary/50 bg-primary/10 text-[var(--primary)]"
                      : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  {forceBlock ? t("Block $$") : t("Inline $")}
                </button>

                <button
                  type="button"
                  data-math-source-toggle="true"
                  aria-pressed={showRawSource}
                  onClick={() => setShowRawSource((prev) => !prev)}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10.5px] transition-colors ${
                    showRawSource
                      ? "border-primary/50 bg-primary/10 text-[var(--primary)]"
                      : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <Code2 size={11} />
                  <span>{"LaTeX"}</span>
                </button>

                {draftLatex.trim().length > 0 && (
                  <button
                    type="button"
                    onClick={() => visualFieldRef.current?.clear()}
                    aria-label={t("Clear formula")}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-[10.5px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
                  >
                    <RotateCcw size={11} />
                    <span>{t("Clear")}</span>
                  </button>
                )}
              </div>

              <button
                type="button"
                data-math-commit-btn="true"
                disabled={!canCommit}
                onClick={handleCommitFormula}
                className="inline-flex items-center gap-1 rounded-lg bg-[var(--primary)] px-3 py-1 text-[11.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
              >
                <span>
                  {editTarget ? t("Update formula") : t("Insert formula")}
                </span>
                <CornerDownLeft size={12} />
              </button>
            </div>

            {showRawSource && (
              <div className="mt-1.5">
                <input
                  type="text"
                  data-math-raw-latex-input="true"
                  value={draftLatex}
                  onChange={(e) => {
                    setDraftLatex(e.target.value);
                    visualFieldRef.current?.setLatex(e.target.value);
                  }}
                  onKeyDown={(e) => {
                    if (isImeComposing(e)) return;
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleCommitFormula();
                    }
                  }}
                  placeholder={t("Synchronized LaTeX source…")}
                  aria-label={t("LaTeX source")}
                  className="w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 font-mono text-[11.5px] text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
                />
              </div>
            )}

            {!isCompactHeight && (
              <p
                title={t(
                  "Pick a structure below to fill each box · Arrow keys or Tab to move · Enter to insert",
                )}
                className="mt-1 truncate text-[10.5px] leading-snug text-[var(--muted-foreground)]"
              >
                {t("Pick a structure below to fill each box · Arrow keys or Tab to move · Enter to insert")}
              </p>
            )}
          </div>
        )}

        {/* Search bar */}
        <div
          className={`shrink-0 border-b border-border/60 px-3 ${
            isCompactHeight ? "py-1" : "py-1.5"
          }`}
        >
          <div className="flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 py-1">
            <Search size={13} className="shrink-0 text-[var(--muted-foreground)]" />
            <input
              ref={searchInputRef}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("Search symbol or LaTeX (e.g. frac, alpha, matrix)…")}
              aria-label={t("Search symbol or LaTeX")}
              className="w-full bg-transparent text-[12px] text-[var(--foreground)] outline-none placeholder:text-[var(--muted-foreground)]"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                aria-label={t("Clear search")}
                className="text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              >
                <X size={12} />
              </button>
            )}
          </div>
        </div>

        {/* Category tabs */}
        {!query.trim() && (
          <div
            role="tablist"
            aria-label={t("STEM categories")}
            className={`flex shrink-0 gap-1 overflow-x-auto border-b border-border/60 px-2.5 ${
              isCompactHeight ? "py-1" : "py-1.5"
            }`}
          >
            {MATH_CATEGORIES.map((cat) => {
              const selected = cat.key === activeCategory;
              return (
                <button
                  key={cat.key}
                  type="button"
                  role="tab"
                  data-math-category={cat.key}
                  aria-selected={selected}
                  onClick={() => setActiveCategory(cat.key)}
                  className={`inline-flex shrink-0 items-center gap-1 rounded-lg px-2 ${
                    isCompactHeight ? "py-0.5" : "py-1"
                  } text-[11.5px] font-medium transition-colors ${
                    selected
                      ? "bg-primary/[0.12] text-[var(--primary)]"
                      : "text-[var(--muted-foreground)] hover:bg-muted/60 hover:text-[var(--foreground)]"
                  }`}
                >
                  <span aria-hidden="true" className="font-serif text-[11px] opacity-85">
                    {cat.shortBadge}
                  </span>
                  <span>{t(cat.labelKey)}</span>
                </button>
              );
            })}
          </div>
        )}

        {/* Recently used quick bar — pinned above grid in spacious mode; tucked into scroll area in compact height */}
        {!isCompactHeight ? recentStrip : null}

        {/* Main grid of symbols & templates — flex-1 min-h-0 guarantees zero clipping of grid or footer */}
        <div
          ref={gridScrollRef}
          data-math-symbol-grid-scroll="true"
          style={
            !tightBodyScroll && gridMaxHeight !== undefined
              ? { maxHeight: gridMaxHeight }
              : undefined
          }
          className={
            tightBodyScroll
              ? "shrink-0 px-2.5 py-1.5"
              : `min-h-0 flex-1 overflow-y-auto overscroll-contain px-2.5 ${
                  isCompactHeight
                    ? "py-1"
                    : "py-2 scroll-py-2 snap-y snap-mandatory"
                }`
          }
        >
          {isCompactHeight ? recentStrip : null}
        {filteredItems.length === 0 ? (
          <div className="py-5 text-center text-[12px] text-[var(--muted-foreground)]">
            {t("No matching formula or symbol")}
          </div>
        ) : (
          <div className="grid grid-cols-3 gap-2">
            {filteredItems.map((item) => {
              const displayGlyph =
                insertMode === "unicode" && item.unicode
                  ? item.unicode
                  : item.glyph;
              const displayCommand =
                insertMode === "unicode" && item.unicode
                  ? item.unicode
                  : item.command;
              return (
                <button
                  key={item.id}
                  type="button"
                  data-math-item={item.id}
                  onClick={() => handlePick(item)}
                  aria-label={`${t(item.labelKey)} (${item.command})`}
                  className="group flex h-[58px] snap-start flex-col justify-between rounded-xl border border-border/80 bg-[var(--card)] px-2.5 py-2 text-left transition-colors hover:border-primary/45 hover:bg-primary/[0.05]"
                >
                  <div className="flex w-full items-baseline justify-between gap-1.5">
                    <span className="shrink-0 font-serif text-[14px] font-semibold leading-[1.2] text-[var(--primary)]">
                      {displayGlyph}
                    </span>
                    <code
                      title={displayCommand}
                      className="min-w-0 truncate font-mono text-[10px] leading-[1.2] text-[var(--muted-foreground)]"
                    >
                      {displayCommand}
                    </code>
                  </div>
                  <span
                    title={t(item.labelKey)}
                    className="w-full truncate text-[11px] leading-[1.3] text-foreground/85"
                  >
                    {t(item.labelKey)}
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {/* Custom m×n Matrix generator on Linear Algebra tab */}
        {!query.trim() && activeCategory === "linalg_prob" && (
          <div className="mt-2 snap-end rounded-xl border border-border/80 bg-[var(--card)] p-2.5">
            <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium text-[var(--foreground)]">
              <Grid3X3 size={13} className="text-[var(--primary)]" />
              <span>{t("Custom Matrix Builder")}</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5 text-[11.5px]">
              <select
                aria-label={t("Matrix rows")}
                value={matrixRows}
                onChange={(e) => setMatrixRows(Number(e.target.value))}
                className="rounded-md border border-[var(--border)] bg-[var(--card)] px-1.5 py-0.5 text-[11.5px] text-[var(--foreground)] outline-none"
              >
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {`${n} ${t("rows")}`}
                  </option>
                ))}
              </select>
              <span className="text-[var(--muted-foreground)]">{"×"}</span>
              <select
                aria-label={t("Matrix columns")}
                value={matrixCols}
                onChange={(e) => setMatrixCols(Number(e.target.value))}
                className="rounded-md border border-[var(--border)] bg-[var(--card)] px-1.5 py-0.5 text-[11.5px] text-[var(--foreground)] outline-none"
              >
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {`${n} ${t("cols")}`}
                  </option>
                ))}
              </select>
              <select
                aria-label={t("Matrix bracket style")}
                value={matrixBracket}
                onChange={(e) =>
                  setMatrixBracket(
                    e.target.value as "pmatrix" | "bmatrix" | "vmatrix",
                  )
                }
                className="rounded-md border border-[var(--border)] bg-[var(--card)] px-1.5 py-0.5 text-[11.5px] text-[var(--foreground)] outline-none"
              >
                <option value="pmatrix">{"( ) pmatrix"}</option>
                <option value="bmatrix">{"[ ] bmatrix"}</option>
                <option value="vmatrix">{"| | vmatrix"}</option>
              </select>
              <button
                type="button"
                data-math-custom-matrix-insert="true"
                onClick={handleInsertCustomMatrix}
                className="ml-auto rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[11px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                {t("Insert matrix")}
              </button>
            </div>
          </div>
        )}
        </div>
      </div>

      {/* Footer shortcut hint */}
      <div
        data-math-palette-footer="true"
        className={`flex shrink-0 items-center justify-between border-t border-border/60 bg-transparent px-3 ${
          isCompactHeight ? "py-1" : "py-1.5"
        } text-[10.5px] text-[var(--muted-foreground)]`}
      >
        <span>
          {insertMode === "unicode"
            ? t("Single-click inserts symbol directly into your text")
            : t("Type \\command in box for quick math")}
        </span>
        <span className="font-mono text-[10px]">
          {insertMode === "unicode" ? "Ctrl+M" : `Tab → ${t("next slot")}`}
        </span>
      </div>
    </div>
  );

  return usePortal ? createPortal(dialogNode, document.body) : dialogNode;
}
