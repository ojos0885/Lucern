import { apiRequest, type ResponseData } from "@/shared/api/typed-client";
/**
 * R83-B1 (Batch 4) typed API client:
 * 1. 3-Minute Active-Pause Audio Brief (mistakes, 3-tier TTS fallback).
 * 2. A4 Blank Self-Test Sheet export (HTML/Markdown, answer key on final page).
 * 3. Practice worksheet return grading & photo parsing.
 */

import { apiFetch, apiUrl } from "@/shared/api/client";

const PRACTICE_ROOT = "/api/question-notebook/practice";

async function requestJson<T>(path: string, init: RequestInit): Promise<T> {
  const res = await apiFetch(apiUrl(path), init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export interface AudioBriefSegment {
  id: string;
  kind: "intro" | "prompt" | "reveal" | "outro" | string;
  text: string;
  pause_seconds: number;
  entry_id?: number;
  citation?: string;
}

export type AudioBriefResponse = ResponseData<"post","/api/question-notebook/practice/audio-brief/generate">;

export function generateAudioBrief(payload: {
  mode: "daily_mistakes" | "paper";
  material_id?: string;
  language?: "zh" | "en";
  voice?: string;
  synthesize_audio?: boolean;
  entry_ids?: number[];
  exam_date?: string;
  cram_only?: boolean;
}): Promise<AudioBriefResponse> {
  return apiRequest("post", "/api/question-notebook/practice/audio-brief/generate", { body: payload });
}

export async function downloadBlankSelfTestSheet(payload: {
  scope?: "mistakes" | "due" | "all";
  format?: "html" | "markdown";
  entry_ids?: number[];
  material_id?: string;
  kc_tag?: string;
  title?: string;
  language?: "zh" | "en";
  include_qr?: boolean;
}): Promise<{ blob: Blob; filename: string }> {
  const res = await apiFetch(apiUrl(`${PRACTICE_ROOT}/export/blank-self-test`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  const ext = payload.format === "markdown" ? "md" : "html";
  const blob = await res.blob();
  return { blob, filename: `lucern_blank_self_test.${ext}` };
}

export interface WorksheetGradeReturnItemResult {
  entry_id: number;
  request_id: string;
  status: "graded" | "replayed" | "not_found" | string;
  correct: boolean;
  rating?: string;
  grading_tier?: string;
  reason?: string;
  idempotent_replay: boolean;
}

export type WorksheetGradeReturnResponse = ResponseData<"post","/api/question-notebook/practice/worksheet/grade-return">;

export function gradeWorksheetReturn(payload: {
  worksheet_id: string;
  items: Array<{ entry_id: number; transcribed_answer: string; request_id?: string }>;
  timezone?: string;
  language?: "zh" | "en";
}): Promise<WorksheetGradeReturnResponse> {
  return apiRequest("post", "/api/question-notebook/practice/worksheet/grade-return", { body: payload });
}

export interface WorksheetPhotoParseResponse {
  status: "parsed" | "no_answers_detected" | "vision_not_configured" | "vision_unavailable" | string;
  worksheet_id: string;
  items: Array<{ entry_id: number; transcribed_answer: string }>;
  lines_text: string;
  provider_model?: string;
  detail?: string;
}

export function parseWorksheetPhoto(file: File): Promise<WorksheetPhotoParseResponse> {
  const form = new FormData();
  form.append("file", file);
  return requestJson<WorksheetPhotoParseResponse>(`${PRACTICE_ROOT}/worksheet/parse-photo`, {
    method: "POST",
    body: form,
  });
}
