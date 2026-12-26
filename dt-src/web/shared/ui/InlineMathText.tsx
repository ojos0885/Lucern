"use client";

import "katex/dist/katex.min.css";
import { Fragment, memo, useMemo, type ReactNode } from "react";
import { BlockFormula } from "./BlockFormula";
import { MathErrorRescueCard } from "@/shared/ui/MathErrorRescueCard";
import {
  createKatexOptions,
  katex,
  normalizeChemLatexInMath,
  normalizeChemProseAndMath,
  normalizeExtendedLatex,
} from "@/lib/katex-config";
import {
  ensureMathDelimited,
  hasBareAsciiMathTrigger,
  normalizeMathMarkup,
} from "@/lib/latex-normalize";

import { safeMathSlice } from "@/lib/chat-outline";

export { ensureMathDelimited, safeMathSlice };

/**
 * Render a single TeX expression synchronously via KaTeX with `mhchem`
 * chemistry support and curated academic macros.
 * Safe for static symbols, formula anatomy badges, and symbol glossaries
 * without async dynamic-import skeleton flashes.
 */
const DISPLAY_ONLY_ENV_RE =
  /\\begin\s*\{\s*(?:align|alignedat|alignat|equation|gather|multline|flalign|eqnarray)\*?\s*\}/;

export function renderKatexTex(tex: string, displayMode = false): string {
  const cleaned = normalizeChemLatexInMath(
    normalizeExtendedLatex(
      tex
        .trim()
        .replace(/^\$\$([\s\S]+)\$\$$/, "$1")
        .replace(/^\$([\s\S]+)\$$/, "$1")
        .replace(/^\\\[([\s\S]+)\\\]$/, "$1")
        .replace(/^\\\(([\s\S]+)\\\)$/, "$1")
        .trim()
        .replace(/([\d})A-Za-z])\s+(?<!\\)%/g, "$1\\%"),
    ),
  );
  if (!cleaned) return "";
  const effectiveDisplay = displayMode || DISPLAY_ONLY_ENV_RE.test(cleaned);
  try {
    return katex.renderToString(
      cleaned,
      createKatexOptions({ displayMode: effectiveDisplay }),
    );
  } catch {
    // This fallback is inserted as HTML by both inline and block formulas.
    return cleaned.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  }
}

interface MathSegment {
  kind: "text" | "inline" | "display";
  value: string;
}

// Note: `(?:\\.|[^$\\\n])+?` consumes `\$` and `\\` as atomic escape pairs, so
// expressions ending in `\\` (e.g. `$\text{a}\\$`) still match their closing `$`.
const MATH_TOKEN_RE =
  /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\\\n])+?(?<!\s)\$)/g;

const UNIT_QUANTITY_RE =
  /^-?\d+(?:\.\d+)?\s+(?:cm|mm|km|m|kg|g|mg|s|ms|h|min|K|N|J|W|V|A|Pa|kPa|Hz|mol|L|mL|bp|Ω)$/i;

const PAREN_NUMBER_RE = /^[（(]\s*(-?\d+(?:\.\d+)?)\s*[）)]$/;

const PROSE_STOPWORDS = new Set([
  "and",
  "or",
  "is",
  "of",
  "in",
  "on",
  "to",
  "vs",
  "for",
  "as",
  "at",
  "by",
  "if",
  "an",
  "the",
  "not",
  "are",
  "was",
  "has",
  "can",
  "but",
  "from",
  "with",
]);

/** Reject accidental currency pairs like "$800 ... $199" matched across prose. */
function looksLikeCurrencySpan(inner: string): boolean {
  const trimmed = inner.trim();
  if (!/^\d/.test(trimmed)) return false;
  // Real math starting with a digit still has LaTeX commands, operators, or symbols
  if (/[\\^_{}=<>|()[\]±×÷·+\-*/]/.test(trimmed)) return false;
  // Unit quantities (`1 kg`, `5 g`, `30 cm`), ratios (`3 : 1`), and standalone percentages (`20 %`) are math
  if (UNIT_QUANTITY_RE.test(trimmed)) return false;
  if (/^\d+(?:\.\d+)?(?:\s*:\s*\d+(?:\.\d+)?)+$/.test(trimmed)) return false;
  if (/^\d+(?:\.\d+)?\s*%$/.test(trimmed)) return false;
  return /\s/.test(trimmed) || /[\u4e00-\u9fff]/.test(trimmed);
}

function isSafeSpacedMath(inner: string): boolean {
  if (looksLikeCurrencySpan(inner)) return false;
  const trimmed = inner.trim();
  if (!trimmed) return false;
  if (UNIT_QUANTITY_RE.test(trimmed)) return true;
  if (PAREN_NUMBER_RE.test(trimmed)) return true;
  if (/\\[A-Za-z{}%]|[\^_]/.test(trimmed)) return true;
  if (
    /[=<>≤≥≠±×÷·+\-*/|()]/.test(trimmed) &&
    !/[。！？；]/.test(trimmed)
  ) {
    return true;
  }
  if (/^\[[^。！？；]+\]$/.test(trimmed) && !/[\u4e00-\u9fff]/.test(trimmed)) {
    return true;
  }
  if (/^[A-Za-z0-9.']+(?:\s*:\s*[A-Za-z0-9.']+)+$/.test(trimmed)) {
    return true;
  }
  if (/^-?\d+(?:\.\d+)?\s*%$/.test(trimmed)) {
    return true;
  }
  if (/^-?(?:\d+(?:\.\d+)?|[A-Za-z][A-Za-z0-9']*)'+$/.test(trimmed)) {
    return true;
  }
  if (
    /^[A-Za-z](?:[A-Za-z0-9']{0,5})$/.test(trimmed) &&
    !PROSE_STOPWORDS.has(trimmed.toLowerCase())
  ) {
    return true;
  }
  if (/^-?\d+(?:\.\d+)?[A-Za-z](?:[A-Za-z0-9']{0,4})$/.test(trimmed)) return true;
  if (/^-?\d+(?:\.\d+)?$/.test(trimmed)) return true;
  return false;
}

const FENCED_CODE_BLOCK_RE = /(```[\s\S]*?```|~~~[\s\S]*?~~~)/g;
const DISPLAY_DOLLAR_BLOCK_RE = /(?<!\\)\$\$[\s\S]+?\$\$/g;
const INLINE_CODE_SPAN_RE = /(`+)([^`\n]+?)\1/g;

const PURE_CJK_PUNCT_FALLBACK_RE =
  /^[\u4e00-\u9fff，。、；：？！（）《》「」【】…—·\s]+$/;
const DIGIT_CJK_UNIT_FALLBACK_RE = /^\d+(?:\.\d+)?[\u4e00-\u9fff]+$/;

const PURE_CJK_SPACED_INLINE_RE =
  /^\s+[\u4e00-\u9fff，。、；：？！（）《》「」【】…—·\s]+\s+$/;

function stripPureCjkDelimitedBody(
  inner: string,
  nextChar: string,
  allowOuterWhitespace = false,
): string | null {
  if (!allowOuterWhitespace && /^\s|\s$/.test(inner)) return null;
  const trimmed = inner.trim();
  if (!trimmed) return null;
  if (/^\d/.test(trimmed) && /\d/.test(nextChar)) return null;

  const hasThinSpacePrefix = /^\\[,;:!]/.test(trimmed);
  const candidate = trimmed.replace(/\\[,;:!\s]/g, "").trim();
  if (!candidate) return null;
  if (!/[\u4e00-\u9fff]/.test(candidate)) return null;
  if (/\\[A-Za-z]+|[\^_{}$A-Za-z]/.test(candidate)) return null;
  if (/[=<>≤≥≠±×÷·+\-*/|()]/.test(candidate)) return null;

  if (PURE_CJK_PUNCT_FALLBACK_RE.test(candidate)) {
    return candidate;
  }
  if (
    DIGIT_CJK_UNIT_FALLBACK_RE.test(candidate) &&
    (hasThinSpacePrefix || !looksLikeCurrencySpan(inner))
  ) {
    return candidate;
  }
  return null;
}

function unwrapPureCjkMathTokens(source: string): string {
  if (!source.includes("$")) return source;
  const codeMasks: string[] = [];
  const maskCode = (match: string) => {
    const idx = codeMasks.push(match) - 1;
    return `\uE006CD_${idx}\uE007`;
  };
  let masked = source;
  if (masked.includes("```") || masked.includes("~~~")) {
    masked = masked.replace(FENCED_CODE_BLOCK_RE, maskCode);
  }
  if (masked.includes("`")) {
    masked = masked.replace(INLINE_CODE_SPAN_RE, maskCode);
  }

  let out = "";
  let i = 0;
  while (i < masked.length) {
    if (masked[i] !== "$" || hasOddPrecedingBackslashes(masked, i)) {
      out += masked[i];
      i += 1;
      continue;
    }

    if (masked.startsWith("$$", i)) {
      let close = masked.indexOf("$$", i + 2);
      while (close !== -1 && hasOddPrecedingBackslashes(masked, close)) {
        close = masked.indexOf("$$", close + 2);
      }
      if (close === -1) {
        out += "$$";
        i += 2;
        continue;
      }
      const body = masked.slice(i + 2, close);
      const nextChar = masked[close + 2] ?? "";
      const unwrapped = !body.includes("\uE006CD_")
        ? stripPureCjkDelimitedBody(body, nextChar, true)
        : null;
      out += unwrapped !== null ? unwrapped : masked.slice(i, close + 2);
      i = close + 2;
      continue;
    }

    const lineEnd = masked.indexOf("\n", i + 1);
    const limit = lineEnd === -1 ? masked.length : lineEnd;
    let close = -1;
    for (let j = i + 1; j < limit; j += 1) {
      if (masked[j] === "\\") {
        j += 1;
        continue;
      }
      if (masked[j] === "$") {
        close = j;
        break;
      }
    }
    if (close === -1) {
      out += "$";
      i += 1;
      continue;
    }
    const body = masked.slice(i + 1, close);
    const nextChar = masked[close + 1] ?? "";
    const unwrapped = !body.includes("\uE006CD_")
      ? stripPureCjkDelimitedBody(body, nextChar, false)
      : null;
    if (unwrapped !== null) {
      out += unwrapped;
      i = close + 1;
      continue;
    }
    const shouldKeepPairedSpan =
      isSafeSpacedMath(body) ||
      (!/^\s/.test(body) &&
        !looksLikeCurrencySpan(body) &&
        !(/^\d/.test(body.trim()) && /\d/.test(nextChar))) ||
      PURE_CJK_SPACED_INLINE_RE.test(body);
    if (shouldKeepPairedSpan) {
      out += masked.slice(i, close + 1);
      i = close + 1;
      continue;
    }
    out += "$";
    i += 1;
  }

  return codeMasks.length > 0
    ? out.replace(/\uE006CD_(\d+)\uE007/g, (_m, idx) => codeMasks[Number(idx)] ?? "")
    : out;
}

function hasOddPrecedingBackslashes(text: string, index: number): boolean {
  let count = 0;
  for (let i = index - 1; i >= 0 && text[i] === "\\"; i -= 1) {
    count += 1;
  }
  return count % 2 === 1;
}

/**
 * Tighten safe spaced single-dollar math (`$ \alpha $`, `$ ABCD $`, `$f'(x) = $`)
 * BEFORE `normalizeMathMarkup()` runs so `escapeStrayDollars()` does not
 * escape multi-letter geometry tokens like `$ ABCD $` into `\$ ABCD $`.
 * Uses 1-character backtracking on rejected single-`$` matches so an odd
 * currency `$100` never swallows a following `$ x = 5 $`.
 */
function preTightenSpacedInlineMath(source: string): {
  text: string;
  protectedUnits: string[];
} {
  if (!source.includes("$")) return { text: source, protectedUnits: [] };

  const masks: string[] = [];
  const protectedUnits: string[] = [];
  const maskToken = (match: string) => {
    const idx = masks.push(match) - 1;
    return `\uE002MSK_${idx}\uE003`;
  };

  let masked = source;
  if (masked.includes("```") || masked.includes("~~~")) {
    masked = masked.replace(FENCED_CODE_BLOCK_RE, maskToken);
  }
  if (masked.includes("`")) {
    masked = masked.replace(INLINE_CODE_SPAN_RE, maskToken);
  }
  if (masked.includes("$$")) {
    masked = masked.replace(DISPLAY_DOLLAR_BLOCK_RE, maskToken);
  }

  let out = "";
  let i = 0;
  while (i < masked.length) {
    if (masked[i] !== "$" || hasOddPrecedingBackslashes(masked, i)) {
      out += masked[i];
      i += 1;
      continue;
    }

    const lineEnd = masked.indexOf("\n", i + 1);
    const limit = lineEnd === -1 ? masked.length : lineEnd;
    let close = -1;
    for (let j = i + 1; j < limit; j += 1) {
      if (masked[j] === "\\") {
        j += 1;
        continue;
      }
      if (masked[j] === "$") {
        close = j;
        break;
      }
    }

    if (close === -1) {
      out += "$";
      i += 1;
      continue;
    }

    const body = masked.slice(i + 1, close);
    if (body.includes("\uE002MSK_")) {
      out += "$";
      i += 1;
      continue;
    }

    const trimmed = body.trim();
    const nextChar = masked[close + 1] ?? "";
    const currencyAfterDigit =
      /\d/.test(nextChar) && !/\\[a-zA-Z]+|[\^_]/.test(trimmed);

    if (!trimmed || currencyAfterDigit || looksLikeCurrencySpan(body)) {
      out += "$";
      i += 1;
      continue;
    }

    const hasOuterSpace = /^\s/.test(body) || /\s$/.test(body);
    if (hasOuterSpace && !isSafeSpacedMath(body)) {
      out += "$";
      i += 1;
      continue;
    }

    const parenNumMatch = PAREN_NUMBER_RE.exec(trimmed);
    if (parenNumMatch) {
      out += `$(${parenNumMatch[1]})$`;
      i = close + 1;
      continue;
    }

    if (UNIT_QUANTITY_RE.test(trimmed)) {
      const unitIdx = protectedUnits.push(trimmed) - 1;
      out += `\uE004UNIT_${unitIdx}\uE005`;
      i = close + 1;
      continue;
    }

    out += hasOuterSpace ? `$${trimmed}$` : `$${body}$`;
    i = close + 1;
  }

  const text =
    masks.length > 0
      ? out.replace(/\uE002MSK_(\d+)\uE003/g, (_m, idx) => masks[Number(idx)] ?? "")
      : out;
  return { text, protectedUnits };
}

function unescapeTextDollars(value: string): string {
  return value.includes("\\$") ? value.replace(/\\\$/g, "$") : value;
}

function splitMathSegments(source: string, inlineDisplayMath = false): MathSegment[] {
  if (!source) {
    return [{ kind: "text", value: "" }];
  }
  const cjkUnwrapped = unwrapPureCjkMathTokens(source);
  if (
    !cjkUnwrapped.includes("$") &&
    !cjkUnwrapped.includes("\\") &&
    !cjkUnwrapped.includes("`") &&
    !hasBareAsciiMathTrigger(cjkUnwrapped)
  ) {
    return [{ kind: "text", value: cjkUnwrapped }];
  }

  // Pre-tighten safe spaced inline math before normalizeMathMarkup() so stray-dollar
  // escaping does not break `$ \alpha $` or `$ ABCD $` while preserving currency.
  const { text: preTightened, protectedUnits } = preTightenSpacedInlineMath(cjkUnwrapped);

  // Share the exact delimiter/bare-LaTeX/backtick/loose-dollar normalization rules
  // as RichMarkdownRenderer so inline cards & previews never diverge from chat.
  let normalized = normalizeMathMarkup(preTightened);
  if (protectedUnits.length > 0) {
    normalized = normalized.replace(
      /\uE004UNIT_(\d+)\uE005/g,
      (_m, idx) => `$${protectedUnits[Number(idx)] ?? ""}$`,
    );
  }
  if (inlineDisplayMath) {
    // Collapse synthetic newlines inserted around promoted `$$` display blocks so
    // `whitespace-pre-wrap` inline hosts never gain stray blank lines.
    normalized = normalized.replace(/\n*\$\$\n*([\s\S]+?)\n*\$\$\n*/g, (_m, inner: string) => {
      const compact = inner.trim();
      return compact ? `$$${compact}$$` : "";
    });
  }

  // Mask surviving inline code spans (e.g. `` `echo $a and $b` ``) before matching
  // math delimiters so shell variables inside backticks never render as KaTeX.
  const codeSpans: string[] = [];
  const maskedForMath = normalized.includes("`")
    ? normalized.replace(INLINE_CODE_SPAN_RE, (match) => {
        const idx = codeSpans.push(match) - 1;
        return `\uE000CODE_${idx}\uE001`;
      })
    : normalized;
  const restoreCode = (s: string) =>
    codeSpans.length > 0
      ? s.replace(/\uE000CODE_(\d+)\uE001/g, (_m, idx) => codeSpans[Number(idx)] ?? "")
      : s;

  if (
    !maskedForMath.includes("$") &&
    !maskedForMath.includes("\\(") &&
    !maskedForMath.includes("\\[")
  ) {
    return [{ kind: "text", value: restoreCode(unescapeTextDollars(maskedForMath)) }];
  }
  const segments: MathSegment[] = [];
  let lastIndex = 0;
  MATH_TOKEN_RE.lastIndex = 0;

  let match: RegExpExecArray | null;
  while ((match = MATH_TOKEN_RE.exec(maskedForMath)) !== null) {
    const token = match[0];
    const start = match.index;
    if (start > lastIndex) {
      segments.push({
        kind: "text",
        value: restoreCode(unescapeTextDollars(maskedForMath.slice(lastIndex, start))),
      });
    }
    if (token.startsWith("$$") && token.endsWith("$$")) {
      segments.push({ kind: "display", value: restoreCode(token.slice(2, -2).trim()) });
    } else if (token.startsWith("\\[") && token.endsWith("\\]")) {
      segments.push({ kind: "display", value: restoreCode(token.slice(2, -2).trim()) });
    } else if (token.startsWith("\\(") && token.endsWith("\\)")) {
      segments.push({ kind: "inline", value: restoreCode(token.slice(2, -2).trim()) });
    } else if (token.startsWith("$") && token.endsWith("$")) {
      const inner = restoreCode(token.slice(1, -1).trim());
      const nextChar = maskedForMath[start + token.length] ?? "";
      const currencyAfterDigit =
        /\d/.test(nextChar) && !/\\[a-zA-Z]+|[\^_]/.test(inner);
      const isBareProseStopword =
        /^[A-Za-z]{2,}$/.test(inner) && PROSE_STOPWORDS.has(inner.toLowerCase());
      if (
        !inner ||
        currencyAfterDigit ||
        looksLikeCurrencySpan(inner) ||
        isBareProseStopword
      ) {
        // Single-character backtrack so a rejected currency `$100` never swallows
        // the opening `$` of a subsequent `$ x = 5 $`.
        segments.push({ kind: "text", value: "$" });
        lastIndex = start + 1;
        MATH_TOKEN_RE.lastIndex = start + 1;
        continue;
      }
      segments.push({ kind: "inline", value: inner });
    } else {
      segments.push({ kind: "text", value: restoreCode(unescapeTextDollars(token)) });
    }
    lastIndex = start + token.length;
  }

  if (lastIndex < maskedForMath.length) {
    segments.push({
      kind: "text",
      value: restoreCode(unescapeTextDollars(maskedForMath.slice(lastIndex))),
    });
  }
  return segments;
}

type InlineRenderNode =
  | { kind: "plain"; value: string }
  | { kind: "inline"; value: string }
  | { kind: "display"; value: string }
  | { kind: "bold"; children: InlineRenderNode[] };

function tokenizeBoldAcrossInlineMath(
  segments: MathSegment[],
  inlineDisplayMath: boolean,
): InlineRenderNode[] {
  type FlatItem =
    | { kind: "plain"; value: string }
    | { kind: "newline" }
    | { kind: "bold_marker" }
    | { kind: "inline"; value: string }
    | { kind: "display"; value: string };

  const flat: FlatItem[] = [];
  for (const seg of segments) {
    if (seg.kind !== "text") {
      flat.push({ kind: seg.kind, value: seg.value });
      continue;
    }
    const text = seg.value;
    if (!text) continue;
    // Mask inline code spans so `**code**` stays literal
    const codeSlots: string[] = [];
    const masked = text.includes("`")
      ? text.replace(INLINE_CODE_SPAN_RE, (m) => {
          const idx = codeSlots.push(m) - 1;
          return `\uE008BOLDCD_${idx}\uE009`;
        })
      : text;

    const restoreCode = (s: string) =>
      codeSlots.length > 0
        ? s.replace(/\uE008BOLDCD_(\d+)\uE009/g, (_m, idx) => codeSlots[Number(idx)] ?? "")
        : s;

    const parts = masked.split(/((?<!\\)\*\*|\n)/g);
    for (const part of parts) {
      if (!part) continue;
      if (part === "**") {
        flat.push({ kind: "bold_marker" });
      } else if (part === "\n") {
        flat.push({ kind: "newline" });
      } else {
        flat.push({ kind: "plain", value: restoreCode(part) });
      }
    }
  }

  const out: InlineRenderNode[] = [];
  let openMarkerIdx: number | null = null;
  let pendingBoldChildren: InlineRenderNode[] = [];

  const flushUnmatchedOpen = () => {
    if (openMarkerIdx === null) return;
    out.push({ kind: "plain", value: "**" });
    out.push(...pendingBoldChildren);
    openMarkerIdx = null;
    pendingBoldChildren = [];
  };

  for (let i = 0; i < flat.length; i += 1) {
    const item = flat[i];
    if (item.kind === "newline") {
      flushUnmatchedOpen();
      out.push({ kind: "plain", value: "\n" });
      continue;
    }
    if (item.kind === "display" && !inlineDisplayMath) {
      flushUnmatchedOpen();
      out.push(item);
      continue;
    }
    if (item.kind === "bold_marker") {
      if (openMarkerIdx === null) {
        openMarkerIdx = i;
        pendingBoldChildren = [];
      } else if (pendingBoldChildren.length > 0) {
        out.push({ kind: "bold", children: pendingBoldChildren });
        openMarkerIdx = null;
        pendingBoldChildren = [];
      } else {
        // Adjacent `****`: treat previous as literal and keep current open or literal
        out.push({ kind: "plain", value: "**" });
        openMarkerIdx = i;
        pendingBoldChildren = [];
      }
      continue;
    }
    const node: InlineRenderNode = item;
    if (openMarkerIdx !== null) {
      pendingBoldChildren.push(node);
    } else {
      out.push(node);
    }
  }
  flushUnmatchedOpen();

  return out;
}

export interface InlineMathTextProps {
  text: string;
  /** Optional reader annotations in prose. Never applied inside TeX. */
  renderPlain?: (value: string) => ReactNode;
  className?: string;
  /** Render `$$...$$` display blocks inline (useful inside single-line truncated list rows). */
  inlineDisplayMath?: boolean;
}

/**
 * Lightweight, synchronous KaTeX renderer for short text, card previews,
 * quiz options, glossary definitions, and truncated lists that may contain
 * `$...$` or `$$...$$` math without pulling in full Markdown block layout.
 */
export const InlineMathText = memo(function InlineMathText({
  text,
  renderPlain,
  className = "",
  inlineDisplayMath = false,
}: InlineMathTextProps) {
  const nodes = useMemo(() => {
    const segs = splitMathSegments(normalizeChemProseAndMath(text || ""), inlineDisplayMath);
    return tokenizeBoldAcrossInlineMath(segs, inlineDisplayMath);
  }, [inlineDisplayMath, text]);

  const renderNode = (node: InlineRenderNode, key: string | number): ReactNode => {
    if (node.kind === "plain") {
      return <Fragment key={key}>{renderPlain ? renderPlain(node.value) : node.value}</Fragment>;
    }
    if (node.kind === "bold") {
      return (
        <strong key={key} className="font-semibold text-[var(--foreground)]">
          {node.children.map((child, cIdx) => renderNode(child, `${key}-${cIdx}`))}
        </strong>
      );
    }
    const isDisplay = node.kind === "display" && !inlineDisplayMath;
    const rendered = renderKatexTex(node.value, isDisplay);
    if (
      rendered.includes("katex-error") ||
      rendered.includes('mathcolor="#cc0000"') ||
      rendered.includes("color:#cc0000")
    ) {
      return (
        <MathErrorRescueCard
          key={key}
          tex={node.value}
          display={isDisplay}
        />
      );
    }
    if (isDisplay) {
      // KaTeX adds a display span. BlockFormula owns that exact scrollport.
      const display = rendered.match(/^<span class="katex-display">([\s\S]*)<\/span>$/);
      return <BlockFormula key={key} tex={node.value}
        dangerouslySetInnerHTML={{ __html: display?.[1] ?? rendered }} />;
    }
    return (
      <span
        key={key}
        className="inline-block align-baseline [&_.katex]:text-[1em]"
        dangerouslySetInnerHTML={{ __html: rendered }}
      />
    );
  };

  return (
    <span className={className || undefined}>
      {nodes.map((node, idx) => renderNode(node, idx))}
    </span>
  );
});
