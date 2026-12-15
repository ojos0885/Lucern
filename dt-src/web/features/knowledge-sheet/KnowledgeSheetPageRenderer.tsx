"use client";

import type { SheetSourceJump } from "./types";

import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { AxiomDerivationView } from "./AxiomDerivationView";
import { BraceTaxonomyView } from "./BraceTaxonomyView";
import { ChronoCausalLaneView } from "./ChronoCausalLaneView";
import { ContrastMatrixView } from "./ContrastMatrixView";
import { DecisionRouterView } from "./DecisionRouterView";
import { useBraceSettlementCoordinator } from "./ElasticBrace";
import { PathwayWebView } from "./PathwayWebView";
import { FormulaFlow } from "./sheet-shared";
import { InlineMathFormula } from "./InlineMathFormula";
import { missingSheetContent } from "./contentCoverage";
import {
  isRedundantRootTitle,
  publicSheetTitle,
  type SheetInteractionContext,
} from "./sheet-shared";
import type { ProtectedAiSuggestion } from "./useSheetOverrides";
import type {
  ClozeMode,
  FigureCropRef,
  KnowledgeSheetDeck,
  KnowledgeSheetPage,
  NodePatch,
  SheetNode,
  ZoomLevel,
} from "./types";

export interface KnowledgeSheetPageRendererProps {
  deck: KnowledgeSheetDeck;
  page: KnowledgeSheetPage;
  pageIndex: number;
  totalPages: number;
  zoomLevel: ZoomLevel;
  clozeMode: ClozeMode;
  revealedClozeIds: ReadonlySet<string>;
  onToggleCloze: (id: string) => void;
  onJumpToLocator?: SheetSourceJump;
  onJumpToPage?: (pageId: string) => void;
  knownPageIds?: ReadonlySet<string>;
  getScale?: () => number;
  onSettled?: () => void;
  isPrintMode?: boolean;
  isStreaming?: boolean;
  materialId?: string;
  cramActive?: boolean;
  expandedMasteredIds?: ReadonlySet<string>;
  onToggleMasteredNode?: (nodeId: string) => void;
  onInlineEdit?: (nodeId: string, patch: Partial<NodePatch>) => void;
  onOpenBranchExpand?: (pageId: string, node: SheetNode) => void;
  onSelectFigure?: (nodeId: string, fig: FigureCropRef) => void;
  onOpenManualCrop?: (nodeId: string, locator: number) => void;
  onPinMistake?: (nodeId: string, pinnedIds: number[]) => void;
  protectedSuggestions?: Record<string, ProtectedAiSuggestion>;
  onAdoptAiSuggestion?: (nodeId: string) => void;
  onDismissAiSuggestion?: (nodeId: string) => void;
}

export function KnowledgeSheetPageRenderer({
  deck,
  page,
  pageIndex,
  totalPages,
  zoomLevel,
  clozeMode,
  revealedClozeIds,
  onToggleCloze,
  onJumpToLocator,
  onJumpToPage,
  knownPageIds,
  getScale,
  onSettled,
  isPrintMode = false,
  isStreaming = false,
  materialId,
  cramActive = false,
  expandedMasteredIds,
  onToggleMasteredNode,
  onInlineEdit,
  onOpenBranchExpand,
  onSelectFigure,
  onOpenManualCrop,
  onPinMistake,
  protectedSuggestions,
  onAdoptAiSuggestion,
  onDismissAiSuggestion,
}: KnowledgeSheetPageRendererProps) {
  const { t } = useTranslation();
  const innerRef = useRef<HTMLDivElement>(null);
  const [supplement, setSupplement] = useState<KnowledgeSheetPage["nodes"]>([]);
  useLayoutEffect(() => {
    const root = innerRef.current;
    if (!root) return;
    const missing = zoomLevel === "L3" && !cramActive
      ? missingSheetContent(root, page, true) : [];
    // eslint-disable-next-line react-hooks/set-state-in-effect -- DOM coverage check requires layout measurement via innerRef
    setSupplement(missing);
  }, [page, zoomLevel, clozeMode, cramActive]);

  useBraceSettlementCoordinator(
    innerRef,
    [
      page,
      zoomLevel,
      clozeMode,
      revealedClozeIds.size,
      isPrintMode,
      cramActive,
      expandedMasteredIds?.size ?? 0,
    ],
    { getScale, onSettled },
  );

  const resolvedKnownPageIds = useMemo(
    () => knownPageIds ?? new Set(deck.pages.map((p) => p.pageId)),
    [knownPageIds, deck.pages],
  );

  const ctx: SheetInteractionContext = {
    materialId: materialId || deck.sources?.[0]?.materialId,
    isPrintMode,
    isStreaming,
    clozeMode,
    revealedClozeIds,
    onToggleCloze,
    onJumpToLocator,
    onJumpToPage,
    knownPageIds: resolvedKnownPageIds,
    overviewPages: isPrintMode && deck.atlasOverviewPageId === page.pageId ? deck.pages : undefined,
    userOverrides: deck.userOverrides,
    cramActive,
    expandedMasteredIds,
    onToggleMasteredNode,
    onInlineEdit,
    onOpenBranchExpand,
    onSelectFigure,
    onOpenManualCrop,
    onPinMistake,
    protectedSuggestions,
    onAdoptAiSuggestion,
    onDismissAiSuggestion,
  };

  const archetypeLabel =
    page.primaryArchetype === "axiom_derivation"
      ? t("knowledgeSheet.archetypeAxiom", { defaultValue: "双向推导体系" })
      : page.primaryArchetype === "contrast_matrix"
        ? t("knowledgeSheet.archetypeMatrix", { defaultValue: "易混对照矩阵" })
        : page.primaryArchetype === "decision_router"
          ? t("knowledgeSheet.archetypeDecision", { defaultValue: "审题决策路由" })
          : page.primaryArchetype === "pathway_web"
            ? t("knowledgeSheet.archetypePathway", { defaultValue: "转化路径网" })
            : page.primaryArchetype === "chrono_causal_lane"
              ? t("knowledgeSheet.archetypeChrono", { defaultValue: "时空因果泳道" })
              : t("knowledgeSheet.archetypeBrace", { defaultValue: "弹性大括号全景" });

  const displayPageTitle = publicSheetTitle(page.title || deck.title);
  const displayCoreThesis = (page.coreThesis ?? "").trim();
  const rawDeckSubtitle = (deck.subtitle ?? "").trim();
  const displayDeckSubtitle =
    rawDeckSubtitle &&
    !displayCoreThesis &&
    !isRedundantRootTitle(rawDeckSubtitle, displayPageTitle)
      ? rawDeckSubtitle
      : "";

  return (
    <div
      ref={innerRef}
      className="ks-sheet-inner ks-sheet"
      data-zoom={zoomLevel}
      data-page-id={page.pageId}
      data-cloze-active={clozeMode !== "none" ? "true" : undefined}
    >
      <header className="ks-sheet-header">
        <div className="ks-sheet-title-col">
          <div className="ks-sheet-title-group">
            <h2 className="ks-sheet-title">
              <InlineMathFormula text={displayPageTitle} />
            </h2>
            {displayDeckSubtitle ? (
              <span className="ks-sheet-subtitle">
                <InlineMathFormula text={displayDeckSubtitle} />
              </span>
            ) : null}
          </div>
          {displayCoreThesis ? (
            <p className="ks-sheet-thesis">
              <InlineMathFormula text={displayCoreThesis} />
            </p>
          ) : null}
        </div>
        <div className="ks-sheet-meta">
          <span className="ks-subject-tag">{archetypeLabel}</span>
          {page.pageSpan && page.pageSpan.length === 2 ? (
            <span className="ks-sheet-span">
              {t("knowledgeSheet.pageSpanBadge", {
                start: page.pageSpan[0],
                end: page.pageSpan[1],
                defaultValue: `p.${page.pageSpan[0]}–${page.pageSpan[1]}`,
              })}
            </span>
          ) : null}
          <span className="ks-sheet-page-num">{`${pageIndex + 1}/${totalPages}`}</span>
        </div>
      </header>

      {page.primaryArchetype === "axiom_derivation" ? (
        <AxiomDerivationView page={page} ctx={ctx} />
      ) : page.primaryArchetype === "contrast_matrix" ? (
        <ContrastMatrixView page={page} ctx={ctx} />
      ) : page.primaryArchetype === "decision_router" ? (
        <DecisionRouterView page={page} ctx={ctx} />
      ) : page.primaryArchetype === "pathway_web" ? (
        <PathwayWebView page={page} ctx={ctx} />
      ) : page.primaryArchetype === "chrono_causal_lane" ? (
        <ChronoCausalLaneView page={page} ctx={ctx} />
      ) : (
        <BraceTaxonomyView page={page} ctx={ctx} />
      )}
      {supplement.length > 0 && (() => {
        const seenSlotTexts = new Set<string>();
        return (
          <section className="ks-supplement-section" data-ks-supplement="">
            <h3 className="ks-supplement-heading">{t("knowledgeSheet.additionalItems", { defaultValue: "补充条目" })}</h3>
            <div className="ks-supplement-list">
              {supplement.map((node) => {
                const rawTexts = node.slots ? Object.values(node.slots).flat() : [];
                const uniqueTexts = rawTexts.filter((txt) => {
                  const norm = txt.replace(/\s+/g, "").toLowerCase();
                  if (!norm) return false;
                  if (norm.length >= 24 && seenSlotTexts.has(norm)) return false;
                  if (norm.length >= 24) seenSlotTexts.add(norm);
                  return true;
                });
                return (
                  <div key={node.id} className="ks-supplement-item" data-node-id={node.id}>
                    <div className="ks-supplement-item-title">
                      <InlineMathFormula text={node.title} />
                    </div>
                    {node.formulas?.length ? <FormulaFlow formulas={node.formulas} ctx={ctx} /> : null}
                    {uniqueTexts.length > 0 ? (
                      <div className="ks-supplement-item-body">
                        {uniqueTexts.map((text, index) => (
                          <div key={index} className="ks-supplement-item-line">
                            <InlineMathFormula text={text} />
                          </div>
                        ))}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          </section>
        );
      })()}
    </div>
  );
}
