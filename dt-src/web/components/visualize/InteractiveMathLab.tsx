"use client";

import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  type ReactNode,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent,
} from "react";
import { Slider } from "@/shared/ui/Slider";
import {
  MessageSquarePlus,
  Pencil,
  Play,
  RotateCcw,
  Sliders,
  Square,
} from "lucide-react";
import { flushSync } from "react-dom";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/composer-keyboard";
import {
  compileSafeMathExprDetailed,
  numericalDefiniteIntegral,
  numericalDerivative,
  type MathLabParam,
  type MathLabPayload,
} from "@/lib/math-lab-eval";
import {
  createLabLiveStore,
  isMathState,
  useLabSampler,
  type LabLiveStore,
} from "@/features/lab/model/lab-live-store";
import { dispatchLabSocraticFollowup } from "@/features/lab/model/lab-followup";
import {
  formatLabLegendForInline,
  formatLabSymbolForInline,
} from "@/features/lab/model/lab-math-format";
import {
  MathLabPlotCard,
  resolveLabColorSlot,
} from "@/features/lab/components/MathLabPlotCard";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import Tooltip from "@/shared/ui/Tooltip";
import { useTeachingTimeline } from "./useTeachingTimeline";
import "@/features/lab/lab.css";

function formatSignedConstant(val: number): string {
  const abs = Math.abs(val);
  if (abs < 0.005) return "";
  return val > 0 ? ` + ${abs.toFixed(2)}` : ` - ${abs.toFixed(2)}`;
}

function formatLinearEquation(slope: number, intercept: number): string {
  if (Math.abs(slope) < 0.005) {
    return `$y = ${intercept.toFixed(2)}$`;
  }
  return `$y = ${slope.toFixed(2)}x${formatSignedConstant(intercept)}$`;
}

const LabInspectorReadouts = memo(function LabInspectorReadouts({
  payload,
  store,
  zh,
  onToggleEditor,
}: {
  payload: MathLabPayload;
  store: LabLiveStore;
  zh: boolean;
  onToggleEditor?: () => void;
}) {
  const { t } = useTranslation();
  const live = useSyncExternalStore(
    store.subscribeAll,
    store.getSnapshot,
    store.getSnapshot,
  );

  const tangentFn = useMemo(() => {
    const idx = payload.tangent?.func_index ?? 0;
    const spec = payload.functions?.[idx] ?? payload.functions?.[0];
    if (!spec) return null;
    const res = compileSafeMathExprDetailed(spec.expr);
    return res.ok ? { fn: res.fn, spec } : null;
  }, [payload.functions, payload.tangent?.func_index]);

  const integralFn = useMemo(() => {
    const idx = payload.integral?.func_index ?? 0;
    const spec = payload.functions?.[idx] ?? payload.functions?.[0];
    if (!spec) return null;
    const res = compileSafeMathExprDetailed(spec.expr);
    return res.ok ? { fn: res.fn, spec } : null;
  }, [payload.functions, payload.integral?.func_index]);

  const matrixFns = useMemo(() => {
    const mat = payload.matrix;
    if (!mat?.enabled) return null;
    const e00 = compileSafeMathExprDetailed(mat.entries[0][0]);
    const e01 = compileSafeMathExprDetailed(mat.entries[0][1]);
    const e10 = compileSafeMathExprDetailed(mat.entries[1][0]);
    const e11 = compileSafeMathExprDetailed(mat.entries[1][1]);
    if (!e00.ok || !e01.ok || !e10.ok || !e11.ok) return null;
    return { a: e00.fn, b: e01.fn, c: e10.fn, d: e11.fn };
  }, [payload.matrix]);

  const env = useMemo(() => {
    const map: Record<string, number> = Object.create(null);
    for (const p of payload.params ?? []) map[p.name] = p.initial;
    for (const [k, v] of Object.entries(live.params)) {
      if (Number.isFinite(v)) map[k] = v;
    }
    return map;
  }, [payload.params, live.params]);

  const legendItems = useMemo(() => {
    const items: Array<{
      label: string;
      slot: ReturnType<typeof resolveLabColorSlot>;
      solid: boolean;
    }> = [];
    for (let i = 0; i < (payload.functions ?? []).length; i++) {
      const f = payload.functions![i];
      items.push({
        label: f.label || f.expr,
        slot: resolveLabColorSlot(f.color, i),
        solid: i === 0,
      });
    }
    for (let i = 0; i < (payload.parametric ?? []).length; i++) {
      const p = payload.parametric![i];
      items.push({
        label: p.label || `(${p.x_expr}, ${p.y_expr})`,
        slot: resolveLabColorSlot(p.color, i),
        solid: false,
      });
    }
    for (let i = 0; i < (payload.polar ?? []).length; i++) {
      const p = payload.polar![i];
      items.push({
        label: p.label || `r = ${p.r_expr}`,
        slot: resolveLabColorSlot(p.color, i + 1),
        solid: false,
      });
    }
    return items;
  }, [payload.functions, payload.parametric, payload.polar]);

  const metrics = useMemo(() => {
    const xMin = Number.isFinite(payload.view.x_min) ? payload.view.x_min : -5;
    const xMax = Number.isFinite(payload.view.x_max) && payload.view.x_max > xMin ? payload.view.x_max : xMin + 10;
    const tx = Number.isFinite(live.tangentX) ? live.tangentX : (xMin + xMax) * 0.5;

    let tangent: { x0: number; y0: number; slope: number; intercept: number } | null = null;
    let integral: { a: number; b: number; area: number; riemannRule?: string; riemannN?: number; riemannSum?: number } | null = null;
    let matrix: {
      a: number;
      b: number;
      c: number;
      d: number;
      det: number;
      trace: number;
      eigenvalues: [number, number] | null;
    } | null = null;

    if (tangentFn && payload.tangent?.enabled) {
      const scratch: Record<string, number> = Object.assign(Object.create(null), env);
      const evalX = (x: number) => {
        scratch.x = x;
        return tangentFn.fn(scratch);
      };
      const y0 = evalX(tx);
      const slope = numericalDerivative(evalX, tx);
      if (Number.isFinite(y0) && Number.isFinite(slope)) {
        tangent = { x0: tx, y0, slope, intercept: y0 - slope * tx };
      }
    }
    if (integralFn && payload.integral?.enabled) {
      const scratch: Record<string, number> = Object.assign(Object.create(null), env);
      const evalX = (x: number) => {
        scratch.x = x;
        return integralFn.fn(scratch);
      };
      const a = payload.integral.from ?? xMin * 0.4;
      const b = payload.integral.to ?? xMax * 0.4;
      const area = numericalDefiniteIntegral(evalX, a, b, 100);
      if (Number.isFinite(area)) {
        const rule = payload.integral.riemann_rule ?? "none";
        let riemannSum: number | undefined;
        const rn = Math.min(80, Math.max(2, Math.round(payload.integral.riemann_n ?? 12)));
        if (rule !== "none" && Math.abs(b - a) > 1e-6) {
          const dx = (b - a) / rn;
          let acc = 0;
          for (let i = 0; i < rn; i++) {
            const x1 = a + i * dx;
            const x2 = x1 + dx;
            if (rule === "trapezoid") {
              const y1 = evalX(x1);
              const y2 = evalX(x2);
              if (Number.isFinite(y1) && Number.isFinite(y2)) acc += ((y1 + y2) * 0.5) * dx;
            } else {
              const sx = rule === "left" ? x1 : rule === "right" ? x2 : (x1 + x2) * 0.5;
              const y = evalX(sx);
              if (Number.isFinite(y)) acc += y * dx;
            }
          }
          riemannSum = acc;
        }
        integral = {
          a,
          b,
          area,
          ...(riemannSum !== undefined ? { riemannRule: rule, riemannN: rn, riemannSum } : {}),
        };
      }
    }
    if (matrixFns) {
      const a = matrixFns.a(env);
      const b = matrixFns.b(env);
      const c = matrixFns.c(env);
      const d = matrixFns.d(env);
      if ([a, b, c, d].every(Number.isFinite)) {
        const det = a * d - b * c;
        const trace = a + d;
        const disc = trace * trace - 4 * det;
        const eigenvalues: [number, number] | null =
          disc >= 0
            ? [(trace + Math.sqrt(disc)) * 0.5, (trace - Math.sqrt(disc)) * 0.5]
            : null;
        matrix = { a, b, c, d, det, trace, eigenvalues };
      }
    }
    return { tangent, integral, matrix };
  }, [env, integralFn, live.tangentX, matrixFns, payload.integral, payload.tangent, payload.view, tangentFn]);

  const formatRiemannLabel = (rule: string | undefined, n: number | undefined) => {
    const count = n ?? 12;
    if (zh) {
      const name =
        rule === "left"
          ? "左端点"
          : rule === "right"
            ? "右端点"
            : rule === "trapezoid"
              ? "梯形"
              : "中点";
      return `${name}黎曼和 (n=${count})`;
    }
    const name =
      rule === "left"
        ? "Left"
        : rule === "right"
          ? "Right"
          : rule === "trapezoid"
            ? "Trapezoid"
            : "Midpoint";
    return `${name} Riemann (n=${count})`;
  };

  if (legendItems.length === 0 && !metrics.tangent && !metrics.integral && !metrics.matrix) {
    return null;
  }
  const editExprLabel = t("lab.math.editExpression", {
    defaultValue: "Edit expression",
  });

  return (
    <div className="divide-y divide-border/75 border-b border-[var(--border)] tabular-nums">
      {legendItems.length > 0 && (
        <div className="px-4 py-3">
          <div className="space-y-1.5">
            {legendItems.map((item, idx) => (
              <div
                key={`${item.label}-${idx}`}
                className="group flex items-center justify-between gap-2 text-[13.5px] font-medium text-[var(--foreground)]"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span className="dt-svg-root inline-flex shrink-0 items-center" style={{ width: 18, height: 8 }}>
                    <svg className={item.slot.className} width="18" height="8" viewBox="0 0 18 8" aria-hidden="true">
                      <line
                        x1="1"
                        y1="4"
                        x2="17"
                        y2="4"
                        className="dt-lab-curve"
                        strokeWidth="2.5"
                        strokeDasharray={item.solid ? undefined : item.slot.dashArray}
                      />
                    </svg>
                  </span>
                  <InlineMathText
                    text={formatLabLegendForInline(item.label)}
                    inlineDisplayMath
                    className="min-w-0 truncate"
                  />
                </div>
                {idx === 0 && onToggleEditor && (
                  <Tooltip label={editExprLabel} side="left">
                    <button
                      type="button"
                      onClick={onToggleEditor}
                      aria-label={editExprLabel}
                      className="dt-lab-pressable inline-flex size-6 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] opacity-65 hover:bg-[var(--secondary)] hover:text-[var(--foreground)] hover:opacity-100 focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-[var(--primary)]"
                    >
                      <Pencil size={12} aria-hidden="true" />
                    </button>
                  </Tooltip>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {metrics.tangent && (
        <div className="space-y-2.5 px-4 py-3">
          <div className="grid grid-cols-3 divide-x divide-border/75">
            <div className="pr-2">
              <div className="text-xs text-[var(--muted-foreground)]">
                <InlineMathText text="$x_0$" />
              </div>
              <div className="mt-0.5 font-mono text-[15px] font-semibold tracking-tight text-[var(--foreground)]">
                {metrics.tangent.x0.toFixed(2)}
              </div>
            </div>
            <div className="px-2.5">
              <div className="text-xs text-[var(--muted-foreground)]">
                <InlineMathText text="$f(x_0)$" />
              </div>
              <div className="mt-0.5 font-mono text-[15px] font-semibold tracking-tight text-[var(--info)]">
                {metrics.tangent.y0.toFixed(2)}
              </div>
            </div>
            <div className="pl-2.5">
              <div className="text-xs text-[var(--muted-foreground)]">
                <InlineMathText text="$f'(x_0)$" />
              </div>
              <div className="mt-0.5 font-mono text-[15px] font-semibold tracking-tight text-[var(--primary)]">
                {metrics.tangent.slope.toFixed(2)}
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between gap-2 pt-0.5 text-xs text-[var(--muted-foreground)]">
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-0 w-3 border-t-[1.5px] border-dashed border-[var(--primary)]" />
              <span>{t("lab.math.tangentLabel", { defaultValue: "Tangent" })}</span>
            </span>
            <span className="font-medium text-[var(--foreground)]">
              <InlineMathText
                text={formatLinearEquation(metrics.tangent.slope, metrics.tangent.intercept)}
                inlineDisplayMath
              />
            </span>
          </div>
        </div>
      )}

      {metrics.integral && (
        <div className="space-y-2 px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[13.5px] text-foreground/85">
              <InlineMathText
                text={`$\\int_{${metrics.integral.a.toFixed(1)}}^{${metrics.integral.b.toFixed(1)}} f(x)\\,dx$`}
              />
            </span>
            <span className="font-mono text-[16px] font-semibold tracking-tight text-[var(--success)]">
              {metrics.integral.area.toFixed(4)}
            </span>
          </div>
          {metrics.integral.riemannSum !== undefined && (
            <div className="flex items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
              <span>{formatRiemannLabel(metrics.integral.riemannRule, metrics.integral.riemannN)}</span>
              <span className="inline-flex items-center gap-2 font-mono">
                <span className="font-medium text-[var(--foreground)]">
                  {metrics.integral.riemannSum.toFixed(4)}
                </span>
                <span className="text-xs text-[var(--muted-foreground)]">
                  {`Δ ${Math.abs(metrics.integral.riemannSum - metrics.integral.area).toFixed(4)}`}
                </span>
              </span>
            </div>
          )}
        </div>
      )}

      {metrics.matrix && (
        <div className="space-y-3 px-4 py-3">
          <div className="text-[13px] text-[var(--foreground)]">
            <InlineMathText
              text={`$A = \\begin{pmatrix} ${metrics.matrix.a.toFixed(1)} & ${metrics.matrix.b.toFixed(1)} \\\\ ${metrics.matrix.c.toFixed(1)} & ${metrics.matrix.d.toFixed(1)} \\end{pmatrix}$`}
              inlineDisplayMath
            />
          </div>
          <div className="grid grid-cols-2 divide-x divide-border/75">
            <div className="pr-3">
              <div className="text-xs text-[var(--muted-foreground)]">
                <InlineMathText text="$\det(A)$" />
              </div>
              <div className="mt-0.5 font-mono text-[15px] font-semibold tracking-tight text-[var(--info)]">
                {metrics.matrix.det.toFixed(2)}
              </div>
            </div>
            <div className="pl-3">
              <div className="text-xs text-[var(--muted-foreground)]">
                <InlineMathText text="$\operatorname{tr}(A)$" />
              </div>
              <div className="mt-0.5 font-mono text-[15px] font-semibold tracking-tight text-[var(--foreground)]">
                {metrics.matrix.trace.toFixed(2)}
              </div>
            </div>
          </div>
          <div className="flex items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
            <span>{t("lab.math.eigenvaluesLabel", { defaultValue: "Eigenvalues" })}</span>
            <span className="font-mono font-medium text-[var(--foreground)]">
              {metrics.matrix.eigenvalues
                ? `λ₁=${metrics.matrix.eigenvalues[0].toFixed(2)}, λ₂=${metrics.matrix.eigenvalues[1].toFixed(2)}`
                : t("lab.math.complexConjugate", { defaultValue: "Complex conjugate" })}
            </span>
          </div>
        </div>
      )}
    </div>
  );
});

const MATH_LAB_COPY = {
  zh: {
    badge: "交互数学实验室",
    parametersTitle: "参数调节",
    dragHint: "拖动切点或调节下方滑块，图像与数值实时联动",
    sideDragHint: "拖动坐标切点或调节右侧滑块，图像与数值实时联动",
    resetBtn: "重置参数",
    askBtn: "带当前参数追问",
    invalidConfig: "无效的交互数学实验室配置。",
    tangentReadout: (x: string, y: string, m: string) =>
      `切点 x₀=${x} · f(x₀)=${y} · 导数斜率 f'(x₀)=${m}`,
    integralReadout: (a: string, b: string, area: string) =>
      `定积分 ∫[${a}, ${b}] f(x)dx ≈ ${area}`,
    promptTemplate: (summary: string) =>
      `我在交互数学画布中将参数调到了 [${summary}]，请结合当前图像特征先提 1–2 个引导问题帮我分析它的几何意义与临界性质（不要直接给最终结论）。`,
  },
  en: {
    badge: "Interactive Math Lab",
    parametersTitle: "Parameters",
    dragHint: "Drag the tangent handle or adjust sliders to update live",
    sideDragHint: "Drag the tangent point or adjust sliders on the right to update live",
    resetBtn: "Reset",
    askBtn: "Ask Tutor with State",
    invalidConfig: "Invalid Interactive Math Lab configuration.",
    tangentReadout: (x: string, y: string, m: string) =>
      `Point x₀=${x} · f(x₀)=${y} · Slope f'(x₀)=${m}`,
    integralReadout: (a: string, b: string, area: string) =>
      `Integral ∫[${a}, ${b}] f(x)dx ≈ ${area}`,
    promptTemplate: (summary: string) =>
      `In the Interactive Math Lab I set [${summary}]. Please ask 1–2 guiding questions about the geometric behavior and critical transitions before giving any final conclusion.`,
  },
} as const;

const LabSliderRow = memo(function LabSliderRow({
  param,
  store,
  onStartInteract,
  isPlaying = false,
  onTogglePlay,
  playLabel,
}: {
  param: MathLabParam;
  store: LabLiveStore;
  onStartInteract: () => void;
  isPlaying?: boolean;
  onTogglePlay?: () => void;
  playLabel?: string;
}) {
  const subscribe = useCallback(
    (cb: () => void) => store.subscribeKey(`param:${param.name}`, cb),
    [store, param.name],
  );
  const getVal = useCallback(
    () => store.getParam(param.name, param.initial),
    [store, param.name, param.initial],
  );
  const val = useSyncExternalStore(subscribe, getVal, getVal);

  const handleNumericKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !isImeComposing(e)) {
      e.currentTarget.blur();
    }
  };

  return (
    <div className="group flex min-w-0 flex-col gap-0.5 px-4 py-2.5 text-xs tabular-nums">
      <div className="flex items-center justify-between gap-2 font-medium text-[var(--foreground)]">
        <div className="flex min-w-0 items-center gap-1.5">
          {onTogglePlay && (
            <Tooltip label={playLabel ?? ""} side="top">
              <button
                type="button"
                onClick={onTogglePlay}
                aria-label={playLabel}
                aria-pressed={isPlaying}
                className={`dt-lab-pressable inline-flex size-5 shrink-0 items-center justify-center rounded-full border transition-colors focus-visible:outline-2 focus-visible:outline-[var(--primary)] ${
                  isPlaying
                    ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:border-primary/50 hover:text-[var(--primary)]"
                }`}
              >
                {isPlaying ? (
                  <Square size={8} fill="currentColor" aria-hidden="true" />
                ) : (
                  <Play size={8} fill="currentColor" className="translate-x-[0.5px]" aria-hidden="true" />
                )}
              </button>
            </Tooltip>
          )}
          <label
            htmlFor={`lab-slider-${param.name}`}
            className="inline-flex min-w-0 items-center gap-1 truncate text-[13.5px] font-semibold"
          >
            <InlineMathText text={formatLabSymbolForInline(param.label, param.name)} />
          </label>
          <span className="shrink-0 text-xs font-normal text-[var(--muted-foreground)] opacity-0 transition-opacity group-focus-within:opacity-75 group-hover:opacity-75">
            {`${param.min} ~ ${param.max}`}
          </span>
        </div>
        <input
          type="number"
          min={param.min}
          max={param.max}
          step={param.step}
          aria-label={`${param.label} value`}
          value={Number(val.toFixed(3))}
          onChange={(e) => {
            onStartInteract();
            const next = Number(e.target.value);
            if (Number.isFinite(next)) {
              store.setParam(param.name, Math.max(param.min, Math.min(param.max, next)), { immediate: true });
              store.commit();
            }
          }}
          onKeyDown={handleNumericKeyDown}
          className="dt-lab-num-input w-[62px] shrink-0 rounded border border-transparent bg-transparent text-right font-mono tabular-nums font-semibold text-[var(--primary)] outline-none transition-colors hover:border-[var(--border)] hover:bg-[var(--background)] focus:border-[var(--primary)] focus:bg-[var(--background)]"
        />
      </div>
      <div className="dt-lab-slider-wrap">
        <Slider
          id={`lab-slider-${param.name}`}
          min={param.min}
          max={param.max}
          step={param.step}
          aria-label={param.label}
          value={val}
          onChange={(e) => {
            onStartInteract();
            const value = Number(e.currentTarget.value);
            store.setParam(param.name, value, { immediate: true });
          }}
          onPointerUp={() => store.commit()}
          onKeyUp={() => store.commit()}
        />
      </div>
    </div>
  );
});

export default function InteractiveMathLab({
  payload,
  rawJson,
  title,
  compact = false,
  hideFollowupButton = false,
  hideResetButton = false,
  embeddedInShell = false,
  editor,
  layersPanel,
  onToggleEditor,
  resetNonce = 0,
  onSvgMount,
  onFollowup,
  onCommitState,
}: {
  payload?: MathLabPayload;
  rawJson?: string;
  title?: string;
  compact?: boolean;
  hideFollowupButton?: boolean;
  hideResetButton?: boolean;
  embeddedInShell?: boolean;
  editor?: ReactNode;
  layersPanel?: ReactNode;
  onToggleEditor?: () => void;
  resetNonce?: number;
  onSvgMount?: (node: SVGSVGElement | null) => void;
  onFollowup?: (summaryLines: string[], promptText: string) => void;
  onCommitState?: (params: Readonly<Record<string, number>>, tangentX: number) => void;
}) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language || "en").toLowerCase().startsWith("zh");
  const copy = MATH_LAB_COPY[zh ? "zh" : "en"];

  const parsed = useMemo<MathLabPayload | null>(() => {
    if (payload) return isMathState(payload) ? payload : null;
    if (!rawJson) return null;
    try {
      const obj: unknown = JSON.parse(rawJson);
      return isMathState(obj) ? obj : null;
    } catch {
      return null;
    }
  }, [payload, rawJson]);

  const initialParamValues = useMemo(() => {
    const map: Record<string, number> = {};
    for (const p of parsed?.params ?? []) {
      map[p.name] = p.initial;
    }
    return map;
  }, [parsed]);

  const initialTangentX = useMemo(() => {
    if (!parsed) return 1;
    return (
      parsed.tangent?.initial_x ??
      (parsed.view.x_min + parsed.view.x_max) * 0.25
    );
  }, [parsed]);

  const store = useMemo(
    () => createLabLiveStore(initialParamValues, initialTangentX),
    [initialParamValues, initialTangentX],
  );

  useEffect(() => {
    store.setOnCommit(
      onCommitState
        ? (snap) => onCommitState(snap.params, snap.tangentX)
        : undefined,
    );
  }, [store, onCommitState]);

  useEffect(() => () => store.dispose(), [store]);

  const svgRef = useRef<SVGSVGElement | null>(null);
  const handleSvgMount = useCallback(
    (node: SVGSVGElement | null) => {
      svgRef.current = node;
      onSvgMount?.(node);
    },
    [onSvgMount],
  );
  const { play, stop } = useTeachingTimeline();
  useLabSampler(() => {
    if (!parsed) return null;
    // A pointer move may still be queued for the next animation frame.
    flushSync(store.flushPending);
    const { params, tangentX } = store.getSnapshot();
    const state = {
      ...parsed,
      params: parsed.params?.map(p => ({ ...p, initial: params[p.name] ?? p.initial })),
      tangent: parsed.tangent && { ...parsed.tangent, initial_x: tangentX },
    };
    const metrics = (state.functions ?? []).map((f, i) => ({ label: `f${i + 1}`, value: f.expr }));
    for (const p of state.params ?? []) metrics.push({ label: p.name, value: String(p.initial) });
    if (state.tangent?.enabled) metrics.push({ label: "x₀", value: String(tangentX) });
    return { state, svg: svgRef.current, metrics };
  });

  const [playingState, setPlayingState] = useState<{
    parsed: MathLabPayload | null;
    resetNonce: number;
    param: string;
  } | null>(null);
  const playingParam =
    playingState &&
    playingState.parsed === parsed &&
    playingState.resetNonce === resetNonce
      ? playingState.param
      : null;

  const stopSweep = useCallback(() => {
    stop();
    setPlayingState(null);
  }, [stop]);

  useEffect(() => stop, [parsed, stop]);

  const handleReset = useCallback(() => {
    stopSweep();
    store.reset(initialParamValues, initialTangentX);
    store.commit();
  }, [initialParamValues, initialTangentX, stopSweep, store]);

  const prevResetNonceRef = useRef(resetNonce);
  useEffect(() => {
    if (prevResetNonceRef.current !== resetNonce) {
      prevResetNonceRef.current = resetNonce;
      stop();
      store.reset(initialParamValues, initialTangentX);
      store.commit();
    }
  }, [initialParamValues, initialTangentX, resetNonce, stop, store]);

  const sweepParameter = useMemo(
    () =>
      parsed?.params?.find(
        (p) =>
          Number.isFinite(p.min) &&
          Number.isFinite(p.max) &&
          p.max > p.min &&
          p.step > 0,
      ),
    [parsed],
  );

  const playParamSweep = useCallback(
    (param: MathLabParam) => {
      const target = svgRef.current;
      if (!target) return;
      if (playingParam === param.name) {
        stopSweep();
        return;
      }
      const { min, max, name, step } = param;
      let previous: number | undefined;
      const update = (value: number) => {
        const snapped = Math.min(
          max,
          Number((min + Math.round((value - min) / step) * step).toPrecision(12)),
        );
        if (snapped === previous) return;
        previous = snapped;
        store.setParam(name, snapped, { immediate: true });
      };
      setPlayingState({ parsed, resetNonce, param: name });
      play(
        [
          {
            target,
            keyframes: [],
            timing: { duration: 1600, easing: "linear", fill: "both" },
          },
        ],
        () => {
          update(max);
          store.commit();
          setPlayingState(null);
        },
        (progress) => update(min + (max - min) * progress),
      );
    },
    [parsed, play, playingParam, resetNonce, stopSweep, store],
  );

  const playSweep = useCallback(() => {
    if (!sweepParameter) return;
    playParamSweep(sweepParameter);
  }, [playParamSweep, sweepParameter]);

  const handleAskCompanion = useCallback(() => {
    if (!parsed) return;
    const snap = store.getSnapshot();
    const envBase: Record<string, number> = { ...initialParamValues, ...snap.params };
    const parts: string[] = [];
    for (const p of parsed.params ?? []) {
      const val = envBase[p.name] ?? p.initial;
      parts.push(`${p.name}=${val.toFixed(2)}`);
    }
    const primarySpec = parsed.functions?.[0];
    if (primarySpec) {
      const compiled = compileSafeMathExprDetailed(primarySpec.expr);
      if (compiled.ok) {
        const fnX = (x: number) => compiled.fn({ ...envBase, x });
        if (parsed.tangent?.enabled) {
          const y0 = fnX(snap.tangentX);
          const slope = numericalDerivative(fnX, snap.tangentX);
          if (Number.isFinite(y0) && Number.isFinite(slope)) {
            parts.push(
              copy.tangentReadout(
                snap.tangentX.toFixed(2),
                y0.toFixed(2),
                slope.toFixed(2),
              ),
            );
          }
        }
        if (parsed.integral?.enabled) {
          const a = parsed.integral.from ?? parsed.view.x_min * 0.4;
          const b = parsed.integral.to ?? parsed.view.x_max * 0.4;
          const area = numericalDefiniteIntegral(fnX, a, b, 100);
          parts.push(copy.integralReadout(a.toFixed(2), b.toFixed(2), area.toFixed(3)));
        }
      }
    }
    const summary = parts.join(", ") || title || "f(x)";
    const prompt = copy.promptTemplate(summary);
    if (onFollowup) {
      onFollowup(parts, prompt);
      return;
    }
    dispatchLabSocraticFollowup(
      {
        mode: "math",
        title: title || copy.badge,
        summaryLines: parts,
        socraticAntiSpoiler: true,
      },
      { promptOverride: prompt, zh },
    );
  }, [copy, initialParamValues, onFollowup, parsed, store, title, zh]);

  const stageRef = useRef<HTMLDivElement>(null);
  const measured = embeddedInShell && !compact && Boolean(parsed);
  useLayoutEffect(() => {
    const stage = stageRef.current;
    if (!stage || !measured) return;
    // Account for wrapped presets, zoom, and optional analysis controls above the plot.
    const fit = () => {
      const top = Math.max(0, stage.getBoundingClientRect().top);
      stage.style.setProperty("--lab-top", `${Math.ceil(top)}px`);
    };
    fit();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    if (stage.parentElement) observer?.observe(stage.parentElement);
    const shell = stage.closest("[data-lab-shell]");
    if (shell) observer?.observe(shell);
    window.addEventListener("resize", fit);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", fit);
    };
  }, [measured]);

  if (!parsed) {
    return (
      <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4 text-xs text-[var(--danger-text)]">
        {copy.invalidConfig}
      </div>
    );
  }

  const sweepButton = sweepParameter ? (
    <button
      type="button"
      onClick={playSweep}
      className="inline-flex min-h-[26px] items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)]"
    >
      <Play size={11} aria-hidden="true" className="text-[var(--primary)]" />
      <span>{t("Sweep {{parameter}}", { parameter: sweepParameter.label })}</span>
    </button>
  ) : null;

  const showHeaderBar = !embeddedInShell;
  const hasParams = (parsed.params?.length ?? 0) > 0;
  const hasInspectorContent =
    hasParams ||
    Boolean(editor) ||
    Boolean(layersPanel) ||
    Boolean(parsed.tangent?.enabled) ||
    Boolean(parsed.integral?.enabled) ||
    Boolean(parsed.matrix?.enabled) ||
    (parsed.functions?.length ?? 0) > 0;
  const useTwoColWorkbench = embeddedInShell && !compact && hasInspectorContent;

  return (
    <div
      ref={stageRef}
      data-testid="interactive-math-lab"
      className={
        compact
          ? "dt-lab-stage space-y-1.5 [&_.dt-lab-plot-box]:aspect-[16/10] [&_.dt-lab-plot-box]:max-h-[240px] [&_.dt-lab-plot-box]:min-h-[190px]"
          : embeddedInShell
            ? "dt-lab-stage dt-lab-workbench space-y-3"
            : "dt-lab-stage space-y-2.5"
      }
    >
      {/* Header Bar (collapsed when hosted inside LabWorkspaceShell; sweep moves into control panel or readout row) */}
      {showHeaderBar && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-3 py-1 text-xs font-semibold text-[var(--primary)]">
            <Sliders size={13} aria-hidden="true" />
            <InlineMathText text={title || copy.badge} inlineDisplayMath />
          </span>

          <div className="flex flex-wrap items-center gap-1.5">
            {sweepButton}
            {!hideResetButton && (
              <button
                type="button"
                onClick={handleReset}
                className="inline-flex min-h-[36px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
              >
                <RotateCcw size={12} aria-hidden="true" />
                <span>{copy.resetBtn}</span>
              </button>
            )}
            {!hideFollowupButton && (
              <button
                type="button"
                data-testid="math-lab-ask-btn"
                onClick={handleAskCompanion}
                className="inline-flex min-h-[36px] items-center gap-1 rounded-lg bg-[var(--primary)] px-3 py-1 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                <MessageSquarePlus size={13} aria-hidden="true" />
                <span>{copy.askBtn}</span>
              </button>
            )}
          </div>
        </div>
      )}

      {useTwoColWorkbench ? (
        <div className="dt-lab-studio-frame dt-lab-columns grid min-w-0 grid-cols-1 items-stretch">
          <div className="min-w-0">
            <MathLabPlotCard
              payload={parsed}
              store={store}
              zh={zh}
              compact={false}
              framelessWorkbench
              resetNonce={resetNonce}
              onSvgMount={handleSvgMount}
              onInteractionStart={stopSweep}
            />
          </div>

          <aside
            aria-label={copy.parametersTitle}
            className="dt-lab-parameters dt-lab-inspector-surface flex min-w-0 flex-col"
          >
            {editor}
            <LabInspectorReadouts
              payload={parsed}
              store={store}
              zh={zh}
              onToggleEditor={onToggleEditor}
            />
            {hasParams && (
              <div className="border-b border-[var(--border)]">
                <div className="flex items-center justify-between gap-2 px-4 pb-0.5 pt-2.5">
                  <span className="inline-flex items-center gap-1.5 text-xs font-semibold tracking-wide text-[var(--muted-foreground)]">
                    <Sliders size={11} className="text-[var(--primary)]" aria-hidden="true" />
                    <span>{copy.parametersTitle}</span>
                  </span>
                </div>

                <div className="divide-y divide-border/55">
                  {(parsed.params ?? []).map((p) => (
                    <LabSliderRow
                      key={p.name}
                      param={p}
                      store={store}
                      onStartInteract={stopSweep}
                      isPlaying={playingParam === p.name}
                      onTogglePlay={() => playParamSweep(p)}
                      playLabel={t("Sweep {{parameter}}", { parameter: p.label })}
                    />
                  ))}
                </div>
              </div>
            )}
            {layersPanel}
          </aside>
        </div>
      ) : (
        <>
          {editor}
          {layersPanel}
          <div className={embeddedInShell && !compact ? "mx-auto w-full max-w-[960px]" : undefined}>
            <MathLabPlotCard
              payload={parsed}
              store={store}
              zh={zh}
              compact={compact}
              integratedHeader={embeddedInShell && !compact}
              resetNonce={resetNonce}
              onSvgMount={handleSvgMount}
              onInteractionStart={stopSweep}
              dragHint={undefined}
              topRightAction={embeddedInShell ? sweepButton : undefined}
            />
          </div>

          {/* Fine-grained Parameter Sliders (each subscribes ONLY to its own key) */}
          {hasParams && (
            <div className="dt-lab-controls-grid grid grid-cols-1 gap-2 sm:grid-cols-2">
              {(parsed.params ?? []).map((p) => (
                <LabSliderRow
                  key={p.name}
                  param={p}
                  store={store}
                  onStartInteract={stopSweep}
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
