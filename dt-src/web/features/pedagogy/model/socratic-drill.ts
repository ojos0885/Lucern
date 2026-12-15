export type DrillTrack = "textbook" | "paper";
export type DrillStatus = "active" | "completed" | "abandoned";
export type DrillVerdict = "solid" | "partial" | "misconception" | "slip" | "unclear";
export type DrillRouteDest = "none" | "fsrs_staged" | "paper_note" | "fsrs_opt_in";

export interface SocraticDrillItemPublic {
  item_id: string;
  index: number;
  question: string;
  locator: number;
  followup_count: number;
  max_followups: number;
  active_followup_prompt: string;
  resolved: boolean;
  final_verdict: DrillVerdict | null;
  blindspot_summary: string;
  evidence_quote: string;
  routed_destination: DrillRouteDest;
  routed_ref_id: string;
}

export interface SocraticDrillPublicView {
  drill_id: string;
  material_id: string;
  material_revision: number;
  track: DrillTrack;
  page_from: number;
  page_to: number;
  status: DrillStatus;
  current_index: number;
  total_items: number;
  items: SocraticDrillItemPublic[];
}

export interface StartDrillRequest {
  page_from: number;
  page_to: number;
  language: "zh" | "en";
  session_id?: string;
}

export interface DrillAnswerRequest {
  item_id: string;
  answer_text: string;
  input_mode: "text" | "voice" | "math";
}

export interface DrillAnswerResponse {
  item_id: string;
  verdict: DrillVerdict;
  what_is_solid: string;
  misalignment: string;
  missing_link: string;
  needs_followup: boolean;
  followup_prompt: string;
  unlocked_next: boolean;
  routed_destination: DrillRouteDest;
  routed_ref_id: string;
  session: SocraticDrillPublicView;
}

export interface DrillOptInMemoryRequest {
  item_ids: string[];
  practice_today_variant?: boolean;
}

export interface DrillSameDayVariant {
  variant_id?: string;
  entry_id?: number;
  question: string;
  hint?: string;
  answer?: string;
  solution?: string;
  explanation?: string;
  verified_by?: string;
  due_immediately?: boolean;
}

export interface DrillOptInMemoryResponse {
  committed_count: number;
  entry_ids: number[];
  immediate_practice_ready?: boolean;
  same_day_variant?: DrillSameDayVariant | null;
}

export const OPEN_SOCRATIC_DRILL_EVENT = "lucern:open-socratic-drill";

export interface OpenSocraticDrillDetail {
  pageFrom?: number;
  pageTo?: number;
}
