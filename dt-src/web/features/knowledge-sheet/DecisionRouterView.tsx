"use client";

import { useMemo } from "react";
import { GitFork } from "lucide-react";
import { useTranslation } from "react-i18next";
import { FigurePickerPopover } from "./FigurePickerPopover";
import { InlineMathFormula, stripOuterMathDelimiters } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import {
  ClozeTarget,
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

function edgeTone(kind: SheetEdge["kind"]): "yes" | "no" | "branch" | "neutral" {
  if (kind === "decision_yes") return "yes";
  if (kind === "decision_no") return "no";
  if (kind === "decision_branch") return "branch";
  return "neutral";
}

function defaultEdgeFallbackLabel(
  kind: SheetEdge["kind"],
  t: (key: string, opts?: Record<string, unknown>) => string,
): string | undefined {
  if (kind === "decision_yes") {
    return t("knowledgeSheet.decisionYesDefault", { defaultValue: "是" });
  }
  if (kind === "decision_no") {
    return t("knowledgeSheet.decisionNoDefault", { defaultValue: "否" });
  }
  if (kind === "decision_branch") {
    return t("knowledgeSheet.decisionBranchDefault", { defaultValue: "分支" });
  }
  return undefined;
}

interface OutgoingBranch {
  edge: SheetEdge;
  target: SheetNode;
}

function measureSubtreeLeaves(
  nodeId: string,
  outgoingBySource: Map<string, OutgoingBranch[]>,
  visited: ReadonlySet<string>,
): number {
  const children = (outgoingBySource.get(nodeId) ?? []).filter(
    (b) => !visited.has(b.target.id),
  );
  if (children.length === 0) return 1;
  const nextVisited = new Set(visited);
  nextVisited.add(nodeId);
  let total = 0;
  for (const child of children) {
    total += measureSubtreeLeaves(child.target.id, outgoingBySource, nextVisited);
  }
  return Math.max(1, total);
}

function DecisionNodeBlock({
  pageId,
  node,
  outgoingBySource,
  ctx,
  ancestors,
}: {
  pageId: string;
  node: SheetNode;
  outgoingBySource: Map<string, OutgoingBranch[]>;
  ctx: SheetInteractionContext;
  ancestors: ReadonlySet<string>;
}) {
  const { t } = useTranslation();
  if (ctx.userOverrides?.nodes?.[node.id]?.hidden) {
    return null;
  }

  const heat = node.fsrsMetrics?.heatTier;
  const branches = (outgoingBySource.get(node.id) ?? []).filter(
    (b) => !ancestors.has(b.target.id),
  );
  const nextAncestors = new Set(ancestors);
  nextAncestors.add(node.id);

  if (
    ctx.cramActive &&
    heat === "mastered" &&
    !ctx.expandedMasteredIds?.has(node.id)
  ) {
    return (
      <div
        className="ks-decision-branch-item ks-is-cram-collapsed"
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

  const isDecision = node.tier === "decision";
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
    (isInteractiveFigure && typeof defaultLocator === "number" && defaultLocator >= 1);

  const condLines = node.conditionBadge?.lines?.length
    ? node.conditionBadge.lines
    : node.conditionBadge?.latex
      ? [`$${stripOuterMathDelimiters(node.conditionBadge.latex)}$`]
      : [];

  return (
    <div
      className="ks-decision-branch-item"
      data-min-zoom={node.zoomLevel}
      data-heat={heat ?? "unreviewed"}
      data-cram-critical={isCramCritical ? "true" : undefined}
      data-node-id={node.id}
    >
      <article
        className={`${isDecision ? "ks-decision-card" : "ks-decision-outcome-card"} ${
          isCramCritical ? "is-cram-critical" : ""
        }`}
      >
        <div className="ks-decision-card-head">
          <div className="ks-decision-title-wrap">
            {isDecision ? (
              <span className="ks-decision-diamond" aria-hidden="true">
                <GitFork size={12} />
              </span>
            ) : null}
            <span className="ks-decision-title">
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
            </span>
          </div>
          <div className="ks-decision-head-meta">
            <FsrsHeatChip metrics={node.fsrsMetrics} />
            <SourceAnchorChips
              compact
              nodeId={node.id}
              anchors={node.sourceAnchors}
              onJumpToLocator={ctx.onJumpToLocator}
            />
            <NodeCoCreationActions pageId={pageId} node={node} ctx={ctx} />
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
        </div>

        <NodeMetaBadges node={node} />
        <ProtectedAiSuggestionPill nodeId={node.id} ctx={ctx} />

        {node.subtitle ? (
          <div className="ks-concept-sub">
            <InlineMathFormula text={node.subtitle} />
          </div>
        ) : null}

        {condLines.length > 0 ? (
          <div className="ks-condition-badge">
            <ClozeTarget
              id={`${node.id}_cond`}
              kind="redline"
              clozeMode={ctx.clozeMode}
              clozeable={node.conditionBadge?.clozeable}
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

        {node.formulas?.length ? (
          <div className="ks-slot-row" data-min-zoom="L1">
            <span className="ks-slot-tag">
              {t("knowledgeSheet.slotCoreFormula", { defaultValue: "母式：" })}
            </span>
            <div className="ks-slot-content">
              <FormulaFlow formulas={node.formulas} ctx={ctx} />
            </div>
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
                eager={Boolean(ctx.isPrintMode)}
              />
            )}
          </div>
        ) : null}

        <NodeCustomNoteRow nodeId={node.id} ctx={ctx} />
      </article>

      {branches.length > 0 ? (
        <div
          className="ks-decision-children"
          data-branch-count={branches.length}
          style={{
            gridTemplateColumns: branches
              .map(({ target }) => {
                const leaves = measureSubtreeLeaves(
                  target.id,
                  outgoingBySource,
                  nextAncestors,
                );
                const weight = Math.min(2.1, 1 + (leaves - 1) * 0.55);
                return `minmax(0, ${weight.toFixed(2)}fr)`;
              })
              .join(" "),
          }}
        >
          <span className="ks-decision-trunk" aria-hidden="true" />
          {branches.map(({ edge, target }) => (
            <div key={edge.id} className="ks-decision-child-col">
              <span className="ks-decision-beam" aria-hidden="true" />
              <div className="ks-decision-connector">
                <span className="ks-decision-stem" aria-hidden="true" />
                <EdgeConditionCapsule
                  edge={edge}
                  ctx={ctx}
                  tone={edgeTone(edge.kind)}
                  fallbackLabel={defaultEdgeFallbackLabel(edge.kind, t)}
                />
                <span className="ks-decision-stem" aria-hidden="true" />
              </div>
              <DecisionNodeBlock
                pageId={pageId}
                node={target}
                outgoingBySource={outgoingBySource}
                ctx={ctx}
                ancestors={nextAncestors}
              />
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export interface DecisionRouterViewProps {
  page: KnowledgeSheetPage;
  ctx: SheetInteractionContext;
}

export function DecisionRouterView({ page, ctx }: DecisionRouterViewProps) {
  const { t } = useTranslation();
  const isLR = page.layoutConfig?.direction === "LR";

  const { rootNode, entryNodes, outgoingBySource } = useMemo(() => {
    const sorted = [...page.nodes].sort(
      (a, b) => (a.orderIndex ?? 0) - (b.orderIndex ?? 0),
    );
    const root = sorted.find((n) => n.tier === "root") ?? null;
    const nonRoot = sorted.filter((n) => n.tier !== "root");
    const byId = new Map(nonRoot.map((n) => [n.id, n]));

    const outMap = new Map<string, OutgoingBranch[]>();
    const hasIncoming = new Set<string>();

    const edgePriority = (kind: SheetEdge["kind"]): number => {
      if (kind === "decision_yes") return 0;
      if (kind === "decision_no") return 1;
      if (kind === "decision_branch") return 2;
      if (kind === "brace_child") return 3;
      return 4;
    };

    const sortedEdges = [...page.edges].sort(
      (a, b) => edgePriority(a.kind) - edgePriority(b.kind),
    );

    const seenPairs = new Set<string>();
    for (const edge of sortedEdges) {
      const src = byId.get(edge.source);
      const tgt = byId.get(edge.target);
      if (!src || !tgt || src.id === tgt.id) continue;
      const pairKey = `${src.id}::${tgt.id}`;
      if (seenPairs.has(pairKey)) continue;
      seenPairs.add(pairKey);
      const list = outMap.get(src.id) ?? [];
      list.push({ edge, target: tgt });
      outMap.set(src.id, list);
      hasIncoming.add(tgt.id);
    }

    // Fallback: respect parentId when no explicit edge connects parent -> child
    for (const node of nonRoot) {
      if (node.parentId && byId.has(node.parentId) && !hasIncoming.has(node.id)) {
        const pairKey = `${node.parentId}::${node.id}`;
        if (!seenPairs.has(pairKey)) {
          seenPairs.add(pairKey);
          const list = outMap.get(node.parentId) ?? [];
          list.push({
            edge: {
              id: `synth_${node.parentId}_${node.id}`,
              source: node.parentId,
              target: node.id,
              kind: "decision_branch",
            },
            target: node,
          });
          outMap.set(node.parentId, list);
          hasIncoming.add(node.id);
        }
      }
    }

    const roots = nonRoot.filter((n) => !hasIncoming.has(n.id));
    const entries =
      roots.length > 0
        ? roots
        : nonRoot.filter((n) => n.tier === "decision").length > 0
          ? nonRoot.filter((n) => n.tier === "decision").slice(0, 1)
          : nonRoot.slice(0, 1);

    // Collect any remaining unreachable nodes so nothing is dropped
    const reachable = new Set<string>();
    const walk = (id: string) => {
      if (reachable.has(id)) return;
      reachable.add(id);
      for (const b of outMap.get(id) ?? []) {
        walk(b.target.id);
      }
    };
    for (const e of entries) walk(e.id);
    const orphans = nonRoot.filter((n) => !reachable.has(n.id));

    return {
      rootNode: root,
      entryNodes: [...entries, ...orphans],
      outgoingBySource: outMap,
    };
  }, [page.nodes, page.edges]);

  const showRootBanner = Boolean(
    rootNode && !isRedundantRootTitle(rootNode.title, page.title),
  );

  return (
    <div
      className={`ks-archetype-decision ${isLR ? "is-lr" : "is-tb"}`}
      data-testid="ks-archetype-decision-router"
      data-node-id={!showRootBanner ? rootNode?.id : undefined}
    >
      {showRootBanner && rootNode ? (
        <div className="ks-decision-root-banner" data-node-id={rootNode.id}>
          <span className="ks-decision-root-tag">
            {t("knowledgeSheet.decisionRouterTag", { defaultValue: "审题决策树" })}
          </span>
          <span className="ks-decision-root-title">
            <InlineMathFormula text={publicSheetTitle(rootNode.title)} />
          </span>
        </div>
      ) : null}

      <div className="ks-decision-forest">
        {entryNodes.map((entry) => {
          const leaves = measureSubtreeLeaves(entry.id, outgoingBySource, new Set());
          return (
            <div
              key={entry.id}
              className="ks-decision-tree-wrap"
              style={
                !ctx.isPrintMode && leaves >= 4
                  ? { minWidth: `${Math.min(1800, leaves * 245)}px` }
                  : undefined
              }
            >
              <DecisionNodeBlock
                pageId={page.pageId}
                node={entry}
                outgoingBySource={outgoingBySource}
                ctx={ctx}
                ancestors={new Set()}
              />
            </div>
          );
        })}
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L2" />
      ) : null}
    </div>
  );
}
