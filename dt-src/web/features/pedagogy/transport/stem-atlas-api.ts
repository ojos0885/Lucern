import { apiRequest } from "@/shared/api/typed-client";
import type { components } from "@/contracts/generated/api";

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

export type StemPlacementStartRequest = components["schemas"]["StemPlacementStartRequest"] & {
  path_id: string;
};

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

export type StemPlacementAnswerRequest = components["schemas"]["StemPlacementAnswerRequest"] & {
  session_token: string;
  item_id: string;
};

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

export type StemPlacementCommitRequest = components["schemas"]["StemPlacementCommitRequest"] & {
  path_id: string;
};

export type DetourPopRequest = components["schemas"]["DetourPopRequest"] & {
  scope: "top" | "all";
};

export interface DetourPopResponse {
  status: string;
  remaining_depth: number;
  deferred_atlas_ids: string[];
  next_kp_id?: string;
  next_kp_name?: string;
}

// The placement endpoints return open JSON objects. Keep request and route checking generated.
export function startStemPlacement(
  payload: StemPlacementStartRequest,
  workspaceId?: string,
): Promise<StemPlacementStartResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/stem-atlas/placement/start",
    {
      body: payload,
      fallbackMessage: "Failed to start STEM placement",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    },
  ) as unknown as Promise<StemPlacementStartResponse>;
}

export function answerStemPlacement(
  payload: StemPlacementAnswerRequest,
  workspaceId?: string,
): Promise<StemPlacementAnswerResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/stem-atlas/placement/answer",
    {
      body: payload,
      fallbackMessage: "Failed to submit STEM placement answer",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    },
  ) as unknown as Promise<StemPlacementAnswerResponse>;
}

export function commitStemPlacement(
  payload: StemPlacementCommitRequest,
  workspaceId?: string,
): Promise<StemPlacementSummary> {
  return apiRequest(
    "post",
    "/api/mastery-paths/stem-atlas/placement/commit",
    {
      body: payload,
      fallbackMessage: "Failed to commit STEM placement",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    },
  ) as unknown as Promise<StemPlacementSummary>;
}

export function popDetourFrame(
  bookId: string,
  payload: DetourPopRequest = { scope: "top" },
  workspaceId?: string,
): Promise<DetourPopResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/progress/{book_id}/detour/pop",
    {
      path: { book_id: bookId },
      body: payload,
      fallbackMessage: "Failed to return to mainline objective",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    },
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

export interface AtlasEditionSummary {
  subject_id: string;
  edition_id: string;
  edition_name_zh: string;
  edition_name_en: string;
  publisher_zh: string;
  is_default: boolean;
  aliases: string[];
  volume_count: number;
  chapter_count: number;
  section_count: number;
  sub_kc_count: number;
}

export interface AtlasEditionSubKcNode {
  sub_kc_id: string;
  name_zh: string;
  kp_type: "memory" | "concept" | "procedure" | "design";
  tier: "A" | "B" | "C";
  est_minutes: number;
  mastery_tier:
    | "unseen"
    | "placement_provisional"
    | "practiced_assisted"
    | "provisional_mastered"
    | "verified_mastered";
  raw_state: "unseen" | "familiar" | "practicing" | "verified" | "decaying";
  ui_state: "verified" | "learning" | "review_due" | "unseen";
}

export interface AtlasEditionSectionNode {
  section_id: string;
  title_zh: string;
  topic_ids: string[];
  sub_kc_ids: string[];
  sub_kcs: AtlasEditionSubKcNode[];
  total_sub_kcs: number;
  completed_sub_kcs: number;
  progress_pct: number;
}

export interface AtlasEditionChapterNode {
  chapter_id: string;
  title_zh: string;
  sections: AtlasEditionSectionNode[];
  total_sub_kcs: number;
  completed_sub_kcs: number;
  progress_pct: number;
}

export interface AtlasEditionVolumeNode {
  volume_id: string;
  title_zh: string;
  chapters: AtlasEditionChapterNode[];
  total_sub_kcs: number;
  completed_sub_kcs: number;
  progress_pct: number;
}

export interface AtlasEditionOutlineResponse {
  schema_version: string;
  subject_id: string;
  edition_id: string;
  edition_name_zh: string;
  edition_name_en: string;
  publisher_zh: string;
  is_default: boolean;
  total_sub_kcs: number;
  completed_sub_kcs: number;
  progress_pct: number;
  state_summary: {
    verified: number;
    learning: number;
    review_due: number;
    unseen: number;
  };
  next_sub_kc_id: string | null;
  volumes: AtlasEditionVolumeNode[];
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
  default_edition_id?: string;
  editions?: AtlasEditionSummary[];
  active_edition?: AtlasEditionOutlineResponse | null;
}

export function fetchStemSubjectOutline(
  subjectId: string,
  options?: {
    pathId?: string;
    editionId?: string;
    includeUnits?: boolean;
    workspaceId?: string;
    signal?: AbortSignal;
  },
): Promise<AtlasSubjectOutlineResponse> {
  const query: {
    path_id?: string;
    edition_id?: string;
    include_units?: boolean;
  } = {};
  if (options?.pathId) query.path_id = options.pathId;
  if (options?.editionId) query.edition_id = options.editionId;
  if (options?.includeUnits === false) query.include_units = false;
  return apiRequest(
    "get",
    "/api/mastery-paths/stem-atlas/subjects/{subject_id}/outline",
    {
      path: { subject_id: subjectId },
      ...(Object.keys(query).length > 0 ? { query } : {}),
      ...(options?.signal ? { signal: options.signal } : {}),
      fallbackMessage: "Failed to load subject outline",
      ...(options?.workspaceId !== undefined
        ? { workspaceId: options.workspaceId }
        : {}),
    },
  ) as Promise<AtlasSubjectOutlineResponse>;
}
