import { apiFetch, apiUrl } from "@/shared/api/client";
import { isApiError } from "@/shared/api/errors";
import { apiRequest } from "@/shared/api/typed-client";

export type GuidancePolicyMode =
  | "direct_walkthrough"
  | "guided_flexible"
  | "strict_lock";

export interface GuidancePolicySettings {
  chat_default_mode: GuidancePolicyMode;
  practice_default_mode: GuidancePolicyMode;
  strict_lock_enabled: boolean;
  strict_lock_has_pin: boolean;
  pin_locked_until: number | null;
  updated_at: number;
}

export interface GuidancePolicyUpdatePayload {
  chat_default_mode?: GuidancePolicyMode;
  practice_default_mode?: GuidancePolicyMode;
  strict_lock_enabled?: boolean;
  current_pin?: string | null;
  new_pin?: string | null;
  clear_pin?: boolean;
}

export interface GuidancePolicyActiveGuardrails {
  spoiler_firewall_v2: boolean;
  anti_offloading_v2: boolean;
  worked_example_button_visible: boolean;
}

export interface GuidancePolicyUpdateResponse {
  policy: GuidancePolicySettings;
  updated_at: string;
  active_guardrails: GuidancePolicyActiveGuardrails;
}

export interface RevealWorkedExamplePayload {
  reason?: "stuck" | "compare_method" | "quick_review";
  language?: "zh" | "en";
}

export interface WorkedExampleStepView {
  step_index: number;
  title_zh: string;
  derivation_markdown: string;
  formula_latex?: string | null;
  pitfall_note_zh?: string | null;
}

export interface RevealWorkedExampleResponse {
  session_id: string;
  kp_id: string;
  problem_id: string;
  worked_example_steps: WorkedExampleStepView[];
  final_answer_markdown: string;
  worked_example_view_count: number;
  independent_pass: false;
  mutates_verified_mastered: false;
  mutates_fsrs: false;
  remix_available: boolean;
  recommended_remix_seed: number | null;
}

export interface LearnerIntakePayload {
  claimed_known_kc_ids: string[];
  study_pace_mode: "exam_sprint" | "systematic";
  target_exam_date?: string | null;
  weekly_minutes_budget?: number;
  skipped?: boolean;
}

export interface LearnerIntakeResponse {
  path_id: string;
  applied_override_count: number;
  mastery_source: "learner_self_report";
  mutates_verified_mastered: false;
  mutates_fsrs: false;
  recommended_first_kp_id: string;
  recommended_first_kp_title: string;
  recommended_entry_href: string;
  next_kst_placement_available: boolean;
}

export class GuidancePolicyApiError extends Error {
  status: number;
  errorCode: string;
  retryAfterSeconds: number;
  messageZh: string;
  requiresPin?: boolean;

  constructor(
    status: number,
    errorCode: string,
    retryAfterSeconds: number,
    messageZh: string,
    requiresPin?: boolean,
  ) {
    super(messageZh || errorCode || `Request failed (${status})`);
    this.name = "GuidancePolicyApiError";
    this.status = status;
    this.errorCode = errorCode;
    this.retryAfterSeconds = retryAfterSeconds;
    this.messageZh = messageZh;
    this.requiresPin = requiresPin;
  }
}

function parseDetailError(status: number, body: unknown): GuidancePolicyApiError {
  if (body && typeof body === "object") {
    const raw = body as Record<string, unknown>;
    const detail =
      raw.detail && typeof raw.detail === "object"
        ? (raw.detail as Record<string, unknown>)
        : raw;
    const errorCode =
      typeof detail.error_code === "string"
        ? detail.error_code
        : `HTTP_${status}`;
    const retryAfterSeconds =
      typeof detail.retry_after_seconds === "number"
        ? detail.retry_after_seconds
        : 0;
    const messageZh =
      typeof detail.message_zh === "string"
        ? detail.message_zh
        : typeof raw.detail === "string"
          ? raw.detail
          : typeof raw.message === "string"
            ? raw.message
            : errorCode;
    const requiresPin =
      typeof detail.requires_pin === "boolean" ? detail.requires_pin : undefined;
    return new GuidancePolicyApiError(
      status,
      errorCode,
      retryAfterSeconds,
      messageZh,
      requiresPin,
    );
  }
  return new GuidancePolicyApiError(status, `HTTP_${status}`, 0, "");
}

function toGuidanceError(error: unknown): GuidancePolicyApiError {
  if (error instanceof GuidancePolicyApiError) return error;
  if (isApiError(error)) {
    return new GuidancePolicyApiError(
      error.status ?? 500,
      error.code,
      0,
      error.message,
      error.code === "STRICT_LOCK_ACTIVE" ? true : undefined,
    );
  }
  const msg = error instanceof Error ? error.message : String(error);
  return new GuidancePolicyApiError(500, "UNKNOWN_ERROR", 0, msg);
}

export async function getGuidancePolicy(): Promise<GuidancePolicySettings> {
  try {
    return (await apiRequest(
      "get",
      "/api/settings/guidance-policy" as never,
      {} as never,
    )) as unknown as GuidancePolicySettings;
  } catch (error) {
    throw toGuidanceError(error);
  }
}

export async function updateGuidancePolicy(
  payload: GuidancePolicyUpdatePayload,
): Promise<GuidancePolicyUpdateResponse> {
  const response = await apiFetch(apiUrl("/api/settings/guidance-policy"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  let parsed: unknown = null;
  try {
    parsed = await response.json();
  } catch {
    parsed = null;
  }
  if (!response.ok) {
    throw parseDetailError(response.status, parsed);
  }
  return parsed as GuidancePolicyUpdateResponse;
}

export async function revealWorkedExample(
  sessionId: string,
  payload: RevealWorkedExamplePayload = {},
): Promise<RevealWorkedExampleResponse> {
  const response = await apiFetch(
    apiUrl(
      `/api/mastery-paths/step-scaffold/${encodeURIComponent(sessionId)}/reveal-worked-example`,
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  let parsed: unknown = null;
  try {
    parsed = await response.json();
  } catch {
    parsed = null;
  }
  if (!response.ok) {
    throw parseDetailError(response.status, parsed);
  }
  return parsed as RevealWorkedExampleResponse;
}

export async function submitLearnerIntake(
  pathId: string,
  payload: LearnerIntakePayload,
): Promise<LearnerIntakeResponse> {
  try {
    return (await apiRequest(
      "post",
      "/api/mastery-paths/topics/{path_id}/learner-intake" as never,
      {
        path: { path_id: pathId },
        body: payload,
      } as never,
    )) as unknown as LearnerIntakeResponse;
  } catch (error) {
    throw toGuidanceError(error);
  }
}
