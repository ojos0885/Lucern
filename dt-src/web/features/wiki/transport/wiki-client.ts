import { apiRequest } from "@/shared/api/typed-client";
import type { PdfPreciseAnchor } from "@/shared/reading/pdf-precise-anchor";
import type {
  PdfPreciseAnchorResolveResponse,
  WikiCompileRequest,
  WikiCompileResponse,
  WikiIngestRequest,
  WikiIngestResponse,
  WikiLegacyImportRequest,
  WikiLegacyImportResponse,
  WikiLintFindingStatus,
  WikiLintListResponse,
  WikiLintRunResponse,
  WikiLintUpdateResponse,
  WikiObsidianStatusResponse,
  WikiObsidianSyncRequest,
  WikiObsidianSyncResponse,
  WikiPageDetailResponse,
  WikiRevisionDecisionRequest,
  WikiRevisionDecisionResponse,
  WikiTreeResponse,
  WikiUserSectionUpdateRequest,
  WikiUserSectionUpdateResponse,
} from "../model/types";

type UntypedWikiRequest = <T = unknown>(
  method: "get" | "post" | "put" | "patch" | "delete",
  route: string,
  options?: {
    path?: Record<string, string | number>;
    query?: Record<string, string | number | boolean | undefined>;
    body?: unknown;
    signal?: AbortSignal;
    workspaceId?: string;
    skipAuthRedirect?: boolean;
    timeoutMs?: number;
  },
) => Promise<T>;

const requestWikiApi = apiRequest as unknown as UntypedWikiRequest;

export interface WikiRequestOptions {
  signal?: AbortSignal;
  workspaceId?: string;
}

export async function fetchWikiTree(
  options?: WikiRequestOptions & { subjectId?: string; kc?: string },
): Promise<WikiTreeResponse> {
  const query: Record<string, string | number | boolean | undefined> = {};
  if (options?.subjectId) query.subject_id = options.subjectId;
  if (options?.kc) query.kc = options.kc;
  return requestWikiApi<WikiTreeResponse>("get", "/api/wiki/tree", {
    query: Object.keys(query).length > 0 ? query : undefined,
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function fetchWikiPage(
  pageKey: string,
  options?: WikiRequestOptions,
): Promise<WikiPageDetailResponse> {
  return requestWikiApi<WikiPageDetailResponse>(
    "get",
    "/api/wiki/pages/{page_key}",
    {
      path: { page_key: pageKey },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function compileWikiPage(
  pageKey: string,
  payload: WikiCompileRequest,
  options?: WikiRequestOptions,
): Promise<WikiCompileResponse> {
  return requestWikiApi<WikiCompileResponse>(
    "post",
    "/api/wiki/pages/{page_key}/compile",
    {
      path: { page_key: pageKey },
      body: payload,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function updateWikiUserSection(
  pageKey: string,
  payload: WikiUserSectionUpdateRequest,
  options?: WikiRequestOptions,
): Promise<WikiUserSectionUpdateResponse> {
  return requestWikiApi<WikiUserSectionUpdateResponse>(
    "put",
    "/api/wiki/pages/{page_key}/user-section",
    {
      path: { page_key: pageKey },
      body: payload,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function decideWikiRevision(
  revisionId: string,
  payload: WikiRevisionDecisionRequest,
  options?: WikiRequestOptions,
): Promise<WikiRevisionDecisionResponse> {
  return requestWikiApi<WikiRevisionDecisionResponse>(
    "post",
    "/api/wiki/revisions/{revision_id}/decision",
    {
      path: { revision_id: revisionId },
      body: payload,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function ingestWikiClip(
  payload: WikiIngestRequest,
  options?: WikiRequestOptions,
): Promise<WikiIngestResponse> {
  return requestWikiApi<WikiIngestResponse>("post", "/api/wiki/ingest", {
    body: payload,
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function importLegacyNotesToWiki(
  payload: WikiLegacyImportRequest,
  options?: WikiRequestOptions,
): Promise<WikiLegacyImportResponse> {
  return requestWikiApi<WikiLegacyImportResponse>(
    "post",
    "/api/wiki/import-legacy",
    {
      body: payload,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function fetchWikiLint(
  params?: { page_key?: string; status?: string; rule_code?: string },
  options?: WikiRequestOptions,
): Promise<WikiLintListResponse> {
  return requestWikiApi<WikiLintListResponse>("get", "/api/wiki/lint", {
    query: params,
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function runWikiLint(
  pageKey?: string | null,
  options?: WikiRequestOptions,
): Promise<WikiLintRunResponse> {
  return requestWikiApi<WikiLintRunResponse>("post", "/api/wiki/lint/run", {
    body: { page_key: pageKey ?? null },
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function updateWikiLintFinding(
  findingId: string,
  status: Exclude<WikiLintFindingStatus, "open">,
  options?: WikiRequestOptions,
): Promise<WikiLintUpdateResponse> {
  return requestWikiApi<WikiLintUpdateResponse>(
    "patch",
    "/api/wiki/lint/{finding_id}",
    {
      path: { finding_id: findingId },
      body: { status },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function fetchObsidianMirrorStatus(
  vaultPath?: string,
  options?: WikiRequestOptions,
): Promise<WikiObsidianStatusResponse> {
  return requestWikiApi<WikiObsidianStatusResponse>(
    "get",
    "/api/wiki/obsidian/status",
    {
      query: vaultPath ? { vault_path: vaultPath } : undefined,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function syncObsidianMirror(
  payload: WikiObsidianSyncRequest,
  options?: WikiRequestOptions,
): Promise<WikiObsidianSyncResponse> {
  return requestWikiApi<WikiObsidianSyncResponse>(
    "post",
    "/api/wiki/obsidian/sync",
    {
      body: payload,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function resolvePdfPreciseAnchor(
  anchor: Partial<PdfPreciseAnchor> & { anchor_id?: string },
  options?: WikiRequestOptions,
): Promise<PdfPreciseAnchorResolveResponse> {
  return requestWikiApi<PdfPreciseAnchorResolveResponse>(
    "post",
    "/api/reading/anchors/resolve",
    {
      body: {
        anchor_id: anchor.anchor_id ?? null,
        content_workspace_id: anchor.content_workspace_id ?? null,
        reading_collection_id: anchor.reading_collection_id ?? "",
        material_id: anchor.material_id ?? "",
        sha256: anchor.sha256 ?? "",
        page_1based: anchor.page_1based ?? 1,
        bbox_norm: anchor.bbox_norm ?? null,
        fallback_quote: anchor.fallback_quote ?? "",
      },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}
