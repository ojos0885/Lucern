import { apiRequest } from "@/shared/api/typed-client";
import type {
  KaoyanTrack,
  KnowledgeTier,
  PacingPreferencesUpdateRequest,
  StudyGoal,
} from "@/lib/learning-api";

export type RawMasteryState =
  | "unseen"
  | "familiar"
  | "practicing"
  | "verified"
  | "decaying";

export type UiMasteryBucket =
  | "verified"
  | "learning"
  | "review_due"
  | "unseen";

export interface KnowledgeMapCrossBridge {
  bridge_id: string;
  source_kc_id: string;
  target_subject_id: string;
  target_subject_name_zh: string;
  target_kc_id: string;
  target_kc_name_zh: string;
  relation_zh: string;
  target_pack_installed?: boolean;
  target_pack_size_bytes?: number;
}

export interface KnowledgeMapSubKcNode {
  sub_kc_id: string;
  name_zh: string;
  kp_type: "concept" | "procedure" | "memory" | "design";
  tier: "A" | "B" | "C";
  est_minutes: number;
  raw_state: RawMasteryState;
  ui_state: UiMasteryBucket;
  familiar_progress: number;
  prerequisite_ids: string[];
  priority_consolidate: boolean;
  fire_implicitly_refreshed: boolean;
  whiteboard_ready: boolean;
  cross_subject_bridges: KnowledgeMapCrossBridge[];
}

export interface KnowledgeMapTopicNode {
  topic_id: string;
  unit_id: string;
  title_zh: string;
  textbook_section: string;
  est_minutes: number;
  prereq_topic_ids: string[];
  prereq_badge: "prereq_first" | "current_focus" | "next_unlock" | "completed";
  sub_kcs: KnowledgeMapSubKcNode[];
}

export interface KnowledgeMapUnitNode {
  unit_id: string;
  order: number;
  layer: number;
  column_hint: number;
  name_zh: string;
  core_literacy_goals_zh: string[];
  mandatory_experiments: string[];
  prereq_units: string[];
  successor_units: string[];
  segment_counts: Record<UiMasteryBucket, number>;
  topics: KnowledgeMapTopicNode[];
}

export interface KnowledgeMapCurrentFocus {
  unit_id: string;
  topic_id: string;
  sub_kc_id: string;
  reason_zh: string;
}

export interface KnowledgeMapStarEdge {
  from_unit_id: string;
  to_unit_id: string;
  edge_kind: "hard_prereq" | "soft_ref";
}

export interface KnowledgeMapResponse {
  path_id: string;
  source_kind: "stem_atlas_v2" | "custom_pdf_path";
  subject_id: string;
  title_zh: string;
  overall_mastery_pct: number;
  state_summary: Record<UiMasteryBucket, number>;
  current_focus: KnowledgeMapCurrentFocus | null;
  units: KnowledgeMapUnitNode[];
  star_map_edges: KnowledgeMapStarEdge[];
  cross_subject_bridges: KnowledgeMapCrossBridge[];
}

export type ExamTriageQuadrant =
  | "high_yield_weak"
  | "high_yield_decaying"
  | "core_new"
  | "low_yield_defer";

export interface DailyTaskItem {
  task_id: string;
  kp_id: string;
  title_zh: string;
  bucket: "m0_patch" | "new_lesson" | "interleave_review" | "delayed_recall";
  tag_zh: string;
  est_minutes: number;
  quadrant: ExamTriageQuadrant;
  retention_pct?: number | null;
  recommended_action: "learn_whiteboard" | "zen_practice" | "review_notes";
  action_href: string;
  completed: boolean;
}

export type WeekdaySlot = "mon" | "tue" | "wed" | "thu" | "fri" | "weekend";

export interface DailyPlanSlotV2 {
  day_index: number;
  iso_date: string;
  weekday_slot: WeekdaySlot;
  is_today: boolean;
  budget_minutes: number;
  buckets: Record<string, number>;
  m0_patch_kcs: string[];
  new_lesson_kcs: string[];
  interleave_review_kcs: string[];
  delayed_recall_kcs: string[];
  unit_checkpoint_id?: string | null;
  why_scheduled_zh: string;
  why_scheduled_en: string;
  tasks: DailyTaskItem[];
}

export interface PacingGanttStage {
  stage_id: string;
  unit_id?: string | null;
  label_zh: string;
  start_date: string;
  end_date: string;
  progress_pct: number;
  status: "completed" | "active" | "upcoming" | "compressed";
}

export interface FivePhaseMilestone {
  phase_index: 1 | 2 | 3 | 4 | 5;
  label_zh: string;
  status: "done" | "current" | "pending";
  target_date?: string | null;
}

export interface WeeklyPacingKpiSummary {
  plan_progress_pct: number;
  exam_countdown_days: number | null;
  weekly_days: number;
  weekly_minutes: number;
  today_done_count: number;
  today_total_count: number;
  today_remaining_minutes: number;
  fire_saved_reviews_7d: number;
}

export interface WeeklyPacingPlanV2Response {
  path_id: string;
  subject_id: string;
  week_start: string;
  study_goal: StudyGoal;
  weekly_minutes_budget: number;
  study_days_per_week: number;
  daily_budget_minutes: number;
  target_exam_date?: string | null;
  current_school_unit_id?: string | null;
  active_unfolded_tiers: KnowledgeTier[];
  overdue_cap_applied: boolean;
  deferred_overdue_count: number;
  deferred_c_tier_kcs?: string[];
  burnout_rescheduled: boolean;
  burnout_notice_zh: string;
  burnout_notice_en?: string;
  kaoyan_track?: KaoyanTrack | null;
  kaoyan_track_active_count?: number | null;
  kaoyan_track_pruned_count?: number | null;
  kaoyan_track_notice_zh?: string;
  kaoyan_track_notice_en?: string;
  kaoyan_pruned_kc_ids?: string[];
  kpi_summary?: WeeklyPacingKpiSummary;
  today_iso?: string;
  gantt_stages?: PacingGanttStage[];
  five_phase_milestones?: FivePhaseMilestone[];
  days: DailyPlanSlotV2[];
}

export interface DailyTaskToggleResponse {
  path_id: string;
  task_id: string;
  iso_date: string;
  completed: boolean;
  mutates_fsrs: false;
  mutates_verified_mastered: false;
}

export interface RecomputePacingPayload {
  study_goal?: StudyGoal;
  target_exam_date?: string | null;
  weekly_minutes_budget?: number;
  days_inactive_override?: number | null;
}

export interface ClassroomOutcomeMetadata {
  path_id?: string;
  kp_id?: string;
  frame_id?: string;
  highlight_kind?: string;
  include_in_cheatsheet?: boolean | string;
  [key: string]: string | number | boolean | null | undefined;
}

export interface ClassroomOutcomeItem {
  id: string;
  kind: "note" | "card" | "mistake" | "comparison";
  title: string;
  prompt: string;
  body?: string;
  revision: number;
  updated_at: number;
  source_count?: number;
  metadata?: ClassroomOutcomeMetadata;
}

export interface CoreMemoryCardPayload {
  schema_version?: number;
  language?: "zh" | "en";
  subject_id?: string;
  path_id?: string;
  weak_spots?: string[];
  recent_breakthrough?: string;
  pace_preference?: string;
  rendered_text: string;
  char_count?: number;
  token_estimate?: number;
  user_overridden?: boolean;
  updated_at?: string;
}

export function fetchTopicKnowledgeMap(
  pathId: string,
  workspaceId?: string,
): Promise<KnowledgeMapResponse> {
  return apiRequest(
    "get",
    "/api/mastery-paths/topics/{path_id}/knowledge-map" as never,
    {
      path: { path_id: pathId },
      fallbackMessage: "Failed to load topic knowledge map",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<KnowledgeMapResponse>;
}

export function fetchWeeklyPacingPlanV2(
  pathId: string,
  workspaceId?: string,
): Promise<WeeklyPacingPlanV2Response> {
  return apiRequest(
    "get",
    "/api/mastery-paths/topics/{path_id}/weekly-plan" as never,
    {
      path: { path_id: pathId },
      fallbackMessage: "Failed to load weekly pacing plan",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WeeklyPacingPlanV2Response>;
}

export function updateWeeklyPacingPreferencesV2(
  pathId: string,
  payload: PacingPreferencesUpdateRequest,
  workspaceId?: string,
): Promise<WeeklyPacingPlanV2Response> {
  return apiRequest(
    "put",
    "/api/mastery-paths/topics/{path_id}/pacing-preferences" as never,
    {
      path: { path_id: pathId },
      body: payload,
      fallbackMessage: "Failed to update pacing preferences",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WeeklyPacingPlanV2Response>;
}

export function recomputeTopicPacingPlan(
  pathId: string,
  payload: RecomputePacingPayload = {},
  workspaceId?: string,
): Promise<WeeklyPacingPlanV2Response> {
  return apiRequest(
    "post",
    "/api/mastery-paths/topics/{path_id}/pacing/recompute" as never,
    {
      path: { path_id: pathId },
      body: payload,
      fallbackMessage: "Failed to recompute pacing plan",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WeeklyPacingPlanV2Response>;
}

export function toggleDailyTaskCheckin(
  pathId: string,
  taskId: string,
  completed?: boolean,
  workspaceId?: string,
): Promise<DailyTaskToggleResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/topics/{path_id}/daily-tasks/{task_id}/toggle" as never,
    {
      path: { path_id: pathId, task_id: taskId },
      body: completed !== undefined ? { completed } : {},
      fallbackMessage: "Failed to update daily task check-in",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<DailyTaskToggleResponse>;
}

export function fetchClassroomOutcomes(
  options: {
    pathId?: string;
    kpId?: string;
    includeBody?: boolean;
    workspaceId?: string;
  } = {},
): Promise<ClassroomOutcomeItem[]> {
  const query: Record<string, string | boolean> = {
    include_body: options.includeBody ?? true,
  };
  if (options.pathId) query.path_id = options.pathId;
  if (options.kpId) query.kp_id = options.kpId;
  return apiRequest(
    "get",
    "/api/reading/outcomes" as never,
    {
      query,
      fallbackMessage: "Failed to load classroom keypoints",
      ...(options.workspaceId !== undefined
        ? { workspaceId: options.workspaceId }
        : {}),
    } as never,
  ) as unknown as Promise<ClassroomOutcomeItem[]>;
}

export function fetchCoreMemoryCard(
  pathId?: string,
  language: "zh" | "en" = "zh",
): Promise<CoreMemoryCardPayload> {
  return apiRequest(
    "get",
    "/api/memory/core-card" as never,
    {
      query: { ...(pathId ? { path_id: pathId } : {}), language },
      skipAuthRedirect: true,
      fallbackMessage: "Failed to load core memory card",
    } as never,
  ) as unknown as Promise<CoreMemoryCardPayload>;
}
