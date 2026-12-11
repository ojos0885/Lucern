"use client";

import { useMemo, useState } from "react";
import { katex, createKatexOptions, normalizeExtendedLatex } from "@/lib/katex-config";
import "katex/dist/katex.min.css";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Pencil,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { hasEquationTag } from "@/lib/rehype-tagged-math";
import {
  decoratePreviewLatex,
  extractMathExpressions,
  type ExtractedMathExpression,
} from "@/lib/math-input";

export interface ComposerMathPreviewProps {
  value: string;
  cursorPos?: number;
  onSelectRange?: (start: number, end: number) => void;
  /** Open a clicked formula pill directly inside the WYSIWYG visual editor. */
  onEditFormula?: (target: {
    latex: string;
    displayMode: boolean;
    start: number;
    end: number;
  }) => void;
  compact?: boolean;
}

function renderFormulaHtml(
  expr: ExtractedMathExpression,
  cursorPos?: number,
): {
  html: string;
  renderError: string | null;
} {
  const cleanTex = expr.tex.trim();
  if (!cleanTex) {
    return { html: "", renderError: expr.errorHint };
  }
  const relativeCaret =
    expr.isCurrent && cursorPos !== undefined
      ? cursorPos - expr.contentStart
      : undefined;
  const decoratedTex = decoratePreviewLatex(expr.tex, relativeCaret).trim();
  const numbered = hasEquationTag(cleanTex);

  let strictError: string | null = expr.errorHint;
  if (!strictError) {
    try {
      katex.renderToString(normalizeExtendedLatex(decoratedTex), createKatexOptions({
        displayMode: expr.displayMode || numbered,
        throwOnError: true,
        strict: "ignore",
      }));
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      strictError = msg
        .replace(/^KaTeX parse error:\s*/i, "")
        .split(" at position ")[0]
        .slice(0, 72);
    }
  }
  try {
    const html = katex.renderToString(normalizeExtendedLatex(decoratedTex), createKatexOptions({
      displayMode: numbered,
      throwOnError: false,
      strict: "ignore",
      output: "html",
    }));
    return { html, renderError: strictError };
  } catch {
    return { html: "", renderError: strictError ?? "Formula error" };
  }
}

export default function ComposerMathPreview({
  value,
  cursorPos,
  onSelectRange,
  onEditFormula,
  compact = false,
}: ComposerMathPreviewProps) {
  const { t } = useTranslation();
  const [collapsed, setCollapsed] = useState(false);

  const expressions = useMemo(
    () => extractMathExpressions(value, cursorPos ?? value.length),
    [value, cursorPos],
  );

  const rendered = useMemo(
    () =>
      expressions.map((expr) => ({
        expr,
        ...renderFormulaHtml(expr, cursorPos),
      })),
    [expressions, cursorPos],
  );

  if (rendered.length === 0) return null;

  const activeItem =
    rendered.find((item) => item.expr.isCurrent) ??
    rendered[rendered.length - 1];
  const firstError =
    activeItem?.renderError ??
    rendered.find((item) => item.renderError)?.renderError ??
    null;

  return (
    <div
      data-math-preview-strip="true"
      className={`${
        compact ? "mt-1.5 rounded-lg px-2.5 py-1.5" : "mx-3 mt-1 rounded-xl px-3 py-1.5"
      } border border-border/75 bg-transparent text-[12px]`}
    >
      <div className="flex h-6 items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="inline-flex shrink-0 items-center gap-1 font-medium text-[var(--foreground)]">
            <span className="font-serif text-[13px] text-[var(--primary)]">
              {"Σ"}
            </span>
            <span>{t("Formula preview")}</span>
            <span className="rounded-full bg-[var(--muted)] px-1.5 text-[10.5px] tabular-nums text-[var(--muted-foreground)]">
              {rendered.length}
            </span>
          </span>
          {firstError ? (
            <span
              role="status"
              data-math-preview-status="warning"
              className="inline-flex h-5 min-w-0 items-center gap-1 truncate rounded-md bg-[var(--warning-surface)] px-1.5 text-[11px] font-medium text-[var(--warning-foreground)]"
            >
              <AlertTriangle size={12} className="shrink-0 text-[var(--warning)]" />
              <span className="truncate">{t(firstError)}</span>
            </span>
          ) : (
            <span
              data-math-preview-status="ok"
              className="inline-flex h-5 items-center gap-1 text-[11px] text-[var(--success)]"
            >
              <CheckCircle2 size={12} className="shrink-0" />
              <span>{t("LaTeX ready")}</span>
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {onEditFormula && (
            <span className="hidden text-[10.5px] text-[var(--muted-foreground)] sm:inline">
              {t("Click formula to edit visually")}
            </span>
          )}
          <button
            type="button"
            onClick={() => setCollapsed((prev) => !prev)}
            aria-expanded={!collapsed}
            aria-label={
              collapsed ? t("Expand formula preview") : t("Collapse formula preview")
            }
            className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            {collapsed ? <ChevronDown size={13} /> : <ChevronUp size={13} />}
          </button>
        </div>
      </div>

      {!collapsed && (
        <div className="mt-1 flex min-h-[38px] items-center gap-1.5 overflow-x-auto pb-0.5">
          {rendered.map(({ expr, html, renderError }) => (
            <button
              key={expr.id}
              type="button"
              aria-label={expr.tex}
              data-math-preview-pill={expr.id}
              onClick={() => {
                if (onEditFormula) {
                  onEditFormula({
                    latex: expr.tex,
                    displayMode: expr.displayMode,
                    start: expr.start,
                    end: expr.end,
                  });
                } else {
                  onSelectRange?.(expr.start, expr.end);
                }
              }}
              className={`group inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-left transition-colors ${
                expr.isCurrent
                  ? "border-primary/50 bg-[var(--card)] ring-1 ring-primary/20"
                  : renderError
                    ? "border-warning/45 bg-[var(--card)]"
                    : "border-[var(--border)] bg-card/90 hover:border-primary/40"
              }`}
            >
              {expr.displayMode && (
                <span className="rounded bg-[var(--muted)] px-1 font-mono text-[9.5px] uppercase text-[var(--muted-foreground)]">
                  {"$$"}
                </span>
              )}
              {html ? (
                <span
                  className="text-[15.5px] leading-snug text-[var(--foreground)] [&_.katex]:text-[1.25em] [&_.katex-display]:!m-0 [&_.katex-display>.katex>.katex-html]:inline-flex [&_.katex-display>.katex>.katex-html]:gap-3 [&_.katex-display_.tag]:!static"
                  dangerouslySetInnerHTML={{ __html: html }}
                />
              ) : (
                <code className="font-mono text-[11.5px] text-[var(--muted-foreground)]">
                  {expr.tex}
                </code>
              )}
              {onEditFormula && (
                <Pencil
                  size={11}
                  aria-hidden="true"
                  className="shrink-0 text-[var(--muted-foreground)] opacity-60 transition-opacity group-hover:text-[var(--primary)] group-hover:opacity-100"
                />
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
