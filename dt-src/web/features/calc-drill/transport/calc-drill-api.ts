import { apiFetch } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export type CalcTrack = "M1" | "M2" | "M3";
export type CalcLevelStatus = "available" | "completed" | "mastered";
export type CalcInputKind = "expr" | "number" | "matrix" | "equation" | "tuple";

export interface CalcLevelSummary {
  level_no: number;
  code: string;
  title_zh: string;
  title_en: string;
  generator_id: string;
  atlas_kc_id: string;
  difficulty: number;
  kaoyan_tracks: string[];
  status: CalcLevelStatus;
  best_accuracy_pct: number | null;
  attempts_count: number;
  streak: number;
}

export interface CalcDomainCurriculum {
  domain_id: string;
  title_zh: string;
  title_en: string;
  total_count: number;
  completed_count: number;
  levels: CalcLevelSummary[];
}

export interface CalcCurriculumResponse {
  track: CalcTrack;
  total_levels: number;
  completed_levels: number;
  mastered_levels: number;
  domains: CalcDomainCurriculum[];
}

export interface CalcSessionItem {
  item_index: number;
  seed: number;
  prompt_latex: string;
  prompt_zh: string;
  prompt_en?: string;
  hint_zh: string;
  hint_en?: string;
  input_kind: CalcInputKind;
  expected_format_hint_zh: string;
  expected_format_hint_en?: string;
}

export interface CalcSessionResponse {
  session_token: string;
  level_no: number;
  track: CalcTrack;
  domain_id: string;
  generator_id: string;
  atlas_kc_id: string;
  items: CalcSessionItem[];
}

export interface CalcGradeRequest {
  seed: number;
  answer: string;
  elapsed_sec?: number;
  track?: CalcTrack;
  workspace_id?: string;
  first_input_ms?: number;
  step0_passed?: boolean;
}

export interface CalcLevelProgress {
  status: CalcLevelStatus;
  attempts_count: number;
  pass_count: number;
  best_elapsed_sec: number | null;
  streak: number;
}

export interface CalcGradeResponse {
  passed: boolean;
  level_no: number;
  seed: number;
  misconception_code: string | null;
  zero_spoiler_hint_zh: string;
  zero_spoiler_hint_en?: string;
  expected_latex: string;
  feedback_zh: string;
  feedback_en?: string;
  level_progress: CalcLevelProgress;
  mutates_learner_kc_state: false;
}

export interface CalcRadarDomainStat {
  domain_id: string;
  title_zh: string;
  title_en: string;
  attempts: number;
  accuracy_pct: number;
  avg_elapsed_sec: number | null;
  mastery_ratio: number;
}

export interface CalcRadarSlip {
  misconception_code: string;
  tag_zh: string;
  tag_en?: string;
  hit_count: number;
  recommended_levels: number[];
}

export interface CalcWeaknessRadarResponse {
  track: CalcTrack;
  total_attempts: number;
  overall_accuracy_pct: number;
  domains: CalcRadarDomainStat[];
  top_slips: CalcRadarSlip[];
  recommended_level_nos: number[];
}

export interface CalcDispatchRequest {
  path_id: string;
  levels?: string[];
  duration_minutes?: number;
  focus_slip_codes?: string[];
}

export interface CalcDispatchResponse {
  dispatched: true;
  path_id: string;
  director_session_id: string;
  injected_count: number;
  launch_href: string;
}

export class CalcDrillApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "CalcDrillApiError";
    this.status = status;
  }
}

async function parseCalcJson<T>(res: Response, fallback: string): Promise<T> {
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
    throw new CalcDrillApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

function normalizeWorkspaceId(workspaceId?: string | null): string | undefined {
  return workspaceId && workspaceId !== "*" ? workspaceId : undefined;
}

export async function fetchCalcCurriculum(
  track: CalcTrack = "M1",
  workspaceId?: string,
): Promise<CalcCurriculumResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const qs = new URLSearchParams({ track });
  const res = await apiFetch(
    scopedUrl(
      `/api/question-notebook/practice/calc-drill/curriculum?${qs.toString()}`,
      effWorkspace,
    ),
    { method: "GET", cache: "no-store" },
  );
  return parseCalcJson<CalcCurriculumResponse>(
    res,
    "Failed to fetch calculation curriculum",
  );
}

export async function createCalcSession(
  levelNo: number,
  payload: { track?: CalcTrack; seed?: number; count?: number } = {},
  workspaceId?: string,
): Promise<CalcSessionResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const res = await apiFetch(
    scopedUrl(
      `/api/question-notebook/practice/calc-drill/levels/${encodeURIComponent(String(levelNo))}/session`,
      effWorkspace,
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseCalcJson<CalcSessionResponse>(
    res,
    "Failed to create calculation session",
  );
}

export async function gradeCalcAttempt(
  levelNo: number,
  payload: CalcGradeRequest,
  workspaceId?: string,
): Promise<CalcGradeResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const reqWorkspace = normalizeWorkspaceId(payload.workspace_id);
  const res = await apiFetch(
    scopedUrl(
      `/api/question-notebook/practice/calc-drill/levels/${encodeURIComponent(String(levelNo))}/grade`,
      effWorkspace,
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...payload,
        workspace_id: reqWorkspace,
      }),
    },
  );
  return parseCalcJson<CalcGradeResponse>(
    res,
    "Failed to grade calculation attempt",
  );
}

export async function fetchCalcWeaknessRadar(
  track: CalcTrack = "M1",
  workspaceId?: string,
): Promise<CalcWeaknessRadarResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const qs = new URLSearchParams({ track });
  const res = await apiFetch(
    scopedUrl(
      `/api/question-notebook/practice/calc-drill/weakness-radar?${qs.toString()}`,
      effWorkspace,
    ),
    { method: "GET", cache: "no-store" },
  );
  return parseCalcJson<CalcWeaknessRadarResponse>(
    res,
    "Failed to fetch calculation weakness radar",
  );
}

export async function dispatchCalcWarmup(
  payload: CalcDispatchRequest,
  workspaceId?: string,
): Promise<CalcDispatchResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const res = await apiFetch(
    scopedUrl("/api/question-notebook/practice/calc-drill/dispatch", effWorkspace),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseCalcJson<CalcDispatchResponse>(
    res,
    "Failed to dispatch calculation warmup",
  );
}
