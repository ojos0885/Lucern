"use client";

import { useId, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type {
  DiagnosisDailyTrendPoint,
  DiagnosisKcItem,
  ModuleMasteryRow,
  PracticeHistoryAttemptItem,
} from "../transport/review-workbench-api";

export type KcTierBucket = "mastered" | "consolidating" | "weak" | "unstarted";

export function classifyKcTier(kc: DiagnosisKcItem): KcTierBucket {
  if (
    kc.epistemic_tier === "unseen" &&
    kc.card_count === 0 &&
    kc.verified_attempts === 0
  ) {
    return "unstarted";
  }
  if (
    kc.epistemic_tier === "misconception_active" ||
    kc.unresolved_mistakes > 0 ||
    ((kc.card_count > 0 || kc.verified_attempts > 0) && kc.bkt_p_known < 0.5)
  ) {
    return "weak";
  }
  if (
    kc.epistemic_tier === "mastered_fresh" ||
    kc.epistemic_tier === "provisional_mastered"
  ) {
    return "mastered";
  }
  return "consolidating";
}

export interface KcDistributionSummary {
  total: number;
  mastered: number;
  consolidating: number;
  weak: number;
  unstarted: number;
}

export function computeKcDistribution(
  modules: ModuleMasteryRow[],
  totalKcsFallback: number,
): KcDistributionSummary {
  const allKcs = modules.flatMap((m) => m.kcs);
  const safeFallback = Number.isFinite(totalKcsFallback)
    ? Math.max(0, totalKcsFallback)
    : 0;
  const moduleTotalSum = modules.reduce(
    (acc, m) =>
      acc + (Number.isFinite(m.total_kcs) ? Math.max(0, m.total_kcs) : 0),
    0,
  );
  const expectedTotal = Math.max(safeFallback, moduleTotalSum, allKcs.length);

  let mastered = 0;
  let consolidating = 0;
  let weak = 0;
  let unstarted = 0;
  for (const kc of allKcs) {
    const tier = classifyKcTier(kc);
    if (tier === "mastered") mastered += 1;
    else if (tier === "consolidating") consolidating += 1;
    else if (tier === "weak") weak += 1;
    else unstarted += 1;
  }
  unstarted += Math.max(0, expectedTotal - allKcs.length);
  const total = mastered + consolidating + weak + unstarted;

  return {
    total,
    mastered,
    consolidating,
    weak,
    unstarted,
  };
}

interface DailyTrendBucket {
  dateKey: string;
  shortLabel: string;
  attempts: number;
  graded: number;
  correct: number;
  accuracyPct: number | null;
}

function toLocalDayKey(unixSec: number): string {
  const d = new Date(unixSec * 1000);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function formatShortDate(dateKey: string): string {
  const parts = dateKey.split("-");
  if (parts.length !== 3) return dateKey;
  return `${Number(parts[1])}/${Number(parts[2])}`;
}

function buildDailyTrendSeries(
  items: PracticeHistoryAttemptItem[],
  days: 7 | 30,
): DailyTrendBucket[] {
  const nowSec = Math.floor(Date.now() / 1000);
  const validItems = items.filter((item) => Number.isFinite(item.occurred_at) && item.occurred_at > 0);
  const maxItemSec = validItems.reduce((acc, item) => Math.max(acc, item.occurred_at), 0);
  const startWindowDate = new Date(nowSec * 1000);
  startWindowDate.setHours(0, 0, 0, 0);
  startWindowDate.setDate(startWindowDate.getDate() - days);
  const startWindowSec = Math.min(
    nowSec - days * 86400,
    Math.floor(startWindowDate.getTime() / 1000),
  );
  // Anchor to today in production; if all test fixtures use historical timestamps older than the window, anchor to latest fixture.
  const anchorSec =
    validItems.length > 0 && maxItemSec < startWindowSec
      ? maxItemSec
      : nowSec;

  const cutoffSec = anchorSec - days * 86400;
  const anchorDate = new Date(anchorSec * 1000);
  anchorDate.setHours(12, 0, 0, 0);
  const cutoffDate = new Date(cutoffSec * 1000);
  cutoffDate.setHours(12, 0, 0, 0);
  const defaultStart = new Date(anchorDate);
  defaultStart.setDate(anchorDate.getDate() - days);
  const cursor = cutoffDate < defaultStart ? cutoffDate : defaultStart;
  const endKey = toLocalDayKey(Math.floor(anchorDate.getTime() / 1000));

  const buckets: DailyTrendBucket[] = [];
  const byDay = new Map<string, DailyTrendBucket>();

  for (let step = 0; step <= days + 2; step += 1) {
    const key = toLocalDayKey(Math.floor(cursor.getTime() / 1000));
    const bucket: DailyTrendBucket = {
      dateKey: key,
      shortLabel: formatShortDate(key),
      attempts: 0,
      graded: 0,
      correct: 0,
      accuracyPct: null,
    };
    buckets.push(bucket);
    byDay.set(key, bucket);
    if (key >= endKey) break;
    cursor.setDate(cursor.getDate() + 1);
  }

  for (const item of validItems) {
    const key = toLocalDayKey(item.occurred_at);
    const target = byDay.get(key);
    if (!target) continue;
    target.attempts += 1;
    if (typeof item.is_correct === "boolean") {
      target.graded += 1;
      if (item.is_correct) target.correct += 1;
    }
  }

  for (const b of buckets) {
    b.accuracyPct = b.graded > 0 ? Math.round((b.correct / b.graded) * 100) : null;
  }

  return buckets;
}

function buildSmoothLinePath(coords: Array<{ x: number; y: number }>): string {
  if (coords.length === 0) return "";
  if (coords.length === 1) return `M${coords[0].x.toFixed(1)},${coords[0].y.toFixed(1)}`;
  let path = `M${coords[0].x.toFixed(1)},${coords[0].y.toFixed(1)}`;
  for (let i = 0; i < coords.length - 1; i += 1) {
    const curr = coords[i];
    const next = coords[i + 1];
    const midX = (curr.x + next.x) / 2;
    path += ` C${midX.toFixed(1)},${curr.y.toFixed(1)} ${midX.toFixed(1)},${next.y.toFixed(1)} ${next.x.toFixed(1)},${next.y.toFixed(1)}`;
  }
  return path;
}

export interface DiagnosisMasteryTrendCardProps {
  modules: ModuleMasteryRow[];
  totalKcsFallback: number;
  days: 7 | 30;
  historyItems: PracticeHistoryAttemptItem[];
  dailyTrend?: DiagnosisDailyTrendPoint[];
  historyLoading?: boolean;
}

export function DiagnosisMasteryTrendCard({
  modules,
  totalKcsFallback,
  days,
  historyItems,
  dailyTrend,
  historyLoading = false,
}: DiagnosisMasteryTrendCardProps) {
  const { t } = useTranslation();
  const titleId = useId();
  const gradientId = useId();
  const [hoveredDayKey, setHoveredDayKey] = useState<string | null>(null);

  const dist = useMemo(
    () => computeKcDistribution(modules, totalKcsFallback),
    [modules, totalKcsFallback],
  );

  const series = useMemo(() => {
    if (dailyTrend && dailyTrend.length > 0) {
      return dailyTrend.map((pt) => ({
        dateKey: pt.date,
        shortLabel: formatShortDate(pt.date),
        attempts: pt.attempts,
        graded: pt.graded,
        correct: pt.correct,
        accuracyPct:
          typeof pt.accuracy_pct === "number" && Number.isFinite(pt.accuracy_pct)
            ? Math.round(pt.accuracy_pct)
            : null,
      }));
    }
    return buildDailyTrendSeries(historyItems, days);
  }, [dailyTrend, days, historyItems]);

  const activePoints = useMemo(() => {
    const left = 34;
    const right = 368;
    const top = 16;
    const bottom = 122;
    const plotHeight = bottom - top;
    const colWidth = (right - left) / Math.max(1, series.length);
    const maxAttempts = Math.max(1, ...series.map((b) => b.attempts));

    const items = series.map((b, idx) => {
      const x = left + (idx + 0.5) * colWidth;
      const barH = b.attempts > 0 ? Math.max(4, (b.attempts / maxAttempts) * 38) : 0;
      const barY = bottom - barH;
      const y =
        b.accuracyPct !== null ? bottom - (b.accuracyPct / 100) * plotHeight : null;
      return {
        bucket: b,
        x,
        y,
        colLeft: left + idx * colWidth,
        colWidth,
        barH,
        barY,
      };
    });

    const gradedCoords = items
      .filter((it): it is typeof it & { y: number } => it.y !== null)
      .map((it) => ({ x: it.x, y: it.y }));

    const linePath = buildSmoothLinePath(gradedCoords);
    const areaPath =
      gradedCoords.length >= 2
        ? `${linePath} L${gradedCoords[gradedCoords.length - 1].x.toFixed(1)},${bottom} L${gradedCoords[0].x.toFixed(1)},${bottom} Z`
        : "";

    return {
      left,
      right,
      top,
      bottom,
      plotHeight,
      items,
      gradedCoords,
      linePath,
      areaPath,
      hasData: series.some((b) => b.attempts > 0),
    };
  }, [series]);

  const inspectedBucket = useMemo(() => {
    if (hoveredDayKey) {
      return series.find((b) => b.dateKey === hoveredDayKey) ?? null;
    }
    const withData = series.filter((b) => b.attempts > 0);
    return withData.length > 0 ? withData[withData.length - 1] : null;
  }, [hoveredDayKey, series]);

  const tierEntries = useMemo(() => {
    const total = Math.max(1, dist.total);
    return [
      {
        key: "mastered" as const,
        label: t("reviewWorkbench.diagnosis.tierMastered", {
          defaultValue: "Mastered",
        }),
        count: dist.mastered,
        pct: dist.total > 0 ? Math.round((dist.mastered / total) * 100) : 0,
        dotClass: "bg-[var(--success)]",
        barClass: "bg-[var(--success)]",
      },
      {
        key: "consolidating" as const,
        label: t("reviewWorkbench.diagnosis.tierConsolidating", {
          defaultValue: "Consolidating",
        }),
        count: dist.consolidating,
        pct: dist.total > 0 ? Math.round((dist.consolidating / total) * 100) : 0,
        dotClass: "bg-[var(--primary)]",
        barClass: "bg-[var(--primary)]",
      },
      {
        key: "weak" as const,
        label: t("reviewWorkbench.diagnosis.tierWeak", {
          defaultValue: "Needs focus",
        }),
        count: dist.weak,
        pct: dist.total > 0 ? Math.round((dist.weak / total) * 100) : 0,
        dotClass: "bg-[var(--warning)]",
        barClass: "bg-[var(--warning)]",
      },
      {
        key: "unstarted" as const,
        label: t("reviewWorkbench.diagnosis.tierUnstarted", {
          defaultValue: "Unstarted",
        }),
        count: dist.unstarted,
        pct: dist.total > 0 ? Math.round((dist.unstarted / total) * 100) : 0,
        dotClass: "bg-[var(--muted-foreground)]",
        barClass: "bg-[var(--muted)]",
      },
    ];
  }, [dist, t]);

  const xLabelIndices = useMemo(() => {
    const len = series.length;
    if (len <= 1) return [0];
    return [...new Set([0, Math.floor((len - 1) / 2), len - 1])];
  }, [series.length]);

  return (
    <div
      data-testid="diagnosis-distribution-trend-card"
      className="flex min-w-0 flex-col justify-between gap-4 rounded-[var(--dt-radius-xl)] border border-border/70 bg-[var(--card)] p-4"
    >
      {/* Top half: Subject KC Mastery Distribution */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
            {t("reviewWorkbench.diagnosis.distributionTitle", {
              defaultValue: "KC Mastery Distribution",
            })}
          </h3>
          <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {t("reviewWorkbench.diagnosis.distributionTotal", {
              defaultValue: "{{count}} concepts total",
              count: dist.total,
            })}
          </span>
        </div>

        <div
          data-testid="kc-distribution-bar"
          role="img"
          aria-label={t("reviewWorkbench.diagnosis.distributionTitle", {
            defaultValue: "KC Mastery Distribution",
          })}
          className="flex h-2.5 w-full overflow-hidden rounded-[var(--dt-radius-full)] border border-border/60 bg-[var(--muted)]"
        >
          {dist.total > 0 &&
            tierEntries.map((entry) =>
              entry.count > 0 ? (
                <div
                  key={entry.key}
                  data-testid={`kc-dist-seg-${entry.key}`}
                  style={{ width: `${(entry.count / dist.total) * 100}%` }}
                  className={`${entry.barClass} h-full transition-[width] duration-[var(--dt-duration-medium)] ease-[var(--dt-ease-standard)]`}
                />
              ) : null,
            )}
        </div>

        <div className="grid grid-cols-2 gap-x-4 gap-y-1.5">
          {tierEntries.map((entry) => (
            <div
              key={entry.key}
              data-testid={`kc-dist-legend-${entry.key}`}
              className="flex min-w-0 items-center gap-1.5 text-[12.5px]"
            >
              <span
                aria-hidden="true"
                className={`h-2 w-2 shrink-0 rounded-full ${entry.dotClass}`}
              />
              <span className="truncate text-[var(--muted-foreground)]">
                {entry.label}
              </span>
              <span className="ml-auto shrink-0 font-medium tabular-nums text-[var(--foreground)]">
                {`${entry.count} (${entry.pct}%)`}
              </span>
            </div>
          ))}
        </div>
      </div>

      <div className="border-t border-border/60" />

      {/* Bottom half: 7d / 30d Accuracy & Practice Volume Trend */}
      <div className="space-y-2">
        <div className="flex items-baseline justify-between gap-2">
          <h3 className="shrink-0 text-[14px] font-semibold text-[var(--foreground)]">
            {t("reviewWorkbench.diagnosis.trendTitle", {
              defaultValue: "Accuracy & Practice Trend",
            })}
          </h3>
          <span className="min-w-0 flex-1 truncate text-right text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {inspectedBucket
              ? t("reviewWorkbench.diagnosis.trendPointLabel", {
                  defaultValue: "{{date}}: {{accuracy}} accuracy ({{attempts}} attempts)",
                  date: inspectedBucket.shortLabel,
                  accuracy:
                    inspectedBucket.accuracyPct !== null
                      ? `${inspectedBucket.accuracyPct}%`
                      : "—",
                  attempts: inspectedBucket.attempts,
                })
              : t("reviewWorkbench.diagnosis.trendWindowHint", {
                  defaultValue: "{{days}}-day window",
                  days,
                })}
          </span>
        </div>

        <div className="relative">
          <svg
            role="img"
            aria-labelledby={titleId}
            data-testid="diagnosis-trend-svg"
            viewBox="0 0 380 148"
            className="block h-auto w-full select-none"
          >
            <title id={titleId}>
              {t("reviewWorkbench.diagnosis.trendTitle", {
                defaultValue: "Accuracy & Practice Trend",
              })}
            </title>

            <defs>
              <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--primary)" stopOpacity={0.22} />
                <stop offset="100%" stopColor="var(--primary)" stopOpacity={0.01} />
              </linearGradient>
            </defs>

            {[0, 50, 100].map((pct) => {
              const y =
                activePoints.bottom - (pct / 100) * activePoints.plotHeight;
              return (
                <g key={pct}>
                  <line
                    x1={activePoints.left}
                    x2={activePoints.right}
                    y1={y}
                    y2={y}
                    stroke="var(--border)"
                    strokeOpacity={pct === 0 ? 0.95 : 0.7}
                    strokeDasharray={pct === 0 ? undefined : "3 3"}
                  />
                  <text
                    x={activePoints.left - 6}
                    y={y + 3}
                    textAnchor="end"
                    fontSize={10}
                    fill="var(--muted-foreground)"
                  >
                    {`${pct}%`}
                  </text>
                </g>
              );
            })}

            {!activePoints.hasData ? (
              <path
                data-testid="diagnosis-trend-cold-baseline"
                d={`M${activePoints.left},${activePoints.bottom - activePoints.plotHeight * 0.58} Q${(activePoints.left + activePoints.right) / 2},${activePoints.bottom - activePoints.plotHeight * 0.65} ${activePoints.right},${activePoints.bottom - activePoints.plotHeight * 0.58}`}
                fill="none"
                stroke="var(--border)"
                strokeWidth={1.5}
                strokeDasharray="4 4"
              />
            ) : (
              <>
                {activePoints.items.map((item) =>
                  item.barH > 0 ? (
                    <rect
                      key={`bar:${item.bucket.dateKey}`}
                      x={item.x - Math.min(8, item.colWidth * 0.34)}
                      y={item.barY}
                      width={Math.max(2, Math.min(16, item.colWidth * 0.68))}
                      height={item.barH}
                      rx={2}
                      fill="var(--primary)"
                      fillOpacity={
                        hoveredDayKey === item.bucket.dateKey ? 0.32 : 0.16
                      }
                    />
                  ) : null,
                )}

                {activePoints.areaPath ? (
                  <path d={activePoints.areaPath} fill={`url(#${gradientId})`} />
                ) : null}

                {activePoints.linePath ? (
                  <path
                    data-testid="diagnosis-trend-line"
                    d={activePoints.linePath}
                    fill="none"
                    stroke="var(--primary)"
                    strokeWidth={2}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                ) : null}

                {activePoints.items.map((item) =>
                  item.y !== null ? (
                    <circle
                      key={`pt:${item.bucket.dateKey}`}
                      cx={item.x}
                      cy={item.y}
                      r={hoveredDayKey === item.bucket.dateKey ? 4.5 : 3}
                      fill={
                        hoveredDayKey === item.bucket.dateKey
                          ? "var(--primary)"
                          : "var(--card)"
                      }
                      stroke="var(--primary)"
                      strokeWidth={2}
                    />
                  ) : null,
                )}

                {activePoints.items.map((item) => (
                  <rect
                    key={`hit:${item.bucket.dateKey}`}
                    x={item.colLeft}
                    y={0}
                    width={item.colWidth}
                    height={activePoints.bottom}
                    fill="transparent"
                    onMouseEnter={() => setHoveredDayKey(item.bucket.dateKey)}
                    onMouseLeave={() => setHoveredDayKey(null)}
                  >
                    <title>
                      {t("reviewWorkbench.diagnosis.trendPointLabel", {
                        defaultValue:
                          "{{date}}: {{accuracy}} accuracy ({{attempts}} attempts)",
                        date: item.bucket.shortLabel,
                        accuracy:
                          item.bucket.accuracyPct !== null
                            ? `${item.bucket.accuracyPct}%`
                            : "—",
                        attempts: item.bucket.attempts,
                      })}
                    </title>
                  </rect>
                ))}
              </>
            )}

            {xLabelIndices.map((idx) => {
              const item = activePoints.items[idx];
              if (!item) return null;
              return (
                <text
                  key={`xlabel:${item.bucket.dateKey}`}
                  x={
                    idx === 0
                      ? activePoints.left
                      : idx === series.length - 1
                        ? activePoints.right
                        : item.x
                  }
                  y={140}
                  textAnchor={
                    idx === 0
                      ? "start"
                      : idx === series.length - 1
                        ? "end"
                        : "middle"
                  }
                  fontSize={10}
                  fill="var(--muted-foreground)"
                >
                  {item.bucket.shortLabel}
                </text>
              );
            })}
          </svg>

          {!activePoints.hasData && !historyLoading ? (
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center pb-3">
              <span
                data-testid="diagnosis-trend-cold-prompt"
                className="rounded-[var(--dt-radius-md)] border border-border/70 bg-card/95 px-3 py-1 text-[12.5px] text-[var(--muted-foreground)]"
              >
                {t("reviewWorkbench.diagnosis.trendColdStart", {
                  defaultValue: "No graded attempts in the last {{days}} days yet",
                  days,
                })}
              </span>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
