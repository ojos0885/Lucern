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

const NON_DATE_PREFIX_RE =
  /(?:第|p\.|pp\.|no\.|sec\.|art\.|§|\$|¥|£|€|#|http|https|tcp|udp|rfc|ieee|iso|sha-?|aes-?|utf-?|ip|port|端口|编号|代码|cpi|gdp|bmi)\s*$/i;
const NON_DATE_UNIT_RE =
  /^\s*(?:kJ|J|kcal|cal|mg|kg|g|μg|ug|mL|L|nm|μm|um|mm|cm|km|m(?!\w)|Hz|kHz|MHz|GHz|Pa|hPa|kPa|MPa|atm|bar|K(?!\w)|℃|°C|°F|V(?!\w)|mV|kV|A(?!\w)|mA|Ω|kΩ|W(?!\w)|kW|MW|ms|μs|ns|s(?!\w)|min|hr|KB|MB|GB|TB|px|pt|em|%|‰|mmHg|mol|mmol|bp|kb|Mb|Da|kDa|条|款|项|章|节|页|元|美元|万|亿|人|次|个|位|bits?|bytes?|fps|rpm|dpi|dB|年前|年后|年来|年内|年间|余年|多年)(?![A-Za-z0-9])/i;

const CHRONO_DATE_TOKEN_RE =
  /(?:公元前|前)\s*(\d{1,4})\s*年?(?![前后内间余多])|公元\s*(\d{1,4})\s*年?(?![前后内间余多])|(?:(?<![A-Za-z])(?:A\.?D\.?|C\.?E\.?)\s*(\d{1,4})(?!\d))|(?<!\d)(\d{1,4})\s*(?:[-–—~～]\s*(\d{1,4})\s*)?(B\.?C\.?E?\.?|C\.?E\.?|A\.?D\.?)(?![A-Za-z])|(?<!\d)(\d{3,4})\s*年(?![前后内间余多])|(?<!\d)(1\d{3}|20\d{2}|2100)(?!\d)/gi;

export function extractChronoYears(text?: string, requireExplicitMarker = false): number[] {
  if (!text) return [];
  const normalized = text.normalize("NFKC");
  const out: number[] = [];
  CHRONO_DATE_TOKEN_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = CHRONO_DATE_TOKEN_RE.exec(normalized)) !== null) {
    const start = match.index;
    const end = start + match[0].length;
    const prefix = normalized.slice(Math.max(0, start - 16), start);
    const suffix = normalized.slice(end, Math.min(normalized.length, end + 16));

    // Group 1: 公元前/前 X 年
    if (match[1]) {
      // Bare "前X" without "公元前" must end with "年" to avoid matching prose like "前100名"
      if (!match[0].startsWith("公元前") && !match[0].endsWith("年")) continue;
      if (NON_DATE_UNIT_RE.test(suffix)) continue;
      const val = Number(match[1]);
      if (val >= 1 && val <= 9999) out.push(-val);
      continue;
    }
    // Group 2: 公元 X 年
    if (match[2]) {
      if (NON_DATE_UNIT_RE.test(suffix)) continue;
      const val = Number(match[2]);
      if (val >= 1 && val <= 2100) out.push(val);
      continue;
    }
    // Group 3: AD 476 / CE 476
    if (match[3]) {
      const val = Number(match[3]);
      if (val >= 1 && val <= 2100) out.push(val);
      continue;
    }
    // Group 4 (+ optional Group 5) + Group 6: "221 BCE", "221-206 BCE", "476 CE", "49 BC"
    if (match[4] && match[6]) {
      const isBce = /^b/i.test(match[6]);
      const v1 = Number(match[4]);
      if (v1 >= 1 && (isBce ? v1 <= 9999 : v1 <= 2100)) {
        out.push(isBce ? -v1 : v1);
      }
      if (match[5]) {
        const v2 = Number(match[5]);
        if (v2 >= 1 && (isBce ? v2 <= 9999 : v2 <= 2100)) {
          out.push(isBce ? -v2 : v2);
        }
      }
      continue;
    }
    // Group 7: "1865年" / "476年" (not preceded by 第 or followed by duration like 年前/年间)
    if (match[7]) {
      if (/第\s*$/.test(prefix) || NON_DATE_UNIT_RE.test(suffix)) continue;
      const val = Number(match[7]);
      if (val >= 1 && val <= 2100) out.push(val);
      continue;
    }
    // Group 8: bare 4-digit calendar year 1000..2100 (e.g. "1687", "1687–1905")
    if (match[8] && !requireExplicitMarker) {
      if (NON_DATE_PREFIX_RE.test(prefix) || NON_DATE_UNIT_RE.test(suffix)) continue;
      const val = Number(match[8]);
      if (val >= 1000 && val <= 2100) out.push(val);
    }
  }
  return out;
}

function yearSpan(from: number, to: number): number {
  return from < 0 && to > 0 ? to - from - 1 : to - from;
}

export function formatChronoYear(
  year: number,
  t: (key: string, opts?: Record<string, unknown>) => string,
): string {
  if (year < 0) {
    return t("knowledgeSheet.yearBce", {
      year: Math.abs(year),
      defaultValue: `公元前${Math.abs(year)}年`,
    });
  }
  return String(year);
}

// Explicit milestone dates take precedence. A lane range dates its endpoints
// only. Intermediate undated milestones retain their sequence, never a made-up year.
export function timelineColumns(lanes: ChronoLaneConfig[], groups: Map<string, SheetNode[]>) {
  const dates = new Map<string, number>();
  const positions = new Map<string, number>();
  const ordered = new Set<number>();
  let steps = 1;
  for (const lane of lanes) {
    const markers = extractChronoYears(lane.timeMarker);
    const events = groups.get(lane.laneId) ?? [];
    steps = Math.max(steps, events.length);
    events.forEach((node, i) => {
      const explicit =
        extractChronoYears(node.subtitle)[0] ??
        extractChronoYears(node.title, true)[0];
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
  const intervals = ticks.slice(1).map((tick, i) => yearSpan(ticks[i], tick));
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

      <div className="ks-chrono-scroll">
        <div
          className="ks-chrono-scroll-inner"
          style={!ctx.isPrintMode && axis.count >= 7 ? { minWidth: `${axis.count * 168}px` } : undefined}
        >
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
                  <span className="ks-chrono-axis-year">{formatChronoYear(tick, t)}</span>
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
                          {formatChronoYear(sharedDate, t)}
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
                                {date !== undefined
                                  ? formatChronoYear(date, t)
                                  : t("knowledgeSheet.timeStep", { n: idx + 1 })}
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
        </div>
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L2" />
      ) : null}
    </div>
  );
}
