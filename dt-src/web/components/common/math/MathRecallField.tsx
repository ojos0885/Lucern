"use client";

import { useRef, useState } from "react";
import { Sigma, Type } from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import {
  MathVisualField,
  type MathVisualFieldHandle,
} from "@/components/common/math/MathVisualField";

export interface MathRecallFieldProps {
  testId: string;
  value: string;
  disabled?: boolean;
  multiline?: boolean;
  defaultVisual?: boolean;
  placeholder?: string;
  onChange: (nextValue: string) => void;
  onSubmit?: () => void;
}

const QUICK_MATH_TEMPLATES: { id: string; label: string; snippet: string }[] = [
  { id: "frac", label: "a/b", snippet: "\\frac{#?}{#?}" },
  { id: "pow", label: "xⁿ", snippet: "#?^{#?}" },
  { id: "sqrt", label: "√x", snippet: "\\sqrt{#?}" },
  { id: "sub", label: "xₙ", snippet: "#?_{#?}" },
  { id: "int", label: "∫", snippet: "\\int_{#?}^{#?} #?" },
  { id: "xi", label: "ξ", snippet: "\\xi" },
  { id: "lambda", label: "λ", snippet: "\\lambda" },
  { id: "infty", label: "∞", snippet: "\\infty" },
];

function isJsdomEnv(): boolean {
  return typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent);
}

export function MathRecallField({
  testId,
  value,
  disabled = false,
  multiline = false,
  defaultVisual = true,
  placeholder,
  onChange,
  onSubmit,
}: MathRecallFieldProps) {
  const { t } = useTranslation();
  const visualRef = useRef<MathVisualFieldHandle | null>(null);
  const [visualMode, setVisualMode] = useState<boolean>(
    () => !isJsdomEnv() && defaultVisual,
  );

  const showVisual = visualMode && !disabled;

  return (
    <div className="min-w-0 flex-1 space-y-1.5" data-testid={`${testId}-container`}>
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1">
          {showVisual &&
            QUICK_MATH_TEMPLATES.map((tpl) => (
              <button
                key={tpl.id}
                type="button"
                data-testid={`${testId}-tpl-${tpl.id}`}
                disabled={disabled}
                onClick={() => visualRef.current?.insertSnippet(tpl.snippet)}
                className="inline-flex h-6 min-w-6 items-center justify-center rounded-md border border-border bg-muted/40 px-1.5 font-mono text-[11px] font-medium text-foreground transition-colors hover:border-primary/45 hover:bg-primary/10 disabled:opacity-45"
              >
                {tpl.label}
              </button>
            ))}
        </div>
        {!disabled && (
          <button
            type="button"
            data-testid={`${testId}-mode-toggle`}
            aria-pressed={visualMode}
            onClick={() => setVisualMode((v) => !v)}
            className={`inline-flex h-6 items-center gap-1 rounded-md border px-2 text-[10.5px] font-medium transition-colors ${
              visualMode
                ? "border-primary/40 bg-primary/10 text-primary"
                : "border-border bg-[var(--card)] text-muted-foreground hover:text-foreground"
            }`}
          >
            {visualMode ? (
              <>
                <Type size={11} aria-hidden="true" />
                <span>{t("closedLoop.mathInputTextMode")}</span>
              </>
            ) : (
              <>
                <Sigma size={11} aria-hidden="true" />
                <span>{t("closedLoop.mathInputVisualMode")}</span>
              </>
            )}
          </button>
        )}
      </div>

      {showVisual ? (
        <div data-testid={`${testId}-visual`}>
          <MathVisualField
            ref={visualRef}
            value={value}
            onChange={onChange}
            onCommit={() => onSubmit?.()}
            placeholder={placeholder}
          />
        </div>
      ) : multiline ? (
        <textarea
          aria-label={placeholder || t("Your answer")}
          data-testid={testId}
          rows={3}
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="block w-full resize-y rounded-lg border border-border bg-[var(--card)] p-2.5 text-sm text-foreground outline-none focus:border-primary disabled:opacity-65"
        />
      ) : (
        <input
          aria-label={placeholder || t("Your answer")}
          type="text"
          data-testid={testId}
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="w-full rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs text-foreground outline-none focus:border-primary disabled:opacity-65"
        />
      )}

      {!showVisual && value.trim() && /[\\$^_{}]/.test(value) && (
        <div
          data-testid={`${testId}-katex-preview`}
          className="rounded-md border border-border/70 bg-muted/25 px-2.5 py-1 text-xs"
        >
          <Markdown
            variant="compact"
            allowHtml={false}
            className="inline [&_p]:inline"
            content={
              value.includes("$") ||
              value.includes("\\(") ||
              value.includes("\\[") ||
              /\\begin\s*\{/.test(value)
                ? value
                : `$${value}$`
            }
          />
        </div>
      )}
    </div>
  );
}
