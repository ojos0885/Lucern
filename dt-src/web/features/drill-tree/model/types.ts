import type { FastAskAnchorRef, FastAskTurn, PrereqConcept } from "@/lib/reading-fast-ask";

export type DrillActionKind =
  | "root"
  | "prereq"
  | "drill"
  | "counterexample"
  | "plain"
  | "formula_step"
  | "custom";

export type DrillViewMode = "tree" | "timeline";

export type DrillNodeStatus = "streaming" | "ok" | "no_llm_configured" | "error";

export type DrillNodeSource = "llm" | "prebaked_offline" | "fallback" | "synced";

export interface DrillBudgetInfo {
  depth: number;
  ancestor_count: number;
  omitted_ancestors: number;
  total_chars: number;
  max_total_chars: number;
  depth_advisory_triggered: boolean;
  depth_advisory_note: string;
  max_depth: number;
}

export interface DrillTreeNode {
  node_id: string;
  parent_id: string | null;
  session_id: string;
  workspace_id: string;
  material_id: string;
  anchor_quote: string;
  page_number: number | null;
  question: string;
  answer_markdown: string;
  depth: number;
  action_kind: DrillActionKind;
  prereq_concepts: PrereqConcept[];
  status: DrillNodeStatus;
  source: DrillNodeSource;
  created_at: string;
  updated_at: string;
  /** Client-only live streaming indicator */
  streaming?: boolean;
  /** Client-only transient error message preserved on canvas without dropping prior nodes */
  error_message?: string;
  /** Client-only flag when failure came from HTTP 429 rate-limiting */
  rate_limited?: boolean;
  /** Optional copyable fallback prompt */
  copyable_prompt?: string;
  /** Optional link back to the backing FastAskTurn for root turn controls */
  backing_turn?: FastAskTurn;
  /** Optional PDF amber anchor reference */
  anchor?: FastAskAnchorRef | null;
  /** Optional local retry payload */
  retry_payload?: DrillNodeRequestInput;
}

export interface DrillNodeRequestInput {
  parentId: string | null;
  question: string;
  anchorQuote?: string;
  pageNumber?: number | null;
  contextExcerpt?: string;
  actionKind: DrillActionKind;
  idempotencyKey?: string;
  allowDuplicate?: boolean;
}

export interface DrillNotebookSaveReceipt {
  notebook_id: string;
  notebook_name: string;
  record_id: string;
  title: string;
  node_count: number;
}

export interface DrillExportResult {
  filename: string;
  markdown: string;
  node_count: number;
  max_depth: number;
  concepts: string[];
  notebook_save: DrillNotebookSaveReceipt | null;
}

export interface DrillSelectionBranchDetail {
  parentNodeId: string | null;
  anchorQuote: string;
  pageNumber: number | null;
  actionKind: "drill" | "counterexample" | "plain";
  question: string;
}

export interface DrillFormulaStepDetail {
  question?: string;
  prompt?: string;
  stepLabel?: string;
  step_label?: string;
  stepIndex?: number;
  step_index?: number;
  stepLatex?: string;
  step_latex?: string;
  formula?: string;
  latex?: string;
  tex?: string;
  anchorQuote?: string;
  anchor_quote?: string;
  excerpt?: string;
  context?: string;
  contextExcerpt?: string;
  context_excerpt?: string;
  pageNumber?: number;
  page_number?: number;
  locator?: number | string;
  parentNodeId?: string;
  parent_node_id?: string;
  sessionId?: string;
  session_id?: string;
  materialId?: string;
  material_id?: string;
}

/** Custom event emitted by Boost #1 ("Ask about this formula step") */
export const DRILL_FORMULA_STEP_EVENT = "lucern:drill-formula-step";

/** Custom event emitted by AnswerSelectionFollowUpPopover for in-place selection branching */
export const DRILL_SELECTION_BRANCH_EVENT = "lucern:drill-selection-branch";
