"use client";

import "katex/dist/katex.min.css";
import { memo, useMemo } from "react";
import { InlineMathText, renderKatexTex } from "@/shared/ui/InlineMathText";

export interface InlineMathFormulaProps {
  text: string;
  className?: string;
}

const SCI_INLINE_UNIT_RE =
  /(?<!\\)(?<!\$)\$(-?\d+(?:\.\d+)?)\s+(nm|μm|um|mm|cm|dm|km|m|kg|g|mg|μg|ug|s|ms|μs|us|ns|h|hr|min|K|℃|°C|°F|°|N|J|kJ|MJ|cal|kcal|W|kW|MW|V|mV|kV|A|mA|μA|Pa|hPa|kPa|MPa|GPa|atm|bar|mmHg|Hz|kHz|MHz|GHz|mol|mmol|L|mL|μL|eV|keV|MeV|GeV|Ω|kΩ|MΩ|bp|kb|Mb|Gb|Da|kDa|dB|rpm|rad|sr|T|Wb|H|F|C|S|B|KB|MB|GB|TB|ATP)\$(?!\$)(?!\d)/g;

const NUMERIC_VAR_INLINE_RE =
  /(?<!\\)(?<!\$)\$(-?\d+(?:\.\d+)?)\s+([a-zA-Z])\$(?!\$)(?!\d)/g;

function formatScientificUnitTex(unit: string): string {
  if (unit === "℃" || unit === "°C") return "^{\\circ}\\text{C}";
  if (unit === "°F") return "^{\\circ}\\text{F}";
  if (unit === "°") return "^{\\circ}";
  if (unit === "Ω") return "\\Omega";
  if (unit === "kΩ") return "\\text{k}\\Omega";
  if (unit === "MΩ") return "\\text{M}\\Omega";
  if (unit.startsWith("μ")) return `\\mu\\text{${unit.slice(1)}}`;
  return `\\text{${unit}}`;
}

const BARE_SUB_SUP_TOKEN_RE =
  /(?<![A-Za-z0-9_\\$])([A-Za-z](?:_(?:\{[A-Za-z0-9+\-,λμθαβγ]+\}|[A-Za-z0-9])(?:\^(?:\{[A-Za-z0-9+\-]+\}|[A-Za-z0-9]))?|\^(?:\{[A-Za-z0-9+\-]+\}|[A-Za-z0-9]))(?:\([A-Za-z0-9λμθαβγ,\s+\-]+\))?|\d+\^(?:\{[A-Za-z0-9+\-]+\}|[A-Za-z0-9]))(?![A-Za-z0-9_\\$])/g;

const GREEK_TO_TEX: Record<string, string> = {
  λ: "\\lambda",
  μ: "\\mu",
  θ: "\\theta",
  α: "\\alpha",
  β: "\\beta",
  γ: "\\gamma",
};

function wrapBareSheetMathTokens(plainSegment: string): string {
  if (!/[_^]/.test(plainSegment)) return plainSegment;
  return plainSegment.replace(BARE_SUB_SUP_TOKEN_RE, (tok) => {
    const tex = tok.replace(/[λμθαβγ]/g, (g) => GREEK_TO_TEX[g] ?? g);
    return `$${tex}$`;
  });
}

function normalizeCrossSubjectInlineMath(raw: string): string {
  const withUnits = raw.includes("$")
    ? raw
        .replace(SCI_INLINE_UNIT_RE, (_m, num: string, unit: string) => {
          const sep = unit === "°" ? "" : "\\,";
          return `$${num}${sep}${formatScientificUnitTex(unit)}$`;
        })
        .replace(NUMERIC_VAR_INLINE_RE, (_m, num: string, sym: string) => `$${num}\\,${sym}$`)
    : raw;
  if (!/[_^]/.test(withUnits)) return withUnits;
  // Only wrap bare math tokens outside already-delimited $...$ / $$...$$ spans
  const parts = withUnits.split(/(\$\$[\s\S]+?\$\$|\$(?!\s)(?:\\.|[^$\n])+?(?<!\s)\$)/g);
  return parts
    .map((part, idx) => (idx % 2 === 1 ? part : wrapBareSheetMathTokens(part)))
    .join("");
}

export function stripOuterMathDelimiters(raw: string): string {
  return raw
    .trim()
    .replace(/^\$\$([\s\S]+)\$\$$/, "$1")
    .replace(/^\$([\s\S]+)\$$/, "$1")
    .replace(/^\\\[([\s\S]+)\\\]$/, "$1")
    .replace(/^\\\(([\s\S]+)\\\)$/, "$1")
    .trim();
}

/**
 * Renders mixed prose + `$...$` / `$$...$$` math cleanly via KaTeX with zero raw `$` leak.
 */
export const InlineMathFormula = memo(function InlineMathFormula({
  text,
  className,
}: InlineMathFormulaProps) {
  const normalized = useMemo(
    () => (text ? normalizeCrossSubjectInlineMath(text) : ""),
    [text],
  );
  if (!normalized) return null;
  return (
    <InlineMathText
      text={normalized}
      className={className}
      inlineDisplayMath
    />
  );
});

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
  const cleaned = useMemo(() => stripOuterMathDelimiters(latex || ""), [latex]);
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
