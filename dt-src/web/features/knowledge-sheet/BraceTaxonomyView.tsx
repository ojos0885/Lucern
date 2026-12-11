"use client";

import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { BraceSlot } from "./ElasticBrace";
import { InlineMathFormula } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import {
  ClozeTarget,
  FooterModuleBox,
  FormulaFlow,
  FsrsHeatChip,
  MicroExampleCard,
  RedlinePill,
  SmallMultiplesRows,
  SourceAnchorChips,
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
          <span className="ks-slot-head">{node.title}</span>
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
        <span className="ks-slot-tag">{`${node.title || fallbackTag || ""}`}</span>
        <div className="ks-slot-content">
          {node.subtitle ? <InlineMathFormula text={node.subtitle} /> : null}
        </div>
      </div>
    );
  }

  return (
    <div className="ks-slot-row" data-min-zoom={node.zoomLevel} data-node-id={node.id}>
      <span className="ks-slot-tag">{`${node.title}：`}</span>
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
  concept,
  childrenMap,
  ctx,
}: {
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

  const condLines = concept.conditionBadge?.lines?.length
    ? concept.conditionBadge.lines
    : concept.conditionBadge?.latex
      ? [`$${concept.conditionBadge.latex}$`]
      : [];

  return (
    <div
      className="ks-l2-branch"
      data-min-zoom={concept.zoomLevel}
      data-heat={heat ?? "unreviewed"}
      data-node-id={concept.id}
    >
      <div className="ks-brace-node ks-depth-2" data-brace-group="" data-brace-level="2">
        <div className="ks-brace-label-col">
          <div className="ks-concept-title">
            {concept.title}
            {anchorsOnFallback && !concept.formulas?.length ? (
              <SourceAnchorChips
                anchors={anchorsOnFallback}
                onJumpToLocator={ctx.onJumpToLocator}
              />
            ) : null}
          </div>
          {concept.subtitle ? (
            <div className="ks-concept-sub">{concept.subtitle}</div>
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
        </div>

        <BraceSlot level={2} />

        <div className="ks-brace-children ks-children-l3" data-brace-children="">
          <div className="ks-branch-body-grid">
            <div className="ks-branch-text-col">
              {/* Features slot */}
              {concept.slots?.features?.length ? (
                <SmallMultiplesRows
                  slots={{ features: concept.slots.features }}
                  ctx={ctx}
                  trailingAnchors={anchorsOnFeatures}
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
                    {t("knowledgeSheet.slotLaws", { defaultValue: "规律：" })}
                  </span>
                  <div className="ks-slot-content">
                    <FormulaFlow formulas={concept.formulas} ctx={ctx} />
                    {anchorsOnFallback ? (
                      <SourceAnchorChips
                        anchors={anchorsOnFallback}
                        onJumpToLocator={ctx.onJumpToLocator}
                      />
                    ) : null}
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
                <MicroExampleCard example={concept.microExample} />
              ) : null}
            </div>

            {concept.figureCrop ? (
              <div className="ks-branch-fig-col" data-min-zoom="L3">
                <FigureCropRenderer figureCrop={concept.figureCrop} />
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
    const rawPillars = root
      ? map.get(root.id) ?? []
      : page.nodes.filter((n) => n.tier === "pillar" || !n.parentId);
    const sortedPillars = sortNodes(rawPillars.filter((n) => n.id !== root?.id));
    return { rootNode: root, pillars: sortedPillars, childrenMap: map };
  }, [page.nodes]);

  const rootTitle = rootNode?.title || page.title;

  return (
    <div className="ks-archetype-brace" data-testid="ks-archetype-brace-taxonomy">
      <div className="ks-brace-node ks-depth-0" data-brace-group="" data-brace-level="1">
        <div className="ks-brace-label-col">
          <div className="ks-root-spine">
            <div className="ks-root-title-v">{rootTitle}</div>
            {page.coreThesis ? (
              <div className="ks-root-thesis-v">{page.coreThesis}</div>
            ) : null}
          </div>
        </div>

        <BraceSlot level={1} />

        <div className="ks-brace-children ks-children-l1" data-brace-children="">
          {pillars.map((pillar) => {
            const concepts = childrenMap.get(pillar.id) ?? [];
            return (
              <div
                key={pillar.id}
                className="ks-l1-branch"
                data-min-zoom={pillar.zoomLevel}
                data-node-id={pillar.id}
              >
                <div className="ks-brace-node ks-depth-1" data-brace-group="" data-brace-level="1">
                  <div className="ks-brace-label-col">
                    <div className="ks-pillar-title">{pillar.title}</div>
                  </div>
                  <BraceSlot level={1} />
                  <div className="ks-brace-children ks-children-l2" data-brace-children="">
                    {concepts.length > 0 ? (
                      concepts.map((concept) => (
                        <ConceptBranch
                          key={concept.id}
                          concept={concept}
                          childrenMap={childrenMap}
                          ctx={ctx}
                        />
                      ))
                    ) : (
                      <div className="ks-slot-row">
                        <span className="ks-slot-content ks-skeleton-hint">
                          {pillar.subtitle ||
                            t("knowledgeSheet.branchPending", {
                              defaultValue: "正在梳理该知识分支…",
                            })}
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
