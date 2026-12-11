"use client";

/**
 * Copy button for a rendered formula's TeX source.
 *
 * The learner reads `∫₀¹ x² dx` and wants the `\int_0^1 x^2\,dx` that produced
 * it — retyping a long integral or a matrix is not a realistic request. KaTeX
 * keeps the source in a hidden MathML annotation; `rehype-tex-source` moves it
 * onto the DOM node, and this button copies it.
 *
 * Failure is visible on purpose: clipboard access can be denied (permissions,
 * insecure context, remote desktop). Falling back to execCommand is tried
 * once, and if both fail the label says so instead of pretending it copied.
 */

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";

type CopyState = "idle" | "done" | "failed";

async function writeClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through to the legacy path
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    return ok;
  } catch {
    return false;
  }
}

export function MathCopyButton({
  tex,
  className = "",
  onExploreInLab,
}: {
  tex: string;
  className?: string;
  /** Optional pure callback supplied by host to open this formula in Learning Lab (no upward import). */
  onExploreInLab?: (tex: string) => void;
}) {
  const { t } = useTranslation();
  const [state, setState] = useState<CopyState>("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  async function handleCopy() {
    const ok = await writeClipboard(tex);
    setState(ok ? "done" : "failed");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), 1600);
  }

  const label =
    state === "done" ? t("Formula copied") : state === "failed" ? t("Formula copy failed") : t("Copy LaTeX");

  return (
    <span className="dt-math-copy-control inline-flex items-center gap-1">
      {onExploreInLab ? (
        <Tooltip label={t("lab.entry.exploreFormula")}>
          <button
            type="button"
            data-math-explore-lab
            aria-label={t("lab.entry.exploreFormulaAria", { formula: tex.slice(0, 60) })}
            onClick={() => onExploreInLab(tex)}
            className={`${className} inline-flex min-h-[26px] max-sm:min-h-[44px] items-center rounded-[var(--dt-radius-sm)] border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] px-2 text-xs leading-none text-[var(--dt-color-primary)] opacity-0 transition-opacity duration-short ease-standard group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] max-sm:opacity-100`}
          >
            {t("lab.entry.exploreShort")}
          </button>
        </Tooltip>
      ) : null}
      {/* Opacity is a hover affordance, never the only state signal: the label
          text changes on copy, and the button stays focusable with a visible
          focus ring. Touch screens (no hover) show it permanently. */}
      <Tooltip
        label={state === "failed" ? t("Clipboard access failed. Select the formula to copy it manually.") : t("Copy formula as LaTeX")}
      >
        <button
          type="button"
          data-math-copy
          data-math-copy-state={state}
          aria-label={t("Copy formula as LaTeX: {{formula}}", {formula: tex.slice(0, 60)})}
          onClick={handleCopy}
          className={`${className} inline-flex min-h-[26px] max-sm:min-h-[44px] items-center rounded-[var(--dt-radius-sm)] border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] px-2 text-[11px] leading-none text-[var(--dt-color-ink-2)] opacity-0 transition-opacity duration-short ease-standard group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] max-sm:opacity-100`}
        >
          {label}
        </button>
      </Tooltip>
    </span>
  );
}
