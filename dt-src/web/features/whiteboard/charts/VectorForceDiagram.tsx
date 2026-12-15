"use client";

import { useRef, useState } from "react";
import { SvgMathTspans, WbChartHeader } from "./WbChartHeader";
import type { VectorForceDiagramSpec } from "../transport/whiteboard-api";
import {
  exportSvgElementAsPng2x,
  exportSvgElementAsSvg,
  formatSvgMathLabel,
  SVG_MATH_TEXT_STYLE,
  toneStyleTokens,
  truncateMathSafeLabel,
} from "../lib/exportSvgAsset";

export interface VectorForceDiagramProps {
  spec: VectorForceDiagramSpec;
  titleOverride?: string;
  onPinHighlight?: () => void;
  anchorId?: string;
  isPulsed?: boolean;
}

function polarPoint(cx: number, cy: number, r: number, deg: number): [number, number] {
  const rad = (deg * Math.PI) / 180;
  return [cx + r * Math.cos(rad), cy - r * Math.sin(rad)];
}

export function VectorForceDiagram({
  spec,
  titleOverride,
  onPinHighlight,
  anchorId,
  isPulsed = false,
}: VectorForceDiagramProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [exporting, setExporting] = useState(false);

  const title = titleOverride || spec.title_zh;
  const vbW = Math.max(240, spec.view_box?.[0] ?? 320);
  const vbH = Math.max(180, spec.view_box?.[1] ?? 220);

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

  return (
    <section
      id={anchorId}
      data-testid="wb-chart-vector_force_diagram"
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

      <div className="overflow-x-auto rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-2">
        <svg
          ref={svgRef}
          viewBox={`0 0 ${vbW} ${vbH}`}
          className="h-auto w-full max-w-full"
          role="img"
          aria-label={formatSvgMathLabel(title)}
        >
          <defs>
            {(["focal", "info", "ok", "risk"] as const).map((toneKey) => {
              const tColor = toneStyleTokens(toneKey).ink;
              return (
                <marker
                  key={toneKey}
                  id={`wb-vec-arrow-${toneKey}`}
                  markerWidth="8"
                  markerHeight="8"
                  refX="7"
                  refY="4"
                  orient="auto"
                >
                  <path d="M 0 0 L 8 4 L 0 8 z" fill={tColor} />
                </marker>
              );
            })}
          </defs>

          {/* Subtle reference axes */}
          <line
            x1={16}
            y1={vbH / 2}
            x2={vbW - 16}
            y2={vbH / 2}
            stroke="var(--border)"
            strokeDasharray="4 4"
            strokeWidth={1}
          />
          <line
            x1={vbW / 2}
            y1={16}
            x2={vbW / 2}
            y2={vbH - 16}
            stroke="var(--border)"
            strokeDasharray="4 4"
            strokeWidth={1}
          />

          {(spec.angles ?? []).map((ang, idx) => {
            const [sx, sy] = polarPoint(ang.cx, ang.cy, ang.r, ang.start_deg);
            const [ex, ey] = polarPoint(ang.cx, ang.cy, ang.r, ang.end_deg);
            const midDeg = (ang.start_deg + ang.end_deg) / 2;
            const [lx, ly] = polarPoint(ang.cx, ang.cy, ang.r + 14, midDeg);
            const sweep = ang.end_deg >= ang.start_deg ? 0 : 1;
            const largeArc = Math.abs(ang.end_deg - ang.start_deg) > 180 ? 1 : 0;
            return (
              <g key={`ang-${idx}`}>
                <path
                  d={`M ${sx.toFixed(1)} ${sy.toFixed(1)} A ${ang.r} ${ang.r} 0 ${largeArc} ${sweep} ${ex.toFixed(1)} ${ey.toFixed(1)}`}
                  fill="none"
                  stroke="var(--muted-foreground)"
                  strokeWidth={1.4}
                />
                {ang.label ? (
                  <text
                    x={Math.max(18, Math.min(vbW - 18, lx))}
                    y={Math.max(18, Math.min(vbH - 12, ly))}
                    textAnchor="middle"
                    fontSize={12.5}
                    fontFamily="var(--dt-font-serif)"
                    style={SVG_MATH_TEXT_STYLE}
                    fill="var(--foreground-secondary)"
                  >
                    <SvgMathTspans text={truncateMathSafeLabel(formatSvgMathLabel(ang.label), 24)} />
                  </text>
                ) : null}
              </g>
            );
          })}

          {(spec.vectors ?? []).map((vec, idx) => {
            const toneKey = vec.tone ?? "focal";
            const tone = toneStyleTokens(toneKey);
            const dx = vec.x2 - vec.x1;
            const dy = vec.y2 - vec.y1;
            const len = Math.hypot(dx, dy) || 1;
            const nx = -dy / len;
            const ny = dx / len;
            const labelOffset = idx % 2 === 0 ? 15 : -15;
            const lx = Math.max(24, Math.min(vbW - 24, vec.x2 + (dx / len) * 16 + nx * labelOffset));
            const ly = Math.max(18, Math.min(vbH - 12, vec.y2 + (dy / len) * 16 + ny * labelOffset));
            return (
              <g key={`${vec.label}-${idx}`}>
                <line
                  x1={vec.x1}
                  y1={vec.y1}
                  x2={vec.x2}
                  y2={vec.y2}
                  stroke={tone.ink}
                  strokeWidth={2.4}
                  strokeDasharray={vec.dashed ? "5 4" : undefined}
                  markerEnd={`url(#wb-vec-arrow-${toneKey})`}
                />
                <circle cx={vec.x1} cy={vec.y1} r={3} fill={tone.ink} />
                {vec.label ? (
                  <text
                    x={lx}
                    y={ly}
                    textAnchor="middle"
                    fontSize={12.5}
                    fontWeight="600"
                    fontFamily="var(--dt-font-serif)"
                    style={SVG_MATH_TEXT_STYLE}
                    fill={tone.ink}
                  >
                    <SvgMathTspans text={truncateMathSafeLabel(formatSvgMathLabel(vec.label), 24)} />
                  </text>
                ) : null}
              </g>
            );
          })}
        </svg>
      </div>
    </section>
  );
}
export default VectorForceDiagram;
