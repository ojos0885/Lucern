"use client";

import dynamic from "next/dynamic";
import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type RefObject,
} from "react";
import { useTranslation } from "react-i18next";
import {
  applyMathInsertion,
  applyMathSlashCompletion,
  applyRawLatexInsertion,
  extractMathExpressions,
  getClosedValidMathExpressions,
  jumpNextMathSlot,
  loadRecentMathIds,
  matchMathSlashQuery,
  recordRecentMathId,
  wrapSelectionWithDollar,
  type MathInsertMode,
  type MathSlashMatch,
  type MathSymbolItem,
} from "@/lib/math-input";
import Tooltip from "@/shared/ui/Tooltip";
import type { InlineMathEditorHandle } from "./InlineMathEditor";
import { MathSlashPopup } from "./MathSlashPopup";
import { isImeComposing } from "@/lib/composer-keyboard";
import type { MathFormulaEditTarget } from "./MathSymbolPalette";

const LazyMathSymbolPalette = dynamic(() => import("./MathSymbolPalette"), {
  ssr: false,
});

const LazyComposerMathPreview = dynamic(
  () => import("./ComposerMathPreview"),
  { ssr: false },
);

export interface MathTextareaBarProps {
  textareaRef: RefObject<HTMLTextAreaElement | null>;
  value: string;
  onChange: (nextValue: string) => void;
  disabled?: boolean;
  palettePlacement?: "above" | "below";
  paletteAlign?: "left" | "right";
  className?: string;
  /** Optional inline WYSIWYG editor handle when formulas render directly inside the answer box. */
  inlineEditorRef?: RefObject<InlineMathEditorHandle | null>;
  inlineMathActive?: boolean;
  rawSourceMode?: boolean;
  onToggleRawSourceMode?: () => void;
  editFormulaRequest?: { target: MathFormulaEditTarget; nonce: number } | null;
  togglePaletteNonce?: number;
  onCursorPosChange?: (pos: number) => void;
}

/**
 * Self-contained STEM formula & symbol enhancer for any controlled <textarea>.
 *
 * Provides all 3 layers:
 * 1. "Σ" button + Ctrl/Cmd+M shortcut opening the 6-category STEM symbol/template palette
 * 2. Inline `\command` LaTeX autocomplete + Tab slot jumping + `$` selection wrapping
 * 3. Live KaTeX preview & syntax diagnostic strip when the text contains `$` or `\(` / `\[`
 */
export function MathTextareaBar({
  textareaRef,
  value,
  onChange,
  disabled = false,
  palettePlacement = "above",
  paletteAlign = "left",
  className = "",
  inlineEditorRef,
  inlineMathActive = false,
  rawSourceMode = false,
  editFormulaRequest = null,
  togglePaletteNonce = 0,
  onCursorPosChange,
}: MathTextareaBarProps) {
  const { t } = useTranslation();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [editTarget, setEditTarget] = useState<MathFormulaEditTarget | null>(null);
  const [cursorPos, setCursorPos] = useState(value.length);
  const [slashMatch, setSlashMatch] = useState<MathSlashMatch | null>(null);
  const [activeSlashIndex, setActiveSlashIndex] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const slashPopupRef = useRef<HTMLDivElement>(null);
  const slashListId = useId();
  const dismissedSlash = useRef<{ value: string; cursor: number } | null>(null);
  const [prevEditNonce, setPrevEditNonce] = useState<number>(0);
  const [prevToggleNonce, setPrevToggleNonce] = useState<number>(togglePaletteNonce);

  if (editFormulaRequest && editFormulaRequest.nonce !== prevEditNonce) {
    setPrevEditNonce(editFormulaRequest.nonce);
    setEditTarget(editFormulaRequest.target);
    setPaletteOpen(true);
  }

  if (togglePaletteNonce !== prevToggleNonce) {
    setPrevToggleNonce(togglePaletteNonce);
    setEditTarget(null);
    setPaletteOpen((prev) => !prev);
  }

  const valueRef = useRef(value);
  useEffect(() => {
    valueRef.current = value;
  }, [value]);

  const onChangeRef = useRef(onChange);
  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);

  const getActiveSelection = useCallback(() => {
    const currentVal = valueRef.current;
    if (inlineMathActive && inlineEditorRef?.current) {
      return inlineEditorRef.current.getSelection();
    }
    const el = textareaRef.current;
    const start = el?.selectionStart ?? currentVal.length;
    const end = el?.selectionEnd ?? start;
    return { start, end };
  }, [inlineEditorRef, inlineMathActive, textareaRef]);

  const applyEdit = useCallback(
    (next: { value: string; selectionStart: number; selectionEnd: number }) => {
      valueRef.current = next.value;
      onCursorPosChange?.(next.selectionEnd);
      onChangeRef.current(next.value);
      setCursorPos(next.selectionEnd);
      setSlashMatch(null);
      dismissedSlash.current = null;
      if (
        !rawSourceMode &&
        inlineEditorRef &&
        getClosedValidMathExpressions(next.value).length > 0
      ) {
        requestAnimationFrame(() => {
          inlineEditorRef.current?.focusAt(next.selectionEnd);
        });
        return;
      }
      const el = textareaRef.current;
      if (el) {
        requestAnimationFrame(() => {
          el.focus();
          el.setSelectionRange(next.selectionStart, next.selectionEnd);
        });
      }
    },
    [inlineEditorRef, onCursorPosChange, rawSourceMode, textareaRef],
  );

  const handleInsertItem = useCallback(
    (
      item: MathSymbolItem,
      options: { mode: MathInsertMode; forceBlock: boolean },
    ) => {
      const currentVal = valueRef.current;
      const { start: selStart, end: selEnd } = getActiveSelection();
      const result = applyMathInsertion(
        currentVal,
        selStart,
        selEnd,
        item,
        options,
      );
      applyEdit(result);
    },
    [applyEdit, getActiveSelection],
  );

  const handleInsertRawLatex = useCallback(
    (
      latex: string,
      options: {
        forceBlock: boolean;
        replaceRange?: { start: number; end: number } | null;
      },
    ) => {
      const currentVal = valueRef.current;
      const { start: selStart, end: selEnd } = getActiveSelection();
      const result = applyRawLatexInsertion(
        currentVal,
        selStart,
        selEnd,
        latex,
        options,
      );
      setEditTarget(null);
      applyEdit(result);
    },
    [applyEdit, getActiveSelection],
  );

  const handleSelectSlashItem = useCallback(
    (item: MathSymbolItem) => {
      const el = textareaRef.current;
      const currentVal = valueRef.current;
      const pos = el?.selectionStart ?? currentVal.length;
      recordRecentMathId(item.id);
      const result = applyMathSlashCompletion(currentVal, pos, item);
      applyEdit(result);
    },
    [applyEdit, textareaRef],
  );

  useEffect(() => {
    const el = textareaRef.current;
    if (!el || disabled) return;

    const syncCursorAndSlash = () => {
      dismissedSlash.current = null;
      const text = el.value;
      const pos = el.selectionStart ?? text.length;
      setCursorPos(pos);
      const match = matchMathSlashQuery(text, pos, loadRecentMathIds());
      setSlashMatch(match);
      setActiveSlashIndex(0);
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;

      // Ctrl+M (all platforms) or Cmd+Shift+M (macOS) toggles the STEM formula palette,
      // avoiding macOS Cmd+M Minimize Window system shortcut conflict.
      if (
        ((event.ctrlKey && !event.metaKey && !event.shiftKey) ||
          (event.metaKey && event.shiftKey && !event.ctrlKey)) &&
        !event.altKey &&
        event.key.toLowerCase() === "m"
      ) {
        event.preventDefault();
        setPaletteOpen((prev) => !prev);
        return;
      }

      const dismissed = dismissedSlash.current;
      const currentMatch = dismissed?.value === el.value &&
        dismissed.cursor === el.selectionStart ? null : matchMathSlashQuery(
        el.value,
        el.selectionStart ?? el.value.length,
        loadRecentMathIds(),
      );

      if (currentMatch && currentMatch.matches.length > 0) {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          setActiveSlashIndex((idx) =>
            (idx +
              (event.key === "ArrowDown" ? 1 : -1) +
              currentMatch.matches.length) %
            currentMatch.matches.length,
          );
          return;
        }
        if (event.key === "Tab" || event.key === "Enter") {
          event.preventDefault();
          event.stopPropagation();
          const picked =
            currentMatch.matches[activeSlashIndex] ?? currentMatch.matches[0];
          if (picked) {
            recordRecentMathId(picked.id);
            const res = applyMathSlashCompletion(
              el.value,
              el.selectionStart ?? el.value.length,
              picked,
            );
            applyEdit(res);
          }
          return;
        }
        if (event.key === "Escape") {
          event.preventDefault();
          dismissedSlash.current = { value: el.value, cursor: el.selectionStart };
          setSlashMatch(null);
          return;
        }
      }

      // Wrap active selection in `$selection$` when pressing `$`.
      if (
        event.key === "$" &&
        (el.selectionEnd ?? 0) > (el.selectionStart ?? 0)
      ) {
        const wrapped = wrapSelectionWithDollar(
          el.value,
          el.selectionStart ?? 0,
          el.selectionEnd ?? 0,
        );
        if (wrapped) {
          event.preventDefault();
          applyEdit(wrapped);
          return;
        }
      }

      // Tab inside an active `$...$` formula jumps to the next `{}` slot or past `$`.
      if (event.key === "Tab" && !event.shiftKey) {
        const nextSlot = jumpNextMathSlot(
          el.value,
          el.selectionStart ?? 0,
          el.selectionEnd ?? 0,
        );
        if (nextSlot) {
          event.preventDefault();
          el.setSelectionRange(nextSlot.selectionStart, nextSlot.selectionEnd);
          setCursorPos(nextSlot.selectionEnd);
        }
      }
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (
        e.key === "ArrowLeft" ||
        e.key === "ArrowRight" ||
        e.key === "Home" ||
        e.key === "End"
      ) {
        syncCursorAndSlash();
      }
    };

    el.addEventListener("input", syncCursorAndSlash);
    el.addEventListener("click", syncCursorAndSlash);
    el.addEventListener("keyup", onKeyUp);
    el.addEventListener("keydown", onKeyDown);

    return () => {
      el.removeEventListener("input", syncCursorAndSlash);
      el.removeEventListener("click", syncCursorAndSlash);
      el.removeEventListener("keyup", onKeyUp);
      el.removeEventListener("keydown", onKeyDown);
    };
  }, [activeSlashIndex, applyEdit, disabled, textareaRef]);

  useEffect(() => {
    if (!paletteOpen && !slashMatch) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node | null;
      const path = event.composedPath?.() ?? [];
      if (
        path.some(
          (n) =>
            n instanceof HTMLElement &&
            n.getAttribute("data-math-symbol-palette") === "true",
        )
      ) {
        return;
      }
      if (containerRef.current && (path.includes(containerRef.current) || (target && containerRef.current.contains(target)))) return;
      if (textareaRef.current && target && textareaRef.current.contains(target)) return;
      setPaletteOpen(false);
      setEditTarget(null);
      setSlashMatch(null);
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [paletteOpen, slashMatch, textareaRef]);

  if (disabled) return null;

  const extracted = extractMathExpressions(value, cursorPos);
  // When formulas already render inline inside InlineMathEditor, only open the
  // detached strip on syntax warnings; otherwise show live KaTeX preview pills
  // for every math expression so formula-palette inserts never stay raw code.
  const showPreview = inlineMathActive
    ? extracted.some((expr) => Boolean(expr.errorHint))
    : extracted.length > 0;

  return (
    <div
      ref={containerRef}
      className={`relative ${className || "mt-1.5"}`}
    >
      {slashMatch && slashMatch.matches.length > 0 && (
        <MathSlashPopup
          listId={slashListId}
          popupRef={slashPopupRef}
          query={slashMatch.query}
          matches={slashMatch.matches}
          activeIndex={activeSlashIndex}
          onHoverIndex={setActiveSlashIndex}
          onSelect={handleSelectSlashItem}
          placement={palettePlacement}
        />
      )}

      <div className="flex items-center justify-between gap-2">
        <div className="relative flex flex-wrap items-center gap-1.5">
          <Tooltip label={t("Insert formula or symbol (Ctrl+M)")} suppressed={paletteOpen}>
            <button
              type="button"
              data-math-assist-trigger="true"
              aria-haspopup="dialog"
              aria-expanded={paletteOpen}
              aria-label={t("Insert formula or symbol")}
              onClick={() => {
                setEditTarget(null);
                setPaletteOpen((prev) => !prev);
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11.5px] font-medium transition-colors ${
                paletteOpen
                  ? "border-primary/45 bg-primary/10 text-[var(--primary)]"
                  : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:border-primary/35 hover:text-[var(--foreground)]"
              }`}
            >
              <span className="font-serif text-[13px] font-semibold text-[var(--primary)]">
                {"Σ"}
              </span>
              <span>{t("Formula & Symbols")}</span>
            </button>
          </Tooltip>

          {paletteOpen && (
            <LazyMathSymbolPalette
              placement={palettePlacement}
              align={paletteAlign}
              anchorRef={containerRef}
              editTarget={editTarget}
              onInsert={handleInsertItem}
              onInsertRawLatex={handleInsertRawLatex}
              onClose={() => {
                setPaletteOpen(false);
                setEditTarget(null);
                if (inlineMathActive && inlineEditorRef?.current) {
                  inlineEditorRef.current.focusAt();
                } else {
                  textareaRef.current?.focus();
                }
              }}
            />
          )}
        </div>

        <span className="hidden text-[11px] text-[var(--muted-foreground)] sm:inline">
          {inlineMathActive
            ? t("Click any rendered formula to edit visually", { defaultValue: "点击已渲染公式可重新编辑" })
            : t("Tip: type \\frac, \\alpha or wrap with $…$")}
        </span>
      </div>

      {showPreview && (
        <LazyComposerMathPreview
          compact
          value={value}
          cursorPos={cursorPos}
          onEditFormula={(target) => {
            setEditTarget(target);
            setPaletteOpen(true);
          }}
          onSelectRange={(start, end) => {
            const el = textareaRef.current;
            if (!el) return;
            el.focus();
            el.setSelectionRange(start, end);
            setCursorPos(end);
          }}
        />
      )}
    </div>
  );
}
