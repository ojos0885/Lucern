import { requestJson } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export interface VisionOcrPageRequest {
  bbox?: [number, number, number, number] | null;
  force?: boolean;
  apply_to_store?: boolean;
  language?: string;
}

export interface VisionOcrPageResponse {
  ok: boolean;
  cached: boolean;
  vision_required: boolean;
  locator: number;
  bbox_key: string;
  markdown: string;
  model_used: string;
  page_hash: string;
  applied: boolean;
  revision: number;
  message?: string;
}

export interface VisionOcrBatchRequest {
  locators?: number[] | null;
  force?: boolean;
  language?: string;
}

export interface VisionOcrBatchResponse {
  ok: boolean;
  total: number;
  succeeded: number;
  cache_hits: number;
  vision_required: boolean;
  revision: number;
  pages: VisionOcrPageResponse[];
}

export const MAX_BATCH_VISION_OCR_PAGES = 30;

const materialRoot = (materialId: string) =>
  `/api/reading/materials/${encodeURIComponent(materialId)}`;

export function runPageVisionOcr(
  materialId: string,
  locator: number,
  body: VisionOcrPageRequest = {},
  workspaceId?: string,
): Promise<VisionOcrPageResponse> {
  return requestJson<VisionOcrPageResponse>(
    scopedUrl(`${materialRoot(materialId)}/pages/${locator}/vision-ocr`, workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export interface FormulaHealPageRequest {
  bbox?: [number, number, number, number] | null;
  force?: boolean;
  apply_to_store?: boolean;
  language?: string;
  dpi?: number;
}

export interface FormulaHealPageResponse {
  ok: boolean;
  healed: boolean;
  skipped: boolean;
  reason?: string;
  cached?: boolean;
  applied?: boolean;
  tier?: string;
  vision_required?: boolean;
  locator: number;
  revision: number;
  model_used?: string;
  markdown: string;
}

export interface LocalOcrBatchRequest {
  locators?: number[] | null;
  force?: boolean;
  dpi?: number;
  max_pages_per_run?: number;
}

export interface LocalOcrBatchResponse {
  ok: boolean;
  local_ocr_available: boolean;
  message?: string;
  total: number;
  succeeded: number;
  cache_hits: number;
  revision: number;
}

export interface LocalOcrJobStatus {
  job_id?: string;
  material_id: string;
  status: "idle" | "running" | "completed" | "cancelled" | "failed" | "unavailable";
  local_ocr_available?: boolean;
  vision_model_available?: boolean;
  vision_model_source?: "primary_llm" | "dedicated_vlm" | "catalog_vlm" | "none";
  vision_model_name?: string;
  total: number;
  processed: number;
  succeeded: number;
  cache_hits?: number;
  revision?: number;
  message?: string;
  started_at?: number;
  updated_at?: number;
}

export function runBatchVisionOcr(
  materialId: string,
  body: VisionOcrBatchRequest = {},
  workspaceId?: string,
): Promise<VisionOcrBatchResponse> {
  return requestJson<VisionOcrBatchResponse>(
    scopedUrl(`${materialRoot(materialId)}/vision-ocr-batch`, workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function runPageFormulaHeal(
  materialId: string,
  locator: number,
  body: FormulaHealPageRequest = {},
  workspaceId?: string,
): Promise<FormulaHealPageResponse> {
  return requestJson<FormulaHealPageResponse>(
    scopedUrl(`${materialRoot(materialId)}/pages/${locator}/heal-formulas`, workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function runLocalOcrBatch(
  materialId: string,
  body: LocalOcrBatchRequest = {},
  workspaceId?: string,
): Promise<LocalOcrBatchResponse> {
  return requestJson<LocalOcrBatchResponse>(
    scopedUrl(`${materialRoot(materialId)}/local-ocr-batch`, workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function startLocalOcrJob(
  materialId: string,
  body: LocalOcrBatchRequest = {},
  language = "zh",
  workspaceId?: string,
): Promise<LocalOcrJobStatus> {
  return requestJson<LocalOcrJobStatus>(
    scopedUrl(
      `${materialRoot(materialId)}/local-ocr-jobs?language=${encodeURIComponent(language)}`,
      workspaceId,
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function getLocalOcrJob(
  materialId: string,
  workspaceId?: string,
): Promise<LocalOcrJobStatus> {
  return requestJson<LocalOcrJobStatus>(
    scopedUrl(`${materialRoot(materialId)}/local-ocr-jobs`, workspaceId),
    { method: "GET" },
  );
}

export function cancelLocalOcrJob(
  materialId: string,
  workspaceId?: string,
): Promise<LocalOcrJobStatus> {
  return requestJson<LocalOcrJobStatus>(
    scopedUrl(`${materialRoot(materialId)}/local-ocr-jobs`, workspaceId),
    { method: "DELETE" },
  );
}
