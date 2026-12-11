import { apiRequest } from "@/shared/api/typed-client";
import type { CbmConfidence } from "@/lib/learning-api";

export interface StemPlacementItem {
  item_id: string;
  template_id: string;
  atlas_kc_id: string;
  kc_name: string;
  module_id?: string;
  module_name?: string;
  question_type: "choice" | "short";
  prompt: string;
  options: Record<string, string>;
  verifier_plugin?: string;
  is_external_prereq?: boolean;
  subject_id?: string;
}

export interface StemPlacementM0Prereq {
  atlas_kc_id: string;
  name_zh: string;
  subject_id?: string;
  posterior?: number;
}

export interface StemPlacementSummary {
  path_id?: string;
  subject_id?: string;
  placement_completed: boolean;
  zero_base_fast_start?: boolean;
  exempted_count: number;
  probed_direct_count?: number;
  inferred_ancestor_count?: number;
  m0_prereqs: StemPlacementM0Prereq[];
  starting_kp_id?: string;
  starting_kp_name?: string;
  message?: string;
}

export interface StemPlacementStartRequest {
  path_id: string;
  subject_id?: string;
  zero_base_fast_start?: boolean;
  language?: "zh" | "en";
}

export interface StemPlacementStartResponse {
  session_token: string;
  path_id: string;
  subject_id: string;
  completed: boolean;
  question_index: number;
  min_questions: number;
  max_questions: number;
  current_item: StemPlacementItem | null;
  summary?: StemPlacementSummary | null;
}

export interface StemPlacementAnswerRequest {
  session_token: string;
  item_id: string;
  answer?: string;
  skipped?: boolean;
  confidence?: CbmConfidence;
  language?: "zh" | "en";
}

export interface StemPlacementAnswerFeedback {
  passed: boolean;
  skipped: boolean;
  misconception_code?: string;
  bridge_zh?: string;
  note?: string;
}

export interface StemPlacementAnswerResponse {
  session_token: string;
  completed: boolean;
  question_index: number;
  min_questions: number;
  max_questions: number;
  consecutive_skips: number;
  last_feedback?: StemPlacementAnswerFeedback | null;
  next_item: StemPlacementItem | null;
  can_commit?: boolean;
}

export interface StemPlacementCommitRequest {
  session_token?: string;
  path_id: string;
  subject_id?: string;
  zero_base_fast_start?: boolean;
  language?: "zh" | "en";
}

export interface DetourPopRequest {
  scope: "top" | "all";
}

export interface DetourPopResponse {
  status: string;
  remaining_depth: number;
  deferred_atlas_ids: string[];
  next_kp_id?: string;
  next_kp_name?: string;
}

/**
 * Start an adaptive STEM Atlas placement session (or trigger 1-click zero-base
 * fast start). Note: Track 2C registers these routes concurrently; route casts
 * keep `typecheck` clean until the Integrator regenerates OpenAPI contracts,
 * while preserving static route literals for `routes:check`.
 */
export function startStemPlacement(
  payload: StemPlacementStartRequest,
  workspaceId?: string,
): Promise<StemPlacementStartResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/stem-atlas/placement/start" as never,
    {
      body: payload,
      fallbackMessage: "Failed to start STEM placement",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<StemPlacementStartResponse>;
}

export function answerStemPlacement(
  payload: StemPlacementAnswerRequest,
  workspaceId?: string,
): Promise<StemPlacementAnswerResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/stem-atlas/placement/answer" as never,
    {
      body: payload,
      fallbackMessage: "Failed to submit STEM placement answer",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<StemPlacementAnswerResponse>;
}

export function commitStemPlacement(
  payload: StemPlacementCommitRequest,
  workspaceId?: string,
): Promise<StemPlacementSummary> {
  return apiRequest(
    "post",
    "/api/mastery-paths/stem-atlas/placement/commit" as never,
    {
      body: payload,
      fallbackMessage: "Failed to commit STEM placement",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<StemPlacementSummary>;
}

export function popDetourFrame(
  bookId: string,
  payload: DetourPopRequest = { scope: "top" },
  workspaceId?: string,
): Promise<DetourPopResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/progress/{book_id}/detour/pop" as never,
    {
      path: { book_id: bookId },
      body: payload,
      fallbackMessage: "Failed to return to mainline objective",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<DetourPopResponse>;
}

export interface AtlasOutlineSubKcNode {
  sub_kc_id: string;
  name_zh: string;
  kp_type: "memory" | "concept" | "procedure" | "design";
  tier: "A" | "B" | "C";
  est_minutes: number;
  difficulty_tier: number;
  is_placement_anchor: boolean;
  template_quality: "generic" | "module_level" | "dedicated_verified";
  prerequisite_ids: string[];
  soft_reference_ids: string[];
  mastery_tier:
    | "unseen"
    | "placement_provisional"
    | "practiced_assisted"
    | "provisional_mastered"
    | "verified_mastered";
}

export interface AtlasOutlineTopicNode {
  topic_id: string;
  unit_id: string;
  title_zh: string;
  textbook_section: string;
  est_minutes: number;
  tier: "A" | "B" | "C";
  sub_kcs: AtlasOutlineSubKcNode[];
}

export interface AtlasOutlineUnitNode {
  unit_id: string;
  module_id: string;
  semester_id: string;
  semester_order: number;
  order: number;
  name_zh: string;
  core_literacy_goals_zh: string[];
  recommended_hours: number;
  mandatory_experiments: string[];
  prereq_units: string[];
  successor_units: string[];
  topics: AtlasOutlineTopicNode[];
}

export interface AtlasSubjectOutlineResponse {
  subject_id: string;
  name_zh: string;
  name_en: string;
  grade_band: string;
  discipline_family: "math" | "physics" | "chemistry" | "biology";
  schema_version: string;
  curriculum_spine_zh: string;
  total_units: number;
  total_topics: number;
  total_sub_kcs: number;
  total_hours: number;
  units: AtlasOutlineUnitNode[];
}

export function fetchStemSubjectOutline(
  subjectId: string,
  options?: { pathId?: string; workspaceId?: string },
): Promise<AtlasSubjectOutlineResponse> {
  return apiRequest(
    "get",
    "/api/mastery-paths/stem-atlas/subjects/{subject_id}/outline" as never,
    {
      path: { subject_id: subjectId },
      ...(options?.pathId ? { query: { path_id: options.pathId } } : {}),
      fallbackMessage: "Failed to load subject outline",
      ...(options?.workspaceId !== undefined
        ? { workspaceId: options.workspaceId }
        : {}),
    } as never,
  ) as unknown as Promise<AtlasSubjectOutlineResponse>;
}
