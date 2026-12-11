"use client";

import { useMemo, useRef, useState } from "react";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SvgMathTspans, WbChartHeader } from "./WbChartHeader";
import type { CausalDependencyTreeSpec } from "../transport/whiteboard-api";
import {
  exportSvgElementAsPng2x,
  exportSvgElementAsSvg,
  formatLatexForInline,
  formatSvgMathLabel,
  SVG_MATH_TEXT_STYLE,
  toneStyleTokens,
} from "../lib/exportSvgAsset";

export interface CausalDependencyTreeProps {
  spec: CausalDependencyTreeSpec;
  titleOverride?: string;
  subtitleOverride?: string;
  onPinHighlight?: () => void;
  anchorId?: string;
  isPulsed?: boolean;
}

export function CausalDependencyTree({
  spec,
  titleOverride,
  subtitleOverride,
  onPinHighlight,
  anchorId,
  isPulsed = false,
}: CausalDependencyTreeProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  const title = titleOverride || spec.title_zh;
  const subtitle = subtitleOverride || spec.subtitle_zh;

  const { positionedNodes, edgesWithCoords, activeGroup, viewW, viewH } = useMemo(() => {
    const nodes = spec.nodes ?? [];
    const edges = spec.edges ?? [];
    const byLevel = new Map<number, typeof nodes>();
    for (const n of nodes) {
      const lvl = Number.isFinite(n.level) ? n.level : 0;
      const list = byLevel.get(lvl) ?? [];
      list.push(n);
      byLevel.set(lvl, list);
    }
    const levels = Array.from(byLevel.keys()).sort((a, b) => a - b);
    const maxPerLevel = Math.max(1, ...Array.from(byLevel.values()).map((l) => l.length));

    const leftRight = spec.orientation === "left_right";
    const nodeW = 128;
    const nodeH = 44;
    const gapX = leftRight ? 88 : 28;
    const gapY = leftRight ? 26 : 74;
    const padX = 28;
    const padY = 28;

    const w = leftRight
      ? Math.max(540, padX * 2 + levels.length * nodeW + Math.max(0, levels.length - 1) * gapX)
      : Math.max(540, padX * 2 + maxPerLevel * nodeW + Math.max(0, maxPerLevel - 1) * gapX);
    const h = leftRight
      ? Math.max(240, padY * 2 + maxPerLevel * nodeH + Math.max(0, maxPerLevel - 1) * gapY)
      : Math.max(240, padY * 2 + levels.length * nodeH + Math.max(0, levels.length - 1) * gapY);

    const coords = new Map<
      string,
      {
        x: number;
        y: number;
        cx: number;
        cy: number;
        node: (typeof nodes)[number];
      }
    >();

    levels.forEach((lvl, li) => {
      const row = byLevel.get(lvl) ?? [];
      row.forEach((node, ri) => {
        if (leftRight) {
          const totalH = row.length * nodeH + (row.length - 1) * gapY;
          const startY = (h - totalH) / 2;
          const x = padX + li * (nodeW + gapX);
          const y = startY + ri * (nodeH + gapY);
          coords.set(node.id, { x, y, cx: x + nodeW / 2, cy: y + nodeH / 2, node });
        } else {
          const totalW = row.length * nodeW + (row.length - 1) * gapX;
          const startX = (w - totalW) / 2;
          const x = startX + ri * (nodeW + gapX);
          const y = padY + li * (nodeH + gapY);
          coords.set(node.id, { x, y, cx: x + nodeW / 2, cy: y + nodeH / 2, node });
        }
      });
    });

    const positioned = Array.from(coords.values()).map((c) => ({ ...c, w: nodeW, h: nodeH }));

    let group: string | null = null;
    if (hoveredNodeId) {
      const matching = edges.find(
        (e) => (e.to === hoveredNodeId || e.from === hoveredNodeId) && e.path_group,
      );
      group = matching?.path_group ?? null;
    }

    const mappedEdges = edges
      .map((edge, idx) => {
        const src = coords.get(edge.from);
        const dst = coords.get(edge.to);
        if (!src || !dst) return null;
        const x1 = leftRight ? src.x + nodeW : src.cx;
        const y1 = leftRight ? src.cy : src.y + nodeH;
        const x2 = leftRight ? dst.x : dst.cx;
        const y2 = leftRight ? dst.cy : dst.y;
        const mx = (x1 + x2) / 2;
        const my = (y1 + y2) / 2;
        const path = leftRight
          ? `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`
          : `M ${x1} ${y1} C ${x1} ${my}, ${x2} ${my}, ${x2} ${y2}`;
        const highlighted =
          hoveredNodeId !== null &&
          (edge.from === hoveredNodeId ||
            edge.to === hoveredNodeId ||
            (group !== null && edge.path_group === group));
        return { edge, idx, path, mx, my, highlighted };
      })
      .filter((item): item is NonNullable<typeof item> => item !== null);

    return {
      positionedNodes: positioned,
      edgesWithCoords: mappedEdges,
      activeGroup: group,
      viewW: w,
      viewH: h,
    };
  }, [hoveredNodeId, spec.edges, spec.nodes, spec.orientation]);

  const roleStyle = (role: string) => {
    if (role === "dependent") return toneStyleTokens("focal");
    if (role === "intermediate") return toneStyleTokens("info");
    if (role === "condition") return toneStyleTokens("risk");
    return toneStyleTokens("ok");
  };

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
      data-testid="wb-chart-causal_dependency_tree"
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
          viewBox={`0 0 ${viewW} ${viewH}`}
          className="h-auto w-full max-w-full"
          role="img"
          aria-label={formatSvgMathLabel(title)}
        >
          <defs>
            <marker
              id="wb-causal-arrow"
              markerWidth="7"
              markerHeight="7"
              refX="6"
              refY="3.5"
              orient="auto"
            >
              <path d="M 0 0 L 7 3.5 L 0 7 z" fill="var(--muted-foreground)" />
            </marker>
            <marker
              id="wb-causal-arrow-active"
              markerWidth="7"
              markerHeight="7"
              refX="6"
              refY="3.5"
              orient="auto"
            >
              <path d="M 0 0 L 7 3.5 L 0 7 z" fill="var(--primary)" />
            </marker>
          </defs>

          {edgesWithCoords.map(({ edge, idx, path, mx, my, highlighted }) => {
            const label = formatSvgMathLabel(edge.edge_latex || edge.edge_label_zh || "");
            const dimmed = hoveredNodeId !== null && !highlighted;
            return (
              <g key={`${edge.from}-${edge.to}-${idx}`} opacity={dimmed ? 0.35 : 1}>
                <path
                  d={path}
                  fill="none"
                  stroke={highlighted ? "var(--primary)" : "var(--border)"}
                  strokeWidth={highlighted ? 2.4 : 1.6}
                  markerEnd={
                    highlighted ? "url(#wb-causal-arrow-active)" : "url(#wb-causal-arrow)"
                  }
                />
                {label ? (
                  <g>
                    <rect
                      x={mx - Math.min(54, label.length * 4 + 10)}
                      y={my - 11}
                      width={Math.min(108, label.length * 8 + 20)}
                      height={22}
                      rx={6}
                      fill="var(--card)"
                      stroke={highlighted ? "var(--primary)" : "var(--border)"}
                      strokeWidth={1}
                    />
                    <text
                      x={mx}
                      y={my + 4}
                      textAnchor="middle"
                      fontSize={12.5}
                      fontFamily="var(--dt-font-ui)"
                      style={SVG_MATH_TEXT_STYLE}
                      fill={highlighted ? "var(--primary)" : "var(--foreground-secondary)"}
                    >
                      <SvgMathTspans text={label.slice(0, 14)} />
                    </text>
                  </g>
                ) : null}
              </g>
            );
          })}

          {positionedNodes.map(({ x, y, w, h, node }) => {
            const style = roleStyle(node.role);
            const isActive =
              hoveredNodeId === node.id ||
              (activeGroup !== null &&
                edgesWithCoords.some(
                  (item) =>
                    item.edge.path_group === activeGroup &&
                    (item.edge.from === node.id || item.edge.to === node.id),
                ));
            const dimmed = hoveredNodeId !== null && !isActive;
            const titleText = formatSvgMathLabel(node.symbol_latex || node.label_zh || node.id);
            const subText =
              node.label_zh && node.label_zh !== node.symbol_latex
                ? formatSvgMathLabel(node.label_zh)
                : "";
            return (
              <g
                key={node.id}
                opacity={dimmed ? 0.45 : 1}
                onMouseEnter={() => setHoveredNodeId(node.id)}
                onMouseLeave={() => setHoveredNodeId(null)}
                className="cursor-pointer"
              >
                <rect
                  x={x}
                  y={y}
                  width={w}
                  height={h}
                  rx={10}
                  fill={isActive ? style.wash : "var(--card)"}
                  stroke={isActive ? style.border : "var(--border)"}
                  strokeWidth={isActive ? 2 : 1.25}
                />
                <text
                  x={x + w / 2}
                  y={subText ? y + 19 : y + 26}
                  textAnchor="middle"
                  fontSize={13}
                  fontWeight="600"
                  fontFamily="var(--dt-font-serif)"
                  style={SVG_MATH_TEXT_STYLE}
                  fill={style.ink}
                >
                  <SvgMathTspans text={titleText.slice(0, 14)} />
                </text>
                {subText ? (
                  <text
                    x={x + w / 2}
                    y={y + 35}
                    textAnchor="middle"
                    fontSize={12.5}
                    fontFamily="var(--dt-font-ui)"
                    style={SVG_MATH_TEXT_STYLE}
                    fill="var(--muted-foreground)"
                  >
                    <SvgMathTspans text={subText.slice(0, 14)} />
                  </text>
                ) : null}
              </g>
            );
          })}
        </svg>
      </div>

      {spec.chain_rule_summary_latex ? (
        <div className="mt-3 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-center text-[15px] text-[var(--foreground)]">
          <InlineMathText
            text={formatLatexForInline(spec.chain_rule_summary_latex, true)}
          />
        </div>
      ) : null}
    </section>
  );
}
export default CausalDependencyTree;
