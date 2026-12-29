"use client";

import { observeReadingSize } from "./observeReadingSize";
import { useLayoutEffect, useRef, type RefObject } from "react";

type Line = { target: Range | Element; offset: number };
type CaretDocument = Document & {
  caretPositionFromPoint?: (x: number, y: number) => { offsetNode: Node; offset: number } | null;
  caretRangeFromPoint?: (x: number, y: number) => Range | null;
};

/** Keep the actual glyph, not a percentage of the old document height. */
function readingLine(viewport: HTMLElement, article: HTMLElement): Line | null {
  if (viewport.scrollTop < 2) return null;
  const rect = viewport.getBoundingClientRect();
  const doc = viewport.ownerDocument as CaretDocument;
  const x = rect.left + rect.width * 0.42;
  const y = rect.top + Math.min(88, rect.height / 4);
  const caret = doc.caretPositionFromPoint?.(x, y);
  const point = !caret && doc.caretRangeFromPoint?.(x, y);
  const node = caret?.offsetNode ?? (point && point.startContainer);
  const index = caret?.offset ?? (point && point.startOffset);
  let target: Element | Range | null = doc.elementFromPoint?.(x, y) ?? null;
  if (node instanceof Text && article.contains(node) && typeof index === "number") {
    // A single equation, table or picture is a more reliable landmark than
    // the invisible MathML, copy button, or one of many aligned fragments.
    target = node.parentElement?.closest(".dt-math-display,figure,.dt-markdown-table") ?? null;
    if (!target && node.length) {
      const range = doc.createRange();
      const start = Math.min(index, node.length - 1);
      range.setStart(node, start);
      range.setEnd(node, start + 1);
      target = range;
    }
  }
  if (!target || (target instanceof Element && (!article.contains(target) || target === article))) return null;
  return { target, offset: target.getBoundingClientRect().top - rect.top };
}

export function useReadingLineAnchor(
  viewportRef: RefObject<HTMLElement | null>,
  articleRef: RefObject<HTMLElement | null>,
  section: string,
  ready: boolean,
) {
  const capture = useRef<() => void>(() => {});
  useLayoutEffect(() => {
    const viewport = viewportRef.current;
    const article = articleRef.current;
    if (!ready || !article || !viewport || typeof ResizeObserver === "undefined") return;
    let line: Line | null = null;
    let frame: number | null = null;
    const remember = () => {
      line = readingLine(viewport, article);
    };
    const schedule = () => {
      if (frame !== null) return;
      frame = requestAnimationFrame(() => {
        frame = null;
        remember();
      });
    };
    const restore = () => {
      // A scroll between delivery and paint wins over the previous anchor.
      if (!line || frame !== null) return;
      const { target, offset } = line;
      if (!article.contains(target instanceof Range ? target.startContainer : target)) return;
      const next = target.getBoundingClientRect().top - viewport.getBoundingClientRect().top;
      if (Math.abs(next - offset) >= 1) viewport.scrollTop += next - offset;
    };
    const disconnect = observeReadingSize([article, viewport], restore);
    viewport.addEventListener("scroll", schedule, { passive: true });
    capture.current = () => {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      remember();
    };
    remember();
    return () => {
      capture.current = () => {};
      viewport.removeEventListener("scroll", schedule);
      if (frame !== null) cancelAnimationFrame(frame);
      disconnect();
    };
  }, [viewportRef, articleRef, section, ready]);
  return capture;
}
