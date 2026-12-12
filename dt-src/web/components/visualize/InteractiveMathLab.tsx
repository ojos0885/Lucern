"use client";

import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  type ReactNode,
  useMemo,
  useRef,
  useSyncExternalStore,
  type KeyboardEvent,
} from "react";
import { Slider } from "@/shared/ui/Slider";
import { MessageSquarePlus, Play, RotateCcw, Sliders } from "lucide-react";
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
import { formatLabSymbolForInline } from "@/features/lab/model/lab-math-format";
import { MathLabPlotCard } from "@/features/lab/components/MathLabPlotCard";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { useTeachingTimeline } from "./useTeachingTimeline";
import "@/features/lab/lab.css";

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
}: {
  param: MathLabParam;
  store: LabLiveStore;
  onStartInteract: () => void;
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
    <div className="flex min-w-0 flex-col gap-1 px-3.5 py-2 text-xs tabular-nums">
      <div className="flex items-center justify-between gap-2 font-medium text-[var(--foreground)]">
        <label
          htmlFor={`lab-slider-${param.name}`}
          className="inline-flex min-w-0 items-center gap-1.5 truncate text-[13.5px] font-semibold"
        >
          <InlineMathText text={formatLabSymbolForInline(param.label, param.name)} />
        </label>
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
          className="dt-lab-num-input w-[88px] shrink-0 rounded-md border border-[var(--border)] bg-[var(--card)] text-right font-mono tabular-nums text-[var(--primary)] outline-none transition-colors focus:border-[var(--ring)]"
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
      <div className="flex items-center justify-between text-xs tabular-nums text-[var(--muted-foreground)]">
        <span>{param.min}</span>
        <span>{param.max}</span>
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

  useEffect(() => stop, [parsed, stop]);

  const handleReset = useCallback(() => {
    stop();
    store.reset(initialParamValues, initialTangentX);
    store.commit();
  }, [initialParamValues, initialTangentX, stop, store]);

  const prevResetNonceRef = useRef(resetNonce);
  useEffect(() => {
    if (prevResetNonceRef.current !== resetNonce) {
      prevResetNonceRef.current = resetNonce;
      handleReset();
    }
  }, [handleReset, resetNonce]);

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

  const playSweep = useCallback(() => {
    const target = svgRef.current;
    if (!sweepParameter || !target) return;
    const { min, max, name, step } = sweepParameter;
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
    play(
      [
        {
          target,
          keyframes: [],
          timing: { duration: 1400, easing: "linear", fill: "both" },
        },
      ],
      () => {
        update(max);
        store.commit();
      },
      (progress) => update(min + (max - min) * progress),
    );
  }, [play, store, sweepParameter]);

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
      className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
    >
      <Play size={12} aria-hidden="true" />
      {t("Sweep {{parameter}}", { parameter: sweepParameter.label })}
    </button>
  ) : null;

  const showHeaderBar = !embeddedInShell;
  const hasParams = (parsed.params?.length ?? 0) > 0;
  const useTwoColWorkbench = embeddedInShell && !compact && (hasParams || Boolean(editor));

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
        <div className="dt-lab-columns grid min-w-0 grid-cols-1 items-stretch gap-3">
          <div className="min-w-0">
            <MathLabPlotCard
              payload={parsed}
              store={store}
              zh={zh}
              compact={false}
              integratedHeader
              onSvgMount={handleSvgMount}
              onInteractionStart={stop}
            />
          </div>

          <aside
            aria-label={copy.parametersTitle}
            className="dt-lab-parameters flex min-w-0 flex-col rounded-xl border border-border bg-card"
          >
            {editor}
            {hasParams && <>
            <div className="flex min-h-[46px] flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
                <Sliders size={13} className="text-[var(--primary)]" aria-hidden="true" />
                <span>{copy.parametersTitle}</span>
              </span>
              {sweepButton}
            </div>

            <div className="flex flex-1 flex-col divide-y divide-border">
              {(parsed.params ?? []).map((p) => (
                <LabSliderRow
                  key={p.name}
                  param={p}
                  store={store}
                  onStartInteract={stop}
                />
              ))}
            </div>

            <p className="mt-auto border-t border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-[12px] leading-relaxed text-[var(--muted-foreground)]">
              {copy.sideDragHint}
            </p>
            </>}
          </aside>
        </div>
      ) : (
        <>
          {editor}
          <div className={embeddedInShell && !compact ? "mx-auto w-full max-w-[960px]" : undefined}>
            <MathLabPlotCard
              payload={parsed}
              store={store}
              zh={zh}
              compact={compact}
              integratedHeader={embeddedInShell && !compact}
              onSvgMount={handleSvgMount}
              onInteractionStart={stop}
              dragHint={compact || embeddedInShell ? undefined : copy.dragHint}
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
                  onStartInteract={stop}
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
