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

function normalizeCrossSubjectInlineMath(raw: string): string {
  if (!raw.includes("$")) return raw;
  return raw
    .replace(SCI_INLINE_UNIT_RE, (_m, num: string, unit: string) => {
      const sep = unit === "°" ? "" : "\\,";
      return `$${num}${sep}${formatScientificUnitTex(unit)}$`;
    })
    .replace(NUMERIC_VAR_INLINE_RE, (_m, num: string, sym: string) => `$${num}\\,${sym}$`);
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
