import { apiRequest, type ResponseData } from "@/shared/api/typed-client";
/**
 * R82-B1 typed API client: Unified Card Inbox + Leech Sweeper, 0-Token Exam Triage,
 * 3-Tier Image Occlusion.
 */

import { SPLIT_PREVIEW_TIMEOUT_MS } from "./practice-model-status";

// ── Types ─────────────────────────────────────────────────────────────────────

export interface OcclusionBox {
  id: string;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  label: string;
}

export interface ImageOcclusionData {
  image_data_url: string;
  boxes: OcclusionBox[];
  active_box_id?: string;
  mode: "hide_all_guess_one" | "hide_one_guess_one" | "hide_all_guess_all";
  bbox?: number[] | null;
  locator?: number;
  material_id?: string;
}

export type AutoMaskBoxesResponse = ResponseData<"post","/api/reading/materials/{material_id}/pages/{locator}/auto-mask-boxes">;

export interface CardInboxLeechItem {
  entry_id: number;
  question: string;
  correct_answer: string;
  explanation: string;
  material_id: string;
  material_title: string;
  knowledge_point_id: string;
  lapses: number;
  review_count: number;
  stability: number;
}

export type CardInboxOverviewResponse = ResponseData<"get","/api/question-notebook/practice/inbox">;

export type ExamTriageResponse = ResponseData<"post","/api/question-notebook/practice/exam-triage/analyze">;

export type ExamCramQueueResponse = ResponseData<"post","/api/question-notebook/practice/exam-triage/cram-queue">;

// ── API Calls ─────────────────────────────────────────────────────────────────

export function fetchCardInboxOverview(
  limit = 25,
  language: "zh" | "en" = "zh",
): Promise<CardInboxOverviewResponse> {
  return apiRequest("get", "/api/question-notebook/practice/inbox", { query: {"limit": limit, "language": language} });
}

export function stageCardToInbox(payload: {
  question: string;
  correct_answer: string;
  explanation?: string;
  source_excerpt?: string;
  source_kind?: "chat" | "reading" | "image_occlusion" | "video" | "leech_split";
  material_id?: string;
  material_title?: string;
  locator?: number;
}): Promise<Record<string, unknown>> {
  return apiRequest("post", "/api/question-notebook/practice/inbox/stage", { body: payload });
}

export function stageImageOcclusionCards(payload: {
  image_data_url: string;
  boxes: OcclusionBox[];
  mode: "hide_all_guess_one" | "hide_one_guess_one" | "hide_all_guess_all";
  title?: string;
  material_id?: string;
  material_title?: string;
  locator?: number;
  bbox?: number[] | null;
  language?: "zh" | "en";
}): Promise<{ created_count: number; total_cards: number }> {
  return apiRequest("post", "/api/question-notebook/practice/inbox/image-occlusion", { body: payload });
}

export function suspendLeechCard(entryId: number): Promise<{ entry_id: number; suspended: boolean }> {
  return apiRequest("post", "/api/question-notebook/practice/leeches/{entry_id}/suspend", { path: {"entry_id": entryId} });
}

export type LeechSplitPreview = ResponseData<"post","/api/question-notebook/practice/leeches/{entry_id}/split">;
export function splitLeechCard(entryId: number, language: string): Promise<LeechSplitPreview> {
  return apiRequest("post", "/api/question-notebook/practice/leeches/{entry_id}/split", { timeoutMs: SPLIT_PREVIEW_TIMEOUT_MS, path: {"entry_id": entryId}, query: {"language": language} });
}
export function commitLeechSplit(entryId: number, preview: string, suspend: boolean): Promise<unknown> {
  return apiRequest("post", "/api/question-notebook/practice/leeches/{entry_id}/split/commit", { path: {"entry_id": entryId}, body: {
    preview_token: preview, confirmed: true, suspend_original: suspend,
  } });
}

export function analyzeExamTriage(payload: {
  exam_date: string;
  daily_minutes?: number;
  target_retention?: number;
  material_id?: string;
  language?: "zh" | "en";
}): Promise<ExamTriageResponse> {
  return apiRequest("post", "/api/question-notebook/practice/exam-triage/analyze", { body: payload });
}

export function applyExamBleedingStop(payload: {
  exam_date: string;
  daily_minutes?: number;
}): Promise<{ applied: boolean; recommended_desired_retention: number }> {
  return apiRequest("post", "/api/question-notebook/practice/exam-triage/apply-stop-bleeding", { body: payload });
}

export function buildExamCramQueue(payload: {
  exam_date: string;
  limit?: number;
  threshold?: number;
  material_id?: string;
}): Promise<ExamCramQueueResponse> {
  return apiRequest("post", "/api/question-notebook/practice/exam-triage/cram-queue", { body: payload });
}

export function detectPdfAutoMaskBoxes(
  materialId: string,
  locator: number,
  payload: { norm_rect: [number, number, number, number]; use_vlm?: boolean; language?: "zh" | "en" },
): Promise<AutoMaskBoxesResponse> {
  return apiRequest("post", "/api/reading/materials/{material_id}/pages/{locator}/auto-mask-boxes", { path: {"material_id": materialId, "locator": locator}, body: payload });
}
