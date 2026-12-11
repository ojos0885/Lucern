"use client";

import { useRef } from "react";
import { useTranslation } from "react-i18next";
import { AxiomDerivationView } from "./AxiomDerivationView";
import { BraceTaxonomyView } from "./BraceTaxonomyView";
import { ContrastMatrixView } from "./ContrastMatrixView";
import { useBraceSettlementCoordinator } from "./ElasticBrace";
import type { SheetInteractionContext } from "./sheet-shared";
import type {
  ClozeMode,
  KnowledgeSheetDeck,
  KnowledgeSheetPage,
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
  onJumpToLocator?: (locator: number) => void;
  getScale?: () => number;
  onSettled?: () => void;
  isPrintMode?: boolean;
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
  getScale,
  onSettled,
  isPrintMode = false,
}: KnowledgeSheetPageRendererProps) {
  const { t } = useTranslation();
  const innerRef = useRef<HTMLDivElement>(null);

  useBraceSettlementCoordinator(
    innerRef,
    [page, zoomLevel, clozeMode, revealedClozeIds.size, isPrintMode],
    { getScale, onSettled },
  );

  const ctx: SheetInteractionContext = {
    clozeMode,
    revealedClozeIds,
    onToggleCloze,
    onJumpToLocator,
  };

  const archetypeLabel =
    page.primaryArchetype === "axiom_derivation"
      ? t("knowledgeSheet.archetypeAxiom", { defaultValue: "双向推导体系" })
      : page.primaryArchetype === "contrast_matrix"
        ? t("knowledgeSheet.archetypeMatrix", { defaultValue: "易混对照矩阵" })
        : t("knowledgeSheet.archetypeBrace", { defaultValue: "弹性大括号全景" });

  return (
    <div
      ref={innerRef}
      className="ks-sheet-inner ks-sheet"
      data-zoom={zoomLevel}
      data-page-id={page.pageId}
    >
      <div className="ks-sheet-header">
        <div className="ks-sheet-title-group">
          <h2 className="ks-sheet-title">{page.title || deck.title}</h2>
          {deck.subtitle ? (
            <span className="ks-sheet-subtitle">{deck.subtitle}</span>
          ) : null}
        </div>
        <div className="ks-sheet-meta">
          <span className="ks-subject-tag">{archetypeLabel}</span>
          {page.pageSpan && page.pageSpan.length === 2 ? (
            <span>
              {t("knowledgeSheet.pageSpanBadge", {
                start: page.pageSpan[0],
                end: page.pageSpan[1],
                defaultValue: `p.${page.pageSpan[0]}–${page.pageSpan[1]}`,
              })}
            </span>
          ) : null}
          <span>{`${pageIndex + 1}/${totalPages}`}</span>
        </div>
      </div>

      {page.primaryArchetype === "axiom_derivation" ? (
        <AxiomDerivationView page={page} ctx={ctx} />
      ) : page.primaryArchetype === "contrast_matrix" ? (
        <ContrastMatrixView page={page} ctx={ctx} />
      ) : (
        <BraceTaxonomyView page={page} ctx={ctx} />
      )}
    </div>
  );
}
