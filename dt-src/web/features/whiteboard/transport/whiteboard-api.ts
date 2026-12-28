import { apiRequest } from "@/shared/api/typed-client";

export type WhiteboardSourceMode =
  | "offline_s2d_a3"
  | "offline_compiled"
  | "local_tutor_stream"
  | "cloud_llm_stream";

export type AnatomyTone = "focal" | "info" | "ok" | "risk";

export type MicroChartKind =
  | "formula_anatomy_card"
  | "kpi_comparison_bar"
  | "causal_dependency_tree"
  | "function_micro_element"
  | "vector_force_diagram"
  | "matrix_grid_transform"
  | "contrast_pair_card";

export interface FormulaAnatomyBreakdownItem {
  symbol_latex: string;
  role_label_zh: string;
  explanation_zh: string;
  semantic_tone: AnatomyTone;
  byrne_ref?: string;
}

export interface FormulaAnatomyCardSpec {
  kind: "formula_anatomy_card";
  title_zh: string;
  intuition_one_liner_zh: string;
  problem_it_solves_zh?: string;
  hero_formula_latex: string;
  symbol_breakdowns: FormulaAnatomyBreakdownItem[];
  top_trap?: {
    misconception_code?: string;
    trap_zh: string;
    counterexample_zh?: string;
  } | null;
  prev_next_bridge_zh?: string;
}

export interface KpiComparisonBarItem {
  label: string;
  value: number;
  highlight?: boolean;
  note?: string;
}

export interface KpiComparisonBarSeries {
  name: string;
  values: number[];
}

export interface KpiComparisonBarSpec {
  kind: "kpi_comparison_bar";
  title_zh: string;
  subtitle_zh?: string;
  unit?: string;
  bars: KpiComparisonBarItem[];
  labels?: string[];
  series?: KpiComparisonBarSeries[];
  callout?: {
    label: string;
    value: string;
    tone?: AnatomyTone;
  } | null;
}

export interface CausalDependencyNode {
  id: string;
  symbol_latex: string;
  label_zh?: string;
  role: "dependent" | "intermediate" | "independent" | "condition";
  level: number;
}

export interface CausalDependencyEdge {
  from: string;
  to: string;
  edge_latex?: string;
  edge_label_zh?: string;
  path_group?: string;
  tone?: AnatomyTone;
}

export interface CausalDependencyTreeSpec {
  kind: "causal_dependency_tree";
  title_zh: string;
  subtitle_zh?: string;
  orientation: "top_down" | "left_right";
  nodes: CausalDependencyNode[];
  edges: CausalDependencyEdge[];
  chain_rule_summary_latex?: string;
}

export interface FunctionCurveSpec {
  id: string;
  label: string;
  points: Array<[number, number]>;
  tone: AnatomyTone;
}

export interface FunctionMicroElementSpec {
  kind: "function_micro_element";
  title_zh: string;
  x_range: [number, number];
  y_range: [number, number];
  curves: FunctionCurveSpec[];
  shaded_area?: {
    curve_id: string;
    x0: number;
    x1: number;
    label?: string;
  } | null;
  annotations?: Array<{
    x: number;
    y: number;
    text: string;
  }>;
  process_steps?: Array<{
    label: string;
    description: string;
  }>;
}

export interface VectorForceSpecItem {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  label: string;
  tone: AnatomyTone;
  dashed?: boolean;
}

export interface VectorAngleSpecItem {
  cx: number;
  cy: number;
  r: number;
  start_deg: number;
  end_deg: number;
  label: string;
}

export interface VectorForceDiagramSpec {
  kind: "vector_force_diagram";
  title_zh: string;
  view_box: [number, number];
  vectors: VectorForceSpecItem[];
  angles?: VectorAngleSpecItem[];
}

export interface MatrixGridTransformSpec {
  kind: "matrix_grid_transform";
  title_zh: string;
  matrix_2x2: [[number, number], [number, number]];
  show_unit_square: boolean;
  basis_labels: [string, string];
  det_caption?: string;
  table_columns?: string[];
  table_rows?: string[][];
  display_matrices?: Array<{
    label: string;
    cells: string[][];
  }>;
}

export interface ContrastPairColumnSpec {
  heading: string;
  tone: "ok" | "info" | "risk" | "focal";
  bullets: string[];
  formula_latex?: string;
}

export interface ContrastPairCardSpec {
  kind: "contrast_pair_card";
  title_zh: string;
  left: ContrastPairColumnSpec;
  right: ContrastPairColumnSpec;
}

export type NormalizedMicroChartSpec =
  | FormulaAnatomyCardSpec
  | KpiComparisonBarSpec
  | CausalDependencyTreeSpec
  | FunctionMicroElementSpec
  | VectorForceDiagramSpec
  | MatrixGridTransformSpec
  | ContrastPairCardSpec;

export interface WhiteboardQuickCheckSpec {
  check_id: string;
  kc_id: string;
  question_zh: string;
  expected_answer_canonical: string;
  solution_markdown?: string | null;
  accepted_variants: string[];
  sympy_expr?: string | null;
  praise_zh?: string;
  gentle_nudge_zh?: string;
  must_include_any?: string[][];
  trap_patterns?: string[];
  anchor_frame_id: string;
  anchor_block_id: string;
}

export interface WhiteboardBlockCitation {
  label: string;
  material_id?: string;
  page?: number;
}

export interface WhiteboardStepKeyframe {
  frame_index: number;
  /** Presentation only. The learner can always re-open the pinned experiment. */
  collapsed_by_default?: boolean;
  values?: Record<string, number | string | boolean>;
  reveal_aux_up_to?: number;
  highlight_refs?: string[];
  camera?: { yaw_deg: number; pitch_deg: number };
}

export interface WhiteboardKitLabBlock {
  id: string;
  kind: "kit_lab";
  template_id: string;
  scene_id?: string;
  params: Record<string, string | number | boolean | null>;
  step_keyframes?: WhiteboardStepKeyframe[];
  title: string;
  html?: string;
}

export type WhiteboardBlock =
  | {
      id: string;
      kind: "concept_heading";
      title: string;
      subtitle?: string;
      citation?: WhiteboardBlockCitation | null;
    }
  | {
      id: string;
      kind: "board_markdown";
      markdown: string;
      tone?: "neutral" | "analogy" | "pitfall";
    }
  | {
      id: string;
      kind: "diagram_svg";
      svg: string;
      caption: string;
      downloadable: true;
      source_id?: string;
    }
  | WhiteboardKitLabBlock
  | {
      id: string;
      kind: "micro_chart";
      chart_type: MicroChartKind;
      title_zh: string;
      subtitle_zh?: string;
      normalized_spec: NormalizedMicroChartSpec;
      downloadable: true;
      pinnable: true;
    }
  | {
      id: string;
      kind: "quick_check_anchor";
      check_id: string;
      prompt: string;
    };

export interface WhiteboardNarrationCue {
  cue_id: string;
  block_id: string;
  start_ms: number;
  end_ms: number;
  text: string;
}

export interface WhiteboardNarration {
  audio_url?: string | null;
  tts_fallback_mode: "opus_pack" | "local_onnx" | "web_speech" | "silent_timer";
  spoken_narration_zh: string;
  subtitle_zh?: string;
  duration_ms: number;
  captions: WhiteboardNarrationCue[];
}

export interface WhiteboardLessonFrame {
  frame_id: string;
  frame_index: number;
  lesson_phase: "p1_hook" | "p2_build" | "p3_l0_demo";
  keypoint_zh: string;
  blocks: WhiteboardBlock[];
  narration: WhiteboardNarration;
  quick_check?: WhiteboardQuickCheckSpec | null;
}

export type WhiteboardPersistentVisual = Extract<
  WhiteboardBlock,
  { kind: "kit_lab" | "diagram_svg" | "micro_chart" }
>;

export interface WhiteboardLessonDeck {
  schema_version: 1;
  deck_id: string;
  path_id: string;
  kp_id: string;
  topic_id?: string | null;
  subject_id?: string | null;
  source_mode: WhiteboardSourceMode;
  total_frames: number;
  frames: WhiteboardLessonFrame[];
  estimated_minutes: number;
  familiar_progress?: number;
  last_frame_id?: string | null;
  persistent_visual?: WhiteboardPersistentVisual | null;
  pinned_lab?: WhiteboardKitLabBlock | null;
  feynman_intuition_zh?: string;
  suggested_questions_zh?: string[];
}

export interface QuickCheckGradeRequest {
  deck_id?: string;
  kp_id: string;
  check_id: string;
  frame_id: string;
  learner_answer: string;
  guidance_policy?: "direct_walkthrough" | "guided_flexible" | "strict_lock";
  language?: "zh" | "en";
}

export interface QuickCheckGradeResponse {
  check_id: string;
  kp_id: string;
  verdict: "correct" | "partial" | "misconception" | "uncertain";
  tier_hit: "tier1_sympy" | "tier2_anchor" | "tier3_tutor";
  latency_ms: number;
  feedback_zh: string;
  feedback_en?: string;
  matched_misconception_code?: string | null;
  jump_anchor_id?: string | null;
  familiar_progress: number;
  mutates_verified_mastered: false;
  mutates_fsrs: false;
}

export interface WhiteboardHighlightMetadata {
  path_id?: string;
  kp_id?: string;
  frame_id?: string;
  block_id?: string;
  anchor_index?: number;
  highlight_kind?: "frame" | "micro_chart" | "formula" | "manual";
  include_in_cheatsheet?: boolean;
  [key: string]: string | number | boolean | null | undefined;
}

export interface WhiteboardOutcomeItem {
  id: string;
  kind: "note" | "card" | "mistake" | "comparison";
  title: string;
  body?: string;
  prompt?: string;
  revision?: number;
  updated_at?: number;
  source_count?: number;
  metadata?: Record<string, string | number | boolean | null>;
}

export interface SaveWhiteboardHighlightPayload {
  kind: "note";
  title: string;
  body: string;
  prompt?: string;
  confirmed: true;
  metadata: Record<string, string | number | boolean | null>;
}

export interface CoreMemoryCardResponse {
  schema_version: 1;
  language: "zh" | "en";
  subject_id: string;
  path_id: string;
  weak_spots: string[];
  recent_breakthrough: string;
  pace_preference: string;
  rendered_text: string;
  char_count: number;
  token_estimate: number;
  user_overridden: boolean;
  updated_at: string;
}

export interface WhiteboardBtwRequest {
  question: string;
  context_excerpt?: string;
  parent_session_id?: string;
  material_id?: string;
  locator?: string;
  step_scaffold_session_id?: string;
  frame_id?: string;
  language?: "zh" | "en";
}

export interface WhiteboardBtwResponse {
  answer: string;
  spoiler_guarded: boolean;
  spoiler_notice: string;
  status: "ok" | "no_llm_configured" | "error";
  copyable_prompt: string;
  latency_ms: number;
  source: "llm" | "prebaked_offline" | "fallback";
  jump_anchor_id?: string | null;
  core_memory_card_text?: string;
}

export interface LessonCheatsheetRequest {
  path_id?: string;
  course_filter?: string;
  language?: string;
}

export interface LessonCheatsheetResponse {
  title: string;
  markdown: string;
  weak_count?: number;
  formula_count?: number;
  pinned_count?: number;
}

const AI_WHITEBOARD_TIMEOUT_MS = 120_000;

export function fetchWhiteboardLessonDeck(
  pathId: string,
  kpId: string,
  options?: { language?: "zh" | "en"; workspaceId?: string; aiLive?: boolean },
): Promise<WhiteboardLessonDeck> {
  const query: Record<string, string | boolean> = {};
  if (options?.language) query.language = options.language;
  if (options?.aiLive) query.ai_live = true;
  return apiRequest(
    "get",
    "/api/mastery-paths/topics/{path_id}/whiteboard-frames/{kp_id}" as never,
    {
      path: { path_id: pathId, kp_id: kpId },
      ...(Object.keys(query).length > 0 ? { query } : {}),
      ...(options?.aiLive ? { timeoutMs: AI_WHITEBOARD_TIMEOUT_MS } : {}),
      fallbackMessage: "Failed to load whiteboard lesson deck",
      ...(options?.workspaceId !== undefined ? { workspaceId: options.workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WhiteboardLessonDeck>;
}

export function gradeWhiteboardQuickCheck(
  pathId: string,
  payload: QuickCheckGradeRequest,
  workspaceId?: string,
): Promise<QuickCheckGradeResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/topics/{path_id}/quick-check/grade" as never,
    {
      path: { path_id: pathId },
      body: payload,
      fallbackMessage: "Failed to grade quick check",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<QuickCheckGradeResponse>;
}

export function listWhiteboardHighlights(
  options: { pathId: string; kpId?: string; workspaceId?: string },
): Promise<WhiteboardOutcomeItem[]> {
  const query: Record<string, string | boolean> = {
    path_id: options.pathId,
    include_body: true,
  };
  if (options.kpId) query.kp_id = options.kpId;
  return apiRequest(
    "get",
    "/api/reading/outcomes" as never,
    {
      query,
      cache: "no-store",
      fallbackMessage: "Failed to load pinned highlights",
      ...(options.workspaceId !== undefined ? { workspaceId: options.workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WhiteboardOutcomeItem[]>;
}

export function saveWhiteboardHighlight(
  payload: SaveWhiteboardHighlightPayload,
  workspaceId?: string,
): Promise<WhiteboardOutcomeItem> {
  return apiRequest(
    "post",
    "/api/reading/outcomes" as never,
    {
      body: {
        kind: "note",
        title: payload.title,
        body: payload.body,
        prompt: payload.prompt ?? "",
        sources: [],
        confirmed: true,
        metadata: payload.metadata,
      },
      fallbackMessage: "Failed to save highlight",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WhiteboardOutcomeItem>;
}

export function fetchCoreMemoryCard(
  options: { pathId?: string; subjectId?: string; language?: "zh" | "en"; workspaceId?: string },
): Promise<CoreMemoryCardResponse> {
  const query: Record<string, string> = {};
  if (options.pathId) query.path_id = options.pathId;
  if (options.subjectId) query.subject_id = options.subjectId;
  if (options.language) query.language = options.language;
  return apiRequest(
    "get",
    "/api/memory/core-card" as never,
    {
      query,
      fallbackMessage: "Failed to load core memory card",
      ...(options.workspaceId !== undefined ? { workspaceId: options.workspaceId } : {}),
    } as never,
  ) as unknown as Promise<CoreMemoryCardResponse>;
}

export function askWhiteboardBtw(
  payload: WhiteboardBtwRequest,
  workspaceId?: string,
): Promise<WhiteboardBtwResponse> {
  return apiRequest(
    "post",
    "/api/chat/btw" as never,
    {
      body: payload,
      fallbackMessage: "Failed to ask whiteboard tutor",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WhiteboardBtwResponse>;
}

export interface ExportWhiteboardSvgToWikiPayload {
  source_kind: "manual_clip";
  idempotency_key: string;
  title: string;
  excerpt_markdown: string;
  target_kc_id: string;
  metadata: Record<string, string | number | boolean | null>;
}

export interface ExportWhiteboardSvgToWikiResponse {
  ingest_id: string;
  target_page_key: string;
  deduplicated: boolean;
  mutates_verified_mastered: false;
  mutates_fsrs: false;
}

export function exportWhiteboardSvgToWiki(
  payload: ExportWhiteboardSvgToWikiPayload,
  workspaceId?: string,
): Promise<ExportWhiteboardSvgToWikiResponse> {
  return apiRequest(
    "post",
    "/api/wiki/ingest" as never,
    {
      body: payload,
      fallbackMessage: "Failed to save SVG snapshot to Wiki",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<ExportWhiteboardSvgToWikiResponse>;
}

export function generateLessonCheatsheet(
  payload: LessonCheatsheetRequest,
  workspaceId?: string,
): Promise<LessonCheatsheetResponse> {
  return apiRequest(
    "post",
    "/api/question-notebook/practice/exam-cheatsheet" as never,
    {
      body: payload,
      fallbackMessage: "Failed to generate lesson cheatsheet",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<LessonCheatsheetResponse>;
}
