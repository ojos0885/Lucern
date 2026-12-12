"use client";

import { useId, useMemo, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { FigurePickerPopover } from "./FigurePickerPopover";
import { InlineMathFormula } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import { computePathwaySugiyamaLayout } from "./pathwayLayout";
import {
  CramCollapsedPill,
  EdgeConditionCapsule,
  FooterModuleBox,
  FormulaFlow,
  FsrsHeatChip,
  InlineEditableText,
  MicroExampleCard,
  NodeCoCreationActions,
  NodeCustomNoteRow,
  NodeMetaBadges,
  ProtectedAiSuggestionPill,
  RedlinePill,
  SmallMultiplesRows,
  SourceAnchorChips,
  type SheetInteractionContext,
} from "./sheet-shared";
import type { KnowledgeSheetPage, SheetEdge, SheetNode } from "./types";

function estimateSpeciesBoxSize(nodes: SheetNode[]): { width: number; height: number } {
  let maxH = 128;
  for (const n of nodes) {
    if (n.tier === "root") continue;
    let h = 84;
    if (n.subtitle) h += 18;
    if (n.formulas?.length) h += 32;
    if (n.redline) h += 28;
    if (n.slots) {
      const slotLines =
        (n.slots.features?.length ?? 0) +
        (n.slots.laws?.length ?? 0) +
        (n.slots.corollaries?.length ?? 0) +
        (n.slots.specialCases?.length ?? 0) +
        (n.slots.applications?.length ?? 0);
      h += Math.min(4, slotLines) * 20;
    }
    if (n.microExample) h += 76;
    if (n.figureCrop) h += 84;
    if (n.examTags?.length) h += 20;
    if (h > maxH) maxH = h;
  }
  return {
    width: 228,
    height: Math.min(420, maxH),
  };
}

export interface PathwayWebViewProps {
  page: KnowledgeSheetPage;
  ctx: SheetInteractionContext;
}

export function PathwayWebView({ page, ctx }: PathwayWebViewProps) {
  const { t } = useTranslation();
  const rawUid = useId();
  const safeUid = rawUid.replace(/[^A-Za-z0-9_-]/g, "");
  const markerEndId = `ks-pw-arrow-${safeUid}`;
  const markerStartId = `ks-pw-arrow-rev-${safeUid}`;

  const direction = page.layoutConfig?.direction === "TB" ? "TB" : "LR";

  const { rootNode, visibleNodes, layout, edgeById } = useMemo(() => {
    const root = page.nodes.find((n) => n.tier === "root") ?? null;
    const filtered = page.nodes.filter(
      (n) => !ctx.userOverrides?.nodes?.[n.id]?.hidden,
    );
    const nonRoot = filtered.filter((n) => n.tier !== "root");
    const box = estimateSpeciesBoxSize(nonRoot);
    const computed = computePathwaySugiyamaLayout(filtered, page.edges, {
      direction,
      nodeWidth: box.width,
      nodeHeight: box.height,
      layerGap: 112,
      nodeGap: 38,
    });
    const eMap = new Map<string, SheetEdge>(page.edges.map((e) => [e.id, e]));
    return {
      rootNode: root,
      visibleNodes: nonRoot.length > 0 ? nonRoot : filtered,
      layout: computed,
      edgeById: eMap,
    };
  }, [page.nodes, page.edges, direction, ctx.userOverrides]);

  const canvasStyle = {
    width: `${layout.width}px`,
    height: `${layout.height}px`,
  } as CSSProperties;

  return (
    <div className="ks-archetype-pathway" data-testid="ks-archetype-pathway-web">
      {rootNode ? (
        <div className="ks-pathway-root-bar" data-node-id={rootNode.id}>
          <span className="ks-pathway-root-badge">
            {t("knowledgeSheet.pathwayWebTag", { defaultValue: "转化路径网" })}
          </span>
          <span className="ks-pathway-root-title">
            <InlineMathFormula text={rootNode.title} />
          </span>
          {page.coreThesis ? (
            <span className="ks-pathway-root-thesis">
              <InlineMathFormula text={page.coreThesis} />
            </span>
          ) : null}
        </div>
      ) : null}

      <div className="ks-pathway-scroll">
        <div className="ks-pathway-canvas" style={canvasStyle}>
          <svg
            className="ks-pathway-svg"
            width={layout.width}
            height={layout.height}
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            aria-hidden="true"
          >
            <defs>
              <marker
                id={markerEndId}
                markerWidth="8"
                markerHeight="8"
                refX="7"
                refY="4"
                orient="auto"
                markerUnits="strokeWidth"
              >
                <path d="M 0 1 L 7 4 L 0 7 z" fill="var(--ks-svg-stroke)" />
              </marker>
              <marker
                id={markerStartId}
                markerWidth="8"
                markerHeight="8"
                refX="1"
                refY="4"
                orient="auto"
                markerUnits="strokeWidth"
              >
                <path d="M 7 1 L 0 4 L 7 7 z" fill="var(--ks-svg-accent)" />
              </marker>
            </defs>

            {layout.edges.map((le) => {
              const rawEdge = edgeById.get(le.id);
              const isDashed =
                le.isBackEdge || rawEdge?.kind === "cross_link";
              const isBi = Boolean(rawEdge?.bidirectional);
              return (
                <path
                  key={le.id}
                  d={le.pathD}
                  fill="none"
                  className={`ks-pathway-edge-path ${isDashed ? "is-dashed" : ""} ${
                    le.isBackEdge ? "is-back-edge" : ""
                  }`}
                  stroke={isDashed ? "var(--ks-svg-accent)" : "var(--ks-svg-stroke)"}
                  strokeWidth="1.6"
                  strokeDasharray={isDashed ? "5 4" : undefined}
                  markerEnd={`url(#${markerEndId})`}
                  markerStart={isBi ? `url(#${markerStartId})` : undefined}
                />
              );
            })}
          </svg>

          {layout.edges.map((le) => {
            const rawEdge = edgeById.get(le.id);
            if (!rawEdge) return null;
            if (!rawEdge.conditionLabel && !rawEdge.conditionLatex) return null;
            const posStyle = {
              left: `${le.labelPos.x}px`,
              top: `${le.labelPos.y}px`,
            } as CSSProperties;
            return (
              <div
                key={`lbl-${le.id}`}
                className="ks-pathway-edge-label"
                style={posStyle}
              >
                <EdgeConditionCapsule
                  edge={rawEdge}
                  ctx={ctx}
                  tone={le.isBackEdge ? "branch" : "neutral"}
                />
              </div>
            );
          })}

          {visibleNodes.map((node) => {
            const pos = layout.nodes.get(node.id);
            if (!pos) return null;

            const heat = node.fsrsMetrics?.heatTier;
            const nodeStyle = {
              left: `${pos.x}px`,
              top: `${pos.y}px`,
              width: `${pos.width}px`,
              minHeight: `${pos.height}px`,
            } as CSSProperties;

            if (
              ctx.cramActive &&
              heat === "mastered" &&
              !ctx.expandedMasteredIds?.has(node.id)
            ) {
              return (
                <div
                  key={node.id}
                  className="ks-pathway-node ks-is-cram-collapsed"
                  style={nodeStyle}
                  data-min-zoom={node.zoomLevel}
                  data-heat="mastered"
                  data-node-id={node.id}
                >
                  <CramCollapsedPill
                    nodeId={node.id}
                    title={node.title}
                    metrics={node.fsrsMetrics}
                    onExpand={(id) => ctx.onToggleMasteredNode?.(id)}
                  />
                </div>
              );
            }

            const isCramCritical = Boolean(ctx.cramActive && heat === "critical");
            const defaultLocator =
              node.sourceAnchors?.find(
                (a) => typeof a.locator === "number" && a.locator >= 1,
              )?.locator ?? null;
            const isInteractiveFigure = Boolean(
              ctx.materialId && ctx.onSelectFigure && ctx.onOpenManualCrop,
            );
            const showFig =
              Boolean(node.figureCrop) ||
              (isInteractiveFigure &&
                typeof defaultLocator === "number" &&
                defaultLocator >= 1);

            return (
              <article
                key={node.id}
                className={`ks-pathway-node ${isCramCritical ? "is-cram-critical" : ""}`}
                style={nodeStyle}
                data-min-zoom={node.zoomLevel}
                data-heat={heat ?? "unreviewed"}
                data-cram-critical={isCramCritical ? "true" : undefined}
                data-node-id={node.id}
              >
                <div className="ks-pathway-node-head">
                  <div className="ks-pathway-node-title">
                    <InlineEditableText
                      value={node.title}
                      editable={Boolean(ctx.onInlineEdit)}
                      testId={`ks-edit-title-${node.id}`}
                      ariaLabel={t("knowledgeSheet.editTitleAria", {
                        defaultValue: "双击编辑节点标题",
                      })}
                      onCommit={(nextVal) =>
                        ctx.onInlineEdit?.(node.id, { titleOverride: nextVal })
                      }
                    >
                      <InlineMathFormula text={node.title} />
                    </InlineEditableText>
                  </div>
                  <div className="ks-pathway-node-actions">
                    <SourceAnchorChips
                      anchors={node.sourceAnchors}
                      onJumpToLocator={ctx.onJumpToLocator}
                    />
                    <NodeCoCreationActions pageId={page.pageId} node={node} ctx={ctx} />
                  </div>
                </div>

                <div className="ks-pathway-node-chips">
                  <FsrsHeatChip metrics={node.fsrsMetrics} />
                  <NodeMetaBadges node={node} />
                  {ctx.cramActive && heat === "mastered" && ctx.onToggleMasteredNode ? (
                    <button
                      type="button"
                      className="ks-mini-action"
                      onClick={() => ctx.onToggleMasteredNode?.(node.id)}
                    >
                      {t("knowledgeSheet.cramCollapseBtn", { defaultValue: "收起" })}
                    </button>
                  ) : null}
                </div>

                <ProtectedAiSuggestionPill nodeId={node.id} ctx={ctx} />

                {node.subtitle ? (
                  <div className="ks-concept-sub">
                    <InlineMathFormula text={node.subtitle} />
                  </div>
                ) : null}

                {node.formulas?.length ? (
                  <div data-min-zoom="L1">
                    <FormulaFlow formulas={node.formulas} ctx={ctx} />
                  </div>
                ) : null}

                <SmallMultiplesRows slots={node.slots} ctx={ctx} />

                {node.redline ? (
                  <RedlinePill nodeId={node.id} redline={node.redline} ctx={ctx} />
                ) : null}

                {node.microExample ? (
                  <MicroExampleCard
                    example={node.microExample}
                    nodeId={node.id}
                    figureCrop={node.figureCrop}
                    materialId={ctx.materialId}
                    eager={Boolean(ctx.isPrintMode)}
                  />
                ) : showFig ? (
                  <div className="ks-tier-fig-wrap" data-min-zoom="L3">
                    {isInteractiveFigure && ctx.materialId ? (
                      <FigurePickerPopover
                        materialId={ctx.materialId}
                        nodeId={node.id}
                        figureCrop={node.figureCrop}
                        defaultLocator={defaultLocator}
                        onSelectFigure={(fig) => ctx.onSelectFigure?.(node.id, fig)}
                        onOpenManualCrop={(loc) => ctx.onOpenManualCrop?.(node.id, loc)}
                      />
                    ) : (
                      <FigureCropRenderer
                        figureCrop={node.figureCrop}
                        materialId={ctx.materialId}
                        compact
                        eager={Boolean(ctx.isPrintMode)}
                      />
                    )}
                  </div>
                ) : null}

                <NodeCustomNoteRow nodeId={node.id} ctx={ctx} />
              </article>
            );
          })}
        </div>
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L2" />
      ) : null}
    </div>
  );
}
