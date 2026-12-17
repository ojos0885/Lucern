"use client";

import { Fragment } from "react";
import { BraceTaxonomyView } from "./BraceTaxonomyView";
import { useTranslation } from "react-i18next";
import { FigurePickerPopover } from "./FigurePickerPopover";
import { InlineMathFormula, PureTexFormula } from "./InlineMathFormula";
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
  ProtectedAiSuggestionPill,
  RedlinePill,
  SmallMultiplesRows,
  SourceAnchorChips,
  type SheetInteractionContext,
} from "./sheet-shared";
import type { KnowledgeSheetPage, SheetEdge, SheetNode } from "./types";

function DerivArrow({
  direction,
  edge,
  ctx,
}: {
  direction: "up" | "down";
  edge?: SheetEdge;
  ctx: SheetInteractionContext;
}) {
  const { t } = useTranslation();
  if (!edge) return null;

  const arrowSvg =
    direction === "up" ? (
      <svg width="24" height="22" viewBox="0 0 24 22" aria-hidden="true">
        <line
          x1="12"
          y1="20"
          x2="12"
          y2="5"
          stroke="var(--ks-ink)"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
        <polyline
          points="6,10 12,3 18,10"
          fill="none"
          stroke="var(--ks-ink)"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    ) : (
      <svg width="24" height="22" viewBox="0 0 24 22" aria-hidden="true">
        <line
          x1="12"
          y1="2"
          x2="12"
          y2="17"
          stroke="var(--ks-ink)"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
        <polyline
          points="6,12 12,19 18,12"
          fill="none"
          stroke="var(--ks-ink)"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    );

  const dirTag =
    direction === "up"
      ? t("knowledgeSheet.derivUpTag", { defaultValue: "向上推导" })
      : t("knowledgeSheet.derivDownTag", { defaultValue: "向下推导" });

  return (
    <div className="ks-deriv-arrow" data-edge-id={edge.id}>
      {arrowSvg}
      <div className="ks-arrow-cond">
        <ClozeTarget
          id={`edge_${edge.id}`}
          kind="redline"
          clozeMode={ctx.clozeMode}
          clozeable={edge.clozeable}
          revealedIds={ctx.revealedClozeIds}
          onToggle={ctx.onToggleCloze}
          hintText={t("knowledgeSheet.clozeHintDerivation", {
            defaultValue: "点击回忆附加推导前提",
          })}
          printHintText={t("knowledgeSheet.clozePrintDerivation", {
            defaultValue: "填空 · 推导前提",
          })}
        >
          <span className="ks-arrow-cond-inner">
            <strong>{dirTag}</strong>
            {edge.conditionLabel ? (
              <span>
                <InlineMathFormula text={edge.conditionLabel} />
              </span>
            ) : null}
            {edge.conditionLatex ? (
              <PureTexFormula latex={edge.conditionLatex} />
            ) : null}
          </span>
        </ClozeTarget>
      </div>
    </div>
  );
}

function AxiomTierBlock({
  pageId,
  node,
  role,
  isCenter,
  ctx,
}: {
  pageId: string;
  node: SheetNode;
  role: string;
  isCenter: boolean;
  ctx: SheetInteractionContext;
}) {
  const { t } = useTranslation();
  const heat = node.fsrsMetrics?.heatTier;
  const defaultLocator =
    node.sourceAnchors?.find(
      (a) => typeof a.locator === "number" && a.locator >= 1,
    )?.locator ?? null;

  if (ctx.userOverrides?.nodes?.[node.id]?.hidden) {
    return null;
  }

  if (
    !isCenter &&
    ctx.cramActive &&
    heat === "mastered" &&
    !ctx.expandedMasteredIds?.has(node.id)
  ) {
    return (
      <section
        className="ks-axiom-tier ks-is-cram-collapsed"
        data-tier-role={role}
        data-heat="mastered"
        data-node-id={node.id}
        data-min-zoom={node.zoomLevel}
      >
        <CramCollapsedPill
          nodeId={node.id}
          title={node.title}
          metrics={node.fsrsMetrics}
          isPrintMode={ctx.isPrintMode}
          onExpand={(id) => ctx.onToggleMasteredNode?.(id)}
        />
      </section>
    );
  }

  const isCramCritical = Boolean(ctx.cramActive && heat === "critical");
  const isInteractiveFigure = Boolean(
    ctx.materialId && ctx.onSelectFigure && ctx.onOpenManualCrop,
  );

  if (isCenter) {
    const centerFormula = node.formulas?.[0];
    const extraFormulas = node.formulas?.slice(1) ?? [];
    return (
      <section
        className={`ks-axiom-tier is-center ${isCramCritical ? "is-cram-critical" : ""}`}
        data-tier-role={role}
        data-heat={heat ?? "unreviewed"}
        data-cram-critical={isCramCritical ? "true" : undefined}
        data-node-id={node.id}
        data-min-zoom={node.zoomLevel}
      >
        <div className="ks-tier-head-bar">
          <span className="ks-tier-pill">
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
              <span>
                <InlineMathFormula text={node.title} />
              </span>
            </InlineEditableText>
            {centerFormula ? (
              <>
                <span>{"："}</span>
                <ClozeTarget
                  id={centerFormula.id}
                  kind="formula"
                  clozeMode={ctx.clozeMode}
                  clozeable={centerFormula.clozeable}
                  revealedIds={ctx.revealedClozeIds}
                  onToggle={ctx.onToggleCloze}
                  hintText={t("knowledgeSheet.clozeHintCoreAxiom", {
                    defaultValue: "点击回忆核心公理",
                  })}
                  printHintText={t("knowledgeSheet.clozePrintCoreAxiom", {
                    defaultValue: "填空 · 核心公理",
                  })}
                >
                  <span data-formula-id={centerFormula.id}><PureTexFormula latex={centerFormula.latex} /></span>
                </ClozeTarget>
              </>
            ) : null}
          </span>
          <FsrsHeatChip metrics={node.fsrsMetrics} />
          <SourceAnchorChips
            compact
            nodeId={node.id}
            anchors={node.sourceAnchors}
            onJumpToLocator={ctx.onJumpToLocator}
          />
          <NodeCoCreationActions pageId={pageId} node={node} ctx={ctx} />
        </div>

        <ProtectedAiSuggestionPill nodeId={node.id} ctx={ctx} />

        {extraFormulas.length > 0 ? (
          <div className="ks-tier-center-row">
            <FormulaFlow formulas={extraFormulas} ctx={ctx} />
          </div>
        ) : null}

        {node.slots?.features?.length ? (
          <div className="ks-tier-center-row">
            {node.slots.features.map((feat, idx) => (
              <div key={idx} className="ks-center-law-item">
                <InlineMathFormula text={feat} />
              </div>
            ))}
          </div>
        ) : null}

        {node.redline ? (
          <div className="ks-tier-center-row">
            <RedlinePill nodeId={node.id} redline={node.redline} ctx={ctx} />
          </div>
        ) : null}

        <NodeCustomNoteRow nodeId={node.id} ctx={ctx} />
      </section>
    );
  }

  return (
    <section
      className={`ks-axiom-tier ${isCramCritical ? "is-cram-critical" : ""}`}
      data-tier-role={role}
      data-heat={heat ?? "unreviewed"}
      data-cram-critical={isCramCritical ? "true" : undefined}
      data-node-id={node.id}
      data-min-zoom={node.zoomLevel}
    >
      <div className="ks-tier-head-bar">
        <span className="ks-tier-pill">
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
            <span>
              <InlineMathFormula text={node.title} />
            </span>
          </InlineEditableText>
        </span>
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

      <ProtectedAiSuggestionPill nodeId={node.id} ctx={ctx} />

      <div className={node.microExample ? "ks-tier-grid" : "ks-tier-grid-single"}>
        <div>
          {node.formulas?.length ? (
            <div className="ks-slot-row">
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

          <NodeCustomNoteRow nodeId={node.id} ctx={ctx} />
        </div>

        {node.microExample ? (
          <MicroExampleCard
            example={node.microExample}
            figureCrop={node.figureCrop}
            materialId={ctx.materialId}
            eager={Boolean(ctx.isPrintMode)}
            figureSlot={
              !ctx.isPrintMode &&
              isInteractiveFigure &&
              ctx.materialId &&
              (node.figureCrop || defaultLocator) ? (
                <FigurePickerPopover
                  materialId={ctx.materialId}
                  nodeId={node.id}
                  figureCrop={node.figureCrop}
                  defaultLocator={defaultLocator}
                  onSelectFigure={(fig) => ctx.onSelectFigure?.(node.id, fig)}
                  onOpenManualCrop={(loc) => ctx.onOpenManualCrop?.(node.id, loc)}
                />
              ) : undefined
            }
          />
        ) : (node.figureCrop || (isInteractiveFigure && defaultLocator)) ? (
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
      </div>
    </section>
  );
}

export interface AxiomDerivationViewProps {
  page: KnowledgeSheetPage;
  ctx: SheetInteractionContext;
}

export function AxiomDerivationView({ page, ctx }: AxiomDerivationViewProps) {
  const { t } = useTranslation();

  const positions = ["up_2", "up_1", "center", "down_1", "down_2"] as const;
  const sorted = [...page.nodes].sort((a, b) => (a.orderIndex ?? 0) - (b.orderIndex ?? 0));
  const hasSlotContent = (slots?: SheetNode["slots"]) =>
    Boolean(
      slots &&
        Object.values(slots).some(
          (items) => Array.isArray(items) && items.length > 0,
        ),
    );
  const isBareContainer = (node: SheetNode) =>
    (node.tier === "root" || node.tier === "pillar") &&
    !node.axisPosition &&
    !node.formulas?.length &&
    !hasSlotContent(node.slots) &&
    !node.redline &&
    !node.microExample;
  const containerNodes = sorted.filter(isBareContainer);
  const contentNodes = sorted.filter((node) => !isBareContainer(node));
  const groups = positions.map(role => ({
    role, nodes: contentNodes.filter(node => node.axisPosition === role),
  }));
  const complete =
    contentNodes.length > 0 &&
    groups.flatMap(group => group.nodes).length === contentNodes.length;
  if (!complete || groups[2].nodes.length !== 1 ||
      !contentNodes.some(node => node.axisPosition?.startsWith("up_")) ||
      !contentNodes.some(node => node.axisPosition?.startsWith("down_"))) {
    return (
      <>
        <p role="status" className="ks-axis-fallback-note" data-testid="ks-axis-fallback">
          {t("knowledgeSheet.axisFallback", { defaultValue: "缺少完整双向关系，按分类树展示" })}
        </p>
        <BraceTaxonomyView page={page} ctx={ctx} />
      </>
    );
  }
  const upLabel = page.layoutConfig?.upwardAxisLabel ||
    t("knowledgeSheet.premises", { defaultValue: "前置关系" });
  const downLabel = page.layoutConfig?.downwardAxisLabel ||
    t("knowledgeSheet.consequences", { defaultValue: "推论" });
  const primaryContainer = containerNodes[0] ?? null;
  return (
    <div
      className="ks-archetype-axiom"
      data-testid="ks-archetype-axiom-derivation"
      data-node-id={primaryContainer?.id}
    >
      {containerNodes.slice(1).map((cn) => (
        <span key={cn.id} data-node-id={cn.id} className="sr-only">
          {cn.title}
        </span>
      ))}
      <div className="ks-axiom-layout" data-axiom-layout="">
        <div className="ks-axiom-main">
          {groups.map(({ role, nodes }) => nodes.map(node => {
            const up = role.startsWith("up_");
            const edge = page.edges.find(e => e.target === node.id &&
              e.kind === (up ? "derives_up" : "derives_down"));
            return (
              <Fragment key={node.id}>
                {role !== "center" && !up && edge && <DerivArrow direction="down" edge={edge} ctx={ctx} />}
                <AxiomTierBlock pageId={page.pageId} node={node} role={role} isCenter={role === "center"} ctx={ctx} />
                {up && edge && <DerivArrow direction="up" edge={edge} ctx={ctx} />}
              </Fragment>
            );
          }))}
        </div>

          <aside
            className="ks-axiom-rail"
            data-axiom-rail=""
            aria-label={t("knowledgeSheet.axiomRailAria", {
              defaultValue: "体系对称轴标注",
            })}
          >
              <div className="ks-rail-bracket" data-rail-span="up">
                <div data-rail-svg="" />
                <div className="ks-rail-label">{upLabel}</div>
              </div>
              <div className="ks-rail-bracket" data-rail-span="down">
                <div data-rail-svg="" />
                <div className="ks-rail-label">{downLabel}</div>
              </div>
          </aside>
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L2" />
      ) : null}
    </div>
  );
}
