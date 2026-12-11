"use client";

import { Fragment, memo, useMemo, type ReactNode } from "react";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface SlideRichMathTextProps {
  text: string;
  /** Optional slide-palette accent hex for explicit `**bold**` / `*italic*` / `` `code` `` runs. */
  accentHex?: string;
  /** True when the surrounding paragraph is already bold (disables automatic `Lead-in:` bolding). */
  baseBold?: boolean;
  /** Mirror `slide_scene.py` automatic `Lead-in:` prefix bolding when no explicit markup is present. */
  autoLeadIn?: boolean;
  /** `"slide"` keeps transparent inline code styling safe on both light & dark slide themes; `"ui"` uses theme tokens. */
  surface?: "slide" | "ui";
  className?: string;
}

const MASK_TOKEN_RE =
  /(`+)([^`\n]+?)\1|(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\\\n])+?(?<!\s)\$)/g;

const INLINE_EMPHASIS_RE =
  /(\*\*\*(?!\s)(?:(?!\*\*\*)[^\n])+?(?<!\s)\*\*\*|\*\*(?!\s)(?:(?!\*\*)[^\n])+?(?<!\s)\*\*|(?<!\*)\*(?!\s)(?:(?!\*)[^\n])+?(?<!\s)\*(?!\*)|\uE000C\d+\uE001)/g;

const NESTED_ITALIC_RE = /(?<!\*)\*(?!\s)(?:(?!\*)[^\n])+?(?<!\s)\*(?!\*)/g;
const NESTED_BOLD_RE = /\*\*(?!\s)(?:(?!\*\*)[^\n])+?(?<!\s)\*\*/g;
const ESCAPED_MD_RE = /\\([*`])/g;

const SENTINEL_SPLIT_RE = /(\uE000[CME]\d+\uE001)/g;
const CODE_SENTINEL_EXACT_RE = /^\uE000C(\d+)\uE001$/;
const MATH_SENTINEL_EXACT_RE = /^\uE000M(\d+)\uE001$/;
const ESCAPE_SENTINEL_EXACT_RE = /^\uE000E(\d+)\uE001$/;
const LEAD_IN_RE = /^([^:：\n]{2,32}[:：])\s+(.+)$/;

/** Guard against currency spans (`$100 to $50`, `预算$100实现$`, `$100—$`) swallowing real math or prose. */
function looksLikeCurrencySpan(inner: string): boolean {
  if (!/^\d/.test(inner)) return false;
  if (/[\\^_{}=<>|()[\]±×÷·+\-*/]/.test(inner)) return false;
  return (
    /\s/.test(inner) ||
    /[\u4e00-\u9fff—–:;?!，。、；：！？]/.test(inner) ||
    /,$/.test(inner)
  );
}

interface ParsedInlineSegment {
  kind: "text" | "bold" | "italic" | "bold_italic" | "code" | "lead_in";
  content: string;
}

interface ParsedSlideText {
  segments: ParsedInlineSegment[];
  codeTokens: string[];
  mathTokens: string[];
  escapeTokens: string[];
}

function parseSlideRichText(
  source: string,
  baseBold: boolean,
  autoLeadIn: boolean,
): ParsedSlideText {
  const codeTokens: string[] = [];
  const mathTokens: string[] = [];
  const escapeTokens: string[] = [];

  if (!source) {
    return { segments: [], codeTokens, mathTokens, escapeTokens };
  }

  // Pass 1: Scan and mask inline code spans and verified math spans.
  // When a `$...$` candidate is rejected as currency (e.g. `预算$100实现$x^*+y^*$`),
  // rewind `lastIndex` to `match.index + 1` so we skip ONLY the currency `$`
  // and never swallow the opening `$` of a subsequent math span.
  const maskedParts: string[] = [];
  let cursor = 0;
  MASK_TOKEN_RE.lastIndex = 0;
  let tokMatch: RegExpExecArray | null;
  while ((tokMatch = MASK_TOKEN_RE.exec(source)) !== null) {
    const full = tokMatch[0];
    const ticks = tokMatch[1];
    const codeInner = tokMatch[2];
    const mathToken = tokMatch[3];
    const start = tokMatch.index;

    if (ticks !== undefined && codeInner !== undefined) {
      if (start > cursor) maskedParts.push(source.slice(cursor, start));
      const idx = codeTokens.push(codeInner) - 1;
      maskedParts.push(`\uE000C${idx}\uE001`);
      cursor = start + full.length;
      continue;
    }

    if (mathToken !== undefined) {
      if (mathToken.startsWith("$") && !mathToken.startsWith("$$")) {
        const inner = mathToken.slice(1, -1).trim();
        const nextChar = source[start + full.length] ?? "";
        const currencyAfterDigit =
          /\d/.test(nextChar) && !/\\[a-zA-Z]+|[\^_]/.test(inner);
        if (!inner || currencyAfterDigit || looksLikeCurrencySpan(inner)) {
          maskedParts.push(source.slice(cursor, start + 1));
          cursor = start + 1;
          MASK_TOKEN_RE.lastIndex = start + 1;
          continue;
        }
      }
      if (start > cursor) maskedParts.push(source.slice(cursor, start));
      const idx = mathTokens.push(mathToken) - 1;
      maskedParts.push(`\uE000M${idx}\uE001`);
      cursor = start + full.length;
    }
  }
  if (cursor < source.length) {
    maskedParts.push(source.slice(cursor));
  }

  // Pass 1b: Mask backslash-escaped Markdown emphasis delimiters (`\*`, `` \` ``) outside code & math.
  const masked = maskedParts.join("").replace(ESCAPED_MD_RE, (_m, ch: string) => {
    const idx = escapeTokens.push(ch) - 1;
    return `\uE000E${idx}\uE001`;
  });

  // Pass 2: Tokenize explicit `***bold italic***`, `**bold**`, `*italic*`, and inline code.
  const segments: ParsedInlineSegment[] = [];
  let lastIndex = 0;
  let hasExplicitMarkup = false;
  INLINE_EMPHASIS_RE.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = INLINE_EMPHASIS_RE.exec(masked)) !== null) {
    hasExplicitMarkup = true;
    const tok = m[0];
    if (m.index > lastIndex) {
      segments.push({ kind: "text", content: masked.slice(lastIndex, m.index) });
    }
    if (tok.startsWith("***") && tok.endsWith("***") && tok.length > 6) {
      segments.push({ kind: "bold_italic", content: tok.slice(3, -3) });
    } else if (tok.startsWith("**") && tok.endsWith("**") && tok.length > 4) {
      segments.push({ kind: "bold", content: tok.slice(2, -2) });
    } else if (tok.startsWith("*") && tok.endsWith("*") && tok.length > 2) {
      segments.push({ kind: "italic", content: tok.slice(1, -1) });
    } else {
      const codeMatch = CODE_SENTINEL_EXACT_RE.exec(tok);
      if (codeMatch) {
        segments.push({ kind: "code", content: codeTokens[Number(codeMatch[1])] ?? "" });
      } else {
        segments.push({ kind: "text", content: tok });
      }
    }
    lastIndex = m.index + tok.length;
  }

  if (hasExplicitMarkup) {
    if (lastIndex < masked.length) {
      segments.push({ kind: "text", content: masked.slice(lastIndex) });
    }
    return { segments, codeTokens, mathTokens, escapeTokens };
  }

  // Pass 3: Automatic `Lead-in:` prefix bolding (matching `slide_scene.py`)
  if (autoLeadIn && !baseBold) {
    const leadMatch = LEAD_IN_RE.exec(masked);
    if (leadMatch) {
      return {
        segments: [
          { kind: "lead_in", content: leadMatch[1] },
          { kind: "text", content: ` ${leadMatch[2]}` },
        ],
        codeTokens,
        mathTokens,
        escapeTokens,
      };
    }
  }

  return {
    segments: [{ kind: "text", content: masked }],
    codeTokens,
    mathTokens,
    escapeTokens,
  };
}

function renderLeafFragment(
  fragment: string,
  codeTokens: string[],
  mathTokens: string[],
  escapeTokens: string[],
  codeClassName: string,
  codeStyle: { color?: string } | undefined,
  keyPrefix: string,
): ReactNode {
  if (!fragment) return null;
  const parts = fragment.includes("\uE000")
    ? fragment.split(SENTINEL_SPLIT_RE)
    : [fragment];

  return parts.map((part, pIdx) => {
    if (!part) return null;
    const codeMatch = CODE_SENTINEL_EXACT_RE.exec(part);
    if (codeMatch) {
      return (
        <code
          key={`${keyPrefix}-c-${pIdx}`}
          className={codeClassName}
          style={codeStyle}
        >
          {codeTokens[Number(codeMatch[1])] ?? ""}
        </code>
      );
    }
    const mathMatch = MATH_SENTINEL_EXACT_RE.exec(part);
    if (mathMatch) {
      return (
        <InlineMathText
          key={`${keyPrefix}-m-${pIdx}`}
          text={mathTokens[Number(mathMatch[1])] ?? ""}
          inlineDisplayMath
        />
      );
    }
    const escMatch = ESCAPE_SENTINEL_EXACT_RE.exec(part);
    if (escMatch) {
      return (
        <Fragment key={`${keyPrefix}-e-${pIdx}`}>
          {escapeTokens[Number(escMatch[1])] ?? ""}
        </Fragment>
      );
    }
    // Plain prose outside verified math spans: keep currency `$100` untouched,
    // and only delegate bare LaTeX prose without `$` to `InlineMathText`.
    if (!part.includes("$") && part.includes("\\")) {
      return (
        <InlineMathText
          key={`${keyPrefix}-p-${pIdx}`}
          text={part}
          inlineDisplayMath
        />
      );
    }
    const unescaped = part.includes("\\$") ? part.replace(/\\\$/g, "$") : part;
    return <Fragment key={`${keyPrefix}-t-${pIdx}`}>{unescaped}</Fragment>;
  });
}

function renderNestedInlineFragment(
  fragment: string,
  nestedKind: "italic" | "bold" | null,
  codeTokens: string[],
  mathTokens: string[],
  escapeTokens: string[],
  codeClassName: string,
  codeStyle: { color?: string } | undefined,
  keyPrefix: string,
): ReactNode {
  if (!fragment) return null;
  if (!nestedKind || !fragment.includes("*")) {
    return renderLeafFragment(
      fragment,
      codeTokens,
      mathTokens,
      escapeTokens,
      codeClassName,
      codeStyle,
      keyPrefix,
    );
  }
  const re = nestedKind === "italic" ? NESTED_ITALIC_RE : NESTED_BOLD_RE;
  const trimLen = nestedKind === "italic" ? 1 : 2;
  re.lastIndex = 0;
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let subIdx = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(fragment)) !== null) {
    if (m.index > cursor) {
      nodes.push(
        <Fragment key={`${keyPrefix}-pre-${subIdx}`}>
          {renderLeafFragment(
            fragment.slice(cursor, m.index),
            codeTokens,
            mathTokens,
            escapeTokens,
            codeClassName,
            codeStyle,
            `${keyPrefix}-pre-${subIdx}`,
          )}
        </Fragment>,
      );
    }
    const inner = m[0].slice(trimLen, -trimLen);
    const innerNodes = renderLeafFragment(
      inner,
      codeTokens,
      mathTokens,
      escapeTokens,
      codeClassName,
      codeStyle,
      `${keyPrefix}-in-${subIdx}`,
    );
    nodes.push(
      nestedKind === "italic" ? (
        <em key={`${keyPrefix}-em-${subIdx}`} className="italic">
          {innerNodes}
        </em>
      ) : (
        <strong key={`${keyPrefix}-st-${subIdx}`} className="font-bold">
          {innerNodes}
        </strong>
      ),
    );
    cursor = m.index + m[0].length;
    subIdx += 1;
  }
  if (nodes.length === 0) {
    return renderLeafFragment(
      fragment,
      codeTokens,
      mathTokens,
      escapeTokens,
      codeClassName,
      codeStyle,
      keyPrefix,
    );
  }
  if (cursor < fragment.length) {
    nodes.push(
      <Fragment key={`${keyPrefix}-post`}>
        {renderLeafFragment(
          fragment.slice(cursor),
          codeTokens,
          mathTokens,
          escapeTokens,
          codeClassName,
          codeStyle,
          `${keyPrefix}-post`,
        )}
      </Fragment>,
    );
  }
  return nodes;
}

/**
 * Lightweight slide text renderer that pairs Markdown inline emphasis
 * (`**bold**`, `*italic*`, `` `code` ``, nested bold/italic, and optional `Lead-in:`)
 * with full-stack synchronous KaTeX (`InlineMathText`) without leaking raw markers,
 * splitting math expressions containing `*` / `^` / `_`, or letting currency `$100`
 * swallow subsequent math spans.
 */
export const SlideRichMathText = memo(function SlideRichMathText({
  text,
  accentHex,
  baseBold = false,
  autoLeadIn = false,
  surface = "ui",
  className,
}: SlideRichMathTextProps) {
  const parsed = useMemo(
    () => parseSlideRichText(text || "", baseBold, autoLeadIn),
    [autoLeadIn, baseBold, text],
  );

  const emphasisStyle = accentHex ? { color: accentHex } : undefined;
  const codeClassName =
    surface === "slide"
      ? "px-0.5 font-mono text-[0.92em] font-semibold"
      : "rounded bg-muted px-1 py-0.5 font-mono text-[0.92em] font-semibold text-foreground";
  const codeStyle = surface === "slide" ? emphasisStyle : undefined;

  return (
    <span className={className || undefined}>
      {parsed.segments.map((seg, idx) => {
        if (seg.kind === "code") {
          return (
            <code key={idx} className={codeClassName} style={codeStyle}>
              {seg.content}
            </code>
          );
        }
        if (seg.kind === "lead_in") {
          return (
            <strong key={idx} className="font-bold">
              {renderNestedInlineFragment(
                seg.content,
                null,
                parsed.codeTokens,
                parsed.mathTokens,
                parsed.escapeTokens,
                codeClassName,
                codeStyle,
                `li-${idx}`,
              )}
            </strong>
          );
        }
        if (seg.kind === "bold") {
          return (
            <strong
              key={idx}
              className="font-bold"
              style={emphasisStyle}
            >
              {renderNestedInlineFragment(
                seg.content,
                "italic",
                parsed.codeTokens,
                parsed.mathTokens,
                parsed.escapeTokens,
                codeClassName,
                codeStyle,
                `b-${idx}`,
              )}
            </strong>
          );
        }
        if (seg.kind === "italic") {
          return (
            <em key={idx} className="italic" style={emphasisStyle}>
              {renderNestedInlineFragment(
                seg.content,
                "bold",
                parsed.codeTokens,
                parsed.mathTokens,
                parsed.escapeTokens,
                codeClassName,
                codeStyle,
                `i-${idx}`,
              )}
            </em>
          );
        }
        if (seg.kind === "bold_italic") {
          return (
            <strong
              key={idx}
              className="font-bold italic"
              style={emphasisStyle}
            >
              {renderNestedInlineFragment(
                seg.content,
                null,
                parsed.codeTokens,
                parsed.mathTokens,
                parsed.escapeTokens,
                codeClassName,
                codeStyle,
                `bi-${idx}`,
              )}
            </strong>
          );
        }
        return (
          <Fragment key={idx}>
            {renderNestedInlineFragment(
              seg.content,
              null,
              parsed.codeTokens,
              parsed.mathTokens,
              parsed.escapeTokens,
              codeClassName,
              codeStyle,
              `t-${idx}`,
            )}
          </Fragment>
        );
      })}
    </span>
  );
});

export default SlideRichMathText;
