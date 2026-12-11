"use client";

import {
  forwardRef,
  useCallback,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
} from "react";
import { katex, createKatexOptions, normalizeExtendedLatex } from "@/lib/katex-config";
import "katex/dist/katex.min.css";
import { hasEquationTag } from "@/lib/rehype-tagged-math";
import {
  decoratePreviewLatex,
  extractMathExpressions,
  getClosedValidMathExpressions,
  type ExtractedMathExpression,
} from "@/lib/math-input";
import type { MathFormulaEditTarget } from "./MathSymbolPalette";

export { getClosedValidMathExpressions };

const ZWSP = "\u200B";

export interface InlineMathEditorHandle {
  focusAt: (logicalOffset?: number) => void;
  getSelection: () => { start: number; end: number };
}

export interface InlineMathEditorProps {
  value: string;
  autoFocusOffset?: number;
  placeholder?: string;
  minHeight?: number;
  indent?: number;
  ariaLabel?: string;
  className?: string;
  onChange: (nextValue: string, nextCursorPos: number) => void;
  onCursorChange?: (nextCursorPos: number) => void;
  /**
   * Return `true` when the parent handled the key event (e.g. Enter-to-send,
   * slash/mention menu navigation, Ctrl+M palette toggle).
   */
  onKeyDownIntercept?: (
    event: React.KeyboardEvent<HTMLDivElement>,
    selection: { start: number; end: number },
  ) => boolean;
  onPaste?: (event: React.ClipboardEvent) => void;
  onEditFormula?: (target: MathFormulaEditTarget) => void;
  onScrollTopChange?: (scrolled: boolean) => void;
  onBlur?: () => void;
}

function renderChipKatexHtml(expr: ExtractedMathExpression): string {
  const decorated = decoratePreviewLatex(expr.tex).trim();
  const numbered = hasEquationTag(expr.tex.trim());
  try {
    return katex.renderToString(normalizeExtendedLatex(decorated), createKatexOptions({
      displayMode: expr.displayMode || numbered,
      throwOnError: false,
      strict: "ignore",
      output: "html",
    }));
  } catch {
    return "";
  }
}

function serializeNode(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) {
    return (node.nodeValue ?? "").replace(/\u200B/g, "");
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return "";
  const el = node as HTMLElement;
  if (el.dataset.mathChip === "true") {
    return el.dataset.raw ?? "";
  }
  if (el.tagName === "BR") {
    return "\n";
  }
  let acc = "";
  for (let i = 0; i < el.childNodes.length; i += 1) {
    const child = el.childNodes[i];
    if (
      i > 0 &&
      child.nodeType === Node.ELEMENT_NODE &&
      ((child as HTMLElement).tagName === "DIV" ||
        (child as HTMLElement).tagName === "P")
    ) {
      acc += "\n";
    }
    acc += serializeNode(child);
  }
  return acc;
}

function serializeEditorRoot(root: HTMLElement): string {
  let out = "";
  for (let i = 0; i < root.childNodes.length; i += 1) {
    const child = root.childNodes[i];
    if (
      i > 0 &&
      child.nodeType === Node.ELEMENT_NODE &&
      ((child as HTMLElement).tagName === "DIV" ||
        (child as HTMLElement).tagName === "P")
    ) {
      out += "\n";
    }
    out += serializeNode(child);
  }
  return out;
}

function countRenderedChips(root: HTMLElement): string {
  const sigs: string[] = [];
  const chips = root.querySelectorAll<HTMLElement>('[data-math-chip="true"]');
  chips.forEach((chip) => {
    sigs.push(chip.dataset.raw ?? "");
  });
  return sigs.join("\u0001");
}

function resolveLogicalOffset(
  root: HTMLElement,
  targetNode: Node | null,
  targetOffset: number,
): number {
  if (!targetNode || !root.contains(targetNode)) {
    return serializeEditorRoot(root).length;
  }

  let acc = 0;
  let found = false;

  const walk = (node: Node) => {
    if (found) return;
    if (node === targetNode) {
      if (node.nodeType === Node.TEXT_NODE) {
        const slice = (node.nodeValue ?? "").slice(0, targetOffset);
        acc += slice.replace(/\u200B/g, "").length;
      } else {
        for (let i = 0; i < Math.min(targetOffset, node.childNodes.length); i += 1) {
          acc += serializeNode(node.childNodes[i]).length;
        }
      }
      found = true;
      return;
    }

    if (node.nodeType === Node.TEXT_NODE) {
      acc += (node.nodeValue ?? "").replace(/\u200B/g, "").length;
      return;
    }

    if (node.nodeType === Node.ELEMENT_NODE) {
      const el = node as HTMLElement;
      if (el.dataset.mathChip === "true") {
        if (el.contains(targetNode)) {
          acc += (el.dataset.raw ?? "").length;
          found = true;
          return;
        }
        acc += (el.dataset.raw ?? "").length;
        return;
      }
      if (el.tagName === "BR") {
        acc += 1;
        return;
      }
    }

    for (let i = 0; i < node.childNodes.length; i += 1) {
      walk(node.childNodes[i]);
      if (found) return;
    }
  };

  walk(root);
  return acc;
}

function readLogicalSelection(root: HTMLElement): { start: number; end: number } {
  if (typeof window === "undefined") return { start: 0, end: 0 };
  const sel = window.getSelection();
  if (!sel || sel.rangeCount === 0) {
    const len = serializeEditorRoot(root).length;
    return { start: len, end: len };
  }
  const a = resolveLogicalOffset(root, sel.anchorNode, sel.anchorOffset);
  const b = resolveLogicalOffset(root, sel.focusNode, sel.focusOffset);
  return a <= b ? { start: a, end: b } : { start: b, end: a };
}

function placeLogicalCaret(root: HTMLElement, targetLogicalOffset: number): void {
  if (typeof window === "undefined") return;
  const sel = window.getSelection();
  if (!sel) return;

  const clamped = Math.max(0, targetLogicalOffset);
  let consumed = 0;

  const textSpans = Array.from(
    root.querySelectorAll<HTMLElement>('[data-text-seg="true"]'),
  );
  if (textSpans.length === 0) {
    root.focus();
    return;
  }

  for (let i = 0; i < root.childNodes.length; i += 1) {
    const node = root.childNodes[i] as HTMLElement;
    if (node.nodeType !== Node.ELEMENT_NODE) continue;

    if (node.dataset.mathChip === "true") {
      consumed += (node.dataset.raw ?? "").length;
      continue;
    }

    if (node.dataset.textSeg === "true") {
      let textNode = node.firstChild;
      if (!textNode || textNode.nodeType !== Node.TEXT_NODE) {
        textNode = document.createTextNode(ZWSP);
        node.textContent = "";
        node.appendChild(textNode);
      }
      const rawVal = textNode.nodeValue ?? "";
      const cleanLen = rawVal.replace(/\u200B/g, "").length;
      const isLastTextSeg = node === textSpans[textSpans.length - 1];

      if (clamped <= consumed + cleanLen || isLastTextSeg) {
        const relTarget = Math.max(0, Math.min(cleanLen, clamped - consumed));
        let domIdx = 0;
        let seenReal = 0;
        while (domIdx < rawVal.length) {
          if (rawVal[domIdx] === ZWSP) {
            domIdx += 1;
            continue;
          }
          if (seenReal === relTarget) break;
          seenReal += 1;
          domIdx += 1;
        }
        const range = document.createRange();
        range.setStart(textNode, Math.min(rawVal.length, domIdx));
        range.collapse(true);
        sel.removeAllRanges();
        sel.addRange(range);
        return;
      }

      consumed += cleanLen;
    }
  }
}

function buildEditorDom(
  root: HTMLElement,
  text: string,
  closedExprs: ExtractedMathExpression[],
): void {
  const frag = document.createDocumentFragment();
  let cursor = 0;

  const appendTextSegment = (segText: string) => {
    const span = document.createElement("span");
    span.dataset.textSeg = "true";
    // Keep a zero-width anchor when empty so the browser caret lands cleanly
    // before the first chip, between adjacent chips, and after the last chip.
    span.appendChild(document.createTextNode(segText.length > 0 ? segText : ZWSP));
    frag.appendChild(span);
  };

  for (const expr of closedExprs) {
    appendTextSegment(text.slice(cursor, expr.start));

    const chip = document.createElement("span");
    chip.contentEditable = "false";
    chip.dataset.mathChip = "true";
    chip.dataset.raw = expr.raw;
    chip.dataset.tex = expr.tex;
    chip.dataset.start = String(expr.start);
    chip.dataset.end = String(expr.end);
    chip.dataset.display = expr.displayMode ? "1" : "0";
    chip.setAttribute("role", "button");
    chip.setAttribute("aria-label", expr.tex);

    chip.className = expr.displayMode
      ? "my-1 flex w-full cursor-pointer items-center justify-center rounded-xl border border-border/65 bg-transparent px-3 py-2 text-[16px] text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-primary/[0.04] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring [&_.katex]:text-[1.25em]"
      : "mx-[2px] inline-flex cursor-pointer items-center rounded-md border border-border/65 bg-transparent px-2 py-[2px] align-baseline text-[16px] leading-normal text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-primary/[0.04] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring [&_.katex]:text-[1.3em]";

    const html = renderChipKatexHtml(expr);
    if (html) {
      chip.innerHTML = html;
    } else {
      chip.textContent = expr.tex;
    }

    frag.appendChild(chip);
    cursor = expr.end;
  }

  appendTextSegment(text.slice(cursor));
  root.replaceChildren(frag);
}

/**
 * True inline WYSIWYG formula + natural-text composer surface.
 *
 * Formulas render inline right where they appear in the sentence (`e² 是什么`)
 * instead of forcing the learner to stare at raw `$e^2$` code + a detached box.
 */
export const InlineMathEditor = forwardRef<
  InlineMathEditorHandle,
  InlineMathEditorProps
>(function InlineMathEditor(
  {
    value,
    autoFocusOffset,
    placeholder,
    minHeight = 28,
    indent = 0,
    ariaLabel,
    className,
    onChange,
    onCursorChange,
    onKeyDownIntercept,
    onPaste,
    onEditFormula,
    onScrollTopChange,
    onBlur,
  },
  ref,
) {
  const rootRef = useRef<HTMLDivElement>(null);
  const composingRef = useRef(false);
  const lastDomValueRef = useRef<string | null>(null);
  const pendingCaretRef = useRef<number | null>(null);
  const didInitialAutoFocusRef = useRef(false);

  useImperativeHandle(
    ref,
    () => ({
      focusAt: (logicalOffset?: number) => {
        const root = rootRef.current;
        if (!root) return;
        const target = logicalOffset ?? value.length;
        pendingCaretRef.current = target;
        root.focus();
        placeLogicalCaret(root, target);
      },
      getSelection: () => {
        const root = rootRef.current;
        if (!root) return { start: value.length, end: value.length };
        return readLogicalSelection(root);
      },
    }),
    [value.length],
  );

  // Synchronize controlled `value` -> DOM whenever external edits occur or a
  // newly closed `$...$` expression needs to crystallize into a KaTeX chip.
  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root || composingRef.current) return;

    const closedExprs = getClosedValidMathExpressions(value);
    const expectedChipSig = closedExprs.map((e) => e.raw).join("\u0001");
    const currentChipSig = countRenderedChips(root);

    if (lastDomValueRef.current === value && currentChipSig === expectedChipSig) {
      if (pendingCaretRef.current !== null) {
        const target = pendingCaretRef.current;
        pendingCaretRef.current = null;
        placeLogicalCaret(root, target);
      }
      return;
    }

    const shouldInitialFocus =
      !didInitialAutoFocusRef.current && typeof autoFocusOffset === "number";
    didInitialAutoFocusRef.current = true;

    const hadFocus =
      shouldInitialFocus ||
      (typeof document !== "undefined" &&
        (document.activeElement === root || root.contains(document.activeElement)));
    const fallbackCaret = shouldInitialFocus
      ? autoFocusOffset
      : hadFocus
        ? readLogicalSelection(root).end
        : value.length;
    const targetCaret = pendingCaretRef.current ?? fallbackCaret;
    pendingCaretRef.current = null;

    buildEditorDom(root, value, closedExprs);
    lastDomValueRef.current = value;

    if (hadFocus) {
      root.focus();
      placeLogicalCaret(root, targetCaret);
    }
  }, [autoFocusOffset, value]);

  const flushDomInput = useCallback(() => {
    const root = rootRef.current;
    if (!root || composingRef.current) return;

    const nextValue = serializeEditorRoot(root);
    const sel = readLogicalSelection(root);
    const nextExpressions = getClosedValidMathExpressions(nextValue);
    const nextClosedSig = nextExpressions.map((e) => e.raw).join("\u0001");
    const domChipSig = countRenderedChips(root);

    if (nextClosedSig !== domChipSig) {
      // A newly typed `$...$` just closed — force useLayoutEffect to render the new chip!
      lastDomValueRef.current = null;
      pendingCaretRef.current = sel.end;
    } else {
      // Ordinary text edits keep the existing chips and caret, but move their
      // source ranges. The formula palette must replace the current range.
      root.querySelectorAll<HTMLElement>('[data-math-chip="true"]').forEach((chip, index) => {
        const expression = nextExpressions[index];
        if (expression) {
          chip.dataset.start = String(expression.start);
          chip.dataset.end = String(expression.end);
        }
      });
      lastDomValueRef.current = nextValue;
    }

    onChange(nextValue, sel.end);
  }, [onChange]);

  const spliceValue = useCallback(
    (start: number, end: number, inserted: string) => {
      const nextValue = value.slice(0, start) + inserted + value.slice(end);
      const nextCaret = start + inserted.length;
      lastDomValueRef.current = null;
      pendingCaretRef.current = nextCaret;
      onChange(nextValue, nextCaret);
    },
    [onChange, value],
  );

  const handleKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLDivElement>) => {
      const root = rootRef.current;
      if (!root) return;
      if (composingRef.current || event.nativeEvent.isComposing) return;

      const sel = readLogicalSelection(root);
      if (onKeyDownIntercept?.(event, sel)) {
        return;
      }

      const closedExprs = getClosedValidMathExpressions(value);

      // Single-tap Backspace / ArrowLeft right after an inline math chip
      if (sel.start === sel.end) {
        const chipBefore = closedExprs.find((expr) => expr.end === sel.start);
        if (chipBefore) {
          if (event.key === "Backspace") {
            event.preventDefault();
            spliceValue(chipBefore.start, chipBefore.end, "");
            return;
          }
          if (event.key === "ArrowLeft" && !event.shiftKey && !event.ctrlKey && !event.metaKey) {
            event.preventDefault();
            placeLogicalCaret(root, chipBefore.start);
            onCursorChange?.(chipBefore.start);
            return;
          }
        }

        // Single-tap Delete / ArrowRight right before an inline math chip
        const chipAfter = closedExprs.find((expr) => expr.start === sel.start);
        if (chipAfter) {
          if (event.key === "Delete") {
            event.preventDefault();
            spliceValue(chipAfter.start, chipAfter.end, "");
            return;
          }
          if (event.key === "ArrowRight" && !event.shiftKey && !event.ctrlKey && !event.metaKey) {
            event.preventDefault();
            placeLogicalCaret(root, chipAfter.end);
            onCursorChange?.(chipAfter.end);
            return;
          }
        }
      }

      // Shift+Enter inserts a clean `\n` without browser `<div><br></div>` quirks
      if (event.key === "Enter" && event.shiftKey) {
        event.preventDefault();
        spliceValue(sel.start, sel.end, "\n");
      }
    },
    [onCursorChange, onKeyDownIntercept, spliceValue, value],
  );

  const handleMouseDown = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      const target = event.target as HTMLElement | null;
      const chip = target?.closest<HTMLElement>('[data-math-chip="true"]');
      if (!chip || !onEditFormula) return;

      event.preventDefault();
      event.stopPropagation();
      const start = Number(chip.dataset.start ?? 0);
      const end = Number(chip.dataset.end ?? start);
      const tex = chip.dataset.tex ?? "";
      const displayMode = chip.dataset.display === "1";
      onEditFormula({ latex: tex, displayMode, start, end });
    },
    [onEditFormula],
  );

  const handlePaste = useCallback(
    (event: React.ClipboardEvent<HTMLDivElement>) => {
      const hasImageItem = Array.from(event.clipboardData?.items ?? []).some(
        (item) => item.type.startsWith("image/"),
      );
      if (
        hasImageItem ||
        (event.clipboardData?.files && event.clipboardData.files.length > 0)
      ) {
        onPaste?.(event);
        return;
      }
      const text = event.clipboardData?.getData("text/plain") ?? "";
      if (!text) {
        onPaste?.(event);
        return;
      }
      event.preventDefault();
      const root = rootRef.current;
      const sel = root
        ? readLogicalSelection(root)
        : { start: value.length, end: value.length };
      spliceValue(sel.start, sel.end, text);
    },
    [onPaste, spliceValue, value.length],
  );

  return (
    <div className="relative">
      <div
        ref={rootRef}
        role="textbox"
        aria-multiline="true"
        aria-label={ariaLabel || placeholder}
        data-testid="inline-math-rich-editor"
        dir="auto"
        contentEditable
        suppressContentEditableWarning
        onInput={flushDomInput}
        onCompositionStart={() => {
          composingRef.current = true;
        }}
        onCompositionEnd={() => {
          composingRef.current = false;
          flushDomInput();
        }}
        onKeyDown={handleKeyDown}
        onKeyUp={() => {
          const root = rootRef.current;
          if (root && !composingRef.current) {
            onCursorChange?.(readLogicalSelection(root).end);
          }
        }}
        onClick={() => {
          const root = rootRef.current;
          if (root) {
            onCursorChange?.(readLogicalSelection(root).end);
          }
        }}
        onMouseDown={handleMouseDown}
        onPaste={handlePaste}
        onBlur={onBlur}
        onScroll={(e) => onScrollTopChange?.(e.currentTarget.scrollTop > 0)}
        className={
          className ||
          "max-h-[200px] w-full overflow-y-auto whitespace-pre-wrap break-words bg-transparent text-[16px] leading-[1.85] text-[var(--foreground)] outline-none"
        }
        style={{
          minHeight: `${minHeight}px`,
          textIndent: indent || undefined,
        }}
      />
      {!value && placeholder && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 select-none overflow-hidden text-ellipsis whitespace-nowrap text-[16px] leading-[1.85] text-[var(--muted-foreground)]"
          style={{ paddingLeft: indent || undefined }}
        >
          {placeholder}
        </div>
      )}
    </div>
  );
});
