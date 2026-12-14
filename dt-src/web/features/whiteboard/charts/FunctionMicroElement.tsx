"use client";

import { useMemo, useRef, useState } from "react";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SvgMathTspans, WbChartHeader } from "./WbChartHeader";
import type { FunctionMicroElementSpec } from "../transport/whiteboard-api";
import {
  buildMirrorCardSvg,
  exportSvgElementAsPng2x,
  exportSvgElementAsSvg,
  exportSvgMarkupAsPng2x,
  exportSvgMarkupAsSvg,
  formatSvgMathLabel,
  SVG_MATH_TEXT_STYLE,
  toneStyleTokens,
  truncateMathSafeLabel,
} from "../lib/exportSvgAsset";

export interface FunctionMicroElementProps {
  spec: FunctionMicroElementSpec;
  titleOverride?: string;
  onPinHighlight?: () => void;
  anchorId?: string;
  isPulsed?: boolean;
}

export function FunctionMicroElement({
  spec,
  titleOverride,
  onPinHighlight,
  anchorId,
  isPulsed = false,
}: FunctionMicroElementProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [exporting, setExporting] = useState(false);

  const title = titleOverride || spec.title_zh;
  const hasCurves = (spec.curves?.length ?? 0) > 0;
  const steps = spec.process_steps ?? [];

  const coords = useMemo(() => {
    const viewW = 600;
    const viewH = 300;
    const padL = 52;
    const padR = 24;
    const padT = 24;
    const padB = 42;
    const plotW = viewW - padL - padR;
    const plotH = viewH - padT - padB;
    const [xMin, xMaxRaw] = spec.x_range ?? [-2, 2];
    const [yMin, yMaxRaw] = spec.y_range ?? [-2, 2];
    const xMax = xMaxRaw === xMin ? xMin + 1 : xMaxRaw;
    const yMax = yMaxRaw === yMin ? yMin + 1 : yMaxRaw;

    const toSvgX = (x: number) => padL + ((x - xMin) / (xMax - xMin)) * plotW;
    const toSvgY = (y: number) => padT + ((yMax - y) / (yMax - yMin)) * plotH;

    return { viewW, viewH, padL, padR, padT, padB, plotW, plotH, xMin, xMax, yMin, yMax, toSvgX, toSvgY };
  }, [spec.x_range, spec.y_range]);

  const handleExportSvg = () => {
    if (hasCurves) {
      exportSvgElementAsSvg(svgRef.current, title);
      return;
    }
    const { markup } = buildMirrorCardSvg({
      title: formatSvgMathLabel(title),
      leftTitle: formatSvgMathLabel(title),
      leftBody: steps.slice(0, 3).map((s) => formatSvgMathLabel(s.label)),
      rightTitle: formatSvgMathLabel(title),
      rightRows: steps.map((s, idx) => ({
        label: formatSvgMathLabel(s.label),
        detail: formatSvgMathLabel(s.description),
        tone: idx === 0 ? "focal" : "info",
      })),
    });
    exportSvgMarkupAsSvg(markup, title);
  };

  const handleExportPng = async () => {
    if (exporting) return;
    setExporting(true);
    try {
      if (hasCurves) {
        await exportSvgElementAsPng2x(svgRef.current, title);
      } else {
        const { markup, width, height } = buildMirrorCardSvg({
          title: formatSvgMathLabel(title),
          leftTitle: formatSvgMathLabel(title),
          leftBody: steps.slice(0, 3).map((s) => formatSvgMathLabel(s.label)),
          rightTitle: formatSvgMathLabel(title),
          rightRows: steps.map((s, idx) => ({
            label: formatSvgMathLabel(s.label),
            detail: formatSvgMathLabel(s.description),
            tone: idx === 0 ? "focal" : "info",
          })),
        });
        await exportSvgMarkupAsPng2x(markup, width, height, title);
      }
    } finally {
      setExporting(false);
    }
  };

  const zeroX =
    coords.xMin <= 0 && coords.xMax >= 0 ? coords.toSvgX(0) : coords.padL;
  const zeroY =
    coords.yMin <= 0 && coords.yMax >= 0
      ? coords.toSvgY(0)
      : coords.padT + coords.plotH;

  const shadedPath = useMemo(() => {
    if (!spec.shaded_area || !spec.curves?.length) return "";
    const curve =
      spec.curves.find((c) => c.id === spec.shaded_area?.curve_id) ??
      spec.curves[0];
    const x0 = spec.shaded_area.x0;
    const x1 = spec.shaded_area.x1;
    const slice = curve.points.filter(([x]) => x >= x0 && x <= x1);
    if (slice.length < 2) return "";
    const base = coords.yMin <= 0 && coords.yMax >= 0 ? coords.toSvgY(0) : coords.padT + coords.plotH;
    const firstX = coords.toSvgX(slice[0][0]);
    const lastX = coords.toSvgX(slice[slice.length - 1][0]);
    const top = slice
      .map(([x, y], i) => `${i === 0 ? "L" : "L"} ${coords.toSvgX(x).toFixed(1)} ${coords.toSvgY(y).toFixed(1)}`)
      .join(" ");
    return `M ${firstX.toFixed(1)} ${base.toFixed(1)} ${top} L ${lastX.toFixed(1)} ${base.toFixed(1)} Z`;
  }, [coords, spec.curves, spec.shaded_area]);

  return (
    <section
      id={anchorId}
      data-testid="wb-chart-function_micro_element"
      data-anchor-pulse={isPulsed ? "true" : undefined}
      className="wb-anchor-target rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5"
    >
      <WbChartHeader
        title={title}
        onExportSvg={handleExportSvg}
        onExportPng={() => void handleExportPng()}
        exporting={exporting}
        onPinHighlight={onPinHighlight}
      />

      {hasCurves ? (
        <div className="overflow-x-auto rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-2">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${coords.viewW} ${coords.viewH}`}
            className="h-auto w-full max-w-full"
            role="img"
            aria-label={formatSvgMathLabel(title)}
          >
            {/* Coordinate grid */}
            {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
              const gx = coords.padL + coords.plotW * frac;
              const gy = coords.padT + coords.plotH * frac;
              return (
                <g key={frac}>
                  <line
                    x1={gx}
                    y1={coords.padT}
                    x2={gx}
                    y2={coords.padT + coords.plotH}
                    stroke="var(--border)"
                    strokeWidth={0.75}
                    opacity={0.7}
                  />
                  <line
                    x1={coords.padL}
                    y1={gy}
                    x2={coords.padL + coords.plotW}
                    y2={gy}
                    stroke="var(--border)"
                    strokeWidth={0.75}
                    opacity={0.7}
                  />
                </g>
              );
            })}

            {/* Axes */}
            <line
              x1={coords.padL}
              y1={zeroY}
              x2={coords.padL + coords.plotW}
              y2={zeroY}
              stroke="var(--muted-foreground)"
              strokeWidth={1.4}
            />
            <line
              x1={zeroX}
              y1={coords.padT}
              x2={zeroX}
              y2={coords.padT + coords.plotH}
              stroke="var(--muted-foreground)"
              strokeWidth={1.4}
            />

            {shadedPath ? (
              <path d={shadedPath} fill="var(--accent)" opacity={0.7} />
            ) : null}

            {(spec.curves ?? []).map((curve) => {
              const tone = toneStyleTokens(curve.tone);
              const pts = (curve.points ?? [])
                .map(([x, y]) => `${coords.toSvgX(x).toFixed(1)},${coords.toSvgY(y).toFixed(1)}`)
                .join(" ");
              const lastPt = curve.points?.[curve.points.length - 1];
              return (
                <g key={curve.id}>
                  {pts ? (
                    <polyline
                      points={pts}
                      fill="none"
                      stroke={tone.ink}
                      strokeWidth={2.4}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  ) : null}
                  {lastPt && curve.label ? (
                    <text
                      x={Math.min(coords.viewW - 24, coords.toSvgX(lastPt[0]) + 10)}
                      y={Math.max(20, Math.min(coords.viewH - 18, coords.toSvgY(lastPt[1]) - 10))}
                      fontSize={12.5}
                      fontWeight="600"
                      fontFamily="var(--dt-font-serif)"
                      style={SVG_MATH_TEXT_STYLE}
                      fill={tone.ink}
                    >
                      <SvgMathTspans text={truncateMathSafeLabel(formatSvgMathLabel(curve.label), 26)} />
                    </text>
                  ) : null}
                </g>
              );
            })}

            {(spec.annotations ?? []).map((ann, idx) => {
              const ax = coords.toSvgX(ann.x);
              const ay = coords.toSvgY(ann.y);
              return (
                <g key={idx}>
                  <circle cx={ax} cy={ay} r={4} fill="var(--primary)" />
                  <text
                    x={Math.min(coords.viewW - 24, ax + 10)}
                    y={Math.max(20, ay - 10)}
                    fontSize={12.5}
                    fontFamily="var(--dt-font-ui)"
                    style={SVG_MATH_TEXT_STYLE}
                    fill="var(--foreground)"
                  >
                    <SvgMathTspans text={truncateMathSafeLabel(formatSvgMathLabel(ann.text), 28)} />
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          {steps.map((step, idx) => (
            <div
              key={`${step.label}-${idx}`}
              className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3"
            >
              <div className="flex items-center gap-2">
                <span className="wb-mono-num inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-[12.5px] font-semibold text-[var(--accent-foreground)]">
                  {idx + 1}
                </span>
                <span className="text-[14px] font-semibold text-[var(--foreground)]">
                  <InlineMathText text={step.label} inlineDisplayMath />
                </span>
              </div>
              {step.description ? (
                <p className="mt-1.5 text-[13px] leading-[19px] text-[var(--foreground-secondary)]">
                  <InlineMathText text={step.description} inlineDisplayMath />
                </p>
              ) : null}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
export default FunctionMicroElement;
