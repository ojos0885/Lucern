"use client";

import { useTranslation } from "react-i18next";
import { InlineMathFormula } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import {
  ClozeTarget,
  FooterModuleBox,
  FsrsHeatChip,
  SourceLocatorChip,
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

  return (
    <div className="ks-archetype-matrix" data-testid="ks-archetype-contrast-matrix">
      <div className="ks-matrix-stack">
        {groups.map((grp) => (
          <section key={grp.groupId} className="ks-matrix-group">
            <div className="ks-matrix-section-head">
              <h3>{grp.title}</h3>
              {grp.subtitle ? <span>{grp.subtitle}</span> : null}
            </div>
            <table className="ks-matrix-table">
              <thead>
                <tr>
                  <th>
                    {t("knowledgeSheet.matrixItemHeader", {
                      defaultValue: "对照项 / 模型",
                    })}
                  </th>
                  {grp.columns.map((col) => (
                    <th key={col.key}>{col.label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {grp.rows.map((row) => (
                  <tr
                    key={row.rowId}
                    data-min-zoom={row.zoomLevel ?? "L1"}
                    data-heat={row.heatTier ?? "unreviewed"}
                    data-row-id={row.rowId}
                  >
                    <td className="ks-matrix-item-cell">
                      <div className="ks-circuit-thumb">
                        {row.figureCrop ? (
                          <FigureCropRenderer figureCrop={row.figureCrop} compact />
                        ) : null}
                        <div>
                          <div>
                            <InlineMathFormula text={row.itemLabel} />{" "}
                            <SourceLocatorChip
                              locator={row.sourceLocator}
                              onJumpToLocator={ctx.onJumpToLocator}
                            />
                          </div>
                          <FsrsHeatChip heatTier={row.heatTier} />
                        </div>
                      </div>
                    </td>
                    {grp.columns.map((col) => {
                      const cellText = row.cells[col.key] ?? "";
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
                      );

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
                ))}
              </tbody>
            </table>
          </section>
        ))}
      </div>

      {page.footerModule ? (
        <FooterModuleBox footer={page.footerModule} minZoom="L2" />
      ) : null}
    </div>
  );
}
