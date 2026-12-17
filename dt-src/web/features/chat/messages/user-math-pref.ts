"use client";

import { useCallback, useEffect, useState } from "react";

const STORAGE_KEY = "lucern:chat:user-math-render";
const CHANGE_EVENT = "lucern:user-math-pref-change";

const DISPLAY_LATEX_RE = /\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\begin\{[a-zA-Z*]+\}/;
const EXPLICIT_PAREN_LATEX_RE = /\\\([\s\S]+?\\\)/;
// Closing `$` must not immediately precede a digit (`$10`) per Pandoc/GFM math rules.
const INLINE_DOLLAR_RE = /(?<!\\)\$(?!\s)((?:\\.|[^$\\\n])+?)(?<!\s)\$(?!\d)/g;
const CURRENCY_RANGE_RE =
  /(^|[^\w\\])\$(\d[\d,]*(?:\.\d{1,2})?)(\s*(?:[-–—~]|to|and|or|到|至)\s*)\$(\d[\d,]*(?:\.\d{1,2})?)/gi;
const CURRENCY_ONLY_SPAN_RE =
  /^\d[\d,]*(?:\.\d{1,2})?(?:\s*(?:[-–—~+,]|to|and|or|per|\/(?:mo|yr|day|hr|kg|lb|ea)|[kmb%]))*$/i;
const LATEX_SIGNAL_RE = /(?:\\[A-Za-z]+|[_^]|\\{|\\}|[=<>±×÷∑∫√∞≤≥≠≈])/;
const MATH_EXPR_SIGNAL_RE = /[A-Za-z]\s*(?:\([A-Za-z0-9,\s]+\)|[=+\-*/^_]\s*[A-Za-z0-9\\(])/;

/**
 * Returns true when a user message contains unambiguous LaTeX syntax rather
 * than ordinary currency amounts like "$5-$10" or "$9.99".
 */
export function hasExplicitUserLatex(text: string): boolean {
  if (!text) return false;
  if (DISPLAY_LATEX_RE.test(text) || EXPLICIT_PAREN_LATEX_RE.test(text)) {
    return true;
  }
  if (!text.includes("$")) return false;
  const protectedText = escapeCurrencyDollarsForMath(text);
  INLINE_DOLLAR_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = INLINE_DOLLAR_RE.exec(protectedText)) !== null) {
    const inner = (match[1] ?? "").trim();
    if (!inner) continue;
    if (CURRENCY_ONLY_SPAN_RE.test(inner)) continue;
    if (/^\d[\d,]*(?:\.\d+)?\s*[-–—~]\s*$/.test(inner)) continue;
    if (LATEX_SIGNAL_RE.test(inner) || MATH_EXPR_SIGNAL_RE.test(inner)) {
      return true;
    }
  }
  return false;
}

/**
 * Escapes currency ranges such as "$5-$10" or "$12.50 - $20.00" so KaTeX
 * never treats the span between two dollar signs as inline math.
 */
export function escapeCurrencyDollarsForMath(text: string): string {
  if (!text || !text.includes("$")) return text;
  return text.replace(
    CURRENCY_RANGE_RE,
    (_m, lead: string, left: string, sep: string, right: string) =>
      `${lead}\\$${left}${sep}\\$${right}`,
  );
}

/**
 * Decide whether a user message bubble should route through InlineMathText.
 * Defaults to currency-safe plain text unless the learner opted into math
 * rendering or wrote explicit LaTeX syntax.
 */
export function shouldRenderUserMath(text: string, prefEnabled: boolean): boolean {
  if (!text || (!text.includes("$") && !text.includes("\\"))) {
    return false;
  }
  if (prefEnabled) {
    return true;
  }
  return hasExplicitUserLatex(text);
}

export function readUserMathRenderPreference(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeUserMathRenderPreference(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, enabled ? "1" : "0");
  } catch {
    // Ignore private-mode / quota errors; in-memory state still updates.
  }
  window.dispatchEvent(new CustomEvent<boolean>(CHANGE_EVENT, { detail: enabled }));
}

export function useUserMathRenderPreference(): [boolean, (next: boolean) => void] {
  // Always start with `false` on SSR and initial hydration pass so server HTML
  // and client first paint match, then synchronize from localStorage in effect.
  const [enabled, setEnabled] = useState<boolean>(false);

  useEffect(() => {
    setEnabled(readUserMathRenderPreference());
    const onCustom = (event: Event) => {
      const detail = (event as CustomEvent<boolean>).detail;
      if (typeof detail === "boolean") {
        setEnabled(detail);
      } else {
        setEnabled(readUserMathRenderPreference());
      }
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === STORAGE_KEY) {
        setEnabled(event.newValue === "1");
      }
    };
    window.addEventListener(CHANGE_EVENT, onCustom);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(CHANGE_EVENT, onCustom);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  const update = useCallback((next: boolean) => {
    setEnabled(next);
    writeUserMathRenderPreference(next);
  }, []);

  return [enabled, update];
}
