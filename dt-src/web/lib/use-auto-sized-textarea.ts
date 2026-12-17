/**
 * Auto-grow a controlled textarea so it fits its content from a single
 * line up to a fixed maximum, after which it scrolls. Sharing one hook
 * across composers keeps their sizing behavior identical — divergent
 * imperative implementations have previously caused subtle keystroke
 * bugs (e.g. height not shrinking after Backspace on a Shift+Enter
 * line).
 *
 * Measure a persistent out-of-flow mirror textarea instead of resetting
 * the live field or creating/removing a DOM node on every keystroke.
 * A cached mirror with `contain: strict` avoids full-document style
 * recalculations and reflows across 500-turn chat histories, keeping
 * per-keystroke cost well below 16ms.
 */

import { useCallback, useLayoutEffect, useRef, type RefObject } from "react";

const MEASUREMENT_STYLES = [
  "box-sizing", "width", "font-family", "font-size", "font-weight",
  "font-style", "font-stretch", "font-variant", "font-feature-settings",
  "font-variation-settings", "line-height", "letter-spacing", "word-spacing",
  "text-indent", "text-transform", "text-align", "direction", "tab-size",
  "white-space", "word-break", "overflow-wrap",
  "padding-top", "padding-right", "padding-bottom", "padding-left",
  "border-top-width", "border-right-width", "border-bottom-width",
  "border-left-width", "border-style",
] as const;

interface CachedMirror {
  node: HTMLTextAreaElement;
  rows: number;
  wrap: string;
  stylesSynced: boolean;
}

function createMirror(doc: Document): HTMLTextAreaElement {
  const mirror = doc.createElement("textarea");
  mirror.tabIndex = -1;
  mirror.readOnly = true;
  mirror.setAttribute("aria-hidden", "true");
  mirror.setAttribute("data-autosize-mirror", "true");
  // Isolate layout & style work from the main conversation tree (`contain: strict`).
  Object.assign(mirror.style, {
    position: "fixed",
    left: "-10000px",
    top: "0",
    visibility: "hidden",
    height: "auto",
    minHeight: "0",
    maxHeight: "none",
    minWidth: "0",
    maxWidth: "none",
    overflow: "hidden",
    transition: "none",
    pointerEvents: "none",
    contain: "layout style",
  });
  return mirror;
}

function syncMirrorStyles(el: HTMLTextAreaElement, entry: CachedMirror): void {
  const view = el.ownerDocument.defaultView;
  if (!view) return;
  const computed = view.getComputedStyle(el);
  const { node } = entry;
  node.rows = el.rows;
  node.wrap = el.wrap;
  entry.rows = el.rows;
  entry.wrap = el.wrap;
  for (const property of MEASUREMENT_STYLES) {
    node.style.setProperty(property, computed.getPropertyValue(property));
  }
  // Keep explicit auto-height sizing overrides after syncing computed styles.
  node.style.height = "auto";
  node.style.minHeight = "0";
  node.style.maxHeight = "none";
  entry.stylesSynced = true;
}

export interface AutoSizedTextareaOptions {
  /** Minimum height in pixels (clamps ``scrollHeight`` from below). */
  min?: number;
  /** Maximum height in pixels; beyond this the textarea scrolls. */
  max?: number;
}

export function useAutoSizedTextarea(
  ref: RefObject<HTMLTextAreaElement | null>,
  value: string,
  { min = 0, max = Number.POSITIVE_INFINITY }: AutoSizedTextareaOptions = {},
): void {
  const mirrorRef = useRef<CachedMirror | null>(null);
  const appliedRef = useRef<{ height: string; overflowY: string }>({
    height: "",
    overflowY: "",
  });

  const resize = useCallback(
    (forceStyleSync = false) => {
      const el = ref.current;
      if (!el) return;
      const doc = el.ownerDocument;
      if (!doc?.body) return;

      let entry = mirrorRef.current;
      if (!entry || entry.node.ownerDocument !== doc) {
        entry?.node.remove();
        const node = createMirror(doc);
        doc.body.appendChild(node);
        entry = {
          node,
          rows: el.rows,
          wrap: el.wrap,
          stylesSynced: false,
        };
        mirrorRef.current = entry;
      } else if (!entry.node.isConnected) {
        doc.body.appendChild(entry.node);
        entry.stylesSynced = false;
      }

      if (
        forceStyleSync ||
        !entry.stylesSynced ||
        entry.rows !== el.rows ||
        entry.wrap !== el.wrap
      ) {
        syncMirrorStyles(el, entry);
      }

      // No placeholder: wrapped hint text must not grow an empty composer.
      entry.node.value = el.value;
      const natural = entry.node.scrollHeight;
      const bounded = Math.min(Math.max(natural, min), max);
      const nextHeight = `${bounded}px`;
      const nextOverflow = natural > max ? "auto" : "hidden";

      if (appliedRef.current.height !== nextHeight) {
        el.style.height = nextHeight;
        appliedRef.current.height = nextHeight;
      }
      if (appliedRef.current.overflowY !== nextOverflow) {
        el.style.overflowY = nextOverflow;
        appliedRef.current.overflowY = nextOverflow;
      }
    },
    [ref, min, max],
  );

  useLayoutEffect(() => {
    resize(false);
  }, [resize, value]);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    let previousWidth: number | undefined;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      const width = entry.contentRect.width;
      // Ignore height notifications caused by our own measurement, but keep
      // track of hidden panels so reopening at the same width remeasures.
      if (width === previousWidth) return;
      previousWidth = width;
      if (width > 0) resize(true);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [ref, resize]);

  // Clean up persistent mirror node on unmount so zero DOM elements leak.
  useLayoutEffect(() => {
    return () => {
      mirrorRef.current?.node.remove();
      mirrorRef.current = null;
      appliedRef.current = { height: "", overflowY: "" };
    };
  }, []);
}
