"use client";

import { Stamp } from "lucide-react";
import { useTranslation } from "react-i18next";

export interface ReceiptKeyMetric {
  id: string;
  label: string;
  value: string;
  unit?: string;
}

export interface ReceiptDistributionBar {
  id: string;
  label: string;
  value: number;
  tone?: "terracotta" | "ochre" | "sage";
}

export interface LetterpressStudyReceiptCardProps {
  dateLabel?: string;
  receiptNumber?: string;
  /** Capped strictly at 3 key numbers to preserve calm editorial clarity. */
  metrics?: ReceiptKeyMetric[];
  /** Single core distribution series rendered as low-saturation thin bars. */
  distributionTitle?: string;
  distribution?: ReceiptDistributionBar[];
  /** Knowledge points lit today, stamped with a letterpress ink chop. */
  litKnowledgePoints?: string[];
  closingNote?: string;
  className?: string;
}

const BAR_TONE_CSS: Record<NonNullable<ReceiptDistributionBar["tone"]>, string> = {
  terracotta: "var(--primary)",
  ochre: "var(--dt-bridge-ochre)",
  sage: "var(--success)",
};

const TONE_CYCLE: Array<NonNullable<ReceiptDistributionBar["tone"]>> = [
  "terracotta",
  "ochre",
  "sage",
];

function formatLocalIsoDate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function safeBarValue(value: number): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.max(0, value) : 0;
}

/**
 * Warm editorial "Lucern Letterpress Study Receipt" recap card (Lucern v1.4.0 Boost #7C).
 *
 * Aesthetic contract:
 * - Warm parchment paper receipt with subtle perforated edge & letterpress ink chop.
 * - Strictly AT MOST 1 core thin-bar distribution chart + 3 key metrics + today's
 *   lit knowledge-point stamp.
 * - Strictly ZERO black-background neon glow borders or multi-chart BI monitoring walls.
 */
export function LetterpressStudyReceiptCard({
  dateLabel,
  receiptNumber = "NO. 0140",
  metrics,
  distributionTitle,
  distribution,
  litKnowledgePoints,
  closingNote,
  className = "",
}: LetterpressStudyReceiptCardProps) {
  const { t, i18n } = useTranslation();
  const isEn = (i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase().startsWith("en");

  const resolvedDate = dateLabel || formatLocalIsoDate();

  const defaultMetrics: ReceiptKeyMetric[] = [
    {
      id: "reviewed",
      label: t("boost7c.receipt.metricReviewed", {
        defaultValue: isEn ? "Reviewed" : "今日复习",
      }),
      value: "15",
      unit: t("boost7c.receipt.unitCards", {
        defaultValue: isEn ? "cards" : "张",
      }),
    },
    {
      id: "focus",
      label: t("boost7c.receipt.metricFocus", {
        defaultValue: isEn ? "Focus flow" : "心流时长",
      }),
      value: "18",
      unit: t("boost7c.receipt.unitMin", {
        defaultValue: isEn ? "min" : "分钟",
      }),
    },
    {
      id: "retention",
      label: t("boost7c.receipt.metricRetention", {
        defaultValue: isEn ? "Recall rate" : "稳固率",
      }),
      value: "91%",
    },
  ];

  const defaultDistribution: ReceiptDistributionBar[] = [
    {
      id: "steady",
      label: t("boost7c.receipt.barSteady", {
        defaultValue: isEn ? "Solid" : "稳固",
      }),
      value: 10,
      tone: "sage",
    },
    {
      id: "growing",
      label: t("boost7c.receipt.barGrowing", {
        defaultValue: isEn ? "Consolidating" : "巩固中",
      }),
      value: 4,
      tone: "ochre",
    },
    {
      id: "revisit",
      label: t("boost7c.receipt.barRevisit", {
        defaultValue: isEn ? "Revisit" : "待回看",
      }),
      value: 1,
      tone: "terracotta",
    },
  ];

  // Hard editorial budget: strictly <= 3 key metrics, 1 compact distribution group
  const visibleMetrics = (metrics && metrics.length > 0 ? metrics : defaultMetrics).slice(0, 3);
  const metricsGridColsClass =
    visibleMetrics.length === 1
      ? "grid-cols-1"
      : visibleMetrics.length === 2
        ? "grid-cols-2"
        : "grid-cols-3";
  const visibleBars = (distribution && distribution.length > 0 ? distribution : defaultDistribution).slice(0, 6);
  const maxBarValue = Math.max(1, ...visibleBars.map((b) => safeBarValue(b.value)));
  const totalBarValue = visibleBars.reduce((acc, b) => acc + safeBarValue(b.value), 0);

  const cleanedKnowledgePoints = (litKnowledgePoints ?? [])
    .map((kp) => kp.trim())
    .filter(Boolean);
  const stamps =
    cleanedKnowledgePoints.length > 0
      ? cleanedKnowledgePoints.slice(0, 3)
      : [
          t("boost7c.receipt.defaultStampKp", {
            defaultValue: isEn ? "Mean Value Theorem" : "拉格朗日中值定理",
          }),
        ];

  const brandHeading = t("boost7c.receipt.heading", {
    defaultValue: isEn ? "LUCERN STUDY RECEIPT" : "澄灯 · 学习手账小票",
  });
  const distHeading =
    distributionTitle ||
    t("boost7c.receipt.distributionTitle", {
      defaultValue: isEn ? "Today's recall rhythm" : "今日记忆分布",
    });
  const stampSectionTitle = t("boost7c.receipt.stampTitle", {
    defaultValue: isEn ? "Lit today" : "今日点亮印章",
  });
  const footerCopy =
    closingNote ||
    t("boost7c.receipt.defaultClosing", {
      defaultValue: isEn
        ? "Every steady session leaves ink on the page."
        : "每一次安静落笔，都在替未来的自己留一盏灯。",
    });

  return (
    <article
      data-testid="letterpress-study-receipt-card"
      data-surface-aesthetic="warm-letterpress"
      data-chart-count="1"
      aria-label={brandHeading}
      className={`relative mx-auto w-full max-w-md overflow-hidden rounded-xl border border-border bg-background text-foreground ${className}`}
    >
      {/* Subtle warm parchment letterpress header band */}
      <div className="border-b border-dashed border-border bg-secondary/70 px-5 py-4">
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="font-serif text-base font-semibold tracking-wide text-foreground">
            {brandHeading}
          </h2>
          <span className="font-mono text-xs tabular-nums text-muted-foreground">
            {receiptNumber}
          </span>
        </div>
        <p className="mt-1 font-mono text-xs tabular-nums text-muted-foreground">
          {resolvedDate}
        </p>
      </div>

      <div className="space-y-4 px-5 py-4">
        {/* 1. Up to 3 key metrics */}
        <dl
          data-testid="letterpress-key-metrics"
          className={`grid ${metricsGridColsClass} gap-2 border-b border-dashed border-border pb-4`}
        >
          {visibleMetrics.map((item) => (
            <div
              key={item.id}
              data-testid={`letterpress-metric-${item.id}`}
              className="rounded-lg bg-card px-2.5 py-2 text-center border border-border"
            >
              <dt className="truncate text-xs text-muted-foreground">{item.label}</dt>
              <dd className="mt-1 flex items-baseline justify-center gap-0.5 font-serif text-lg font-semibold tabular-nums text-foreground">
                <span>{item.value}</span>
                {item.unit ? (
                  <span className="font-sans text-xs font-normal text-muted-foreground">
                    {item.unit}
                  </span>
                ) : null}
              </dd>
            </div>
          ))}
        </dl>

        {/* 2. Strictly 1 low-saturation terracotta / ochre / sage thin bar distribution */}
        <div
          data-testid="letterpress-distribution-chart"
          className="space-y-2 border-b border-dashed border-border pb-4"
        >
          <div className="flex items-baseline justify-between gap-2">
            <h3 className="text-xs font-medium text-foreground">{distHeading}</h3>
            <span className="font-mono text-xs tabular-nums text-muted-foreground">
              {totalBarValue}
            </span>
          </div>
          <ul className="space-y-2" role="list">
            {visibleBars.map((bar, idx) => {
              const safeVal = safeBarValue(bar.value);
              const widthPct = safeVal > 0 ? Math.max(6, Math.round((safeVal / maxBarValue) * 100)) : 0;
              const sharePct = totalBarValue > 0 ? Math.round((safeVal / totalBarValue) * 100) : 0;
              const tone = bar.tone ?? TONE_CYCLE[idx % TONE_CYCLE.length];
              return (
                <li key={bar.id} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-muted-foreground">{bar.label}</span>
                    <span className="font-mono tabular-nums text-foreground">
                      {`${safeVal} (${sharePct}%)`}
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-secondary">
                    <div
                      data-testid={`letterpress-bar-${bar.id}`}
                      data-bar-tone={tone}
                      className="h-full rounded-full transition-[width] duration-medium motion-reduce:transition-none"
                      style={{
                        width: `${widthPct}%`,
                        backgroundColor: BAR_TONE_CSS[tone],
                      }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        </div>

        {/* 3. Today's lit knowledge-point letterpress ink chop */}
        <div
          data-testid="letterpress-kp-stamp"
          className="flex flex-wrap items-center justify-between gap-3"
        >
          <div className="min-w-0 flex-1 space-y-1">
            <span className="block text-xs text-muted-foreground">{stampSectionTitle}</span>
            <div className="flex flex-wrap gap-1.5">
              {stamps.map((kp, idx) => (
                <span
                  key={`${kp}-${idx}`}
                  className="inline-flex items-center rounded-md border border-border bg-card px-2 py-0.5 font-serif text-xs font-medium text-foreground"
                >
                  {kp}
                </span>
              ))}
            </div>
          </div>

          <div
            aria-label={t("boost7c.receipt.stampSealAria", {
              defaultValue: isEn ? "Letterpress completion stamp" : "活字点亮印章",
            })}
            className="inline-flex shrink-0 flex-col items-center justify-center rounded-lg border-2 border-double border-primary bg-accent px-2.5 py-1.5 text-accent-foreground"
          >
            <Stamp size={14} aria-hidden="true" className="text-primary" />
            <span className="mt-0.5 font-serif text-xs font-semibold tracking-wider text-primary">
              {t("boost7c.receipt.stampSealText", {
                defaultValue: isEn ? "LIT" : "已点亮",
              })}
            </span>
          </div>
        </div>
      </div>

      {/* Perforated receipt footer */}
      <footer className="border-t border-dashed border-border bg-secondary/50 px-5 py-3 text-center">
        <p className="font-serif text-xs italic text-muted-foreground">{footerCopy}</p>
      </footer>
    </article>
  );
}

export default LetterpressStudyReceiptCard;
