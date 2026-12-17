"use client";

import { useMemo } from "react";
import { ArrowRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { BraceSlot } from "./ElasticBrace";
import { FigurePickerPopover } from "./FigurePickerPopover";
import { InlineMathFormula, stripOuterMathDelimiters } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import {
  ClozeTarget,
  CramCollapsedPill,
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
  distillRootSpineTitle,
  isLatinDominantText,
  isRedundantRootTitle,
  publicSheetTitle,
  publicSubtitle,
  resolveOverviewJumpTarget,
  type SheetInteractionContext,
} from "./sheet-shared";
import type { KnowledgeSheetPage, SheetNode } from "./types";

function sortNodes(nodes: SheetNode[]): SheetNode[] {
  return [...nodes].sort((a, b) => (a.orderIndex ?? 0) - (b.orderIndex ?? 0));
}

function buildChildrenIndex(nodes: SheetNode[]): Map<string, SheetNode[]> {
  const map = new Map<string, SheetNode[]>();
  for (const node of nodes) {
    const key = node.parentId ?? "__root__";
    const list = map.get(key) ?? [];
    list.push(node);
    map.set(key, list);
  }
  for (const [k, list] of map.entries()) {
    map.set(k, sortNodes(list));
  }
  return map;
}

function NestedLawItem({
  node,
  childrenMap,
  ctx,
}: {
  node: SheetNode;
  childrenMap: Map<string, SheetNode[]>;
  ctx: SheetInteractionContext;
}) {
  const { t } = useTranslation();
  const grandChildren = childrenMap.get(node.id) ?? [];

  if (grandChildren.length > 0) {
    return (
      <div
        className="ks-brace-node ks-depth-3"
        data-brace-group=""
        data-brace-level="3"
        data-min-zoom={node.zoomLevel}
        data-node-id={node.id}
      >
        <div className="ks-brace-label-col">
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
            <span className="ks-slot-head">
              <InlineMathFormula text={node.title} />
            </span>
          </InlineEditableText>
        </div>
        <BraceSlot level={3} />
        <div className="ks-brace-children ks-children-l4" data-brace-children="">
          {grandChildren.map((gc) => (
            <NestedLeafRow key={gc.id} node={gc} ctx={ctx} />
          ))}
        </div>
      </div>
    );
  }

  return <NestedLeafRow node={node} ctx={ctx} fallbackTag={t("knowledgeSheet.slotLaws", { defaultValue: "规律：" })} />;
}

function NestedLeafRow({
  node,
  ctx,
  fallbackTag,
}: {
  node: SheetNode;
  ctx: SheetInteractionContext;
  fallbackTag?: string;
}) {
  const hasFormulas = Boolean(node.formulas?.length);
  const slotTexts = [
    ...(node.slots?.features ?? []),
    ...(node.slots?.laws ?? []),
    ...(node.slots?.corollaries ?? []),
    ...(node.slots?.specialCases ?? []),
    ...(node.slots?.applications ?? []),
  ];

  if (!hasFormulas && slotTexts.length === 0 && !node.redline) {
    return (
      <div className="ks-slot-row" data-min-zoom={node.zoomLevel} data-node-id={node.id}>
        <span className="ks-slot-tag">
          <InlineMathFormula text={node.title || fallbackTag || ""} />
        </span>
        <div className="ks-slot-content">
          {node.subtitle ? <InlineMathFormula text={publicSubtitle(node.subtitle)} /> : null}
        </div>
      </div>
    );
  }

  return (
    <div className="ks-slot-row" data-min-zoom={node.zoomLevel} data-node-id={node.id}>
      <span className="ks-slot-tag">
        <InlineMathFormula text={`${node.title}：`} />
      </span>
      <div className="ks-slot-content">
        {hasFormulas ? <FormulaFlow formulas={node.formulas!} ctx={ctx} /> : null}
        {slotTexts.map((txt, idx) => (
          <div key={idx} className={slotTexts.length > 1 ? "ks-slot-line" : undefined}>
            <InlineMathFormula text={txt} />
          </div>
        ))}
        {node.redline ? (
          <RedlinePill nodeId={node.id} redline={node.redline} ctx={ctx} minZoom={node.zoomLevel} />
        ) : null}
      </div>
    </div>
  );
}

function ConceptBranch({
  pageId,
  concept,
  childrenMap,
  ctx,
}: {
  pageId: string;
  concept: SheetNode;
  childrenMap: Map<string, SheetNode[]>;
  ctx: SheetInteractionContext;
}) {
  const { t } = useTranslation();
  const nestedChildren = childrenMap.get(concept.id) ?? [];
  const hasFeatures = Boolean(concept.slots?.features?.length);
  const anchorsOnFeatures = hasFeatures ? concept.sourceAnchors : undefined;
  const anchorsOnFallback = !hasFeatures ? concept.sourceAnchors : undefined;
  const heat = concept.fsrsMetrics?.heatTier;
  const defaultLocator =
    concept.sourceAnchors?.find(
      (a) => typeof a.locator === "number" && a.locator >= 1,
    )?.locator ?? null;

  if (ctx.userOverrides?.nodes?.[concept.id]?.hidden) {
    return null;
  }

  if (
    ctx.cramActive &&
    heat === "mastered" &&
    !ctx.expandedMasteredIds?.has(concept.id)
  ) {
    return (
      <div
        className="ks-l2-branch ks-is-cram-collapsed"
        data-min-zoom={concept.zoomLevel}
        data-heat="mastered"
        data-node-id={concept.id}
      >
        <CramCollapsedPill
          nodeId={concept.id}
          title={concept.title}
          metrics={concept.fsrsMetrics}
          isPrintMode={ctx.isPrintMode}
          onExpand={(id) => ctx.onToggleMasteredNode?.(id)}
        />
      </div>
    );
  }

  const isCramCritical = Boolean(ctx.cramActive && heat === "critical");
  const isInteractiveFigure = Boolean(
    ctx.materialId && ctx.onSelectFigure && ctx.onOpenManualCrop,
  );
  const showFigCol =
    Boolean(concept.figureCrop) ||
    (isInteractiveFigure && typeof defaultLocator === "number" && defaultLocator >= 1);

  const condLines = concept.conditionBadge?.lines?.length
    ? concept.conditionBadge.lines
    : concept.conditionBadge?.latex
      ? [`$${stripOuterMathDelimiters(concept.conditionBadge.latex)}$`]
      : [];
  const jumpTarget = resolveOverviewJumpTarget(concept, ctx.knownPageIds);

  return (
    <div
      className={`ks-l2-branch ${isCramCritical ? "is-cram-critical" : ""}`}
      data-min-zoom={concept.zoomLevel}
      data-heat={heat ?? "unreviewed"}
      data-cram-critical={isCramCritical ? "true" : undefined}
      data-node-id={concept.id}
    >
      <div className="ks-brace-node ks-depth-2" data-brace-group="" data-brace-level="2">
        <div className="ks-brace-label-col">
          <div className="ks-concept-title">
            <InlineEditableText
              value={concept.title}
              editable={Boolean(ctx.onInlineEdit)}
              testId={`ks-edit-title-${concept.id}`}
              ariaLabel={t("knowledgeSheet.editTitleAria", {
                defaultValue: "双击编辑节点标题",
              })}
              onCommit={(nextVal) =>
                ctx.onInlineEdit?.(concept.id, { titleOverride: nextVal })
              }
            >
              <span>
                <InlineMathFormula text={concept.title} />
              </span>
            </InlineEditableText>
            {anchorsOnFallback && !concept.formulas?.length ? (
              <div className="ks-concept-anchor-row">
                <SourceAnchorChips
                  compact
                  nodeId={concept.id}
                  anchors={anchorsOnFallback}
                  onJumpToLocator={ctx.onJumpToLocator}
                />
              </div>
            ) : null}
          </div>
          {concept.subtitle ? (
            <div className="ks-concept-sub">
              <InlineMathFormula text={publicSubtitle(concept.subtitle)} />
            </div>
          ) : null}
          {condLines.length > 0 ? (
            <div className="ks-condition-badge">
              <ClozeTarget
                id={`${concept.id}_cond`}
                kind="redline"
                clozeMode={ctx.clozeMode}
                clozeable={concept.conditionBadge?.clozeable}
                revealedIds={ctx.revealedClozeIds}
                onToggle={ctx.onToggleCloze}
                hintText={t("knowledgeSheet.clozeHintCondition", {
                  defaultValue: "点击回忆判据",
                })}
                printHintText={t("knowledgeSheet.clozePrintCondition", {
                  defaultValue: "填空 · 判据",
                })}
              >
                <div>
                  {condLines.map((line, idx) => (
                    <div key={idx}>
                      <InlineMathFormula text={line} />
                    </div>
                  ))}
                </div>
              </ClozeTarget>
            </div>
          ) : null}
          <FsrsHeatChip metrics={concept.fsrsMetrics} />
          <NodeMetaBadges node={concept} />
          <NodeCoCreationActions pageId={pageId} node={concept} ctx={ctx} />
          {ctx.cramActive && heat === "mastered" && ctx.onToggleMasteredNode ? (
            <button
              type="button"
              className="ks-mini-action"
              data-testid={`ks-cram-collapse-${concept.id}`}
              onClick={() => ctx.onToggleMasteredNode?.(concept.id)}
            >
              {t("knowledgeSheet.cramCollapseBtn", { defaultValue: "收起" })}
            </button>
          ) : null}
        </div>

        <BraceSlot level={2} />

        <div className="ks-brace-children ks-children-l3" data-brace-children="">
          <ProtectedAiSuggestionPill nodeId={concept.id} ctx={ctx} />
          <div className="ks-branch-body-grid">
            <div className="ks-branch-text-col">
              {/* Features slot */}
              {concept.slots?.features?.length ? (
                <SmallMultiplesRows
                  slots={{ features: concept.slots.features }}
                  ctx={ctx}
                  nodeId={concept.id}
                  trailingAnchors={anchorsOnFeatures}
                  compactAnchors
                />
              ) : null}

              {/* Nested Level-3 SheetNode children (e.g. 规律 -> 位移 / 速度 / 推论) */}
              {nestedChildren.map((child) => (
                <NestedLawItem
                  key={child.id}
                  node={child}
                  childrenMap={childrenMap}
                  ctx={ctx}
                />
              ))}

              {/* Direct formulas on concept node */}
              {concept.formulas?.length ? (
                <div className="ks-slot-row" data-min-zoom="L1">
                  <span className="ks-slot-tag">
                    {concept.formulas.some((f) => f.isCoreLaw)
                      ? t("knowledgeSheet.slotCoreFormula", { defaultValue: "母式：" })
                      : t("knowledgeSheet.slotFormula", { defaultValue: "公式：" })}
                  </span>
                  <div className="ks-slot-content">
                    <div className="ks-formula-row-inline">
                      <FormulaFlow formulas={concept.formulas} ctx={ctx} />
                      {anchorsOnFallback ? (
                        <SourceAnchorChips
                          compact
                          nodeId={concept.id}
                          anchors={anchorsOnFallback}
                          onJumpToLocator={ctx.onJumpToLocator}
                        />
                      ) : null}
                    </div>
                  </div>
                </div>
              ) : null}

              {/* Remaining SmallMultiples slots */}
              <SmallMultiplesRows
                slots={{
                  laws: concept.slots?.laws,
                  corollaries: concept.slots?.corollaries,
                  specialCases: concept.slots?.specialCases,
                  applications: concept.slots?.applications,
                }}
                ctx={ctx}
              />

              {/* Redline premise pill */}
              {concept.redline ? (
                <RedlinePill nodeId={concept.id} redline={concept.redline} ctx={ctx} />
              ) : null}

              {/* Optional inline micro example */}
              {concept.microExample ? (
                <MicroExampleCard
                  example={concept.microExample}
                  nodeId={concept.id}
                  materialId={ctx.materialId}
                  eager={Boolean(ctx.isPrintMode)}
                />
              ) : null}

              {jumpTarget ? (
                <div className="ks-atlas-jump-row">
                  <button
                    type="button"
                    className="ks-atlas-jump-btn"
                    data-testid={`ks-atlas-jump-${jumpTarget}`}
                    data-atlas-target={jumpTarget}
                    onClick={(e) => {
                      e.stopPropagation();
                      ctx.onJumpToPage?.(jumpTarget);
                    }}
                  >
                    <span>
                      {t("knowledgeSheet.atlasJumpBtn", {
                        defaultValue: "跳转专题页",
                      })}
                    </span>
                    <ArrowRight size={11} aria-hidden="true" />
                  </button>
                </div>
              ) : null}

              <NodeCustomNoteRow nodeId={concept.id} ctx={ctx} />
            </div>

            {showFigCol ? (
              <div className="ks-branch-fig-col" data-min-zoom="L3">
                {isInteractiveFigure && ctx.materialId ? (
                  <FigurePickerPopover
                    materialId={ctx.materialId}
                    nodeId={concept.id}
                    figureCrop={concept.figureCrop}
                    defaultLocator={defaultLocator}
                    onSelectFigure={(fig) => ctx.onSelectFigure?.(concept.id, fig)}
                    onOpenManualCrop={(loc) => ctx.onOpenManualCrop?.(concept.id, loc)}
                  />
                ) : (
                  <FigureCropRenderer
                    figureCrop={concept.figureCrop}
                    materialId={ctx.materialId}
                    eager={Boolean(ctx.isPrintMode)}
                  />
                )}
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}

export interface BraceTaxonomyViewProps {
  page: KnowledgeSheetPage;
  ctx: SheetInteractionContext;
}

export function BraceTaxonomyView({ page, ctx }: BraceTaxonomyViewProps) {
  const { t } = useTranslation();

  const { rootNode, pillars, childrenMap } = useMemo(() => {
    const map = buildChildrenIndex(page.nodes);
    const root = page.nodes.find((n) => n.tier === "root") ?? null;
    const nodeIds = new Set(page.nodes.map((n) => n.id));
    let rawPillars = root
      ? map.get(root.id) ?? []
      : page.nodes.filter((n) => n.tier === "pillar" || !n.parentId);
    // Recover streamed pillars whose parentId points to a real root_id not yet synced onto the synthetic skeleton root
    if (rawPillars.length === 0) {
      const orphanPillars = page.nodes.filter(
        (n) =>
          n.id !== root?.id &&
          (n.tier === "pillar" || (n.parentId != null && !nodeIds.has(n.parentId))),
      );
      if (orphanPillars.length > 0) {
        const directPillars = orphanPillars.filter((n) => n.tier === "pillar");
        rawPillars = directPillars.length > 0 ? directPillars : orphanPillars;
      }
    }
    const sortedPillars = sortNodes(rawPillars.filter((n) => n.id !== root?.id));
    return { rootNode: root, pillars: sortedPillars, childrenMap: map };
  }, [page.nodes]);

  const rootTitle = publicSheetTitle(rootNode?.title || page.title);
  const spineRootTitle = distillRootSpineTitle(rootTitle, page.title);
  const isLatinRoot = isLatinDominantText(spineRootTitle);
  if (ctx.isPrintMode && ctx.overviewPages && !ctx.cramActive) {
    const topics = ctx.overviewPages;
    const compact = page.nodes.length > 14;
    const renderEntry = (entry: SheetNode) => {
      const target = resolveOverviewJumpTarget(entry, ctx.knownPageIds);
      const topic = topics.find(p => p.pageId === target);
      const summary = topic?.coreThesis || topic?.contrastMatrix?.groups[0]?.subtitle ||
        entry.slots?.features?.join(" · ") ||
        topic?.nodes.filter(n => n.tier !== "root").slice(0, 2).map(n => n.title).join(" · ");
      return (
        <article key={entry.id} className="ks-index-entry" data-node-id={entry.id}>
          <header>
            <strong><InlineMathFormula text={entry.title} /></strong>
            <span><InlineMathFormula text={publicSubtitle(entry.subtitle)} /></span>
          </header>
          {summary && !compact ? <p><InlineMathFormula text={summary} /></p> : null}
          {entry.formulas?.length ? <FormulaFlow formulas={entry.formulas} ctx={ctx} /> : null}
        </article>
      );
    };
    return (
      <div
        className={`ks-print-index${compact ? " is-compact" : ""}`}
        data-testid="ks-archetype-brace-taxonomy"
        data-node-id={rootNode?.id}
      >
        <div className="ks-index-groups">
          {pillars.map(pillar => {
            const children = childrenMap.get(pillar.id) ?? [];
            if (!children.length) return renderEntry(pillar);
            return (
              <section key={pillar.id} data-node-id={pillar.id}>
                <h3>
                  <InlineMathFormula text={pillar.title} />{" "}
                  <small>
                    <InlineMathFormula text={publicSubtitle(pillar.subtitle)} />
                  </small>
                </h3>
                {pillar.formulas?.length ? <FormulaFlow formulas={pillar.formulas} ctx={ctx} /> : null}
                {children.map(renderEntry)}
              </section>
            );
          })}
        </div>
        {page.footerModule ? <FooterModuleBox footer={page.footerModule} minZoom="L3" /> : null}
      </div>
    );
  }

  if (pillars.length === 0) {
    return (
      <div className="ks-archetype-brace" data-testid="ks-archetype-brace-taxonomy">
        <div
          className="ks-brace-empty-state"
          data-testid="ks-brace-empty-state"
          data-node-id={rootNode?.id}
        >
          <div className="ks-brace-empty-title">
            <InlineMathFormula text={rootTitle} />
          </div>
          {page.coreThesis ? (
            <p className="ks-brace-empty-thesis">
              <InlineMathFormula text={page.coreThesis} />
            </p>
          ) : null}
          <p className="ks-brace-empty-hint">
            {ctx.isStreaming
              ? t("knowledgeSheet.branchPending", {
                  defaultValue: "正在梳理该知识分支…",
                })
              : t("knowledgeSheet.branchEmptyIdle", {
                  defaultValue: "该知识分支暂未生成内容，可点击上方按钮重新生成或补全。",
                })}
          </p>
        </div>
        {page.footerModule ? (
          <FooterModuleBox footer={page.footerModule} minZoom="L3" withBrace />
        ) : null}
      </div>
    );
  }

  const totalDescendants = pillars.reduce(
    (sum, pillar) => sum + (childrenMap.get(pillar.id)?.length ?? 0),
    0,
  );
  const isCompactRoot =
    pillars.length === 1 || (pillars.length <= 2 && totalDescendants === 0);

  // Collapse redundant duplicate "Topic — Topic" single-pillar tier so the
  // spine connects directly to its concept branches without repeating the title.
  const solePillar = pillars.length === 1 ? pillars[0] : null;
  const solePillarConcepts = solePillar ? (childrenMap.get(solePillar.id) ?? []) : [];
  const collapseRedundantSolePillar = Boolean(
    solePillar &&
      solePillarConcepts.length > 0 &&
      isRedundantRootTitle(solePillar.title, spineRootTitle),
  );

  if (collapseRedundantSolePillar && solePillar) {
    return (
      <div className="ks-archetype-brace" data-testid="ks-archetype-brace-taxonomy">
        <div
          className="ks-brace-node ks-depth-0 is-compact-root is-collapsed-sole-pillar"
          data-brace-group=""
          data-brace-level="1"
          data-root-script={isLatinRoot ? "latin" : "cjk"}
          data-node-id={solePillar.id}
        >
          <div className="ks-brace-label-col">
            <div className="ks-root-spine">
              <div
                className="ks-root-title-v"
                data-node-id={rootNode?.id}
                title={rootTitle}
              >
                <InlineEditableText
                  value={solePillar.title}
                  editable={Boolean(ctx.onInlineEdit)}
                  testId={`ks-edit-title-${solePillar.id}`}
                  ariaLabel={t("knowledgeSheet.editTitleAria", {
                    defaultValue: "双击编辑节点标题",
                  })}
                  onCommit={(nextVal) =>
                    ctx.onInlineEdit?.(solePillar.id, { titleOverride: nextVal })
                  }
                >
                  <span>
                    <InlineMathFormula text={solePillar.title} />
                  </span>
                </InlineEditableText>
              </div>
            </div>
            <NodeCoCreationActions pageId={page.pageId} node={solePillar} ctx={ctx} />
          </div>

          <BraceSlot level={1} />

          <div className="ks-brace-children ks-children-l2" data-brace-children="">
            {solePillarConcepts.map((concept) => (
              <ConceptBranch
                key={concept.id}
                pageId={page.pageId}
                concept={concept}
                childrenMap={childrenMap}
                ctx={ctx}
              />
            ))}
          </div>
        </div>

        {page.footerModule ? (
          <FooterModuleBox footer={page.footerModule} minZoom="L3" withBrace />
        ) : null}
      </div>
    );
  }

  return (
    <div className="ks-archetype-brace" data-testid="ks-archetype-brace-taxonomy">
      <div
        className={`ks-brace-node ks-depth-0${isCompactRoot ? " is-compact-root" : ""}`}
        data-brace-group=""
        data-brace-level="1"
        data-root-script={isLatinRoot ? "latin" : "cjk"}
      >
        <div className="ks-brace-label-col">
          <div className="ks-root-spine">
            <div
              className="ks-root-title-v"
              data-node-id={rootNode?.id}
              title={rootTitle}
            >
              <InlineMathFormula text={spineRootTitle} />
            </div>
          </div>
        </div>

        <BraceSlot level={1} />

        <div className="ks-brace-children ks-children-l1" data-brace-children="">
          {pillars.map((pillar) => {
            const concepts = childrenMap.get(pillar.id) ?? [];
            const pillarJumpTarget =
              concepts.length === 0
                ? resolveOverviewJumpTarget(pillar, ctx.knownPageIds)
                : null;
            return (
              <div
                key={pillar.id}
                className="ks-l1-branch"
                data-min-zoom={pillar.zoomLevel}
                data-node-id={pillar.id}
              >
                <div className="ks-brace-node ks-depth-1" data-brace-group="" data-brace-level="1">
                  <div className="ks-brace-label-col">
                    <div className="ks-pillar-title">
                      <InlineEditableText
                        value={pillar.title}
                        editable={Boolean(ctx.onInlineEdit)}
                        testId={`ks-edit-title-${pillar.id}`}
                        ariaLabel={t("knowledgeSheet.editTitleAria", {
                          defaultValue: "双击编辑节点标题",
                        })}
                        onCommit={(nextVal) =>
                          ctx.onInlineEdit?.(pillar.id, { titleOverride: nextVal })
                        }
                      >
                        <span>
                          <InlineMathFormula text={pillar.title} />
                        </span>
                      </InlineEditableText>
                    </div>
                    <NodeCoCreationActions pageId={page.pageId} node={pillar} ctx={ctx} />
                  </div>
                  <BraceSlot level={1} />
                  <div className="ks-brace-children ks-children-l2" data-brace-children="">
                    {concepts.length > 0 ? (
                      concepts.map((concept) => (
                        <ConceptBranch
                          key={concept.id}
                          pageId={page.pageId}
                          concept={concept}
                          childrenMap={childrenMap}
                          ctx={ctx}
                        />
                      ))
                    ) : pillarJumpTarget ? (
                      <div className="ks-atlas-overview-pillar-body">
                        {pillar.formulas?.length ? (
                          <div className="ks-slot-row" data-min-zoom="L1">
                            <span className="ks-slot-tag">
                              {t("knowledgeSheet.slotCoreFormula", {
                                defaultValue: "母式：",
                              })}
                            </span>
                            <div className="ks-slot-content">
                              <FormulaFlow formulas={pillar.formulas} ctx={ctx} />
                            </div>
                          </div>
                        ) : null}
                        {pillar.slots ? (
                          <SmallMultiplesRows
                            slots={pillar.slots}
                            ctx={ctx}
                            trailingAnchors={pillar.sourceAnchors}
                            compactAnchors
                          />
                        ) : null}
                        <div className="ks-atlas-jump-row">
                          <div className="ks-atlas-jump-meta">
                            {pillar.subtitle ? (
                              <span className="ks-concept-sub">
                                <InlineMathFormula text={publicSubtitle(pillar.subtitle)} />
                              </span>
                            ) : null}
                            {!pillar.slots && pillar.sourceAnchors?.length ? (
                              <SourceAnchorChips
                                compact
                                nodeId={pillar.id}
                                anchors={pillar.sourceAnchors}
                                onJumpToLocator={ctx.onJumpToLocator}
                              />
                            ) : null}
                          </div>
                          <button
                            type="button"
                            className="ks-atlas-jump-btn"
                            data-testid={`ks-atlas-jump-${pillarJumpTarget}`}
                            data-atlas-target={pillarJumpTarget}
                            onClick={(e) => {
                              e.stopPropagation();
                              ctx.onJumpToPage?.(pillarJumpTarget);
                            }}
                          >
                            <span>
                              {t("knowledgeSheet.atlasJumpBtn", {
                                defaultValue: "跳转专题页",
                              })}
                            </span>
                            <ArrowRight size={11} aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="ks-slot-row">
                        <span className="ks-slot-content ks-skeleton-hint">
                          {publicSubtitle(pillar.subtitle) ? (
                            <InlineMathFormula text={publicSubtitle(pillar.subtitle)} />
                          ) : ctx.isStreaming ? (
                            t("knowledgeSheet.branchPending", {
                              defaultValue: "正在梳理该知识分支…",
                            })
                          ) : (
                            t("knowledgeSheet.branchEmptyIdle", {
                              defaultValue: "该知识分支暂未生成内容，可点击上方按钮重新生成或补全。",
                            })
                          )}
                        </span>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L3" withBrace />
      ) : null}
    </div>
  );
}
