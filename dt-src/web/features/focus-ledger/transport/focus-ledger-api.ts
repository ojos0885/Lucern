import { apiFetch } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export type FocusSurfaceKind =
  | "whiteboard"
  | "step_scaffold"
  | "reading"
  | "review_card"
  | "calc_drill";

export type FocusActiveSource = "interaction" | "whiteboard_audio";

export type FocusFlushReason =
  | "blur"
  | "unload"
  | "route_change"
  | "idle"
  | "suspend";

export interface FocusHeartbeatRequest {
  client_event_id: string;
  surface_kind: FocusSurfaceKind;
  subject_id?: string | null;
  path_id?: string | null;
  kc_id?: string | null;
  workspace_id?: string | null;
  delta_sec: number;
  active_source?: FocusActiveSource;
  observed_at?: number;
  timezone?: string;
}

export interface FocusHeartbeatResponse {
  segment_id: string;
  accepted_sec: number;
  total_segment_sec: number;
  truncated_reason: string | null;
}

export interface FocusFlushRequest {
  segment_id?: string | null;
  reason?: FocusFlushReason;
  observed_at?: number;
}

export interface FocusFlushResponse {
  closed_count: number;
  total_closed_sec: number;
}

export interface FocusSubjectShare {
  subject_id: string;
  label_zh: string;
  minutes: number;
  share_pct: number;
}

export interface FocusDailyPoint {
  date: string;
  weekday_index: number;
  minutes: number;
}

export interface FocusSurfaceBreakdown {
  surface_kind: string;
  minutes: number;
}

export interface FocusWeeklySummaryResponse {
  week_start: string;
  week_end: string;
  timezone: string;
  total_minutes: number;
  prev_week_minutes: number;
  delta_pct: number | null;
  active_days: number;
  subjects: FocusSubjectShare[];
  daily_7d: FocusDailyPoint[];
  surfaces: FocusSurfaceBreakdown[];
}

export interface FocusWrappedSnapshotResponse {
  schema_version: 1;
  days: number;
  timezone: string;
  total_focus_minutes: number;
  active_days: number;
  top_subjects: FocusSubjectShare[];
  calc_drill_levels_passed: number;
  calc_drill_attempts: number;
  roi_goldmine_resolved: number;
  truncated_suspend_count: number;
  generated_at: number;
}

async function parseFocusJson<T>(res: Response, fallback: string): Promise<T> {
  if (!res.ok) {
    throw new Error(`${fallback} (${res.status})`);
  }
  return (await res.json()) as T;
}

function normalizeWorkspaceId(workspaceId?: string | null): string | undefined {
  return workspaceId && workspaceId !== "*" ? workspaceId : undefined;
}

export async function sendFocusHeartbeat(
  payload: FocusHeartbeatRequest,
  workspaceId?: string,
): Promise<FocusHeartbeatResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const reqWorkspace = normalizeWorkspaceId(payload.workspace_id);
  const res = await apiFetch(scopedUrl("/api/focus-ledger/heartbeat", effWorkspace), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...payload,
      workspace_id: reqWorkspace,
    }),
  });
  return parseFocusJson<FocusHeartbeatResponse>(
    res,
    "Failed to record focus heartbeat",
  );
}

export async function flushFocusSegments(
  payload: FocusFlushRequest = {},
  workspaceId?: string,
  options?: { keepalive?: boolean },
): Promise<FocusFlushResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const keepalive = options?.keepalive;
  const res = await apiFetch(scopedUrl("/api/focus-ledger/flush", effWorkspace), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    ...(keepalive ? { keepalive: true, skipAuthRedirect: true } : {}),
  });
  return parseFocusJson<FocusFlushResponse>(res, "Failed to flush focus segments");
}

export async function fetchWeeklyFocusSummary(
  params: { weekStart?: string; timezone?: string } = {},
  workspaceId?: string,
): Promise<FocusWeeklySummaryResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const qs = new URLSearchParams();
  if (params.weekStart) qs.set("week_start", params.weekStart);
  if (params.timezone) qs.set("timezone", params.timezone);
  const queryText = qs.toString();
  const path = `/api/focus-ledger/weekly-summary${queryText ? `?${queryText}` : ""}`;
  const res = await apiFetch(scopedUrl(path, effWorkspace), {
    method: "GET",
    cache: "no-store",
  });
  return parseFocusJson<FocusWeeklySummaryResponse>(
    res,
    "Failed to fetch weekly focus summary",
  );
}

export async function fetchWrappedFocusSnapshot(
  params: { days?: number; timezone?: string } = {},
  workspaceId?: string,
): Promise<FocusWrappedSnapshotResponse> {
  const effWorkspace = normalizeWorkspaceId(workspaceId);
  const qs = new URLSearchParams();
  if (typeof params.days === "number") qs.set("days", String(params.days));
  if (params.timezone) qs.set("timezone", params.timezone);
  const queryText = qs.toString();
  const path = `/api/focus-ledger/wrapped-snapshot${queryText ? `?${queryText}` : ""}`;
  const res = await apiFetch(scopedUrl(path, effWorkspace), {
    method: "GET",
    cache: "no-store",
  });
  return parseFocusJson<FocusWrappedSnapshotResponse>(
    res,
    "Failed to fetch wrapped focus snapshot",
  );
}
