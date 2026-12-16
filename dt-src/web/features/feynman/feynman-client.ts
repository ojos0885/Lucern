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

export function evaluateFeynmanRubric(
  payload: FeynmanRubricRequest,
  workspaceId?: string,
  signal?: AbortSignal,
): Promise<FeynmanRubricResponse> {
  return requestJson<FeynmanRubricResponse>(
    scopedUrl("/api/feynman/evaluate", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
      signal,
    },
  );
}
