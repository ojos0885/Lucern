"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Cpu,
  GitBranch,
  MessageSquarePlus,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/composer-keyboard";
import {
  getPyodideKernelState,
  runPyodideCode,
} from "@/lib/pyodide-runtime";
import {
  buildReactiveNotebookFollowupPrompt,
  compileReactiveNotebook,
  evaluateCompiledNotebook,
  type ReactiveNotebookCell,
  type ReactiveNotebookPayload,
} from "@/lib/reactive-notebook-runtime";
import { dispatchLabSocraticFollowup } from "@/features/lab/model/lab-followup";
import {
  formatLabLegendForInline,
  formatLabSymbolForInline,
  formatLabVarLatex,
  labExprToLatex,
} from "@/features/lab/model/lab-math-format";
import { LabMathFormula } from "@/features/lab/components/LabMathFormula";
import { LabFormulaInput } from "@/features/lab/components/LabFormulaInput";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import "@/components/visualize/svg-theme.css";
import "@/features/lab/lab.css";

const LAB_COPY = {
  zh: {
    defaultTitle: "响应式 STEM 实验台",
    dagBadge: (count: number) => `参数实时联动（${count} 单元 · 离线即时重算）`,
    resetBtn: "重置参数",
    askBtn: "带实验结果追问",
    invalidConfig: "无效的响应式 STEM 实验台配置。",
    cycleWarning: (chain: string) => `检测到循环依赖（${chain}），请调整公式以解除环路。`,
    addCell: "添加单元",
    runPyCell: "运行 Python 单元",
    runningPy: "运行中…",
    pyHint: "冷态须手动启动；内核预热后滑块变动将按 350ms 防抖自动重算",
    newCellTitle: (idx: number) => `推导单元 ${idx}`,
    removeCellAria: "删除单元",
    outputVarAria: "输出变量名",
    cellExprAria: "单元表达式",
    modeFormula: "公式",
    modePython: "Python",
    editFormula: "编辑公式",
    doneEdit: "完成",
  },
  en: {
    defaultTitle: "Reactive STEM Notebook",
    dagBadge: (count: number) => `Live Formula Sync (${count} cells · instant offline)`,
    resetBtn: "Reset",
    askBtn: "Ask Tutor",
    invalidConfig: "Invalid Reactive STEM Notebook configuration.",
    cycleWarning: (chain: string) => `Dependency cycle detected (${chain}). Adjust expressions to break the loop.`,
    addCell: "Add Cell",
    runPyCell: "Run Python Cell",
    runningPy: "Running…",
    pyHint: "Manual click starts cold Pyodide kernel; once warm, slider drags debounce at 350ms",
    newCellTitle: (idx: number) => `Cell ${idx}`,
    removeCellAria: "Remove cell",
    outputVarAria: "Output variable name",
    cellExprAria: "Cell expression",
    modeFormula: "Formula",
    modePython: "Python",
    editFormula: "Edit",
    doneEdit: "Done",
  },
} as const;

function MiniSeriesChart({
  points,
  label,
}: {
  points: Array<{ x: number; y: number }>;
  label?: string;
}) {
  if (points.length < 2) return null;
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const spanX = maxX - minX || 1;
  const spanY = maxY - minY || 1;

  const w = 340;
  const h = 96;
  const padX = 12;
  const padY = 12;

  // Break polylines at vertical asymptote jumps (> 1.5 * spanY)
  const segments: string[][] = [[]];
  let prevY: number | null = null;
  for (const pt of points) {
    if (prevY !== null && Math.abs(pt.y - prevY) > spanY * 0.95) {
      if (segments[segments.length - 1].length > 0) segments.push([]);
    }
    const px = padX + ((pt.x - minX) / spanX) * (w - padX * 2);
    const py = h - padY - ((pt.y - minY) / spanY) * (h - padY * 2);
    segments[segments.length - 1].push(`${px.toFixed(1)},${py.toFixed(1)}`);
    prevY = pt.y;
  }

  return (
    <div className="mt-2.5 rounded-lg border border-[var(--border)] bg-[var(--background)] p-2">
      <div className="mb-1 flex items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
        <span className="truncate">
          <InlineMathText text={formatLabLegendForInline(label || "Reactive Curve")} inlineDisplayMath />
        </span>
        <span className="shrink-0 tabular-nums">
          <InlineMathText text={`$y \\in [${minY.toFixed(2)},\\, ${maxY.toFixed(2)}]$`} inlineDisplayMath />
        </span>
      </div>
      <div className="dt-svg-root">
        <svg
          viewBox={`0 0 ${w} ${h}`}
          role="img"
          aria-label={label || "Reactive curve chart"}
          className="h-[88px] w-full"
        >
          <g className="c-blue">
            {segments
              .filter((s) => s.length >= 2)
              .map((seg, i) => (
                <polyline
                  key={i}
                  points={seg.join(" ")}
                  className="dt-lab-curve"
                  strokeWidth={2.2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              ))}
          </g>
        </svg>
      </div>
    </div>
  );
}

export default function ReactiveNotebookLab({
  payload,
  title,
  editable = false,
  hideFollowupButton = false,
  hideResetButton = false,
  embeddedInShell = false,
  resetNonce = 0,
  onPayloadChange,
  onFollowup,
}: {
  payload: ReactiveNotebookPayload | null | undefined;
  title?: string;
  editable?: boolean;
  hideFollowupButton?: boolean;
  hideResetButton?: boolean;
  embeddedInShell?: boolean;
  resetNonce?: number;
  onPayloadChange?: (next: ReactiveNotebookPayload) => void;
  onFollowup?: (summaryLines: string[], promptText: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const isZh = String(i18n?.language || "zh").toLowerCase().startsWith("zh");
  const copy = LAB_COPY[isZh ? "zh" : "en"];

  const valid = Boolean(
    payload &&
      Array.isArray(payload.controls) &&
      Array.isArray(payload.cells) &&
      payload.cells.length > 0,
  );

  // Key overrides by payload fingerprint so switching presets NEVER carries stale slider values
  const payloadKey = useMemo(
    () =>
      payload
        ? `${payload.title ?? ""}|${payload.controls.map((c) => `${c.name}:${c.initial}`).join(",")}`
        : "",
    [payload],
  );

  const stateKey = `${payloadKey}#${resetNonce}`;

  const [overrideState, setOverrideState] = useState<{
    key: string;
    values: Record<string, number>;
  }>({ key: "", values: {} });

  const values = useMemo(() => {
    const base: Record<string, number> = {};
    for (const c of payload?.controls ?? []) {
      base[c.name] = c.initial;
    }
    if (overrideState.key === stateKey) {
      Object.assign(base, overrideState.values);
    }
    return base;
  }, [payload, overrideState, stateKey]);

  const setControlValue = useCallback(
    (name: string, nextVal: number) => {
      setOverrideState((prev) => ({
        key: stateKey,
        values: {
          ...(prev.key === stateKey ? prev.values : {}),
          [name]: nextVal,
        },
      }));
    },
    [stateKey],
  );

  // Optional Pyodide hybrid cell outputs (D-LAB-2: manual cold start, warm 350ms debounced latest-wins)
  const [pyOutputs, setPyOutputs] = useState<
    Record<string, { value?: number; error?: string; busy?: boolean }>
  >({});
  const [editingCellId, setEditingCellId] = useState<string | null>(null);
  const latestRunTokenRef = useRef<Record<string, number>>({});

  // Stage 1: Compile reactive dependency graph ONCE per payload topology/formula change (0 recompiles on slider drag!)
  const compiled = useMemo(() => {
    if (!valid || !payload) return null;
    return compileReactiveNotebook(payload);
  }, [payload, valid]);

  // Stage 2: Instant 0ms evaluation on slider values
  const evaluation = useMemo(() => {
    if (!compiled) return null;
    return evaluateCompiledNotebook(compiled, values, pyOutputs);
  }, [compiled, values, pyOutputs]);

  const runHybridPyodideCell = useCallback(
    async (cell: ReactiveNotebookCell, envSnapshot: Readonly<Record<string, number>>) => {
      const token = (latestRunTokenRef.current[cell.id] ?? 0) + 1;
      latestRunTokenRef.current[cell.id] = token;
      setPyOutputs((prev) => ({
        ...prev,
        [cell.id]: { ...(prev[cell.id] ?? {}), busy: true, error: undefined },
      }));

      // Inject scalar upstream env as read-only dict before running user expression/code
      const safeScalars: Record<string, number> = {};
      for (const [k, v] of Object.entries(envSnapshot)) {
        if (Number.isFinite(v)) safeScalars[k] = v;
      }
      const userBody = (cell.pyCode || cell.expr || "0").trim();
      const wrapped = [
        `import json as _j`,
        `locals().update(_j.loads(${JSON.stringify(JSON.stringify(safeScalars))}))`,
        userBody.includes("\n") || userBody.includes("=")
          ? userBody
          : `${cell.outputVar || "_res"} = (${userBody})`,
        `print(float(${cell.outputVar || "_res"}))`,
      ].join("\n");

      const res = await runPyodideCode(wrapped);
      if (latestRunTokenRef.current[cell.id] !== token) return; // latest-wins drop stale
      if (!res.ok) {
        setPyOutputs((prev) => ({
          ...prev,
          [cell.id]: { busy: false, error: res.error || "pyodide_error" },
        }));
        return;
      }
      const lines = res.stdout.trim().split(/\r?\n/);
      const num = Number(lines[lines.length - 1]);
      setPyOutputs((prev) => ({
        ...prev,
        [cell.id]: Number.isFinite(num)
          ? { busy: false, value: num }
          : { busy: false, error: "non_numeric_pyodide_result" },
      }));
    },
    [],
  );

  // D-LAB-2: When Pyodide kernel is ALREADY warm, debounce slider changes by 350ms (latest-wins)
  useEffect(() => {
    if (!payload || !evaluation) return;
    const pyCells = payload.cells.filter((c) => c.kind === "pyodide");
    if (pyCells.length === 0) return;
    const kernel = getPyodideKernelState();
    if (kernel.status !== "ready") return;

    const timer = window.setTimeout(() => {
      for (const cell of pyCells) {
        void runHybridPyodideCell(cell, evaluation.env);
      }
    }, 350);
    return () => window.clearTimeout(timer);
  }, [payload, values, runHybridPyodideCell, evaluation]);

  if (!valid || !payload || !evaluation) {
    return (
      <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4 text-xs text-[var(--muted-foreground)]">
        {copy.invalidConfig}
      </div>
    );
  }

  const resolvedTitle = title || payload.title || copy.defaultTitle;

  const handleAskPartner = () => {
    const prompt = buildReactiveNotebookFollowupPrompt(payload, values, evaluation, isZh);
    const lines = evaluation.cells.map(
      (c) => `${c.outputVar} = ${c.formattedValue}`,
    );
    if (onFollowup) {
      onFollowup(lines, prompt);
      return;
    }
    dispatchLabSocraticFollowup(
      {
        mode: "reactive",
        title: resolvedTitle,
        summaryLines: lines,
        socraticAntiSpoiler: true,
      },
      { promptOverride: prompt, zh: isZh },
    );
  };

  const updateCell = (idx: number, patch: Partial<ReactiveNotebookCell>) => {
    if (!onPayloadChange) return;
    const nextCells = payload.cells.map((c, i) => (i === idx ? { ...c, ...patch } : c));
    onPayloadChange({ ...payload, cells: nextCells });
  };

  const addCell = () => {
    if (!onPayloadChange || payload.cells.length >= 8) return;
    const idx = payload.cells.length + 1;
    const varName = `y${idx}`;
    onPayloadChange({
      ...payload,
      cells: [
        ...payload.cells,
        {
          id: `cell-${Date.now().toString(36)}`,
          title: copy.newCellTitle(idx),
          code: `${varName} = 1`,
          outputVar: varName,
          expr: "1",
          kind: "expr",
        },
      ],
    });
  };

  const removeCell = (idx: number) => {
    if (!onPayloadChange || payload.cells.length <= 1) return;
    onPayloadChange({
      ...payload,
      cells: payload.cells.filter((_, i) => i !== idx),
    });
  };

  return (
    <div data-testid="reactive-notebook-lab" className="dt-lab-stage space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {!embeddedInShell && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-3 py-1 text-xs font-semibold text-[var(--primary)]">
              <Cpu size={13} aria-hidden="true" />
              <span>{resolvedTitle}</span>
            </span>
          )}
          <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)]">
            <GitBranch size={12} aria-hidden="true" />
            <span>
              {t("v1_1_polish_a.trackD.reactiveSyncBadge", {
                count: evaluation.cells.length,
                defaultValue: copy.dagBadge(evaluation.cells.length),
              })}
            </span>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {editable && payload.cells.length < 8 && (
            <button
              type="button"
              onClick={addCell}
              className="inline-flex min-h-[36px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)]"
            >
              <Plus size={13} aria-hidden="true" />
              <span>{copy.addCell}</span>
            </button>
          )}
          {!hideResetButton && !embeddedInShell && (
            <button
              type="button"
              onClick={() => setOverrideState({ key: stateKey, values: {} })}
              className="inline-flex min-h-[36px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)]"
            >
              <RotateCcw size={12} aria-hidden="true" />
              <span>{copy.resetBtn}</span>
            </button>
          )}
          {!hideFollowupButton && !embeddedInShell && (
            <button
              type="button"
              data-testid="reactive-lab-ask-partner"
              onClick={handleAskPartner}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-medium text-[var(--primary-foreground)] hover:opacity-90"
            >
              <MessageSquarePlus size={13} aria-hidden="true" />
              <span>{copy.askBtn}</span>
            </button>
          )}
        </div>
      </div>

      {payload.summary && (
        <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
          <InlineMathText text={payload.summary} inlineDisplayMath />
        </p>
      )}

      {/* Explicit Cycle Warning Banner */}
      {evaluation.hasCycle && (
        <div
          role="alert"
          data-testid="reactive-cycle-alert"
          className="flex items-center gap-2 rounded-xl border border-[var(--danger-text)] bg-[var(--card)] px-3 py-2 text-xs font-medium text-[var(--danger-text)]"
        >
          <AlertTriangle size={15} aria-hidden="true" className="shrink-0" />
          <span>{copy.cycleWarning(evaluation.cycleChain.join(" → "))}</span>
        </div>
      )}

      {/* Accessible 44px Parameter Sliders */}
      {payload.controls.length > 0 && (
        <div className="dt-lab-controls-grid grid gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-3 sm:grid-cols-2">
          {payload.controls.map((ctrl) => {
            const val = values[ctrl.name] ?? ctrl.initial;
            return (
              <label key={ctrl.name} className="block space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="inline-flex items-center gap-1 font-medium text-[var(--foreground)]">
                    <SlidersHorizontal size={12} aria-hidden="true" className="text-[var(--primary)]" />
                    <InlineMathText text={formatLabSymbolForInline(ctrl.label, ctrl.name)} />
                  </span>
                  <span className="min-w-[6ch] text-right text-xs font-semibold tabular-nums text-[var(--primary)]">
                    <InlineMathText
                      text={`$${formatLabVarLatex(ctrl.name)} = ${val.toFixed(ctrl.step < 1 ? 2 : 0)}${ctrl.unit ? `\\,\\mathrm{${ctrl.unit.replace(/\\/g, "")}}` : ""}$`}
                    />
                  </span>
                </div>
                <div className="dt-lab-slider-wrap">
                  <input
                    type="range"
                    data-testid={`reactive-slider-${ctrl.name}`}
                    min={ctrl.min}
                    max={ctrl.max}
                    step={ctrl.step}
                    value={val}
                    onChange={(e) => setControlValue(ctrl.name, Number(e.target.value))}
                    className="dt-lab-slider"
                  />
                </div>
              </label>
            );
          })}
        </div>
      )}

      {/* Formula Cell Cards */}
      <div className="grid gap-3 md:grid-cols-2">
        {payload.cells.map((cell, idx) => {
          const res = evaluation.cells[idx];
          const inCycle = Boolean(res?.inCycle);
          const isPy = cell.kind === "pyodide";
          const pyBusy = Boolean(pyOutputs[cell.id]?.busy);
          return (
            <div
              key={cell.id}
              data-testid={`reactive-cell-${cell.id}`}
              className={`rounded-xl border bg-[var(--card)] p-3.5 ${
                inCycle ? "border-[var(--danger-text)]" : "border-[var(--border)]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  <span className="inline-flex h-5 w-5 items-center justify-center rounded-md bg-[var(--secondary)] text-xs font-bold text-[var(--primary)]">
                    {idx + 1}
                  </span>
                  <span className="text-xs font-semibold text-[var(--foreground)]">
                    <InlineMathText text={cell.title} />
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  {res && res.dependsOn.length > 0 && (
                    <span className="rounded-full bg-[var(--secondary)] px-2 py-0.5 text-xs text-[var(--muted-foreground)]">
                      <InlineMathText
                        text={`← ${res.dependsOn.map((d) => `$${formatLabVarLatex(d)}$`).join(", ")}`}
                      />
                    </span>
                  )}
                  {editable && (
                    <button
                      type="button"
                      onClick={() =>
                        updateCell(idx, {
                          kind: isPy ? "expr" : "pyodide",
                          pyCode: isPy ? undefined : cell.pyCode || cell.code || cell.expr,
                        })
                      }
                      className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    >
                      {isPy ? copy.modePython : copy.modeFormula}
                    </button>
                  )}
                  {editable && !isPy && (
                    <button
                      type="button"
                      onClick={() =>
                        setEditingCellId((cur) => (cur === cell.id ? null : cell.id))
                      }
                      aria-expanded={editingCellId === cell.id}
                      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium transition-colors ${
                        editingCellId === cell.id
                          ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                          : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      }`}
                    >
                      <Pencil size={11} aria-hidden="true" />
                      <span>{editingCellId === cell.id ? copy.doneEdit : copy.editFormula}</span>
                    </button>
                  )}
                  {editable && payload.cells.length > 1 && (
                    <button
                      type="button"
                      onClick={() => removeCell(idx)}
                      aria-label={copy.removeCellAria}
                      className="rounded-md border border-[var(--border)] bg-[var(--background)] p-1 text-[var(--muted-foreground)] hover:text-[var(--danger-text)]"
                    >
                      <Trash2 size={12} aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>

              {!isPy && editingCellId !== cell.id && cell.expr.trim() && (
                <div
                  className={`mt-2 ${editable ? "cursor-pointer" : ""}`}
                  onClick={editable ? () => setEditingCellId(cell.id) : undefined}
                >
                  <LabMathFormula
                    tex={`${formatLabVarLatex(cell.outputVar)} = ${labExprToLatex(cell.expr)}`}
                    display
                    copyable={false}
                    className="py-1.5 text-xs"
                  />
                </div>
              )}

              {editable && !isPy && editingCellId === cell.id && (
                <div className="mt-2 flex items-center gap-1.5">
                  <input
                    type="text"
                    value={cell.outputVar}
                    onChange={(e) =>
                      updateCell(idx, {
                        outputVar: e.target.value.replace(/[^A-Za-z0-9_]/g, ""),
                      })
                    }
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !isImeComposing(e)) e.currentTarget.blur();
                    }}
                    aria-label={copy.outputVarAria}
                    className="w-20 rounded-xl border border-[var(--border)] bg-[var(--background)] px-2 py-2 font-mono text-xs text-[var(--foreground)]"
                  />
                  <span className="font-mono text-xs text-[var(--muted-foreground)]">=</span>
                  <LabFormulaInput
                    value={cell.expr}
                    onChange={(next) =>
                      updateCell(idx, { expr: next, code: `${cell.outputVar} = ${next}` })
                    }
                    onCommit={() => setEditingCellId(null)}
                    ariaLabel={copy.cellExprAria}
                  />
                </div>
              )}

              {editable && isPy ? (
                <div className="mt-2 space-y-1.5">
                  <div className="flex items-center gap-1.5">
                    <input
                      type="text"
                      value={cell.outputVar}
                      onChange={(e) =>
                        updateCell(idx, {
                          outputVar: e.target.value.replace(/[^A-Za-z0-9_]/g, ""),
                        })
                      }
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !isImeComposing(e)) e.currentTarget.blur();
                      }}
                      aria-label={copy.outputVarAria}
                      className="w-24 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-1 font-mono text-xs text-[var(--foreground)]"
                    />
                    <span className="font-mono text-xs text-[var(--muted-foreground)]">=</span>
                    <input
                      type="text"
                      value={cell.pyCode ?? cell.expr}
                      onChange={(e) =>
                        updateCell(idx, {
                          pyCode: e.target.value,
                          code: `${cell.outputVar} = ${e.target.value}`,
                        })
                      }
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !isImeComposing(e)) e.currentTarget.blur();
                      }}
                      aria-label={copy.cellExprAria}
                      spellCheck={false}
                      className="min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 font-mono text-xs text-[var(--foreground)]"
                    />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      disabled={pyBusy}
                      onClick={() => void runHybridPyodideCell(cell, evaluation.env)}
                      className="inline-flex min-h-[32px] items-center gap-1 rounded-md border border-[var(--primary)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--primary)] hover:bg-[var(--accent)] disabled:opacity-50"
                    >
                      <Play size={12} aria-hidden="true" />
                      <span>{pyBusy ? copy.runningPy : copy.runPyCell}</span>
                    </button>
                    <span className="text-xs text-[var(--muted-foreground)]">{copy.pyHint}</span>
                  </div>
                </div>
              ) : !editable && isPy ? (
                <pre className="mt-2 overflow-x-auto rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 font-mono text-xs leading-relaxed text-[var(--foreground)]">
                  <code>{cell.code}</code>
                </pre>
              ) : null}

              {res && (
                <div
                  className={`mt-2.5 flex items-center justify-between rounded-lg border px-3 py-2 ${
                    inCycle || res.error
                      ? "border-[var(--danger-text)] bg-[var(--background)]"
                      : "border-[var(--border)] bg-[var(--secondary)]"
                  }`}
                >
                  <span
                    className={`inline-flex items-center gap-1 text-xs ${
                      inCycle || res.error
                        ? "text-[var(--danger-text)]"
                        : "text-[var(--primary)]"
                    }`}
                  >
                    <Play size={11} aria-hidden="true" />
                    <InlineMathText text={`$${formatLabVarLatex(cell.outputVar)}$`} />
                  </span>
                  <span
                    data-testid={`reactive-output-${cell.id}`}
                    className="font-mono text-sm font-bold tabular-nums text-[var(--foreground)]"
                  >
                    {res.formattedValue}
                    {cell.unit ? (
                      <>
                        {" "}
                        <InlineMathText text={cell.unit} />
                      </>
                    ) : null}
                  </span>
                </div>
              )}

              {res && res.seriesPoints.length >= 2 && (
                <MiniSeriesChart points={res.seriesPoints} label={cell.series?.label} />
              )}

              {cell.note && (
                <p className="mt-2 text-xs leading-relaxed text-[var(--muted-foreground)]">
                  <InlineMathText text={cell.note} inlineDisplayMath />
                </p>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
