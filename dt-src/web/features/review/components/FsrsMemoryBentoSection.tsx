"use client";

import { useCallback, useEffect, useId, useMemo, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  fetchPracticeFsrsBentoAnalytics,
  type MaturityTierKey,
  type PracticeFsrsBentoResponse,
} from "../transport/fsrs-bento-api";
import { SixMonthConsistencyHeatmap } from "./SixMonthConsistencyHeatmap";

export interface FsrsMemoryBentoSectionProps {
  workspaceId?: string;
  subjectId?: string;
  onOpenExport?: () => void;
}

const PORTABILITY_COPY = {
  zh: {
    title: "本地自适应间隔记忆 · 数据归你所有",
    subtitle: "支持随时免费导出标准 Anki .apkg、Markdown 与矢量重做卷，不设订阅墙、零平台锁定。",
  },
  en: {
    title: "Local adaptive spaced memory · You own your deck",
    subtitle: "Export standard Anki .apkg, Markdown, and vector worksheets free anytime — no paywall, zero lock-in.",
  },
} as const;

const MATURITY_ORDER: readonly string[] = [
  "new",
  "learning",
  "young",
  "mature",
  "mastered",
];

function maturityBarColor(tier: MaturityTierKey): string {
  switch (tier) {
    case "new":
      return "#6e665d";
    case "learning":
      return "#9a5700";
    case "young":
      return "#a84b18";
    case "mature":
    case "mastered":
      return "#1e6f43";
    default:
      return "#a84b18";
  }
}

function formatHourClock(hour: number): string {
  const clamped = Math.max(0, Math.min(23, Math.trunc(hour)));
  return `${String(clamped).padStart(2, "0")}:00`;
}

function formatShortMonthDay(dateStr: string): string {
  const parts = dateStr.split("-");
  if (parts.length !== 3) return dateStr;
  return `${Number(parts[1])}/${Number(parts[2])}`;
}

export function FsrsMemoryBentoSection({
  workspaceId = "*",
  subjectId = "",
  onOpenExport,
}: FsrsMemoryBentoSectionProps) {
  const { t, i18n } = useTranslation();
  const portabilityCopy = String(i18n?.resolvedLanguage ?? i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("zh")
    ? PORTABILITY_COPY.zh
    : PORTABILITY_COPY.en;
  const forecastTitleId = useId();
  const retentionTitleId = useId();
  const hourlyTitleId = useId();

  const [data, setData] = useState<PracticeFsrsBentoResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [hoveredForecastDate, setHoveredForecastDate] = useState<string | null>(null);
  const [hoveredWeek, setHoveredWeek] = useState<string | null>(null);
  const [hoveredHour, setHoveredHour] = useState<number | null>(null);

  const loadAnalytics = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError("");
      try {
        const res = await fetchPracticeFsrsBentoAnalytics({
          allWorkspaces: workspaceId === "*" || !workspaceId,
          subjectId,
          workspaceId,
          signal,
        });
        if (!signal?.aborted) {
          setData(res);
        }
      } catch (err) {
        if (signal?.aborted) return;
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [subjectId, workspaceId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadAnalytics(controller.signal);
    return () => controller.abort();
  }, [loadAnalytics]);

  const maturityTierLabel = (tier: MaturityTierKey): string => {
    switch (tier) {
      case "new":
        return t("reviewBento.maturity.tierNew", {
          defaultValue: "Unreviewed",
        });
      case "learning":
        return t("reviewBento.maturity.tierLearning", {
          defaultValue: "Initial (<3d)",
        });
      case "young":
        return t("reviewBento.maturity.tierYoung", {
          defaultValue: "Building (3-20d)",
        });
      case "mature":
        return t("reviewBento.maturity.tierMature", {
          defaultValue: "Steady (21-89d)",
        });
      case "mastered":
        return t("reviewBento.maturity.tierMastered", {
          defaultValue: "Long-term (90d+)",
        });
      default:
        return tier;
    }
  };

  const isEmptyState = useMemo(() => {
    if (!data) return false;
    const hasHeatmapReviews = data.heatmap_180d.some((d) => d.review_count > 0);
    const hasRhythmReviews = data.weekly_rhythm_7d.some((d) => d.review_count > 0);
    const hasRetentionSamples = data.retention_12w.some((w) => w.samples > 0);
    return (
      data.total_active_cards === 0 &&
      data.active_days_180d === 0 &&
      !hasHeatmapReviews &&
      !hasRhythmReviews &&
      !hasRetentionSamples
    );
  }, [data]);

  const forecastModel = useMemo(() => {
    const points = data?.forecast_30d ?? [];
    const maxTotal = Math.max(1, ...points.map((p) => p.total_count));
    const left = 32;
    const right = 348;
    const top = 14;
    const bottom = 114;
    const plotHeight = bottom - top;
    const colWidth = (right - left) / Math.max(1, points.length);
    const barWidth = Math.max(4, Math.min(9, colWidth * 0.68));

    const bars = points.map((pt, idx) => {
      const cx = left + (idx + 0.5) * colWidth;
      const x = cx - barWidth / 2;
      const matureH =
        pt.mature_count > 0
          ? Math.max(2, (pt.mature_count / maxTotal) * plotHeight)
          : 0;
      const consolidatingH =
        pt.consolidating_count > 0
          ? Math.max(2, (pt.consolidating_count / maxTotal) * plotHeight)
          : 0;
      const matureY = bottom - matureH;
      const consolidatingY = matureY - consolidatingH;
      return {
        ...pt,
        x,
        barWidth,
        matureH,
        matureY,
        consolidatingH,
        consolidatingY,
      };
    });

    const active = hoveredForecastDate
      ? points.find((p) => p.date === hoveredForecastDate) ?? null
      : null;

    return { left, right, top, bottom, maxTotal, bars, active };
  }, [data?.forecast_30d, hoveredForecastDate]);

  const orderedBuckets = useMemo(() => {
    const raw = data?.maturity_buckets ?? [];
    const map = new Map(raw.map((item) => [item.tier, item]));
    return MATURITY_ORDER.map(
      (tier) =>
        map.get(tier) ?? {
          tier,
          count: 0,
          share_pct: 0,
        },
    );
  }, [data?.maturity_buckets]);

  const retentionModel = useMemo(() => {
    const points = data?.retention_12w ?? [];
    const targetPct = Math.max(80, Math.min(90, data?.target_retention_pct ?? 85));
    const left = 38;
    const right = 348;
    const top = 16;
    const bottom = 114;
    const plotHeight = bottom - top;
    const stepX =
      points.length > 1 ? (right - left) / (points.length - 1) : 0;

    const coords = points.map((pt, idx) => {
      const x = points.length === 1 ? (left + right) / 2 : left + idx * stepX;
      const y =
        typeof pt.retention_pct === "number" && Number.isFinite(pt.retention_pct)
          ? bottom - (Math.max(0, Math.min(100, pt.retention_pct)) / 100) * plotHeight
          : null;
      return { ...pt, x, y };
    });

    const segments: string[] = [];
    let currentRun: Array<{ x: number; y: number }> = [];
    for (const item of coords) {
      if (item.y !== null) {
        currentRun.push({ x: item.x, y: item.y });
      } else if (currentRun.length >= 2) {
        segments.push(
          currentRun
            .map((p, idx) => `${idx === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
            .join(" "),
        );
        currentRun = [];
      } else {
        currentRun = [];
      }
    }
    if (currentRun.length >= 2) {
      segments.push(
        currentRun
          .map((p, idx) => `${idx === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
          .join(" "),
      );
    }

    const targetY = bottom - (targetPct / 100) * plotHeight;
    const active = hoveredWeek
      ? coords.find((c) => c.week_start === hoveredWeek) ?? null
      : null;

    return {
      left,
      right,
      top,
      bottom,
      plotHeight,
      targetPct,
      targetY,
      coords,
      segments,
      active,
    };
  }, [data?.retention_12w, data?.target_retention_pct, hoveredWeek]);

  const hourlyModel = useMemo(() => {
    const items = data?.hourly_accuracy_24h ?? [];
    const byHour = new Map(items.map((h) => [h.hour, h]));
    const full24 = Array.from({ length: 24 }, (_, hour) => {
      const found = byHour.get(hour);
      return (
        found ?? {
          hour,
          samples: 0,
          hits: 0,
          accuracy_pct: null,
        }
      );
    });
    const left = 38;
    const right = 348;
    const top = 16;
    const bottom = 114;
    const plotHeight = bottom - top;
    const colWidth = (right - left) / 24;
    const barWidth = Math.max(5, Math.min(10, colWidth * 0.7));

    const bars = full24.map((pt, idx) => {
      const x = left + (idx + 0.5) * colWidth - barWidth / 2;
      const pct =
        typeof pt.accuracy_pct === "number" && Number.isFinite(pt.accuracy_pct)
          ? Math.max(0, Math.min(100, pt.accuracy_pct))
          : null;
      const h = pct !== null ? Math.max(3, (pct / 100) * plotHeight) : 0;
      const y = bottom - h;
      const isPeak = data?.peak_hour !== null && data?.peak_hour === pt.hour;
      return {
        ...pt,
        x,
        y,
        h,
        barWidth,
        isPeak,
      };
    });

    const active =
      hoveredHour !== null
        ? full24.find((pt) => pt.hour === hoveredHour) ?? null
        : null;

    return { left, right, top, bottom, plotHeight, bars, active };
  }, [data?.hourly_accuracy_24h, data?.peak_hour, hoveredHour]);

  if (loading && !data) {
    return (
      <div
        data-testid="memory-bento-loading"
        aria-hidden="true"
        className="space-y-4"
      >
        <div className="h-[190px] animate-pulse rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 motion-reduce:animate-none" />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {[0, 1, 2, 3].map((idx) => (
            <div
              key={idx}
              className="h-[220px] animate-pulse rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 motion-reduce:animate-none"
            />
          ))}
        </div>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div
        data-testid="memory-bento-error"
        className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-4 py-3 text-[13px]"
      >
        <span className="text-[var(--muted-foreground)]">{error}</span>
        <button
          type="button"
          onClick={() => void loadAnalytics()}
          className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
        >
          <RefreshCw size={13} aria-hidden="true" />
          <span>{t("reviewBento.retry", { defaultValue: "Retry" })}</span>
        </button>
      </div>
    );
  }

  if (!data) return null;

  const portabilityStrip = onOpenExport ? (
    <div
      data-testid="memory-bento-apkg-strip"
      className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-4 py-3 text-[12.5px]"
    >
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-[var(--foreground)]">{portabilityCopy.title}</p>
        <p className="mt-0.5 text-[12px] text-[var(--muted-foreground)]">
          {portabilityCopy.subtitle}
        </p>
      </div>
      <button
        type="button"
        data-testid="memory-bento-apkg-export-btn"
        onClick={onOpenExport}
        className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-primary/35 bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
      >
        <Download size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
        <span>{t("export_btn_apkg")}</span>
      </button>
    </div>
  ) : null;

  if (isEmptyState) {
    return (
      <div className="space-y-3">
        <div
          data-testid="memory-bento-empty"
          className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-4 py-3 text-[13px] text-[var(--muted-foreground)]"
        >
          {t("reviewBento.emptyState", {
            defaultValue:
              "Complete your first graded review card to unlock memory stability trends and your 6-month recall heatmap.",
          })}
        </div>
        {portabilityStrip}
      </div>
    );
  }

  return (
    <div data-testid="memory-bento-section" className="space-y-4">
      <SixMonthConsistencyHeatmap
        heatmap180d={data.heatmap_180d}
        weeklyRhythm7d={data.weekly_rhythm_7d}
        activeDays180d={data.active_days_180d}
        currentStreakDays={data.current_streak_days}
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Card 1: 30-day review load stacked bars */}
        <section
          data-testid="bento-forecast-30d"
          className="flex min-w-0 flex-col justify-between rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                {t("reviewBento.forecast.title", {
                  defaultValue: "30-Day Review Load",
                })}
              </h3>
              <p className="mt-0.5 text-[12px] text-[var(--muted-foreground)]">
                {forecastModel.active
                  ? t("reviewBento.forecast.hoverReadout", {
                      defaultValue: "{{date}}: {{mature}} steady · {{consolidating}} consolidating",
                      date: formatShortMonthDay(forecastModel.active.date),
                      mature: forecastModel.active.mature_count,
                      consolidating: forecastModel.active.consolidating_count,
                    })
                  : t("reviewBento.forecast.subtitle", {
                      defaultValue: "Upcoming due cards split by consolidation stage",
                    })}
              </p>
            </div>

            <div className="flex items-center gap-3 text-[12px] text-[var(--muted-foreground)]">
              <span className="inline-flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="inline-block h-2.5 w-2.5 rounded-[2px]"
                  style={{ backgroundColor: "#1e6f43" }}
                />
                {t("reviewBento.forecast.matureLegend", {
                  defaultValue: "Steady (21d+)",
                })}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="inline-block h-2.5 w-2.5 rounded-[2px]"
                  style={{ backgroundColor: "#a84b18" }}
                />
                {t("reviewBento.forecast.consolidatingLegend", {
                  defaultValue: "Consolidating (<21d)",
                })}
              </span>
            </div>
          </div>

          <svg
            role="img"
            aria-labelledby={forecastTitleId}
            data-testid="bento-forecast-svg"
            viewBox="0 0 360 136"
            className="mt-3 block h-auto w-full select-none"
          >
            <title id={forecastTitleId}>
              {t("reviewBento.forecast.title", {
                defaultValue: "30-Day Review Load",
              })}
            </title>

            <line
              x1={forecastModel.left}
              x2={forecastModel.right}
              y1={forecastModel.bottom}
              y2={forecastModel.bottom}
              stroke="var(--border)"
            />
            <line
              x1={forecastModel.left}
              x2={forecastModel.right}
              y1={forecastModel.top}
              y2={forecastModel.top}
              stroke="var(--border)"
              strokeDasharray="3 3"
              strokeOpacity={0.7}
            />
            <text
              x={forecastModel.left - 4}
              y={forecastModel.top + 4}
              textAnchor="end"
              fontSize={12}
              fill="#6e665d"
            >
              {forecastModel.maxTotal}
            </text>
            <text
              x={forecastModel.left - 4}
              y={forecastModel.bottom + 3}
              textAnchor="end"
              fontSize={12}
              fill="#6e665d"
            >
              0
            </text>

            {forecastModel.bars.map((bar) => (
              <g
                key={bar.date}
                onMouseEnter={() => setHoveredForecastDate(bar.date)}
                onMouseLeave={() => setHoveredForecastDate(null)}
              >
                <title>
                  {t("reviewBento.forecast.hoverReadout", {
                    defaultValue: "{{date}}: {{mature}} steady · {{consolidating}} consolidating",
                    date: bar.date,
                    mature: bar.mature_count,
                    consolidating: bar.consolidating_count,
                  })}
                </title>
                {bar.matureH > 0 ? (
                  <rect
                    data-testid={`forecast-mature-${bar.date}`}
                    x={bar.x}
                    y={bar.matureY}
                    width={bar.barWidth}
                    height={bar.matureH}
                    rx={1.5}
                    fill="#1e6f43"
                  />
                ) : null}
                {bar.consolidatingH > 0 ? (
                  <rect
                    data-testid={`forecast-consolidating-${bar.date}`}
                    x={bar.x}
                    y={bar.consolidatingY}
                    width={bar.barWidth}
                    height={bar.consolidatingH}
                    rx={1.5}
                    fill="#a84b18"
                  />
                ) : null}
              </g>
            ))}

            {forecastModel.bars.length > 0 ? (
              <>
                <text
                  x={forecastModel.left}
                  y={131}
                  textAnchor="start"
                  fontSize={12}
                  fill="#6e665d"
                >
                  {formatShortMonthDay(forecastModel.bars[0].date)}
                </text>
                <text
                  x={(forecastModel.left + forecastModel.right) / 2}
                  y={131}
                  textAnchor="middle"
                  fontSize={12}
                  fill="#6e665d"
                >
                  {formatShortMonthDay(
                    forecastModel.bars[Math.floor(forecastModel.bars.length / 2)].date,
                  )}
                </text>
                <text
                  x={forecastModel.right}
                  y={131}
                  textAnchor="end"
                  fontSize={12}
                  fill="#6e665d"
                >
                  {formatShortMonthDay(
                    forecastModel.bars[forecastModel.bars.length - 1].date,
                  )}
                </text>
              </>
            ) : null}
          </svg>
        </section>

        {/* Card 2: 5-tier stability horizontal bars */}
        <section
          data-testid="bento-maturity-buckets"
          className="flex min-w-0 flex-col justify-between rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                {t("reviewBento.maturity.title", {
                  defaultValue: "Memory Stability Tiers",
                })}
              </h3>
              <p className="mt-0.5 text-[12px] text-[var(--muted-foreground)]">
                {t("reviewBento.maturity.subtitle", {
                  defaultValue: "Distribution across retention intervals",
                })}
              </p>
            </div>
            <span className="text-[12.5px] font-medium tabular-nums text-[var(--foreground)]">
              {t("reviewBento.maturity.totalCards", {
                defaultValue: "{{count}} active cards",
                count: data.total_active_cards,
              })}
            </span>
          </div>

          <div className="mt-3 space-y-2.5">
            {orderedBuckets.map((bucket) => {
              const pct = Math.max(0, Math.min(100, bucket.share_pct));
              const fill = maturityBarColor(bucket.tier);
              return (
                <div
                  key={bucket.tier}
                  data-testid={`maturity-tier-${bucket.tier}`}
                  className="space-y-1"
                >
                  <div className="flex items-center justify-between gap-2 text-[12.5px]">
                    <span className="truncate text-[var(--foreground)]">
                      {maturityTierLabel(bucket.tier)}
                    </span>
                    <span className="shrink-0 tabular-nums text-[var(--muted-foreground)]">
                      {`${bucket.count} (${Math.round(pct)}%)`}
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-[var(--dt-radius-full)] bg-[var(--muted)]">
                    {pct > 0 ? (
                      <div
                        className="h-full rounded-[var(--dt-radius-full)] transition-[width] duration-[var(--dt-duration-medium)]"
                        style={{
                          width: `${Math.max(3, pct)}%`,
                          backgroundColor: fill,
                        }}
                      />
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Card 3: 12-week real recall chart with dashed target line */}
        <section
          data-testid="bento-retention-12w"
          className="flex min-w-0 flex-col justify-between rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                {t("reviewBento.retention.title", {
                  defaultValue: "12-Week Real Recall",
                })}
              </h3>
              <p className="mt-0.5 text-[12px] text-[var(--muted-foreground)]">
                {retentionModel.active
                  ? t("reviewBento.retention.hoverReadout", {
                      defaultValue: "Week of {{week}}: {{pct}} ({{hits}}/{{samples}})",
                      week: retentionModel.active.week_start,
                      pct:
                        retentionModel.active.retention_pct !== null
                          ? `${Math.round(retentionModel.active.retention_pct)}%`
                          : "—",
                      hits: retentionModel.active.hits,
                      samples: retentionModel.active.samples,
                    })
                  : t("reviewBento.retention.subtitle", {
                      defaultValue: "Unrevealed recall rate vs. target threshold",
                    })}
              </p>
            </div>

            <span
              data-testid="retention-target-badge"
              className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[12px] font-medium tabular-nums text-[#9a5700]"
            >
              {t("reviewBento.retention.targetLabel", {
                defaultValue: "Target {{pct}}%",
                pct: Math.round(retentionModel.targetPct),
              })}
            </span>
          </div>

          <svg
            role="img"
            aria-labelledby={retentionTitleId}
            data-testid="bento-retention-svg"
            viewBox="0 0 360 136"
            className="mt-3 block h-auto w-full select-none"
          >
            <title id={retentionTitleId}>
              {t("reviewBento.retention.title", {
                defaultValue: "12-Week Real Recall",
              })}
            </title>

            {[0, 50, 100].map((pct) => {
              const y =
                retentionModel.bottom - (pct / 100) * retentionModel.plotHeight;
              return (
                <g key={pct}>
                  <line
                    x1={retentionModel.left}
                    x2={retentionModel.right}
                    y1={y}
                    y2={y}
                    stroke="var(--border)"
                    strokeDasharray={pct === 0 ? undefined : "3 3"}
                    strokeOpacity={pct === 0 ? 1 : 0.7}
                  />
                  <text
                    x={retentionModel.left - 5}
                    y={y + 4}
                    textAnchor="end"
                    fontSize={12}
                    fill="#6e665d"
                  >
                    {`${pct}%`}
                  </text>
                </g>
              );
            })}

            <line
              data-testid="retention-target-line"
              x1={retentionModel.left}
              x2={retentionModel.right}
              y1={retentionModel.targetY}
              y2={retentionModel.targetY}
              stroke="#9a5700"
              strokeWidth={1.5}
              strokeDasharray="5 4"
            />

            {retentionModel.segments.map((d, idx) => (
              <path
                key={`seg-${idx}`}
                data-testid="retention-line-segment"
                d={d}
                fill="none"
                stroke="#a84b18"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            ))}

            {retentionModel.coords.map((pt) =>
              pt.y !== null ? (
                <circle
                  key={pt.week_start}
                  data-testid={`retention-point-${pt.week_start}`}
                  data-retention={pt.retention_pct ?? ""}
                  cx={pt.x}
                  cy={pt.y}
                  r={hoveredWeek === pt.week_start ? 4.5 : 3.2}
                  fill={hoveredWeek === pt.week_start ? "#a84b18" : "var(--card)"}
                  stroke="#a84b18"
                  strokeWidth={2}
                  onMouseEnter={() => setHoveredWeek(pt.week_start)}
                  onMouseLeave={() => setHoveredWeek(null)}
                >
                  <title>
                    {t("reviewBento.retention.hoverReadout", {
                      defaultValue: "Week of {{week}}: {{pct}} ({{hits}}/{{samples}})",
                      week: pt.week_start,
                      pct: `${Math.round(pt.retention_pct ?? 0)}%`,
                      hits: pt.hits,
                      samples: pt.samples,
                    })}
                  </title>
                </circle>
              ) : null,
            )}

            {retentionModel.coords.length > 0 ? (
              <>
                <text
                  x={retentionModel.left}
                  y={131}
                  textAnchor="start"
                  fontSize={12}
                  fill="#6e665d"
                >
                  {formatShortMonthDay(retentionModel.coords[0].week_start)}
                </text>
                <text
                  x={retentionModel.right}
                  y={131}
                  textAnchor="end"
                  fontSize={12}
                  fill="#6e665d"
                >
                  {formatShortMonthDay(
                    retentionModel.coords[retentionModel.coords.length - 1].week_start,
                  )}
                </text>
              </>
            ) : null}
          </svg>
        </section>

        {/* Card 4: 24-hour accuracy bars highlighting peak_hour */}
        <section
          data-testid="bento-hourly-accuracy"
          className="flex min-w-0 flex-col justify-between rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                {t("reviewBento.hourly.title", {
                  defaultValue: "24-Hour Recall Accuracy",
                })}
              </h3>
              <p className="mt-0.5 text-[12px] text-[var(--muted-foreground)]">
                {hourlyModel.active
                  ? t("reviewBento.hourly.hoverReadout", {
                      defaultValue: "{{hour}}: {{pct}} ({{hits}}/{{samples}})",
                      hour: formatHourClock(hourlyModel.active.hour),
                      pct:
                        hourlyModel.active.accuracy_pct !== null
                          ? `${Math.round(hourlyModel.active.accuracy_pct)}%`
                          : "—",
                      hits: hourlyModel.active.hits,
                      samples: hourlyModel.active.samples,
                    })
                  : t("reviewBento.hourly.subtitle", {
                      defaultValue: "Accuracy across hours of the day",
                    })}
              </p>
            </div>

            {data.peak_hour !== null ? (
              <span
                data-testid="hourly-peak-badge"
                className="inline-flex items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[12px] font-medium tabular-nums text-[#1e6f43]"
              >
                {t("reviewBento.hourly.peakBadge", {
                  defaultValue: "Best hour {{hour}}",
                  hour: formatHourClock(data.peak_hour),
                })}
              </span>
            ) : null}
          </div>

          <svg
            role="img"
            aria-labelledby={hourlyTitleId}
            data-testid="bento-hourly-svg"
            viewBox="0 0 360 136"
            className="mt-3 block h-auto w-full select-none"
          >
            <title id={hourlyTitleId}>
              {t("reviewBento.hourly.title", {
                defaultValue: "24-Hour Recall Accuracy",
              })}
            </title>

            {[0, 50, 100].map((pct) => {
              const y =
                hourlyModel.bottom - (pct / 100) * hourlyModel.plotHeight;
              return (
                <g key={pct}>
                  <line
                    x1={hourlyModel.left}
                    x2={hourlyModel.right}
                    y1={y}
                    y2={y}
                    stroke="var(--border)"
                    strokeDasharray={pct === 0 ? undefined : "3 3"}
                    strokeOpacity={pct === 0 ? 1 : 0.7}
                  />
                  <text
                    x={hourlyModel.left - 5}
                    y={y + 4}
                    textAnchor="end"
                    fontSize={12}
                    fill="#6e665d"
                  >
                    {`${pct}%`}
                  </text>
                </g>
              );
            })}

            {hourlyModel.bars.map((bar) => (
              <g
                key={bar.hour}
                onMouseEnter={() => setHoveredHour(bar.hour)}
                onMouseLeave={() => setHoveredHour(null)}
              >
                <title>
                  {t("reviewBento.hourly.hoverReadout", {
                    defaultValue: "{{hour}}: {{pct}} ({{hits}}/{{samples}})",
                    hour: formatHourClock(bar.hour),
                    pct:
                      bar.accuracy_pct !== null
                        ? `${Math.round(bar.accuracy_pct)}%`
                        : "—",
                    hits: bar.hits,
                    samples: bar.samples,
                  })}
                </title>
                {bar.h > 0 ? (
                  <rect
                    data-testid={`hourly-bar-${bar.hour}`}
                    data-peak={bar.isPeak ? "true" : "false"}
                    x={bar.x}
                    y={bar.y}
                    width={bar.barWidth}
                    height={bar.h}
                    rx={1.5}
                    fill={bar.isPeak ? "#1e6f43" : "#a84b18"}
                  />
                ) : (
                  <rect
                    data-testid={`hourly-bar-${bar.hour}`}
                    data-peak="false"
                    x={bar.x}
                    y={hourlyModel.bottom - 2}
                    width={bar.barWidth}
                    height={2}
                    rx={1}
                    fill="var(--muted)"
                  />
                )}
              </g>
            ))}

            {[0, 6, 12, 18, 23].map((hour) => {
              const bar = hourlyModel.bars[hour];
              if (!bar) return null;
              return (
                <text
                  key={`htick-${hour}`}
                  x={bar.x + bar.barWidth / 2}
                  y={131}
                  textAnchor={hour === 0 ? "start" : hour === 23 ? "end" : "middle"}
                  fontSize={12}
                  fill="#6e665d"
                >
                  {`${String(hour).padStart(2, "0")}:00`}
                </text>
              );
            })}
          </svg>
        </section>
      </div>
      {portabilityStrip}
    </div>
  );
}
