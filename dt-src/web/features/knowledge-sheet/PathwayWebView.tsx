"use client";

import { useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { FigurePickerPopover } from "./FigurePickerPopover";
import { InlineMathFormula } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import { computePathwaySugiyamaLayout, type PathwaySize } from "./pathwayLayout";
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
  isRedundantRootTitle,
  publicSheetTitle,
  type SheetInteractionContext,
} from "./sheet-shared";
import type { KnowledgeSheetPage, SheetEdge, SheetNode } from "./types";

function useGraphMeasurements(page: KnowledgeSheetPage) {
  const canvas = useRef<HTMLDivElement>(null);
  const [boxes, setBoxes] = useState<{
    page: KnowledgeSheetPage;
    measuredNodes: Map<string, PathwaySize>;
    measuredLabels: Map<string, PathwaySize>;
    signature: string;
  }>();
  useLayoutEffect(() => {
    const root = canvas.current;
    if (!root) return;
    let active = true;
    function measure() {
      if (!active || !root) return;
      const measuredNodes = new Map<string, PathwaySize>();
      const measuredLabels = new Map<string, PathwaySize>();
      for (const item of Array.from(root.children)) {
        if (!(item instanceof HTMLElement) || !item.offsetHeight) continue;
        const id = item.dataset.edgeLabel || item.dataset.nodeId;
        if (!id) continue;
        // offset sizes exclude preview zoom. Long unbreakable KaTeX can be
        // wider than its containing block, including inside an overflow rail.
        let width = item.offsetWidth;
        for (const formula of item.querySelectorAll<HTMLElement>(".katex, .ks-formula-item")) {
          width = Math.max(width, Math.max(formula.offsetWidth, formula.scrollWidth) + 46);
        }
        (item.dataset.edgeLabel ? measuredLabels : measuredNodes).set(id, {
          width, height: item.offsetHeight,
        });
      }
      const signature = JSON.stringify([[...measuredNodes], [...measuredLabels]]);
      setBoxes(old => old?.page === page && old.signature === signature
        ? old : { page, measuredNodes, measuredLabels, signature });
    }
    measure();
    void document.fonts?.ready.then(measure);
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    for (const item of Array.from(root.children)) {
      if (item instanceof HTMLElement) observer?.observe(item);
    }
    return () => { active = false; observer?.disconnect(); };
  }, [page]);
  return { canvas, sizes: boxes?.page === page ? boxes : undefined };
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
  const markerBackEndId = `ks-pw-arrow-back-${safeUid}`;
  const markerStartId = `ks-pw-arrow-rev-${safeUid}`;
  const markerBackStartId = `ks-pw-arrow-back-rev-${safeUid}`;

  const direction = page.layoutConfig?.direction === "TB" ? "TB" : "LR";
  const { canvas, sizes } = useGraphMeasurements(page);
  const { rootNode, visibleNodes, layout, edgeById } = useMemo(() => {
    const root = page.nodes.find((n) => n.tier === "root") ?? null;
    const filtered = page.nodes.filter(
      (n) => !ctx.userOverrides?.nodes?.[n.id]?.hidden,
    );
    const nonRoot = filtered.filter((n) => n.tier !== "root");
    const hidden = new Set(page.nodes.filter(n => ctx.userOverrides?.nodes?.[n.id]?.hidden).map(n => n.id));
    const computed = computePathwaySugiyamaLayout(filtered,
      page.edges.filter(e => !hidden.has(e.source) && !hidden.has(e.target)), {
        direction, measuredNodes: sizes?.measuredNodes, measuredLabels: sizes?.measuredLabels,
      });
    const eMap = new Map<string, SheetEdge>(page.edges.map((e) => [e.id, e]));
    return {
      rootNode: root,
      visibleNodes: nonRoot.length > 0 ? nonRoot : filtered,
      layout: computed,
      edgeById: eMap,
    };
  }, [page.nodes, page.edges, direction, ctx.userOverrides, sizes]);

  const directedPairs = useMemo(() => {
    const pairs = new Set<string>();
    for (const le of layout.edges) {
      if (le.source !== le.target) {
        pairs.add(`${le.source}::${le.target}`);
      }
    }
    return pairs;
  }, [layout.edges]);

  const canvasStyle = {
    width: `${layout.width}px`,
    height: `${layout.height}px`,
  } as CSSProperties;

  const showRootBar = Boolean(
    rootNode && !isRedundantRootTitle(rootNode.title, page.title),
  );

  return (
    <div
      className="ks-archetype-pathway"
      data-testid="ks-archetype-pathway-web"
      data-node-id={!showRootBar ? rootNode?.id : undefined}
    >
      {showRootBar && rootNode ? (
        <div className="ks-pathway-root-bar" data-node-id={rootNode.id}>
          <span className="ks-pathway-root-badge">
            {t("knowledgeSheet.pathwayWebTag", { defaultValue: "转化路径网" })}
          </span>
          <span className="ks-pathway-root-title">
            <InlineMathFormula text={publicSheetTitle(rootNode.title)} />
          </span>
        </div>
      ) : null}
      <div className="ks-pathway-key">
        <span>{t("knowledgeSheet.forwardRoute", { defaultValue: "转化方向" })}</span>
        <span>{t("knowledgeSheet.returnRoute", { defaultValue: "回返路径" })}</span>
      </div>
      {layout.brokenEdges.length > 0 && (
        <p className="ks-pathway-warning" role="status">
          {t("knowledgeSheet.brokenRoute", {
            count: layout.brokenEdges.length,
            defaultValue: "{{count}} 条路径缺少起点或终点，请核对原文。",
          })}
        </p>
      )}
      <div className="ks-pathway-scroll">
        <div className="ks-pathway-canvas" ref={canvas} style={canvasStyle}
          data-measured={sizes ? "true" : "false"}>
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
                id={markerBackEndId}
                markerWidth="8"
                markerHeight="8"
                refX="7"
                refY="4"
                orient="auto"
                markerUnits="strokeWidth"
              >
                <path d="M 0 1 L 7 4 L 0 7 z" fill="var(--ks-svg-accent)" />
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
                <path d="M 7 1 L 0 4 L 7 7 z" fill="var(--ks-svg-stroke)" />
              </marker>
              <marker
                id={markerBackStartId}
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
              const hasExplicitReverse =
                le.source !== le.target &&
                directedPairs.has(`${le.target}::${le.source}`);
              const isBi = Boolean(rawEdge?.bidirectional) && !hasExplicitReverse;
              return (
                <path
                  data-route={le.id}
                  key={le.id}
                  d={le.pathD}
                  fill="none"
                  className={`ks-pathway-edge-path ${isDashed ? "is-dashed" : ""} ${
                    le.isBackEdge ? "is-back-edge" : ""
                  }`}
                  stroke={isDashed ? "var(--ks-svg-accent)" : "var(--ks-svg-stroke)"}
                  strokeWidth={le.isBackEdge ? 2.1 : 1.75}
                  strokeDasharray={isDashed ? "7 4.5" : undefined}
                  markerEnd={`url(#${isDashed ? markerBackEndId : markerEndId})`}
                  markerStart={
                    isBi
                      ? `url(#${isDashed ? markerBackStartId : markerStartId})`
                      : undefined
                  }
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
              maxWidth: `${Math.max(340, le.labelWidth)}px`,
            } as CSSProperties;
            return (
              <div
                key={`lbl-${le.id}`}
                className="ks-pathway-edge-label"
                data-edge-label={le.id}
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
                    isPrintMode={ctx.isPrintMode}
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
                      compact
                      nodeId={node.id}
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
