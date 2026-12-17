"use client";

import { useCallback, useSyncExternalStore } from "react";
import { browserStorage } from "@/shared/storage";

const STORAGE_KEY = "lucern:chat:user-math-render";
const CHANGE_EVENT = "lucern:user-math-pref-change";

const DISPLAY_LATEX_RE = /\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\begin\{[a-zA-Z*]+\}/;
const EXPLICIT_PAREN_LATEX_RE = /\\\([\s\S]+?\\\)/;
// Closing `$` must not immediately precede a digit (`$10`) per Pandoc/GFM math rules.
const INLINE_DOLLAR_RE = /(?<!\\)\$(?!\s)((?:\\.|[^$\\\n])+?)(?<!\s)\$(?!\d)/g;
const CURRENCY_ONLY_SPAN_RE =
  /^\d[\d,]*(?:\.\d{1,2})?(?:\s*(?:[-–—~+,]|to|and|or|per|\/(?:mo|yr|day|hr|kg|lb|ea)|[kmb%]))*$/i;
const LATEX_SIGNAL_RE = /(?:\\[A-Za-z]+|[_^]|\\{|\\}|[=<>±×÷∑∫√∞≤≥≠≈])/;
const MATH_EXPR_SIGNAL_RE = /[A-Za-z]\s*(?:\([A-Za-z0-9,\s]+\)|[=+\-*/^_]\s*[A-Za-z0-9\\(])/;
const DIGIT_PREFIX_RE = /^\d[\d,]*(?:\.\d+)?/;
const DIGIT_UNIT_MATH_RE =
  /^\d+(?:\.\d+)?\s*(?:%|(?:cm|mm|km|m|kg|g|mg|s|ms|h|min|K|N|J|W|V|A|Pa|kPa|Hz|mol|L|mL|bp|Ω))$/i;
const DIGIT_RATIO_MATH_RE = /^\d+(?:\.\d+)?(?:\s*:\s*\d+(?:\.\d+)?)+$/;
const DIGIT_MATH_CONTINUATION_RE =
  /^(?:[A-Za-z^_\\({[]|\s*(?:[+\-*/=<>^_±×÷·≤≥≠≈\\]|(?:\([^()]*\))))/;
const PROSE_WORD_RUN_RE = /\b(?:to|and|or|for|from|of|in|on|at|by|the|a|an|is|was|are|be|as|with|per|each|total|down|up|off|plus|more|less|solve|costs?|paid|price)\b/i;

function isDigitLeadingInlineMath(inner: string): boolean {
  const trimmed = inner.trim();
  if (!trimmed) return false;
  if (/^\d+(?:\.\d+)?$/.test(trimmed)) return true;
  if (DIGIT_UNIT_MATH_RE.test(trimmed) || DIGIT_RATIO_MATH_RE.test(trimmed)) return true;
  if (CURRENCY_ONLY_SPAN_RE.test(trimmed)) return false;
  const numMatch = DIGIT_PREFIX_RE.exec(trimmed);
  if (!numMatch) return false;
  const rest = trimmed.slice(numMatch[0].length);
  if (!rest) return true;
  if (!DIGIT_MATH_CONTINUATION_RE.test(rest)) return false;
  if (PROSE_WORD_RUN_RE.test(rest) && !/\\(?:text|mathrm|operatorname)\b/.test(rest)) {
    return false;
  }
  return true;
}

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
 * Escapes currency amounts and ranges such as "$5-$10", "$5, $10, and $20", or
 * "$5 for coffee and $10 for lunch" so KaTeX never treats currency spans as
 * inline math while leaving real formulas (e.g. "$2x + 3 = 7$", "$10^3$") intact.
 */
export function escapeCurrencyDollarsForMath(text: string): string {
  if (!text || !text.includes("$")) return text;

  // Mask fenced/inline code and display math blocks so their contents stay untouched.
  const masks: string[] = [];
  const mask = (m: string) => {
    const idx = masks.push(m) - 1;
    return `\uE001MASK_${idx}\uE002`;
  };
  const masked = text
    .replace(/```[\s\S]*?```|~~~[\s\S]*?~~~/g, mask)
    .replace(/(`+)([^`\n]+?)\1/g, mask)
    .replace(/(?<!\\)\$\$[\s\S]+?\$\$/g, mask)
    .replace(/\\\[[\s\S]+?\\\]/g, mask);

  const lines = masked.split("\n");
  const escapedLines = lines.map((line) => {
    if (!line.includes("$")) return line;
    let out = "";
    let i = 0;
    while (i < line.length) {
      if (line[i] !== "$") {
        out += line[i];
        i += 1;
        continue;
      }
      // Preserve already-escaped `\$`
      let slashes = 0;
      for (let k = i - 1; k >= 0 && line[k] === "\\"; k -= 1) slashes += 1;
      if (slashes % 2 === 1) {
        out += "$";
        i += 1;
        continue;
      }

      // Find the next unescaped `$` on the same line.
      let nextDollar = -1;
      for (let j = i + 1; j < line.length; j += 1) {
        if (line[j] === "\\" && j + 1 < line.length) {
          j += 1;
          continue;
        }
        if (line[j] === "$") {
          nextDollar = j;
          break;
        }
      }

      const afterDollar = line.slice(i + 1);
      const digitLead = DIGIT_PREFIX_RE.exec(afterDollar);
      if (digitLead) {
        const hasValidClosing =
          nextDollar > i + 1 &&
          !/\s/.test(line[nextDollar - 1]) &&
          (nextDollar + 1 >= line.length || !/\d/.test(line[nextDollar + 1]));
        if (hasValidClosing) {
          const inner = line.slice(i + 1, nextDollar);
          if (isDigitLeadingInlineMath(inner)) {
            out += line.slice(i, nextDollar + 1);
            i = nextDollar + 1;
            continue;
          }
        }
        out += "\\$";
        i += 1;
        continue;
      }

      // Non-digit-leading `$`: skip a valid `$...$` inline math span intact so we
      // never interfere with closing delimiters or nested numbers inside formulas.
      if (
        nextDollar > i + 1 &&
        !/\s/.test(line[i + 1]) &&
        !/\s/.test(line[nextDollar - 1]) &&
        (nextDollar + 1 >= line.length || !/\d/.test(line[nextDollar + 1]))
      ) {
        out += line.slice(i, nextDollar + 1);
        i = nextDollar + 1;
        continue;
      }

      out += "$";
      i += 1;
    }
    return out;
  });

  const rejoined = escapedLines.join("\n");
  return masks.length > 0
    ? rejoined.replace(/\uE001MASK_(\d+)\uE002/g, (_m, idx) => masks[Number(idx)] ?? "")
    : rejoined;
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

let fallbackUserMathPref = false;

export function readUserMathRenderPreference(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const raw = browserStorage.readRaw("local", STORAGE_KEY);
    return raw === null ? fallbackUserMathPref : raw === "1";
  } catch {
    return fallbackUserMathPref;
  }
}

export function writeUserMathRenderPreference(enabled: boolean): void {
  fallbackUserMathPref = enabled;
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw("local", STORAGE_KEY, enabled ? "1" : "0");
  } catch {
    // Ignore private-mode / quota errors; in-memory fallback still updates.
  }
  window.dispatchEvent(new CustomEvent<boolean>(CHANGE_EVENT, { detail: enabled }));
}

function subscribeUserMathRenderPreference(onStoreChange: () => void): () => void {
  if (typeof window === "undefined") return () => undefined;
  const onStorage = (event: StorageEvent) => {
    if (event.key === null || event.key === STORAGE_KEY) {
      onStoreChange();
    }
  };
  window.addEventListener(CHANGE_EVENT, onStoreChange);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(CHANGE_EVENT, onStoreChange);
    window.removeEventListener("storage", onStorage);
  };
}

export function useUserMathRenderPreference(): [boolean, (next: boolean) => void] {
  const enabled = useSyncExternalStore(
    subscribeUserMathRenderPreference,
    readUserMathRenderPreference,
    () => false,
  );

  const update = useCallback((next: boolean) => {
    writeUserMathRenderPreference(next);
  }, []);

  return [enabled, update];
}
