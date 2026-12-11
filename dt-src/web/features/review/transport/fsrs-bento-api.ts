import { apiFetch } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export interface Forecast30dPoint {
  date: string;
  mature_count: number;
  consolidating_count: number;
  total_count: number;
}

export type MaturityTierKey =
  | "new"
  | "learning"
  | "young"
  | "mature"
  | "mastered"
  | string;

export interface MaturityBucketItem {
  tier: MaturityTierKey;
  count: number;
  share_pct: number;
}

export interface Retention12wPoint {
  week_start: string;
  samples: number;
  hits: number;
  retention_pct: number | null;
}

export interface HourlyAccuracy24hPoint {
  hour: number;
  samples: number;
  hits: number;
  accuracy_pct: number | null;
}

export interface Heatmap180dPoint {
  date: string;
  review_count: number;
  correct_count: number;
  intensity_level: number;
}

export interface WeeklyRhythm7dPoint {
  date: string;
  weekday_index: number;
  review_count: number;
  estimated_minutes: number;
}

export interface PracticeFsrsBentoResponse {
  timezone: string;
  updated_at: number;
  target_retention_pct: number;
  total_active_cards: number;
  forecast_30d: Forecast30dPoint[];
  maturity_buckets: MaturityBucketItem[];
  retention_12w: Retention12wPoint[];
  hourly_accuracy_24h: HourlyAccuracy24hPoint[];
  peak_hour: number | null;
  heatmap_180d: Heatmap180dPoint[];
  weekly_rhythm_7d: WeeklyRhythm7dPoint[];
  active_days_180d: number;
  current_streak_days: number;
}

export interface FetchPracticeFsrsBentoOptions {
  timezone?: string;
  allWorkspaces?: boolean;
  subjectId?: string;
  workspaceId?: string;
  signal?: AbortSignal;
}

function resolveTimezone(explicit?: string): string {
  if (explicit && explicit.trim()) return explicit.trim();
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

async function parseErrorMessage(response: Response): Promise<string> {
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
    /* keep HTTP status fallback */
  }
  return message;
}

export async function fetchPracticeFsrsBentoAnalytics(
  options: FetchPracticeFsrsBentoOptions = {},
): Promise<PracticeFsrsBentoResponse> {
  const tz = resolveTimezone(options.timezone);
  const allWorkspaces =
    options.allWorkspaces ?? (options.workspaceId === "*" || !options.workspaceId);
  const params = new URLSearchParams({
    timezone: tz,
    all_workspaces: allWorkspaces ? "true" : "false",
    subject_id: options.subjectId?.trim() ?? "",
  });
  const basePath = `/api/question-notebook/practice/analytics/fsrs-bento?${params.toString()}`;
  const effectiveWorkspace =
    options.workspaceId === "*" ? "" : options.workspaceId;
  const response = await apiFetch(scopedUrl(basePath, effectiveWorkspace), {
    method: "GET",
    signal: options.signal,
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return (await response.json()) as PracticeFsrsBentoResponse;
}
