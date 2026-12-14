"use client";

import "katex/dist/katex.min.css";
import { memo, useMemo } from "react";
import { InlineMathText, renderKatexTex } from "@/shared/ui/InlineMathText";

export interface InlineMathFormulaProps {
  text: string;
  className?: string;
}

/**
 * Renders mixed prose + `$...$` / `$$...$$` math cleanly via KaTeX with zero raw `$` leak.
 */
export const InlineMathFormula = memo(function InlineMathFormula({
  text,
  className,
}: InlineMathFormulaProps) {
  if (!text) return null;
  return (
    <InlineMathText
      text={text}
      className={className}
      inlineDisplayMath
    />
  );
});

function stripOuterDelimiters(raw: string): string {
  return raw
    .trim()
    .replace(/^\$\$([\s\S]+)\$\$$/, "$1")
    .replace(/^\$([\s\S]+)\$$/, "$1")
    .replace(/^\\\[([\s\S]+)\\\]$/, "$1")
    .replace(/^\\\(([\s\S]+)\\\)$/, "$1")
    .trim();
}

export interface PureTexFormulaProps {
  latex: string;
  className?: string;
  displayMode?: boolean;
}

/**
 * Renders pure LaTeX expressions (e.g. FormulaItem.latex, conditionBadge.latex)
 * synchronously via KaTeX without leaking outer `$` delimiters.
 */
export const PureTexFormula = memo(function PureTexFormula({
  latex,
  className,
  displayMode = false,
}: PureTexFormulaProps) {
  const cleaned = useMemo(() => stripOuterDelimiters(latex || ""), [latex]);
  const renderedHtml = useMemo(
    () => (cleaned ? renderKatexTex(cleaned, displayMode) : ""),
    [cleaned, displayMode],
  );

  if (!cleaned) return null;

  const isFailed =
    !renderedHtml ||
    renderedHtml === cleaned ||
    renderedHtml.includes("katex-error") ||
    renderedHtml.includes('mathcolor="#cc0000"') ||
    renderedHtml.includes("color:#cc0000");

  if (isFailed) {
    return (
      <code className={className ? `ks-formula-fallback ${className}` : "ks-formula-fallback"}>
        {cleaned}
      </code>
    );
  }

  return (
    <span
      className={className}
      dangerouslySetInnerHTML={{ __html: renderedHtml }}
    />
  );
});
