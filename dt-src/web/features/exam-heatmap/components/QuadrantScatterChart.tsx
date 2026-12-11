"use client";

import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type {
  ExamKcHeatSummary,
  ExamOverlayResponse,
  ExamQuadrant,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SvgMathTspans } from "@/features/whiteboard/charts/WbChartHeader";
import { SVG_MATH_TEXT_STYLE } from "@/features/whiteboard/lib/exportSvgAsset";
import { fallbackUnitIdFromKc } from "./ChapterYearHeatmapMatrix";

export interface QuadrantScatterChartProps {
  kcs: ExamKcHeatSummary[];
  quadrantSummary: ExamOverlayResponse["quadrant_summary"];
  activeQuadrant: ExamQuadrant | null;
  selectedUnitId: string | null;
  onToggleQuadrant: (quadrant: ExamQuadrant) => void;
  onSelectKc: (kc: ExamKcHeatSummary) => void;
}

const QUADRANTS: readonly ExamQuadrant[] = [
  "Q1_goldmine",
  "Q2_guard",
  "Q3_defer",
  "Q4_ballast",
];

const SVG_W = 440;
const SVG_H = 330;
const MARGIN = { left: 46, right: 16, top: 24, bottom: 44 };
const PLOT_W = SVG_W - MARGIN.left - MARGIN.right;
const PLOT_H = SVG_H - MARGIN.top - MARGIN.bottom;
const CORNER_SAFE_Y = 30;

function hashString(input: string): number {
  let h = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function clamp(val: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, val));
}

function kcPointsAndYears(kc: ExamKcHeatSummary): {
  totalPoints: number;
  years: number[];
} {
  let pts = 0;
  const yearSet = new Set<number>();
  for (const ev of kc.official_evidence ?? []) {
    pts += Number(ev.points || 0);
    const y = Math.trunc(Number(ev.exam_year));
    if (Number.isInteger(y) && y > 0) yearSet.add(y);
  }
  for (const ev of kc.user_evidence ?? []) {
    pts += Number(ev.points || 0);
    const y = Math.trunc(Number(ev.exam_year));
    if (Number.isInteger(y) && y > 0) yearSet.add(y);
  }
  return {
    totalPoints: Math.round(pts * 10) / 10,
    years: [...yearSet].sort((a, b) => a - b),
  };
}

function quadrantFillToken(q: ExamQuadrant): string {
  switch (q) {
    case "Q1_goldmine":
      return "var(--primary)";
    case "Q2_guard":
      return "var(--warning)";
    case "Q4_ballast":
      return "var(--success)";
    case "Q3_defer":
    default:
      return "var(--muted-foreground)";
  }
}

function quadrantPillStyle(q: ExamQuadrant): {
  bg: string;
  fg: string;
  border: string;
} {
  switch (q) {
    case "Q1_goldmine":
      return {
        bg: "var(--accent)",
        fg: "var(--accent-foreground)",
        border: "var(--primary)",
      };
    case "Q2_guard":
      return {
        bg: "var(--warning-surface)",
        fg: "var(--warning-foreground)",
        border: "var(--warning)",
      };
    case "Q4_ballast":
      return {
        bg: "var(--success-surface)",
        fg: "var(--success-foreground)",
        border: "var(--success)",
      };
    case "Q3_defer":
    default:
      return {
        bg: "var(--muted)",
        fg: "var(--muted-foreground)",
        border: "var(--border)",
      };
  }
}

export function QuadrantScatterChart({
  kcs,
  quadrantSummary,
  activeQuadrant,
  selectedUnitId,
  onToggleQuadrant,
  onSelectKc,
}: QuadrantScatterChartProps) {
  const { t } = useTranslation();
  const [hoveredKc, setHoveredKc] = useState<ExamKcHeatSummary | null>(null);

  const quadrantLabel = (q: ExamQuadrant) => {
    switch (q) {
      case "Q1_goldmine":
        return t("examHeatmap.quadrant.Q1_goldmine", {
          defaultValue: "Q1 Goldmine",
        });
      case "Q2_guard":
        return t("examHeatmap.quadrant.Q2_guard", {
          defaultValue: "Q2 Guard",
        });
      case "Q3_defer":
        return t("examHeatmap.quadrant.Q3_defer", {
          defaultValue: "Q3 Defer",
        });
      case "Q4_ballast":
        return t("examHeatmap.quadrant.Q4_ballast", {
          defaultValue: "Q4 Ballast",
        });
    }
  };

  const plottedDots = useMemo(() => {
    const selectedList =
      kcs.length <= 200
        ? kcs
        : [...kcs]
            .sort((a, b) => {
              const aMatch =
                selectedUnitId &&
                (a.unit_id || fallbackUnitIdFromKc(a.kc_id)) === selectedUnitId
                  ? 1
                  : 0;
              const bMatch =
                selectedUnitId &&
                (b.unit_id || fallbackUnitIdFromKc(b.kc_id)) === selectedUnitId
                  ? 1
                  : 0;
              if (aMatch !== bMatch) return bMatch - aMatch;
              return b.exam_weight - a.exam_weight;
            })
            .slice(0, 180);

    const enriched = selectedList.map((kc) => ({
      kc,
      ...kcPointsAndYears(kc),
    }));
    const maxPts = enriched.reduce(
      (acc, item) => Math.max(acc, item.totalPoints),
      15,
    );

    const xSplit = MARGIN.left + 0.75 * PLOT_W;
    const ySplit = MARGIN.top + 0.5 * PLOT_H;

    return enriched.map(({ kc, totalPoints, years }) => {
      const m = clamp(Number(kc.honest_mastery || 0), 0, 1);
      const w = clamp(Number(kc.exam_weight || 0), 0, 1);
      const h = hashString(kc.kc_id);
      const ux = (h & 0xffff) / 0xffff;
      const uy = ((h >>> 16) & 0xffff) / 0xffff;

      const dx =
        m <= 0.04
          ? 4 + ux * 18
          : m >= 0.96
            ? -(4 + ux * 18)
            : (ux - 0.5) * 16;
      const dy =
        w <= 0.04
          ? -(4 + uy * 14)
          : w >= 0.96
            ? 4 + uy * 14
            : (uy - 0.5) * 14;

      const rawCx = MARGIN.left + m * PLOT_W + dx;
      const usableH = Math.max(40, PLOT_H - CORNER_SAFE_Y * 2);
      const rawCy = MARGIN.top + CORNER_SAFE_Y + (1 - w) * usableH + dy;

      const cx =
        Math.round(
          (m < 0.75
            ? clamp(rawCx, MARGIN.left + 8, xSplit - 8)
            : clamp(rawCx, xSplit + 8, MARGIN.left + PLOT_W - 8)) * 10,
        ) / 10;
      const cy =
        Math.round(
          (w >= 0.5
            ? clamp(rawCy, MARGIN.top + CORNER_SAFE_Y + 4, ySplit - 8)
            : clamp(rawCy, ySplit + 8, MARGIN.top + PLOT_H - CORNER_SAFE_Y - 4)) * 10,
        ) / 10;
      const radiusRatio =
        totalPoints > 0 ? clamp(totalPoints / maxPts, 0, 1) : w * 0.6;
      const r = Math.round((4.5 + radiusRatio * 5.5) * 10) / 10;

      const unitMatch =
        !selectedUnitId ||
        (kc.unit_id || fallbackUnitIdFromKc(kc.kc_id)) === selectedUnitId;
      const quadMatch = !activeQuadrant || kc.quadrant === activeQuadrant;
      const dimmed = !(unitMatch && quadMatch);

      return {
        kc,
        cx,
        cy,
        r,
        totalPoints,
        years,
        dimmed,
      };
    });
  }, [activeQuadrant, kcs, selectedUnitId]);

  const xSplit = MARGIN.left + 0.75 * PLOT_W;
  const ySplit = MARGIN.top + 0.5 * PLOT_H;
  const hoveredStats = hoveredKc ? kcPointsAndYears(hoveredKc) : null;

  return (
    <div
      data-testid="quadrant-scatter-chart"
      className="flex min-w-0 flex-col gap-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5"
    >
      <div className="flex items-center justify-between gap-2">
        <h4 className="font-serif text-[14px] font-semibold text-[var(--foreground)]">
          {t("examHeatmap.scatter.title", {
            defaultValue: "Priority Quadrant Map",
          })}
        </h4>
      </div>

      <div className="grid grid-cols-2 gap-1.5">
        {QUADRANTS.map((q) => {
          const count = quadrantSummary[q] ?? 0;
          const tone = quadrantPillStyle(q);
          const selected = activeQuadrant === q;
          return (
            <button
              key={q}
              type="button"
              data-testid={`quadrant-card-${q}`}
              aria-pressed={selected}
              onClick={() => onToggleQuadrant(q)}
              style={{
                backgroundColor: tone.bg,
                color: tone.fg,
                borderColor: selected ? "var(--foreground)" : tone.border,
              }}
              className="flex items-center justify-between gap-1.5 rounded-[var(--dt-radius-md)] border px-2.5 py-1.5 text-left text-[12px] font-medium transition-[transform,border-color] active:scale-[0.98]"
            >
              <span className="truncate">{quadrantLabel(q)}</span>
              <span className="shrink-0 font-semibold tabular-nums">
                {count}
              </span>
            </button>
          );
        })}
      </div>

      <div className="overflow-hidden rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] p-1.5">
        <svg
          viewBox={`0 0 ${SVG_W} ${SVG_H}`}
          className="h-auto w-full select-none"
          role="img"
          aria-label={t("examHeatmap.scatter.svgAria", {
            defaultValue:
              "Four-quadrant scatter plot of honest mastery versus exam weight",
          })}
        >
          {/* Q1: Top-Left (High Weight, Low Mastery) */}
          <rect
            x={MARGIN.left}
            y={MARGIN.top}
            width={xSplit - MARGIN.left}
            height={ySplit - MARGIN.top}
            fill="color-mix(in srgb, var(--primary) 8%, transparent)"
          />
          {/* Q2: Top-Right (High Weight, High Mastery / Guard) */}
          <rect
            x={xSplit}
            y={MARGIN.top}
            width={MARGIN.left + PLOT_W - xSplit}
            height={ySplit - MARGIN.top}
            fill="color-mix(in srgb, var(--warning) 8%, transparent)"
          />
          {/* Q3: Bottom-Left (Low Weight, Low Mastery / Defer) */}
          <rect
            x={MARGIN.left}
            y={ySplit}
            width={xSplit - MARGIN.left}
            height={MARGIN.top + PLOT_H - ySplit}
            fill="color-mix(in srgb, var(--muted-foreground) 5%, transparent)"
          />
          {/* Q4: Bottom-Right (Low Weight, High Mastery / Ballast) */}
          <rect
            x={xSplit}
            y={ySplit}
            width={MARGIN.left + PLOT_W - xSplit}
            height={MARGIN.top + PLOT_H - ySplit}
            fill="color-mix(in srgb, var(--success) 8%, transparent)"
          />

          {/* Outer Plot Border */}
          <rect
            x={MARGIN.left}
            y={MARGIN.top}
            width={PLOT_W}
            height={PLOT_H}
            fill="none"
            stroke="var(--border)"
            strokeWidth={1}
          />

          {/* Threshold Lines X=75% and Y=0.50 */}
          <line
            x1={xSplit}
            y1={MARGIN.top}
            x2={xSplit}
            y2={MARGIN.top + PLOT_H}
            stroke="var(--muted-foreground)"
            strokeWidth={1}
            strokeDasharray="4 4"
            opacity={0.65}
          />
          <line
            x1={MARGIN.left}
            y1={ySplit}
            x2={MARGIN.left + PLOT_W}
            y2={ySplit}
            stroke="var(--muted-foreground)"
            strokeWidth={1}
            strokeDasharray="4 4"
            opacity={0.65}
          />

          {/* Quadrant Corner Labels */}
          <text
            x={MARGIN.left + 8}
            y={MARGIN.top + 16}
            fontSize={11.5}
            fontWeight={600}
            style={SVG_MATH_TEXT_STYLE}
            fill="var(--accent-foreground)"
          >
            <SvgMathTspans
              text={t("examHeatmap.scatter.quadrantLabelWithCount", {
                label: quadrantLabel("Q1_goldmine"),
                count: quadrantSummary.Q1_goldmine ?? 0,
                defaultValue: "{{label}} ({{count}})",
              })}
            />
          </text>
          <text
            x={MARGIN.left + PLOT_W - 8}
            y={MARGIN.top + 16}
            textAnchor="end"
            fontSize={11.5}
            fontWeight={600}
            style={SVG_MATH_TEXT_STYLE}
            fill="var(--warning-foreground)"
          >
            <SvgMathTspans
              text={t("examHeatmap.scatter.quadrantLabelWithCount", {
                label: quadrantLabel("Q2_guard"),
                count: quadrantSummary.Q2_guard ?? 0,
                defaultValue: "{{label}} ({{count}})",
              })}
            />
          </text>
          <text
            x={MARGIN.left + 8}
            y={MARGIN.top + PLOT_H - 8}
            fontSize={11.5}
            fontWeight={500}
            style={SVG_MATH_TEXT_STYLE}
            fill="var(--muted-foreground)"
          >
            <SvgMathTspans
              text={t("examHeatmap.scatter.quadrantLabelWithCount", {
                label: quadrantLabel("Q3_defer"),
                count: quadrantSummary.Q3_defer ?? 0,
                defaultValue: "{{label}} ({{count}})",
              })}
            />
          </text>
          <text
            x={MARGIN.left + PLOT_W - 8}
            y={MARGIN.top + PLOT_H - 8}
            textAnchor="end"
            fontSize={11.5}
            fontWeight={600}
            style={SVG_MATH_TEXT_STYLE}
            fill="var(--success-foreground)"
          >
            <SvgMathTspans
              text={t("examHeatmap.scatter.quadrantLabelWithCount", {
                label: quadrantLabel("Q4_ballast"),
                count: quadrantSummary.Q4_ballast ?? 0,
                defaultValue: "{{label}} ({{count}})",
              })}
            />
          </text>

          {/* X Axis Ticks */}
          {[
            { pct: 0, label: "0%" },
            { pct: 0.5, label: "50%" },
            { pct: 0.75, label: "75%" },
            { pct: 1, label: "100%" },
          ].map((tick) => (
            <text
              key={tick.label}
              x={MARGIN.left + tick.pct * PLOT_W}
              y={MARGIN.top + PLOT_H + 16}
              textAnchor={
                tick.pct === 0 ? "start" : tick.pct === 1 ? "end" : "middle"
              }
              fontSize={12}
              style={SVG_MATH_TEXT_STYLE}
              fill="var(--muted-foreground)"
            >
              {tick.label}
            </text>
          ))}
          <text
            x={MARGIN.left + PLOT_W / 2}
            y={SVG_H - 6}
            textAnchor="middle"
            fontSize={12}
            style={SVG_MATH_TEXT_STYLE}
            fill="var(--foreground-secondary)"
          >
            {t("examHeatmap.scatter.xAxisLabel", {
              defaultValue: "Honest Mastery",
            })}
          </text>

          {/* Y Axis Ticks */}
          {[
            { w: 0, label: "0" },
            { w: 0.5, label: "0.5" },
            { w: 1, label: "1.0" },
          ].map((tick) => (
            <text
              key={tick.label}
              x={MARGIN.left - 8}
              y={MARGIN.top + (1 - tick.w) * PLOT_H + 4}
              textAnchor="end"
              fontSize={12}
              style={SVG_MATH_TEXT_STYLE}
              fill="var(--muted-foreground)"
            >
              {tick.label}
            </text>
          ))}
          <text
            x={14}
            y={MARGIN.top + PLOT_H / 2}
            textAnchor="middle"
            fontSize={12}
            style={SVG_MATH_TEXT_STYLE}
            fill="var(--foreground-secondary)"
            transform={`rotate(-90 14 ${MARGIN.top + PLOT_H / 2})`}
          >
            {t("examHeatmap.scatter.yAxisLabel", {
              defaultValue: "Exam Weight",
            })}
          </text>

          {/* Data Points */}
          {plottedDots.map(({ kc, cx, cy, r, totalPoints, dimmed }) => {
            const isActive = hoveredKc?.kc_id === kc.kc_id;
            const masteryPct = Math.round((kc.honest_mastery || 0) * 100);
            const dotAria = t("examHeatmap.scatter.dotAria", {
              name: kc.kc_name || kc.kc_id,
              pts: totalPoints,
              mastery: masteryPct,
              defaultValue: "{{name}} · {{pts}} pts · Mastery {{mastery}}%",
            });
            return (
              <circle
                key={kc.kc_id}
                data-testid={`scatter-dot-${kc.kc_id}`}
                cx={cx}
                cy={cy}
                r={isActive ? r + 1.5 : r}
                fill={quadrantFillToken(kc.quadrant)}
                fillOpacity={dimmed ? 0.18 : isActive ? 1 : 0.85}
                stroke={isActive ? "var(--foreground)" : "var(--card)"}
                strokeWidth={isActive ? 2 : 1.5}
                tabIndex={0}
                role="button"
                aria-label={dotAria}
                className="cursor-pointer outline-none transition-[opacity,stroke-width]"
                onClick={() => onSelectKc(kc)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectKc(kc);
                  }
                }}
                onMouseEnter={() => setHoveredKc(kc)}
                onMouseLeave={() =>
                  setHoveredKc((prev) =>
                    prev?.kc_id === kc.kc_id ? null : prev,
                  )
                }
                onFocus={() => setHoveredKc(kc)}
                onBlur={() =>
                  setHoveredKc((prev) =>
                    prev?.kc_id === kc.kc_id ? null : prev,
                  )
                }
              />
            );
          })}
        </svg>
      </div>

      <div
        data-testid="scatter-hover-readout"
        aria-live="polite"
        className="flex min-h-[44px] flex-col justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12px]"
      >
        {hoveredKc && hoveredStats ? (
          <>
            <div className="truncate font-medium text-[var(--foreground)]">
              <InlineMathText
                text={hoveredKc.kc_name || hoveredKc.kc_id}
                inlineDisplayMath
              />
            </div>
            <div className="tabular-nums text-[var(--muted-foreground)]">
              {hoveredStats.years.length > 0
                ? t("examHeatmap.scatter.readoutMeta", {
                    pts: hoveredStats.totalPoints,
                    mastery: Math.round((hoveredKc.honest_mastery || 0) * 100),
                    years: hoveredStats.years.join("/"),
                    defaultValue:
                      "5-yr {{pts}} pts · Mastery {{mastery}}% · {{years}}",
                  })
                : t("examHeatmap.scatter.readoutNoYear", {
                    weight: hoveredKc.exam_weight.toFixed(2),
                    mastery: Math.round((hoveredKc.honest_mastery || 0) * 100),
                    defaultValue: "Weight {{weight}} · Mastery {{mastery}}%",
                  })}
            </div>
          </>
        ) : (
          <span className="text-[var(--muted-foreground)]">
            {t("examHeatmap.scatter.hoverHint", {
              defaultValue:
                "Hover or focus any bubble to inspect score & mastery; click to open exam provenance.",
            })}
          </span>
        )}
      </div>
    </div>
  );
}
