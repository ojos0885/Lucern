"use client";

import { useMemo } from "react";
import { ArrowDown, ArrowRight, Clock, Link2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { FigurePickerPopover } from "./FigurePickerPopover";
import { InlineMathFormula } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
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
import type { ChronoLaneConfig, KnowledgeSheetPage, SheetEdge, SheetNode } from "./types";

export interface ChronoCausalLaneViewProps {
  page: KnowledgeSheetPage;
  ctx: SheetInteractionContext;
}

function years(text?: string): number[] {
  const matches = text?.normalize("NFKC").matchAll(/(?:公元前\s*)?(?<!\d)\d{3,4}(?!\d)(?:\s*(?:年|BCE?))?/gi);
  return Array.from(matches ?? [], ([raw]) => {
    const value = Number(raw.match(/\d+/)?.[0]);
    return /公元前|BC/i.test(raw) ? -value : value;
  });
}

// Explicit milestone dates take precedence. A lane range dates its endpoints
// only. Intermediate undated milestones retain their sequence, never a made-up year.
export function timelineColumns(lanes: ChronoLaneConfig[], groups: Map<string, SheetNode[]>) {
  const dates = new Map<string, number>();
  const positions = new Map<string, number>();
  const ordered = new Set<number>();
  let steps = 1;
  for (const lane of lanes) {
    const markers = years(lane.timeMarker);
    const events = groups.get(lane.laneId) ?? [];
    steps = Math.max(steps, events.length);
    events.forEach((node, i) => {
      const titleYear = node.title.match(/^(?:公元前\s*)?\d{3,4}\s*年|(?:^|\s)\d{3,4}(?=年)/)?.[0];
      const explicit = years(node.subtitle)[0] ?? years(titleYear)[0];
      const date = explicit ?? (markers.length === 1 ? markers[0] :
        markers.length === events.length ? markers[i] :
        i === 0 ? markers[0] : i === events.length - 1 ? markers.at(-1) : undefined);
      if (date !== undefined) {
        dates.set(node.id, date);
        ordered.add(date);
      }
    });
  }
  const ticks = [...ordered].sort((a, b) => a - b);
  const intervals = ticks.slice(1).map((tick, i) => tick - ticks[i]);
  const count = ticks.length || steps;
  for (const events of groups.values()) {
    events.forEach((event, i) => {
      const date = dates.get(event.id);
      positions.set(event.id, date != null ? ticks.indexOf(date) + 1 :
        1 + Math.round(i * (count - 1) / Math.max(1, events.length - 1)));
    });
  }
  return { dates, positions, count, ticks, uneven: new Set(intervals).size > 1 };
}
export function ChronoCausalLaneView({ page, ctx }: ChronoCausalLaneViewProps) {
  const { t } = useTranslation();
  const isTB = page.layoutConfig?.direction === "TB";

  const { rootNode, lanes, nodesByLane, causalEdgeLookup, crossLinksBySource } = useMemo(() => {
    const root = page.nodes.find((n) => n.tier === "root") ?? null;
    const rawLanes = page.layoutConfig?.lanes ?? [];
    const resolvedLanes: ChronoLaneConfig[] =
      rawLanes.length > 0
        ? rawLanes
        : [
            {
              laneId: "lane_default",
              label: t("knowledgeSheet.defaultChronoLaneLabel", {
                defaultValue: "主线演进",
              }),
              timeMarker: t("knowledgeSheet.defaultChronoTimeMarker", {
                defaultValue: "时间轴",
              }),
            },
          ];

    const laneIdSet = new Set(resolvedLanes.map((l) => l.laneId));
    const fallbackLaneId = resolvedLanes[0].laneId;
    const grouped = new Map<string, SheetNode[]>();
    for (const lane of resolvedLanes) {
      grouped.set(lane.laneId, []);
    }

    const sortedNonRoot = page.nodes
      .filter((n) => n.tier !== "root")
      .slice()
      .sort((a, b) => (a.orderIndex ?? 0) - (b.orderIndex ?? 0));

    const nodeLaneMap = new Map<string, string>();
    for (const node of sortedNonRoot) {
      const lid =
        node.laneId && laneIdSet.has(node.laneId) ? node.laneId : fallbackLaneId;
      nodeLaneMap.set(node.id, lid);
      grouped.get(lid)?.push(node);
    }

    const causalMap = new Map<string, SheetEdge>();
    const crossMap = new Map<string, Array<{ edge: SheetEdge; targetTitle: string; targetLaneLabel: string }>>();
    const nodeById = new Map(sortedNonRoot.map((n) => [n.id, n]));
    const laneLabelById = new Map(resolvedLanes.map((l) => [l.laneId, l.label]));

    for (const edge of page.edges) {
      if (edge.kind === "causal_next") {
        causalMap.set(`${edge.source}::${edge.target}`, edge);
      }
      const srcLane = nodeLaneMap.get(edge.source);
      const tgtLane = nodeLaneMap.get(edge.target);
      const tgtNode = nodeById.get(edge.target);
      if (
        tgtNode &&
        (edge.kind === "cross_link" || (srcLane && tgtLane && srcLane !== tgtLane))
      ) {
        const list = crossMap.get(edge.source) ?? [];
        list.push({
          edge,
          targetTitle: tgtNode.title,
          targetLaneLabel: (tgtLane && laneLabelById.get(tgtLane)) || "",
        });
        crossMap.set(edge.source, list);
      }
    }

    return {
      rootNode: root,
      lanes: resolvedLanes,
      nodesByLane: grouped,
      causalEdgeLookup: causalMap,
      crossLinksBySource: crossMap,
    };
  }, [page.nodes, page.edges, page.layoutConfig?.lanes, t]);
  const axis = useMemo(() => timelineColumns(lanes, nodesByLane), [lanes, nodesByLane]);

  const showRootBar = Boolean(
    rootNode && !isRedundantRootTitle(rootNode.title, page.title),
  );

  return (
    <div
      className={`ks-archetype-chrono ${isTB ? "is-tb" : "is-lr"}`}
      data-testid="ks-archetype-chrono-causal-lane"
      data-node-id={!showRootBar ? rootNode?.id : undefined}
    >
      {showRootBar && rootNode ? (
        <div className="ks-chrono-root-bar" data-node-id={rootNode.id}>
          <span className="ks-chrono-root-badge">
            <Clock size={11} aria-hidden="true" />
            <span>
              {t("knowledgeSheet.chronoLaneTag", { defaultValue: "时空因果泳道" })}
            </span>
          </span>
          <span className="ks-chrono-root-title">
            <InlineMathFormula text={publicSheetTitle(rootNode.title)} />
          </span>
        </div>
      ) : null}

      {(axis.ticks.length >= 2 || axis.uneven) && (
        <div className="ks-chrono-axis-bar">
          {axis.uneven ? (
            <div className="ks-time-scale">
              <Clock size={12} aria-hidden="true" />
              <span>{t("knowledgeSheet.timeNotToScale")}</span>
            </div>
          ) : null}
          {axis.ticks.length >= 2 ? (
            <div
              className="ks-chrono-axis-ruler"
              style={{ gridTemplateColumns: `repeat(${axis.count}, minmax(0, 1fr))` }}
              aria-hidden="true"
            >
              {axis.ticks.map((tick) => (
                <div key={tick} className="ks-chrono-axis-tick">
                  <span className="ks-chrono-axis-dot" />
                  <span className="ks-chrono-axis-year">{tick}</span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      )}
      <div className={`ks-lanes-container ${isTB ? "is-tb" : "is-lr"}`}>
        {lanes.map((lane) => {
          const milestones = (nodesByLane.get(lane.laneId) ?? []).filter(n => !ctx.userOverrides?.nodes?.[n.id]?.hidden);
          const groups = new Map<number, SheetNode[]>();
          for (const event of milestones) {
            const key = axis.positions.get(event.id) ?? 1;
            if (!groups.has(key)) groups.set(key, []);
            groups.get(key)!.push(event);
          }
          const columns = Array.from(groups.keys()).sort((a, b) => a - b);
          return (
            <section
              key={lane.laneId}
              className="ks-lane-column"
              data-lane-id={lane.laneId}
            >
              <header className="ks-lane-header">
                <div className="ks-lane-label">
                  <InlineMathFormula text={lane.label} />
                </div>
                {lane.timeMarker ? (
                  <span className="ks-lane-time-marker">
                    <Clock size={10} aria-hidden="true" />
                    <span>{lane.timeMarker}</span>
                  </span>
                ) : null}
              </header>

              <div className="ks-lane-track" style={{ gridTemplateColumns: `repeat(${axis.count}, minmax(0, 1fr))` }}>
                {columns.map((column, groupIndex) => {
                  const events = groups.get(column)!;
                  const span = (columns[groupIndex + 1] ?? axis.count + 1) - column;
                  const sharedDate =
                    events.length > 1 &&
                    axis.dates.get(events[0].id) !== undefined &&
                    events.every((ev) => axis.dates.get(ev.id) === axis.dates.get(events[0].id))
                      ? axis.dates.get(events[0].id)
                      : undefined;
                  return (
                    <div
                      key={column}
                      className={`ks-epoch${sharedDate !== undefined ? " has-shared-time" : ""}`}
                      data-time-column={column}
                      style={{ gridColumn: `${column} / span ${span}` }}
                    >
                      {sharedDate !== undefined ? (
                        <div className="ks-event-time ks-epoch-shared-time">
                          {sharedDate}
                        </div>
                      ) : null}
                      {events.map(node => {
                        const idx = milestones.indexOf(node);

                        const heat = node.fsrsMetrics?.heatTier;
                        const nextNode = milestones[idx + 1];
                        const causalEdge = nextNode
                          ? causalEdgeLookup.get(`${node.id}::${nextNode.id}`)
                          : undefined;
                        const crossLinks = crossLinksBySource.get(node.id) ?? [];

                        const isCramCollapsed = Boolean(
                          ctx.cramActive &&
                            heat === "mastered" &&
                            !ctx.expandedMasteredIds?.has(node.id),
                        );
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

                        const date = axis.dates.get(node.id);
                        return (
                          <div key={node.id} className="ks-milestone-step">
                            {sharedDate === undefined ? (
                              <div className="ks-event-time">
                                {date ?? t("knowledgeSheet.timeStep", { n: idx + 1 })}
                              </div>
                            ) : null}
                            {isCramCollapsed ? (
                              <div
                                className="ks-milestone-card ks-is-cram-collapsed"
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
                            ) : (
                              <article
                                className={`ks-milestone-card ${
                                  isCramCritical ? "is-cram-critical" : ""
                                }`}
                                data-min-zoom={node.zoomLevel}
                                data-heat={heat ?? "unreviewed"}
                                data-cram-critical={isCramCritical ? "true" : undefined}
                                data-node-id={node.id}
                              >
                                <div className="ks-milestone-head">
                                  <span className="ks-milestone-index">{idx + 1}</span>
                                  <div className="ks-milestone-title">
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
                                  <SourceAnchorChips
                                    compact
                                    anchors={node.sourceAnchors}
                                    onJumpToLocator={ctx.onJumpToLocator}
                                  />
                                  <NodeCoCreationActions pageId={page.pageId} node={node} ctx={ctx} />
                                </div>

                                <div className="ks-milestone-meta">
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

                                {crossLinks.length > 0 ? (
                                  <div className="ks-cross-lane-links" data-min-zoom="L2">
                                    {crossLinks.map(({ edge, targetTitle, targetLaneLabel }) => (
                                      <div key={edge.id} className="ks-cross-lane-badge">
                                        <Link2 size={10} aria-hidden="true" />
                                        <span>
                                          <InlineMathFormula
                                            text={
                                              targetLaneLabel
                                                ? `${targetLaneLabel} · ${targetTitle}`
                                                : targetTitle
                                            }
                                          />
                                        </span>
                                        <EdgeConditionCapsule edge={edge} ctx={ctx} tone="branch" />
                                      </div>
                                    ))}
                                  </div>
                                ) : null}

                                <NodeCustomNoteRow nodeId={node.id} ctx={ctx} />
                              </article>
                            )}

                            {nextNode ? (
                              <div className="ks-causal-connector" aria-label={t("knowledgeSheet.causalNextAria", { defaultValue: "因果演进连线" })}>
                                {isTB ? (
                                  <ArrowDown size={16} className="ks-causal-arrow" aria-hidden="true" />
                                ) : (
                                  <ArrowRight size={16} className="ks-causal-arrow" aria-hidden="true" />
                                )}
                                {causalEdge ? (
                                  <EdgeConditionCapsule edge={causalEdge} ctx={ctx} tone="neutral" />
                                ) : null}
                              </div>
                            ) : null}
                          </div>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L2" />
      ) : null}
    </div>
  );
}
