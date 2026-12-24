"use client";

import { useState } from "react";
import { WarmSelect } from "@/shared/ui/WarmSelect";
import { SegmentedChoice } from "@/shared/ui/SegmentedChoice";
import { Slider } from "@/shared/ui/Slider";
import { Layers } from "lucide-react";
import { useTranslation } from "react-i18next";
import InteractiveMathLab from "@/components/visualize/InteractiveMathLab";
import type { MathLabPayloadV2 } from "@/lib/math-lab-eval";
import { MathExprEditor } from "@/features/lab/components/MathExprEditor";
import { MATH_LAB_PRESETS } from "@/features/lab/model/lab-presets";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface MathLabModeProps {
  payload: MathLabPayloadV2;
  title: string;
  presetId: string;
  compact?: boolean;
  hideFollowupButton?: boolean;
  hideResetButton?: boolean;
  embeddedInShell?: boolean;
  resetNonce?: number;
  onSvgMount?: (node: SVGSVGElement | null) => void;
  onSelectPreset: (presetId: string) => void;
  onPayloadChange: (next: MathLabPayloadV2) => void;
  onFollowup?: (summaryLines: string[], promptText: string) => void;
}

export default function MathLabMode({
  payload,
  title,
  presetId,
  compact = false,
  hideFollowupButton = false,
  hideResetButton = false,
  embeddedInShell = false,
  resetNonce = 0,
  onSvgMount,
  onSelectPreset,
  onPayloadChange,
  onFollowup,
}: MathLabModeProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.resolvedLanguage || i18n?.language || "zh").toLowerCase().startsWith("zh");
  const [showEditor, setShowEditor] = useState(false);
  const [layersOverride, setLayersOverride] = useState<boolean | null>(null);
  const dockedLayersInRail = embeddedInShell && !compact;
  const showLayers =
    layersOverride !== null ? layersOverride : dockedLayersInRail && !payload.matrix?.enabled;

  const toggleTangent = () => {
    const enabled = !payload.tangent?.enabled;
    onPayloadChange({
      ...payload,
      tangent: {
        enabled,
        func_index: payload.tangent?.func_index ?? 0,
        initial_x:
          payload.tangent?.initial_x ??
          (payload.view.x_min + payload.view.x_max) * 0.25,
        show_derivative: payload.tangent?.show_derivative ?? false,
        secant_h: payload.tangent?.secant_h ?? null,
      },
    });
  };

  const toggleDerivativeCurve = () => {
    onPayloadChange({
      ...payload,
      tangent: {
        enabled: true,
        func_index: payload.tangent?.func_index ?? 0,
        initial_x:
          payload.tangent?.initial_x ??
          (payload.view.x_min + payload.view.x_max) * 0.25,
        show_derivative: !payload.tangent?.show_derivative,
        secant_h: payload.tangent?.secant_h ?? null,
      },
    });
  };

  const toggleSecant = () => {
    const active = Boolean(payload.tangent?.secant_h);
    onPayloadChange({
      ...payload,
      tangent: {
        enabled: true,
        func_index: payload.tangent?.func_index ?? 0,
        initial_x:
          payload.tangent?.initial_x ??
          (payload.view.x_min + payload.view.x_max) * 0.25,
        show_derivative: payload.tangent?.show_derivative ?? false,
        secant_h: active ? null : 1.0,
      },
    });
  };

  const toggleIntegral = () => {
    const enabled = !payload.integral?.enabled;
    onPayloadChange({
      ...payload,
      integral: {
        enabled,
        func_index: payload.integral?.func_index ?? 0,
        from: payload.integral?.from ?? payload.view.x_min * 0.4,
        to: payload.integral?.to ?? payload.view.x_max * 0.4,
        riemann_rule: payload.integral?.riemann_rule ?? "none",
        riemann_n: payload.integral?.riemann_n ?? 12,
      },
    });
  };

  const toggleSeries = () => {
    const enabled = !payload.series?.enabled;
    onPayloadChange({
      ...payload,
      series: {
        enabled,
        kind: payload.series?.kind ?? "taylor",
        func_index: payload.series?.func_index ?? 0,
        center: payload.series?.center ?? 0,
        order: payload.series?.order ?? 5,
        color: payload.series?.color ?? "rose",
      },
    });
  };

  const activeLayerCount = [
    payload.tangent?.show_derivative,
    payload.tangent?.secant_h != null,
    payload.integral?.enabled,
    payload.series?.enabled,
  ].filter(Boolean).length;

  const layersPanel = showLayers ? (
    <div className="space-y-3 px-4 py-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold tracking-wide text-[var(--muted-foreground)]">
          <Layers size={11} className="text-[var(--primary)]" aria-hidden="true" />
          <span>{t("lab.math.layersBtn")}</span>
        </span>
        {activeLayerCount > 0 && (
          <span className="font-mono text-xs tabular-nums text-[var(--primary)]">
            {activeLayerCount}
          </span>
        )}
      </div>
      <div className="flex flex-wrap gap-1.5">
        <button
          type="button"
          onClick={toggleTangent}
          aria-pressed={Boolean(payload.tangent?.enabled)}
          className={`dt-lab-pressable min-h-[28px] rounded-md border px-2.5 py-1 text-xs font-medium ${
            payload.tangent?.enabled
              ? "border-primary/35 bg-primary/10 text-[var(--primary)]"
              : "border-[var(--border)] bg-card/70 text-[var(--muted-foreground)] hover:bg-[var(--card)] hover:text-[var(--foreground)]"
          }`}
        >
          {zh ? "切线" : t("lab.math.layerTangent")}
        </button>
        <button
          type="button"
          onClick={toggleDerivativeCurve}
          aria-pressed={Boolean(payload.tangent?.show_derivative)}
          aria-label={zh ? "导函数 f'(x)" : t("lab.math.layerDerivativePlain", { defaultValue: "Derivative f'(x)" })}
          className={`dt-lab-pressable min-h-[28px] rounded-md border px-2.5 py-1 text-xs font-medium ${
            payload.tangent?.show_derivative
              ? "border-primary/35 bg-primary/10 text-[var(--primary)]"
              : "border-[var(--border)] bg-card/70 text-[var(--muted-foreground)] hover:bg-[var(--card)] hover:text-[var(--foreground)]"
          }`}
        >
          <InlineMathText text={zh ? "导函数 $f'(x)$" : t("lab.math.layerDerivative")} />
        </button>
        <button
          type="button"
          onClick={toggleSecant}
          aria-pressed={Boolean(payload.tangent?.secant_h)}
          className={`dt-lab-pressable min-h-[28px] rounded-md border px-2.5 py-1 text-xs font-medium ${
            payload.tangent?.secant_h
              ? "border-primary/35 bg-primary/10 text-[var(--primary)]"
              : "border-[var(--border)] bg-card/70 text-[var(--muted-foreground)] hover:bg-[var(--card)] hover:text-[var(--foreground)]"
          }`}
        >
          {zh ? "割线" : t("lab.math.layerSecant")}
        </button>
        <button
          type="button"
          onClick={toggleIntegral}
          aria-pressed={Boolean(payload.integral?.enabled)}
          className={`dt-lab-pressable min-h-[28px] rounded-md border px-2.5 py-1 text-xs font-medium ${
            payload.integral?.enabled
              ? "border-primary/35 bg-primary/10 text-[var(--primary)]"
              : "border-[var(--border)] bg-card/70 text-[var(--muted-foreground)] hover:bg-[var(--card)] hover:text-[var(--foreground)]"
          }`}
        >
          {zh ? "定积分" : t("lab.math.layerIntegral")}
        </button>
        <button
          type="button"
          onClick={toggleSeries}
          aria-pressed={Boolean(payload.series?.enabled)}
          className={`dt-lab-pressable min-h-[28px] rounded-md border px-2.5 py-1 text-xs font-medium ${
            payload.series?.enabled
              ? "border-primary/35 bg-primary/10 text-[var(--primary)]"
              : "border-[var(--border)] bg-card/70 text-[var(--muted-foreground)] hover:bg-[var(--card)] hover:text-[var(--foreground)]"
          }`}
        >
          {zh ? "级数" : t("lab.math.layerSeries")}
        </button>
      </div>

      {/* Fine controls for active overlays */}
      {payload.tangent?.secant_h != null && (
        <div className="flex flex-wrap items-center gap-2.5 border-t border-[var(--border)] pt-2">
          <label className="inline-flex items-center gap-2">
            <span className="text-[var(--muted-foreground)]">{t("lab.math.secantStep")}</span>
            <Slider
              min={0.05}
              max={2.5}
              step={0.05}
              value={payload.tangent.secant_h}
              onChange={(e) =>
                onPayloadChange({
                  ...payload,
                  tangent: {
                    ...payload.tangent!,
                    secant_h: Number(e.target.value),
                  },
                })
              }
              className="max-w-32"
            />
            <span className="tabular-nums text-[var(--primary)]">
              <InlineMathText text={`$h = ${payload.tangent.secant_h.toFixed(2)}$`} />
            </span>
          </label>
        </div>
      )}

      {payload.integral?.enabled && (
        <div className="space-y-2.5 border-t border-border/65 pt-2.5">
          <div className="grid grid-cols-2 gap-2">
            <label className="flex items-center justify-between gap-2 rounded-md bg-[var(--background)] px-2.5 py-1">
              <span className="text-[var(--muted-foreground)]">
                <InlineMathText text="$a$" />
              </span>
              <input
                type="number"
                step="0.25"
                value={payload.integral.from ?? -1}
                onChange={(e) =>
                  onPayloadChange({
                    ...payload,
                    integral: { ...payload.integral!, from: Number(e.target.value) },
                  })
                }
                className="w-14 bg-transparent text-right font-mono tabular-nums text-xs font-medium text-[var(--foreground)] outline-none"
              />
            </label>
            <label className="flex items-center justify-between gap-2 rounded-md bg-[var(--background)] px-2.5 py-1">
              <span className="text-[var(--muted-foreground)]">
                <InlineMathText text="$b$" />
              </span>
              <input
                type="number"
                step="0.25"
                value={payload.integral.to ?? 1}
                onChange={(e) =>
                  onPayloadChange({
                    ...payload,
                    integral: { ...payload.integral!, to: Number(e.target.value) },
                  })
                }
                className="w-14 bg-transparent text-right font-mono tabular-nums text-xs font-medium text-[var(--foreground)] outline-none"
              />
            </label>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-[var(--muted-foreground)]">{t("lab.math.riemannRule")}</span>
            <WarmSelect ariaLabel={t("lab.math.riemannRule")} sizeVariant="sm"
              value={payload.integral.riemann_rule ?? "none"}
              options={[
                { value: "none", label: t("lab.math.riemannNone") },
                { value: "left", label: t("lab.math.riemannLeft") },
                { value: "mid", label: t("lab.math.riemannMid") },
                { value: "right", label: t("lab.math.riemannRight") },
                { value: "trapezoid", label: t("lab.math.riemannTrapezoid") },
              ]}
              onChange={rule => onPayloadChange({
                ...payload,
                integral: { ...payload.integral!, riemann_rule: rule as NonNullable<MathLabPayloadV2["integral"]>["riemann_rule"] },
              })}
            />
          </div>
          {payload.integral.riemann_rule && payload.integral.riemann_rule !== "none" && (
            <div className="space-y-1">
              <div className="flex items-center justify-between text-xs">
                <span className="text-[var(--muted-foreground)]">
                  <InlineMathText text="$n$" />
                </span>
                <span className="font-mono font-semibold tabular-nums text-[var(--primary)]">
                  {payload.integral.riemann_n ?? 12}
                </span>
              </div>
              <Slider
                min={2}
                max={60}
                step={1}
                aria-label={t("lab.math.riemannSubdivisions", {
                  defaultValue: "Subdivisions (n)",
                })}
                value={payload.integral.riemann_n ?? 12}
                onChange={(e) =>
                  onPayloadChange({
                    ...payload,
                    integral: {
                      ...payload.integral!,
                      riemann_n: Math.min(80, Math.max(2, Number(e.target.value))),
                    },
                  })
                }
              />
            </div>
          )}
        </div>
      )}

      {payload.series?.enabled && (
        <div className="flex flex-wrap items-center gap-2.5 border-t border-[var(--border)] pt-2">
          <SegmentedChoice<"taylor" | "fourier">
            label={t("lab.math.seriesKind")} value={payload.series.kind}
            options={[
              { value: "taylor", label: t("lab.math.seriesTaylor") },
              { value: "fourier", label: t("lab.math.seriesFourier") },
            ]}
            onChange={kind => onPayloadChange({ ...payload, series: { ...payload.series!, kind } })}
          />
          <label className="inline-flex items-center gap-2">
            <span className="text-[var(--muted-foreground)]">{t("lab.math.seriesOrder")}</span>
            <Slider
              min={1}
              max={12}
              step={1}
              value={payload.series.order}
              onChange={(e) =>
                onPayloadChange({
                  ...payload,
                  series: { ...payload.series!, order: Number(e.target.value) },
                })
              }
              className="max-w-28"
            />
            <span className="tabular-nums text-[var(--primary)]">
              <InlineMathText text={`$N = ${payload.series.order}$`} />
            </span>
          </label>
        </div>
      )}
    </div>
  ) : null;

  return (
    <div className="space-y-2" data-testid="lab-mode-math">
      {/* Single-Row Underline Preset Tabs + Quiet Secondary Toggles */}
      <div className="flex items-center justify-between gap-3 border-b border-[var(--border)]">
        <div
          className="dt-lab-preset-tabs flex min-w-0 flex-1 items-center gap-1 overflow-x-auto"
          role="tablist"
          aria-label={t("lab.math.presetsAria")}
        >
          {MATH_LAB_PRESETS.map((item) => {
            const active = item.id === presetId;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setLayersOverride(null);
                  onSelectPreset(item.id);
                }}
                className={`dt-lab-preset-tab dt-lab-pressable inline-flex min-h-[32px] items-center whitespace-nowrap px-2.5 pb-2 pt-0.5 text-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] ${
                  active
                    ? "font-semibold text-[var(--foreground)]"
                    : "font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                {t(item.labelKey)}
              </button>
            );
          })}
        </div>

        <div className="flex shrink-0 items-center gap-1 pb-1">
          <button
            type="button"
            onClick={() => setShowEditor((v) => !v)}
            aria-expanded={showEditor}
            className={`dt-lab-pressable min-h-[26px] rounded-md px-2 py-0.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] ${
              showEditor
                ? "bg-[var(--secondary)] text-[var(--primary)]"
                : "text-[var(--muted-foreground)] hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
            }`}
          >
            {showEditor ? t("lab.math.hideEditor") : t("lab.math.editFormulas")}
          </button>
          {!dockedLayersInRail && (
            <button
              type="button"
              onClick={() => setLayersOverride(!showLayers)}
              aria-expanded={showLayers}
              className={`dt-lab-pressable inline-flex min-h-[26px] items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] ${
                showLayers
                  ? "bg-[var(--secondary)] text-[var(--primary)]"
                  : "text-[var(--muted-foreground)] hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
              }`}
            >
              <Layers size={12} aria-hidden="true" />
              <span>{t("lab.math.layersBtn")}</span>
              {activeLayerCount > 0 && (
                <span className="ml-0.5 inline-flex size-4 items-center justify-center rounded-full bg-primary/15 text-xs font-semibold tabular-nums text-[var(--primary)]">
                  {activeLayerCount}
                </span>
              )}
            </button>
          )}
        </div>
      </div>

      <InteractiveMathLab
        payload={payload}
        editor={showEditor ? <MathExprEditor payload={payload} onChange={onPayloadChange} /> : null}
        layersPanel={layersPanel}
        onToggleEditor={() => setShowEditor((v) => !v)}
        title={title}
        compact={compact}
        hideFollowupButton={hideFollowupButton}
        hideResetButton={hideResetButton}
        embeddedInShell={embeddedInShell}
        resetNonce={resetNonce}
        onSvgMount={onSvgMount}
        onFollowup={onFollowup}
      />
    </div>
  );
}
