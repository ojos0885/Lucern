"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { AnalogyFeedbackAction } from "@/features/pedagogy/model/types";
import type {
  FastAskAnchorRef,
  FastAskSelfRating,
  FastAskTurn,
  PrereqConcept,
} from "@/lib/reading-fast-ask";
import { DrillTreeHeader } from "@/features/drill-tree/components/DrillTreeHeader";
import type { DrillUpgradeAction } from "@/features/drill-tree/components/DrillTreeNodeCard";
import { normalizeConceptCapsuleMath } from "@/features/drill-tree/model/math-stream-guard";
import { getRootNodes } from "@/features/drill-tree/model/tree-utils";
import type { DrillTreeNode } from "@/features/drill-tree/model/types";
import { useDrillTree } from "@/features/drill-tree/store/useDrillTree";

// The store must restore saved branches even when there are no local turns.
// Only a non-empty tree needs the math renderer.
const DrillTreeNodeCard = dynamic(
  () => import("@/features/drill-tree/components/DrillTreeNodeCard").then((module) => module.DrillTreeNodeCard),
  { ssr: false },
);

export type FastAskUpgradeAction = DrillUpgradeAction;
export { normalizeConceptCapsuleMath };

export function FastAskThread({
  turns,
  onAskPrereq,
  onUpgrade,
  onRate,
  onRephrase,
  onRetryTurn,
  onCancel,
  onClear,
  onJumpToAnchor,
  onAnalogyFeedback,
  onSwapAnalogy,
  onSwitchPureMath,
  sessionId,
  workspaceId,
  materialId,
  enableDrillTree,
  onHasNodesChange,
}: {
  turns: FastAskTurn[];
  onAskPrereq: (concept: PrereqConcept, turn: FastAskTurn) => void;
  onUpgrade: (action: FastAskUpgradeAction, turn: FastAskTurn) => void;
  onRate: (turnId: string, rating: FastAskSelfRating) => void;
  onRephrase: (turn: FastAskTurn) => void;
  onRetryTurn?: (id: string) => void;
  onCancel: () => void;
  onClear: () => void;
  onJumpToAnchor?: (anchor: FastAskAnchorRef) => void;
  onAnalogyFeedback?: (action: AnalogyFeedbackAction, turn: FastAskTurn) => void;
  onSwapAnalogy?: (turn: FastAskTurn) => void;
  onSwitchPureMath?: (turn: FastAskTurn) => void;
  sessionId?: string;
  workspaceId?: string;
  materialId?: string;
  enableDrillTree?: boolean;
  onHasNodesChange?: (hasNodes: boolean) => void;
}) {
  const { t, i18n } = useTranslation();
  const language: "zh" | "en" = (i18n?.language || "zh").toLowerCase().startsWith("en")
    ? "en"
    : "zh";

  const {
    scope,
    allNodes,
    childrenMap,
    viewMode,
    toggleViewMode,
    collapsedIds,
    toggleCollapse,
    activeSiblingByParent,
    selectSibling,
    expandedAllSiblingsByParent,
    toggleExpandAllSiblings,
    focusedNodeId,
    focusNode,
    drillFromNode,
    stopNodeStream,
    retryFailedNode,
    dismissFailedNode,
    deleteSubtree,
    clearDrillTree,
    exportMarkdown,
    exportStatus,
    lastBudget,
  } = useDrillTree({
    turns,
    language,
    sessionId,
    workspaceId,
    materialId,
    enableDrillTree,
    rateLimitedMessage: t("v130DrillTree.rateLimitedError"),
    networkErrorMessage: t("v130DrillTree.networkError"),
    genericErrorMessage: t("v130DrillTree.streamError"),
  });

  const rootNodes = useMemo(() => getRootNodes(allNodes), [allNodes]);
  const hasDrillBranches = useMemo(() => allNodes.some((n) => n.depth > 0), [allNodes]);
  const maxTreeDepth = useMemo(
    () => allNodes.reduce((acc, n) => Math.max(acc, n.depth), 0),
    [allNodes],
  );
  const advisoryDepth =
    maxTreeDepth >= 3
      ? Math.max(
          maxTreeDepth,
          lastBudget?.depth_advisory_triggered && lastBudget.depth <= maxTreeDepth
            ? lastBudget.depth
            : maxTreeDepth,
        )
      : null;
  const drillInteractive = scope.active || hasDrillBranches;
  const hasNodes = allNodes.length > 0;

  useEffect(() => {
    onHasNodesChange?.(hasNodes);
  }, [hasNodes, onHasNodesChange]);

  if (!hasNodes) return null;

  const handleClickPrereq = (concept: PrereqConcept, node: DrillTreeNode) => {
    if (drillInteractive || !node.backing_turn) {
      void drillFromNode({
        parentId: node.node_id,
        question: concept.question,
        anchorQuote: concept.label,
        pageNumber: node.page_number,
        contextExcerpt: node.anchor_quote || node.question,
        actionKind: "prereq",
      });
      return;
    }
    onAskPrereq(concept, node.backing_turn);
  };

  const handleStopStream = (nodeId: string, isBackingTurn: boolean) => {
    if (isBackingTurn) {
      onCancel();
      return;
    }
    stopNodeStream(nodeId);
  };

  const handleClearAll = () => {
    clearDrillTree();
    onClear();
  };

  const renderNodes = viewMode === "tree" ? rootNodes : allNodes;

  return (
    <section
      data-testid="reading-fast-ask-thread"
      data-drill-view-mode={viewMode}
      aria-label={t("readingSpeed.fastAsk.badge")}
      className="mb-3 space-y-2.5"
    >
      <DrillTreeHeader
        nodeCount={allNodes.length}
        viewMode={viewMode}
        showTreeControls={true}
        exportStatus={exportStatus}
        onToggleViewMode={toggleViewMode}
        onExportMarkdown={() => {
          void exportMarkdown({ download: true });
        }}
        onSaveNotebook={() => {
          void exportMarkdown({ saveToNotebook: true, download: false });
        }}
        onClear={handleClearAll}
      />

      {advisoryDepth !== null && (
        <div
          data-testid="drill-tree-depth-advisory"
          className="rounded-lg border border-[var(--dt-bridge-ochre)] bg-[var(--dt-bridge-ochre-wash)] px-2.5 py-1.5 text-xs text-[var(--warning-foreground)]"
        >
          {t("v130DrillTree.depthAdvisory", { level: advisoryDepth })}
        </div>
      )}

      <div
        data-testid={viewMode === "tree" ? "drill-tree-view" : "drill-timeline-view"}
        className="space-y-2.5"
      >
        {renderNodes.map((node) => (
          <DrillTreeNodeCard
            key={node.node_id}
            node={node}
            allNodes={allNodes}
            childrenMap={childrenMap}
            mode={viewMode}
            drillInteractive={drillInteractive}
            language={language}
            collapsedIds={collapsedIds}
            activeSiblingByParent={activeSiblingByParent}
            expandedAllSiblingsByParent={expandedAllSiblingsByParent}
            focusedNodeId={focusedNodeId}
            onToggleCollapse={toggleCollapse}
            onSelectSibling={selectSibling}
            onToggleExpandAllSiblings={toggleExpandAllSiblings}
            onFocusNode={focusNode}
            onClickPrereq={handleClickPrereq}
            onRetryNode={retryFailedNode}
            onRetryTurn={onRetryTurn}
            rootStreamActive={turns.some((turn) => turn.streaming)}
            onDismissFailedNode={dismissFailedNode}
            onStopStream={handleStopStream}
            onDeleteSubtree={deleteSubtree}
            onExportSubtree={(rootNodeId) => {
              void exportMarkdown({ rootNodeId, download: true });
            }}
            onUpgrade={onUpgrade}
            onRate={onRate}
            onRephrase={onRephrase}
            onJumpToAnchor={onJumpToAnchor}
            onAnalogyFeedback={onAnalogyFeedback}
            onSwapAnalogy={onSwapAnalogy}
            onSwitchPureMath={onSwitchPureMath}
          />
        ))}
      </div>
    </section>
  );
}
