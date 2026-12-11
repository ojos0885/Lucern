"use client";

import { useMemo } from "react";
import { Flame, CalendarCheck2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import type {
  Heatmap180dPoint,
  WeeklyRhythm7dPoint,
} from "../transport/fsrs-bento-api";

export interface SixMonthConsistencyHeatmapProps {
  heatmap180d: Heatmap180dPoint[];
  weeklyRhythm7d: WeeklyRhythm7dPoint[];
  activeDays180d: number;
  currentStreakDays: number;
}

const TERRACOTTA_LEVEL_COLORS: readonly string[] = [
  "var(--muted)",
  "rgba(168, 75, 24, 0.25)",
  "rgba(168, 75, 24, 0.48)",
  "rgba(168, 75, 24, 0.74)",
  "#a84b18",
];

function clampIntensity(level: number): 0 | 1 | 2 | 3 | 4 {
  if (!Number.isFinite(level) || level <= 0) return 0;
  if (level === 1) return 1;
  if (level === 2) return 2;
  if (level === 3) return 3;
  return 4;
}

function weekdayMonZero(dateStr: string): number {
  const dt = new Date(`${dateStr}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return 0;
  return (dt.getUTCDay() + 6) % 7;
}

export function SixMonthConsistencyHeatmap({
  heatmap180d,
  weeklyRhythm7d,
  activeDays180d,
  currentStreakDays,
}: SixMonthConsistencyHeatmapProps) {
  const { t } = useTranslation();

  const columns = useMemo(() => {
    if (!heatmap180d.length) return [];
    const leadingPad = weekdayMonZero(heatmap180d[0].date);
    const padded: Array<Heatmap180dPoint | null> = [
      ...Array.from({ length: leadingPad }, () => null),
      ...heatmap180d,
    ];
    while (padded.length % 7 !== 0) {
      padded.push(null);
    }
    const cols: Array<{
      key: string;
      monthTick: string | null;
      cells: Array<Heatmap180dPoint | null>;
    }> = [];
    let lastMonth = "";
    for (let i = 0; i < padded.length; i += 7) {
      const slice = padded.slice(i, i + 7);
      const firstReal = slice.find((item): item is Heatmap180dPoint => item !== null);
      let monthTick: string | null = null;
      if (firstReal) {
        const parts = firstReal.date.split("-");
        const monthCode = parts.length >= 2 ? parts[1] : "";
        if (monthCode && monthCode !== lastMonth) {
          lastMonth = monthCode;
          monthTick = String(Number(monthCode));
        }
      }
      cols.push({
        key: firstReal ? firstReal.date : `col-${i}`,
        monthTick,
        cells: slice,
      });
    }
    return cols;
  }, [heatmap180d]);

  const rhythmDays = useMemo(() => {
    const items = weeklyRhythm7d.slice(-7);
    const maxVal = Math.max(
      1,
      ...items.map((d) =>
        d.estimated_minutes > 0 ? d.estimated_minutes : d.review_count,
      ),
    );
    return items.map((item) => {
      const val =
        item.estimated_minutes > 0 ? item.estimated_minutes : item.review_count;
      const pct = val > 0 ? Math.max(12, Math.round((val / maxVal) * 100)) : 0;
      return {
        ...item,
        heightPct: pct,
      };
    });
  }, [weeklyRhythm7d]);

  const weekdayLabel = (weekdayIndex: number): string => {
    switch (weekdayIndex) {
      case 0:
        return t("reviewBento.weekday.mon", { defaultValue: "Mon" });
      case 1:
        return t("reviewBento.weekday.tue", { defaultValue: "Tue" });
      case 2:
        return t("reviewBento.weekday.wed", { defaultValue: "Wed" });
      case 3:
        return t("reviewBento.weekday.thu", { defaultValue: "Thu" });
      case 4:
        return t("reviewBento.weekday.fri", { defaultValue: "Fri" });
      case 5:
        return t("reviewBento.weekday.sat", { defaultValue: "Sat" });
      default:
        return t("reviewBento.weekday.sun", { defaultValue: "Sun" });
    }
  };

  return (
    <section
      data-testid="six-month-consistency-heatmap"
      className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold text-[var(--foreground)]">
            {t("reviewBento.heatmap.title", {
              defaultValue: "6-Month Recall Consistency",
            })}
          </h3>
          <p className="mt-0.5 text-[12.5px] text-[var(--muted-foreground)]">
            {t("reviewBento.heatmap.subtitle", {
              defaultValue:
                "Daily practice cadence over the past 180 days and this week's rhythm",
            })}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[12.5px]">
          <span
            data-testid="heatmap-active-days-badge"
            className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 font-medium tabular-nums text-[var(--foreground)]"
          >
            <CalendarCheck2
              size={14}
              aria-hidden="true"
              className="shrink-0 text-[#1e6f43]"
            />
            {t("reviewBento.heatmap.activeDaysCount", {
              defaultValue: "{{count}} active days",
              count: activeDays180d,
            })}
          </span>

          <span
            data-testid="heatmap-streak-badge"
            className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 font-medium tabular-nums text-[var(--foreground)]"
          >
            <Flame
              size={14}
              aria-hidden="true"
              className="shrink-0 text-[#a84b18]"
            />
            {t("reviewBento.heatmap.streakCount", {
              defaultValue: "{{count}}-day streak",
              count: currentStreakDays,
            })}
          </span>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_220px]">
        <div className="min-w-0">
          <div className="overflow-x-auto pb-1">
            <div className="inline-flex flex-col gap-1.5">
              <div className="flex items-end gap-1 text-[12px] text-[var(--muted-foreground)]">
                {columns.map((col) => (
                  <div
                    key={`m-${col.key}`}
                    className="w-3 shrink-0 text-left tabular-nums"
                  >
                    {col.monthTick
                      ? t("reviewBento.heatmap.monthNumber", {
                          defaultValue: "{{month}}",
                          month: col.monthTick,
                        })
                      : ""}
                  </div>
                ))}
              </div>

              <div
                data-testid="heatmap-180d-grid"
                role="group"
                aria-label={t("reviewBento.heatmap.gridAriaLabel", {
                  defaultValue: "180-day recall activity heatmap",
                })}
                className="flex gap-1"
              >
                {columns.map((col) => (
                  <div key={col.key} className="flex flex-col gap-1">
                    {col.cells.map((cell, rowIdx) => {
                      if (!cell) {
                        return (
                          <span
                            key={`empty-${col.key}-${rowIdx}`}
                            aria-hidden="true"
                            className="block h-3 w-3"
                          />
                        );
                      }
                      const tier = clampIntensity(cell.intensity_level);
                      const cellLabel = t("reviewBento.heatmap.cellTooltip", {
                        defaultValue: "{{date}}: {{reviews}} reviews ({{correct}} recalled)",
                        date: cell.date,
                        reviews: cell.review_count,
                        correct: cell.correct_count,
                      });
                      return (
                        <Tooltip key={cell.date} label={cellLabel} side="top">
                          <button
                            type="button"
                            data-testid={`heatmap-cell-${cell.date}`}
                            data-intensity={tier}
                            aria-label={cellLabel}
                            className="block h-3 w-3 rounded-[3px] border border-[var(--border)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
                            style={{
                              backgroundColor: TERRACOTTA_LEVEL_COLORS[tier],
                            }}
                          />
                        </Tooltip>
                      );
                    })}
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="mt-2 flex items-center justify-end gap-1.5 text-[12px] text-[var(--muted-foreground)]">
            <span>
              {t("reviewBento.heatmap.legendLess", { defaultValue: "Less" })}
            </span>
            {TERRACOTTA_LEVEL_COLORS.map((color, idx) => (
              <span
                key={`legend-${idx}`}
                aria-hidden="true"
                className="inline-block h-2.5 w-2.5 rounded-[2px] border border-[var(--border)]"
                style={{ backgroundColor: color }}
              />
            ))}
            <span>
              {t("reviewBento.heatmap.legendMore", { defaultValue: "More" })}
            </span>
          </div>
        </div>

        <div
          data-testid="weekly-rhythm-7d"
          className="flex min-w-0 flex-col justify-between rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3"
        >
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-[12.5px] font-medium text-[var(--foreground)]">
              {t("reviewBento.rhythm.title", {
                defaultValue: "7-Day Rhythm",
              })}
            </span>
            <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
              {t("reviewBento.rhythm.unit", {
                defaultValue: "min / day",
              })}
            </span>
          </div>

          <div className="mt-3 flex h-24 items-end justify-between gap-1.5">
            {rhythmDays.map((day) => {
              const dayName = weekdayLabel(day.weekday_index);
              const tip = t("reviewBento.rhythm.barTooltip", {
                defaultValue: "{{date}}: {{minutes}} min · {{reviews}} reviews",
                date: day.date,
                minutes: Math.round(day.estimated_minutes),
                reviews: day.review_count,
              });
              return (
                <Tooltip key={day.date} label={tip} side="top" className="flex-1">
                  <button
                    type="button"
                    data-testid={`rhythm-bar-${day.date}`}
                    aria-label={tip}
                    className="flex h-full w-full flex-col items-center justify-end gap-1 rounded-[var(--dt-radius-sm)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
                  >
                    <div className="flex h-16 w-full items-end justify-center rounded-[3px] bg-[var(--muted)] p-0.5">
                      {day.heightPct > 0 ? (
                        <div
                          className="w-full rounded-[2px] transition-[height] duration-[var(--dt-duration-short)]"
                          style={{
                            height: `${day.heightPct}%`,
                            backgroundColor: "#a84b18",
                          }}
                        />
                      ) : null}
                    </div>
                    <span className="text-[12px] text-[var(--muted-foreground)]">
                      {dayName}
                    </span>
                  </button>
                </Tooltip>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
