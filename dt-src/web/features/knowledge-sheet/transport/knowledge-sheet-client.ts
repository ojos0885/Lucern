import { apiFetch } from "@/shared/api/client";
import { apiRequest, type ResponseData } from "@/shared/api/typed-client";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import type {
  DeleteKnowledgeSheetResponse,
  DesktopSheetPdfExportOptions,
  DesktopSheetPdfExportResult,
  DetachedOverrideAction,
  ExpandBranchRequest,
  FigureCandidateAlternative,
  FigureCropRef,
  GetKnowledgeSheetResponse,
  KnowledgeSheetDeck,
  ListKnowledgeSheetsResponse,
  PatchOverridesRequest,
  PatchOverridesResponse,
  RollbackSnapshotRequest,
  RollbackSnapshotResponse,
  SaveSheetOutcomeRequest,
  SaveSheetOutcomeResponse,
  SheetPatchEnvelope,
  SseBranchDeltaEvent,
  SseBudgetPlanEvent,
  SseDoneEvent,
  SseErrorEvent,
  SseFigureCandidatesEvent,
  SseSkeletonEvent,
  SseVerificationReportEvent,
  StageSheetCardsRequest,
  StageSheetCardsResponse,
  StreamKnowledgeSheetRequest,
} from "../types";

export type GeneratedListKnowledgeSheetsResponse = ResponseData<
  "get",
  "/api/reading/materials/{material_id}/knowledge-sheets"
>;
export type GeneratedGetMaterialKnowledgeSheetResponse = ResponseData<
  "get",
  "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}"
>;
export type GeneratedGetKnowledgeSheetByIdResponse = ResponseData<
  "get",
  "/api/reading/knowledge-sheets/{deck_id}"
>;
export type GeneratedDeleteKnowledgeSheetResponse = ResponseData<
  "delete",
  "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}"
>;

export interface KnowledgeSheetRequestOptions {
  signal?: AbortSignal;
  workspaceId?: string;
  timeoutMs?: number;
}

function toKnowledgeSheetResponse(
  raw: GeneratedGetMaterialKnowledgeSheetResponse | GeneratedGetKnowledgeSheetByIdResponse,
): GetKnowledgeSheetResponse {
  return {
    ...raw,
    deck: raw.deck as unknown as KnowledgeSheetDeck,
  };
}

export function buildSheetSourceUrl(
  materialId: string,
  locator: number,
  bboxNorm?: [number, number, number, number] | null,
  workspaceId = activeWorkspaceId(),
): string {
  const params = new URLSearchParams({ material: materialId, unit: String(locator) });
  if (bboxNorm?.length === 4 && bboxNorm.every((v) => Number.isFinite(v) && v >= 0 && v <= 1)) {
    params.set("bbox", bboxNorm.map((v) => Math.round(v * 1000)).join(","));
    params.set("bboxSpace", "normalised");
  }
  return scopedUrl(`/learning/reading/materials?${params}`, workspaceId);
}
export function buildFigureCropUrl(
  materialId: string,
  fig: Pick<FigureCropRef, "track" | "assetId" | "materialId" | "locator" | "bboxNorm"> | FigureCandidateAlternative,
  workspaceId?: string,
  dpi = 240,
): string {
  const matId = ("materialId" in fig && fig.materialId ? fig.materialId : materialId).trim();
  if (!matId) return "";
  if ("track" in fig && fig.track === "inline_svg_schematic") return "";

  const wsId = workspaceId ?? activeWorkspaceId();
  const basePath = `/api/reading/materials/${encodeURIComponent(matId)}/knowledge-sheets/figure-crop`;
  const params = new URLSearchParams();

  if ("assetId" in fig && typeof fig.assetId === "string" && /^[0-9a-f]{64}$/i.test(fig.assetId)) {
    params.set("asset_id", fig.assetId.toLowerCase());
    return scopedUrl(`${basePath}?${params.toString()}`, wsId);
  }

  if (
    typeof fig.locator === "number" &&
    Number.isFinite(fig.locator) &&
    fig.locator >= 1 &&
    Array.isArray(fig.bboxNorm) &&
    fig.bboxNorm.length === 4
  ) {
    params.set("locator", String(Math.floor(fig.locator)));
    params.set(
      "bbox",
      fig.bboxNorm.map((v) => Math.max(0, Math.min(1, Number(v))).toFixed(4)).join(","),
    );
    params.set("dpi", String(dpi));
    return scopedUrl(`${basePath}?${params.toString()}`, wsId);
  }

  return "";
}

export function buildUnitPageRenderUrl(
  materialId: string,
  locator: number,
  workspaceId?: string,
  dpi = 150,
): string {
  if (!materialId || !Number.isFinite(locator) || locator < 1) return "";
  const wsId = workspaceId ?? activeWorkspaceId();
  const safeLoc = Math.floor(locator);
  return scopedUrl(
    `/api/reading/materials/${encodeURIComponent(materialId)}/units/${safeLoc}/render?format=png&dpi=${dpi}`,
    wsId,
  );
}

export async function listMaterialKnowledgeSheets(
  materialId: string,
  options?: KnowledgeSheetRequestOptions & { limit?: number },
): Promise<ListKnowledgeSheetsResponse> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const res = await apiRequest(
    "get",
    "/api/reading/materials/{material_id}/knowledge-sheets",
    {
      path: { material_id: materialId },
      query: options?.limit !== undefined ? { limit: options.limit } : undefined,
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs,
    },
  );
  return res as unknown as ListKnowledgeSheetsResponse;
}

export async function getMaterialKnowledgeSheet(
  materialId: string,
  deckId: string,
  options?: KnowledgeSheetRequestOptions & { examDate?: string | null },
): Promise<GetKnowledgeSheetResponse> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const res = await apiRequest(
    "get",
    "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}",
    {
      path: { material_id: materialId, deck_id: deckId },
      query: options?.examDate ? { exam_date: options.examDate } : undefined,
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs,
    },
  );
  return toKnowledgeSheetResponse(res);
}

export async function getKnowledgeSheetById(
  deckId: string,
  options?: KnowledgeSheetRequestOptions & { examDate?: string | null },
): Promise<GetKnowledgeSheetResponse> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const res = await apiRequest(
    "get",
    "/api/reading/knowledge-sheets/{deck_id}",
    {
      path: { deck_id: deckId },
      query: options?.examDate ? { exam_date: options.examDate } : undefined,
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs,
    },
  );
  return toKnowledgeSheetResponse(res);
}

export async function deleteMaterialKnowledgeSheet(
  materialId: string,
  deckId: string,
  options?: KnowledgeSheetRequestOptions,
): Promise<DeleteKnowledgeSheetResponse> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  return apiRequest(
    "delete",
    "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}",
    {
      path: { material_id: materialId, deck_id: deckId },
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs,
    },
  );
}

type PatchOverridesBody = Parameters<
  typeof apiRequest<"patch", "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/overrides">
>[2]["body"];
type ExpandBranchBody = Parameters<
  typeof apiRequest<"post", "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/expand-branch">
>[2]["body"];
type StageCardsBody = Parameters<
  typeof apiRequest<"post", "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/stage-cards">
>[2]["body"];
type SaveOutcomeBody = Parameters<
  typeof apiRequest<"post", "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/save-outcome">
>[2]["body"];

export async function patchKnowledgeSheetOverrides(
  materialId: string,
  deckId: string,
  payload: PatchOverridesRequest,
  options?: KnowledgeSheetRequestOptions,
): Promise<PatchOverridesResponse> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const res = await apiRequest(
    "patch",
    "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/overrides",
    {
      path: { material_id: materialId, deck_id: deckId },
      body: payload as unknown as PatchOverridesBody,
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs,
    },
  );
  return res as unknown as PatchOverridesResponse;
}

export async function resolveDetachedOverrides(
  materialId: string,
  deckId: string,
  action: DetachedOverrideAction,
  options?: KnowledgeSheetRequestOptions & { label?: string; expectedVersion?: number },
): Promise<PatchOverridesResponse> {
  return patchKnowledgeSheetOverrides(
    materialId,
    deckId,
    {
      detached_action: action,
      expected_version: options?.expectedVersion,
      label: options?.label ?? `detached_${action.action}`,
    },
    options,
  );
}

export async function rollbackKnowledgeSheetSnapshot(
  materialId: string,
  deckId: string,
  snapshot: RollbackSnapshotRequest,
  options?: KnowledgeSheetRequestOptions,
): Promise<RollbackSnapshotResponse> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const res = await apiRequest(
    "post",
    "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/snapshots/rollback",
    {
      path: { material_id: materialId, deck_id: deckId },
      body: snapshot,
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs,
    },
  );
  return res as unknown as RollbackSnapshotResponse;
}

export async function expandKnowledgeSheetBranch(
  materialId: string,
  deckId: string,
  payload: ExpandBranchRequest,
  options?: KnowledgeSheetRequestOptions,
): Promise<SheetPatchEnvelope> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const res = await apiRequest(
    "post",
    "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/expand-branch",
    {
      path: { material_id: materialId, deck_id: deckId },
      body: payload as unknown as ExpandBranchBody,
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs ?? 60_000,
    },
  );
  return res as unknown as SheetPatchEnvelope;
}

export async function stageKnowledgeSheetCards(
  materialId: string,
  deckId: string,
  payload: StageSheetCardsRequest,
  options?: KnowledgeSheetRequestOptions,
): Promise<StageSheetCardsResponse> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const res = await apiRequest(
    "post",
    "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/stage-cards",
    {
      path: { material_id: materialId, deck_id: deckId },
      body: payload as unknown as StageCardsBody,
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs,
    },
  );
  return res as unknown as StageSheetCardsResponse;
}

export async function saveKnowledgeSheetOutcome(
  materialId: string,
  deckId: string,
  payload: SaveSheetOutcomeRequest,
  options?: KnowledgeSheetRequestOptions,
): Promise<SaveSheetOutcomeResponse> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const res = await apiRequest(
    "post",
    "/api/reading/materials/{material_id}/knowledge-sheets/{deck_id}/save-outcome",
    {
      path: { material_id: materialId, deck_id: deckId },
      body: payload as unknown as SaveOutcomeBody,
      signal: options?.signal,
      workspaceId,
      timeoutMs: options?.timeoutMs,
    },
  );
  return res as unknown as SaveSheetOutcomeResponse;
}

export interface StreamKnowledgeSheetCallbacks {
  onSkeleton?: (payload: SseSkeletonEvent) => void;
  onBudgetPlan?: (payload: SseBudgetPlanEvent) => void;
  onBranchDelta?: (payload: SseBranchDeltaEvent) => void;
  onFigureCandidates?: (payload: SseFigureCandidatesEvent) => void;
  onVerificationReport?: (payload: SseVerificationReportEvent) => void;
  onDone?: (payload: SseDoneEvent) => void | Promise<void>;
  onError?: (payload: SseErrorEvent) => void;
}

async function dispatchSseFrame(
  rawFrame: string,
  callbacks: StreamKnowledgeSheetCallbacks,
): Promise<void> {
  const lines = rawFrame.split(/\r?\n/);
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }

  if (dataLines.length === 0) return;
  const rawJson = dataLines.join("\n");
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch {
    return;
  }

  switch (eventName) {
    case "skeleton":
      callbacks.onSkeleton?.(parsed as SseSkeletonEvent);
      break;
    case "budget_plan":
      callbacks.onBudgetPlan?.(parsed as SseBudgetPlanEvent);
      break;
    case "branch_delta":
      callbacks.onBranchDelta?.(parsed as SseBranchDeltaEvent);
      break;
    case "figure_candidates":
      callbacks.onFigureCandidates?.(parsed as SseFigureCandidatesEvent);
      break;
    case "verification_report":
      callbacks.onVerificationReport?.(parsed as SseVerificationReportEvent);
      break;
    case "done":
      await callbacks.onDone?.(parsed as SseDoneEvent);
      break;
    case "error":
      callbacks.onError?.(parsed as SseErrorEvent);
      break;
    default:
      break;
  }
}

export async function streamKnowledgeSheet(
  materialId: string,
  payload: StreamKnowledgeSheetRequest,
  callbacks: StreamKnowledgeSheetCallbacks,
  options?: KnowledgeSheetRequestOptions & { idempotencyKey?: string },
): Promise<void> {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  const url = scopedUrl(
    `/api/reading/materials/${encodeURIComponent(materialId)}/knowledge-sheets/stream`,
    workspaceId,
  );
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  };
  if (options?.idempotencyKey) {
    headers["X-Idempotency-Key"] = options.idempotencyKey;
  }

  const response = await apiFetch(url, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
    signal: options?.signal,
    timeoutMs: options?.timeoutMs ?? 60_000,
  });

  if (!response.ok) {
    let message = `Knowledge sheet stream failed (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: unknown; message?: unknown };
      if (typeof errBody?.detail === "string" && errBody.detail) {
        message = errBody.detail;
      } else if (typeof errBody?.message === "string" && errBody.message) {
        message = errBody.message;
      }
    } catch {
      // keep status message
    }
    throw new Error(message);
  }

  if (!response.body) {
    const text = await response.text();
    for (const frame of text.split(/\r?\n\r?\n/)) {
      if (frame.trim()) await dispatchSseFrame(frame, callbacks);
    }
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        if (frame.trim()) {
          await dispatchSseFrame(frame, callbacks);
        }
      }
    }
    const trailing = buffer + decoder.decode();
    if (trailing.trim()) {
      for (const frame of trailing.split(/\r?\n\r?\n/)) {
        if (frame.trim()) await dispatchSseFrame(frame, callbacks);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

interface DesktopSheetBridge {
  exportKnowledgeSheetPdf?: (
    options: DesktopSheetPdfExportOptions,
  ) => Promise<DesktopSheetPdfExportResult>;
}

export function hasDesktopSheetPdfExporter(): boolean {
  if (typeof window === "undefined") return false;
  const bridge = (window as unknown as { deeptutorDesktop?: DesktopSheetBridge })
    .deeptutorDesktop;
  return typeof bridge?.exportKnowledgeSheetPdf === "function";
}

export async function exportKnowledgeSheetPdfViaDesktop(
  options: DesktopSheetPdfExportOptions,
): Promise<DesktopSheetPdfExportResult | null> {
  if (typeof window === "undefined") return null;
  const bridge = (window as unknown as { deeptutorDesktop?: DesktopSheetBridge })
    .deeptutorDesktop;
  if (typeof bridge?.exportKnowledgeSheetPdf !== "function") {
    return null;
  }
  return bridge.exportKnowledgeSheetPdf(options);
}
