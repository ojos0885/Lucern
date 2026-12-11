import type { WeeklyPacingPlanV2Response } from "@/features/pedagogy/transport/knowledge-map-api";
import { apiFetch, apiUrl } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export type DirectorStagePhase =
  | "foundation_advance"
  | "synthesis_boss"
  | "final_insulation";

export type DirectorStrategy = "probe_first" | "teach_first";

export type DirectorStatus =
  | "planned"
  | "active"
  | "compressed"
  | "wrapped_early"
  | "completed";

export type DirectorItemKind =
  | "m0_warmup"
  | "new_kc"
  | "interleave_review"
  | "boss_fusion"
  | "final_cram";

export type DirectorItemStage = "learn" | "practice" | "review";

export type DirectorQuadrant =
  | "Q1_goldmine"
  | "Q2_guard"
  | "Q3_defer"
  | "Q4_ballast"
  | "core_new";

export type DirectorItemOutcome =
  | "pending"
  | "in_progress"
  | "completed"
  | "skipped"
  | "deferred";

export interface DirectorItemPayload {
  item_id: string;
  order_index: number;
  kc_id: string;
  boss_id?: string | null;
  title_zh: string;
  title_en: string;
  item_kind: DirectorItemKind;
  stage: DirectorItemStage;
  quadrant: DirectorQuadrant;
  roi_score: number;
  est_minutes: number;
  calibrated_minutes: number;
  outcome: DirectorItemOutcome;
  launch_href: string;
}

export interface DirectorDailyPlanPayload {
  director_session_id: string;
  path_id: string;
  subject_id: string;
  iso_date: string;
  stage_phase: DirectorStagePhase;
  days_to_exam?: number | null;
  cram_only: boolean;
  new_kc_quota: number;
  desired_retention: number;
  strategy: DirectorStrategy;
  kaoyan_track?: string | null;
  budget_minutes: number;
  calibrated_multiplier: number;
  calibration_sample_count: number;
  status: DirectorStatus;
  compressed_from_minutes?: number | null;
  compress_notice_zh?: string;
  compress_notice_en?: string;
  items: DirectorItemPayload[];
}

export interface DirectorTodayResponse {
  has_plan: boolean;
  path_id: string;
  plan?: DirectorDailyPlanPayload | null;
}

export interface SessionRecap30sPayload {
  completed_count: number;
  skipped_count: number;
  deferred_count: number;
  total_active_minutes: number;
  mastered_kcs: string[];
  deferred_kcs: string[];
  summary_zh: string;
  summary_en: string;
  next_step_href: string;
}

export interface DirectorStartRequest {
  item_id?: string;
}

export interface DirectorAdvanceRequest {
  item_id: string;
  outcome: "completed" | "skipped" | "deferred";
  actual_active_sec?: number;
}

export interface DirectorAdvanceResponse {
  plan: DirectorDailyPlanPayload;
  next_item?: DirectorItemPayload | null;
  session_completed: boolean;
  recap_30s?: SessionRecap30sPayload | null;
}

export interface DirectorCompressRequest {
  target_minutes?: number;
  language?: "zh" | "en";
}

export interface DirectorCompressResponse {
  plan: DirectorDailyPlanPayload;
  kept_item_ids: string[];
  deferred_item_ids: string[];
  rescheduled_spread_days: number;
  compute_ms: number;
  notice_zh: string;
  notice_en: string;
}

export interface DirectorWrapEarlyRequest {
  actual_active_sec?: number;
  language?: "zh" | "en";
}

export interface DirectorWrapEarlyResponse {
  plan: DirectorDailyPlanPayload;
  recap_30s: SessionRecap30sPayload;
}

export interface ExamRoiInjectRequest {
  active_exam_set_ids?: string[] | null;
  target_exam_date?: string | null;
}

export interface InterventionDualChoiceOption {
  id: "worked_demo" | "detour_1hop";
  enabled: boolean;
  requires_pin?: boolean;
  kc_id?: string;
  m0_pack_id?: string;
}

export interface InterventionDualChoicePrompt {
  consecutive_misses: number;
  kc_id: string;
  worked_demo_locked: boolean;
  requires_pin: boolean;
  mutates_verified_mastered: false;
  detour_available: boolean;
  detour_kc_id?: string | null;
  detour_m0_pack_id?: string | null;
  options: InterventionDualChoiceOption[];
}

export class DirectorApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "DirectorApiError";
    this.status = status;
  }
}

async function parseJsonResponse<T>(res: Response, fallback: string): Promise<T> {
  if (!res.ok) {
    let detail = `${fallback} (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: unknown; message?: unknown } | null;
      if (body && typeof body.detail === "string" && body.detail.trim()) {
        detail = body.detail;
      } else if (body && typeof body.message === "string" && body.message.trim()) {
        detail = body.message;
      }
    } catch {
      /* ignore non-JSON error body */
    }
    throw new DirectorApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export interface GetDirectorTodayPlanParams {
  pathId?: string;
  subjectId?: string;
  budgetMinutes?: number;
  language?: "zh" | "en";
  workspaceId?: string;
}

export async function getDirectorTodayPlan(
  params: GetDirectorTodayPlanParams = {},
): Promise<DirectorTodayResponse> {
  const qs = new URLSearchParams();
  if (params.pathId?.trim()) qs.set("path_id", params.pathId.trim());
  if (params.subjectId?.trim()) qs.set("subject_id", params.subjectId.trim());
  if (typeof params.budgetMinutes === "number" && Number.isFinite(params.budgetMinutes)) {
    qs.set("budget_minutes", String(Math.round(params.budgetMinutes)));
  }
  if (params.language) qs.set("language", params.language);
  const queryText = qs.toString();
  const path = `/api/mastery-paths/director/today${queryText ? `?${queryText}` : ""}`;
  const res = await apiFetch(apiUrl(scopedUrl(path, params.workspaceId)), {
    method: "GET",
  });
  if (res.status === 404) {
    return {
      has_plan: false,
      path_id: params.pathId?.trim() ?? "",
      plan: null,
    };
  }
  return parseJsonResponse<DirectorTodayResponse>(
    res,
    "Failed to fetch today director plan",
  );
}

export async function startDirectorSession(
  directorSessionId: string,
  payload: DirectorStartRequest = {},
  workspaceId?: string,
): Promise<DirectorDailyPlanPayload> {
  const res = await apiFetch(
    apiUrl(
      scopedUrl(
        `/api/mastery-paths/director/sessions/${encodeURIComponent(directorSessionId)}/start`,
        workspaceId,
      ),
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJsonResponse<DirectorDailyPlanPayload>(
    res,
    "Failed to start director session",
  );
}

export async function advanceDirectorItem(
  directorSessionId: string,
  payload: DirectorAdvanceRequest,
  workspaceId?: string,
): Promise<DirectorAdvanceResponse> {
  const res = await apiFetch(
    apiUrl(
      scopedUrl(
        `/api/mastery-paths/director/sessions/${encodeURIComponent(directorSessionId)}/advance`,
        workspaceId,
      ),
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJsonResponse<DirectorAdvanceResponse>(
    res,
    "Failed to advance director item",
  );
}

export async function compressDirectorSession(
  directorSessionId: string,
  payload: DirectorCompressRequest = { target_minutes: 10 },
  workspaceId?: string,
): Promise<DirectorCompressResponse> {
  const res = await apiFetch(
    apiUrl(
      scopedUrl(
        `/api/mastery-paths/director/sessions/${encodeURIComponent(directorSessionId)}/compress`,
        workspaceId,
      ),
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJsonResponse<DirectorCompressResponse>(
    res,
    "Failed to compress director session",
  );
}

export async function wrapDirectorSessionEarly(
  directorSessionId: string,
  payload: DirectorWrapEarlyRequest = {},
  workspaceId?: string,
): Promise<DirectorWrapEarlyResponse> {
  const res = await apiFetch(
    apiUrl(
      scopedUrl(
        `/api/mastery-paths/director/sessions/${encodeURIComponent(directorSessionId)}/wrap-early`,
        workspaceId,
      ),
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJsonResponse<DirectorWrapEarlyResponse>(
    res,
    "Failed to wrap director session early",
  );
}

export async function injectExamRoiIntoPacing(
  pathId: string,
  payload: ExamRoiInjectRequest = {},
  workspaceId?: string,
): Promise<WeeklyPacingPlanV2Response> {
  const res = await apiFetch(
    apiUrl(
      scopedUrl(
        `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/pacing/inject-exam-roi`,
        workspaceId,
      ),
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJsonResponse<WeeklyPacingPlanV2Response>(
    res,
    "Failed to inject exam ROI into pacing",
  );
}
