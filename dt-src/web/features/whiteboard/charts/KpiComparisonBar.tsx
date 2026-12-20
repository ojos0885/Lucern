"use client";

import { useMemo, useRef, useState } from "react";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SvgMathTspans, WbChartHeader } from "./WbChartHeader";
import type { KpiComparisonBarSpec } from "../transport/whiteboard-api";
import {
  exportSvgElementAsPng2x,
  exportSvgElementAsSvg,
  formatSvgMathLabel,
  SVG_MATH_TEXT_STYLE,
  toneStyleTokens,
  truncateMathSafeLabel,
} from "../lib/exportSvgAsset";

export interface KpiComparisonBarProps {
  spec: KpiComparisonBarSpec;
  titleOverride?: string;
  subtitleOverride?: string;
  onPinHighlight?: () => void;
  anchorId?: string;
  isPulsed?: boolean;
}

const SERIES_TONES = ["focal", "info", "ok", "risk"] as const;

export function KpiComparisonBar({
  spec,
  titleOverride,
  subtitleOverride,
  onPinHighlight,
  anchorId,
  isPulsed = false,
}: KpiComparisonBarProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [exporting, setExporting] = useState(false);

  const title = titleOverride || spec.title_zh;
  const subtitle = subtitleOverride || spec.subtitle_zh;

  const seriesMode = Boolean(spec.series?.length && spec.labels?.length);

  const layout = useMemo(() => {
    const viewW = 640;
    const viewH = 290;
    const padL = 54;
    const padR = 24;
    const padT = seriesMode ? 44 : 28;
    const padB = 56;
    const plotW = viewW - padL - padR;
    const plotH = viewH - padT - padB;

    if (seriesMode && spec.series && spec.labels) {
      const allVals = spec.series.flatMap((s) => s.values);
      const maxVal = Math.max(1, ...allVals.map((v) => (Number.isFinite(v) ? Math.abs(v) : 0)));
      return { viewW, viewH, padL, padT, plotW, plotH, maxVal };
    }

    const vals = (spec.bars ?? []).map((b) => (Number.isFinite(b.value) ? Math.abs(b.value) : 0));
    const maxVal = Math.max(1, ...vals);
    return { viewW, viewH, padL, padT, plotW, plotH, maxVal };
  }, [seriesMode, spec.bars, spec.labels, spec.series]);

  const handleExportSvg = () => {
    exportSvgElementAsSvg(svgRef.current, title);
  };

  const handleExportPng = async () => {
    if (exporting) return;
    setExporting(true);
    try {
      await exportSvgElementAsPng2x(svgRef.current, title);
    } finally {
      setExporting(false);
    }
  };

  const calloutTone = toneStyleTokens(spec.callout?.tone ?? "focal");

  return (
    <section
      id={anchorId}
      data-testid="wb-chart-kpi_comparison_bar"
      data-anchor-pulse={isPulsed ? "true" : undefined}
      className="wb-anchor-target rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5"
    >
      <WbChartHeader
        title={title}
        subtitle={subtitle || undefined}
        onExportSvg={handleExportSvg}
        onExportPng={() => void handleExportPng()}
        exporting={exporting}
        onPinHighlight={onPinHighlight}
      />

      <div className="overflow-x-auto rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-2">
        <svg
          ref={svgRef}
          viewBox={`0 0 ${layout.viewW} ${layout.viewH}`}
          className="h-auto w-full max-w-full"
          role="img"
          aria-label={formatSvgMathLabel(title)}
        >
          {/* Y-axis ticks */}
          {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
            const y = layout.padT + layout.plotH * (1 - frac);
            const tickVal = Math.round(layout.maxVal * frac * 10) / 10;
            return (
              <g key={frac}>
                <line
                  x1={layout.padL}
                  y1={y}
                  x2={layout.padL + layout.plotW}
                  y2={y}
                  stroke="var(--border)"
                  strokeDasharray={frac === 0 ? undefined : "3 3"}
                  strokeWidth={1}
                />
                <text
                  x={layout.padL - 8}
                  y={y + 4}
                  textAnchor="end"
                  fontSize={12.5}
                  fontFamily="var(--dt-font-mono)"
                  fill="var(--muted-foreground)"
                >
                  {tickVal}
                </text>
              </g>
            );
          })}

          {seriesMode && spec.series && spec.labels ? (
            <>
              {/* Legend */}
              {spec.series.slice(0, 4).map((s, si) => {
                const tone = toneStyleTokens(SERIES_TONES[si % SERIES_TONES.length]);
                const lx = layout.padL + si * 135;
                return (
                  <g key={s.name}>
                    <rect x={lx} y={12} width={12} height={12} rx={3} fill={tone.ink} />
                    <text
                      x={lx + 18}
                      y={22}
                      fontSize={12.5}
                      fontFamily="var(--dt-font-ui)"
                      style={SVG_MATH_TEXT_STYLE}
                      fill="var(--foreground)"
                    >
                      <SvgMathTspans text={truncateMathSafeLabel(formatSvgMathLabel(s.name), 24)} />
                    </text>
                  </g>
                );
              })}

              {spec.labels.map((label, gi) => {
                const groupCount = spec.labels?.length || 1;
                const groupW = layout.plotW / groupCount;
                const sCount = Math.min(4, spec.series?.length || 1);
                const innerW = Math.min(groupW * 0.72, sCount * 36);
                const barW = Math.max(14, innerW / sCount - 4);
                const groupStart = layout.padL + gi * groupW + (groupW - innerW) / 2;
                return (
                  <g key={`${label}-${gi}`}>
                    {(spec.series ?? []).slice(0, 4).map((s, si) => {
                      const val = Number(s.values[gi] ?? 0);
                      const barH = Math.max(3, (Math.abs(val) / layout.maxVal) * layout.plotH);
                      const x = groupStart + si * (barW + 4);
                      const y = layout.padT + layout.plotH - barH;
                      const tone = toneStyleTokens(SERIES_TONES[si % SERIES_TONES.length]);
                      return (
                        <g key={`${s.name}-${gi}`}>
                          <rect
                            x={x}
                            y={y}
                            width={barW}
                            height={barH}
                            rx={4}
                            fill={tone.ink}
                            opacity={0.9}
                          />
                          <text
                            x={x + barW / 2}
                            y={Math.max(30, y - 6)}
                            textAnchor="middle"
                            fontSize={12.5}
                            fontFamily="var(--dt-font-mono)"
                            style={SVG_MATH_TEXT_STYLE}
                            fill="var(--foreground)"
                          >
                            {val}
                          </text>
                        </g>
                      );
                    })}
                    <text
                      x={layout.padL + gi * groupW + groupW / 2}
                      y={layout.padT + layout.plotH + 22}
                      textAnchor="middle"
                      fontSize={12.5}
                      fontFamily="var(--dt-font-ui)"
                      style={SVG_MATH_TEXT_STYLE}
                      fill="var(--foreground-secondary)"
                    >
                      <SvgMathTspans text={truncateMathSafeLabel(formatSvgMathLabel(label), 24)} />
                    </text>
                  </g>
                );
              })}
            </>
          ) : (
            (spec.bars ?? []).map((bar, idx) => {
              const count = Math.max(1, spec.bars.length);
              const slotW = layout.plotW / count;
              const barW = Math.min(54, slotW * 0.56);
              const x = layout.padL + idx * slotW + (slotW - barW) / 2;
              const val = Number.isFinite(bar.value) ? bar.value : 0;
              const barH = Math.max(4, (Math.abs(val) / layout.maxVal) * layout.plotH);
              const y = layout.padT + layout.plotH - barH;
              const fill = bar.highlight ? "var(--primary)" : "var(--info)";
              return (
                <g key={`${bar.label}-${idx}`}>
                  <rect x={x} y={y} width={barW} height={barH} rx={5} fill={fill} opacity={0.9} />
                  <text
                    x={x + barW / 2}
                    y={Math.max(18, y - 6)}
                    textAnchor="middle"
                    fontSize={12.5}
                    fontWeight="600"
                    fontFamily="var(--dt-font-mono)"
                    style={SVG_MATH_TEXT_STYLE}
                    fill={fill}
                  >
                    {val}
                    {spec.unit && (
                      <SvgMathTspans text={" " + formatSvgMathLabel(spec.unit)} />
                    )}
                  </text>
                  <text
                    x={x + barW / 2}
                    y={layout.padT + layout.plotH + 22}
                    textAnchor="middle"
                    fontSize={12.5}
                    fontFamily="var(--dt-font-ui)"
                    style={SVG_MATH_TEXT_STYLE}
                    fill="var(--foreground-secondary)"
                  >
                    <SvgMathTspans text={truncateMathSafeLabel(formatSvgMathLabel(bar.label), 24)} />
                  </text>
                </g>
              );
            })
          )}
        </svg>
      </div>

      {spec.callout?.value ? (
        <div
          className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-md)] border px-3 py-2 text-[13px]"
          style={{
            backgroundColor: calloutTone.wash,
            borderColor: calloutTone.border,
            color: calloutTone.ink,
          }}
        >
          <span className="font-semibold">
            <InlineMathText text={spec.callout.label} inlineDisplayMath />
          </span>
          <span className="wb-mono-num font-semibold">
            <InlineMathText text={spec.callout.value} inlineDisplayMath />
          </span>
        </div>
      ) : null}
    </section>
  );
}
export default KpiComparisonBar;
