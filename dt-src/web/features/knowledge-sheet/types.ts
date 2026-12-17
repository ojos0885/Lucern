export type SubjectId =
  | "general"
  | "j_math"
  | "h_math"
  | "u_calc"
  | "u_linalg"
  | "u_prob"
  | "j_phys"
  | "h_phys"
  | "j_chem"
  | "h_chem"
  | "h_bio"
  | "cs"
  | "econ"
  | "history"
  | "law"
  | "med";

export type ArchetypeId =
  | "brace_taxonomy"
  | "axiom_derivation"
  | "decision_router"
  | "pathway_web"
  | "contrast_matrix"
  | "chrono_causal_lane";

export type AspectTarget = "a4_landscape" | "a3_poster" | "infinite_canvas";

export type NodeTier =
  | "root"
  | "pillar"
  | "concept"
  | "axiom"
  | "law"
  | "corollary"
  | "decision"
  | "species"
  | "milestone"
  | "example"
  | "redline";

export type ZoomLevel = "L1" | "L2" | "L3";

export type AxisPosition =
  | "center"
  | "up_1"
  | "up_2"
  | "down_1"
  | "down_2"
  | "side_left"
  | "side_right";

export type EdgeKind =
  | "brace_child"
  | "derives_up"
  | "derives_down"
  | "decision_yes"
  | "decision_no"
  | "decision_branch"
  | "transforms"
  | "contrasts"
  | "causal_next"
  | "cross_link";

export type HeatTier = "critical" | "warning" | "mastered" | "unreviewed";

export type GroundingType =
  | "verbatim_source"
  | "ai_synthesis"
  | "user_note"
  | "mistake_record";

export type FooterKind = "method_summary" | "contrast_strip" | "cram_redlines";

export type CellTone = "high" | "low" | "neutral" | "accent";

export type ClozeMode = "none" | "formulas" | "redlines" | "all";

export type SourceRole = "textbook" | "slides" | "notes" | "mistakes";

export interface SourceDescriptor {
  materialId: string;
  title?: string;
  role: SourceRole;
  authorityWeight?: number;
  sourceSha256?: string;
  unitCount?: number;
}

export interface SourceAnchor {
  materialId: string;
  locator?: number | null;
  quote?: string;
  groundingType: GroundingType;
  matchScore?: number;
  bboxNorm?: [number, number, number, number] | null;
}

export interface SheetSourceJumpOptions {
  color?: "yellow" | "green" | "blue" | "pink" | "purple";
  quote?: string;
}

export type SheetSourceJump = (
  locator: number,
  materialId?: string,
  bboxNorm?: SourceAnchor["bboxNorm"],
  options?: SheetSourceJumpOptions,
) => void;
export interface FigureCandidateAlternative {
  locator: number;
  bboxNorm: [number, number, number, number];
  caption?: string;
  score?: number;
}

export interface FigureCropRef {
  track: "visual_asset" | "zero_vlm" | "vlm" | "user_manual" | "inline_svg_schematic";
  assetId?: string;
  materialId?: string;
  locator?: number;
  bboxNorm?: [number, number, number, number];
  caption?: string;
  figureLabel?: string;
  confidence?: number;
  placement?: "right_rail" | "inline_below" | "side_card";
  candidateAlternatives?: FigureCandidateAlternative[];
}

export interface FormulaItem {
  id: string;
  label?: string;
  latex: string;
  isCoreLaw?: boolean;
  hasTallFraction?: boolean;
  clozeable?: boolean;
  clozeMaskLatex?: string;
  katexVerified?: boolean;
  note?: string;
}

export interface MicroExampleBlock {
  title?: string;
  stem: string;
  solutionSteps: string[];
  keyResultLatex?: string;
  sympyVerified?: "verified" | "not_applicable" | "flagged" | "skipped";
  fromMistakeEntryId?: number | null;
}

export interface SmallMultiplesSlots {
  features?: string[];
  laws?: string[];
  corollaries?: string[];
  specialCases?: string[];
  applications?: string[];
}

export interface ConditionBadge {
  lines?: string[];
  latex?: string;
  clozeable?: boolean;
}

export interface RedlineBlock {
  label?: string;
  text: string;
  latex?: string;
  clozeable?: boolean;
}

export interface FsrsHydratedMetrics {
  heatTier?: HeatTier;
  avgRetrievability?: number | null;
  examRetrievability?: number | null;
  mistakeCount?: number;
  dueCount?: number;
  occlusionLapses?: number;
  misconceptionTags?: string[];
}

export type ExamTag =
  | "high_freq"
  | "classroom_emphasis"
  | "pitfall"
  | "critical_boundary"
  | "multi_process";

export interface SheetNode {
  id: string;
  parentId?: string | null;
  orderIndex?: number;
  tier: NodeTier;
  zoomLevel: ZoomLevel;
  axisPosition?: AxisPosition;
  laneId?: string;
  title: string;
  subtitle?: string;
  conditionBadge?: ConditionBadge;
  slots?: SmallMultiplesSlots;
  formulas?: FormulaItem[];
  redline?: RedlineBlock;
  microExample?: MicroExampleBlock;
  figureCrop?: FigureCropRef;
  sourceAnchors?: SourceAnchor[];
  examTags?: ExamTag[];
  pinnedMistakeIds?: number[];
  fsrsMetrics?: FsrsHydratedMetrics;
}

export interface SheetEdge {
  id: string;
  source: string;
  target: string;
  kind: EdgeKind;
  conditionLabel?: string;
  conditionLatex?: string;
  bidirectional?: boolean;
  clozeable?: boolean;
}

export interface ContrastMatrixColumn {
  key: string;
  label: string;
  isClozeTarget?: boolean;
  isRedlineColumn?: boolean;
}

export interface ContrastMatrixRow {
  rowId: string;
  nodeId?: string;
  itemLabel: string;
  zoomLevel?: ZoomLevel;
  heatTier?: HeatTier;
  cells: Record<string, string>;
  cellTones?: Record<string, CellTone>;
  cellNotes?: Record<string, string>;
  figureCrop?: FigureCropRef;
  sourceLocator?: number;
}

export interface ContrastMatrixGroup {
  groupId: string;
  title: string;
  subtitle?: string;
  columns: ContrastMatrixColumn[];
  rows: ContrastMatrixRow[];
}

export interface ContrastMatrixPayload {
  groups: ContrastMatrixGroup[];
}

export interface FooterModuleItem {
  index: number;
  text: string;
  highlight?: boolean;
  clozeable?: boolean;
}

export interface FooterModule {
  kind: FooterKind;
  title: string;
  items: FooterModuleItem[];
}

export interface PageBudgetMetrics {
  estimatedWidthPx?: number;
  estimatedHeightPx?: number;
  aspectRatio?: number;
  whitespaceRatio?: number;
  maxBranchFanOut?: number;
  leafSlotCount?: number;
  overflowRatio?: number;
  splitTriggered?: boolean;
}

export interface ChronoLaneConfig {
  laneId: string;
  label: string;
  timeMarker?: string;
}

export interface ArchetypeLayoutConfig {
  direction?: "LR" | "TB" | "BIDIRECTIONAL_Y" | "RADIAL_HUB";
  rootOrientation?: "vertical_rl" | "horizontal_pill";
  maxDepth?: number;
  centerAxiomNodeId?: string;
  upwardAxisLabel?: string;
  downwardAxisLabel?: string;
  lanes?: ChronoLaneConfig[];
  elkAlgorithm?: "layered" | "stress";
}

export interface KnowledgeSheetPage {
  pageId: string;
  pageOrder?: number;
  title: string;
  coreThesis?: string;
  primaryArchetype: ArchetypeId;
  aspectTarget: AspectTarget;
  pageSpan?: [number, number];
  layoutConfig?: ArchetypeLayoutConfig;
  nodes: SheetNode[];
  edges: SheetEdge[];
  contrastMatrix?: ContrastMatrixPayload;
  footerModule?: FooterModule;
  budgetMetrics?: PageBudgetMetrics;
}

export interface NodePatch {
  titleOverride?: string | null;
  subtitleOverride?: string | null;
  collapsed?: boolean | null;
  hidden?: boolean | null;
  orderIndex?: number | null;
  editedSlots?: SmallMultiplesSlots | null;
  redlineOverride?: string | null;
  customNote?: string | null;
  figureOverride?: FigureCropRef | null;
  pinnedMistakeIds?: number[] | null;
  migratedFrom?: string | null;
  updatedAt?: string;
}

export interface DetachedOverride {
  originalNodeId: string;
  originalTitle?: string;
  patch: NodePatch;
  detachedAt: string;
}

export interface UserOverridesLayer {
  version: number;
  pageOrder?: string[];
  nodes: Record<string, NodePatch>;
  detachedOverrides?: DetachedOverride[];
}

export interface VerificationSummary {
  totalFormulas?: number;
  katexPassed?: number;
  katexAutoFixed?: number;
  katexFailedIds?: string[];
  verbatimAnchorCount?: number;
  downgradedToSynthesisCount?: number;
  sympyCheckedCount?: number;
  sympyFlaggedIds?: string[];
}

export interface KnowledgeSheetDeck {
  schemaVersion: "1.0.0";
  deckId: string;
  title: string;
  subtitle?: string;
  subjectId: SubjectId;
  language: string;
  aiBaseRev?: number;
  materialRevision?: number;
  generatedAt?: string;
  sources: SourceDescriptor[];
  atlasOverviewPageId?: string | null;
  pages: KnowledgeSheetPage[];
  userOverrides: UserOverridesLayer;
  verificationSummary?: VerificationSummary;
}

export type KnowledgeSheetScopeMode = "full" | "pages" | "chapters" | "current_chapter";

export interface KnowledgeSheetScope {
  subject_id?: SubjectId;
  mode?: KnowledgeSheetScopeMode;
  page_range?: [number, number] | null;
  toc_node_ids?: string[];
  include_front_matter?: boolean;
  current_locator?: number | null;
}

export interface ExtraSheetSource {
  material_id: string;
  role: SourceRole;
}

export interface StreamKnowledgeSheetRequest {
  scope?: KnowledgeSheetScope;
  extra_sources?: ExtraSheetSource[];
  aspect_target?: AspectTarget;
  preferred_archetype?: "auto" | ArchetypeId;
  language?: string;
  exam_date?: string | null;
  enable_figures?: boolean;
  force_rebuild?: boolean;
  rebuild_deck_id?: string | null;
  current_locator?: number | null;
  resume_partial?: boolean;
}

export interface SnapshotMetaItem {
  snapshot_id: string;
  seq: number;
  baseRev?: number | null;
  created_at: number;
  label: string;
  override_count: number;
}

export interface DetachedOverrideAction {
  action: "restore" | "clear" | "clear_all";
  original_node_id?: string;
  target_node_id?: string;
}

export interface PatchOverridesRequest {
  expected_version?: number;
  detached_overrides?: DetachedOverride[];
  nodes?: Record<string, Partial<NodePatch> | null>;
  page_order?: string[] | null;
  detached_action?: DetachedOverrideAction | null;
  label?: string;
}

export interface PatchOverridesResponse {
  deck: KnowledgeSheetDeck;
  user_overrides: UserOverridesLayer;
  snapshots: SnapshotMetaItem[];
  heatmap_summary: KnowledgeSheetHeatmapSummary;
  updated_at: number;
}

export interface RollbackSnapshotRequest {
  expected_seq: number;
  expected_version: number;
  snapshot_id: string;
}

export interface RollbackSnapshotResponse {
  deck: KnowledgeSheetDeck;
  user_overrides: UserOverridesLayer;
  snapshots: SnapshotMetaItem[];
  restored_snapshot_id: string;
  heatmap_summary: KnowledgeSheetHeatmapSummary;
}

export interface ExpandBranchRequest {
  mode?: "model" | "template";
  page_id: string;
  target_node_id: string;
  instruction: string;
  extra_source_ids?: string[];
  depth_delta?: 1 | 2;
  include_examples?: boolean;
  include_figures?: boolean;
  client_ai_rev: number;
}

export interface SheetPatchOpItem {
  op: string;
  page_id: string;
  node_id?: string | null;
  node?: Record<string, unknown> | null;
  edge?: Record<string, unknown> | null;
  edge_id?: string | null;
  slot_patch?: Record<string, unknown> | null;
  previous?: Record<string, unknown> | null;
}

export interface SheetBudgetWarning {
  overflow_ratio: number;
  suggestion: "none" | "split_subpage";
}

export interface ExpandBranchVerification {
  katex_errors: number;
  unverified_anchors: number;
  sympy_checked: number;
}

export interface SheetPatchEnvelope {
  patch_id: string;
  deck_id: string;
  base_ai_rev: number;
  new_ai_rev: number;
  target_node_id: string;
  ops: SheetPatchOpItem[];
  inverse_ops: SheetPatchOpItem[];
  protected_override_ids: string[];
  budget_warning: SheetBudgetWarning;
  verification: ExpandBranchVerification;
  deck: KnowledgeSheetDeck;
  heatmap_summary: KnowledgeSheetHeatmapSummary;
}

export interface ExpandBranchConflict {
  code: "ai_rev_conflict";
  message: string;
  client_ai_rev: number;
  current_ai_rev: number;
}

export interface StageSheetCardItem {
  node_id: string;
  item_kind: "formula" | "redline" | "cloze" | "node";
  question: string;
  correct_answer: string;
  explanation?: string;
  source_excerpt?: string;
  locator?: number;
}

export interface StageSheetCardsRequest {
  items: StageSheetCardItem[];
  language?: string;
}

export interface StagedSheetCardResultItem {
  draft_id: string;
  deduplicated: boolean;
  status: string;
  source_kind: string;
  quality_score: number;
  quality_issues: string[];
  question: string;
  correct_answer: string;
}

export interface StageSheetCardsResponse {
  created_count: number;
  deduplicated_count: number;
  total_cards: number;
  cards: StagedSheetCardResultItem[];
  over_daily_soft_cap: boolean;
  advisory: string;
}

export interface SaveSheetOutcomeRequest {
  title?: string;
  page_ids?: string[];
  include_clozes?: boolean;
}

export interface SaveSheetOutcomeResponse {
  outcome_id: string;
  revision: number;
  title: string;
  links_indexed: number;
  metadata: Record<string, unknown>;
}

export type FigureConfidenceTier = "high" | "medium" | "none";

export function hasRealFigureCrop(fig?: FigureCropRef | null): boolean {
  if (!fig || fig.track === "inline_svg_schematic") return false;
  if (typeof fig.assetId === "string" && /^[0-9a-f]{64}$/i.test(fig.assetId)) {
    return true;
  }
  return (
    typeof fig.locator === "number" &&
    fig.locator >= 1 &&
    Array.isArray(fig.bboxNorm) &&
    fig.bboxNorm.length === 4
  );
}

export function getFigureConfidenceTier(fig?: FigureCropRef | null): FigureConfidenceTier {
  if (!fig) return "none";
  if (fig.track === "user_manual" || fig.track === "inline_svg_schematic") {
    return "high";
  }
  const conf = typeof fig.confidence === "number" ? fig.confidence : 0;
  if (conf >= 0.78) return "high";
  if (conf >= 0.45) return "medium";
  return "none";
}

export interface KnowledgeSheetSummaryItem {
  deck_id: string;
  workspace_id: string;
  primary_material_id: string;
  title: string;
  subtitle?: string | null;
  subject_id: string;
  language: string;
  active_ai_rev: number;
  material_revision: number;
  status: "ready" | "partial" | string;
  page_count: number;
  created_at: string;
  updated_at: string;
}

export interface ListKnowledgeSheetsResponse {
  items: KnowledgeSheetSummaryItem[];
}

export interface KnowledgeSheetHeatmapSummary {
  critical_nodes: number;
  warning_nodes: number;
  mastered_nodes: number;
  unreviewed_nodes: number;
  occlusion_alert_nodes?: number;
  due_nodes?: number;
}

export interface GetKnowledgeSheetResponse {
  deck: KnowledgeSheetDeck;
  status?: string;
  workspace_id: string;
  exam_date?: string | null;
  exam_days_left?: number | null;
  heatmap_summary: KnowledgeSheetHeatmapSummary;
  snapshots?: SnapshotMetaItem[];
}

export interface DeleteKnowledgeSheetResponse {
  ok: boolean;
  deck_id: string;
}

export interface SseSkeletonEvent {
  deck_id: string;
  revision: number;
  pages: KnowledgeSheetPage[];
  fsrs_heatmap?: KnowledgeSheetHeatmapSummary;
}

export interface SseStageEvent {
  stage: "extract_outline" | "planning" | "generating" | "verifying" | string;
  label?: string;
  unit_count?: number;
  page_count?: number;
  done_branches?: number;
  total_branches?: number;
}

export interface SseBudgetPlanPage {
  page_id: string;
  root_id?: string;
  title: string;
  primaryArchetype: ArchetypeId;
  page_span?: [number, number];
  branch_plan?: unknown[];
}

export interface SseBudgetPlanEvent {
  pages: SseBudgetPlanPage[];
  split_reason?: string;
}

export interface SseBranchDeltaEvent {
  page_id: string;
  branch_id: string;
  nodes: SheetNode[];
  edges?: SheetEdge[];
  status: "streaming" | "complete" | "fallback";
  progress: { done: number; total: number };
}

export interface SseFigureCandidatesEvent {
  page_id: string;
  attachments: Array<{
    node_id: string;
    figureCrop: FigureCropRef;
  }>;
}

export interface SseVerificationReportEvent {
  empty_branches?: number;
  pending_branches?: number;
  completed_branches?: number;
  provider_failures?: number;
  budget_exhausted?: number;
  katex_fixed_count: number;
  katex_failed_ids: string[];
  downgraded_anchors: number;
  sympy_verified_count: number;
  whitespace_ratio?: number;
}

export interface SseDoneEvent {
  deck_id: string;
  ai_base_rev: number;
  etag?: string;
  elapsed_ms: number;
  token_usage?: Record<string, number>;
}

export interface SseErrorEvent {
  code: string;
  message: string;
  recoverable: boolean;
  partial_deck_saved?: boolean;
  deck_id?: string;
  pending_branches?: number;
  completed_branches?: number;
}

export interface DesktopSheetPdfExportOptions {
  deckId: string;
  materialId: string;
  workspaceId?: string;
  pageIds?: string[];
  pageSize?: "A4" | "A3";
  landscape?: boolean;
  zoomLevel?: ZoomLevel;
  clozeMode?: ClozeMode;
  cram?: boolean;
  expandedIds?: string[];
  suggestedFilename?: string;
}

export interface DesktopSheetPdfExportResult {
  ok: boolean;
  canceled?: boolean;
  filePath?: string;
  error?: string;
}
