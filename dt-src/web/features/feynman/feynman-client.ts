import { requestJson } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export type ScoringMode = "llm_rubric" | "offline_heuristic";
export type FeynmanTier = "retry" | "patch" | "promoted";
export type FeynmanEntrySource =
  | "mastery_kc"
  | "drill_tree"
  | "reading_checkpoint"
  | "mistake_review"
  | "feynman_defuse"
  | "manual";
export type PromotionTarget =
  | "mastery_path"
  | "practice_entry"
  | "cognitive_kc"
  | "none";

export interface FeynmanRubricRequest {
  concept_title: string;
  explanation: string;
  concept_summary?: string;
  key_points?: string[];
  source_context?: string;
  previous_explanation?: string;
  previous_missing_points?: string[];
  attempt_number?: number;
  familiar_domain?: string;
  locale?: "zh" | "en" | "auto";
  entry_source?: FeynmanEntrySource;
  path_id?: string | null;
  kc_id?: string | null;
  entry_id?: number | null;
  material_id?: string | null;
  workspace_id?: string | null;
  session_id?: string | null;
}

export interface FeynmanAnalogyFeedback {
  detected: boolean;
  domain_label: string;
  is_valid: boolean;
  summary: string;
  distortion_warning: string;
}

export interface FeynmanPromotionResult {
  promoted: boolean;
  eligible: boolean;
  target: PromotionTarget;
  scheduler_engine: string;
  reason: string;
  next_due_at: number | null;
  stability_days: number | null;
  mastery_level: number | null;
}

export interface FeynmanRubricResponse {
  score: number;
  tier: FeynmanTier;
  covered_points: string[];
  missing_or_wrong_points: string[];
  analogy_feedback: FeynmanAnalogyFeedback;
  followup_prompt: string;
  scoring_mode: ScoringMode;
  promoted: boolean;
  promotion: FeynmanPromotionResult;
  locale: "zh" | "en";
  attempt_number: number;
  latency_ms: number;
  degraded_reason: string;
}

const EVALUATE_TIMEOUT_MS = 30_000;

/**
 * Strip non-content workspace scopes (such as Reading Desk IDs `rw_*` or wildcard `*`)
 * before attaching `dt_workspace` or persisting cognitive KC mastery scope.
 */
export function normalizeContentWorkspaceId(
  workspaceId?: string | null,
): string | undefined {
  const trimmed = (workspaceId ?? "").trim();
  if (!trimmed || trimmed === "*" || trimmed.startsWith("rw_")) {
    return undefined;
  }
  return trimmed;
}

export async function evaluateFeynmanRubric(
  payload: FeynmanRubricRequest,
  workspaceId?: string,
  signal?: AbortSignal,
  timeoutMs = EVALUATE_TIMEOUT_MS,
): Promise<FeynmanRubricResponse> {
  // Compose an explicit timeout controller because `apiFetch` disables its built-in
  // timer whenever a caller-supplied AbortSignal is present.
  const controller = new AbortController();
  let timedOut = false;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const forwardAbort = () => {
    controller.abort(
      signal?.reason ?? new DOMException("Request aborted", "AbortError"),
    );
  };

  if (signal) {
    if (signal.aborted) {
      forwardAbort();
    } else {
      signal.addEventListener("abort", forwardAbort, { once: true });
    }
  }

  if (timeoutMs > 0) {
    timer = setTimeout(() => {
      timedOut = true;
      controller.abort(new DOMException("Request timed out", "TimeoutError"));
    }, timeoutMs);
  }

  const scopeWs = normalizeContentWorkspaceId(workspaceId);
  try {
    return await requestJson<FeynmanRubricResponse>(
      scopedUrl("/api/feynman/evaluate", scopeWs),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        timeoutMs: 0,
        signal: controller.signal,
      },
    );
  } catch (err) {
    if (timedOut && !(err instanceof DOMException && err.name === "TimeoutError")) {
      throw new DOMException("Request timed out", "TimeoutError");
    }
    throw err;
  } finally {
    if (timer !== null) clearTimeout(timer);
    if (signal) signal.removeEventListener("abort", forwardAbort);
  }
}
