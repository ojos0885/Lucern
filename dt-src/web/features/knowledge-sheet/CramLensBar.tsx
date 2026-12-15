"use client";

import { useMemo } from "react";
import { BookmarkPlus, Filter, Layers, Loader2, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import type {
  KnowledgeSheetDeck,
  KnowledgeSheetHeatmapSummary,
  SaveSheetOutcomeResponse,
  StageSheetCardsResponse,
} from "./types";

export function computeCramStats(
  deck: KnowledgeSheetDeck,
  heatmapSummary?: KnowledgeSheetHeatmapSummary | null,
): { criticalCount: number; masteredIds: string[] } {
  let critical = 0;
  const mastered: string[] = [];
  for (const page of deck.pages) {
    for (const node of page.nodes) {
      if (node.tier === "root") continue;
      const tier = node.fsrsMetrics?.heatTier;
      if (tier === "critical") critical += 1;
      else if (tier === "mastered") mastered.push(node.id);
    }
    for (const grp of page.contrastMatrix?.groups ?? []) {
      for (const row of grp.rows) {
        if (row.heatTier === "critical") critical += 1;
        else if (row.heatTier === "mastered") {
          const key = row.nodeId || row.rowId;
          if (!mastered.includes(key)) mastered.push(key);
        }
      }
    }
  }
  return {
    criticalCount: heatmapSummary?.critical_nodes ?? critical,
    masteredIds: mastered,
  };
}

export interface CramLensBarProps {
  deck: KnowledgeSheetDeck;
  cramActive: boolean;
  onToggleCram: () => void;
  expandedMasteredIds: ReadonlySet<string>;
  onToggleMasteredNode: (nodeId: string) => void;
  onStageCriticalCards: () => Promise<void> | void;
  stagingBusy?: boolean;
  onSaveToOutcomes: () => Promise<void> | void;
  savingOutcome?: boolean;
  heatmapSummary?: KnowledgeSheetHeatmapSummary | null;
  lastStagedResult?: StageSheetCardsResponse | null;
  lastOutcomeResult?: SaveSheetOutcomeResponse | null;
  compactRail?: boolean;
}

export function CramLensBar({
  deck,
  cramActive,
  onToggleCram,
  expandedMasteredIds,
  onToggleMasteredNode,
  onStageCriticalCards,
  stagingBusy = false,
  onSaveToOutcomes,
  savingOutcome = false,
  heatmapSummary,
  lastStagedResult,
  lastOutcomeResult,
  compactRail = false,
}: CramLensBarProps) {
  const { t } = useTranslation();

  const { criticalCount, masteredIds } = useMemo(
    () => computeCramStats(deck, heatmapSummary),
    [deck, heatmapSummary],
  );

  const collapsedCount = cramActive
    ? masteredIds.filter((id) => !expandedMasteredIds.has(id)).length
    : 0;

  return (
    <div
      className={`ks-cram-bar ${cramActive ? "is-active" : ""}${compactRail ? " is-compact-rail" : ""}`}
      data-testid="ks-cram-lens-bar"
    >
      <div className="ks-cram-bar-left">
        <button
          type="button"
          className={`ks-pill-btn ks-cram-toggle ${cramActive ? "is-active" : ""}`}
          data-testid="ks-cram-toggle-btn"
          aria-pressed={cramActive}
          onClick={onToggleCram}
        >
          <Filter size={13} aria-hidden="true" />
          <span>
            {cramActive
              ? t("knowledgeSheet.cramLensActive", { defaultValue: "考前瘦身态：已开启" })
              : t("knowledgeSheet.cramLensToggle", { defaultValue: "考前瘦身态" })}
          </span>
        </button>

        {!compactRail && cramActive ? (
          <span className="ks-cram-summary" data-testid="ks-cram-summary">
            {t("knowledgeSheet.cramSummaryText", {
              critical: criticalCount,
              collapsed: collapsedCount,
              defaultValue: `聚焦 ${criticalCount} 个高危枝 · 已折叠 ${collapsedCount} 个稳固枝`,
            })}
          </span>
        ) : null}

        {!compactRail && cramActive && expandedMasteredIds.size > 0 ? (
          <button
            type="button"
            className="ks-mini-action"
            data-testid="ks-cram-collapse-all-btn"
            onClick={() => {
              for (const id of Array.from(expandedMasteredIds)) {
                onToggleMasteredNode(id);
              }
            }}
          >
            {t("knowledgeSheet.cramCollapseExpanded", {
              defaultValue: "收起已展开稳固枝",
            })}
          </button>
        ) : null}
      </div>

      <div className="ks-cram-bar-right">
        <button
          type="button"
          className="ks-pill-btn"
          data-testid="ks-stage-critical-btn"
          disabled={stagingBusy || criticalCount === 0}
          onClick={() => void onStageCriticalCards()}
        >
          {stagingBusy ? (
            <Loader2
              size={13}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
          ) : (
            <Sparkles size={13} aria-hidden="true" />
          )}
          <span>
            {t("knowledgeSheet.stageCriticalCardsBtn", {
              count: criticalCount,
              defaultValue: `高危枝转记忆闪卡 (${criticalCount})`,
            })}
          </span>
        </button>

        <button
          type="button"
          className="ks-pill-btn"
          data-testid="ks-save-outcome-btn"
          disabled={savingOutcome}
          onClick={() => void onSaveToOutcomes()}
        >
          {savingOutcome ? (
            <Loader2
              size={13}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
          ) : (
            <BookmarkPlus size={13} aria-hidden="true" />
          )}
          <span>
            {t("knowledgeSheet.saveOutcomeBtn", {
              defaultValue: "存为学习成果 & 双链",
            })}
          </span>
        </button>
      </div>

      {!compactRail && lastStagedResult ? (
        <div
          className="ks-cram-feedback"
          data-testid="ks-staged-feedback"
          role="status"
        >
          <Layers size={12} aria-hidden="true" />
          <span>
            {t("knowledgeSheet.stagedCardsResult", {
              created: lastStagedResult.created_count,
              dedup: lastStagedResult.deduplicated_count,
              defaultValue: `已推送 ${lastStagedResult.created_count} 张闪卡至复习收件箱（去重 ${lastStagedResult.deduplicated_count}）`,
            })}
          </span>
          {lastStagedResult.over_daily_soft_cap && lastStagedResult.advisory ? (
            <span className="ks-cram-advisory">{lastStagedResult.advisory}</span>
          ) : null}
        </div>
      ) : null}

      {!compactRail && lastOutcomeResult ? (
        <div
          className="ks-cram-feedback is-outcome"
          data-testid="ks-outcome-feedback"
          role="status"
        >
          <BookmarkPlus size={12} aria-hidden="true" />
          <span>
            {t("knowledgeSheet.savedOutcomeResult", {
              title: lastOutcomeResult.title,
              links: lastOutcomeResult.links_indexed,
              defaultValue: `已保存到学习成果「${lastOutcomeResult.title}」并索引 ${lastOutcomeResult.links_indexed} 条双向链接`,
            })}
          </span>
        </div>
      ) : null}
    </div>
  );
}
