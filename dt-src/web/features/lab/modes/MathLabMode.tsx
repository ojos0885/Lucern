"use client";

import { useState } from "react";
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
  const { t } = useTranslation();
  const [showEditor, setShowEditor] = useState(false);
  const [showLayers, setShowLayers] = useState(false);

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

  return (
    <div className="space-y-2.5" data-testid="lab-mode-math">
      {/* Preset Pills + Progressive Layer Controls (D-LAB-1) */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label={t("lab.math.presetsAria")}>
          {MATH_LAB_PRESETS.map((item) => {
            const active = item.id === presetId;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => onSelectPreset(item.id)}
                className={`min-h-[32px] rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                  active
                    ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                    : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                {t(item.labelKey)}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowEditor((v) => !v)}
            aria-expanded={showEditor}
            className="min-h-[32px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)]"
          >
            {showEditor ? t("lab.math.hideEditor") : t("lab.math.editFormulas")}
          </button>
          <button
            type="button"
            onClick={() => setShowLayers((v) => !v)}
            aria-expanded={showLayers}
            className="inline-flex min-h-[32px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)]"
          >
            <Layers size={13} aria-hidden="true" />
            <span>{t("lab.math.layersBtn")}</span>
          </button>
        </div>
      </div>

      {/* Progressive Opt-In Math Exploration Layers */}
      {showLayers && (
        <div className="space-y-2.5 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3 text-xs">
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={toggleTangent}
              aria-pressed={Boolean(payload.tangent?.enabled)}
              className={`min-h-[34px] rounded-lg border px-2.5 py-1 font-medium ${
                payload.tangent?.enabled
                  ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)]"
              }`}
            >
              {t("lab.math.layerTangent")}
            </button>
            <button
              type="button"
              onClick={toggleDerivativeCurve}
              aria-pressed={Boolean(payload.tangent?.show_derivative)}
              className={`min-h-[34px] rounded-lg border px-2.5 py-1 font-medium ${
                payload.tangent?.show_derivative
                  ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)]"
              }`}
            >
              <InlineMathText text={t("lab.math.layerDerivative")} />
            </button>
            <button
              type="button"
              onClick={toggleSecant}
              aria-pressed={Boolean(payload.tangent?.secant_h)}
              className={`min-h-[34px] rounded-lg border px-2.5 py-1 font-medium ${
                payload.tangent?.secant_h
                  ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)]"
              }`}
            >
              {t("lab.math.layerSecant")}
            </button>
            <button
              type="button"
              onClick={toggleIntegral}
              aria-pressed={Boolean(payload.integral?.enabled)}
              className={`min-h-[34px] rounded-lg border px-2.5 py-1 font-medium ${
                payload.integral?.enabled
                  ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)]"
              }`}
            >
              {t("lab.math.layerIntegral")}
            </button>
            <button
              type="button"
              onClick={toggleSeries}
              aria-pressed={Boolean(payload.series?.enabled)}
              className={`min-h-[34px] rounded-lg border px-2.5 py-1 font-medium ${
                payload.series?.enabled
                  ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)]"
              }`}
            >
              {t("lab.math.layerSeries")}
            </button>
          </div>

          {/* Fine controls for active overlays */}
          {payload.tangent?.secant_h != null && (
            <div className="flex flex-wrap items-center gap-3 border-t border-[var(--border)] pt-2">
              <label className="inline-flex items-center gap-2">
                <span className="text-[var(--muted-foreground)]">{t("lab.math.secantStep")}</span>
                <input
                  type="range"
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
                  className="w-36 accent-[var(--primary)]"
                />
                <span className="tabular-nums text-[var(--primary)]">
                  <InlineMathText text={`$h = ${payload.tangent.secant_h.toFixed(2)}$`} />
                </span>
              </label>
            </div>
          )}

          {payload.integral?.enabled && (
            <div className="flex flex-wrap items-center gap-3 border-t border-[var(--border)] pt-2">
              <label className="inline-flex items-center gap-1.5">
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
                  className="w-20 rounded border border-[var(--border)] bg-[var(--background)] px-2 py-1 font-mono tabular-nums text-xs"
                />
              </label>
              <label className="inline-flex items-center gap-1.5">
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
                  className="w-20 rounded border border-[var(--border)] bg-[var(--background)] px-2 py-1 font-mono tabular-nums text-xs"
                />
              </label>
              <label className="inline-flex items-center gap-1.5">
                <span className="text-[var(--muted-foreground)]">{t("lab.math.riemannRule")}</span>
                <select
                  value={payload.integral.riemann_rule ?? "none"}
                  onChange={(e) =>
                    onPayloadChange({
                      ...payload,
                      integral: {
                        ...payload.integral!,
                        riemann_rule: e.target.value as NonNullable<
                          MathLabPayloadV2["integral"]
                        >["riemann_rule"],
                      },
                    })
                  }
                  className="rounded border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-xs"
                >
                  <option value="none">{t("lab.math.riemannNone")}</option>
                  <option value="left">{t("lab.math.riemannLeft")}</option>
                  <option value="mid">{t("lab.math.riemannMid")}</option>
                  <option value="right">{t("lab.math.riemannRight")}</option>
                  <option value="trapezoid">{t("lab.math.riemannTrapezoid")}</option>
                </select>
              </label>
              {payload.integral.riemann_rule && payload.integral.riemann_rule !== "none" && (
                <label className="inline-flex items-center gap-1.5">
                  <span className="text-[var(--muted-foreground)]">
                    <InlineMathText text="$n$" />
                  </span>
                  <input
                    type="number"
                    min={2}
                    max={80}
                    step={1}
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
                    className="w-16 rounded border border-[var(--border)] bg-[var(--background)] px-2 py-1 font-mono tabular-nums text-xs"
                  />
                </label>
              )}
            </div>
          )}

          {payload.series?.enabled && (
            <div className="flex flex-wrap items-center gap-3 border-t border-[var(--border)] pt-2">
              <label className="inline-flex items-center gap-1.5">
                <span className="text-[var(--muted-foreground)]">{t("lab.math.seriesKind")}</span>
                <select
                  value={payload.series.kind}
                  onChange={(e) =>
                    onPayloadChange({
                      ...payload,
                      series: {
                        ...payload.series!,
                        kind: e.target.value as "taylor" | "fourier",
                      },
                    })
                  }
                  className="rounded border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-xs"
                >
                  <option value="taylor">{t("lab.math.seriesTaylor")}</option>
                  <option value="fourier">{t("lab.math.seriesFourier")}</option>
                </select>
              </label>
              <label className="inline-flex items-center gap-2">
                <span className="text-[var(--muted-foreground)]">{t("lab.math.seriesOrder")}</span>
                <input
                  type="range"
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
                  className="w-32 accent-[var(--primary)]"
                />
                <span className="tabular-nums text-[var(--primary)]">
                  <InlineMathText text={`$N = ${payload.series.order}$`} />
                </span>
              </label>
            </div>
          )}
        </div>
      )}

      {/* Free Expression & Dynamic Slider Editor */}
      {showEditor && <MathExprEditor payload={payload} onChange={onPayloadChange} />}

      {/* Interactive 60fps Warm-Paper Coordinate Canvas */}
      <InteractiveMathLab
        payload={payload}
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
