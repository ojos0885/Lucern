"use client";

import { useMemo, useRef, useState } from "react";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SvgMathTspans, WbChartHeader } from "./WbChartHeader";
import type { MatrixGridTransformSpec } from "../transport/whiteboard-api";
import {
  buildMirrorCardSvg,
  exportSvgElementAsPng2x,
  exportSvgElementAsSvg,
  exportSvgMarkupAsPng2x,
  exportSvgMarkupAsSvg,
  formatSvgMathLabel,
  SVG_MATH_TEXT_STYLE,
} from "../lib/exportSvgAsset";

export interface MatrixGridTransformProps {
  spec: MatrixGridTransformSpec;
  titleOverride?: string;
  onPinHighlight?: () => void;
  anchorId?: string;
  isPulsed?: boolean;
}

export function MatrixGridTransform({
  spec,
  titleOverride,
  onPinHighlight,
  anchorId,
  isPulsed = false,
}: MatrixGridTransformProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [exporting, setExporting] = useState(false);

  const title = titleOverride || spec.title_zh;
  const hasTable = Boolean(spec.table_columns?.length || spec.table_rows?.length);
  const hasDisplayMatrices = Boolean(spec.display_matrices?.length);
  const tabularMode = hasTable || hasDisplayMatrices;

  const transform = useMemo(() => {
    const m = spec.matrix_2x2 ?? [
      [1, 0],
      [0, 1],
    ];
    const [[a, b], [c, d]] = m;
    const viewW = 480;
    const viewH = 290;
    const cx = viewW / 2;
    const cy = viewH / 2;
    const maxCoord = Math.max(
      2,
      Math.abs(a) + Math.abs(b),
      Math.abs(c) + Math.abs(d),
    );
    const scale = Math.min(64, 108 / maxCoord);

    const mapPt = (x: number, y: number): [number, number] => [
      cx + (a * x + b * y) * scale,
      cy - (c * x + d * y) * scale,
    ];
    const basePt = (x: number, y: number): [number, number] => [
      cx + x * scale,
      cy - y * scale,
    ];

    const p00 = mapPt(0, 0);
    const p10 = mapPt(1, 0);
    const p11 = mapPt(1, 1);
    const p01 = mapPt(0, 1);

    const u10 = basePt(1, 0);
    const u11 = basePt(1, 1);
    const u01 = basePt(0, 1);

    return { viewW, viewH, cx, cy, scale, mapPt, basePt, p00, p10, p11, p01, u10, u11, u01, a, b, c, d };
  }, [spec.matrix_2x2]);

  const handleExportSvg = () => {
    if (!tabularMode) {
      exportSvgElementAsSvg(svgRef.current, title);
      return;
    }
    const rows = (spec.table_rows ?? []).map((r, i) => ({
      label: r[0] ?? String(i + 1),
      detail: r.slice(1).join(" · "),
      tone: (i === 0 ? "focal" : "info") as "focal" | "info",
    }));
    const mats = (spec.display_matrices ?? []).map((m) => ({
      label: formatSvgMathLabel(m.label),
      detail: m.cells.map((row) => `[${row.join(", ")}]`).join(" / "),
      tone: "info" as const,
    }));
    const { markup } = buildMirrorCardSvg({
      title: formatSvgMathLabel(title),
      leftTitle: formatSvgMathLabel(title),
      leftBody: (spec.table_columns ?? []).slice(0, 4),
      rightTitle: formatSvgMathLabel(title),
      rightRows: [...rows, ...mats].slice(0, 6),
      footer: spec.det_caption ? formatSvgMathLabel(spec.det_caption) : undefined,
    });
    exportSvgMarkupAsSvg(markup, title);
  };

  const handleExportPng = async () => {
    if (exporting) return;
    setExporting(true);
    try {
      if (!tabularMode) {
        await exportSvgElementAsPng2x(svgRef.current, title);
      } else {
        const rows = (spec.table_rows ?? []).map((r, i) => ({
          label: r[0] ?? String(i + 1),
          detail: r.slice(1).join(" · "),
          tone: (i === 0 ? "focal" : "info") as "focal" | "info",
        }));
        const mats = (spec.display_matrices ?? []).map((m) => ({
          label: formatSvgMathLabel(m.label),
          detail: m.cells.map((row) => `[${row.join(", ")}]`).join(" / "),
          tone: "info" as const,
        }));
        const { markup, width, height } = buildMirrorCardSvg({
          title: formatSvgMathLabel(title),
          leftTitle: formatSvgMathLabel(title),
          leftBody: (spec.table_columns ?? []).slice(0, 4),
          rightTitle: formatSvgMathLabel(title),
          rightRows: [...rows, ...mats].slice(0, 6),
          footer: spec.det_caption ? formatSvgMathLabel(spec.det_caption) : undefined,
        });
        await exportSvgMarkupAsPng2x(markup, width, height, title);
      }
    } finally {
      setExporting(false);
    }
  };

  return (
    <section
      id={anchorId}
      data-testid="wb-chart-matrix_grid_transform"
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

      {tabularMode ? (
        <div className="space-y-3">
          {hasDisplayMatrices && spec.display_matrices ? (
            <div className="flex flex-wrap items-center gap-4">
              {spec.display_matrices.map((mat, mi) => (
                <div
                  key={`${mat.label}-${mi}`}
                  className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3"
                >
                  {mat.label ? (
                    <div className="mb-1.5 text-[12.5px] font-semibold text-[var(--primary)]">
                      <InlineMathText text={mat.label} inlineDisplayMath />
                    </div>
                  ) : null}
                  <div className="inline-grid gap-1 border-x-2 border-[var(--foreground)] px-2.5 py-1">
                    {mat.cells.map((row, ri) => (
                      <div key={ri} className="flex items-center justify-around gap-3">
                        {row.map((cell, ci) => (
                          <span
                            key={ci}
                            className="wb-mono-num min-w-[28px] text-center text-[14px] text-[var(--foreground)]"
                          >
                            <InlineMathText text={cell} inlineDisplayMath />
                          </span>
                        ))}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : null}

          {hasTable ? (
            <div className="overflow-x-auto rounded-[var(--dt-radius-lg)] border border-[var(--border)]">
              <table className="w-full border-collapse text-left text-[13px]">
                {spec.table_columns?.length ? (
                  <thead>
                    <tr className="bg-[var(--muted)]">
                      {spec.table_columns.map((col, ci) => (
                        <th
                          key={ci}
                          className="border-b border-[var(--border)] px-3 py-2 font-semibold text-[var(--foreground)]"
                        >
                          <InlineMathText text={col} inlineDisplayMath />
                        </th>
                      ))}
                    </tr>
                  </thead>
                ) : null}
                <tbody>
                  {(spec.table_rows ?? []).map((row, ri) => (
                    <tr key={ri} className="border-b border-[var(--border)] last:border-b-0">
                      {row.map((cell, ci) => (
                        <td
                          key={ci}
                          className="px-3 py-2 text-[var(--foreground-secondary)]"
                        >
                          <InlineMathText text={cell} inlineDisplayMath />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </div>
      ) : (
        <div className="grid grid-cols-1 items-center gap-4 md:grid-cols-12">
          <div className="overflow-x-auto rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-2 md:col-span-8">
            <svg
              ref={svgRef}
              viewBox={`0 0 ${transform.viewW} ${transform.viewH}`}
              className="h-auto w-full max-w-full"
              role="img"
              aria-label={formatSvgMathLabel(title)}
            >
              <defs>
                <marker
                  id="wb-mat-arrow-1"
                  markerWidth="8"
                  markerHeight="8"
                  refX="7"
                  refY="4"
                  orient="auto"
                >
                  <path d="M 0 0 L 8 4 L 0 8 z" fill="var(--primary)" />
                </marker>
                <marker
                  id="wb-mat-arrow-2"
                  markerWidth="8"
                  markerHeight="8"
                  refX="7"
                  refY="4"
                  orient="auto"
                >
                  <path d="M 0 0 L 8 4 L 0 8 z" fill="var(--info)" />
                </marker>
              </defs>

              {/* Orthogonal reference grid */}
              {[-2, -1, 0, 1, 2].map((g) => {
                const gx = transform.cx + g * transform.scale;
                const gy = transform.cy - g * transform.scale;
                return (
                  <g key={g}>
                    <line
                      x1={gx}
                      y1={16}
                      x2={gx}
                      y2={transform.viewH - 16}
                      stroke={g === 0 ? "var(--muted-foreground)" : "var(--border)"}
                      strokeWidth={g === 0 ? 1.3 : 0.8}
                    />
                    <line
                      x1={16}
                      y1={gy}
                      x2={transform.viewW - 16}
                      y2={gy}
                      stroke={g === 0 ? "var(--muted-foreground)" : "var(--border)"}
                      strokeWidth={g === 0 ? 1.3 : 0.8}
                    />
                  </g>
                );
              })}

              {/* Original unit square */}
              {spec.show_unit_square ? (
                <polygon
                  points={`${transform.cx},${transform.cy} ${transform.u10[0]},${transform.u10[1]} ${transform.u11[0]},${transform.u11[1]} ${transform.u01[0]},${transform.u01[1]}`}
                  fill="none"
                  stroke="var(--muted-foreground)"
                  strokeDasharray="4 4"
                  strokeWidth={1.3}
                />
              ) : null}

              {/* Transformed parallelogram */}
              <polygon
                points={`${transform.p00[0]},${transform.p00[1]} ${transform.p10[0]},${transform.p10[1]} ${transform.p11[0]},${transform.p11[1]} ${transform.p01[0]},${transform.p01[1]}`}
                fill="var(--accent)"
                stroke="var(--primary)"
                strokeWidth={1.5}
                opacity={0.75}
              />

              {/* Basis vectors */}
              <line
                x1={transform.cx}
                y1={transform.cy}
                x2={transform.p10[0]}
                y2={transform.p10[1]}
                stroke="var(--primary)"
                strokeWidth={2.5}
                markerEnd="url(#wb-mat-arrow-1)"
              />
              <line
                x1={transform.cx}
                y1={transform.cy}
                x2={transform.p01[0]}
                y2={transform.p01[1]}
                stroke="var(--info)"
                strokeWidth={2.5}
                markerEnd="url(#wb-mat-arrow-2)"
              />

              <text
                x={Math.max(20, Math.min(transform.viewW - 24, transform.p10[0] + 14))}
                y={Math.max(20, Math.min(transform.viewH - 14, transform.p10[1] - 10))}
                fontSize={12.5}
                fontWeight="600"
                fontFamily="var(--dt-font-serif)"
                style={SVG_MATH_TEXT_STYLE}
                fill="var(--primary)"
              >
                <SvgMathTspans text={formatSvgMathLabel(spec.basis_labels?.[0] ?? "e1")} />
              </text>
              <text
                x={Math.max(20, Math.min(transform.viewW - 24, transform.p01[0] - 14))}
                y={Math.max(20, Math.min(transform.viewH - 14, transform.p01[1] - 12))}
                fontSize={12.5}
                fontWeight="600"
                fontFamily="var(--dt-font-serif)"
                style={SVG_MATH_TEXT_STYLE}
                fill="var(--info)"
              >
                <SvgMathTspans text={formatSvgMathLabel(spec.basis_labels?.[1] ?? "e2")} />
              </text>
            </svg>
          </div>

          <div className="flex flex-col items-center justify-center gap-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-4 md:col-span-4">
            <div className="wb-mono-num inline-grid grid-cols-2 gap-x-5 gap-y-2 border-x-2 border-[var(--foreground)] px-4 py-2 text-[17px] font-semibold">
              <span className="text-center text-[var(--primary)]">{transform.a}</span>
              <span className="text-center text-[var(--info)]">{transform.b}</span>
              <span className="text-center text-[var(--primary)]">{transform.c}</span>
              <span className="text-center text-[var(--info)]">{transform.d}</span>
            </div>
            {spec.det_caption ? (
              <p className="text-center text-[13px] text-[var(--foreground-secondary)]">
                <InlineMathText text={spec.det_caption} inlineDisplayMath />
              </p>
            ) : null}
          </div>
        </div>
      )}

      {tabularMode && spec.det_caption ? (
        <p className="mt-2.5 text-[13px] text-[var(--foreground-secondary)]">
          <InlineMathText text={spec.det_caption} inlineDisplayMath />
        </p>
      ) : null}
    </section>
  );
}
export default MatrixGridTransform;
