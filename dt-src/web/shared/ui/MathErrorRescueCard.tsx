"use client";

import { useEffect, useState } from "react";
import { Check, Copy } from "lucide-react";
import { useTranslation } from "react-i18next";
import { MathCopyButton } from "./MathCopyButton";

async function copyTexToClipboard(tex: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(tex);
      return true;
    }
  } catch {
    // Fallback below
  }
  try {
    const el = document.createElement("textarea");
    el.value = tex;
    el.setAttribute("readonly", "");
    el.style.position = "fixed";
    el.style.opacity = "0";
    document.body.appendChild(el);
    el.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(el);
    return ok;
  } catch {
    return false;
  }
}

/**
 * Layer 3 + Layer 4 bridge for formulas that KaTeX could not parse:
 *
 * 1. On mount, asynchronously loads our offline MathJax SVG rescue chunk ONLY
 *    for this failed node (zero bundle cost on normal pages).
 * 2. If MathJax cleanly renders the extended LaTeX (e.g. `physics` `\comm`,
 *    `\qty`, `amscd`, `enclose`, `empheq`), replaces the fallback seamlessly
 *    with crisp theme-colored SVG + hover `Copy LaTeX` button.
 * 3. If the TeX is genuinely broken or uses a non-web package like `tikzpicture`,
 *    stays in a calm warm-paper editorial source box (`dt-math-error`) with a
 *    1-click copy button — never harsh red alarm text.
 */
export function MathErrorRescueCard({
  tex,
  display = false,
}: {
  tex: string;
  display?: boolean;
}) {
  const { t } = useTranslation();
  const [svgHtml, setSvgHtml] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    setSvgHtml(null);
    if (!tex.trim()) return;

    void import("@/lib/mathjax-fallback")
      .then((mod) => {
        if (!active) return;
        const rescued = mod.renderMathJaxFallbackSvg(tex, display);
        if (
          rescued &&
          /^<svg[\s>]/i.test(rescued) &&
          !/<(?:script|foreignobject|iframe|object|embed|a)\b|javascript\s*:|\bon[a-z]+\s*=/i.test(
            rescued,
          )
        ) {
          setSvgHtml(rescued);
        }
      })
      .catch(() => {
        // Stay calmly on the Layer 3 warm-paper LaTeX source card
      });

    return () => {
      active = false;
    };
  }, [tex, display]);

  if (svgHtml) {
    if (display) {
      return (
        <span
          data-mathjax-rescued="true"
          data-tex={tex}
          data-math-display="true"
          className="dt-math-display dt-mathjax-rescued group relative my-2 block max-w-full"
        >
          <span
            role="group"
            tabIndex={0}
            aria-label={t("Scrollable formula")}
            className="block max-w-full overflow-x-auto overflow-y-hidden py-1 text-center text-[var(--foreground)] [&_svg]:inline-block [&_svg]:max-h-[260px] [&_svg]:align-middle"
            dangerouslySetInnerHTML={{ __html: svgHtml }}
          />
          <MathCopyButton tex={tex} />
        </span>
      );
    }

    return (
      <span
        data-mathjax-rescued="true"
        data-tex={tex}
        className="dt-mathjax-rescued inline-block align-middle text-[var(--foreground)] [&_svg]:inline-block [&_svg]:align-middle"
        dangerouslySetInnerHTML={{ __html: svgHtml }}
      />
    );
  }

  const handleCopy = async () => {
    const ok = await copyTexToClipboard(tex);
    if (!ok) return;
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  };

  if (display) {
    return (
      <span
        data-testid="math-graceful-fallback"
        data-math-display="true"
        data-tex={tex}
        className="dt-math-error my-2 block w-full overflow-hidden rounded-xl border border-border/90 bg-secondary/35 px-3 py-2.5 text-left"
      >
        <span className="mb-1.5 flex items-center justify-between gap-2">
          <span className="dt-math-error-badge inline-flex items-center rounded-md border border-border/80 bg-card px-1.5 py-0.5 text-[11px] font-medium text-[var(--muted-foreground)]">
            {t("Extended LaTeX source", { defaultValue: "扩展 LaTeX 源码" })}
          </span>
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="inline-flex min-h-6 items-center gap-1 rounded-md border border-border/80 bg-card px-2 py-0.5 text-[11px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/45 hover:text-[var(--primary)]"
          >
            {copied ? <Check size={11} aria-hidden="true" /> : <Copy size={11} aria-hidden="true" />}
            <span>{copied ? t("Formula copied") : t("Copy LaTeX")}</span>
          </button>
        </span>
        <code className="block max-w-full overflow-x-auto whitespace-pre font-mono text-[12px] leading-relaxed text-[var(--foreground)]">
          {tex}
        </code>
      </span>
    );
  }

  return (
    <span
      data-testid="math-graceful-fallback"
      data-tex={tex}
      className="dt-math-error inline-flex max-w-full flex-wrap items-center gap-1.5 rounded-md border border-border/85 bg-secondary/40 px-2 py-0.5 align-baseline text-[12px]"
    >
      <code className="max-w-full overflow-x-auto font-mono text-[11.5px] text-[var(--foreground)]">
        {tex}
      </code>
      <span className="dt-math-error-badge shrink-0 rounded border border-border/75 bg-card px-1 text-[11px] text-[var(--muted-foreground)]">
        {t("LaTeX source", { defaultValue: "LaTeX 源码" })}
      </span>
      <button
        type="button"
        onClick={() => void handleCopy()}
        aria-label={t("Copy LaTeX")}
        className="inline-flex min-h-6 shrink-0 items-center gap-0.5 rounded border border-border/75 bg-card px-1.5 py-px text-[11px] text-[var(--muted-foreground)] transition-colors hover:border-primary/45 hover:text-[var(--primary)]"
      >
        {copied ? <Check size={10} aria-hidden="true" /> : <Copy size={10} aria-hidden="true" />}
        <span>{copied ? t("Formula copied") : t("Copy")}</span>
      </button>
    </span>
  );
}
