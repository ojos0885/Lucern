"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, Compass, Loader2, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { SvgMathTspans } from "@/features/whiteboard/charts/WbChartHeader";
import { SVG_MATH_TEXT_STYLE } from "@/features/whiteboard/lib/exportSvgAsset";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { fetchAllProgress } from "@/lib/learning-api";
import {
  dispatchCalcWarmup,
  fetchCalcWeaknessRadar,
  type CalcDispatchResponse,
  type CalcTrack,
  type CalcWeaknessRadarResponse,
} from "../transport/calc-drill-api";

export interface CalcWeaknessRadarProps {
  track: "M1" | "M2" | "M3";
  onSelectLevel?: (levelNo: number) => void;
  workspaceId?: string;
  refreshKey?: number;
}

const SVG_CENTER_X = 190;
const SVG_CENTER_Y = 142;
const SVG_RADIUS = 74;

function polarPoint(
  index: number,
  total: number,
  ratio: number,
): { x: number; y: number } {
  const angle = -Math.PI / 2 + (index * Math.PI * 2) / Math.max(1, total);
  const r = SVG_RADIUS * Math.max(0, Math.min(1.6, ratio));
  return {
    x: SVG_CENTER_X + r * Math.cos(angle),
    y: SVG_CENTER_Y + r * Math.sin(angle),
  };
}

function axisLines(title: string, zh: boolean): string[] {
  if (zh) {
    if (title.length <= 7) return [title];
    const split = title.indexOf("与");
    const index = split > 1 ? split : Math.ceil(title.length / 2);
    return [title.slice(0, index), title.slice(index)];
  }
  const lines: string[] = [];
  for (const word of title.split(/\s+/)) {
    const last = lines.length - 1;
    if (last >= 0 && lines[last].length + word.length < 14) lines[last] += " " + word;
    else lines.push(word);
  }
  return lines;
}

export function CalcWeaknessRadar({
  track,
  onSelectLevel,
  workspaceId,
  refreshKey = 0,
}: CalcWeaknessRadarProps) {
  const { t, i18n } = useTranslation();
  const zh = Boolean(i18n.language?.toLowerCase().startsWith("zh"));

  const [radar, setRadar] = useState<CalcWeaknessRadarResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const loadedScopeRef = useRef<string>("");

  const [dispatching, setDispatching] = useState(false);
  const [dispatchResult, setDispatchResult] = useState<CalcDispatchResponse | null>(
    null,
  );
  const [dispatchNotice, setDispatchNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const scopeKey = `${track}::${workspaceId ?? ""}`;
    const isScopeChange = loadedScopeRef.current !== scopeKey;
    if (isScopeChange) {
      setLoading(true);
      setDispatchResult(null);
      setDispatchNotice(null);
    }
    setError(null);
    void fetchCalcWeaknessRadar(track as CalcTrack, workspaceId)
      .then((res) => {
        if (active) {
          loadedScopeRef.current = scopeKey;
          setRadar(res);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : t("calcDrill.radar.loadError", {
                defaultValue: "Could not load calculation radar.",
              }),
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [track, workspaceId, refreshKey, t]);

  const domains = useMemo(() => (radar?.domains ?? []).slice(0, 7), [radar]);

  const accuracyPolygon = useMemo(() => {
    if (domains.length < 3) return "";
    return domains
      .map((d, idx) => {
        const pt = polarPoint(idx, domains.length, (d.accuracy_pct || 0) / 100);
        return `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`;
      })
      .join(" ");
  }, [domains]);

  const masteryPolygon = useMemo(() => {
    if (domains.length < 3) return "";
    return domains
      .map((d, idx) => {
        const pt = polarPoint(idx, domains.length, d.mastery_ratio || 0);
        return `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`;
      })
      .join(" ");
  }, [domains]);

  const handleDispatchWarmup = useCallback(async () => {
    if (!radar || dispatching) return;
    setDispatching(true);
    setDispatchNotice(null);
    try {
      const progress = await fetchAllProgress();
      const firstPathId = progress.summaries?.[0]?.book_id ?? "";
      if (!firstPathId) {
        setDispatchNotice(
          t("calcDrill.radar.noActivePath", {
            defaultValue: "Create a study path first to inject warmup drills.",
          }),
        );
        return;
      }
      const res = await dispatchCalcWarmup(
        {
          path_id: firstPathId,
          levels: radar.recommended_level_nos.slice(0, 4).map(String),
          duration_minutes: 10,
          focus_slip_codes: radar.top_slips
            .slice(0, 3)
            .map((s) => s.misconception_code),
        },
        workspaceId,
      );
      setDispatchResult(res);
    } catch (err) {
      setDispatchNotice(
        err instanceof Error
          ? err.message
          : t("calcDrill.radar.dispatchError", {
              defaultValue: "Could not inject calculation warmup.",
            }),
      );
    } finally {
      setDispatching(false);
    }
  }, [dispatching, radar, t, workspaceId]);

  return (
    <section
      data-testid="calc-weakness-radar"
      className="space-y-4 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Compass size={16} className="text-[var(--primary)]" aria-hidden="true" />
            <h3 className="text-[15px] font-semibold text-[var(--foreground)]">
              {t("calcDrill.radar.title", {
                defaultValue: "Calculation Fluency Radar",
              })}
            </h3>
          </div>
          <p className="mt-0.5 text-[12.5px] text-[var(--muted-foreground)]">
            {radar
              ? t("calcDrill.radar.summary", {
                  attempts: radar.total_attempts,
                  pct: radar.overall_accuracy_pct.toFixed(1),
                  defaultValue:
                    "{{attempts}} graded checks · {{pct}}% overall accuracy",
                })
              : t("calcDrill.radar.subtitle", {
                  defaultValue:
                    "Seven-domain accuracy and frequent slip patterns across the track.",
                })}
          </p>
        </div>

        <button
          type="button"
          data-testid="calc-radar-dispatch-btn"
          disabled={loading || dispatching || !radar}
          onClick={() => void handleDispatchWarmup()}
          className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
        >
          {dispatching ? (
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          ) : (
            <Sparkles size={14} className="text-[var(--primary)]" aria-hidden="true" />
          )}
          <span>
            {t("calcDrill.radar.dispatchBtn", {
              defaultValue: "Inject 10m Warmup",
            })}
          </span>
        </button>
      </div>

      {dispatchNotice ? (
        <p
          data-testid="calc-radar-dispatch-notice"
          className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12.5px] text-[var(--muted-foreground)]"
        >
          {dispatchNotice}
        </p>
      ) : null}

      {dispatchResult ? (
        <div
          data-testid="calc-radar-dispatch-success"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--success)] bg-[var(--background)] px-3.5 py-2.5 text-[12.5px] text-[var(--foreground)]"
        >
          <span>
            {t("calcDrill.radar.dispatchSuccess", {
              count: dispatchResult.injected_count,
              defaultValue: "Injected {{count}} warmup steps into today's session.",
            })}
          </span>
          <Link
            href={dispatchResult.launch_href}
            className="inline-flex items-center gap-1 font-semibold text-[var(--success)] hover:underline"
          >
            <span>
              {t("calcDrill.radar.openWarmupLink", {
                defaultValue: "Open warmup",
              })}
            </span>
            <ArrowRight size={13} aria-hidden="true" />
          </Link>
        </div>
      ) : null}

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-10 text-[13px] text-[var(--muted-foreground)]">
          <Loader2 size={15} className="animate-spin" aria-hidden="true" />
          <span>
            {t("calcDrill.radar.loading", { defaultValue: "Loading radar…" })}
          </span>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-lg border border-[var(--destructive)] bg-[var(--background)] px-3.5 py-2.5 text-[12.5px] text-[var(--danger-text)]"
        >
          {error}
        </div>
      ) : (
        <div className="grid grid-cols-1 items-center gap-5 md:grid-cols-12">
          {/* Handwritten Warm-Paper 7-Axis SVG Radar */}
          <div className="flex flex-col items-center md:col-span-6">
            <svg
              viewBox="0 0 380 284"
              role="img"
              data-testid="calc-radar-svg"
              aria-label={t("calcDrill.radar.svgAria", {
                defaultValue: "Seven-domain calculation fluency radar chart",
              })}
              className="h-auto w-full max-w-[380px]"
            >
              {[0.25, 0.5, 0.75, 1].map((ring) => {
                const pts = domains
                  .map((_, idx) => {
                    const p = polarPoint(idx, domains.length, ring);
                    return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
                  })
                  .join(" ");
                return domains.length >= 3 ? (
                  <polygon
                    key={ring}
                    points={pts}
                    fill="none"
                    stroke="var(--border)"
                    strokeWidth={1}
                  />
                ) : null;
              })}

              {domains.map((dom, idx) => {
                const angle = -Math.PI / 2 + (idx * Math.PI * 2) / Math.max(1, domains.length);
                const sinA = Math.sin(angle);
                const edge = polarPoint(idx, domains.length, 1);
                const lbl = polarPoint(idx, domains.length, 1.24);
                const anchor =
                  lbl.x < SVG_CENTER_X - 12
                    ? "end"
                    : lbl.x > SVG_CENTER_X + 12
                      ? "start"
                      : "middle";
                const baseline =
                  Math.abs(sinA) < 0.22 ? "middle" : sinA > 0 ? "hanging" : "auto";
                const rawLabel = (zh ? dom.title_zh : dom.title_en) || dom.domain_id;
                const lines = axisLines(rawLabel, zh);
                const offset = baseline === "auto" ? 1 : baseline === "middle" ? 0.5 : 0;
                return (
                  <g key={dom.domain_id}>
                    <line
                      x1={SVG_CENTER_X}
                      y1={SVG_CENTER_Y}
                      x2={edge.x}
                      y2={edge.y}
                      stroke="var(--border)"
                      strokeWidth={1}
                    />
                    <text
                      x={lbl.x}
                      y={lbl.y - offset * (lines.length - 1) * 15}
                      textAnchor={anchor}
                      dominantBaseline={baseline}
                      aria-label={rawLabel}
                      fontSize={zh ? 12 : 11}
                      style={SVG_MATH_TEXT_STYLE}
                      fill="var(--muted-foreground)"
                    >
                      {lines.map((line, i) => (
                        <tspan key={i} x={lbl.x} dy={i ? 15 : 0}>
                          <SvgMathTspans text={line} />
                        </tspan>
                      ))}
                    </text>
                  </g>
                );
              })}

              {masteryPolygon ? (
                <polygon
                  points={masteryPolygon}
                  fill="var(--success)"
                  fillOpacity={0.14}
                  stroke="var(--success)"
                  strokeWidth={1.6}
                  strokeDasharray="4 3"
                />
              ) : null}

              {accuracyPolygon ? (
                <polygon
                  points={accuracyPolygon}
                  fill="var(--primary)"
                  fillOpacity={0.18}
                  stroke="var(--primary)"
                  strokeWidth={2}
                />
              ) : null}
            </svg>

            <div className="flex flex-wrap items-center justify-center gap-4 text-[12px] text-[var(--muted-foreground)]">
              <span className="inline-flex items-center gap-1.5">
                <span
                  className="inline-block h-2.5 w-2.5 rounded-full bg-[var(--primary)]"
                />
                <span>
                  {t("calcDrill.radar.accuracyLegend", {
                    defaultValue: "Accuracy",
                  })}
                </span>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span
                  className="inline-block h-2.5 w-2.5 rounded-full bg-[var(--success)]"
                />
                <span>
                  {t("calcDrill.radar.fluencyLegend", {
                    defaultValue: "Completion",
                  })}
                </span>
              </span>
            </div>
          </div>

          {/* Top Slips & Recommended Levels */}
          <div className="min-w-0 space-y-3 md:col-span-6">
            <h4 className="text-[13px] font-semibold text-[var(--foreground)]">
              {t("calcDrill.radar.topSlipsTitle", {
                defaultValue: "Frequent slip patterns",
              })}
            </h4>
            {(radar?.top_slips ?? []).length > 0 ? (
              <ul className="space-y-2">
                {(radar?.top_slips ?? []).map((slip) => (
                  <li
                    key={slip.misconception_code}
                    data-testid={`calc-radar-slip-${slip.misconception_code}`}
                    className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13px] font-medium text-[var(--foreground)]">
                        <InlineMathText text={(!zh && slip.tag_en) || slip.tag_zh} inlineDisplayMath />
                      </span>
                      <span className="shrink-0 text-[12px] tabular-nums text-[var(--primary)]">
                        {t("calcDrill.radar.slipHitCount", {
                          count: slip.hit_count,
                          defaultValue: "{{count}} hits",
                        })}
                      </span>
                    </div>
                    {slip.recommended_levels.length > 0 ? (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {slip.recommended_levels.map((lv) => (
                          <button
                            key={lv}
                            type="button"
                            data-testid={`calc-radar-jump-${lv}`}
                            onClick={() => onSelectLevel?.(lv)}
                            className="rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-[12px] font-medium tabular-nums text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
                          >
                            {t("calcDrill.radar.levelChip", {
                              level: lv,
                              defaultValue: "Level {{level}}",
                            })}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-4 text-[12.5px] text-[var(--muted-foreground)]">
                {t("calcDrill.radar.noSlips", {
                  defaultValue:
                    "No repeated slip patterns recorded yet. Practice a few levels to surface targeted diagnostics.",
                })}
              </p>
            )}

            {(radar?.recommended_level_nos ?? []).length > 0 ? (
              <div className="pt-1">
                <p className="mb-1.5 text-[12px] font-medium text-[var(--muted-foreground)]">
                  {t("calcDrill.radar.recommendedTitle", {
                    defaultValue: "Recommended next drills",
                  })}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {(radar?.recommended_level_nos ?? []).map((lv) => (
                    <button
                      key={lv}
                      type="button"
                      onClick={() => onSelectLevel?.(lv)}
                      className="rounded-md border border-[var(--primary)] bg-[var(--background)] px-2.5 py-1 text-[12px] font-semibold tabular-nums text-[var(--primary)] transition-colors hover:bg-[var(--accent)]"
                    >
                      {t("calcDrill.radar.levelChip", {
                        level: lv,
                        defaultValue: "Level {{level}}",
                      })}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        </div>
      )}
    </section>
  );
}

export default CalcWeaknessRadar;
