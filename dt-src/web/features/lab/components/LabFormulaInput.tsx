"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Code2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/composer-keyboard";
import {
  sanitizeMathliveLatex,
  toMathliveSnippet,
  type MathInsertMode,
  type MathSymbolItem,
} from "@/lib/math-input";
import {
  MathVisualField,
  type MathVisualFieldHandle,
} from "@/components/common/math/MathVisualField";
import { labExprToLatex, mapLabParameterSymbols } from "@/features/lab/model/lab-math-format";
import type { MathLabParam } from "@/lib/math-lab-eval";
import { Tooltip } from "@/shared/ui/Tooltip";

const LazyMathSymbolPalette = dynamic(
  () => import("@/components/common/math/MathSymbolPalette"),
  { ssr: false },
);

export interface LabFormulaInputProps {
  value: string;
  parameters?: readonly MathLabParam[];
  onChange: (next: string) => void;
  onCommit?: () => void;
  placeholder?: string;
  ariaLabel: string;
  className?: string;
}

/**
 * Unified WYSIWYG formula input for Interactive Learning Lab 2.0.
 *
 * Uses Lucern's native `MathVisualField` + `Σ MathSymbolPalette` directly inside
 * a single warm-paper input shell so learners see & edit real typeset formulas
 * directly without staring at raw ASCII code + a duplicated preview box.
 * An optional `</>` toggle switches to raw LaTeX/expression source on demand.
 */
export function LabFormulaInput({
  value,
  parameters,
  onChange,
  onCommit,
  placeholder,
  ariaLabel,
  className = "",
}: LabFormulaInputProps) {
  const { t, i18n } = useTranslation();
  const isZh = String(i18n?.language || "zh").toLowerCase().startsWith("zh");
  const [sourceMode, setSourceMode] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const visualRef = useRef<MathVisualFieldHandle | null>(null);
  const sourceInputRef = useRef<HTMLInputElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  // Convert legacy plain algebra (e.g. `a * x^2 + b * x`, `sin(x)^2`) to clean LaTeX
  // for visual editing while keeping already-LaTeX values untouched.
  const visualValue = useMemo(() => {
    const trimmed = String(value ?? "");
    if (!trimmed.trim()) return "";
    const latex = /\\[A-Za-z]+/.test(trimmed) ? trimmed : labExprToLatex(trimmed);
    return mapLabParameterSymbols(latex, parameters, "display");
  }, [value, parameters]);

  useEffect(() => {
    if (!paletteOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node | null;
      const path = event.composedPath?.() ?? [];
      if (
        path.some(
          (n) =>
            n instanceof HTMLElement &&
            n.getAttribute("data-math-symbol-palette") === "true",
        )
      ) {
        return;
      }
      if (containerRef.current && target && containerRef.current.contains(target)) {
        return;
      }
      setPaletteOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [paletteOpen]);

  const handleVisualChange = useCallback(
    (nextLatex: string) => {
      onChange(mapLabParameterSymbols(sanitizeMathliveLatex(nextLatex), parameters, "source"));
    },
    [onChange, parameters],
  );

  const handleInsertSymbol = useCallback(
    (item: MathSymbolItem, options: { mode: MathInsertMode }) => {
      if (sourceMode) {
        const el = sourceInputRef.current;
        const snippet =
          options.mode === "unicode" && item.unicode ? item.unicode : item.latex || item.command;
        const start = el?.selectionStart ?? value.length;
        const end = el?.selectionEnd ?? start;
        const next = value.slice(0, start) + snippet + value.slice(end);
        onChange(next);
        requestAnimationFrame(() => {
          el?.focus();
          el?.setSelectionRange(start + snippet.length, start + snippet.length);
        });
        return;
      }
      if (options.mode === "unicode" && item.unicode) {
        visualRef.current?.insertSnippet(item.unicode);
        return;
      }
      visualRef.current?.insertSnippet(toMathliveSnippet(item));
    },
    [onChange, sourceMode, value],
  );

  const handleInsertRawLatex = useCallback(
    (latex: string) => {
      const clean = sanitizeMathliveLatex(latex);
      if (!clean) return;
      onChange(mapLabParameterSymbols(clean, parameters, "source"));
      visualRef.current?.setLatex(clean);
    },
    [onChange, parameters],
  );

  const handleSourceKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !isImeComposing(e)) {
      e.preventDefault();
      onCommit?.();
    }
  };

  return (
    <div
      ref={containerRef}
      data-testid="lab-formula-input"
      className={`relative flex min-h-[42px] min-w-0 flex-1 items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--card)] pr-1.5 transition-colors focus-within:border-[var(--primary)] ${className}`.trim()}
    >
      <div className="min-w-0 flex-1">
        {sourceMode ? (
          <input
            ref={sourceInputRef}
            type="text"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleSourceKeyDown}
            aria-label={ariaLabel}
            placeholder={placeholder}
            spellCheck={false}
            className="min-h-[38px] w-full bg-transparent px-2.5 py-1.5 font-mono text-[13px] text-[var(--foreground)] outline-none"
          />
        ) : (
          <MathVisualField
            ref={visualRef}
            compact
            autoFocus={false}
            value={visualValue}
            ariaLabel={ariaLabel}
            placeholder={placeholder}
            onChange={handleVisualChange}
            onCommit={() => onCommit?.()}
            onEscape={() => setPaletteOpen(false)}
          />
        )}
      </div>

      <div className="flex shrink-0 items-center gap-1">
        <Tooltip label={t("Insert formula or symbol")} suppressed={paletteOpen} side="top">
          <button
            ref={triggerRef}
            type="button"
            data-lab-formula-palette="true"
            aria-haspopup="dialog"
            aria-expanded={paletteOpen}
            aria-label={t("Insert formula or symbol")}
            onClick={() => setPaletteOpen((prev) => !prev)}
            className={`inline-flex h-7 min-w-[28px] items-center justify-center rounded-lg border px-1.5 font-serif text-[13px] font-semibold transition-colors ${
              paletteOpen
                ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                : "border-[var(--border)] bg-[var(--card)] text-[var(--primary)] hover:bg-[var(--accent)]"
            }`}
          >
            {"Σ"}
          </button>
        </Tooltip>

        <Tooltip
          label={
            isZh
              ? sourceMode
                ? "切换为可视化公式输入"
                : "切换为源码输入"
              : sourceMode
                ? "Switch to visual formula"
                : "Switch to source"
          }
          side="top"
        >
          <button
            type="button"
            data-lab-formula-source-toggle="true"
            aria-pressed={sourceMode}
            aria-label={isZh ? "切换源码/可视化公式输入" : t("Toggle raw LaTeX source")}
            onClick={() => setSourceMode((prev) => !prev)}
            className={`inline-flex h-7 min-w-[28px] items-center justify-center rounded-lg border px-1.5 text-[11px] transition-colors ${
              sourceMode
                ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }`}
          >
            <Code2 size={13} aria-hidden="true" />
          </button>
        </Tooltip>
      </div>

      {paletteOpen && (
        <LazyMathSymbolPalette
          placement="below"
          align="right"
          anchorRef={triggerRef}
          editTarget={
            visualValue
              ? { latex: visualValue, displayMode: false, start: 0, end: visualValue.length }
              : null
          }
          onInsert={handleInsertSymbol}
          onInsertRawLatex={handleInsertRawLatex}
          onClose={() => setPaletteOpen(false)}
        />
      )}
    </div>
  );
}
