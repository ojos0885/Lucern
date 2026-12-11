export type PathKind = "curriculum" | "project_sprint";
export type StopLineVerificationMode = "self_check_only" | "open_check" | "boss_or_open";
export type StopLineStatus = "in_progress" | "self_checked" | "verified" | "dismissed";

export interface StopLineCriterion {
  criterion_id: string;
  text: string;
  checked: boolean;
}

export interface SourceSliceRef {
  material_id: string;
  label: string;
  locator_from: number;
  locator_to: number;
}

export interface StopLineSpec {
  summary: string;
  criteria: StopLineCriterion[];
  anti_rabbit_hole_note: string;
  verification_prompt: string;
  verification_mode: StopLineVerificationMode;
  status: StopLineStatus;
  verified_at: number | null;
}

export interface ToggleStopLineCriterionRequest {
  criterion_id: string;
  checked: boolean;
}

export interface VerifyStopLineRequest {
  answer_text: string;
  language: "zh" | "en";
}

export interface VerifyStopLineResponse {
  module_id: string;
  passed: boolean;
  feedback: string;
  missing_criterion: string;
  stop_line: StopLineSpec;
  suggest_advance: boolean;
}
