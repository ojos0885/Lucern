"use client";

import { memo, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { renderKatexTex } from "@/shared/ui/InlineMathText";
import { MathCopyButton } from "@/shared/ui/MathCopyButton";
import { MathErrorRescueCard } from "@/shared/ui/MathErrorRescueCard";

export interface LabMathFormulaProps {
  /** Raw LaTeX source (with or without outer `$` / `$$` delimiters). */
  tex: string;
  /** Render as centered display equation with horizontal scroll & Copy LaTeX button. */
  display?: boolean;
  /** Show hover Copy LaTeX action on display equations (default: true). */
  copyable?: boolean;
  className?: string;
}

function stripDelimiters(raw: string): string {
  return raw
    .trim()
    .replace(/^\$\$([\s\S]+)\$\$$/, "$1")
    .replace(/^\$([\s\S]+)\$$/, "$1")
    .replace(/^\\\[([\s\S]+)\\\]$/, "$1")
    .replace(/^\\\(([\s\S]+)\\\)$/, "$1")
    .trim();
}

/**
 * 4-layer academic formula renderer for Interactive Learning Lab 2.0:
 * - Layer 1: Synchronous KaTeX via `renderKatexTex` (`katex.min.css` + `mhchem` + curated macros + `trust: false`).
 * - Layer 3 & 4: Automatic graceful degradation into `MathErrorRescueCard` (warm-paper source card + lazy offline MathJax SVG).
 * - Display layout: Scrollable `.dt-math-display` container with hover `MathCopyButton` and zero CLS flicker.
 */
export const LabMathFormula = memo(function LabMathFormula({
  tex,
  display = false,
  copyable = true,
  className = "",
}: LabMathFormulaProps) {
  const { t } = useTranslation();
  const cleaned = useMemo(() => stripDelimiters(tex || ""), [tex]);
  const rendered = useMemo(
    () => (cleaned ? renderKatexTex(cleaned, display) : ""),
    [cleaned, display],
  );

  if (!cleaned) return null;

  const hasError =
    !rendered ||
    rendered.includes("katex-error") ||
    rendered.includes('mathcolor="#cc0000"') ||
    rendered.includes("color:#cc0000");

  if (hasError) {
    return <MathErrorRescueCard tex={cleaned} display={display} />;
  }

  if (display) {
    return (
      <div
        data-testid="lab-math-display"
        data-tex={cleaned}
        className={`dt-math-display group relative max-w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[var(--foreground)] ${className}`.trim()}
      >
        <div
          role="group"
          tabIndex={0}
          aria-label={t("Scrollable formula")}
          className="block max-w-full overflow-x-auto overflow-y-hidden py-0.5 text-center [&_.katex-display]:!my-0"
          dangerouslySetInnerHTML={{ __html: rendered }}
        />
        {copyable ? <MathCopyButton tex={cleaned} /> : null}
      </div>
    );
  }

  return (
    <span
      data-tex={cleaned}
      className={`inline-block align-baseline [&_.katex]:text-[1em] ${className}`.trim()}
      dangerouslySetInnerHTML={{ __html: rendered }}
    />
  );
});
LabMathFormula.displayName = "LabMathFormula";
