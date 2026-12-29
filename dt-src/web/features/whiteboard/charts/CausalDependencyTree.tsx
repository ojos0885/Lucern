"use client";

import { useMemo, useState } from "react";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { WbChartHeader } from "./WbChartHeader";
import type { CausalDependencyTreeSpec } from "../transport/whiteboard-api";
import {
  exportSvgMarkupAsPng2x,
  exportSvgMarkupAsSvg,
  formatLatexForInline,
  formatSvgMathLabel,
  formatSvgTspanMarkup,
  isPureCjkNonFormula,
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

function escapeXmlAttr(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/**
 * Formats a node/edge string for ``<InlineMathText>`` so mixed Chinese+math
 * labels like ``导数 $f'(\xi)$``, ``酸性\mathrm{KMnO_4}``, ``V_{\text{标}} 偏小``,
 * or bare subscripts like ``斜率 k_割`` render prose natively and formulas in KaTeX
 * without truncating a single character or exposing raw LaTeX/underscores.
 */
function toCardMathText(raw: string): string {
  const trimmed = (raw || "").trim();
  if (!trimmed) return "";
  if (trimmed.includes("$") || trimmed.includes("\\(") || trimmed.includes("\\[")) {
    // Guard against stray unbalanced single-$ delimiters
    const stripped = trimmed.replace(/\\\$/g, "").replace(/\$\$[^$]*\$\$/g, "");
    if (((stripped.match(/\$/g) ?? []).length % 2) === 0) {
      return trimmed;
    }
    return trimmed.replace(/\$/g, "");
  }
  if (isPureCjkNonFormula(trimmed)) {
    return trimmed;
  }
  const hasCjk = /[\u4e00-\u9fff]/.test(trimmed);
  if (!hasCjk) {
    return formatLatexForInline(trimmed);
  }
  // Mixed CJK + bare LaTeX or bare subscripts (e.g. "酸性\mathrm{KMnO_4}", "V_{\text{标}} 偏小", "斜率 k_割")
  if (/\\[A-Za-z]+/.test(trimmed)) {
    // Wrap contiguous LaTeX/math chunks (including \text{...}/\mathrm{...} with CJK inside braces) in $...$
    let out = "";
    let i = 0;
    const n = trimmed.length;
    const scanBalanced = (pos: number): number => {
      let depth = 0;
      let k = pos;
      while (k < n) {
        if (trimmed[k] === "\\") {
          k += 2;
          continue;
        }
        if (trimmed[k] === "{") depth += 1;
        else if (trimmed[k] === "}") {
          depth -= 1;
          if (depth <= 0) return k + 1;
        }
        k += 1;
      }
      return n;
    };
    const isMathStart = (pos: number): boolean => {
      if (trimmed[pos] === "\\" && pos + 1 < n && /[A-Za-z]/.test(trimmed[pos + 1])) return true;
      if (/[A-Za-z\u0391-\u03C9]/.test(trimmed[pos])) {
        const rest = trimmed.slice(pos);
        return /^[A-Za-z\u0391-\u03C9]+(?:_\{[^}]*\}|\^\{[^}]*\}|_[A-Za-z0-9\u4e00-\u9fff]+|\^[A-Za-z0-9+\-]+)/.test(rest);
      }
      return false;
    };
    while (i < n) {
      if (isMathStart(i)) {
        const start = i;
        while (i < n) {
          if (trimmed[i] === "\\" && i + 1 < n && /[A-Za-z]/.test(trimmed[i + 1])) {
            i += 1;
            while (i < n && /[A-Za-z]/.test(trimmed[i])) i += 1;
            while (i < n && trimmed[i] === "{") i = scanBalanced(i);
            continue;
          }
          if ((trimmed[i] === "_" || trimmed[i] === "^") && i + 1 < n) {
            i += 1;
            if (trimmed[i] === "{") i = scanBalanced(i);
            else while (i < n && /[A-Za-z0-9+\-\u4e00-\u9fff]/.test(trimmed[i])) i += 1;
            continue;
          }
          if (/[A-Za-z0-9+\-*/=().,'′\u0391-\u03C9]/.test(trimmed[i])) {
            i += 1;
            continue;
          }
          break;
        }
        out += `$${trimmed.slice(start, i)}$`;
      } else {
        out += trimmed[i];
        i += 1;
      }
    }
    return out;
  }
  // Mixed CJK + bare underscore subscript (e.g. "斜率 k_割", "切点 x_0", "临界值 F_α")
  if (
    /[A-Za-z\u0391-\u03C9\u0394]+_(?:\{[^}]+\}|[A-Za-z0-9\u0391-\u03C9\u4e00-\u9fff]{1,3})/.test(
      trimmed,
    )
  ) {
    return trimmed.replace(
      /(^|[^A-Za-z0-9_])([A-Za-z\u0391-\u03C9\u0394]+)_(\{[^}]+\}|[\u4e00-\u9fff](?:(?![与及或的为是在于等时处则即若当使被把从到比较占约均都更不])[\u4e00-\u9fff]){0,2}|[A-Za-z0-9\u0391-\u03C9]{1,3})(?![A-Za-z0-9_])/g,
      (_m, pre: string, base: string, sub: string) => {
        const inner = sub.startsWith("{") && sub.endsWith("}") ? sub.slice(1, -1) : sub;
        return /[\u4e00-\u9fff]/.test(inner)
          ? `${pre}$${base}_{\\text{${inner}}}$`
          : `${pre}$${base}_{${inner}}$`;
      },
    );
  }
  return trimmed;
}

function estimateLabelPx(raw: string): number {
  const clean = formatSvgMathLabel(raw);
  let px = 0;
  for (const ch of clean) {
    px += /[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/.test(ch) ? 14 : 8.5;
  }
  return Math.ceil(px);
}

export function CausalDependencyTree({
  spec,
  titleOverride,
  subtitleOverride,
  onPinHighlight,
  anchorId,
  isPulsed = false,
}: CausalDependencyTreeProps) {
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

    const leftRight = spec.orientation === "left_right";
    // Plain vertical branches need only their node bounds in the split view.
    // Keep room for edge captions and for the horizontal lecture layout.
    const compactTree = !leftRight && !edges.some(
      (edge) => edge.edge_latex?.trim() || edge.edge_label_zh?.trim(),
    );
    const gapX = leftRight ? 96 : 24;
    const gapY = leftRight ? 26 : compactTree ? 44 : 72;
    const padX = compactTree ? 8 : 24;
    const padY = 24;

    // Dynamically size each node box so formulas like "函数增量 $f(b) - f(a)$"
    // or long fractions never truncate or clip.
    const nodeDims = new Map<string, { w: number; h: number; primary: string; secondary: string }>();
    for (const node of nodes) {
      const primary = (node.label_zh || node.symbol_latex || node.id).trim();
      const symClean = formatSvgMathLabel(node.symbol_latex || "");
      const lblClean = formatSvgMathLabel(node.label_zh || "");
      const hasDistinctSymbol =
        Boolean(node.symbol_latex) &&
        Boolean(node.label_zh) &&
        symClean !== lblClean &&
        !lblClean.includes(symClean);
      const displayPrimary = hasDistinctSymbol ? node.symbol_latex : primary;
      const displaySecondary = hasDistinctSymbol ? node.label_zh || "" : "";

      const primaryPx = estimateLabelPx(displayPrimary);
      const secondaryPx = displaySecondary ? estimateLabelPx(displaySecondary) : 0;
      const contentPx = Math.max(primaryPx, secondaryPx);
      const w = Math.min(280, Math.max(152, contentPx + 36));
      const wrapsPrimary = contentPx + 36 > 280;
      const hasTallMath = /\\(?:d?frac|sum|int|prod)\b/.test(displayPrimary) || /\\(?:d?frac|sum|int|prod)\b/.test(displaySecondary);
      const tallBonus = hasTallMath ? 14 : 0;
      const h = (displaySecondary ? (wrapsPrimary ? 82 : 66) : wrapsPrimary ? 72 : 52) + tallBonus;
      nodeDims.set(node.id, { w, h, primary: displayPrimary, secondary: displaySecondary });
    }

    const levelWidths = levels.map((lvl) => {
      const row = byLevel.get(lvl) ?? [];
      if (leftRight) {
        return Math.max(152, ...row.map((n) => nodeDims.get(n.id)?.w ?? 160));
      }
      return (
        row.reduce((sum, n) => sum + (nodeDims.get(n.id)?.w ?? 160), 0) +
        Math.max(0, row.length - 1) * gapX
      );
    });

    const levelHeights = levels.map((lvl) => {
      const row = byLevel.get(lvl) ?? [];
      if (leftRight) {
        return (
          row.reduce((sum, n) => sum + (nodeDims.get(n.id)?.h ?? 52), 0) +
          Math.max(0, row.length - 1) * gapY
        );
      }
      return Math.max(52, ...row.map((n) => nodeDims.get(n.id)?.h ?? 52));
    });

    const w = leftRight
      ? Math.max(
          540,
          padX * 2 +
            levelWidths.reduce((a, b) => a + b, 0) +
            Math.max(0, levels.length - 1) * gapX,
        )
      : Math.max(compactTree ? 220 : 540, padX * 2 + Math.max(0, ...levelWidths));

    const h = leftRight
      ? Math.max(220, padY * 2 + Math.max(0, ...levelHeights))
      : Math.max(
          220,
          padY * 2 +
            levelHeights.reduce((a, b) => a + b, 0) +
            Math.max(0, levels.length - 1) * gapY,
        );

    const coords = new Map<
      string,
      {
        x: number;
        y: number;
        w: number;
        h: number;
        cx: number;
        cy: number;
        primary: string;
        secondary: string;
        node: (typeof nodes)[number];
      }
    >();

    if (leftRight) {
      let colX = padX;
      levels.forEach((lvl, li) => {
        const row = byLevel.get(lvl) ?? [];
        const colW = levelWidths[li] ?? 160;
        const totalH = levelHeights[li] ?? 52;
        let curY = (h - totalH) / 2;
        row.forEach((node) => {
          const dim = nodeDims.get(node.id) ?? {
            w: 160,
            h: 52,
            primary: node.id,
            secondary: "",
          };
          const x = colX + (colW - dim.w) / 2;
          const y = curY;
          coords.set(node.id, {
            x,
            y,
            w: dim.w,
            h: dim.h,
            cx: x + dim.w / 2,
            cy: y + dim.h / 2,
            primary: dim.primary,
            secondary: dim.secondary,
            node,
          });
          curY += dim.h + gapY;
        });
        colX += colW + gapX;
      });
    } else {
      let rowY = padY;
      levels.forEach((lvl, li) => {
        const row = byLevel.get(lvl) ?? [];
        const rowH = levelHeights[li] ?? 52;
        const totalW = levelWidths[li] ?? 160;
        let curX = (w - totalW) / 2;
        row.forEach((node) => {
          const dim = nodeDims.get(node.id) ?? {
            w: 160,
            h: 52,
            primary: node.id,
            secondary: "",
          };
          const x = curX;
          const y = rowY + (rowH - dim.h) / 2;
          coords.set(node.id, {
            x,
            y,
            w: dim.w,
            h: dim.h,
            cx: x + dim.w / 2,
            cy: y + dim.h / 2,
            primary: dim.primary,
            secondary: dim.secondary,
            node,
          });
          curX += dim.w + gapX;
        });
        rowY += rowH + gapY;
      });
    }

    const positioned = Array.from(coords.values());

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
        const x1 = leftRight ? src.x + src.w : src.cx;
        const y1 = leftRight ? src.cy : src.y + src.h;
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

  const buildExportSvgMarkup = (): string => {
    const edgesMarkup = edgesWithCoords
      .map(({ edge, path, mx, my }) => {
        const label = formatSvgMathLabel(edge.edge_latex || edge.edge_label_zh || "");
        const pillW = Math.max(48, estimateLabelPx(label) + 22);
        return `
          <g>
            <path d="${path}" fill="none" stroke="var(--border)" stroke-width="1.6" marker-end="url(#wb-causal-arrow)" />
            ${
              label
                ? `<rect x="${mx - pillW / 2}" y="${my - 12}" width="${pillW}" height="24" rx="6" fill="var(--card)" stroke="var(--border)" stroke-width="1" />
                   <text x="${mx}" y="${my + 4}" text-anchor="middle" font-size="12.5" font-family="var(--dt-font-ui)" fill="var(--foreground-secondary)">${formatSvgTspanMarkup(label)}</text>`
                : ""
            }
          </g>
        `;
      })
      .join("");

    const nodesMarkup = positionedNodes
      .map(({ x, y, w, h, primary, secondary, node }) => {
        const style = roleStyle(node.role);
        const titleLabel = formatSvgMathLabel(primary);
        const subLabel = secondary ? formatSvgMathLabel(secondary) : "";
        return `
          <g>
            <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="10" fill="var(--card)" stroke="${escapeXmlAttr(style.border)}" stroke-width="1.4" />
            <text x="${x + w / 2}" y="${subLabel ? y + h / 2 - 4 : y + h / 2 + 5}" text-anchor="middle" font-size="13" font-weight="600" font-family="var(--dt-font-serif)" fill="${escapeXmlAttr(style.ink)}">${formatSvgTspanMarkup(titleLabel)}</text>
            ${
              subLabel
                ? `<text x="${x + w / 2}" y="${y + h / 2 + 16}" text-anchor="middle" font-size="12" font-family="var(--dt-font-ui)" fill="var(--muted-foreground)">${formatSvgTspanMarkup(subLabel)}</text>`
                : ""
            }
          </g>
        `;
      })
      .join("");

    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${viewW} ${viewH}" fill="none">
      <defs>
        <marker id="wb-causal-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
          <path d="M 0 0 L 7 3.5 L 0 7 z" fill="var(--muted-foreground)" />
        </marker>
      </defs>
      <rect width="${viewW}" height="${viewH}" rx="12" fill="var(--background)" />
      ${edgesMarkup}
      ${nodesMarkup}
    </svg>`;
  };

  const handleExportSvg = () => {
    exportSvgMarkupAsSvg(buildExportSvgMarkup(), title);
  };

  const handleExportPng = async () => {
    if (exporting) return;
    setExporting(true);
    try {
      await exportSvgMarkupAsPng2x(buildExportSvgMarkup(), viewW, viewH, title);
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

      <div
        className="overflow-x-auto rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-2.5"
        role="img"
        aria-label={formatSvgMathLabel(title)}
      >
        <div
          className="relative mx-auto"
          style={{ width: `${viewW}px`, height: `${viewH}px` }}
        >
          <svg
            width={viewW}
            height={viewH}
            viewBox={`0 0 ${viewW} ${viewH}`}
            className="pointer-events-none absolute inset-0 block"
            aria-hidden="true"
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

            {edgesWithCoords.map(({ edge, idx, path, highlighted }) => {
              const dimmed = hoveredNodeId !== null && !highlighted;
              return (
                <path
                  key={`${edge.from}-${edge.to}-${idx}`}
                  d={path}
                  fill="none"
                  opacity={dimmed ? 0.35 : 1}
                  stroke={highlighted ? "var(--primary)" : "var(--border)"}
                  strokeWidth={highlighted ? 2.4 : 1.6}
                  markerEnd={
                    highlighted ? "url(#wb-causal-arrow-active)" : "url(#wb-causal-arrow)"
                  }
                />
              );
            })}
          </svg>

          {edgesWithCoords.map(({ edge, idx, mx, my, highlighted }) => {
            const rawEdgeLabel = (edge.edge_latex || edge.edge_label_zh || "").trim();
            if (!rawEdgeLabel) return null;
            const dimmed = hoveredNodeId !== null && !highlighted;
            return (
              <div
                key={`edge-lbl-${edge.from}-${edge.to}-${idx}`}
                style={{
                  left: `${mx}px`,
                  top: `${my}px`,
                  opacity: dimmed ? 0.35 : 1,
                  borderColor: highlighted ? "var(--primary)" : "var(--border)",
                  color: highlighted ? "var(--primary)" : "var(--foreground-secondary)",
                }}
                className="pointer-events-none absolute -translate-x-1/2 -translate-y-1/2 rounded-[var(--dt-radius-sm)] border bg-[var(--card)] px-2 py-0.5 text-center text-[12px] leading-[16px] whitespace-nowrap"
              >
                <InlineMathText text={toCardMathText(rawEdgeLabel)} inlineDisplayMath />
              </div>
            );
          })}

          {positionedNodes.map(({ x, y, w, h, primary, secondary, node }) => {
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
            return (
              <div
                key={node.id}
                data-testid={`wb-causal-node-${node.id}`}
                onMouseEnter={() => setHoveredNodeId(node.id)}
                onMouseLeave={() => setHoveredNodeId(null)}
                style={{
                  left: `${x}px`,
                  top: `${y}px`,
                  width: `${w}px`,
                  minHeight: `${h}px`,
                  opacity: dimmed ? 0.45 : 1,
                  backgroundColor: isActive ? style.wash : "var(--card)",
                  borderColor: isActive ? style.border : "var(--border)",
                }}
                className="absolute flex cursor-pointer flex-col items-center justify-center rounded-[10px] border px-3 py-1.5 text-center transition-colors"
              >
                <div
                  style={{ color: style.ink }}
                  className="text-[13px] font-semibold leading-[19px] break-words"
                >
                  <InlineMathText text={toCardMathText(primary)} inlineDisplayMath />
                </div>
                {secondary ? (
                  <div className="mt-0.5 text-[12px] leading-[16px] text-[var(--muted-foreground)] break-words">
                    <InlineMathText text={toCardMathText(secondary)} inlineDisplayMath />
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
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
