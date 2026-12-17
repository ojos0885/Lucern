"use client";

import { useTranslation } from "react-i18next";
import { InlineMathFormula } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import {
  ClozeTarget,
  CramCollapsedPill,
  FooterModuleBox,
  FormulaFlow,
  FsrsHeatChip,
  InlineEditableText,
  NodeCoCreationActions,
  NodeCustomNoteRow,
  ProtectedAiSuggestionPill,
  SourceAnchorChips,
  SourceLocatorChip,
  publicSheetTitle,
  type SheetInteractionContext,
} from "./sheet-shared";
import type { CellTone, KnowledgeSheetPage } from "./types";

function toneClass(tone?: CellTone): string | null {
  switch (tone) {
    case "high":
      return "ks-bias-high";
    case "low":
      return "ks-bias-low";
    case "neutral":
      return "ks-bias-neutral";
    case "accent":
      return "ks-core-law";
    default:
      return null;
  }
}

export interface ContrastMatrixViewProps {
  page: KnowledgeSheetPage;
  ctx: SheetInteractionContext;
}

export function ContrastMatrixView({ page, ctx }: ContrastMatrixViewProps) {
  const { t } = useTranslation();
  const groups = page.contrastMatrix?.groups ?? [];
  const nodeById = new Map(page.nodes.map((n) => [n.id, n]));

  const rootNodes = page.nodes.filter((n) => n.tier === "root");
  const primaryRoot = rootNodes[0] ?? null;
  const showRootCaption = groups.length === 0;

  return (
    <div
      className="ks-archetype-matrix"
      data-testid="ks-archetype-contrast-matrix"
      data-node-id={primaryRoot?.id}
    >
      {rootNodes.map((root) => {
        const cleanRootTitle = publicSheetTitle(root.title);
        if (!showRootCaption || !cleanRootTitle) {
          return root.id === primaryRoot?.id ? null : (
            <span key={root.id} data-node-id={root.id} className="sr-only">
              {cleanRootTitle}
            </span>
          );
        }
        return (
          <div key={root.id} data-node-id={root.id} className="ks-matrix-root-caption">
            <InlineMathFormula text={cleanRootTitle} />
          </div>
        );
      })}
      <div className="ks-matrix-stack">
        {groups.map((grp) => (
          <section key={grp.groupId} className="ks-matrix-group">
            <div className="ks-matrix-section-head">
              <h3>
                <InlineMathFormula text={grp.title} />
              </h3>
              {grp.subtitle ? (
                <span>
                  <InlineMathFormula text={grp.subtitle} />
                </span>
              ) : null}
            </div>
            <div className="ks-matrix-scroll">
            <table className="ks-matrix-table">
              <thead>
                <tr>
                  <th>
                    {t("knowledgeSheet.matrixItemHeader", {
                      defaultValue: "对照项 / 模型",
                    })}
                  </th>
                  {grp.columns.map((col) => (
                    <th key={col.key}>
                      <InlineMathFormula text={col.label} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {grp.rows.map((row) => {
                  const linkedNode = row.nodeId ? nodeById.get(row.nodeId) : undefined;
                  const rowHeat = linkedNode?.fsrsMetrics?.heatTier ?? row.heatTier;
                  const cramKey = row.nodeId || row.rowId;
                  const displayLabel = linkedNode?.title || row.itemLabel;

                  if (row.nodeId && ctx.userOverrides?.nodes?.[row.nodeId]?.hidden) {
                    return null;
                  }

                  if (
                    ctx.cramActive &&
                    rowHeat === "mastered" &&
                    !ctx.expandedMasteredIds?.has(cramKey)
                  ) {
                    return (
                      <tr
                        key={row.rowId}
                        className="ks-matrix-row-collapsed"
                        data-min-zoom={row.zoomLevel ?? "L1"}
                        data-heat="mastered"
                        data-cram-collapsed="true"
                        data-row-id={row.rowId}
                      >
                        <td colSpan={grp.columns.length + 1}>
                          <CramCollapsedPill
                            nodeId={cramKey}
                            title={displayLabel}
                            metrics={linkedNode?.fsrsMetrics}
                            heatTier={rowHeat}
                            isPrintMode={ctx.isPrintMode}
                            onExpand={(id) => ctx.onToggleMasteredNode?.(id)}
                          />
                        </td>
                      </tr>
                    );
                  }

                  const isCramCritical = Boolean(ctx.cramActive && rowHeat === "critical");

                  return (
                    <tr
                      key={row.rowId}
                      className={isCramCritical ? "is-cram-critical" : undefined}
                      data-min-zoom={row.zoomLevel ?? "L1"}
                      data-heat={rowHeat ?? "unreviewed"}
                      data-cram-critical={isCramCritical ? "true" : undefined}
                      data-node-id={linkedNode?.id}
                      data-row-id={row.rowId}
                    >
                      <td className="ks-matrix-item-cell">
                        <div className="ks-circuit-thumb">
                          {row.figureCrop || linkedNode?.figureCrop ? (
                            <FigureCropRenderer
                              figureCrop={linkedNode?.figureCrop ?? row.figureCrop}
                              materialId={ctx.materialId}
                              compact
                              eager={Boolean(ctx.isPrintMode)}
                            />
                          ) : null}
                          <div>
                            <div>
                              <InlineEditableText
                                value={displayLabel}
                                editable={Boolean(row.nodeId && ctx.onInlineEdit)}
                                testId={row.nodeId ? `ks-edit-title-${row.nodeId}` : undefined}
                                ariaLabel={t("knowledgeSheet.editTitleAria", {
                                  defaultValue: "双击编辑节点标题",
                                })}
                                onCommit={(nextVal) => {
                                  if (row.nodeId) {
                                    ctx.onInlineEdit?.(row.nodeId, { titleOverride: nextVal });
                                  }
                                }}
                              >
                                <InlineMathFormula text={displayLabel} />
                              </InlineEditableText>{" "}
                              {linkedNode?.sourceAnchors?.length ? (
                                <SourceAnchorChips
                                  compact
                                  nodeId={linkedNode.id}
                                  anchors={linkedNode.sourceAnchors}
                                  onJumpToLocator={ctx.onJumpToLocator}
                                />
                              ) : (
                                <SourceLocatorChip
                                  nodeId={linkedNode?.id ?? row.nodeId}
                                  locator={row.sourceLocator}
                                  onJumpToLocator={ctx.onJumpToLocator}
                                />
                              )}
                            </div>
                            <div className="ks-matrix-row-meta">
                              <FsrsHeatChip
                                metrics={linkedNode?.fsrsMetrics}
                                heatTier={rowHeat}
                              />
                              {linkedNode ? (
                                <NodeCoCreationActions
                                  pageId={page.pageId}
                                  node={linkedNode}
                                  ctx={ctx}
                                />
                              ) : null}
                              {ctx.cramActive && rowHeat === "mastered" && ctx.onToggleMasteredNode ? (
                                <button
                                  type="button"
                                  className="ks-mini-action"
                                  onClick={() => ctx.onToggleMasteredNode?.(cramKey)}
                                >
                                  {t("knowledgeSheet.cramCollapseBtn", { defaultValue: "收起" })}
                                </button>
                              ) : null}
                            </div>
                            {row.nodeId ? (
                              <>
                                <ProtectedAiSuggestionPill nodeId={row.nodeId} ctx={ctx} />
                                <NodeCustomNoteRow nodeId={row.nodeId} ctx={ctx} />
                              </>
                            ) : null}
                          </div>
                        </div>
                      </td>
                      {grp.columns.map((col) => {
                        const cellText =
                          col.isRedlineColumn && linkedNode?.redline?.text
                            ? linkedNode.redline.text
                            : row.cells[col.key] ?? "";
                        const tone = row.cellTones?.[col.key];
                        const note = row.cellNotes?.[col.key];
                        const isFormulaCol =
                          col.key === "formula" || /formula|expr/i.test(col.key);
                        const clozeKind = isFormulaCol ? "formula" : "redline";
                        const hintText = isFormulaCol
                          ? t("knowledgeSheet.clozeHintFormula", {
                              defaultValue: "点击回忆公式",
                            })
                          : col.isRedlineColumn
                            ? t("knowledgeSheet.clozeHintRedline", {
                                defaultValue: "点击回忆前提红线",
                              })
                            : t("knowledgeSheet.clozeHintCell", {
                                label: col.label,
                                defaultValue: `点击回忆${col.label}`,
                              });
                        const printHint = t("knowledgeSheet.clozePrintCell", {
                          label: col.label,
                          defaultValue: `填空 · ${col.label}`,
                        });

                        const renderedValue = (
                          <InlineEditableText
                            value={cellText}
                            editable={Boolean(
                              col.isRedlineColumn && row.nodeId && ctx.onInlineEdit,
                            )}
                            testId={
                              col.isRedlineColumn && row.nodeId
                                ? `ks-edit-redline-${row.nodeId}`
                                : undefined
                            }
                            ariaLabel={t("knowledgeSheet.editRedlineAria", {
                              defaultValue: "双击编辑前提红线",
                            })}
                            onCommit={(nextVal) => {
                              if (row.nodeId) {
                                ctx.onInlineEdit?.(row.nodeId, {
                                  redlineOverride: nextVal,
                                });
                              }
                            }}
                          >
                            <ClozeTarget
                              id={`${row.rowId}_${col.key}`}
                              kind={clozeKind}
                              clozeMode={ctx.clozeMode}
                              clozeable={Boolean(col.isClozeTarget)}
                              revealedIds={ctx.revealedClozeIds}
                              onToggle={ctx.onToggleCloze}
                              hintText={hintText}
                              printHintText={printHint}
                            >
                              <InlineMathFormula text={cellText} />
                            </ClozeTarget>
                          </InlineEditableText>
                        );

                        if (isFormulaCol && linkedNode?.formulas?.length &&
                            linkedNode.formulas.every(f => cellText.includes(f.latex))) {
                          return <td key={col.key}><FormulaFlow formulas={linkedNode.formulas} ctx={ctx} /></td>;
                        }
                        const cls = toneClass(tone) ?? (isFormulaCol ? "ks-core-law" : null);

                        return (
                          <td key={col.key}>
                            {cls ? (
                              <span className={cls}>{renderedValue}</span>
                            ) : (
                              renderedValue
                            )}
                            {note ? (
                              <span className="ks-cell-note">
                                <InlineMathFormula text={note} />
                              </span>
                            ) : null}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
            </div>
          </section>
        ))}
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L2" />
      ) : null}
    </div>
  );
}
