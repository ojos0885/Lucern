import type {
  SchemaChineseSubtitleTrack,
  SchemaClipDestinations,
  SchemaSubtitleConflictDetail,
  SchemaSubtitleCueDetail,
  SchemaVideoSeriesResponse,
  SchemaVideoStudyResult,
} from "@/contracts/generated/api";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import type { LearningOrigin } from "@/lib/learning-library";
import { apiFetch, apiUrl } from "@/lib/api";
import { nativeJson } from "@/lib/native-json";

import { apiRequest } from "@/shared/api/typed-client";

const BASE = "/api/reading";

export type ReadingSourceKind =
  | "file"
  | "web"
  | "video"
  | "youtube"
  | "bilibili"
  | "audio";
export type ReadingIngestionStatus =
  | "queued"
  | "processing"
  | "ready"
  | "failed";

export interface ReadingLibraryMaterial extends LearningOrigin {
  material_id: string;
  content_id: string;
  filename: string;
  title: string;
  source_kind: ReadingSourceKind;
  source_url: string;
  mime: string;
  render_mode: "text" | "pdf" | "epub" | "video" | "audio";
  cover_url: string;
  duration_seconds: number;
  status: ReadingIngestionStatus;
  progress: number;
  error_code: string;
  error_detail: string;
  created_at: number;
  updated_at: number;
  last_opened_at: number;
  /** Stored source size; 0 until the material is ready. */
  size_bytes?: number;
  /**
   * Knowledge base indexed from this exact file (content identity). The
   * companion shows it as the inherited book: 「本书：<KB>」, and the turn
   * mounts it without the learner having to pick the library by hand.
   */
  knowledge_base?: string | null;
  /** Extracted units — pages for a PDF, sections for a web page. */
  unit_count?: number;
  /** Every collection holding this material; empty means unassigned. */
  collections?: ReadingMaterialCollection[];
  /** Server-owned reading-quiz reward total for this material. */
  quiz_stars?: number;
  /** BUG-01/BUG-06: Academic paper classification and retraction status. */
  material_kind?: "general" | "paper";
  classification_source?: "auto" | "user";
  is_retracted?: boolean;
  retraction_notice?: string;
  integrity_status?: "retracted" | "concern" | "verified_active" | "unverified" | string;
  paper_meta?: Record<string, unknown>;
}

export interface ReadingMaterialCollection {
  workspace_id: string;
  title: string;
}

export type ReadingLibraryFilter =
  | "all"
  | "unassigned"
  | "processing"
  | "failed";

export interface ReadingLibraryCounts {
  all: number;
  unassigned: number;
  processing: number;
  failed: number;
  by_kind: Record<string, number>;
}

export interface ReadingDuplicateMatch {
  query: { filename?: string; url?: string };
  kind: "same_content" | "same_name";
  material: ReadingLibraryMaterial;
  collections: ReadingMaterialCollection[];
}

export interface ReadingWorkspaceTab {
  material: ReadingLibraryMaterial;
  tab_order: number;
  pinned: boolean;
  opened: boolean;
  added_at: number;
}

export interface ReadingWorkspace extends LearningOrigin {
  /** Actual persisted reading activity; absent/zero means no saved study. */
  last_studied_at?: number;
  workspace_id: string;
  title: string;
  description: string;
  /** Folder tint: a palette key, or "" for the neutral default. */
  color?: string;
  active_material_id: string | null;
  created_at: number;
  updated_at: number;
  tabs: ReadingWorkspaceTab[];
}

export interface ReadingConversation {
  workspace_id: string;
  session_id: string;
  title: string;
  active_material_id: string | null;
  created_at: number;
  updated_at: number;
  linked_session_ids?: string[];
}

export interface OrganizedReadingNotes {
  workspace_id: string;
  title: string;
  markdown: string;
  material_ids: string[];
  annotation_count: number;
}

export class ReadingWorkspaceApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ReadingWorkspaceApiError";
  }
}

async function unwrap<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;
  let message = `Request failed: ${response.status}`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") message = body.detail;
  } catch {
    // Keep the HTTP status for proxy/non-JSON responses.
  }
  throw new ReadingWorkspaceApiError(message, response.status);
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return unwrap(
    await apiFetch(apiUrl(`${BASE}${path}`), {
      cache: "no-store",
      ...init,
      headers: init?.body
        ? { "Content-Type": "application/json", ...init.headers }
        : init?.headers,
    }),
  );
}

export async function listReadingLibraryMaterials(
  search = "",
  filter: ReadingLibraryFilter = "all",
): Promise<{
  materials: ReadingLibraryMaterial[];
  counts: ReadingLibraryCounts | null;
}> {
  const params = new URLSearchParams();
  if (search) params.set("search", search);
  if (filter !== "all") params.set("filter", filter);
  const payload = await json<{
    materials: ReadingLibraryMaterial[];
    counts?: ReadingLibraryCounts;
  }>(`/library/materials${params.size ? `?${params}` : ""}`);
  return { materials: payload.materials ?? [], counts: payload.counts ?? null };
}

/**
 * Content id the server would derive for these bytes — sha256 truncated to 16
 * hex chars, matching `deeptutor.reading.store.content_hash`. Hashing happens
 * before the upload so a duplicate is caught while the user can still choose,
 * which means reading the whole file into memory: past the ceiling we fall back
 * to name-only matching rather than freezing the tab on a 500 MB lecture.
 */
const CONTENT_HASH_CEILING = 96 * 1024 * 1024;

export async function readingContentId(file: File): Promise<string> {
  if (file.size > CONTENT_HASH_CEILING) return "";
  if (!globalThis.crypto?.subtle) return "";
  try {
    const digest = await crypto.subtle.digest(
      "SHA-256",
      await file.arrayBuffer(),
    );
    return Array.from(new Uint8Array(digest))
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("")
      .slice(0, 16);
  } catch {
    return "";
  }
}

export async function checkReadingDuplicates(payload: {
  files?: { filename: string; content_id?: string; size_bytes?: number }[];
  urls?: string[];
}): Promise<ReadingDuplicateMatch[]> {
  const result = await json<{ matches: ReadingDuplicateMatch[] }>(
    "/library/duplicate-check",
    { method: "POST", body: JSON.stringify(payload) },
  );
  return result.matches ?? [];
}

export async function deleteReadingMaterial(
  materialId: string,
  contentWorkspaceId = activeWorkspaceId(),
): Promise<ReadingMaterialCollection[]> {
  const result = await json<{ removed_from?: ReadingMaterialCollection[] }>(
    scopedUrl(`/materials/${materialId}`, contentWorkspaceId),
    { method: "DELETE" },
  );
  return result.removed_from ?? [];
}

export async function listReadingWorkspaces(filters?: {
  search?: string;
}): Promise<ReadingWorkspace[]> {
  const params = new URLSearchParams();
  if (filters?.search) params.set("search", filters.search);
  const payload = await json<{ workspaces: ReadingWorkspace[] }>(
    `/workspaces${params.size ? `?${params}` : ""}`,
  );
  return payload.workspaces ?? [];
}

export async function getReadingWorkspace(workspaceId: string, studyVideo = ""): Promise<{
  workspace: ReadingWorkspace;
  sessions: ReadingConversation[];
}> {
  const query = studyVideo ? "?" + new URLSearchParams({ study_video: studyVideo }) : "";
  return json(`/workspaces/${workspaceId}${query}`);
}

/**
 * `contentWorkspaceId` is where the collection — its files and every
 * conversation about them — is stored; it defaults to the page's workspace.
 */
export async function createReadingWorkspace(
  payload: {
    title: string;
    description?: string;
    color?: string;
    material_ids?: string[];
    request_id?: string;
  },
  contentWorkspaceId = activeWorkspaceId(),
  signal?: AbortSignal,
): Promise<ReadingWorkspace> {
  const result = await json<{ workspace: ReadingWorkspace }>(
    scopedUrl("/workspaces", contentWorkspaceId),
    { method: "POST", body: JSON.stringify(payload), signal },
  );
  return result.workspace;
}

export async function updateReadingWorkspace(
  workspaceId: string,
  patch: { title?: string; description?: string; color?: string },
  contentWorkspaceId = activeWorkspaceId(),
): Promise<ReadingWorkspace> {
  const result = await json<{ workspace: ReadingWorkspace }>(
    scopedUrl(`/workspaces/${workspaceId}`, contentWorkspaceId),
    { method: "PATCH", body: JSON.stringify(patch) },
  );
  return result.workspace;
}

export async function deleteReadingWorkspace(
  workspaceId: string,
  contentWorkspaceId = activeWorkspaceId(),
): Promise<void> {
  await json(scopedUrl(`/workspaces/${workspaceId}`, contentWorkspaceId), { method: "DELETE" });
}

export interface VideoStudyTarget {
  workspace_id: string;
  material_id: string;
  session_id: string;
  resumed: boolean;
}

export function openVideoStudy(url: string, title = "", newCollection = false): Promise<VideoStudyTarget> {
  return json(scopedUrl("/video-study/open"), {
    method: "POST",
    body: JSON.stringify({ url, title, new_collection: newCollection }),
  });
}

export async function importReadingUrls(payload: {
  urls: string[];
  workspace_id?: string;
  workspace_title?: string;
  reuse?: boolean;
}): Promise<{
  materials: ReadingLibraryMaterial[];
  workspace: ReadingWorkspace;
}> {
  return json("/library/import-urls", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/** Why a cited source could not become a reading material. */
export type ReadingMaterialUnavailableReason =
  | "not_indexed"
  | "source_missing"
  | "source_changed"
  | "no_text_layer"
  | "ingest_failed";

export interface ReadingMaterialEnsureResult {
  available: boolean;
  material_id: string;
  reason: ReadingMaterialUnavailableReason | "";
  detail: string;
  reused: boolean;
}

/**
 * Make the book behind a citation openable, then the caller can create/reuse
 * its workspace. Retrieval cites a KB path and a sha256; the reading catalog
 * keys materials by that same digest. A book indexed for search but never
 * opened has no material row, and this endpoint runs the upload path's own
 * ingest/register for it. `available: false` carries the exact reason so the
 * card can explain the failure instead of repeating one generic toast.
 */
export async function ensureReadingMaterial(payload: {
  kb_name?: string;
  document_key?: string;
  source_digest?: string;
  title?: string;
}): Promise<ReadingMaterialEnsureResult> {
  return json<ReadingMaterialEnsureResult>("/materials/ensure", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function retryReadingMaterial(
  materialId: string,
  contentWorkspaceId = activeWorkspaceId(),
): Promise<ReadingLibraryMaterial> {
  const result = await json<{ material: ReadingLibraryMaterial }>(
    scopedUrl(`/materials/${materialId}/retry`, contentWorkspaceId),
    { method: "POST" },
  );
  return result.material;
}

export async function addReadingWorkspaceMaterial(
  workspaceId: string,
  materialId: string,
  makeActive = false,
  contentWorkspaceId = activeWorkspaceId(),
): Promise<ReadingWorkspace> {
  const result = await json<{ workspace: ReadingWorkspace }>(
    scopedUrl(`/workspaces/${workspaceId}/materials`, contentWorkspaceId),
    {
      method: "POST",
      body: JSON.stringify({
        material_id: materialId,
        make_active: makeActive,
      }),
    },
  );
  return result.workspace;
}

export async function activateReadingMaterial(
  workspaceId: string,
  materialId: string,
): Promise<ReadingWorkspace> {
  const result = await json<{ workspace: ReadingWorkspace }>(
    `/workspaces/${workspaceId}/materials/${materialId}/active`,
    { method: "PUT" },
  );
  return result.workspace;
}

export async function removeReadingWorkspaceMaterial(
  workspaceId: string,
  materialId: string,
): Promise<ReadingWorkspace> {
  const result = await json<{ workspace: ReadingWorkspace }>(
    `/workspaces/${workspaceId}/materials/${materialId}`,
    { method: "DELETE" },
  );
  return result.workspace;
}

export async function createReadingConversation(
  workspaceId: string,
  title = "New reading conversation",
  activeMaterialId = "",
): Promise<ReadingConversation> {
  return (
    await json<{ session: ReadingConversation }>(
      `/workspaces/${workspaceId}/sessions`,
      {
        method: "POST",
        body: JSON.stringify({
          title,
          active_material_id: activeMaterialId,
        }),
      },
    )
  ).session;
}

/**
 * One question the learner could ask about what they are reading right now.
 *
 * Written by the task model against the open material, the passage in view
 * and the last exchange — a prompt for *their* next question, never an
 * answer. Returns "" whenever there is nothing worth offering (cold model,
 * timeout, a sentence that came back looking like an answer), and the
 * composer then keeps the static placeholder it has always had.
 */
export async function fetchReadingAskHint(
  workspaceId: string,
  params: { sessionId?: string; locator?: number; selection?: string } = {},
  init?: RequestInit,
): Promise<string> {
  const query = new URLSearchParams();
  if (params.sessionId) query.set("session_id", params.sessionId);
  if (params.locator && params.locator > 0)
    query.set("locator", String(params.locator));
  if (params.selection) query.set("selection", params.selection);
  const suffix = query.toString() ? `?${query}` : "";
  try {
    const result = await json<{ hint?: string }>(
      `/workspaces/${workspaceId}/ask-hint${suffix}`,
      init,
    );
    return typeof result.hint === "string" ? result.hint : "";
  } catch {
    // A missing hint is not a failure the reader should ever see.
    return "";
  }
}

/** Just enough to name a collection. See ``fetchReadingCollectionIndex``. */
export interface ReadingCollectionLabel {
  workspace_id: string;
  title: string;
}

/**
 * The id → title map, without each collection's tab list.
 *
 * The sidebar files reading conversations under their collection and reloads
 * on every stream end, so it wants the labels and nothing else; the full
 * listing ships every material, cover and unit count to render a heading.
 */
export async function fetchReadingCollectionIndex(
  init?: RequestInit,
): Promise<ReadingCollectionLabel[]> {
  try {
    const result = await json<{ collections?: ReadingCollectionLabel[] }>(
      "/workspaces/index",
      init,
    );
    return Array.isArray(result.collections) ? result.collections : [];
  } catch {
    // A sidebar that cannot name a collection still lists its conversations.
    return [];
  }
}

export async function listReadingConversations(
  workspaceId: string,
): Promise<ReadingConversation[]> {
  return (
    (
      await json<{ sessions: ReadingConversation[] }>(
        `/workspaces/${workspaceId}/sessions`,
      )
    ).sessions ?? []
  );
}

export async function linkReadingConversation(
  workspaceId: string,
  sessionId: string,
  targetSessionId: string,
): Promise<string[]> {
  return (
    await json<{ linked_session_ids: string[] }>(
      `/workspaces/${workspaceId}/sessions/${sessionId}/links`,
      {
        method: "POST",
        body: JSON.stringify({ target_session_id: targetSessionId }),
      },
    )
  ).linked_session_ids;
}

export async function unlinkReadingConversation(
  workspaceId: string,
  sessionId: string,
  targetSessionId: string,
): Promise<string[]> {
  return (
    await json<{ linked_session_ids: string[] }>(
      `/workspaces/${workspaceId}/sessions/${sessionId}/links/${targetSessionId}`,
      { method: "DELETE" },
    )
  ).linked_session_ids;
}

export async function organizeReadingNotes(
  workspaceId: string,
  materialIds: string[] = [],
): Promise<OrganizedReadingNotes> {
  return (
    await json<{ notes: OrganizedReadingNotes }>(
      `/workspaces/${workspaceId}/notes/organize`,
      { method: "POST", body: JSON.stringify({ material_ids: materialIds }) },
    )
  ).notes;
}

export async function sendReadingToNotebook(
  workspaceId: string,
  notebookIds: string[],
  materialIds: string[] = [],
): Promise<Record<string, unknown>> {
  return json(`/workspaces/${workspaceId}/notebook`, {
    method: "POST",
    body: JSON.stringify({
      notebook_ids: notebookIds,
      material_ids: materialIds,
    }),
  });
}

export async function generateMasteryPathFromReading(
  workspaceId: string,
  bookId: string,
  materialIds: string[] = [],
): Promise<Record<string, unknown>> {
  return unwrap(
    await apiFetch(
      apiUrl(
        `/api/mastery-paths/progress/${encodeURIComponent(bookId)}/generate-from-reading`,
      ),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          workspace_id: workspaceId,
          material_ids: materialIds,
        }),
      },
    ),
  );
}

export function videoStudyLookup(id: string, signal?: AbortSignal) {
  return json<{saved:boolean}>(scopedUrl("/video-study/lookup?video_id=" + encodeURIComponent(id)), {signal});
}
export type VideoSeries = SchemaVideoSeriesResponse;
export function getVideoSeries(id:string, playlist:string, refresh=false, signal?:AbortSignal){
  const query = new URLSearchParams({playlist,refresh:String(refresh)});
  return json<VideoSeries>(scopedUrl("/materials/"+encodeURIComponent(id)+"/video-series?"+query),{signal});
}
export type ChineseTrack = SchemaChineseSubtitleTrack;
export function getChineseTrack(id:string, revision:number, locator:number, translate:boolean, signal?:AbortSignal, retry=false){
  return json<ChineseTrack>(scopedUrl("/materials/"+encodeURIComponent(id)+"/subtitles/zh"),{
    method:"POST",body:JSON.stringify({revision,locator,translate,retry}),signal
  });
}

export type VideoStudyResult = SchemaVideoStudyResult;
export async function getVideoStudyResult(
  materialId: string,
  turnId: string,
  signal?: AbortSignal,
): Promise<VideoStudyResult | null> {
  try {
    return await json<VideoStudyResult>(
      `/materials/${encodeURIComponent(materialId)}/video-study/results/${encodeURIComponent(turnId)}`,
      { signal },
    );
  } catch (caught) {
    if (caught instanceof ReadingWorkspaceApiError && caught.status === 404) {
      return null;
    }
    throw caught;
  }
}

export type ClipDestinations = SchemaClipDestinations;
export function getVideoClipDestinations(
  materialId: string,
  revision: number,
  first: number,
  last: number,
  workspaceId: string,
  signal?: AbortSignal,
): Promise<ClipDestinations> {
  const query = new URLSearchParams({ workspace_id: workspaceId });
  return json<ClipDestinations>(
    `/materials/${encodeURIComponent(materialId)}/revisions/${revision}/clips/${first}/${last}?${query}`,
    { signal },
  );
}

export function saveVideoClipToDestination(
  materialId: string,
  revision: number,
  first: number,
  last: number,
  target: "review" | "board",
  workspaceId: string,
  signal?: AbortSignal,
): Promise<ClipDestinations> {
  const query = new URLSearchParams({ workspace_id: workspaceId });
  return json<ClipDestinations>(
    `/materials/${encodeURIComponent(materialId)}/revisions/${revision}/clips/${first}/${last}/${target}?${query}`,
    { method: "PUT", signal },
  );
}

export type SubtitleCueDetail = SchemaSubtitleCueDetail;
export type SubtitleConflictDetail = SchemaSubtitleConflictDetail;

export class SubtitleCorrectionConflictError extends ReadingWorkspaceApiError {
  constructor(
    message: string,
    public readonly code: SubtitleConflictDetail["code"],
    public readonly currentRevision: number | null,
    public readonly locator: number,
  ) {
    super(message, 409);
    this.name = "SubtitleCorrectionConflictError";
  }
}

export function getSubtitleCueDetail(
  materialId: string,
  locator: number,
  options?: { revision?: number; signal?: AbortSignal },
): Promise<SubtitleCueDetail> {
  const query =
    options?.revision !== undefined
      ? `?${new URLSearchParams({ revision: String(options.revision) })}`
      : "";
  return json<SubtitleCueDetail>(
    `/materials/${encodeURIComponent(materialId)}/timed-subtitles/${locator}${query}`,
    { signal: options?.signal },
  );
}

export async function patchSubtitleCueText(
  materialId: string,
  locator: number,
  baseRevision: number,
  text: string,
  signal?: AbortSignal,
): Promise<SubtitleCueDetail> {
  const response = await apiFetch(
    apiUrl(
      `${BASE}/materials/${encodeURIComponent(materialId)}/timed-subtitles/${locator}`,
    ),
    {
      method: "PATCH",
      cache: "no-store",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ base_revision: baseRevision, text }),
    },
  );
  if (response.status === 409) {
    let code: SubtitleConflictDetail["code"] = "subtitle_revision_changed";
    let currentRevision: number | null = null;
    let conflictLocator = locator;
    try {
      const payload = (await response.json()) as {
        detail?: { code?: unknown; current_revision?: unknown; locator?: unknown };
      };
      const rawCode = payload?.detail?.code;
      if (
        rawCode === "subtitle_revision_changed" ||
        rawCode === "transcription_in_progress" ||
        rawCode === "material_busy"
      ) {
        code = rawCode;
      }
      if (typeof payload?.detail?.current_revision === "number") {
        currentRevision = payload.detail.current_revision;
      }
      if (typeof payload?.detail?.locator === "number") {
        conflictLocator = payload.detail.locator;
      }
    } catch {
      // Preserve fallback conflict metadata when proxy returns non-JSON body.
    }
    throw new SubtitleCorrectionConflictError(code, code, currentRevision, conflictLocator);
  }
  return unwrap<SubtitleCueDetail>(response);
}


export function mountReadingMaterialInKnowledgeBase(materialId: string, knowledgeBase: string, workspaceId?: string) {
  return apiRequest("post", "/api/reading/materials/{material_id}/knowledge-bases", {
    path: { material_id: materialId },
    body: { knowledge_base: knowledgeBase },
    workspaceId,
    cache: "no-store",
  });
}

export interface UnifiedBilinksResponse {
  feature_id: string;
  doc_id: string;
  material_id: string;
  outgoing_links: Array<{
    target: string;
    kind: string;
    locator: number;
    heading_context: string;
    snippet: string;
    href: string;
  }>;
  incoming_notes: Array<{
    doc_id: string;
    title: string;
    heading_context: string;
    matched_link: string;
    locator: number;
    snippet: string;
    href: string;
  }>;
  linked_passages: Array<{
    material_id: string;
    material_title: string;
    locator: number;
    snippet: string;
    href: string;
  }>;
  linked_cards: Array<{
    entry_id: number;
    question: string;
    material_id: string;
    material_title: string;
    kc_id: string;
    href: string;
  }>;
  inline_outline_cards_count: number;
  zero_llm_tokens: boolean;
  elapsed_ms: number;
}

export function fetchUnifiedBilinks(
  params: {
    doc_id?: string;
    doc_title?: string;
    material_id?: string;
    material_title?: string;
    concept_query?: string;
    locator?: number;
  },
  signal?: AbortSignal,
): Promise<UnifiedBilinksResponse> {
  const qs = new URLSearchParams();
  if (params.doc_id) qs.set("doc_id", params.doc_id);
  if (params.doc_title) qs.set("doc_title", params.doc_title);
  if (params.material_id) qs.set("material_id", params.material_id);
  if (params.material_title) qs.set("material_title", params.material_title);
  if (params.concept_query) qs.set("concept_query", params.concept_query);
  if (params.locator && params.locator > 0) qs.set("locator", String(params.locator));
  return nativeJson<UnifiedBilinksResponse>(`/api/reading/outline/bilinks?${qs.toString()}`, {
    method: "GET",
    signal,
  });
}

export function stageOutlineNodeToCard(payload: {
  heading: string;
  summary?: string;
  material_id?: string;
  material_title?: string;
  locator?: number;
  source_doc_id?: string;
  language?: "zh" | "en";
}): Promise<{ draft_id: string; deduplicated: boolean; locator: number; heading: string }> {
  return nativeJson("/api/reading/outline/node-to-card", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export interface SmartTocExtractRequest {
  kb_name?: string;
  material_id?: string;
  doc_id?: string;
  force?: boolean;
  reextract_toc?: boolean;
  refresh_text_toc?: boolean;
  body_page_one_physical_page?: number;
  manual_printed_page_offset?: number;
}

export interface SmartTocExtractResponse {
  ok: boolean;
  doc_id: string;
  material_id?: string | null;
  kb_id?: string | null;
  readiness_state:
    | "full_text_ready"
    | "smart_toc_ready"
    | "scan_unindexed"
    | "indexing"
    | "error";
  toc_source: "pdf_bookmarks" | "parse_cache" | "vision_smart_toc" | "none";
  printed_page_offset?: number | null;
  outline_count: number;
  uncalibrated_count?: number;
  calibration_required?: boolean;
  error_reason?: string | null;
  outline_preview: Array<{
    node_id: string;
    parent_id?: string | null;
    level: 1 | 2 | 3;
    title: string;
    printed_page?: number | null;
    start_page: number;
    end_page: number;
  }>;
  vision_required: boolean;
  message: string;
}

export async function extractBookSmartToc(
  payload: SmartTocExtractRequest,
  signal?: AbortSignal,
): Promise<SmartTocExtractResponse> {
  return nativeJson<SmartTocExtractResponse>(scopedUrl("/api/books/smart-toc"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
    timeoutMs: 180_000,
  });
}
