/**
 * Shared types for Lucern's unified Live Progress Checklist (`execution` & `study`).
 *
 * Compatible with backend `StreamEventType.PROGRESS` (`metadata.trace_kind = "steps_snapshot"`)
 * across v1 (`active_step_id`) and v2 (`activeStepIds`, `paused`, `checkpointSaved`).
 */

export type ProgressStepStatus =
  | "pending"
  | "in_progress"
  | "done"
  | "skipped"
  | "paused"
  | "waiting_approval"
  | "failed";

export type ProgressPauseReasonCode =
  | "memory_pressure"
  | "memory_critical"
  | "power_suspended"
  | "connection_recovering"
  | "user_approval";

export type ProgressRecoveryActionKind =
  | "retry_step"
  | "resume_checkpoint"
  | "cancel_job"
  | "reconnect"
  | "approve"
  | "skip"
  | "export_diagnostics";

export interface ProgressRecoveryAction {
  kind: ProgressRecoveryActionKind;
  label: string;
  primary?: boolean;
  disabled?: boolean;
}

export interface ProgressStepItem {
  id: string;
  title: string;
  status: ProgressStepStatus;
  /** Short tabular-nums reading such as "1.4s" or "14/80 pages". Isolated from aria-live. */
  detail?: string;
  /** Honest human-readable reason for failed/paused/skipped states (no raw stack traces). */
  reason?: string;
  /** Raw technical error collapsed by default behind an explicit toggle. */
  technicalDetail?: string;
  /** True ONLY when the backend confirmed durable checkpoint persistence (DESIGN.md:313). */
  checkpointSaved?: boolean;
  approvalToken?: string;
  traceGroupId?: string;
  actions?: ProgressRecoveryAction[];
}

export interface ProgressChecklistSnapshot {
  version: 1 | 2;
  runId: string;
  mode: "execution" | "study";
  source: string;
  summaryTitle?: string;
  wallDurationMs?: number;
  activeStepIds: string[];
  pauseReasonCode?: ProgressPauseReasonCode;
  /** When true, UI must never render a fabricated percentage. */
  isIndeterminate?: boolean;
  /** Capped at 12 steps per snapshot; last-write-wins idempotent projection. */
  steps: ProgressStepItem[];
}

export type ChecklistVariant = "inline-quiet" | "card-compact" | "rail-study";

/** Normalize v1/v2 raw wire snapshots into a strict v2 `ProgressChecklistSnapshot`. */
export function normalizeChecklistSnapshot(
  raw: Record<string, unknown>,
): ProgressChecklistSnapshot | null {
  const rawSteps = Array.isArray(raw.steps) ? raw.steps : [];
  if (rawSteps.length === 0) return null;

  const validStatuses = new Set<ProgressStepStatus>([
    "pending",
    "in_progress",
    "done",
    "skipped",
    "paused",
    "waiting_approval",
    "failed",
  ]);

  const steps: ProgressStepItem[] = [];
  for (const entry of rawSteps.slice(0, 12)) {
    if (!entry || typeof entry !== "object") continue;
    const item = entry as Record<string, unknown>;
    const id = typeof item.id === "string" && item.id.trim() ? item.id.trim() : `step-${steps.length + 1}`;
    const title = typeof item.title === "string" && item.title.trim() ? item.title.trim() : "";
    if (!title) continue;
    const rawStatus = typeof item.status === "string" ? item.status : "pending";
    const status: ProgressStepStatus = validStatuses.has(rawStatus as ProgressStepStatus)
      ? (rawStatus as ProgressStepStatus)
      : "pending";
    steps.push({
      id,
      title,
      status,
      detail: typeof item.detail === "string" ? item.detail : undefined,
      reason: typeof item.reason === "string" ? item.reason : undefined,
      technicalDetail:
        typeof item.technicalDetail === "string"
          ? item.technicalDetail
          : typeof item.technical_detail === "string"
            ? item.technical_detail
            : undefined,
      checkpointSaved: Boolean(item.checkpointSaved ?? item.checkpoint_saved),
      approvalToken:
        typeof item.approvalToken === "string"
          ? item.approvalToken
          : typeof item.approval_token === "string"
            ? item.approval_token
            : undefined,
      traceGroupId:
        typeof item.traceGroupId === "string"
          ? item.traceGroupId
          : typeof item.trace_group_id === "string"
            ? item.trace_group_id
            : undefined,
    });
  }

  if (steps.length === 0) return null;

  const rawActiveIds = Array.isArray(raw.activeStepIds)
    ? raw.activeStepIds
    : Array.isArray(raw.active_step_ids)
      ? raw.active_step_ids
      : typeof raw.active_step_id === "string" && raw.active_step_id.trim()
        ? [raw.active_step_id.trim()]
        : steps.filter((s) => s.status === "in_progress").map((s) => s.id);

  const activeStepIds = rawActiveIds.filter((v): v is string => typeof v === "string" && v.trim().length > 0);

  return {
    version: raw.version === 2 ? 2 : 1,
    runId: String(raw.runId ?? raw.run_id ?? raw.turn_id ?? raw.task_id ?? ""),
    mode: raw.mode === "study" ? "study" : "execution",
    source: String(raw.source ?? "unknown"),
    summaryTitle:
      typeof raw.summaryTitle === "string"
        ? raw.summaryTitle
        : typeof raw.summary_title === "string"
          ? raw.summary_title
          : undefined,
    wallDurationMs:
      typeof raw.wallDurationMs === "number"
        ? raw.wallDurationMs
        : typeof raw.wall_duration_ms === "number"
          ? raw.wall_duration_ms
          : undefined,
    activeStepIds,
    pauseReasonCode: (raw.pauseReasonCode ?? raw.pause_reason_code) as ProgressPauseReasonCode | undefined,
    isIndeterminate: Boolean(raw.isIndeterminate ?? raw.is_indeterminate),
    steps,
  };
}
