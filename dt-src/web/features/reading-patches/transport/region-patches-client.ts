import { ApiError } from "@/shared/api/errors";
import { apiRequest } from "@/shared/api/typed-client";

export const DEFAULT_REGION_REFINE_TIMEOUT_MS = 30_000;

export type RegionKind = "formula" | "table_multicolumn" | "mixed";

export type RegionPatchStatus =
  | "detected"
  | "pending_review"
  | "confirmed"
  | "reverted"
  | "dismissed"
  | "stale";

export type RegionPatchAction = "confirm" | "revert" | "dismiss";

export interface RegionPatchItem {
  patch_id: string;
  material_id: string;
  source_sha256: string;
  locator: number;
  region_kind: RegionKind;
  bbox: [number, number, number, number];
  anchor_block_hashes: string[];
  original_excerpt: string;
  repaired_markdown: string;
  anomaly_score_before: number;
  anomaly_score_after: number;
  ocr_bucket: string;
  ocr_bucket_prob: number;
  status: RegionPatchStatus;
  model_used: string;
  applied_revision: number;
  created_at: number;
  updated_at: number;
}

export interface PageRegionPatchesResponse {
  material_id: string;
  locator: number;
  revision: number;
  base_revision: number;
  patches: RegionPatchItem[];
}

export interface RefineRegionPatchRequest {
  patch_id?: string | null;
  bbox?: [number, number, number, number] | null;
  region_kind?: RegionKind;
  dpi?: number;
  force?: boolean;
  language?: string;
}

export interface RefineRegionPatchResponse {
  ok: boolean;
  cached: boolean;
  vision_required: boolean;
  reason?: string;
  detail?: string;
  message?: string;
  patch: RegionPatchItem | null;
}

export interface RegionPatchDecisionRequest {
  action: RegionPatchAction;
  expected_revision: number;
  edited_markdown?: string | null;
}

export interface RegionPatchDecisionResponse {
  ok: boolean;
  action: RegionPatchAction;
  revision: number;
  applied: boolean;
  fts_reindexed: boolean;
  glossary_entry_count: number;
  patch: RegionPatchItem | null;
}

export interface RefineRegionPatchOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

type UntypedApiRequest = (
  method: "get" | "post",
  route: string,
  options?: {
    path?: Record<string, string | number>;
    query?: Record<string, unknown>;
    body?: unknown;
    workspaceId?: string;
    timeoutMs?: number;
    signal?: AbortSignal;
  },
) => Promise<unknown>;

const requestRegionPatchesApi = apiRequest as unknown as UntypedApiRequest;

export async function listPageRegionPatches(
  materialId: string,
  locator: number,
  workspaceId?: string,
): Promise<PageRegionPatchesResponse> {
  return (await requestRegionPatchesApi(
    "get",
    "/api/reading/materials/{material_id}/pages/{locator}/region-patches",
    {
      path: { material_id: materialId, locator },
      workspaceId,
    },
  )) as PageRegionPatchesResponse;
}

export async function refinePageRegionPatch(
  materialId: string,
  locator: number,
  payload: RefineRegionPatchRequest,
  workspaceId?: string,
  options?: RefineRegionPatchOptions,
): Promise<RefineRegionPatchResponse> {
  if (options?.signal?.aborted) {
    throw new DOMException("Aborted by user", "AbortError");
  }

  const effectiveTimeoutMs = options?.timeoutMs ?? DEFAULT_REGION_REFINE_TIMEOUT_MS;
  const controller = new AbortController();
  const abortState: { kind: "none" | "cancelled" | "timeout" } = { kind: "none" };
  let timeoutId: ReturnType<typeof setTimeout> | null = null;

  const onCallerAbort = () => {
    if (abortState.kind === "none") {
      abortState.kind = "cancelled";
    }
    controller.abort(
      options?.signal?.reason ?? new DOMException("Aborted by user", "AbortError"),
    );
  };

  if (options?.signal) {
    options.signal.addEventListener("abort", onCallerAbort, { once: true });
  }

  if (effectiveTimeoutMs > 0) {
    timeoutId = setTimeout(() => {
      if (abortState.kind === "none") {
        abortState.kind = "timeout";
      }
      controller.abort(new DOMException("Request timed out", "TimeoutError"));
    }, effectiveTimeoutMs);
  }

  let abortListener: (() => void) | null = null;
  const abortPromise = new Promise<never>((_resolve, reject) => {
    const handleAbort = () => {
      if (abortState.kind === "timeout") {
        reject(
          new ApiError({
            code: "request_timeout",
            message: "Request timed out",
            retryable: true,
            scope: "network",
            status: 408,
          }),
        );
      } else {
        reject(new DOMException("Aborted by user", "AbortError"));
      }
    };
    abortListener = handleAbort;
    if (controller.signal.aborted) {
      handleAbort();
    } else {
      controller.signal.addEventListener("abort", handleAbort, { once: true });
    }
  });

  const reqPromise = requestRegionPatchesApi(
    "post",
    "/api/reading/materials/{material_id}/pages/{locator}/region-patches/refine",
    {
      path: { material_id: materialId, locator },
      body: payload,
      workspaceId,
      timeoutMs: effectiveTimeoutMs,
      signal: controller.signal,
    },
  ) as Promise<RefineRegionPatchResponse>;
  reqPromise.catch(() => undefined);

  try {
    return await Promise.race([reqPromise, abortPromise]);
  } catch (err) {
    if (abortState.kind === "cancelled") {
      throw new DOMException("Aborted by user", "AbortError");
    }
    if (abortState.kind === "timeout") {
      throw new ApiError(
        {
          code: "request_timeout",
          message: "Request timed out",
          retryable: true,
          scope: "network",
          status: 408,
        },
        { cause: err },
      );
    }
    throw err;
  } finally {
    if (timeoutId !== null) {
      clearTimeout(timeoutId);
    }
    if (abortListener !== null) {
      controller.signal.removeEventListener("abort", abortListener);
    }
    options?.signal?.removeEventListener("abort", onCallerAbort);
  }
}

export async function decidePageRegionPatch(
  materialId: string,
  locator: number,
  patchId: string,
  payload: RegionPatchDecisionRequest,
  workspaceId?: string,
): Promise<RegionPatchDecisionResponse> {
  return (await requestRegionPatchesApi(
    "post",
    "/api/reading/materials/{material_id}/pages/{locator}/region-patches/{patch_id}/decision",
    {
      path: { material_id: materialId, locator, patch_id: patchId },
      body: payload,
      workspaceId,
    },
  )) as RegionPatchDecisionResponse;
}
