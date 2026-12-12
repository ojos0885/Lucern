import { apiFetch, apiUrl } from "@/lib/api";
import { apiRequest } from "@/shared/api/typed-client";
import { READING_MATERIALS, readingMaterialRoute } from "@/lib/learning-routes";
import { writeReaderTarget } from "@/lib/reader-target";
import { navigateTask, scopedUrl } from "@/lib/workspace-scope";
import {
  clampFallbackQuote,
  normalizeBboxTo01,
  normalizeWorkspaceId,
  type PdfPreciseAnchor,
} from "@/shared/reading/pdf-precise-anchor";

function normalizeWorkspaceArg(workspaceId?: string): string | undefined {
  if (workspaceId === undefined) return undefined;
  const trimmed = workspaceId.trim();
  return trimmed === "*" ? "" : trimmed;
}

export type KaoyanTrack = "M1" | "M2" | "M3";
export type ExamOverlayMode = "official_only" | "user_set_only" | "blended";
export type ExamConfidenceTier = "high" | "medium" | "low";
export type ExamQuadrant = "Q1_goldmine" | "Q2_guard" | "Q3_defer" | "Q4_ballast";
export type ExamHeatLevel = 0 | 1 | 2 | 3 | 4;
export type ExamScopeKind = "atlas_subject" | "custom_path";

export interface ExamEvidencePdfAnchor {
  anchor_version?: "1.0";
  material_id: string;
  content_workspace_id?: string | null;
  reading_workspace_id?: string | null;
  page_1based: number;
  bbox_norm?: number[] | null;
  bbox_grid_1000?: number[] | null;
  bbox_space?: "normalised";
  quote?: string | null;
  source_kind?: "exam_evidence";
  source_ref_id: string;
  highlight_tone?: "citation" | "primary";
}

export interface ExamPaperSetMemberInput {
  material_id: string;
  exam_year?: number | null;
  paper_label?: string;
}

export interface CreateExamPaperSetPayload {
  name: string;
  target_scope_kind: ExamScopeKind;
  target_scope_id: string;
  kaoyan_track?: KaoyanTrack | null;
  members: ExamPaperSetMemberInput[];
}

export interface ExamPaperSetSummary {
  set_id: string;
  name: string;
  target_scope_kind: ExamScopeKind;
  target_scope_id: string;
  kaoyan_track?: KaoyanTrack | null;
  member_count?: number;
  member_material_ids?: string[];
  parsed_evidence_count?: number;
  unmapped_inbox_count?: number;
  latest_job_id?: string | null;
  created_at: number;
  updated_at: number;
}

export interface ExamPaperSetListResponse {
  sets?: ExamPaperSetSummary[];
}

export interface StartExamParsePayload {
  material_ids?: string[] | null;
  allow_llm_disambig?: boolean;
  use_offline_ocr_if_available?: boolean;
  force_reparse?: boolean;
}

export type ExamParseJobStatus =
  | "queued"
  | "running"
  | "paused_memory"
  | "paused_user"
  | "completed"
  | "failed"
  | "cancelled";

export interface ExamParseJobSummary {
  job_id: string;
  set_id: string;
  status: ExamParseJobStatus | string;
  resource_guard_level?: string | null;
  total_pages?: number;
  processed_pages?: number;
  ocr_needed_pages?: number;
  extracted_questions?: number;
  resumed_from_checkpoint?: boolean;
  confidence_breakdown?: Partial<Record<ExamConfidenceTier, number>>;
  last_error?: string | null;
  can_resume?: boolean;
  started_at?: number | null;
  updated_at?: number | null;
}

export interface ExamOcrNeededPage {
  material_id: string;
  filename: string;
  page_1based: number;
  reason: string;
}

export interface ExamInboxCandidate {
  kc_id: string;
  name_zh: string;
  score: number;
}

export interface ExamInboxItem {
  evidence_id: string;
  source_doc_id: string;
  filename: string;
  exam_year: number;
  question_no: string;
  question_type: string;
  page_1based: number;
  continuation_pages?: number[];
  quote_snippet?: string;
  points: number;
  points_source: string;
  mapped_kc_id?: string | null;
  mapping_confidence: number;
  confidence_tier: ExamConfidenceTier;
  top_candidates?: ExamInboxCandidate[];
  pdf_anchor: ExamEvidencePdfAnchor;
}

export interface ExamInboxResponse {
  set_id: string;
  total_pending?: number;
  ocr_needed_pages?: ExamOcrNeededPage[];
  items?: ExamInboxItem[];
}

export interface PatchExamEvidencePayload {
  mapped_kc_id?: string | null;
  secondary_kc_ids?: string[];
  points?: number;
  exam_year?: number;
  is_archived?: boolean;
}

export interface PatchExamEvidenceResponse {
  evidence_id: string;
  mapped_kc_id?: string | null;
  secondary_kc_ids?: string[];
  points: number;
  points_source: string;
  mapping_confidence: number;
  confidence_tier: ExamConfidenceTier;
  mapping_source: string;
  verified_by_user?: boolean;
  updated_at: number;
}

export interface ExamOfficialEvidenceItem {
  pack_id: string;
  evidence_id: string;
  exam_year: number;
  question_no: string;
  question_type: string;
  points: number;
  mapping_confidence?: number;
}

export interface ExamUserEvidenceItem {
  evidence_id: string;
  source_doc_id: string;
  filename: string;
  exam_year: number;
  question_no: string;
  question_type: string;
  page_1based: number;
  points: number;
  points_source: string;
  mapping_confidence: number;
  confidence_tier: ExamConfidenceTier;
  verified_by_user?: boolean;
  ocr_review_required?: boolean;
  pdf_anchor: ExamEvidencePdfAnchor;
}

export interface ExamHeatmapGuardrails {
  paper_count?: number;
  distinct_years?: number[];
  year_count?: number;
  small_sample_warning?: boolean;
  small_sample_message?: string;
  ocr_review_required?: boolean;
  ocr_question_count?: number;
  ocr_needed_pages?: number;
  ocr_review_message?: string;
  study_mode?: "standard" | "kaoyan_competition";
  preserve_derivations?: boolean;
  derivation_guardrail_message?: string;
}

export interface ExamUnitHeatSummary {
  unit_name_zh?: string;
  exam_weight: number;
  heat_level: number;
  total_score_5yr?: number;
  q1_count?: number;
}

export interface ExamKcHeatSummary {
  kc_id: string;
  kc_name?: string;
  unit_id?: string;
  exam_weight: number;
  heat_level: number;
  honest_mastery: number;
  honest_mastery_source_tier: string;
  fsrs_retrievability: number;
  is_overconfident_cbm?: boolean;
  roi: number;
  quadrant: ExamQuadrant;
  official_evidence?: ExamOfficialEvidenceItem[];
  user_evidence?: ExamUserEvidenceItem[];
}

export interface ExamOverlayResponse {
  scope_kind: ExamScopeKind;
  scope_id: string;
  track: KaoyanTrack;
  mode: ExamOverlayMode;
  weights?: Record<string, number>;
  official_pack_meta?: {
    pack_id: string;
    year_window?: number[];
    paper_count?: number;
  } | null;
  user_set_meta?: {
    set_id: string;
    name: string;
    inferred_default_points_notice?: boolean;
    unmapped_inbox_count?: number;
  } | null;
  guardrails?: ExamHeatmapGuardrails | null;
  quadrant_summary: {
    Q1_goldmine?: number;
    Q2_guard?: number;
    Q3_defer?: number;
    Q4_ballast?: number;
    weighted_readiness?: number;
  };
  unit_heat?: Record<string, ExamUnitHeatSummary>;
  kc_heat?: Record<string, ExamKcHeatSummary>;
}

export interface M0MicroPatchItem {
  m0_pack_id: string;
  order: number;
  title_zh: string;
  est_minutes: number;
  anchor_atlas_kc_id?: string | null;
  in_u_calc_external_prereqs?: boolean;
  related_atlas_kc_ids?: string[];
  consumer_u_calc_kc_ids?: string[];
  detour_strategy: string;
  formula_sheet_latex?: string[];
  pitfall_zh: string;
  micro_drill_generator_id?: string | null;
  micro_drill_level_no?: number | null;
}

export interface M0MicroPatchPackResponse {
  schema_version?: string;
  subject_id: string;
  max_items?: number;
  total_est_minutes?: number;
  items?: M0MicroPatchItem[];
}

export function hasExamPage(
  anchor: ExamEvidencePdfAnchor | null | undefined,
): anchor is ExamEvidencePdfAnchor {
  return Boolean(
    anchor?.material_id?.trim() &&
    Number.isSafeInteger(anchor.page_1based) && anchor.page_1based > 0,
  );
}

// Use the source workspace, even when the user is reviewing several workspaces.
export async function examPaperPageCount(
  anchor: ExamEvidencePdfAnchor,
  signal?: AbortSignal,
): Promise<number> {
  if (!hasExamPage(anchor)) return 0;
  const materialId = anchor.material_id.trim();
  const path = "/api/reading/materials/" + encodeURIComponent(materialId);
  const res = await apiFetch(
    apiUrl(scopedUrl(path, normalizeWorkspaceId(anchor.content_workspace_id))),
    { cache: "no-store", signal },
  );
  if (!res.ok) return 0;
  const material = await res.json();
  return material?.material_id === materialId && material.has_raw_view === true &&
    Number.isSafeInteger(material.unit_count) && material.unit_count > 0
    ? material.unit_count
    : 0;
}

function roundedBbox1000(
  anchor: ExamEvidencePdfAnchor,
): [number, number, number, number] | null {
  for (const [coords, max] of [
    [anchor.bbox_grid_1000, 1000],
    [anchor.bbox_norm, 1],
  ] as const) {
    if (!Array.isArray(coords) || coords.length !== 4 ||
        !coords.every((v) => Number.isFinite(v) && v >= 0 && v <= max)) continue;
    const [x0, y0, x1, y1] = coords.map((v) => Math.round(v * 1000 / max));
    if (x1 > x0 && y1 > y0) return [x0, y0, x1, y1];
  }
  return null;
}

/**
 * Convert a backend `ExamEvidencePdfAnchor` into the site-wide canonical
 * `PdfPreciseAnchor` protocol without placing `content_workspace_id` into
 * `reading_collection_id`.
 */
export function examEvidenceAnchorToPdfPreciseAnchor(
  anchor: ExamEvidencePdfAnchor,
): PdfPreciseAnchor {
  const contentWs = normalizeWorkspaceId(anchor.content_workspace_id);
  const readingColId = (anchor.reading_workspace_id ?? "").trim();
  const page = anchor.page_1based;
  const bboxNorm = normalizeBboxTo01(roundedBbox1000(anchor));
  const quote = bboxNorm ? clampFallbackQuote(anchor.quote, 200) : "";
  return {
    schema_version: 1,
    anchor_id: anchor.source_ref_id,
    content_workspace_id: contentWs,
    reading_collection_id: readingColId,
    material_id: (anchor.material_id ?? "").trim(),
    sha256: "",
    page_1based: page,
    bbox_norm: bboxNorm,
    quote_hash: "",
    fallback_quote: quote,
    source_kind: bboxNorm ? "pdf_text_layer" : "locator_only",
  };
}

/**
 * Build the reader URL for an `ExamEvidencePdfAnchor`, converting `[0..1]`
 * `bbox_norm` to `0..1000` grid coordinates paired with `bboxSpace=normalised`
 * and clamping `quote` to `<= 200` chars.
 */
export function buildExamEvidenceReaderUrl(anchor: ExamEvidencePdfAnchor): string {
  if (!hasExamPage(anchor)) return "";
  const contentWs = normalizeWorkspaceId(anchor.content_workspace_id);
  const readingWs = (anchor.reading_workspace_id ?? "").trim();
  const materialId = (anchor.material_id ?? "").trim();
  const page = anchor.page_1based;
  const bbox1000 = roundedBbox1000(anchor);
  const quote = bbox1000 ? clampFallbackQuote(anchor.quote, 200) : "";

  const baseRoute = readingWs
    ? readingMaterialRoute(readingWs, materialId, contentWs)
    : scopedUrl(
        `${READING_MATERIALS}?material=${encodeURIComponent(materialId)}`,
        contentWs,
      );

  const origin =
    typeof window === "undefined"
      ? "http://workspace.local"
      : window.location.origin;
  const url = new URL(baseRoute, origin);
  url.searchParams.set("unit", String(page));
  url.searchParams.set("page", String(page));
  if (bbox1000) {
    url.searchParams.set("bbox", bbox1000.join(","));
    url.searchParams.set("bboxSpace", "normalised");
    url.searchParams.set("preferBbox", "1");
    url.searchParams.set("scrollAlign", "upper_third");
  }
  if (quote) {
    url.searchParams.set("quote", quote);
  }
  url.searchParams.set("anchor_src", anchor.source_kind ?? "exam_evidence");
  if (anchor.source_ref_id) {
    url.searchParams.set("anchor_id", anchor.source_ref_id);
  }
  return `${url.pathname}${url.search}${url.hash}`;
}

/**
 * Open an `ExamEvidencePdfAnchor` inside the PDF reader, parking a normalized
 * `ReaderTarget` (strictly keeping `contentWorkspaceId` separate from
 * `ReaderTarget.workspaceId`) and navigating via `navigateTask`.
 */
export function openExamEvidenceInReader(
  anchor: ExamEvidencePdfAnchor,
  push: (path: string) => void,
): string {
  if (!hasExamPage(anchor)) return "";
  const contentWs = normalizeWorkspaceId(anchor.content_workspace_id);
  const readingWs = (anchor.reading_workspace_id ?? "").trim();
  const materialId = (anchor.material_id ?? "").trim();
  const page = anchor.page_1based;
  const bbox1000 = roundedBbox1000(anchor) ?? undefined;
  const quote = bbox1000 ? clampFallbackQuote(anchor.quote, 200) : "";

  writeReaderTarget({
    ...(readingWs ? { workspaceId: readingWs } : {}),
    contentWorkspaceId: contentWs,
    materialId,
    page,
    ...(bbox1000 ? { bbox: bbox1000, bboxSpace: "normalised" as const } : {}),
    ...(quote ? { quote } : {}),
    ...(!bbox1000 ? { locatorOnly: true } : {}),
    scrollAlign: "upper_third",
    preferBbox: Boolean(bbox1000),
    ts: Date.now(),
  });

  const targetUrl = buildExamEvidenceReaderUrl(anchor);
  navigateTask(targetUrl, push);
  return targetUrl;
}

export function listExamPaperSets(
  params?: { scope_kind?: ExamScopeKind; scope_id?: string },
  workspaceId?: string,
): Promise<ExamPaperSetListResponse> {
  const query: { scope_kind?: string; scope_id?: string } = {};
  if (params?.scope_kind) query.scope_kind = params.scope_kind;
  if (params?.scope_id) query.scope_id = params.scope_id;
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest("get", "/api/mastery-paths/exam-heatmap/sets", {
    query,
    cache: "no-store",
    fallbackMessage: "Failed to load exam paper sets",
    ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
  });
}

export function createExamPaperSet(
  payload: CreateExamPaperSetPayload,
  workspaceId?: string,
): Promise<ExamPaperSetSummary> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest("post", "/api/mastery-paths/exam-heatmap/sets", {
    body: payload,
    fallbackMessage: "Failed to create exam paper set",
    ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
  });
}

export function startExamSetParse(
  setId: string,
  payload: StartExamParsePayload = {},
  workspaceId?: string,
): Promise<ExamParseJobSummary> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest("post", "/api/mastery-paths/exam-heatmap/sets/{set_id}/parse", {
    path: { set_id: setId },
    body: payload,
    fallbackMessage: "Failed to start exam parse job",
    ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
  });
}

export function getExamParseJob(
  jobId: string,
  workspaceId?: string,
): Promise<ExamParseJobSummary> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest("get", "/api/mastery-paths/exam-heatmap/jobs/{job_id}", {
    path: { job_id: jobId },
    cache: "no-store",
    fallbackMessage: "Failed to fetch parse job status",
    ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
  });
}

export function resumeExamParseJob(
  jobId: string,
  workspaceId?: string,
): Promise<ExamParseJobSummary> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest(
    "post",
    "/api/mastery-paths/exam-heatmap/jobs/{job_id}/resume",
    {
      path: { job_id: jobId },
      fallbackMessage: "Failed to resume parse job",
      ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
    },
  );
}

export function cancelExamParseJob(
  jobId: string,
  workspaceId?: string,
): Promise<ExamParseJobSummary> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest(
    "post",
    "/api/mastery-paths/exam-heatmap/jobs/{job_id}/cancel",
    {
      path: { job_id: jobId },
      fallbackMessage: "Failed to cancel parse job",
      ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
    },
  );
}

export function fetchExamSetInbox(
  setId: string,
  params?: { tier?: string; limit?: number; offset?: number },
  workspaceId?: string,
): Promise<ExamInboxResponse> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest("get", "/api/mastery-paths/exam-heatmap/sets/{set_id}/inbox", {
    path: { set_id: setId },
    query: {
      tier: params?.tier ?? "low,medium",
      limit: params?.limit ?? 50,
      offset: params?.offset ?? 0,
    },
    cache: "no-store",
    fallbackMessage: "Failed to load unmapped evidence inbox",
    ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
  });
}

export function patchExamEvidence(
  evidenceId: string,
  payload: PatchExamEvidencePayload,
  workspaceId?: string,
): Promise<PatchExamEvidenceResponse> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest(
    "patch",
    "/api/mastery-paths/exam-heatmap/evidence/{evidence_id}",
    {
      path: { evidence_id: evidenceId },
      body: payload,
      fallbackMessage: "Failed to update evidence mapping",
      ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
    },
  );
}

export function fetchExamHeatmapOverlay(
  params: {
    scope_kind: ExamScopeKind;
    scope_id: string;
    path_id?: string;
    track?: KaoyanTrack;
    set_id?: string | null;
    mode?: ExamOverlayMode;
    alpha_official?: number;
  },
  workspaceId?: string,
): Promise<ExamOverlayResponse> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest("get", "/api/mastery-paths/exam-heatmap/overlay", {
    query: {
      scope_kind: params.scope_kind,
      scope_id: params.scope_id,
      track: params.track ?? "M1",
      mode: params.mode ?? "blended",
      alpha_official: params.alpha_official ?? 0.65,
      ...(params.path_id ? { path_id: params.path_id } : {}),
      ...(params.set_id ? { set_id: params.set_id } : {}),
    },
    cache: "no-store",
    fallbackMessage: "Failed to load exam heatmap overlay",
    ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
  });
}

export function fetchM0MicroPack(
  subjectId = "u_calc",
  workspaceId?: string,
): Promise<M0MicroPatchPackResponse> {
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  return apiRequest("get", "/api/mastery-paths/exam-heatmap/m0-pack", {
    query: { subject_id: subjectId },
    cache: "no-store",
    fallbackMessage: "Failed to load M0 prerequisite micro-patch pack",
    ...(normalizedWorkspace !== undefined ? { workspaceId: normalizedWorkspace } : {}),
  });
}

export function exportExamSetCsvUrl(
  setId: string,
  workspaceId?: string,
): string {
  const basePath = `/api/mastery-paths/exam-heatmap/sets/${encodeURIComponent(setId)}/export.csv`;
  const normalizedWorkspace = normalizeWorkspaceArg(workspaceId);
  const scoped =
    normalizedWorkspace !== undefined
      ? scopedUrl(basePath, normalizedWorkspace)
      : basePath;
  return apiUrl(scoped);
}

export async function downloadExamSetCsv(
  setId: string,
  workspaceId?: string,
  filename?: string,
): Promise<void> {
  const response = await apiFetch(exportExamSetCsvUrl(setId, workspaceId), {
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Failed to export exam CSV (${response.status})`);
  }
  const blob = await response.blob();
  const rawName =
    filename?.trim() ||
    `exam-set-${setId.replace(/[^A-Za-z0-9._-]+/g, "_")}.csv`;
  const safeName = rawName.replace(/[\\/:*?"<>|]+/g, "_");
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = safeName.endsWith(".csv") ? safeName : `${safeName}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}
