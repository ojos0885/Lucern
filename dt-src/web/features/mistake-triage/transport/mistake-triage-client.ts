import { apiRequest } from "@/shared/api/typed-client";

export type MistakeReasonDim =
  | "formula_theorem_gap"
  | "reasoning_derail_step_k"
  | "calculation_slip";

export type TasteVerdict = "gem" | "awkward";

export type WebAiRelayStrategy =
  | "hint_first"
  | "full_analysis"
  | "mistake_diagnosis";

export type WebAiRelayParseMode =
  | "json"
  | "qa_cards"
  | "markdown_sections"
  | "plain_text";

export interface MistakeTriageRequestOptions {
  signal?: AbortSignal;
  workspaceId?: string;
}

export interface MistakeTriageUpsertPayload {
  reason_dim: MistakeReasonDim;
  derail_step_k?: number | null;
  note_short?: string;
  artifact_id?: string;
  chapter_key?: string;
  anchor_id?: string;
}

export interface MistakeTriageUpsertResponse {
  tag_id: string;
  entry_id: number;
  kc_id: string;
  material_id: string;
  chapter_key: string;
  reason_dim: MistakeReasonDim;
  derail_step_k: number | null;
  note_short: string;
  anchor_id: string;
  wiki_synced_at: number;
  compiled_pages: string[];
  mutates_verified_mastered: false;
  mutates_fsrs: false;
}

export interface MistakesIndexAnchorSummary {
  schema_version: 1;
  anchor_id: string;
  content_workspace_id: string;
  reading_collection_id: string;
  material_id: string;
  sha256: string;
  page_1based: number;
  bbox_norm: [number, number, number, number] | null;
  quote_hash?: string;
  fallback_quote: string;
  source_kind: string;
}

export interface MistakesIndexSubjectBucket {
  subject_id: string;
  label: string;
  count: number;
}

export interface MistakesIndexChapterBucket {
  chapter_key: string;
  count: number;
}

export interface MistakesIndexMaterialBucket {
  material_id: string;
  material_title: string;
  count: number;
  chapters: MistakesIndexChapterBucket[];
}

export interface MistakesIndexItem {
  entry_id: number;
  question: string;
  correct_answer: string;
  user_answer: string;
  explanation: string;
  subject_id: string;
  kc_id: string;
  kc_label: string;
  material_id: string;
  material_title: string;
  chapter_key: string;
  page_1based: number | null;
  anchor_id: string;
  anchor: MistakesIndexAnchorSummary | null;
  wiki_page_key: string;
  reason_dim: MistakeReasonDim | "";
  derail_step_k: number | null;
  note_short: string;
  confidence: number | null;
  high_confidence_blindspot: boolean;
  updated_at: number;
}

export interface MistakesIndexQuery {
  subject_id?: string;
  material_id?: string;
  chapter_key?: string;
  reason_dim?: "" | MistakeReasonDim;
  high_confidence_only?: boolean;
  limit?: number;
}

export interface MistakesIndexResponse {
  total: number;
  untagged_count: number;
  dim_counts: Record<string, number>;
  subjects: MistakesIndexSubjectBucket[];
  materials: MistakesIndexMaterialBucket[];
  items: MistakesIndexItem[];
}

export interface TasteFeedbackUpsertPayload {
  entry_id?: number | null;
  question_id?: string;
  question_text?: string;
  subject_id?: string;
  kc_id?: string;
  verdict: TasteVerdict;
  reason_code?: string;
}

export interface TasteFeedbackUpsertResponse {
  feedback_id: string;
  problem_hash: string;
  subject_id: string;
  kc_id: string;
  verdict: TasteVerdict;
  reason_code: string;
  date_bucket: string;
  updated_at: number;
}

export interface TasteFeedbackExportRecord {
  problem_hash: string;
  subject_id: string;
  kc_id: string;
  verdict: TasteVerdict;
  reason_code: string;
  date_bucket: string;
}

export interface TasteFeedbackExportQuery {
  verdict?: "" | TasteVerdict;
  subject_id?: string;
}

export interface TasteFeedbackExportResponse {
  jsonl: string;
  records: TasteFeedbackExportRecord[];
  total_count: number;
  gem_count: number;
  awkward_count: number;
  pii_stripped: true;
  schema_fields: string[];
}

export interface PreReviewPitfallCardPayload {
  finding_id: string;
  page_key: string;
  atlas_kc_id: string;
  kc_title: string;
  severity: string;
  summary: string;
  preview: string;
  retrievability: number | null;
  top_reason_dim: string;
  updated_at: number;
}

export interface WikiLintFindingUpdateResponse {
  finding_id: string;
  status: string;
  updated_at?: number;
}

export interface WebAiRelayPromptPayload {
  entry_id?: number | null;
  kc_id?: string;
  material_id?: string;
  locator?: number | null;
  strategy?: WebAiRelayStrategy;
  question?: string;
  user_answer?: string;
  language?: "zh" | "en";
}

export interface WebAiRelayPromptResponse {
  strategy: WebAiRelayStrategy;
  prompt_text: string;
  prompt_digest: string;
  target_page_key: string;
  suggested_providers: string[];
}

export interface WebAiRelayImportPayload {
  raw_reply: string;
  prompt_digest?: string;
  strategy?: WebAiRelayStrategy;
  entry_id?: number | null;
  kc_id?: string;
  material_id?: string;
  locator?: number | null;
  apply_to_wiki?: boolean;
  apply_to_mistake?: boolean;
  stage_flashcard?: boolean;
}

export interface WebAiRelayImportResponse {
  relay_id: string;
  injection_blocked: boolean;
  blocked_reason: string;
  dropped_urls: string[];
  parse_mode: WebAiRelayParseMode;
  summary_markdown: string;
  parsed_cards_count: number;
  wiki_ingest_id: string;
  target_page_key: string;
  applied_to_mistake: boolean;
  staged_card_ids: string[];
  paper_guard_applied: boolean;
  mutates_verified_mastered: false;
  mutates_fsrs: false;
}

type UntypedTriageRequest = <T = unknown>(
  method: "get" | "post" | "put" | "patch",
  route: string,
  options?: {
    path?: Record<string, string | number>;
    query?: Record<string, string | number | boolean | undefined>;
    body?: unknown;
    signal?: AbortSignal;
    workspaceId?: string;
  },
) => Promise<T>;

const requestTriageApi = apiRequest as unknown as UntypedTriageRequest;

export async function upsertMistakeTriage(
  entryId: number,
  payload: MistakeTriageUpsertPayload,
  options?: MistakeTriageRequestOptions,
): Promise<MistakeTriageUpsertResponse> {
  return requestTriageApi<MistakeTriageUpsertResponse>(
    "post",
    "/api/question-notebook/entries/{entry_id}/triage",
    {
      path: { entry_id: entryId },
      body: {
        reason_dim: payload.reason_dim,
        derail_step_k: payload.derail_step_k ?? null,
        note_short: (payload.note_short ?? "").slice(0, 240),
        artifact_id: payload.artifact_id ?? "",
        chapter_key: payload.chapter_key ?? "",
        anchor_id: payload.anchor_id ?? "",
      },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function fetchMistakesIndex(
  params: MistakesIndexQuery = {},
  options?: MistakeTriageRequestOptions,
): Promise<MistakesIndexResponse> {
  const query: Record<string, string | number | boolean | undefined> = {};
  if (params.subject_id) query.subject_id = params.subject_id;
  if (params.material_id) query.material_id = params.material_id;
  if (params.chapter_key) query.chapter_key = params.chapter_key;
  if (params.reason_dim) query.reason_dim = params.reason_dim;
  if (params.high_confidence_only) query.high_confidence_only = true;
  if (typeof params.limit === "number") query.limit = params.limit;

  return requestTriageApi<MistakesIndexResponse>(
    "get",
    "/api/question-notebook/mistakes/index",
    {
      query: Object.keys(query).length > 0 ? query : undefined,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function upsertTasteFeedback(
  payload: TasteFeedbackUpsertPayload,
  options?: MistakeTriageRequestOptions,
): Promise<TasteFeedbackUpsertResponse> {
  return requestTriageApi<TasteFeedbackUpsertResponse>(
    "put",
    "/api/question-notebook/taste-feedback",
    {
      body: {
        entry_id: payload.entry_id ?? null,
        question_id: payload.question_id ?? "",
        question_text: payload.question_text ?? "",
        subject_id: payload.subject_id ?? "",
        kc_id: payload.kc_id ?? "",
        verdict: payload.verdict,
        reason_code: payload.reason_code ?? "",
      },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function exportTasteFeedback(
  params: TasteFeedbackExportQuery = {},
  options?: MistakeTriageRequestOptions,
): Promise<TasteFeedbackExportResponse> {
  const query: Record<string, string | number | boolean | undefined> = {};
  if (params.verdict) query.verdict = params.verdict;
  if (params.subject_id) query.subject_id = params.subject_id;

  return requestTriageApi<TasteFeedbackExportResponse>(
    "get",
    "/api/question-notebook/taste-feedback/export",
    {
      query: Object.keys(query).length > 0 ? query : undefined,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function acknowledgePreReviewPitfall(
  findingId: string,
  status: "acknowledged" | "dismissed" = "acknowledged",
  options?: MistakeTriageRequestOptions,
): Promise<WikiLintFindingUpdateResponse> {
  return requestTriageApi<WikiLintFindingUpdateResponse>(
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

export async function buildWebAiRelayPrompt(
  payload: WebAiRelayPromptPayload,
  options?: MistakeTriageRequestOptions,
): Promise<WebAiRelayPromptResponse> {
  return requestTriageApi<WebAiRelayPromptResponse>(
    "post",
    "/api/wiki/web-ai-relay/prompt",
    {
      body: {
        entry_id: payload.entry_id ?? null,
        kc_id: payload.kc_id ?? "",
        material_id: payload.material_id ?? "",
        locator: payload.locator ?? null,
        strategy: payload.strategy ?? "hint_first",
        question: payload.question ?? "",
        user_answer: payload.user_answer ?? "",
        language: payload.language ?? "zh",
      },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function importWebAiRelayReply(
  payload: WebAiRelayImportPayload,
  options?: MistakeTriageRequestOptions,
): Promise<WebAiRelayImportResponse> {
  return requestTriageApi<WebAiRelayImportResponse>(
    "post",
    "/api/wiki/web-ai-relay/import",
    {
      body: {
        raw_reply: payload.raw_reply,
        prompt_digest: payload.prompt_digest ?? "",
        strategy: payload.strategy ?? "hint_first",
        entry_id: payload.entry_id ?? null,
        kc_id: payload.kc_id ?? "",
        material_id: payload.material_id ?? "",
        locator: payload.locator ?? null,
        apply_to_wiki: payload.apply_to_wiki ?? true,
        apply_to_mistake: payload.apply_to_mistake ?? false,
        stage_flashcard: payload.stage_flashcard ?? false,
      },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}
