"use client";

import { useMemo } from "react";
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
              <span>{node.title}</span>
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
                  <PureTexFormula latex={centerFormula.latex} />
                </ClozeTarget>
              </>
            ) : null}
          </span>
          <FsrsHeatChip metrics={node.fsrsMetrics} />
          <SourceAnchorChips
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
            <span>{node.title}</span>
          </InlineEditableText>
        </span>
        <FsrsHeatChip metrics={node.fsrsMetrics} />
        <SourceAnchorChips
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

  const { up2, up1, center, down1, down2, edgeMap } = useMemo(() => {
    const centerId = page.layoutConfig?.centerAxiomNodeId;
    const sorted = [...page.nodes].sort(
      (a, b) => (a.orderIndex ?? 0) - (b.orderIndex ?? 0),
    );

    const byAxis = (pos: SheetNode["axisPosition"]) =>
      sorted.filter((n) => n.axisPosition === pos);

    const centerNode =
      sorted.find((n) => n.id === centerId) ??
      sorted.find((n) => n.axisPosition === "center") ??
      sorted[0] ??
      null;

    const u2 = byAxis("up_2")[0] ?? null;
    const u1 = byAxis("up_1")[0] ?? null;
    const d1 = byAxis("down_1")[0] ?? null;
    const d2 = byAxis("down_2")[0] ?? null;

    const findEdge = (a: SheetNode | null, b: SheetNode | null, kind: "derives_up" | "derives_down") => {
      if (!a || !b) return undefined;
      return (
        page.edges.find(
          (e) =>
            (e.source === a.id && e.target === b.id) ||
            (e.source === b.id && e.target === a.id),
        ) ??
        page.edges.find((e) => e.kind === kind && (e.target === b.id || e.source === a.id))
      );
    };

    return {
      up2: u2,
      up1: u1,
      center: centerNode,
      down1: d1,
      down2: d2,
      edgeMap: {
        u2_u1: findEdge(u1, u2, "derives_up"),
        u1_c: findEdge(centerNode, u1, "derives_up"),
        c_d1: findEdge(centerNode, d1, "derives_down"),
        d1_d2: findEdge(d1, d2, "derives_down"),
      },
    };
  }, [page.nodes, page.edges, page.layoutConfig?.centerAxiomNodeId]);

  const upLabel =
    page.layoutConfig?.upwardAxisLabel ||
    t("knowledgeSheet.defaultUpAxisLabel", { defaultValue: "动量 / 上行联系" });
  const downLabel =
    page.layoutConfig?.downwardAxisLabel ||
    t("knowledgeSheet.defaultDownAxisLabel", { defaultValue: "能量 / 下行联系" });

  return (
    <div className="ks-archetype-axiom" data-testid="ks-archetype-axiom-derivation">
      <div className="ks-axiom-layout" data-axiom-layout="">
        <div className="ks-axiom-main">
          {up2 ? (
            <AxiomTierBlock pageId={page.pageId} node={up2} role="up_2" isCenter={false} ctx={ctx} />
          ) : null}
          {up2 && up1 ? (
            <DerivArrow direction="up" edge={edgeMap.u2_u1} ctx={ctx} />
          ) : null}
          {up1 ? (
            <AxiomTierBlock pageId={page.pageId} node={up1} role="up_1" isCenter={false} ctx={ctx} />
          ) : null}
          {up1 && center ? (
            <DerivArrow direction="up" edge={edgeMap.u1_c} ctx={ctx} />
          ) : null}
          {center ? (
            <AxiomTierBlock pageId={page.pageId} node={center} role="center" isCenter ctx={ctx} />
          ) : null}
          {center && down1 ? (
            <DerivArrow direction="down" edge={edgeMap.c_d1} ctx={ctx} />
          ) : null}
          {down1 ? (
            <AxiomTierBlock pageId={page.pageId} node={down1} role="down_1" isCenter={false} ctx={ctx} />
          ) : null}
          {down1 && down2 ? (
            <DerivArrow direction="down" edge={edgeMap.d1_d2} ctx={ctx} />
          ) : null}
          {down2 ? (
            <AxiomTierBlock pageId={page.pageId} node={down2} role="down_2" isCenter={false} ctx={ctx} />
          ) : null}
        </div>

        {(up1 || up2 || down1 || down2) ? (
          <aside
            className="ks-axiom-rail"
            data-axiom-rail=""
            aria-label={t("knowledgeSheet.axiomRailAria", {
              defaultValue: "体系对称轴标注",
            })}
          >
            {(up1 || up2) ? (
              <div className="ks-rail-bracket" data-rail-span="up">
                <div data-rail-svg="" />
                <div className="ks-rail-label">{upLabel}</div>
              </div>
            ) : null}
            {(down1 || down2) ? (
              <div className="ks-rail-bracket" data-rail-span="down">
                <div data-rail-svg="" />
                <div className="ks-rail-label">{downLabel}</div>
              </div>
            ) : null}
          </aside>
        ) : null}
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L2" />
      ) : null}
    </div>
  );
}
