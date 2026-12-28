"use client";

import { useMemo, useState } from "react";
import { AlertCircle, Plus, Sliders, Trash2, Wand2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  compileSafeMathExprDetailed,
  extractPlottableExpression,
  type MathLabParam,
  type MathLabPayloadV2,
} from "@/lib/math-lab-eval";
import { LAB_COLOR_SLOTS } from "./MathLabPlotCard";
import { LabFormulaInput } from "./LabFormulaInput";
import { formatLabSymbolForInline } from "@/features/lab/model/lab-math-format";
import { InlineMathText } from "@/shared/ui/InlineMathText";

const RESERVED_COORDS = new Set(["x", "y", "t", "theta", "pi", "e", "tau"]);
const MAX_FUNCTIONS = 5;
const MAX_PARAMS = 6;

export interface MathExprEditorProps {
  payload: MathLabPayloadV2;
  onChange: (next: MathLabPayloadV2) => void;
}

export function MathExprEditor({ payload, onChange }: MathExprEditorProps) {
  const { t } = useTranslation();
  const [editingParamName, setEditingParamName] = useState<string | null>(null);

  const functions = useMemo(() => payload.functions ?? [], [payload.functions]);
  const params = useMemo(() => payload.params ?? [], [payload.params]);

  const diagnostics = useMemo(() => {
    const paramNames = new Set(params.map((p) => p.name));
    const perFn = functions.map((fn) =>
      compileSafeMathExprDetailed(extractPlottableExpression(fn.expr)),
    );
    const discoveredVars = new Set<string>();
    for (const res of perFn) {
      if (res.ok) {
        for (const v of res.freeVars) {
          if (!RESERVED_COORDS.has(v) && !paramNames.has(v)) {
            discoveredVars.add(v);
          }
        }
      }
    }
    const anyAmbiguousLog = perFn.some((res) => res.ok && res.usesAmbiguousLog);

    return {
      perFn,
      discoveredVars: Array.from(discoveredVars),
      anyAmbiguousLog,
    };
  }, [functions, params]);

  const updateFunctionExpr = (idx: number, expr: string) => {
    const nextFns = functions.map((fn, i) =>
      i === idx ? { ...fn, expr, label: `f_${i + 1}(x) = ${expr}` } : fn,
    );
    onChange({ ...payload, functions: nextFns });
  };

  const addFunction = () => {
    if (functions.length >= MAX_FUNCTIONS) return;
    const slot = LAB_COLOR_SLOTS[functions.length % LAB_COLOR_SLOTS.length];
    const nextFns = [
      ...functions,
      {
        expr: "\\cos(x)",
        label: `$f_${functions.length + 1}(x) = \\cos(x)$`,
        color: slot.key,
      },
    ];
    onChange({ ...payload, functions: nextFns });
  };

  const removeFunction = (idx: number) => {
    if (
      functions.length <= 1 &&
      !(payload.parametric?.length || payload.polar?.length || payload.matrix?.enabled)
    ) {
      return;
    }
    const nextFns = functions.filter((_, i) => i !== idx);
    onChange({ ...payload, functions: nextFns });
  };

  const addSliderForVar = (varName: string) => {
    if (params.length >= MAX_PARAMS) return;
    if (params.some((p) => p.name === varName)) return;
    const nextParam: MathLabParam = {
      name: varName,
      label: varName,
      min: -5,
      max: 5,
      step: 0.1,
      initial: 1,
    };
    onChange({ ...payload, params: [...params, nextParam] });
  };

  const updateParamBounds = (
    name: string,
    patch: Partial<Pick<MathLabParam, "min" | "max" | "step">>,
  ) => {
    const nextParams = params.map((p) => {
      if (p.name !== name) return p;
      const min = patch.min !== undefined && Number.isFinite(patch.min) ? patch.min : p.min;
      const max = patch.max !== undefined && Number.isFinite(patch.max) ? patch.max : p.max;
      const safeMax = max > min ? max : min + 1;
      const step =
        patch.step !== undefined && Number.isFinite(patch.step) && patch.step > 0
          ? patch.step
          : p.step;
      const initial = Math.min(safeMax, Math.max(min, p.initial));
      return { ...p, min, max: safeMax, step, initial };
    });
    onChange({ ...payload, params: nextParams });
  };

  const removeParam = (name: string) => {
    onChange({ ...payload, params: params.filter((p) => p.name !== name) });
    if (editingParamName === name) setEditingParamName(null);
  };

  return (
    <div className="min-w-0 space-y-3 p-3" data-lab-editor="">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-semibold text-[var(--foreground)]">
          {t("lab.math.expressionsHeading")}
        </span>
        <button
          type="button"
          onClick={addFunction}
          disabled={functions.length >= MAX_FUNCTIONS}
          className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)] disabled:opacity-50"
        >
          <Plus size={14} aria-hidden="true" />
          <span>{t("lab.math.addCurve")}</span>
        </button>
      </div>

      {/* Unified WYSIWYG Formula Rows (single box: MathVisualField + Σ palette + optional source toggle) */}
      <div className="space-y-2">
        {functions.map((fn, idx) => {
          const diag = diagnostics.perFn[idx];
          const hasErr = diag && !diag.ok;
          return (
            <div key={`expr-row-${idx}`} className="space-y-1.5">
              <div className="flex items-center gap-2">
                <span className="shrink-0 text-sm font-medium text-[var(--muted-foreground)]">
                  <InlineMathText text={`$f_${idx + 1}(x) =$`} />
                </span>
                <LabFormulaInput
                  value={fn.expr}
                  parameters={params}
                  onChange={(next) => updateFunctionExpr(idx, next)}
                  ariaLabel={t("lab.math.exprInputAria", { index: idx + 1 })}
                  placeholder={t("lab.math.exprPlaceholder")}
                />
                {functions.length > 1 && (
                  <button
                    type="button"
                    onClick={() => removeFunction(idx)}
                    aria-label={t("lab.math.removeCurve")}
                    className="inline-flex min-h-[38px] min-w-[38px] shrink-0 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--danger-text)]"
                  >
                    <Trash2 size={14} aria-hidden="true" />
                  </button>
                )}
              </div>

              {/* Structured learner-friendly diagnostic (zero raw JS errors) */}
              {hasErr && (
                <div
                  role="status"
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--danger-text)] bg-[var(--background)] px-2.5 py-1.5 text-xs text-[var(--danger-text)]"
                >
                  <span className="inline-flex items-center gap-1.5">
                    <AlertCircle size={14} aria-hidden="true" className="shrink-0" />
                    <span>
                      {t(diag.error.i18nKey, {
                        ...(diag.error.params ?? {}),
                        defaultValue: diag.error.message,
                      })}
                    </span>
                  </span>
                  {diag.error.quickFix && (
                    <button
                      type="button"
                      onClick={() => updateFunctionExpr(idx, diag.error.quickFix!.replacement)}
                      className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)]"
                    >
                      <Wand2 size={12} aria-hidden="true" />
                      <span>{t(diag.error.quickFix.labelKey)}</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* D-LAB-1 quiet hint when single-arg log() is used */}
      {diagnostics.anyAmbiguousLog && (
        <p className="text-xs text-[var(--muted-foreground)]">
          {t("lab.math.logSemanticsHint")}
        </p>
      )}

      {/* Automatic free-variable discovery -> 1-click "+ Add slider k" */}
      {diagnostics.discoveredVars.length > 0 && params.length < MAX_PARAMS && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-2 text-xs">
          <span className="text-[var(--muted-foreground)]">
            {t("lab.math.freeVarsDetected")}
          </span>
          {diagnostics.discoveredVars.map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => addSliderForVar(v)}
              className="inline-flex min-h-[32px] items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--card)] px-2.5 py-0.5 font-mono text-xs font-semibold text-[var(--primary)] hover:bg-[var(--accent)]"
            >
              <Plus size={12} aria-hidden="true" />
              <span>{t("lab.math.addSliderVar", { name: v })}</span>
            </button>
          ))}
        </div>
      )}

      {/* Inline slider range editors ([min, max, step]) */}
      {params.length > 0 && (
        <div className="space-y-1.5 border-t border-[var(--border)] pt-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-xs text-[var(--muted-foreground)]">
              <Sliders size={12} aria-hidden="true" />
              {t("lab.math.sliderRanges")}
            </span>
            {params.map((p) => (
              <button
                key={p.name}
                type="button"
                onClick={() =>
                  setEditingParamName(editingParamName === p.name ? null : p.name)
                }
                aria-expanded={editingParamName === p.name}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-xs text-[var(--foreground)] hover:bg-[var(--accent)]"
              >
                <InlineMathText text={formatLabSymbolForInline(p.label, p.name)} />
                <span className="font-mono tabular-nums text-[var(--muted-foreground)]">
                  {`[${p.min}, ${p.max}]`}
                </span>
              </button>
            ))}
          </div>

          {editingParamName &&
            params
              .filter((p) => p.name === editingParamName)
              .map((p) => (
                <div
                  key={`edit-${p.name}`}
                  className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] p-2 text-xs"
                >
                  <label className="inline-flex items-center gap-1">
                    <span className="text-[var(--muted-foreground)]">{t("lab.math.boundMin")}</span>
                    <input
                      type="number"
                      step="any"
                      value={p.min}
                      onChange={(e) =>
                        updateParamBounds(p.name, { min: Number(e.target.value) })
                      }
                      className="w-20 rounded border border-[var(--border)] bg-[var(--card)] px-2 py-1 font-mono tabular-nums text-xs"
                    />
                  </label>
                  <label className="inline-flex items-center gap-1">
                    <span className="text-[var(--muted-foreground)]">{t("lab.math.boundMax")}</span>
                    <input
                      type="number"
                      step="any"
                      value={p.max}
                      onChange={(e) =>
                        updateParamBounds(p.name, { max: Number(e.target.value) })
                      }
                      className="w-20 rounded border border-[var(--border)] bg-[var(--card)] px-2 py-1 font-mono tabular-nums text-xs"
                    />
                  </label>
                  <label className="inline-flex items-center gap-1">
                    <span className="text-[var(--muted-foreground)]">{t("lab.math.boundStep")}</span>
                    <input
                      type="number"
                      step="any"
                      min="0.001"
                      value={p.step}
                      onChange={(e) =>
                        updateParamBounds(p.name, { step: Number(e.target.value) })
                      }
                      className="w-20 rounded border border-[var(--border)] bg-[var(--card)] px-2 py-1 font-mono tabular-nums text-xs"
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => removeParam(p.name)}
                    className="ml-auto inline-flex items-center gap-1 rounded border border-[var(--border)] px-2 py-1 text-xs text-[var(--danger-text)] hover:bg-[var(--accent)]"
                  >
                    <Trash2 size={12} aria-hidden="true" />
                    <span>{t("lab.math.removeSlider")}</span>
                  </button>
                </div>
              ))}
        </div>
      )}
    </div>
  );
}
