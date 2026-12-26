"use client";

import Tooltip from "@/shared/ui/Tooltip";
import { useEffect, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Copy,
  CornerUpLeft,
  Download,
  HelpCircle,
  ListChecks,
  MapPin,
  RefreshCw,
  Sigma,
  Square,
  ThumbsUp,
  Trash2,
  Waypoints,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText, safeMathSlice } from "@/shared/ui/InlineMathText";
import { AnalogyFeedbackStrip } from "@/features/pedagogy/components/AnalogyFeedbackStrip";
import type { AnalogyFeedbackAction } from "@/features/pedagogy/model/types";
import { copyText } from "@/lib/clipboard";
import type {
  FastAskAnchorRef,
  FastAskSelfRating,
  FastAskTurn,
  PrereqConcept,
} from "@/lib/reading-fast-ask";
import type { DrillActionKind, DrillTreeNode } from "../model/types";
import {
  formatBreadcrumbMathPreview,
  normalizeConceptCapsuleMath,
  sanitizeStreamingMathDisplay,
} from "../model/math-stream-guard";
import { resolveNodePrereqConcepts } from "../model/prereq-extractor";
import { countDescendants, getAncestorChain, readingJumpTargets } from "../model/tree-utils";
import { FeynmanTriggerButton } from "@/features/feynman/FeynmanTriggerButton";

function AnswerPending() {
  const { t } = useTranslation();
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), 12_000);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <p role="status" className="text-xs text-[var(--muted-foreground)]">
      {slow ? t("readingSpeed.fastAsk.waiting") : t("readingSpeed.fastAsk.streaming")}
    </p>
  );
}

export type DrillUpgradeAction = "derivation" | "visual" | "quiz";

export interface DrillTreeNodeCardProps {
  node: DrillTreeNode;
  allNodes: DrillTreeNode[];
  childrenMap: Map<string, DrillTreeNode[]>;
  mode: "tree" | "timeline";
  drillInteractive: boolean;
  language: "zh" | "en";
  collapsedIds: Set<string>;
  activeSiblingByParent: Record<string, string>;
  expandedAllSiblingsByParent: Record<string, boolean>;
  focusedNodeId: string | null;
  onToggleCollapse: (nodeId: string) => void;
  onSelectSibling: (parentId: string, childId: string) => void;
  onToggleExpandAllSiblings: (parentId: string) => void;
  onFocusNode: (nodeId: string) => void;
  onClickPrereq: (concept: PrereqConcept, node: DrillTreeNode) => void;
  onRetryNode: (nodeId: string) => void;
  onRetryTurn?: (id: string) => void;
  rootStreamActive?: boolean;
  onDismissFailedNode: (nodeId: string) => void;
  onStopStream: (nodeId: string, isBackingTurn: boolean) => void;
  onDeleteSubtree: (nodeId: string) => void;
  onExportSubtree: (nodeId: string) => void;
  onUpgrade: (action: DrillUpgradeAction, turn: FastAskTurn) => void;
  onRate: (turnId: string, rating: FastAskSelfRating) => void;
  onRephrase: (turn: FastAskTurn) => void;
  onJumpToAnchor?: (anchor: FastAskAnchorRef) => void;
  onAnalogyFeedback?: (action: AnalogyFeedbackAction, turn: FastAskTurn) => void;
  onSwapAnalogy?: (turn: FastAskTurn) => void;
  onSwitchPureMath?: (turn: FastAskTurn) => void;
}

function actionKindLabelKey(kind: DrillActionKind): string {
  switch (kind) {
    case "prereq":
      return "v130DrillTree.actionPrereq";
    case "counterexample":
      return "v130DrillTree.actionCounterexample";
    case "plain":
      return "v130DrillTree.actionPlain";
    case "formula_step":
      return "v130DrillTree.actionFormulaStep";
    case "drill":
      return "v130DrillTree.actionDrill";
    default:
      return "v130DrillTree.actionRoot";
  }
}

export function DrillTreeNodeCard(props: DrillTreeNodeCardProps) {
  const {
    node,
    allNodes,
    childrenMap,
    mode,
    drillInteractive,
    language,
    collapsedIds,
    activeSiblingByParent,
    expandedAllSiblingsByParent,
    focusedNodeId,
    onToggleCollapse,
    onSelectSibling,
    onToggleExpandAllSiblings,
    onFocusNode,
    onClickPrereq,
    onRetryNode,
    onRetryTurn,
    rootStreamActive,
    onDismissFailedNode,
    onStopStream,
    onDeleteSubtree,
    onExportSubtree,
    onUpgrade,
    onRate,
    onRephrase,
    onJumpToAnchor,
    onAnalogyFeedback,
    onSwapAnalogy,
    onSwitchPureMath,
  } = props;

  const { t } = useTranslation();
  const [copiedPrompt, setCopiedPrompt] = useState(false);

  const backingTurn = node.backing_turn;
  const jumpTargets = readingJumpTargets(node);
  const renderSourceLinks = (text: string) => {
    if (!backingTurn?.referenceLocators || !onJumpToAnchor) return text;
    return text.split(/(\[p\.\s*\d{1,5}\])(?!\()/gi).map((part, index) => {
      if (index % 2 === 0) return part;
      const page = Number(part.slice(3, -1).trim());
      const anchor = jumpTargets.find((candidate) => candidate.locator === page);
      if (!anchor || !backingTurn.referenceLocators?.includes(page)) {
        return <span key={index} className="text-xs text-[var(--muted-foreground)]">
          {t("reader.unverifiedPage", { page })}
        </span>;
      }
      return (
        <button
          key={index}
          type="button"
          data-testid={"fast-ask-inline-source-" + page}
          aria-label={t("readingSpeed.fastAsk.openSourcePage", { page })}
          onClick={() => onJumpToAnchor(anchor)}
          className="mx-0.5 inline whitespace-nowrap rounded-sm text-[0.9em] font-medium text-[var(--primary)] underline decoration-dotted underline-offset-2 hover:decoration-solid focus-visible:outline focus-visible:outline-2"
        >
          {t("reader.inlinePage", { page })}
        </button>
      );
    });
  };
  const isOffline = node.source === "prebaked_offline";
  const isFocused = focusedNodeId === node.node_id;
  const children = childrenMap.get(node.node_id) ?? [];
  const hasChildren = children.length > 0;
  const isCollapsed = collapsedIds.has(node.node_id);
  const descendantCount = hasChildren ? countDescendants(childrenMap, node.node_id) : 0;

  const ancestors = node.depth > 0 ? getAncestorChain(allNodes, node.node_id).slice(0, -1) : [];
  const parentNode = ancestors.length > 0 ? ancestors[ancestors.length - 1] : null;

  const { displayText, hasPendingMath } = sanitizeStreamingMathDisplay(
    node.answer_markdown,
    Boolean(node.streaming),
  );

  // Preserve exact explicit prereqConcepts when backingTurn already supplies them;
  // enrich via 0-LLM dictionary/extraction when completed and fewer than 2 pills exist.
  const resolvedPrereqs =
    !node.streaming && node.status !== "error"
      ? backingTurn && backingTurn.prereqConcepts.length >= 2
        ? backingTurn.prereqConcepts.slice(0, 4)
        : node.prereq_concepts.length >= 2
          ? node.prereq_concepts.slice(0, 4)
          : node.answer_markdown.trim()
            ? resolveNodePrereqConcepts({
                existing: node.prereq_concepts,
                question: node.question,
                answerMarkdown: node.answer_markdown,
                anchorQuote: node.anchor_quote,
                language,
                maxCount: 4,
              })
            : []
      : [];

  // Sibling focus state for tree children
  const activeChildId =
    hasChildren && activeSiblingByParent[node.node_id]
      ? children.some((c) => c.node_id === activeSiblingByParent[node.node_id])
        ? activeSiblingByParent[node.node_id]
        : children[0].node_id
      : children[0]?.node_id;
  const activeChildIdx = hasChildren
    ? Math.max(
        0,
        children.findIndex((c) => c.node_id === activeChildId),
      )
    : 0;
  const showAllSiblings = Boolean(expandedAllSiblingsByParent[node.node_id]);

  // Capped visual indent so deep branches stay readable on 380px sidebars
  const indentClass =
    mode === "tree" && node.depth > 0
      ? node.depth >= 3
        ? "ml-1.5 border-l-2 border-[var(--border)] pl-2"
        : "ml-2.5 border-l-2 border-[var(--border)] pl-2.5"
      : "";

  const isRootTurn = Boolean(backingTurn);

  return (
    <div className={indentClass} data-drill-depth={node.depth}>
      <article
        data-testid={isRootTurn ? `fast-ask-turn-${node.node_id}` : `drill-node-${node.node_id}`}
        data-fast-ask-turn={isRootTurn ? "true" : undefined}
        data-drill-card-id={node.node_id}
        data-drill-node-depth={node.depth}
        className={`space-y-2 rounded-xl border bg-[var(--background)] text-xs transition-colors ${
          node.depth > 0 ? "p-2.5" : "p-3"
        } ${
          isFocused
            ? "border-[var(--primary)]"
            : "border-[var(--border)]"
        }`}
      >
        {/* Breadcrumb trail for nested nodes in Tree view, or Parent link in Timeline view */}
        {node.depth > 0 && ancestors.length > 0 && (
          <nav
            aria-label={t("v130DrillTree.breadcrumbAria")}
            data-testid={`drill-node-breadcrumb-${node.node_id}`}
            className="flex flex-wrap items-center gap-1 text-xs text-[var(--muted-foreground)]"
          >
            {mode === "tree" ? (
              ancestors.map((anc, idx) => {
                const preview = formatBreadcrumbMathPreview(anc.question);
                return (
                  <span key={anc.node_id} className="inline-flex min-w-0 items-center gap-1">
                    {idx > 0 && <ChevronRight size={10} aria-hidden="true" className="shrink-0" />}
                    <button
                      type="button"
                      data-testid={`drill-breadcrumb-jump-${anc.node_id}`}
                      onClick={() => onFocusNode(anc.node_id)}
                      className="inline-flex min-w-0 max-w-[140px] items-center gap-1 rounded px-1 text-xs leading-5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                    >
                      <CornerUpLeft size={10} aria-hidden="true" className="shrink-0" />
                      <span className="min-w-0 truncate py-0.5 leading-5">
                        <InlineMathText inlineDisplayMath text={preview} />
                      </span>
                    </button>
                  </span>
                );
              })
            ) : parentNode ? (
              <button
                type="button"
                data-testid={`drill-timeline-parent-${node.node_id}`}
                onClick={() => onFocusNode(parentNode.node_id)}
                className="inline-flex min-w-0 max-w-full items-center gap-1 rounded bg-[var(--secondary)] px-1.5 text-xs leading-5 text-[var(--foreground-secondary)] transition-colors hover:text-[var(--primary)]"
              >
                <CornerUpLeft size={10} aria-hidden="true" className="shrink-0" />
                <span className="min-w-0 truncate py-0.5 leading-5">
                  <InlineMathText
                    inlineDisplayMath
                    text={t("v130DrillTree.replyToParent", {
                      parent: safeMathSlice(formatBreadcrumbMathPreview(parentNode.question), 40),
                    })}
                  />
                </span>
              </button>
            ) : null}
          </nav>
        )}

        {/* Question header + metadata + collapse / anchor / subtree export */}
        <div data-user-message="true" className="space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <div className="flex min-w-0 flex-wrap items-center gap-1">
              {node.depth > 0 ? (
                <>
                  <span className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs font-medium text-[var(--foreground-secondary)]">
                    {t(actionKindLabelKey(node.action_kind))}
                  </span>
                  <span className="text-xs tabular-nums text-[var(--muted-foreground)]">
                    {t("v130DrillTree.depthBadge", { level: node.depth })}
                  </span>
                </>
              ) : (
                <span className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs font-medium text-[var(--foreground-secondary)]">
                  {t(actionKindLabelKey(node.action_kind))}
                </span>
              )}
            </div>

            <div className="flex min-w-0 flex-wrap items-center gap-1">
              {jumpTargets.length && onJumpToAnchor ? jumpTargets.map((jumpTarget, index) => (
                <button
                  type="button"
                  key={jumpTarget.locator}
                  data-testid={`fast-ask-anchor-btn-${node.node_id}` + (index ? "-p" + jumpTarget.locator : "")}
                  aria-label={
                    jumpTarget.rects?.length
                      ? t("readingSpeed.fastAsk.anchorJumpAria", { page: jumpTarget.locator })
                      : t("readingSpeed.fastAsk.openSourcePage", { page: jumpTarget.locator })
                  }
                  onClick={() => onJumpToAnchor(jumpTarget)}
                  className="inline-flex min-w-0 flex-wrap items-center gap-1 rounded-full border border-[var(--dt-bridge-ochre)] bg-[var(--dt-bridge-ochre-wash)] px-2 py-0.5 text-xs font-medium text-[var(--warning-foreground)] transition-colors hover:bg-[var(--warning-surface)]"
                >
                  <MapPin size={11} aria-hidden="true" />
                  <span className="tabular-nums">
                    {jumpTarget.rects?.length
                      ? t("readingSpeed.fastAsk.anchorBadge", { page: jumpTarget.locator })
                      : t("readingSpeed.fastAsk.openSourcePage", { page: jumpTarget.locator })}
                  </span>
                </button>
              )) : node.page_number && !backingTurn?.referenceLocators ? (
                <span className="inline-flex min-w-0 flex-wrap items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 text-xs tabular-nums text-[var(--foreground-secondary)]">
                  <MapPin size={10} aria-hidden="true" />
                  <span>{t("readingSpeed.fastAsk.anchorBadge", { page: node.page_number })}</span>
                </span>
              ) : null}

              {mode === "tree" && hasChildren && (
                <button
                  type="button"
                  data-testid={`drill-node-toggle-${node.node_id}`}
                  aria-expanded={!isCollapsed}
                  aria-label={
                    isCollapsed
                      ? t("v130DrillTree.expandBranchAria", { count: descendantCount })
                      : t("v130DrillTree.collapseBranchAria")
                  }
                  onClick={() => onToggleCollapse(node.node_id)}
                  className="inline-flex h-6 items-center gap-0.5 rounded-md border border-[var(--border)] bg-[var(--card)] px-1.5 text-xs tabular-nums text-[var(--foreground-secondary)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                >
                  {isCollapsed ? (
                    <ChevronRight size={12} aria-hidden="true" />
                  ) : (
                    <ChevronDown size={12} aria-hidden="true" />
                  )}
                  <span>{descendantCount}</span>
                </button>
              )}

              {drillInteractive && hasChildren && (
                <Tooltip label={t("v130DrillTree.exportSubtreeAria")} side="top">
                  <button
                    type="button"
                    data-testid={`drill-export-subtree-${node.node_id}`}
                    aria-label={t("v130DrillTree.exportSubtreeAria")}
                    onClick={() => onExportSubtree(node.node_id)}
                    className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                  >
                    <Download size={12} aria-hidden="true" />
                  </button>
                </Tooltip>
              )}

              {!isRootTurn && !node.streaming && (
                <Tooltip label={t("v130DrillTree.deleteNodeAria")} side="top">
                  <button
                    type="button"
                    data-testid={`drill-delete-node-${node.node_id}`}
                    aria-label={t("v130DrillTree.deleteNodeAria")}
                    onClick={() => onDeleteSubtree(node.node_id)}
                    className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--danger-text)]"
                  >
                    <Trash2 size={11} aria-hidden="true" />
                  </button>
                </Tooltip>
              )}
            </div>
          </div>

          <p className="min-w-0 text-[13px] font-medium leading-snug text-[var(--foreground)]">
            <InlineMathText text={node.question} />
          </p>

          {node.anchor_quote && (
            <div
              data-testid={`drill-anchor-quote-${node.node_id}`}
              className="line-clamp-2 rounded-md border-l-2 border-[var(--dt-bridge-ochre)] bg-[var(--dt-bridge-ochre-wash)] px-2 py-1.5 text-xs leading-6 text-[var(--foreground-secondary)]"
            >
              “<InlineMathText text={normalizeConceptCapsuleMath(node.anchor_quote)} />”
            </div>
          )}

          {backingTurn?.imagePreviewDataUrl && (
            /* eslint-disable-next-line @next/next/no-img-element */
            <img
              src={backingTurn.imagePreviewDataUrl}
              alt={t("readingSpeed.fastAsk.anchorBadge", { page: backingTurn.locator })}
              className="max-h-20 rounded-md border border-[var(--border)] bg-[var(--card)] object-contain p-1"
            />
          )}
        </div>

        {/* Answer body marked for AnswerSelectionFollowUpPopover with exact node ID */}
        <div
          data-ai-answer-body="true"
          data-drill-node-id={node.node_id.startsWith("dn_tmp_") ? undefined : node.node_id}
          data-drill-page-number={node.page_number ?? ""}
          data-fast-ask-answer-locator={node.page_number ?? backingTurn?.locator ?? 1}
          className="space-y-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2.5 leading-relaxed text-[var(--foreground)]"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs text-[var(--muted-foreground)]">
              <span>
                {node.depth > 0 ? t("v130DrillTree.drillAnswerBadge") : t("readingSpeed.fastAsk.badge")}
              </span>
              {isOffline && (
                <span className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs text-[var(--foreground-secondary)]">
                  {t("readingSpeed.fastAsk.offlineBadge")}
                </span>
              )}
            </div>
            {node.streaming && (
              <button
                type="button"
                data-testid={isRootTurn ? "fast-ask-stop-btn" : `drill-stop-btn-${node.node_id}`}
                onClick={() => onStopStream(node.node_id, isRootTurn)}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                <Square size={10} fill="currentColor" aria-hidden="true" />
                <span>{t("readingSpeed.fastAsk.stop")}</span>
              </button>
            )}
          </div>

          {displayText ? (
            <div
              data-testid={isRootTurn ? "fast-ask-answer-text" : `drill-answer-text-${node.node_id}`}
              className="space-y-1.5 text-[13px] leading-[1.65] text-[var(--foreground)]"
            >
              {displayText.split(/\n{2,}/).map((para, idx) => (
                <div key={idx} className="whitespace-pre-line">
                  <InlineMathText text={para.trim()} renderPlain={renderSourceLinks} />
                </div>
              ))}
              {hasPendingMath && node.streaming && (
                <span
                  data-testid={`drill-pending-math-${node.node_id}`}
                  className="inline-block text-xs text-[var(--muted-foreground)]"
                >
                  {t("v130DrillTree.renderingMath")}
                </span>
              )}
            </div>
          ) : node.streaming ? (
            <AnswerPending />
          ) : null}

          {/* Canvas-protecting inline error & retry banner (preserves all existing nodes!) */}
          {!node.streaming && node.status === "error" && (node.error_message || (backingTurn && onRetryTurn)) && (
            <div
              role="alert"
              data-testid={`drill-error-banner-${node.node_id}`}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--destructive)] bg-[var(--background)] px-2.5 py-1.5 text-xs"
            >
              <span className="min-w-0 flex-1 text-[var(--danger-text)]">
                {node.error_message || t("readingSpeed.fastAsk.stopped")}
              </span>
              {backingTurn && onRetryTurn && (
                <button
                  type="button"
                  data-testid="fast-ask-retry"
                  disabled={rootStreamActive}
                  onClick={() => onRetryTurn(backingTurn.id)}
                  className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium hover:bg-[var(--secondary)] disabled:opacity-60"
                >
                  <RefreshCw size={12} aria-hidden="true" />
                  {t("v130DrillTree.retry")}
                </button>
              )}
              {!isRootTurn && (
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    data-testid={`drill-retry-btn-${node.node_id}`}
                    onClick={() => onRetryNode(node.node_id)}
                    className="inline-flex h-6 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <RefreshCw size={11} aria-hidden="true" />
                    <span>{t("v130DrillTree.retry")}</span>
                  </button>
                  <button
                    type="button"
                    data-testid={`drill-dismiss-btn-${node.node_id}`}
                    aria-label={t("v130DrillTree.dismissErrorAria")}
                    onClick={() => onDismissFailedNode(node.node_id)}
                    className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                  >
                    <X size={11} aria-hidden="true" />
                  </button>
                </div>
              )}
            </div>
          )}

          {node.copyable_prompt && !node.streaming && (
            <div className="pt-1">
              <button
                type="button"
                onClick={() => {
                  void copyText(node.copyable_prompt ?? "");
                  setCopiedPrompt(true);
                  window.setTimeout(() => setCopiedPrompt(false), 1500);
                }}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                {copiedPrompt ? (
                  <Check size={12} aria-hidden="true" />
                ) : (
                  <Copy size={12} aria-hidden="true" />
                )}
                <span>
                  {copiedPrompt
                    ? t("readingSpeed.fastAsk.copiedPrompt")
                    : t("readingSpeed.fastAsk.copyPrompt")}
                </span>
              </button>
            </div>
          )}
        </div>

        {/* 2-4 clickable Prerequisite Concept Pills with KaTeX rendering */}
        {!node.streaming && resolvedPrereqs.length > 0 && (
          <div
            data-testid={
              isRootTurn ? "fast-ask-prereq-concepts" : `drill-prereq-concepts-${node.node_id}`
            }
            className="space-y-1.5"
          >
            <div className="text-xs font-medium text-[var(--muted-foreground)]">
              {t("readingSpeed.fastAsk.prereqHeading")}
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {resolvedPrereqs.map((concept) => {
                const safeLabel = normalizeConceptCapsuleMath(concept.label);
                return (
                  <button
                    key={concept.id}
                    type="button"
                    data-testid={
                      isRootTurn
                        ? `fast-ask-prereq-${concept.id}`
                        : `drill-prereq-${node.node_id}-${concept.id}`
                    }
                    aria-label={t("readingSpeed.fastAsk.prereqAria", {
                      label: concept.label.replace(/\$/g, ""),
                    })}
                    onClick={() => onClickPrereq(concept, node)}
                    className="inline-flex min-h-7 max-w-full items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                  >
                    <InlineMathText text={safeLabel} />
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* v1.2.9 Root Turn On-Demand Upgrade Chips + Local-Only Self-Rating */}
        {!isRootTurn && !node.streaming && node.status !== "error" && (
          <div className="flex flex-wrap items-center gap-1.5 border-t border-[var(--border)] pt-2">
            <FeynmanTriggerButton testId={`drill-feynman-${node.node_id}`} compact detail={{ conceptTitle: node.question, conceptSummary: (node.answer_markdown || "").slice(0, 1200), sourceContext: node.anchor_quote || "", materialId: node.material_id || undefined, workspaceId: node.workspace_id && !node.workspace_id.startsWith("rw_") ? node.workspace_id : undefined, sessionId: node.session_id || undefined, entrySource: "drill_tree" }} />
          </div>
        )}
        {isRootTurn && backingTurn && !backingTurn.streaming && backingTurn.status !== "error" && (
          <div className="space-y-2 border-t border-[var(--border)] pt-2">
            <div
              data-testid="fast-ask-upgrade-chips"
              className="flex flex-wrap items-center gap-1.5"
            >
              <button
                type="button"
                data-testid="fast-ask-upgrade-derivation"
                onClick={() => onUpgrade("derivation", backingTurn)}
                className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                <Sigma size={12} aria-hidden="true" />
                <span>{t("readingSpeed.fastAsk.upgradeDerivation")}</span>
              </button>
              <button
                type="button"
                data-testid="fast-ask-upgrade-visual"
                onClick={() => onUpgrade("visual", backingTurn)}
                className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                <Waypoints size={12} aria-hidden="true" />
                <span>{t("readingSpeed.fastAsk.upgradeVisual")}</span>
              </button>
              <button
                type="button"
                data-testid="fast-ask-upgrade-quiz"
                onClick={() => onUpgrade("quiz", backingTurn)}
                className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                <ListChecks size={12} aria-hidden="true" />
                <span>{t("readingSpeed.fastAsk.upgradeQuiz")}</span>
              </button>
              <FeynmanTriggerButton testId="fast-ask-upgrade-feynman" compact detail={{ conceptTitle: node.question, conceptSummary: (node.answer_markdown || "").slice(0, 1200), sourceContext: node.anchor_quote || "", materialId: node.material_id || undefined, workspaceId: node.workspace_id && !node.workspace_id.startsWith("rw_") ? node.workspace_id : undefined, sessionId: node.session_id || undefined, entrySource: "drill_tree" }} />
            </div>

            <div
              role="group"
              aria-label={t("readingSpeed.fastAsk.selfRatingGroupAria")}
              data-testid="fast-ask-self-rating"
              className="flex flex-wrap items-center justify-between gap-2"
            >
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  data-testid={`fast-ask-rate-understood-${backingTurn.id}`}
                  aria-pressed={backingTurn.selfRating === "understood"}
                  onClick={() => onRate(backingTurn.id, "understood")}
                  className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs font-medium transition-colors ${
                    backingTurn.selfRating === "understood"
                      ? "border-[var(--success)] bg-[var(--secondary)] text-[var(--success)]"
                      : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <ThumbsUp size={12} aria-hidden="true" />
                  <span>{t("readingSpeed.fastAsk.understood")}</span>
                </button>
                <button
                  type="button"
                  data-testid={`fast-ask-rate-confused-${backingTurn.id}`}
                  aria-pressed={backingTurn.selfRating === "confused"}
                  onClick={() => onRate(backingTurn.id, "confused")}
                  className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs font-medium transition-colors ${
                    backingTurn.selfRating === "confused"
                      ? "border-[var(--dt-bridge-ochre)] bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
                      : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <HelpCircle size={12} aria-hidden="true" />
                  <span>{t("readingSpeed.fastAsk.confused")}</span>
                </button>
              </div>
              {backingTurn.selfRating === "understood" && (
                <span
                  data-testid="fast-ask-understood-local-hint"
                  className="text-xs text-[var(--muted-foreground)]"
                >
                  {t("readingSpeed.fastAsk.understoodHint")}
                </span>
              )}
            </div>

            {backingTurn.selfRating === "confused" && (
              <div
                data-testid="fast-ask-confused-guide"
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1.5"
              >
                <span className="text-xs text-[var(--foreground-secondary)]">
                  {t("readingSpeed.fastAsk.confusedGuide")}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    data-testid="fast-ask-confused-rephrase-btn"
                    onClick={() => onRephrase(backingTurn)}
                    className="inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <RefreshCw size={11} aria-hidden="true" />
                    <span>{t("readingSpeed.fastAsk.rephraseBtn")}</span>
                  </button>
                  <button
                    type="button"
                    data-testid="fast-ask-confused-derivation-btn"
                    onClick={() => onUpgrade("derivation", backingTurn)}
                    className="inline-flex h-7 items-center gap-1 rounded-md bg-[var(--primary)] px-2 text-xs font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                  >
                    <span>{t("readingSpeed.fastAsk.upgradeDerivation")}</span>
                  </button>
                </div>
              </div>
            )}

            {backingTurn.analogyApplied && (
              <AnalogyFeedbackStrip
                compact
                onFeedback={(action) => onAnalogyFeedback?.(action, backingTurn)}
                onSwapAnalogy={() => onSwapAnalogy?.(backingTurn)}
                onSwitchPureMath={() => onSwitchPureMath?.(backingTurn)}
              />
            )}
          </div>
        )}
      </article>

      {/* Nested Children in Tree View (with collapse + horizontal sibling switcher) */}
      {mode === "tree" && hasChildren && !isCollapsed && (
        <div
          data-testid={`drill-children-${node.node_id}`}
          className="mt-2 space-y-2"
        >
          {children.length > 1 && (
            <div
              data-testid={`drill-sibling-bar-${node.node_id}`}
              className="ml-2.5 flex flex-wrap items-center justify-between gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-2 py-1 text-xs"
            >
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  data-testid={`drill-sibling-prev-${node.node_id}`}
                  aria-label={t("v130DrillTree.prevSiblingAria")}
                  onClick={() => {
                    const prevIdx = (activeChildIdx - 1 + children.length) % children.length;
                    onSelectSibling(node.node_id, children[prevIdx].node_id);
                  }}
                  className="inline-flex h-5 w-5 items-center justify-center rounded border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                >
                  <ChevronLeft size={12} aria-hidden="true" />
                </button>
                <span
                  data-testid={`drill-sibling-counter-${node.node_id}`}
                  className="px-1 text-xs font-medium tabular-nums text-[var(--foreground)]"
                >
                  {t("v130DrillTree.siblingCounter", {
                    current: activeChildIdx + 1,
                    total: children.length,
                  })}
                </span>
                <button
                  type="button"
                  data-testid={`drill-sibling-next-${node.node_id}`}
                  aria-label={t("v130DrillTree.nextSiblingAria")}
                  onClick={() => {
                    const nextIdx = (activeChildIdx + 1) % children.length;
                    onSelectSibling(node.node_id, children[nextIdx].node_id);
                  }}
                  className="inline-flex h-5 w-5 items-center justify-center rounded border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                >
                  <ChevronRight size={12} aria-hidden="true" />
                </button>
              </div>

              <button
                type="button"
                data-testid={`drill-sibling-expand-all-${node.node_id}`}
                aria-pressed={showAllSiblings}
                onClick={() => onToggleExpandAllSiblings(node.node_id)}
                className="rounded px-1.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--card)] hover:text-[var(--foreground)]"
              >
                {showAllSiblings
                  ? t("v130DrillTree.showSingleBranch")
                  : t("v130DrillTree.showAllBranches")}
              </button>
            </div>
          )}

          {(showAllSiblings || children.length === 1
            ? children
            : [children[activeChildIdx]]
          ).map((child) => (
            <DrillTreeNodeCard
              key={child.node_id}
              {...props}
              node={child}
            />
          ))}
        </div>
      )}
    </div>
  );
}
