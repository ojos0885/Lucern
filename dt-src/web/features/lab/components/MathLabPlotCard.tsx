"use client";

import {
  memo,
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import {
  compileSafeMathExprDetailed,
  computeNiceTicks,
  numericalDefiniteIntegral,
  numericalDerivative,
  type CompiledMathFn,
  type MathLabPayloadV2,
} from "@/lib/math-lab-eval";
import type { LabLiveStore } from "@/features/lab/model/lab-live-store";
import { formatLabLegendForInline } from "@/features/lab/model/lab-math-format";
import { SvgMathTspans } from "@/features/whiteboard/charts/WbChartHeader";
import { SVG_MATH_TEXT_STYLE } from "@/features/whiteboard/lib/exportSvgAsset";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { exportStaticLabSvg } from "@/features/lab/model/export-lab-svg";
export { exportStaticLabSvg };
import "@/components/visualize/svg-theme.css";
import "@/features/lab/lab.css";

export const LAB_COLOR_SLOTS = [
  { key: "cobalt", className: "c-blue", dashArray: undefined },
  { key: "teal", className: "c-teal", dashArray: "9 4" },
  { key: "amber", className: "c-amber", dashArray: "8 3 2 3" },
  { key: "purple", className: "c-purple", dashArray: "4 3" },
  { key: "rose", className: "c-red", dashArray: "10 3 2 3 2 3" },
] as const;

export function resolveLabColorSlot(color: string | undefined, idx: number) {
  const normalized = (color || "").toLowerCase();
  if (normalized === "cobalt" || normalized === "blue" || normalized === "c-blue") {
    return LAB_COLOR_SLOTS[0];
  }
  if (normalized === "teal" || normalized === "emerald" || normalized === "c-teal") {
    return LAB_COLOR_SLOTS[1];
  }
  if (normalized === "amber" || normalized === "c-amber") {
    return LAB_COLOR_SLOTS[2];
  }
  if (normalized === "purple" || normalized === "c-purple") {
    return LAB_COLOR_SLOTS[3];
  }
  if (normalized === "rose" || normalized === "red" || normalized === "c-red") {
    return LAB_COLOR_SLOTS[4];
  }
  return LAB_COLOR_SLOTS[idx % LAB_COLOR_SLOTS.length];
}

export interface MathLabReadoutSummary {
  tangentText?: string;
  integralText?: string;
  riemannText?: string;
  matrixText?: string;
}

export interface MathLabPlotCardProps {
  payload: MathLabPayloadV2;
  store: LabLiveStore;
  zh: boolean;
  compact?: boolean;
  onSvgMount?: (node: SVGSVGElement | null) => void;
  onInteractionStart?: () => void;
  onReadoutChange?: (summary: MathLabReadoutSummary) => void;
  dragHint?: string;
  topRightAction?: ReactNode;
  integratedHeader?: boolean;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}

function factorial(n: number): number {
  let acc = 1;
  for (let i = 2; i <= n; i++) acc *= i;
  return acc;
}

/** Numerically stable k-th central difference derivative for Taylor approximation (k <= 8). */
function kthDerivative(fn: (x: number) => number, x0: number, k: number): number {
  if (k === 0) return fn(x0);
  if (k === 1) return numericalDerivative(fn, x0, 1e-4);
  const h = k <= 2 ? 1e-3 : k <= 4 ? 2.5e-2 : k <= 6 ? 8e-2 : 1.6e-1;
  // Binomial central difference: sum_{j=0..k} (-1)^j C(k, j) f(x0 + (k/2 - j)h) / h^k
  let sum = 0;
  let binom = 1;
  for (let j = 0; j <= k; j++) {
    if (j > 0) binom = (binom * (k - j + 1)) / j;
    const sign = j % 2 === 0 ? 1 : -1;
    const val = fn(x0 + (k / 2 - j) * h);
    if (!Number.isFinite(val)) return Number.NaN;
    sum += sign * binom * val;
  }
  return sum / Math.pow(h, k);
}

/** Build a stable Fourier series evaluator of order N on [-L, L]. */
function buildFourierEvaluator(
  fn: (x: number) => number,
  order: number,
  halfPeriod: number,
): (x: number) => number {
  const L = Math.max(0.5, halfPeriod);
  const N = clamp(Math.round(order), 1, 12);
  const samples = 96;
  const dx = (2 * L) / samples;
  let a0 = 0;
  const ak: number[] = new Array(N + 1).fill(0);
  const bk: number[] = new Array(N + 1).fill(0);

  for (let i = 0; i < samples; i++) {
    const x = -L + (i + 0.5) * dx;
    const y = fn(x);
    if (!Number.isFinite(y)) continue;
    a0 += y * dx;
    for (let k = 1; k <= N; k++) {
      const ang = (k * Math.PI * x) / L;
      ak[k] += y * Math.cos(ang) * dx;
      bk[k] += y * Math.sin(ang) * dx;
    }
  }
  a0 /= 2 * L;
  for (let k = 1; k <= N; k++) {
    ak[k] /= L;
    bk[k] /= L;
  }

  return (x: number) => {
    let s = a0;
    for (let k = 1; k <= N; k++) {
      const ang = (k * Math.PI * x) / L;
      s += ak[k] * Math.cos(ang) + bk[k] * Math.sin(ang);
    }
    return s;
  };
}

/** Build a Taylor polynomial evaluator around `center` up to `order` (capped for stability). */
function buildTaylorEvaluator(
  fn: (x: number) => number,
  center: number,
  order: number,
): (x: number) => number {
  const N = clamp(Math.round(order), 1, 12);
  const maxFiniteOrder = Math.min(N, 8);
  const coeffs: number[] = [];
  for (let k = 0; k <= maxFiniteOrder; k++) {
    const dk = kthDerivative(fn, center, k);
    coeffs.push(Number.isFinite(dk) ? dk / factorial(k) : 0);
  }
  return (x: number) => {
    const dx = x - center;
    let total = 0;
    let pow = 1;
    for (let k = 0; k < coeffs.length; k++) {
      total += coeffs[k] * pow;
      pow *= dx;
    }
    return total;
  };
}

interface CompiledFnItem {
  label: string;
  evalFn: CompiledMathFn;
  slot: (typeof LAB_COLOR_SLOTS)[number];
}

interface CompiledVecItem {
  label: string;
  evalX: CompiledMathFn;
  evalY: CompiledMathFn;
  slot: (typeof LAB_COLOR_SLOTS)[number];
}

interface CompiledParametricItem {
  label: string;
  evalX: CompiledMathFn;
  evalY: CompiledMathFn;
  tMin: number;
  tMax: number;
  steps: number;
  slot: (typeof LAB_COLOR_SLOTS)[number];
}

interface CompiledPolarItem {
  label: string;
  evalR: CompiledMathFn;
  thetaMin: number;
  thetaMax: number;
  steps: number;
  slot: (typeof LAB_COLOR_SLOTS)[number];
}

export const MathLabPlotCard = memo(function MathLabPlotCard({
  payload,
  store,
  zh,
  compact = false,
  onSvgMount,
  onInteractionStart,
  dragHint,
  topRightAction,
  integratedHeader = false,
}: MathLabPlotCardProps) {
  const { t } = useTranslation();
  const clipId = useId();
  const internalSvgRef = useRef<SVGSVGElement | null>(null);
  const plotBoxRef = useRef<HTMLDivElement | null>(null);
  const [draggingTangent, setDraggingTangent] = useState(false);
  const [boxSize, setBoxSize] = useState<{ w: number; h: number }>({
    w: compact ? 380 : 680,
    h: compact ? 285 : 360,
  });

  // Subscribe ONLY inside this memoized plot leaf -> 60fps drag with 0 outer shell re-renders
  const live = useSyncExternalStore(
    store.subscribeAll,
    store.getSnapshot,
    store.getSnapshot,
  );

  useEffect(() => {
    const node = plotBoxRef.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (!rect || rect.width < 120 || rect.height < 80) return;
      const w = Math.round(rect.width);
      const h = Math.max(140, Math.round(rect.height));
      setBoxSize((prev) =>
        Math.abs(prev.w - w) < 2 && Math.abs(prev.h - h) < 2 ? prev : { w, h },
      );
    });
    ro.observe(node);
    return () => ro.disconnect();
  }, []);

  const setSvgRef = useCallback(
    (node: SVGSVGElement | null) => {
      internalSvgRef.current = node;
      onSvgMount?.(node);
    },
    [onSvgMount],
  );

  // Compile all payload formulas ONLY when `payload` changes (0 recompiles during slider drag)
  const compiledFunctions = useMemo<CompiledFnItem[]>(() => {
    const out: CompiledFnItem[] = [];
    for (let idx = 0; idx < (payload.functions ?? []).length; idx++) {
      const spec = payload.functions![idx];
      const res = compileSafeMathExprDetailed(spec.expr);
      if (res.ok) {
        out.push({
          label: spec.label || spec.expr,
          evalFn: res.fn,
          slot: resolveLabColorSlot(spec.color, idx),
        });
      }
    }
    return out;
  }, [payload.functions]);

  const compiledVectors = useMemo<CompiledVecItem[]>(() => {
    const out: CompiledVecItem[] = [];
    for (let idx = 0; idx < (payload.vectors ?? []).length; idx++) {
      const spec = payload.vectors![idx];
      const rx = compileSafeMathExprDetailed(spec.x);
      const ry = compileSafeMathExprDetailed(spec.y);
      if (rx.ok && ry.ok) {
        out.push({
          label: spec.label || `v${idx + 1}`,
          evalX: rx.fn,
          evalY: ry.fn,
          slot: resolveLabColorSlot(spec.color, idx),
        });
      }
    }
    return out;
  }, [payload.vectors]);

  const compiledParametric = useMemo<CompiledParametricItem[]>(() => {
    const out: CompiledParametricItem[] = [];
    for (let idx = 0; idx < (payload.parametric ?? []).length; idx++) {
      const spec = payload.parametric![idx];
      const rx = compileSafeMathExprDetailed(spec.x_expr);
      const ry = compileSafeMathExprDetailed(spec.y_expr);
      if (rx.ok && ry.ok) {
        out.push({
          label: spec.label || `(${spec.x_expr}, ${spec.y_expr})`,
          evalX: rx.fn,
          evalY: ry.fn,
          tMin: Number.isFinite(spec.t_min) ? spec.t_min! : 0,
          tMax: Number.isFinite(spec.t_max) ? spec.t_max! : Math.PI * 2,
          steps: clamp(Math.round(spec.steps ?? 200), 24, 240),
          slot: resolveLabColorSlot(spec.color, idx),
        });
      }
    }
    return out;
  }, [payload.parametric]);

  const compiledPolar = useMemo<CompiledPolarItem[]>(() => {
    const out: CompiledPolarItem[] = [];
    for (let idx = 0; idx < (payload.polar ?? []).length; idx++) {
      const spec = payload.polar![idx];
      const rr = compileSafeMathExprDetailed(spec.r_expr);
      if (rr.ok) {
        out.push({
          label: spec.label || `r = ${spec.r_expr}`,
          evalR: rr.fn,
          thetaMin: Number.isFinite(spec.theta_min) ? spec.theta_min! : 0,
          thetaMax: Number.isFinite(spec.theta_max) ? spec.theta_max! : Math.PI * 2,
          steps: clamp(Math.round(spec.steps ?? 200), 24, 240),
          slot: resolveLabColorSlot(spec.color, idx + 1),
        });
      }
    }
    return out;
  }, [payload.polar]);

  const compiledMatrix = useMemo(() => {
    const mat = payload.matrix;
    if (!mat?.enabled) return null;
    const e00 = compileSafeMathExprDetailed(mat.entries[0][0]);
    const e01 = compileSafeMathExprDetailed(mat.entries[0][1]);
    const e10 = compileSafeMathExprDetailed(mat.entries[1][0]);
    const e11 = compileSafeMathExprDetailed(mat.entries[1][1]);
    if (!e00.ok || !e01.ok || !e10.ok || !e11.ok) return null;
    return {
      a: e00.fn,
      b: e01.fn,
      c: e10.fn,
      d: e11.fn,
      showGrid: mat.show_grid !== false,
      showEigenvectors: mat.show_eigenvectors !== false,
    };
  }, [payload.matrix]);

  const compiledVectorField = useMemo(() => {
    const vf = payload.vector_field;
    if (!vf?.enabled) return null;
    const rdx = compileSafeMathExprDetailed(vf.dx_expr);
    const rdy = compileSafeMathExprDetailed(vf.dy_expr);
    if (!rdx.ok || !rdy.ok) return null;
    return {
      dx: rdx.fn,
      dy: rdy.fn,
      grid: clamp(Math.round(vf.grid ?? 9), 5, 11),
      slot: resolveLabColorSlot(vf.color, 2),
      label: vf.label || `F = (${vf.dx_expr}, ${vf.dy_expr})`,
    };
  }, [payload.vector_field]);

  const compiledSeriesCustom = useMemo(() => {
    if (!payload.series?.enabled || !payload.series.expr) return null;
    const res = compileSafeMathExprDetailed(payload.series.expr);
    return res.ok ? res.fn : null;
  }, [payload.series]);

  // Build null-prototype evaluation scratch env (0 prototype overhead per frame)
  const evalEnv = useMemo(() => {
    const env: Record<string, number> = Object.create(null);
    for (const p of payload.params ?? []) {
      env[p.name] = p.initial;
    }
    for (const [k, v] of Object.entries(live.params)) {
      if (Number.isFinite(v)) env[k] = v;
    }
    return env;
  }, [payload.params, live.params]);

  // Safe viewport math with zero-span protection (`xMax === xMin` guard) & dynamic Y auto-framing
  const rawView = payload.view;
  const xMin = Number.isFinite(rawView.x_min) ? rawView.x_min : -5;
  const xMax =
    Number.isFinite(rawView.x_max) && rawView.x_max > xMin
      ? rawView.x_max
      : xMin + 10;
  const rawYMin = Number.isFinite(rawView.y_min) ? rawView.y_min : -5;
  const rawYMax =
    Number.isFinite(rawView.y_max) && rawView.y_max > rawYMin
      ? rawView.y_max
      : rawYMin + 10;
  const xSpan = xMax - xMin;
  const tangentX = clamp(live.tangentX, xMin, xMax);

  const [yMin, yMax] = useMemo<[number, number]>(() => {
    const shouldAutoFrame =
      compiledFunctions.length > 0 &&
      compiledPolar.length === 0 &&
      !compiledVectorField &&
      !compiledMatrix;
    if (!shouldAutoFrame) {
      return [rawYMin, rawYMax];
    }

    const scratch: Record<string, number> = Object.assign(Object.create(null), evalEnv);
    const allSamples: number[] = [];
    const safeSample = (fn: CompiledMathFn, x: number): number | null => {
      scratch.x = x;
      const y = fn(scratch);
      return Number.isFinite(y) && Math.abs(y) < 1e6 ? y : null;
    };

    const STEPS = 84;
    for (const item of compiledFunctions) {
      const pts: Array<{ x: number; y: number }> = [];
      for (let i = 0; i <= STEPS; i++) {
        const x = xMin + (xSpan * i) / STEPS;
        const y = safeSample(item.evalFn, x);
        if (y !== null) pts.push({ x, y });
      }
      if (pts.length === 0) continue;

      const sorted = pts.map((p) => p.y).sort((a, b) => a - b);
      const q1 = sorted[Math.floor(sorted.length * 0.15)] ?? sorted[0];
      const q3 = sorted[Math.floor(sorted.length * 0.85)] ?? sorted[sorted.length - 1];
      const iqr = Math.max(1, q3 - q1);
      const loFence = q1 - 4 * iqr;
      const hiFence = q3 + 4 * iqr;
      const filtered: Array<{ x: number; y: number }> = [];
      for (let i = 0; i < pts.length; i++) {
        const p = pts[i];
        const prev = i > 0 ? pts[i - 1] : null;
        const next = i + 1 < pts.length ? pts[i + 1] : null;
        const jumpPrev = prev ? Math.abs(p.y - prev.y) > iqr * 3.5 : false;
        const jumpNext = next ? Math.abs(p.y - next.y) > iqr * 3.5 : false;
        const isSpike = (p.y < loFence || p.y > hiFence) && (jumpPrev || jumpNext);
        if (!isSpike) {
          filtered.push(p);
          allSamples.push(p.y);
        }
      }

      // Refine numerical local extrema / vertices
      for (let i = 1; i + 1 < filtered.length; i++) {
        const yL = filtered[i - 1].y;
        const yM = filtered[i].y;
        const yR = filtered[i + 1].y;
        if ((yM >= yL && yM >= yR) || (yM <= yL && yM <= yR)) {
          const xL = filtered[i - 1].x;
          const xR = filtered[i + 1].x;
          for (const f of [0.25, 0.5, 0.75]) {
            const yr = safeSample(item.evalFn, xL + (xR - xL) * f);
            if (yr !== null && yr >= loFence && yr <= hiFence) allSamples.push(yr);
          }
        }
      }
    }

    if (payload.tangent?.enabled && compiledFunctions.length > 0) {
      const fIdx = clamp(payload.tangent.func_index ?? 0, 0, compiledFunctions.length - 1);
      const target = compiledFunctions[fIdx];
      const yt = safeSample(target.evalFn, tangentX);
      if (yt !== null) allSamples.push(yt);
      const secH = payload.tangent.secant_h;
      if (typeof secH === "number" && Number.isFinite(secH) && Math.abs(secH) > 1e-4) {
        const yh = safeSample(target.evalFn, clamp(tangentX + secH, xMin, xMax));
        if (yh !== null) allSamples.push(yh);
      }
    }

    if (allSamples.length === 0) {
      return [rawYMin, rawYMax];
    }

    let minY = Math.min(...allSamples);
    let maxY = Math.max(...allSamples);
    if (minY > 0 && minY <= (maxY - minY) * 0.6 + 1.5) minY = 0;
    if (maxY < 0 && -maxY <= (maxY - minY) * 0.6 + 1.5) maxY = 0;

    const span = Math.max(1e-3, maxY - minY);
    const pad = Math.max(0.5, span * 0.14);
    const lowerBound =
      minY < 0
        ? Math.min(minY - pad, -Math.max(2, span * 0.16))
        : minY - pad;
    const framedMin = Math.floor(lowerBound * 4) / 4;
    const framedMax = Math.ceil((maxY + pad) * 4) / 4;
    return framedMax > framedMin ? [framedMin, framedMax] : [rawYMin, rawYMax];
  }, [
    compiledFunctions,
    compiledMatrix,
    compiledPolar.length,
    compiledVectorField,
    evalEnv,
    payload.tangent,
    rawYMax,
    rawYMin,
    tangentX,
    xMax,
    xMin,
    xSpan,
  ]);
  const ySpan = yMax - yMin;

  const W = boxSize.w;
  const H = boxSize.h;
  const PAD_L = W <= 420 ? 38 : 44;
  const PAD_R = W <= 420 ? 14 : 18;
  const PAD_T = W <= 420 ? 14 : 16;
  const PAD_B = W <= 420 ? 28 : 30;
  const plotW = Math.max(40, W - PAD_L - PAD_R);
  const plotH = Math.max(40, H - PAD_T - PAD_B);

  const toSvgX = useCallback(
    (x: number) => PAD_L + ((x - xMin) / xSpan) * plotW,
    [PAD_L, plotW, xMin, xSpan],
  );
  const toSvgY = useCallback(
    (y: number) => PAD_T + (1 - (y - yMin) / ySpan) * plotH,
    [PAD_T, plotH, yMin, ySpan],
  );

  const xTicks = useMemo(
    () => computeNiceTicks(xMin, xMax, W <= 420 ? 5 : 8),
    [xMin, xMax, W],
  );
  const yTicks = useMemo(
    () => computeNiceTicks(yMin, yMax, W <= 420 ? 5 : 6),
    [yMin, yMax, W],
  );

  const fromClientToMathX = useCallback(
    (clientX: number): number => {
      const svg = internalSvgRef.current;
      if (!svg) return tangentX;
      const rect = svg.getBoundingClientRect();
      const relX = ((clientX - rect.left) / Math.max(1, rect.width)) * W;
      const mathX = xMin + ((relX - PAD_L) / plotW) * xSpan;
      return clamp(Math.round(mathX * 100) / 100, xMin, xMax);
    },
    [PAD_L, W, plotW, tangentX, xMax, xMin, xSpan],
  );

  // Sample Cartesian curves with discontinuity detection
  const samplePolyline = useCallback(
    (fnX: (x: number) => number, samples = 220): string[] => {
      const segments: string[][] = [[]];
      let prevY: number | null = null;
      for (let i = 0; i <= samples; i++) {
        const x = xMin + (xSpan * i) / samples;
        const y = fnX(x);
        if (!Number.isFinite(y) || y < yMin - ySpan * 1.5 || y > yMax + ySpan * 1.5) {
          if (segments[segments.length - 1].length > 0) segments.push([]);
          prevY = null;
          continue;
        }
        if (prevY !== null && Math.abs(y - prevY) > ySpan * 1.2) {
          segments.push([]);
        }
        segments[segments.length - 1].push(
          `${toSvgX(x).toFixed(1)},${toSvgY(y).toFixed(1)}`,
        );
        prevY = y;
      }
      return segments.filter((seg) => seg.length >= 2).map((seg) => seg.join(" "));
    },
    [toSvgX, toSvgY, xMin, xSpan, yMax, yMin, ySpan],
  );

  const curves = useMemo(() => {
    const scratch: Record<string, number> = Object.assign(Object.create(null), evalEnv);
    return compiledFunctions.map((item) => ({
      label: item.label,
      slot: item.slot,
      polylines: samplePolyline((x) => {
        scratch.x = x;
        return item.evalFn(scratch);
      }),
    }));
  }, [compiledFunctions, evalEnv, samplePolyline]);

  // Parametric curves (x(t), y(t))
  const parametricCurves = useMemo(() => {
    const scratch: Record<string, number> = Object.assign(Object.create(null), evalEnv);
    return compiledParametric.map((item) => {
      const segments: string[][] = [[]];
      for (let i = 0; i <= item.steps; i++) {
        const t = item.tMin + ((item.tMax - item.tMin) * i) / item.steps;
        scratch.t = t;
        const px = item.evalX(scratch);
        const py = item.evalY(scratch);
        if (
          !Number.isFinite(px) ||
          !Number.isFinite(py) ||
          px < xMin - xSpan ||
          px > xMax + xSpan ||
          py < yMin - ySpan ||
          py > yMax + ySpan
        ) {
          if (segments[segments.length - 1].length > 0) segments.push([]);
          continue;
        }
        segments[segments.length - 1].push(
          `${toSvgX(px).toFixed(1)},${toSvgY(py).toFixed(1)}`,
        );
      }
      return {
        label: item.label,
        slot: item.slot,
        polylines: segments.filter((s) => s.length >= 2).map((s) => s.join(" ")),
      };
    });
  }, [compiledParametric, evalEnv, toSvgX, toSvgY, xMax, xMin, xSpan, yMax, yMin, ySpan]);

  // Polar curves r(theta)
  const polarCurves = useMemo(() => {
    const scratch: Record<string, number> = Object.assign(Object.create(null), evalEnv);
    return compiledPolar.map((item) => {
      const segments: string[][] = [[]];
      for (let i = 0; i <= item.steps; i++) {
        const th = item.thetaMin + ((item.thetaMax - item.thetaMin) * i) / item.steps;
        scratch.theta = th;
        const r = item.evalR(scratch);
        const px = r * Math.cos(th);
        const py = r * Math.sin(th);
        if (
          !Number.isFinite(px) ||
          !Number.isFinite(py) ||
          px < xMin - xSpan ||
          px > xMax + xSpan ||
          py < yMin - ySpan ||
          py > yMax + ySpan
        ) {
          if (segments[segments.length - 1].length > 0) segments.push([]);
          continue;
        }
        segments[segments.length - 1].push(
          `${toSvgX(px).toFixed(1)},${toSvgY(py).toFixed(1)}`,
        );
      }
      return {
        label: item.label,
        slot: item.slot,
        polylines: segments.filter((s) => s.length >= 2).map((s) => s.join(" ")),
      };
    });
  }, [compiledPolar, evalEnv, toSvgX, toSvgY, xMax, xMin, xSpan, yMax, yMin, ySpan]);

  // Taylor / Fourier series overlay
  const seriesOverlay = useMemo(() => {
    const spec = payload.series;
    if (!spec?.enabled) return null;
    const targetFn =
      compiledSeriesCustom ??
      compiledFunctions[clamp(spec.func_index ?? 0, 0, Math.max(0, compiledFunctions.length - 1))]
        ?.evalFn;
    if (!targetFn) return null;
    const scratch: Record<string, number> = Object.assign(Object.create(null), evalEnv);
    const fnX = (x: number) => {
      scratch.x = x;
      return targetFn(scratch);
    };
    const center = Object.hasOwn(evalEnv, "c") ? evalEnv.c : spec.center ?? 0;
    const approxFn =
      spec.kind === "fourier"
        ? buildFourierEvaluator(fnX, spec.order, (spec.period ?? Math.PI * 2) / 2)
        : buildTaylorEvaluator(fnX, center, spec.order);
    return {
      label: spec.label || `${spec.kind === "fourier" ? "Fourier" : "Taylor"} N=${spec.order}`,
      slot: resolveLabColorSlot(spec.color, 4),
      polylines: samplePolyline(approxFn, 200),
    };
  }, [payload.series, compiledSeriesCustom, compiledFunctions, evalEnv, samplePolyline]);

  // Definite Integral + Fixed Clamp (`clamp(y, yMin - ySpan, yMax + ySpan)`) + Riemann Sums
  const integralOverlay = useMemo(() => {
    if (!payload.integral?.enabled || compiledFunctions.length === 0) return null;
    const fIdx = clamp(payload.integral.func_index ?? 0, 0, compiledFunctions.length - 1);
    const target = compiledFunctions[fIdx];
    const a = payload.integral.from ?? xMin * 0.4;
    const b = payload.integral.to ?? xMax * 0.4;
    const scratch: Record<string, number> = Object.assign(Object.create(null), evalEnv);
    const fnX = (x: number) => {
      scratch.x = x;
      return target.evalFn(scratch);
    };
    const area = numericalDefiniteIntegral(fnX, a, b, 100);
    const N = 80;
    const pts: string[] = [`M ${toSvgX(a).toFixed(1)} ${toSvgY(0).toFixed(1)}`];
    for (let i = 0; i <= N; i++) {
      const x = a + ((b - a) * i) / N;
      const y = fnX(x);
      const safeY = Number.isFinite(y) ? clamp(y, yMin - ySpan, yMax + ySpan) : 0;
      pts.push(`L ${toSvgX(x).toFixed(1)} ${toSvgY(safeY).toFixed(1)}`);
    }
    pts.push(`L ${toSvgX(b).toFixed(1)} ${toSvgY(0).toFixed(1)} Z`);

    const rule = payload.integral.riemann_rule ?? "none";
    const riemannRects: Array<{ pathD: string }> = [];
    let riemannSum: number | null = null;
    if (rule !== "none" && Math.abs(b - a) > 1e-6) {
      const rn = clamp(Math.round(payload.integral.riemann_n ?? 12), 2, 80);
      const dx = (b - a) / rn;
      let acc = 0;
      const yZero = toSvgY(0);
      for (let i = 0; i < rn; i++) {
        const x1 = a + i * dx;
        const x2 = x1 + dx;
        if (rule === "trapezoid") {
          const y1 = fnX(x1);
          const y2 = fnX(x2);
          if (!Number.isFinite(y1) || !Number.isFinite(y2)) continue;
          acc += ((y1 + y2) * 0.5) * dx;
          const sy1 = toSvgY(clamp(y1, yMin - ySpan, yMax + ySpan));
          const sy2 = toSvgY(clamp(y2, yMin - ySpan, yMax + ySpan));
          riemannRects.push({
            pathD: `M ${toSvgX(x1).toFixed(1)} ${yZero.toFixed(1)} L ${toSvgX(x1).toFixed(1)} ${sy1.toFixed(1)} L ${toSvgX(x2).toFixed(1)} ${sy2.toFixed(1)} L ${toSvgX(x2).toFixed(1)} ${yZero.toFixed(1)} Z`,
          });
        } else {
          const sampleX = rule === "left" ? x1 : rule === "right" ? x2 : (x1 + x2) * 0.5;
          const y = fnX(sampleX);
          if (!Number.isFinite(y)) continue;
          acc += y * dx;
          const sy = toSvgY(clamp(y, yMin - ySpan, yMax + ySpan));
          const sx1 = toSvgX(Math.min(x1, x2));
          const sx2 = toSvgX(Math.max(x1, x2));
          riemannRects.push({
            pathD: `M ${sx1.toFixed(1)} ${yZero.toFixed(1)} L ${sx1.toFixed(1)} ${sy.toFixed(1)} L ${sx2.toFixed(1)} ${sy.toFixed(1)} L ${sx2.toFixed(1)} ${yZero.toFixed(1)} Z`,
          });
        }
      }
      riemannSum = acc;
    }

    return {
      pathD: pts.join(" "),
      riemannRects,
      riemannSum,
      readout: t("lab.plot.integralReadout", {
        a: a.toFixed(2),
        b: b.toFixed(2),
        area: area.toFixed(3),
      }),
      riemannReadout:
        riemannSum !== null
          ? t("lab.plot.riemannReadout", {
              rule,
              n: clamp(Math.round(payload.integral.riemann_n ?? 12), 2, 80),
              sum: riemannSum.toFixed(3),
            })
          : null,
    };
  }, [payload.integral, compiledFunctions, evalEnv, t, toSvgX, toSvgY, xMax, xMin, yMax, yMin, ySpan]);

  // Derivative curve f'(x) + Tangent + Optional Secant h -> 0
  const tangentOverlay = useMemo(() => {
    if (!payload.tangent?.enabled || compiledFunctions.length === 0) return null;
    const fIdx = clamp(payload.tangent.func_index ?? 0, 0, compiledFunctions.length - 1);
    const target = compiledFunctions[fIdx];
    const scratch: Record<string, number> = Object.assign(Object.create(null), evalEnv);
    const fnX = (x: number) => {
      scratch.x = x;
      return target.evalFn(scratch);
    };
    const y0 = fnX(tangentX);
    const slope = numericalDerivative(fnX, tangentX);
    if (!Number.isFinite(y0) || !Number.isFinite(slope)) return null;

    const derivativePolylines = payload.tangent.show_derivative
      ? samplePolyline((x) => numericalDerivative(fnX, x, 1e-4), 160)
      : [];

    let secantLine: { x1: number; y1: number; x2: number; y2: number; qx: number; qy: number; slope: number } | null = null;
    const secH = payload.tangent.secant_h;
    if (typeof secH === "number" && Number.isFinite(secH) && Math.abs(secH) > 1e-4) {
      const xh = tangentX + secH;
      const yh = fnX(xh);
      if (Number.isFinite(yh)) {
        const secSlope = (yh - y0) / secH;
        secantLine = {
          x1: toSvgX(xMin),
          y1: toSvgY(y0 + secSlope * (xMin - tangentX)),
          x2: toSvgX(xMax),
          y2: toSvgY(y0 + secSlope * (xMax - tangentX)),
          qx: toSvgX(xh),
          qy: toSvgY(yh),
          slope: secSlope,
        };
      }
    }

    return {
      px: toSvgX(tangentX),
      py: toSvgY(y0),
      x1: toSvgX(xMin),
      y1: toSvgY(y0 + slope * (xMin - tangentX)),
      x2: toSvgX(xMax),
      y2: toSvgY(y0 + slope * (xMax - tangentX)),
      derivativePolylines,
      secantLine,
      readout: t("lab.plot.tangentReadout", {
        x0: tangentX.toFixed(2),
        y0: y0.toFixed(2),
        slope: slope.toFixed(2),
      }),
    };
  }, [payload.tangent, compiledFunctions, evalEnv, samplePolyline, t, tangentX, toSvgX, toSvgY, xMax, xMin]);

  // 2x2 Matrix linear transformation grid + det(A) + real eigenvectors
  const matrixOverlay = useMemo(() => {
    if (!compiledMatrix) return null;
    const a = compiledMatrix.a(evalEnv);
    const b = compiledMatrix.b(evalEnv);
    const c = compiledMatrix.c(evalEnv);
    const d = compiledMatrix.d(evalEnv);
    if (![a, b, c, d].every(Number.isFinite)) return null;
    const det = a * d - b * c;
    const trace = a + d;
    const disc = trace * trace - 4 * det;

    const tx = (u: number, v: number) => a * u + b * v;
    const ty = (u: number, v: number) => c * u + d * v;

    const gridLines: Array<{ x1: number; y1: number; x2: number; y2: number }> = [];
    if (compiledMatrix.showGrid) {
      for (let k = -3; k <= 3; k++) {
        gridLines.push({
          x1: toSvgX(tx(k, -3)),
          y1: toSvgY(ty(k, -3)),
          x2: toSvgX(tx(k, 3)),
          y2: toSvgY(ty(k, 3)),
        });
        gridLines.push({
          x1: toSvgX(tx(-3, k)),
          y1: toSvgY(ty(-3, k)),
          x2: toSvgX(tx(3, k)),
          y2: toSvgY(ty(3, k)),
        });
      }
    }

    const unitSquarePath = [
      `M ${toSvgX(0).toFixed(1)} ${toSvgY(0).toFixed(1)}`,
      `L ${toSvgX(a).toFixed(1)} ${toSvgY(c).toFixed(1)}`,
      `L ${toSvgX(a + b).toFixed(1)} ${toSvgY(c + d).toFixed(1)}`,
      `L ${toSvgX(b).toFixed(1)} ${toSvgY(d).toFixed(1)} Z`,
    ].join(" ");

    const eigenLines: Array<{ x1: number; y1: number; x2: number; y2: number; lambda: number }> = [];
    if (compiledMatrix.showEigenvectors && disc >= 0) {
      const sqrtDisc = Math.sqrt(disc);
      const lambdas =
        Math.abs(sqrtDisc) < 1e-6
          ? [trace / 2]
          : [(trace + sqrtDisc) / 2, (trace - sqrtDisc) / 2];
      for (const lam of lambdas) {
        let vx = b;
        let vy = lam - a;
        if (Math.hypot(vx, vy) < 1e-6) {
          vx = lam - d;
          vy = c;
        }
        const norm = Math.hypot(vx, vy);
        if (norm > 1e-6) {
          const ux = (vx / norm) * 3.5;
          const uy = (vy / norm) * 3.5;
          eigenLines.push({
            x1: toSvgX(-ux),
            y1: toSvgY(-uy),
            x2: toSvgX(ux),
            y2: toSvgY(uy),
            lambda: lam,
          });
        }
      }
    }

    return {
      det,
      gridLines,
      unitSquarePath,
      eigenLines,
      readout: `$\\det(A) = ${det.toFixed(2)}$ · $\\operatorname{tr}(A) = ${trace.toFixed(2)}$`,
    };
  }, [compiledMatrix, evalEnv, toSvgX, toSvgY]);

  // 2D Vector field (strictly capped at 11x11 = 121 arrows)
  const vectorFieldArrows = useMemo(() => {
    if (!compiledVectorField) return [];
    const n = compiledVectorField.grid;
    const out: Array<{ x1: number; y1: number; x2: number; y2: number; head: string }> = [];
    const scratch: Record<string, number> = Object.assign(Object.create(null), evalEnv);
    const cellW = plotW / (n + 1);
    const cellH = plotH / (n + 1);
    const maxLen = Math.min(cellW, cellH) * 0.72;

    for (let ix = 1; ix <= n; ix++) {
      for (let iy = 1; iy <= n; iy++) {
        const mx = xMin + (xSpan * ix) / (n + 1);
        const my = yMin + (ySpan * iy) / (n + 1);
        scratch.x = mx;
        scratch.y = my;
        const dx = compiledVectorField.dx(scratch);
        const dy = compiledVectorField.dy(scratch);
        if (!Number.isFinite(dx) || !Number.isFinite(dy)) continue;
        const mag = Math.hypot(dx, dy);
        if (mag < 1e-6) continue;
        const x1 = toSvgX(mx);
        const y1 = toSvgY(my);
        const scale = (maxLen * Math.min(1, Math.log1p(mag) / 2.2)) / mag;
        const sx = dx * scale;
        const sy = -dy * scale;
        const x2 = x1 + sx;
        const y2 = y1 + sy;
        const ang = Math.atan2(y2 - y1, x2 - x1);
        const hl = 5.5;
        const ax = x2 - hl * Math.cos(ang - Math.PI / 6);
        const ay = y2 - hl * Math.sin(ang - Math.PI / 6);
        const bx = x2 - hl * Math.cos(ang + Math.PI / 6);
        const by = y2 - hl * Math.sin(ang + Math.PI / 6);
        out.push({
          x1,
          y1,
          x2,
          y2,
          head: `${x2.toFixed(1)},${y2.toFixed(1)} ${ax.toFixed(1)},${ay.toFixed(1)} ${bx.toFixed(1)},${by.toFixed(1)}`,
        });
      }
    }
    return out;
  }, [compiledVectorField, evalEnv, plotH, plotW, toSvgX, toSvgY, xMin, xSpan, yMin, ySpan]);

  const handleSvgPointerMove = useCallback(
    (e: PointerEvent<SVGSVGElement>) => {
      if (!draggingTangent) return;
      store.setTangentX(fromClientToMathX(e.clientX));
    },
    [draggingTangent, fromClientToMathX, store],
  );

  const handleSvgPointerUp = useCallback(
    (e: PointerEvent<SVGSVGElement>) => {
      if (!draggingTangent) return;
      try {
        internalSvgRef.current?.releasePointerCapture?.(e.pointerId);
      } catch {
        // ignore if pointer capture was not active
      }
      setDraggingTangent(false);
      store.commit();
    },
    [draggingTangent, store],
  );

  const handleStartDrag = useCallback(
    (e: PointerEvent<SVGGElement>) => {
      onInteractionStart?.();
      try {
        internalSvgRef.current?.setPointerCapture?.(e.pointerId);
      } catch {
        // ignore
      }
      setDraggingTangent(true);
    },
    [onInteractionStart],
  );

  const handleHandleKeyDown = useCallback(
    (e: KeyboardEvent<SVGGElement>) => {
      const step = e.shiftKey ? xSpan * 0.005 : xSpan * 0.025;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        onInteractionStart?.();
        store.setTangentX(clamp(Number((tangentX - step).toFixed(3)), xMin, xMax), { immediate: true });
        store.commit();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        onInteractionStart?.();
        store.setTangentX(clamp(Number((tangentX + step).toFixed(3)), xMin, xMax), { immediate: true });
        store.commit();
      } else if (e.key === "Home") {
        e.preventDefault();
        onInteractionStart?.();
        store.setTangentX(xMin, { immediate: true });
        store.commit();
      } else if (e.key === "End") {
        e.preventDefault();
        onInteractionStart?.();
        store.setTangentX(xMax, { immediate: true });
        store.commit();
      }
    },
    [onInteractionStart, store, tangentX, xMax, xMin, xSpan],
  );

  // Guarantee >= 44x44px hit area in screen pixels even inside 380px companion drawer
  const hitRadius = Math.max(22, Math.ceil(22 * (W / Math.max(240, boxSize.w))));

  const legendItems = [
    ...curves.map((c) => ({ label: c.label, slot: c.slot })),
    ...parametricCurves.map((c) => ({ label: c.label, slot: c.slot })),
    ...polarCurves.map((c) => ({ label: c.label, slot: c.slot })),
    ...(seriesOverlay ? [{ label: seriesOverlay.label, slot: seriesOverlay.slot }] : []),
    ...(compiledVectorField
      ? [{ label: compiledVectorField.label, slot: compiledVectorField.slot }]
      : []),
  ];

  const readoutBadges = (
    <div className="flex flex-wrap items-center gap-1.5">
      {tangentOverlay && (
        <span className="inline-flex min-h-[28px] items-center rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 tabular-nums text-[var(--foreground)]">
          <InlineMathText text={tangentOverlay.readout} inlineDisplayMath />
        </span>
      )}
      {integralOverlay && (
        <span className="inline-flex min-h-[28px] items-center rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 tabular-nums text-[var(--foreground)]">
          <InlineMathText text={integralOverlay.readout} inlineDisplayMath />
        </span>
      )}
      {integralOverlay?.riemannReadout && (
        <span className="inline-flex min-h-[28px] items-center rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 tabular-nums text-[var(--muted-foreground)]">
          <InlineMathText text={integralOverlay.riemannReadout} inlineDisplayMath />
        </span>
      )}
      {matrixOverlay && (
        <span className="inline-flex min-h-[28px] items-center rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 tabular-nums text-[var(--foreground)]">
          <InlineMathText text={matrixOverlay.readout} inlineDisplayMath />
        </span>
      )}
    </div>
  );

  const legendBadges = (
    <div className="flex flex-wrap items-center gap-2">
      {legendItems.length > 0 && (
        <span className="shrink-0 text-xs font-medium text-[var(--muted-foreground)]">
          {zh ? "当前曲线" : t("Curves")}
        </span>
      )}
      {legendItems.map((item, idx) => (
        <span
          key={`${item.label}-${idx}`}
          className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border border-border/80 bg-[var(--card)] px-2 py-0.5 font-medium text-[var(--foreground)]"
        >
          <span
            className="dt-svg-root inline-flex shrink-0 items-center"
            style={{ width: 20, height: 8 }}
          >
            <svg
              className={item.slot.className}
              width="20"
              height="8"
              viewBox="0 0 20 8"
              aria-hidden="true"
            >
              <line
                x1="1"
                y1="4"
                x2="19"
                y2="4"
                className="dt-lab-curve"
                strokeWidth="2.4"
                strokeDasharray={item.slot.dashArray}
              />
            </svg>
          </span>
          <InlineMathText
            text={formatLabLegendForInline(item.label)}
            inlineDisplayMath
            className="whitespace-nowrap"
          />
        </span>
      ))}
    </div>
  );

  return (
    <div className={integratedHeader ? "dt-lab-stage flex h-full min-h-0 flex-col tabular-nums" : "dt-lab-stage space-y-2"}>
      {/* Standalone readout strip for inline/compact cards */}
      {!integratedHeader && (tangentOverlay || integralOverlay || matrixOverlay || topRightAction) && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          {readoutBadges}
          {topRightAction ? (
            <div className="ml-auto flex shrink-0 items-center gap-1.5">
              {topRightAction}
            </div>
          ) : null}
        </div>
      )}

      {/* Responsive Warm-Paper Coordinate Plane (keep .dt-svg-root scoped ONLY to the plot canvas, never wrapping the HTML legend!) */}
      <div
        className={
          integratedHeader
            ? "flex h-full flex-col overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)]"
            : "overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)]"
        }
      >
        {integratedHeader && (
          <div className="flex min-h-[46px] flex-wrap items-center justify-between gap-x-3 gap-y-1.5 border-b border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2 text-xs">
            {legendBadges}
            {(tangentOverlay || integralOverlay || matrixOverlay || topRightAction) && (
              <div className="flex flex-wrap items-center gap-1.5">
                {readoutBadges}
                {topRightAction}
              </div>
            )}
          </div>
        )}
        <div
          ref={plotBoxRef}
          className={
            integratedHeader
              ? "dt-svg-root dt-lab-plot-box flex-1 px-1.5 py-1"
              : "dt-svg-root dt-lab-plot-box"
          }
        >
          <svg
            ref={setSvgRef}
            viewBox={`0 0 ${W} ${H}`}
            role="img"
            aria-label={t("lab.plot.planeAria")}
            onPointerMove={handleSvgPointerMove}
            onPointerUp={handleSvgPointerUp}
            onPointerCancel={handleSvgPointerUp}
            className="block h-full w-full select-none touch-none"
          >
            <defs>
              <clipPath id={clipId} data-mathlab-plot-clip="">
                <rect x={PAD_L} y={PAD_T} width={plotW} height={plotH} />
              </clipPath>
            </defs>

            {/* Grid & Axes (WCAG AA var(--muted-foreground) 5.64:1 / 6.04:1) */}
            {xTicks.map((tx) => {
              const sx = toSvgX(tx);
              const isAxis = tx === 0;
              return (
                <g key={`gx-${tx}`}>
                  <line
                    x1={sx}
                    y1={PAD_T}
                    x2={sx}
                    y2={PAD_T + plotH}
                    className={isAxis ? "dt-lab-axis" : "dt-lab-grid"}
                    strokeWidth={isAxis ? 1.5 : 1}
                    strokeOpacity={isAxis ? 0.9 : 0.65}
                  />
                  {!isAxis && (
                    <text
                      x={sx}
                      y={PAD_T + plotH + 17}
                      textAnchor="middle"
                      style={SVG_MATH_TEXT_STYLE}
                      className="ts"
                    >
                      {tx}
                    </text>
                  )}
                </g>
              );
            })}
            {yTicks.map((ty) => {
              const sy = toSvgY(ty);
              const isAxis = ty === 0;
              return (
                <g key={`gy-${ty}`}>
                  <line
                    x1={PAD_L}
                    y1={sy}
                    x2={PAD_L + plotW}
                    y2={sy}
                    className={isAxis ? "dt-lab-axis" : "dt-lab-grid"}
                    strokeWidth={isAxis ? 1.5 : 1}
                    strokeOpacity={isAxis ? 0.9 : 0.65}
                  />
                  {!isAxis && (
                    <text
                      x={PAD_L - 8}
                      y={sy}
                      textAnchor="end"
                      style={SVG_MATH_TEXT_STYLE}
                      className="ts"
                    >
                      {ty}
                    </text>
                  )}
                </g>
              );
            })}

            <g clipPath={`url(#${clipId})`}>
              {/* 2x2 Matrix Transformed Unit Grid & Area */}
              {matrixOverlay && (
                <g className="c-blue">
                  {matrixOverlay.gridLines.map((gl, idx) => (
                    <line
                      key={`mg-${idx}`}
                      x1={gl.x1}
                      y1={gl.y1}
                      x2={gl.x2}
                      y2={gl.y2}
                      className="dt-lab-curve"
                      strokeWidth={1}
                      strokeOpacity={0.32}
                    />
                  ))}
                  <path d={matrixOverlay.unitSquarePath} className="dt-lab-area" strokeWidth={1.4} />
                  {matrixOverlay.eigenLines.map((eg, idx) => (
                    <line
                      key={`eig-${idx}`}
                      x1={eg.x1}
                      y1={eg.y1}
                      x2={eg.x2}
                      y2={eg.y2}
                      className="dt-lab-curve"
                      strokeWidth={1.6}
                      strokeDasharray="6 4"
                    />
                  ))}
                </g>
              )}

              {/* 2D Vector Field */}
              {compiledVectorField && vectorFieldArrows.length > 0 && (
                <g className={compiledVectorField.slot.className}>
                  {vectorFieldArrows.map((arr, idx) => (
                    <g key={`vf-${idx}`}>
                      <line
                        x1={arr.x1}
                        y1={arr.y1}
                        x2={arr.x2}
                        y2={arr.y2}
                        className="dt-lab-vector"
                        strokeWidth={1.4}
                        strokeOpacity={0.78}
                      />
                      <polygon points={arr.head} className="dt-lab-vector-head" />
                    </g>
                  ))}
                </g>
              )}

              {/* Definite Integral Area & Riemann Rectangles (.c-green WCAG AA) */}
              {integralOverlay && (
                <g className="c-green">
                  <path d={integralOverlay.pathD} className="dt-lab-area" strokeWidth={1.2} />
                  {integralOverlay.riemannRects.map((rect, idx) => (
                    <path
                      key={`rm-${idx}`}
                      d={rect.pathD}
                      className="dt-lab-riemann"
                      strokeWidth={1.1}
                    />
                  ))}
                </g>
              )}

              {/* Cartesian Curves */}
              {curves.map((curve, idx) => (
                <g key={`fn-g-${idx}`} className={curve.slot.className}>
                  {curve.polylines.map((pts, sIdx) => (
                    <polyline
                      key={`fn-${idx}-${sIdx}`}
                      className="dt-lab-curve"
                      strokeWidth={2.4}
                      strokeDasharray={curve.slot.dashArray}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      points={pts}
                    />
                  ))}
                </g>
              ))}

              {/* Parametric & Polar Curves */}
              {parametricCurves.map((curve, idx) => (
                <g key={`pm-g-${idx}`} className={curve.slot.className}>
                  {curve.polylines.map((pts, sIdx) => (
                    <polyline
                      key={`pm-${idx}-${sIdx}`}
                      className="dt-lab-curve"
                      strokeWidth={2.3}
                      strokeDasharray={curve.slot.dashArray}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      points={pts}
                    />
                  ))}
                </g>
              ))}
              {polarCurves.map((curve, idx) => (
                <g key={`pl-g-${idx}`} className={curve.slot.className}>
                  {curve.polylines.map((pts, sIdx) => (
                    <polyline
                      key={`pl-${idx}-${sIdx}`}
                      className="dt-lab-curve"
                      strokeWidth={2.3}
                      strokeDasharray={curve.slot.dashArray}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      points={pts}
                    />
                  ))}
                </g>
              ))}

              {/* Taylor / Fourier Series Overlay */}
              {seriesOverlay && (
                <g className={seriesOverlay.slot.className}>
                  {seriesOverlay.polylines.map((pts, sIdx) => (
                    <polyline
                      key={`ser-${sIdx}`}
                      className="dt-lab-curve"
                      strokeWidth={2.1}
                      strokeDasharray="6 4"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      points={pts}
                    />
                  ))}
                </g>
              )}

              {/* 2D Vectors */}
              {compiledVectors.map((vec, idx) => {
                const vx = vec.evalX(evalEnv);
                const vy = vec.evalY(evalEnv);
                if (!Number.isFinite(vx) || !Number.isFinite(vy)) return null;
                const x0 = toSvgX(0);
                const y0 = toSvgY(0);
                const x1 = toSvgX(vx);
                const y1 = toSvgY(vy);
                const angle = Math.atan2(y1 - y0, x1 - x0);
                const head = 8.5;
                const ax = x1 - head * Math.cos(angle - Math.PI / 6);
                const ay = y1 - head * Math.sin(angle - Math.PI / 6);
                const bx = x1 - head * Math.cos(angle + Math.PI / 6);
                const by = y1 - head * Math.sin(angle + Math.PI / 6);
                const lx = clamp(
                  x1 + Math.cos(angle) * 14 + (Math.cos(angle) >= 0 ? 4 : -4),
                  PAD_L + 16,
                  PAD_L + plotW - 16,
                );
                const ly = clamp(
                  y1 + Math.sin(angle) * 14 + (Math.sin(angle) >= 0 ? 8 : -8),
                  PAD_T + 12,
                  PAD_T + plotH - 12,
                );
                return (
                  <g key={`vec-${idx}`} className={vec.slot.className}>
                    <line x1={x0} y1={y0} x2={x1} y2={y1} className="dt-lab-vector" strokeWidth={2.4} />
                    <polygon
                      points={`${x1},${y1} ${ax},${ay} ${bx},${by}`}
                      className="dt-lab-vector-head"
                    />
                    <text
                      x={lx}
                      y={ly}
                      textAnchor={Math.cos(angle) >= 0 ? "start" : "end"}
                      style={SVG_MATH_TEXT_STYLE}
                      className="ts"
                      fontWeight={600}
                    >
                      <SvgMathTspans text={vec.label} />
                    </text>
                  </g>
                );
              })}

              {/* Derivative Curve f'(x), Secant & Draggable/Keyboard Tangent Handle (.c-coral WCAG AA) */}
              {tangentOverlay && (
                <g className="c-coral">
                  {tangentOverlay.derivativePolylines.map((pts, idx) => (
                    <polyline
                      key={`drv-${idx}`}
                      className="dt-lab-curve"
                      strokeWidth={1.7}
                      strokeDasharray="3 3"
                      points={pts}
                    />
                  ))}
                  {tangentOverlay.secantLine && (
                    <g>
                      <line
                        x1={tangentOverlay.secantLine.x1}
                        y1={tangentOverlay.secantLine.y1}
                        x2={tangentOverlay.secantLine.x2}
                        y2={tangentOverlay.secantLine.y2}
                        className="dt-lab-curve"
                        strokeWidth={1.5}
                        strokeDasharray="2 3"
                      />
                      {tangentOverlay.secantLine.qx >= PAD_L &&
                        tangentOverlay.secantLine.qx <= PAD_L + plotW &&
                        tangentOverlay.secantLine.qy >= PAD_T &&
                        tangentOverlay.secantLine.qy <= PAD_T + plotH && (
                          <circle
                            cx={tangentOverlay.secantLine.qx}
                            cy={tangentOverlay.secantLine.qy}
                            r={4.5}
                            className="dt-lab-handle-dot"
                            strokeWidth={1.5}
                          />
                        )}
                    </g>
                  )}
                  <line
                    x1={tangentOverlay.x1}
                    y1={tangentOverlay.y1}
                    x2={tangentOverlay.x2}
                    y2={tangentOverlay.y2}
                    className="dt-lab-curve"
                    strokeWidth={1.85}
                    strokeDasharray="6 4"
                  />
                  {/* Interactive 44x44px hit-target handle (stripped during static SVG snapshot export) */}
                  <g
                    data-lab-interactive-only="true"
                    role="slider"
                    tabIndex={0}
                    aria-label={t("lab.plot.tangentAria")}
                    aria-valuemin={xMin}
                    aria-valuemax={xMax}
                    aria-valuenow={Number(tangentX.toFixed(2))}
                    onPointerDown={handleStartDrag}
                    onKeyDown={handleHandleKeyDown}
                    className="dt-lab-handle-focus cursor-grab active:cursor-grabbing"
                  >
                    <circle
                      cx={clamp(tangentOverlay.px, PAD_L, PAD_L + plotW)}
                      cy={clamp(tangentOverlay.py, PAD_T, PAD_T + plotH)}
                      r={hitRadius}
                      fill="transparent"
                    />
                    <circle
                      cx={clamp(tangentOverlay.px, PAD_L, PAD_L + plotW)}
                      cy={clamp(tangentOverlay.py, PAD_T, PAD_T + plotH)}
                      r={12}
                      className="dt-lab-handle-halo"
                    />
                    <circle
                      cx={clamp(tangentOverlay.px, PAD_L, PAD_L + plotW)}
                      cy={clamp(tangentOverlay.py, PAD_T, PAD_T + plotH)}
                      r={6}
                      className="dt-lab-handle-dot"
                      strokeWidth={2}
                    />
                  </g>
                </g>
              )}
            </g>
          </svg>
        </div>

        {/* Accessible Curve Legend Strip (only rendered in bottom bar when header is not integrated) */}
        {!integratedHeader && (
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-xs">
            {legendBadges}
            {dragHint && (
              <span className="text-xs text-[var(--muted-foreground)]">{dragHint}</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
});
