import { apiRequest } from "@/shared/api/typed-client";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { apiFetch, apiUpload, apiUrl as baseApiUrl } from "@/lib/api";
import {
  invalidateClientCache,
  readClientCache,
  withClientCache,
} from "@/lib/client-cache";
import { invalidateLearningLibraryCache } from "@/lib/learning-library";
import type { DocReadinessState } from "@/lib/knowledge-helpers";
import type { MaterialSubjectId } from "@/lib/material-subjects";

function inKnowledgeLibrary(): boolean {
  return (
    typeof window !== "undefined" &&
    /^\/knowledge-bases(?:\/|$)/.test(window.location.pathname)
  );
}

function apiUrl(path: string): string {
  const url = baseApiUrl(path);
  return inKnowledgeLibrary() &&
    path.startsWith("/api/knowledge-bases") &&
    !path.includes("resource_library=")
    ? `${url}${url.includes("?") ? "&" : "?"}resource_library=true`
    : url;
}

const KNOWLEDGE_CACHE_PREFIX = "knowledge:";

export type EmbeddingModelSelection = { profile_id: string; model_id: string };
export type EmbeddingUsage = EmbeddingModelSelection & {
  name: string;
  workspace_name: string;
};

export async function getEmbeddingUsage(): Promise<EmbeddingUsage[]> {
  const usage = await apiRequest("get", "/api/knowledge-bases/embedding-usage", {
    query: { resource_library: inKnowledgeLibrary() || undefined },
    cache: "no-store",
    fallbackMessage: "Failed to load embedding model usage",
  });
  return usage.knowledge_bases;
}

export interface IndexingLLMSelection {
  profile_id: string;
  model_id: string;
  reasoning_effort?: string;
}

export interface KnowledgeBaseSummary {
  id?: string;
  name: string;
  is_default?: boolean;
  status?: string;
  path?: string;
  metadata?: Record<string, unknown>;
  progress?: Record<string, unknown>;
  statistics?: Record<string, unknown>;
  source?: "admin" | "user";
  assigned?: boolean;
  read_only?: boolean;
  provenance_label?: string;
  available?: boolean;
}

export interface RagProviderSummary {
  id: string;
  name: string;
  description: string;
  /** Whether the engine is ready to use (e.g. its API key is set). */
  configured?: boolean;
  /** Actionable reason when configured is false. */
  readiness_reason?: string;
  /** Whether the engine needs an API key configured before use. */
  requires_api_key?: boolean;
  /** Retrieval modes this engine supports (empty for mode-less engines). */
  modes?: string[];
  /** The active default retrieval mode for this engine. */
  default_mode?: string;
  /** Whether an existing index for this engine can be linked in place. */
  linkable?: boolean;
  /** The engine works, but reusable defaults have not been configured yet. */
  setup_required?: boolean;
}

export interface LlamaIndexConfig {
  version: number;
  /** "hybrid" (BM25 + vector fusion) or "vector" only. */
  retrieval_profile: "hybrid" | "vector";
  /** Default number of chunks a query returns. */
  top_k: number;
  vector_top_k_multiplier: number;
  bm25_top_k_multiplier: number;
  /** Optional Hugging Face or cloud reranker model; empty disables reranking. */
  reranker_model: string;
  /** Optional HTTP(S) cloud rerank endpoint (Cohere/Jina/SiliconFlow/DashScope/Voyage). */
  reranker_api_url?: string;
  /** True when a write-only cloud reranker API key is saved server-side. */
  reranker_api_key_set?: boolean;
  /** Process-local sanitized health counter for recent cloud rerank attempts. */
  rerank_health?: {
    consecutive_failures: number;
    last_error: string;
    wire_format: string;
  };
  /** First-stage candidates scored by the optional cross-encoder. */
  rerank_top_k: number;
  /** On-demand PDF page rendering for vision models on retrieved hits. */
  visual_on_hit?: "auto" | "always" | "off";
  /** Vector index type used by the next full index build. */
  vector_index_type: "flat" | "hnsw";
  hnsw_m: number;
  hnsw_ef_construction: number;
  hnsw_ef_search: number;
  /** Chunk geometry — applies to documents indexed after the change. */
  chunk_size: number;
  chunk_overlap: number;
  /** Bounded multimodal LLM work during image-heavy indexing. */
  image_description_concurrency: number;
  image_description_timeout_seconds: number;
}

export interface PreflightCheck {
  key: string;
  label: string;
  ok: boolean;
  detail: string;
  /** Optional checks don't gate overall readiness (e.g. BM25, vision). */
  optional: boolean;
}

export interface EnginePreflight {
  ok: boolean;
  checks: PreflightCheck[];
}

export interface ModelOption {
  profile_id: string;
  profile_name: string;
  model_id: string;
  label: string;
  model: string;
  detail: string;
}

export interface ModelKindOptions {
  active: { profile_id: string | null; model_id: string | null };
  options: ModelOption[];
}

/** Map of service kind ("llm" | "embedding") → its options + active selection. */
export type ModelOptionsByKind = Record<string, ModelKindOptions>;

export interface KnowledgeUploadPolicy {
  extensions: string[];
  accept: string;
  max_file_size_bytes: number;
  allow_any_extension?: boolean;
}

export type KbDocRole = "syllabus" | "past_exam" | "slides" | "textbook";

export interface KbPoolCounts {
  syllabus: number;
  past_exam: number;
  slides: number;
  textbook: number;
}

export interface KbPoolSummary {
  counts: KbPoolCounts;
  exam_target_count: number;
  reference_count: number;
  dual_pool_active: boolean;
  total_files: number;
}

export interface KnowledgeBaseFile {
  /** POSIX path relative to the KB's raw/ root (may include folders). */
  name: string;
  /** "folder" entries are organizational only; default "file". */
  type?: "file" | "folder";
  size?: number;
  modified?: number;
  mime_type?: string | null;
  doc_role?: KbDocRole;
  doc_role_source?: "manual" | "auto";
}

export interface UpdateKbFileRoleResponse {
  status: string;
  filename: string;
  doc_role: KbDocRole;
  doc_role_source: "manual" | "auto";
  hub_synced_docs?: number;
  pool_summary: KbPoolSummary;
}

export function summarizeKbFilePools(
  files?: KnowledgeBaseFile[],
): KbPoolSummary {
  const counts: KbPoolCounts = {
    syllabus: 0,
    past_exam: 0,
    slides: 0,
    textbook: 0,
  };
  for (const item of files ?? []) {
    if (item.type === "folder") continue;
    const role = item.doc_role ?? "textbook";
    if (role in counts) {
      counts[role] += 1;
    } else {
      counts.textbook += 1;
    }
  }
  const examTargetCount = counts.syllabus + counts.past_exam;
  const referenceCount = counts.textbook + counts.slides;
  return {
    counts,
    exam_target_count: examTargetCount,
    reference_count: referenceCount,
    dual_pool_active: examTargetCount > 0 && referenceCount > 0,
    total_files: examTargetCount + referenceCount,
  };
}

const IMAGE_UPLOAD_EXTENSIONS = [
  ".bmp",
  ".gif",
  ".jpeg",
  ".jpg",
  ".png",
  ".tif",
  ".tiff",
  ".webp",
];

const IMAGE_UPLOAD_MIME_TYPES = [
  "image/bmp",
  "image/gif",
  "image/jpeg",
  "image/png",
  "image/tiff",
  "image/webp",
];

function normalizeUploadPolicy(data: unknown): KnowledgeUploadPolicy {
  const payload = data as Partial<KnowledgeUploadPolicy> | null | undefined;
  const allowAnyExtension = payload?.allow_any_extension === true;
  const extensions = Array.from(
    new Set([
      ...(allowAnyExtension
        ? []
        : Array.isArray(payload?.extensions)
          ? payload.extensions
          : []),
      ...(allowAnyExtension ? [] : IMAGE_UPLOAD_EXTENSIONS),
    ]),
  ).sort();
  const serverAccept =
    typeof payload?.accept === "string"
      ? payload.accept
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean)
      : [];
  const accept = allowAnyExtension
    ? ""
    : Array.from(
        new Set([...serverAccept, ...extensions, ...IMAGE_UPLOAD_MIME_TYPES]),
      ).join(",");

  return {
    extensions,
    accept,
    allow_any_extension: allowAnyExtension,
    max_file_size_bytes:
      typeof payload?.max_file_size_bytes === "number"
        ? payload.max_file_size_bytes
        : 200 * 1024 * 1024,
  };
}

export async function listKnowledgeBases(options?: {
  force?: boolean;
  library?: boolean;
  workspaceId?: string;
}) {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  return withClientCache<KnowledgeBaseSummary[]>(
    `${KNOWLEDGE_CACHE_PREFIX}list:${workspaceId}:${options?.library || inKnowledgeLibrary() ? "library" : "workspace"}`,
    async () => {
      const response = await apiFetch(
        apiUrl(
          scopedUrl(options?.library
            ? "/api/knowledge-bases/list?resource_library=true"
            : "/api/knowledge-bases/list", workspaceId),
        ),
        {
          cache: "no-store",
        },
      );
      if (!response.ok) {
        throw new Error(
          await readErrorDetail(response, "Failed to list knowledge bases"),
        );
      }
      const data = await response.json();
      return Array.isArray(data)
        ? data
        : Array.isArray(data?.knowledge_bases)
          ? data.knowledge_bases
          : [];
    },
    {
      force: options?.force,
    },
  );
}

export async function listRagProviders(options?: { force?: boolean }) {
  return withClientCache<RagProviderSummary[]>(
    `${KNOWLEDGE_CACHE_PREFIX}providers`,
    async () => {
      const response = await apiFetch(
        apiUrl("/api/knowledge-bases/rag-providers"),
        {
          cache: "no-store",
        },
      );
      if (!response.ok) {
        throw new Error(
          await readErrorDetail(response, "Failed to list RAG providers"),
        );
      }
      const data = await response.json();
      return Array.isArray(data?.providers) ? data.providers : [];
    },
    {
      force: options?.force,
    },
  );
}

export async function getKnowledgeUploadPolicy(options?: { force?: boolean }) {
  return withClientCache<KnowledgeUploadPolicy>(
    `${KNOWLEDGE_CACHE_PREFIX}upload-policy`,
    async () => {
      const response = await apiFetch(
        apiUrl("/api/knowledge-bases/supported-file-types"),
        {
          cache: "no-store",
        },
      );
      if (!response.ok) {
        throw new Error(
          await readErrorDetail(response, "Failed to load upload policy"),
        );
      }
      const data = await response.json();
      return normalizeUploadPolicy(data);
    },
    {
      force: options?.force,
    },
  );
}

export function readCachedKnowledgeBases(options?: {
  library?: boolean;
  workspaceId?: string;
}): KnowledgeBaseSummary[] | undefined {
  const workspaceId = options?.workspaceId ?? activeWorkspaceId();
  return readClientCache<KnowledgeBaseSummary[]>(
    `${KNOWLEDGE_CACHE_PREFIX}list:${workspaceId}:${options?.library || inKnowledgeLibrary() ? "library" : "workspace"}`,
    { allowStale: true },
  );
}

export function readCachedRagProviders(): RagProviderSummary[] | undefined {
  return readClientCache<RagProviderSummary[]>(
    `${KNOWLEDGE_CACHE_PREFIX}providers`,
    { allowStale: true },
  );
}

export function readCachedUploadPolicy(): KnowledgeUploadPolicy | undefined {
  return readClientCache<KnowledgeUploadPolicy>(
    `${KNOWLEDGE_CACHE_PREFIX}upload-policy`,
    { allowStale: true },
  );
}

export function invalidateKnowledgeCaches() {
  invalidateClientCache(KNOWLEDGE_CACHE_PREFIX);
  invalidateLearningLibraryCache("materials");
  invalidateLearningLibraryCache("reading");
}

export interface UpdateKbSubjectResponse {
  kb_id: string;
  kb_name: string;
  subject_id: MaterialSubjectId;
  subject_source: "user_override";
  rag_provider: "native" | "pageindex-oss";
  provenance_label: string;
}

export async function updateKnowledgeBaseSubject(
  kbName: string,
  subjectId: MaterialSubjectId,
): Promise<UpdateKbSubjectResponse> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/subject`),
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject_id: subjectId }),
    },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, "Failed to update material subject"),
    );
  }
  invalidateKnowledgeCaches();
  invalidateLearningLibraryCache();
  return (await res.json()) as UpdateKbSubjectResponse;
}

export interface SmartTocEntryPayload {
  node_id: string;
  parent_id?: string | null;
  level: 1 | 2 | 3;
  title: string;
  printed_page?: number | null;
  start_page: number;
  end_page: number;
}

export interface UnifiedBookIngestResponse {
  doc_id: string;
  sha256: string;
  material_id: string;
  kb_id: string;
  deduplicated: boolean;
  parse_cache_reused: boolean;
  parse_cache_engine?: "mineru" | "docling" | "vision_ocr" | "rapidocr" | null;
  readiness_state: DocReadinessState;
  searchable_text_ratio: number;
  toc_source: "pdf_bookmarks" | "parse_cache" | "vision_smart_toc" | "none";
  printed_page_offset?: number | null;
  outline_count: number;
  outline_preview: SmartTocEntryPayload[];
}

export async function ingestUnifiedBook(
  file: File,
  options?: {
    kbName?: string;
    subjectId?: MaterialSubjectId;
    title?: string;
    reuse?: boolean;
    onProgress?: (percent: number) => void;
    signal?: AbortSignal;
  },
): Promise<UnifiedBookIngestResponse> {
  const form = new FormData();
  form.append("file", file, file.name);
  if (options?.kbName?.trim()) form.append("kb_name", options.kbName.trim());
  if (options?.subjectId) form.append("subject_id", options.subjectId);
  if (options?.title?.trim()) form.append("title", options.title.trim());

  const params = new URLSearchParams();
  if (options?.reuse === false) params.set("reuse", "false");
  const query = params.size ? `?${params.toString()}` : "";
  const url = scopedUrl(`/api/books/ingest${query}`);

  const res = options?.onProgress
    ? await apiUpload(url, form, options.onProgress, options.signal)
    : await apiFetch(url, {
        method: "POST",
        body: form,
        signal: options?.signal,
      });

  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to ingest book"));
  }
  invalidateKnowledgeCaches();
  invalidateLearningLibraryCache();
  return (await res.json()) as UnifiedBookIngestResponse;
}

const NATIVE_CONFIG_PATH = "/api/knowledge-bases/rag-pipelines/native/config";
const NATIVE_TEST_RERANK_PATH =
  "/api/knowledge-bases/rag-pipelines/native/test-rerank";

export type NativePipelineConfig = LlamaIndexConfig;
export type NativePipelineConfigUpdatePayload = LlamaIndexConfigUpdatePayload;
export type NativeRerankTestResult = LlamaIndexRerankTestResult;

export async function getNativePipelineConfig(options?: {
  force?: boolean;
}): Promise<NativePipelineConfig> {
  return withClientCache<NativePipelineConfig>(
    `${KNOWLEDGE_CACHE_PREFIX}native-config`,
    async () => {
      const response = await apiFetch(apiUrl(NATIVE_CONFIG_PATH), {
        cache: "no-store",
      });
      if (!response.ok) {
        throw new Error(
          await readErrorDetail(
            response,
            "Failed to read Native Hybrid config",
          ),
        );
      }
      return (await response.json()) as NativePipelineConfig;
    },
    { force: options?.force, ttlMs: 15_000 },
  );
}

export async function updateNativePipelineConfig(
  payload: NativePipelineConfigUpdatePayload,
): Promise<NativePipelineConfig> {
  const res = await apiFetch(apiUrl(NATIVE_CONFIG_PATH), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, "Failed to update Native Hybrid config"),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as NativePipelineConfig;
}

export async function testNativeRerank(payload: {
  reranker_api_url: string;
  reranker_model: string;
  reranker_api_key?: string;
  timeout_seconds?: number;
}): Promise<NativeRerankTestResult> {
  const res = await apiFetch(apiUrl(NATIVE_TEST_RERANK_PATH), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, "Failed to test rerank connection"),
    );
  }
  return (await res.json()) as NativeRerankTestResult;
}

export const getLlamaIndexConfig = getNativePipelineConfig;

export type LlamaIndexConfigUpdatePayload = Partial<
  Omit<LlamaIndexConfig, "version" | "reranker_api_key_set" | "rerank_health">
> & {
  reranker_api_key?: string;
  clear_reranker_api_key?: boolean;
};

export const updateLlamaIndexConfig = updateNativePipelineConfig;

export interface LlamaIndexRerankTestResult {
  ok: boolean;
  latency_ms: number;
  wire_format: string;
  status_code: number | null;
  error_code: string;
  message: string;
  key_reused?: boolean;
}

export const testLlamaIndexRerank = testNativeRerank;

export async function getEnginePreflight(
  provider: string,
): Promise<EnginePreflight> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/rag-pipelines/${provider}/preflight`),
    {
      cache: "no-store",
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to check environment"));
  }
  return (await res.json()) as EnginePreflight;
}

export async function getEngineModelOptions(
  kinds: string[],
): Promise<ModelOptionsByKind> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/rag-pipelines/model-options?kinds=${encodeURIComponent(kinds.join(","))}`,
    ),
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to read model options"));
  }
  return (await res.json()) as ModelOptionsByKind;
}

export async function setEngineActiveModel(
  kind: string,
  profileId: string,
  modelId: string,
): Promise<ModelKindOptions> {
  const res = await apiFetch(
    apiUrl("/api/knowledge-bases/rag-pipelines/active-model"),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind, profile_id: profileId, model_id: modelId }),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to switch model"));
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as ModelKindOptions;
}

export async function updateRagProviderMode(
  provider: string,
  mode: string,
): Promise<{ provider: string; mode: string }> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/rag-providers/${encodeURIComponent(provider)}/mode`,
    ),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, "Failed to update retrieval mode"),
    );
  }
  // The provider list's `default_mode` depends on this; refresh it.
  invalidateKnowledgeCaches();
  return (await res.json()) as { provider: string; mode: string };
}

function withDockerUpgradeHint(
  detail: string,
  status: number,
  action: string,
): string {
  if (status === 404 && detail.trim().toLowerCase() === "not found") {
    return `${action} endpoint not found (404). The web UI may be newer than the backend API. If using Docker, pull and recreate the container, then retry.`;
  }
  return detail;
}

export async function listKnowledgeBaseFiles(
  name: string,
  options?: { force?: boolean },
): Promise<KnowledgeBaseFile[]> {
  return withClientCache<KnowledgeBaseFile[]>(
    `${KNOWLEDGE_CACHE_PREFIX}files:${name}`,
    async () => {
      const response = await apiFetch(
        apiUrl(`/api/knowledge-bases/${encodeURIComponent(name)}/files`),
        { cache: "no-store" },
      );
      if (!response.ok) {
        const detail = await readErrorDetail(
          response,
          `Failed to list files (${response.status})`,
        );
        throw new Error(
          withDockerUpgradeHint(
            detail,
            response.status,
            "Knowledge file listing",
          ),
        );
      }
      const data = await response.json();
      return Array.isArray(data?.files) ? data.files : [];
    },
    { force: options?.force, ttlMs: 15_000 },
  );
}

/** Build the `/api/...` path for a raw KB file (caller can pass to apiUrl()). */
export function knowledgeBaseFilePath(
  kbName: string,
  filename: string,
): string {
  return `/api/knowledge-bases/${encodeURIComponent(kbName)}/files/${filename
    .split("/")
    .map(encodeURIComponent)
    .join("/")}${inKnowledgeLibrary() ? "?resource_library=true" : ""}`;
}

/** Build the `/api/...` path for extracted plain-text preview of a raw KB file. */
export function knowledgeBaseFilePreviewTextPath(
  kbName: string,
  filename: string,
): string {
  return `/api/knowledge-bases/${encodeURIComponent(kbName)}/file-preview-text/${filename
    .split("/")
    .map(encodeURIComponent)
    .join("/")}${inKnowledgeLibrary() ? "?resource_library=true" : ""}`;
}

export interface KnowledgeTaskResponse {
  id?: string;
  task_id?: string;
  message?: string;
  noop?: boolean;
}

export async function readErrorDetail(
  res: Response,
  fallback: string,
): Promise<string> {
  try {
    const body = await res.json();
    if (body?.detail) return String(body.detail);
  } catch {
    // body wasn't JSON; fall through
  }
  return fallback;
}

// A folder upload's File objects carry `webkitRelativePath` (e.g.
// "Papers/2024/a.pdf"); single-file picks leave it "". We forward it as
// `rel_paths` so the backend preserves the folder layout under raw/.
function appendFilesWithPaths(form: FormData, files: File[]): void {
  files.forEach((file) => {
    form.append("files", file);
    form.append("rel_paths", file.webkitRelativePath || "");
  });
}

export async function createKnowledgeBase(payload: {
  name: string;
  provider: string;
  files: File[];
  storageWorkspaceId?: string;
  pageindexMode?: "flash" | "standard";
  searchMode?: string;
  embeddingModel?: EmbeddingModelSelection;
}): Promise<KnowledgeTaskResponse> {
  const form = new FormData();
  form.append("name", payload.name);
  form.append("rag_provider", payload.provider);
  if (payload.storageWorkspaceId !== undefined)
    form.append("storage_workspace_id", payload.storageWorkspaceId);
  if (payload.pageindexMode) {
    form.append("pageindex_mode", payload.pageindexMode);
  }
  if (payload.searchMode) form.append("search_mode", payload.searchMode);
  if (payload.embeddingModel)
    form.append("embedding_model", JSON.stringify(payload.embeddingModel));
  appendFilesWithPaths(form, payload.files);

  const res = await apiFetch(apiUrl("/api/knowledge-bases"), {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, "Failed to create knowledge base"),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as KnowledgeTaskResponse;
}

export async function connectObsidianVault(payload: {
  name: string;
  vaultPath: string;
}): Promise<{ status: string; name: string; vault_path: string }> {
  const res = await apiFetch(apiUrl("/api/knowledge-bases/connect-obsidian"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: payload.name, vault_path: payload.vaultPath }),
  });
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, "Failed to connect Obsidian vault"),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as {
    status: string;
    name: string;
    vault_path: string;
  };
}

export interface LinkedFolderProbe {
  /** Whether the folder holds a ready index for the chosen engine. */
  ok: boolean;
  provider: string;
  external_path: string;
  version: string | null;
  doc_count: number | null;
  embedding: {
    /** null when compatibility could not be verified. */
    compatible: boolean | null;
    index_model: string | null;
    current_model: string | null;
  };
  warnings: string[];
  /** Set when the folder cannot be linked at all (no index, wrong engine, …). */
  error: string | null;
}

export interface LinkedFolderInfo {
  id: string;
  path: string;
  added_at: string;
  file_count: number;
  last_sync: string | null;
}

export interface SyncFolderResponse {
  message: string;
  folder_path?: string | null;
  files: string[];
  new_files: number;
  modified_files: number;
  file_count: number;
  task_id: string | null;
}

export async function probeLinkedFolder(payload: {
  folderPath: string;
  provider: string;
}): Promise<LinkedFolderProbe> {
  const res = await apiFetch(apiUrl("/api/knowledge-bases/probe-folder"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      folder_path: payload.folderPath,
      rag_provider: payload.provider,
    }),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to inspect folder"));
  }
  return (await res.json()) as LinkedFolderProbe;
}

export async function connectLinkedFolder(payload: {
  name: string;
  folderPath: string;
  provider: string;
}): Promise<{
  status: string;
  name: string;
  external_path: string;
  rag_provider: string;
  warnings: string[];
}> {
  const res = await apiFetch(apiUrl("/api/knowledge-bases/connect-folder"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: payload.name,
      folder_path: payload.folderPath,
      rag_provider: payload.provider,
    }),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to link folder"));
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as {
    status: string;
    name: string;
    external_path: string;
    rag_provider: string;
    warnings: string[];
  };
}

// ── Linked document folders ──────────────────────────────────────────

export async function listLinkedFolders(
  kbName: string,
  options?: { signal?: AbortSignal },
): Promise<LinkedFolderInfo[]> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/linked-folders`),
    { signal: options?.signal },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(
        res,
        `Failed to list linked folders (${res.status})`,
      ),
    );
  }
  return (await res.json()) as LinkedFolderInfo[];
}

export async function linkFolder(
  kbName: string,
  folderPath: string,
): Promise<LinkedFolderInfo> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/link-folder`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder_path: folderPath }),
    },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to link folder (${res.status})`),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as LinkedFolderInfo;
}

export async function unlinkFolder(
  kbName: string,
  folderId: string,
): Promise<void> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/linked-folders/${encodeURIComponent(folderId)}`,
    ),
    { method: "DELETE" },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to unlink folder (${res.status})`),
    );
  }
  invalidateKnowledgeCaches();
}

export async function syncLinkedFolder(
  kbName: string,
  folderId: string,
): Promise<SyncFolderResponse> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/sync-folder/${encodeURIComponent(folderId)}`,
    ),
    { method: "POST" },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to sync linked folder (${res.status})`),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as SyncFolderResponse;
}

export async function uploadKnowledgeBaseFiles(
  name: string,
  files: File[],
  options?: { provider?: string; destSubdir?: string },
): Promise<KnowledgeTaskResponse> {
  const form = new FormData();
  appendFilesWithPaths(form, files);
  if (options?.provider) form.append("rag_provider", options.provider);
  // Places the batch under an existing KB folder. A folder pick reports paths
  // relative to the chosen directory, so its ancestors are not in the payload
  // — this is how the caller says where the subtree belongs (#866).
  if (options?.destSubdir) form.append("dest_subdir", options.destSubdir);

  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(name)}/upload`),
    {
      method: "POST",
      body: form,
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to upload files"));
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as KnowledgeTaskResponse;
}

export async function createKbFolder(
  name: string,
  path: string,
): Promise<void> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(name)}/folders`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to create folder"));
  }
  invalidateKnowledgeCaches();
}

export async function moveKbFile(
  name: string,
  source: string,
  destFolder: string,
): Promise<void> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(name)}/files/move`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source, dest_folder: destFolder }),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to move file"));
  }
  invalidateKnowledgeCaches();
}

export async function updateKbFileRole(
  name: string,
  filename: string,
  docRole: KbDocRole,
): Promise<UpdateKbFileRoleResponse> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(name)}/files/role`),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename, doc_role: docRole }),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to update file role"));
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as UpdateKbFileRoleResponse;
}

/**
 * Delete a single raw document from a KB. Works even while the KB is in an
 * error state, so an unparseable file can be dropped without rebuilding the
 * whole base. `was_indexed` signals whether a re-index is needed to purge the
 * file's vectors from retrieval.
 */
export async function deleteKbFile(
  name: string,
  filename: string,
): Promise<{ was_indexed: boolean }> {
  const res = await apiFetch(apiUrl(knowledgeBaseFilePath(name, filename)), {
    method: "DELETE",
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to delete file"));
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as { was_indexed: boolean };
}

export async function setDefaultKnowledgeBase(name: string): Promise<void> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/default/${encodeURIComponent(name)}`),
    {
      method: "PUT",
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "Failed to set default"));
  }
  invalidateKnowledgeCaches();
}

export async function reindexKnowledgeBase(
  name: string,
  configFingerprint?: string,
  embeddingModel?: EmbeddingModelSelection,
): Promise<KnowledgeTaskResponse> {
  const request: RequestInit = { method: "POST" };
  if (configFingerprint || embeddingModel) {
    const form = new FormData();
    if (configFingerprint) form.append("config_fingerprint", configFingerprint);
    if (embeddingModel)
      form.append("embedding_model", JSON.stringify(embeddingModel));
    request.body = form;
  }
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(name)}/reindex`),
    request,
  );
  if (!res.ok) {
    const detail = await readErrorDetail(
      res,
      `Re-index failed (${res.status})`,
    );
    throw new Error(
      withDockerUpgradeHint(detail, res.status, "Knowledge re-index"),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as KnowledgeTaskResponse;
}

export async function retryKnowledgeBase(
  name: string,
): Promise<KnowledgeTaskResponse> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(name)}/retry`),
    {
      method: "POST",
    },
  );
  if (!res.ok) {
    const detail = await readErrorDetail(res, `Retry failed (${res.status})`);
    throw new Error(
      withDockerUpgradeHint(detail, res.status, "Knowledge retry"),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as KnowledgeTaskResponse;
}

/**
 * Deletes by name in the body, not in the path.
 *
 * A name registered before the `register_*` methods validated one can contain
 * a `/`. uvicorn decodes `%2F` back to a separator before routing, so the
 * path route cannot match such a name and answers 404 — leaving a KB that is
 * listed but not removable from the UI. A body has no such limit, so this is
 * the one delete that reaches every registered entry.
 */
export async function deleteKnowledgeBase(name: string): Promise<void> {
  const res = await apiFetch(apiUrl(`/api/knowledge-bases/delete`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Delete failed (${res.status})`),
    );
  }
  invalidateKnowledgeCaches();
}

// ── GitHub sources ───────────────────────────────────────────────────

export interface GitHubSource {
  id: string;
  repo: string;
  branch: string;
  path: string;
  glob: string;
  enabled: boolean;
  last_synced_sha: string;
  last_synced_at: string;
  last_sync_status: string;
  last_sync_error: string | null;
  files_synced: number;
  added_at: string;
}

export interface AddGitHubSourcePayload {
  repo: string;
  branch?: string;
  path?: string;
  glob?: string;
}

export interface GitHubSyncResult {
  source_id: string;
  repo: string;
  ok: boolean;
  skipped: boolean;
  files_added: number;
  files_updated: number;
  files_removed: number;
  error: string | null;
}

export async function listGitHubSources(
  kbName: string,
): Promise<GitHubSource[]> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/github-sources`),
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(
        res,
        `Failed to list GitHub sources (${res.status})`,
      ),
    );
  }
  return (await res.json()) as GitHubSource[];
}

export async function addGitHubSource(
  kbName: string,
  payload: AddGitHubSourcePayload,
): Promise<GitHubSource> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/github-source`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        repo: payload.repo,
        branch: payload.branch ?? "main",
        path: payload.path ?? "",
        glob: payload.glob ?? "*.md",
      }),
    },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to add GitHub source (${res.status})`),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as GitHubSource;
}

export async function removeGitHubSource(
  kbName: string,
  sourceId: string,
): Promise<void> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/github-source/${encodeURIComponent(sourceId)}`,
    ),
    { method: "DELETE" },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(
        res,
        `Failed to remove GitHub source (${res.status})`,
      ),
    );
  }
  invalidateKnowledgeCaches();
}

export async function syncGitHubSources(
  kbName: string,
): Promise<GitHubSyncResult[]> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/sync-github`),
    { method: "POST" },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `GitHub sync failed (${res.status})`),
    );
  }
  const body = await res.json();
  return (body.results ?? []) as GitHubSyncResult[];
}

// ── Web sources ──────────────────────────────────────────────────────

export interface BilingualPairing {
  pairing_id: string;
  source_url: string;
  target_url: string;
  source_file: string;
  target_file: string;
  source_lang: string;
  target_lang: string;
  pairing_method: string;
  updated_at?: number;
}

export interface WebSource {
  id: string;
  url: string;
  max_depth: number;
  max_pages: number;
  enabled: boolean;
  auto_sync_enabled: boolean;
  sync_interval_hours: number;
  page_count: number;
  last_synced_at: string;
  last_sync_status: string;
  last_sync_error: string | null;
  added_at: string;
  bilingual_pairings?: BilingualPairing[];
}

export interface AddWebSourcePayload {
  url: string;
  max_depth?: number;
  max_pages?: number;
}

export interface WebSyncSourceResult {
  source_id: string;
  url: string;
  ok: boolean;
  page_count: number;
  pages_added: number;
  pages_updated: number;
  pages_removed: number;
  pages_unchanged: number;
  error: string | null;
}

export interface WebSyncResult {
  ok: boolean;
  message: string;
  results: WebSyncSourceResult[];
}

export interface WebSourceSyncJob {
  owner_id: string;
  kb_name: string;
  source_id: string;
  state: string;
  next_run_at: number;
  last_run_at?: number | null;
  attempt: number;
  error?: string | null;
  cancel_requested: boolean;
}

export interface WebSourceSchedulePayload {
  auto_sync_enabled: boolean;
  sync_interval_hours: number;
}

export async function listWebSources(
  kbName: string,
  options?: { signal?: AbortSignal },
): Promise<WebSource[]> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/web-sources`),
    { signal: options?.signal },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to list web sources (${res.status})`),
    );
  }
  return (await res.json()) as WebSource[];
}

export async function listWebSourcePairings(
  kbName: string,
  sourceId: string,
  options?: { signal?: AbortSignal },
): Promise<BilingualPairing[]> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/web-source/${encodeURIComponent(sourceId)}/pairings`,
    ),
    { signal: options?.signal },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(
        res,
        `Failed to list web source pairings (${res.status})`,
      ),
    );
  }
  return (await res.json()) as BilingualPairing[];
}

export async function addWebSource(
  kbName: string,
  payload: AddWebSourcePayload,
): Promise<WebSource> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/web-source`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: payload.url,
        max_depth: payload.max_depth ?? 3,
        max_pages: payload.max_pages ?? 200,
      }),
    },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to add web source (${res.status})`),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as WebSource;
}

export async function removeWebSource(
  kbName: string,
  sourceId: string,
): Promise<void> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/web-source/${encodeURIComponent(sourceId)}`,
    ),
    { method: "DELETE" },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to remove web source (${res.status})`),
    );
  }
  invalidateKnowledgeCaches();
}

export async function listWebSourceSyncJobs(
  kbName: string,
  options?: { signal?: AbortSignal },
): Promise<WebSourceSyncJob[]> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/web-source-sync`,
    ),
    { signal: options?.signal },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to list sync jobs (${res.status})`),
    );
  }
  return (await res.json()) as WebSourceSyncJob[];
}

export async function updateWebSourceSchedule(
  kbName: string,
  sourceId: string,
  payload: WebSourceSchedulePayload,
): Promise<WebSource> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/web-source/${encodeURIComponent(sourceId)}/schedule`,
    ),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to update sync schedule (${res.status})`),
    );
  }
  invalidateKnowledgeCaches();
  return (await res.json()) as WebSource;
}

export async function cancelWebSourceSync(
  kbName: string,
  sourceId: string,
): Promise<void> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/web-source/${encodeURIComponent(sourceId)}/cancel`,
    ),
    { method: "POST" },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to cancel sync (${res.status})`),
    );
  }
}

export async function retryWebSourceSync(
  kbName: string,
  sourceId: string,
): Promise<void> {
  const res = await apiFetch(
    apiUrl(
      `/api/knowledge-bases/${encodeURIComponent(kbName)}/web-source/${encodeURIComponent(sourceId)}/retry`,
    ),
    { method: "POST" },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Failed to retry sync (${res.status})`),
    );
  }
}

export async function syncWebSources(kbName: string): Promise<WebSyncResult> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/sync-web`),
    {
      method: "POST",
    },
  );
  if (!res.ok) {
    throw new Error(
      await readErrorDetail(res, `Web sync failed (${res.status})`),
    );
  }
  return (await res.json()) as WebSyncResult;
}
