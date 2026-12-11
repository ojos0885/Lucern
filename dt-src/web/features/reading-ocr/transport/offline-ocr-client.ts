import { requestJson } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export type OfflineOcrMode = "auto" | "formula" | "text" | "vlm";

export interface ReadingOcrCapabilities {
  local_formula_ocr_available: boolean;
  umi_ocr_available: boolean;
  umi_ocr_url: string;
  vlm_available: boolean;
  active_pack_id?: string | null;
  recommended_engine: string;
  probe_reason?: string;
}

export interface ReadingOcrExtractRequest {
  image_base64: string;
  mode?: OfflineOcrMode;
  language?: string;
  material_id?: string | null;
  page_1based?: number | null;
  bbox_norm?: [number, number, number, number] | null;
  save_to_wiki?: boolean;
  wiki_title?: string;
}

export interface ReadingOcrExtractResponse {
  ok: boolean;
  markdown: string;
  latex: string;
  engine: string;
  elapsed_ms: number;
  ingest_id?: string | null;
  mutates_verified_mastered?: boolean;
  mutates_fsrs?: boolean;
  reason?: string;
}

const CAPABILITIES_CACHE_TTL_MS = 30_000;
let cachedCapabilities: { ts: number; data: ReadingOcrCapabilities } | null = null;
let inFlightCapabilities: Promise<ReadingOcrCapabilities> | null = null;

export function clearReadingOcrCapabilitiesCache(): void {
  cachedCapabilities = null;
  inFlightCapabilities = null;
}

export async function getReadingOcrCapabilities(options?: {
  forceProbe?: boolean;
  workspaceId?: string;
}): Promise<ReadingOcrCapabilities> {
  const forceProbe = Boolean(options?.forceProbe);
  if (
    !forceProbe &&
    cachedCapabilities &&
    Date.now() - cachedCapabilities.ts < CAPABILITIES_CACHE_TTL_MS
  ) {
    return cachedCapabilities.data;
  }
  if (!forceProbe && inFlightCapabilities) {
    return inFlightCapabilities;
  }

  const query = forceProbe ? "?force_probe=true" : "";
  const url = scopedUrl(`/api/reading/ocr/capabilities${query}`, options?.workspaceId);
  const promise = requestJson<ReadingOcrCapabilities>(url, { method: "GET" })
    .then((data) => {
      cachedCapabilities = { ts: Date.now(), data };
      return data;
    })
    .finally(() => {
      if (inFlightCapabilities === promise) {
        inFlightCapabilities = null;
      }
    });

  if (!forceProbe) {
    inFlightCapabilities = promise;
  }
  return promise;
}

export function extractReadingOcr(
  payload: ReadingOcrExtractRequest,
  workspaceId?: string,
): Promise<ReadingOcrExtractResponse> {
  return requestJson<ReadingOcrExtractResponse>(
    scopedUrl("/api/reading/ocr/extract", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
    },
  );
}
