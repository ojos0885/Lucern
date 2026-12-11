import { apiFetch, apiUrl } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export interface VacationModePayload {
  days?: number | null;
  start_date?: string | null;
  end_date?: string | null;
  daily_cap?: number;
  note?: string;
  timezone?: string;
}

export interface VacationModeResponse {
  vacation_active: boolean;
  vacation_start_date: string | null;
  vacation_until: string | null;
  vacation_days: number | null;
  vacation_daily_cap: number;
  vacation_note: string;
  needs_post_vacation_ramp: boolean;
  timezone: string;
}

export interface VacationResumePayload {
  spread_days?: number;
  keep_today?: number;
  timezone?: string;
}

export interface VacationResumeResponse {
  ok: boolean;
  vacation_active: false;
  needs_post_vacation_ramp: false;
  rescheduled_count: number;
  kept_today: number;
  spread_days: number;
  per_day_counts: Record<string, number>;
}

function resolveTimezone(explicit?: string): string {
  if (explicit) return explicit;
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

async function parseJsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `Request failed: ${response.status}`;
    try {
      const body = (await response.json()) as {
        detail?: string | { message?: string };
        message?: string;
      };
      if (typeof body.message === "string" && body.message.trim()) {
        message = body.message;
      } else if (typeof body.detail === "string" && body.detail.trim()) {
        message = body.detail;
      } else if (
        body.detail &&
        typeof body.detail === "object" &&
        typeof body.detail.message === "string" &&
        body.detail.message.trim()
      ) {
        message = body.detail.message;
      }
    } catch {
      /* keep status fallback */
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export async function setPracticeVacationMode(
  payload: VacationModePayload,
  workspaceId?: string,
): Promise<VacationModeResponse> {
  const tz = resolveTimezone(payload.timezone);
  const response = await apiFetch(
    apiUrl(
      scopedUrl(
        "/api/question-notebook/practice/study-target/vacation",
        workspaceId === "*" ? "" : workspaceId,
      ),
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...payload,
        timezone: tz,
      }),
    },
  );
  return parseJsonOrThrow<VacationModeResponse>(response);
}

export async function resumeFromPracticeVacation(
  payload: VacationResumePayload = {},
  workspaceId?: string,
): Promise<VacationResumeResponse> {
  const tz = resolveTimezone(payload.timezone);
  const response = await apiFetch(
    apiUrl(
      scopedUrl(
        "/api/question-notebook/practice/study-target/vacation/resume",
        workspaceId === "*" ? "" : workspaceId,
      ),
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        spread_days: payload.spread_days ?? 3,
        keep_today: payload.keep_today ?? 15,
        timezone: tz,
      }),
    },
  );
  return parseJsonOrThrow<VacationResumeResponse>(response);
}
