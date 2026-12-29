import { apiFetch, apiUpload, apiUrl } from "@/lib/api";
import { invalidateClientCache } from "@/lib/client-cache";
import { readOperationUsageReceipt, type OperationUsageReceipt } from "@/lib/operation-usage";
import { scopedUrl } from "@/lib/workspace-scope";
import { apiRequest, type ResponseData } from "@/shared/api/typed-client";

// ── Immersive reading (materials under data/user/workspace/reading) ──
//
// A *material* is a document the user reads in the reader pane. It is cut once
// into **units** and addressed by **locator** — a 1-indexed unit number that
// means page / chapter / slide / section depending on the source format. The
// unit word is carried on the material so the UI can say "page 12" or
// "chapter 3" without ever branching on the file type itself.

export type UnitKind = "page" | "chapter" | "slide" | "section" | "segment";
export type AnnotationKind = "highlight" | "underline" | "note" | "citation";
export type ExportFormat = "auto" | "pdf" | "markdown";
export type RenderMode = "text" | "pdf" | "epub" | "video" | "audio";
export type ContentFormat = "plain_text" | "web_markdown";

/** Palette offered by the annotation toolbar; mirrored server-side. */
export const ANNOTATION_COLORS = [
  "yellow",
  "green",
  "blue",
  "pink",
  "purple",
] as const;
export type AnnotationColor = (typeof ANNOTATION_COLORS)[number];

/**
 * Swatch for each highlight colour.
 *
 * Deliberately literal rather than themed: a highlight is content — it is
 * written into the exported PDF and has to look the same everywhere the
 * annotation is read back.
 */
export const ANNOTATION_SWATCH: Record<AnnotationColor, string> = {
  yellow: "#facd5a",
  green: "#8cdb94",
  blue: "#7ac0fa",
  pink: "#faa1c7",
  purple: "#c7aefa",
};

export interface MaterialInfo {
  material_id: string;
  filename: string;
  unit: UnitKind;
  unit_count: number;
  mime: string;
  title: string;
  byte_size: number;
  char_count: number;
  created_at: number;
  /** True when the original bytes can be rendered faithfully (PDF today). */
  has_raw_view: boolean;
  render_mode: RenderMode;
  extractor: string;
  content_format?: ContentFormat;
  source_type?: string;
  source_url?: string;
  revision?: number;
  annotation_count: number;
  /** Knowledge base whose raw source can render the original page. */
  knowledge_base?: string;
  /** R82-B1: Optional research paper classification & enriched metadata. */
  material_kind?: "general" | "paper";
  classification_source?: "auto" | "user";
  paper_meta?: Record<string, unknown>;
  /** 1-indexed PDF pages detected locally as sparse scans or garbled formulas. */
  needs_vision_ocr_pages?: number[];
  scan_empty_pages?: number[];
  garbled_text_pages?: number[];
  formula_review_pages?: number[];
}

export interface OutlineRow {
  locator: number;
  title: string;
  level: number;
  synthesised: boolean;
  source_href?: string;
  source_anchor?: string;
}

export interface MaterialDetail extends MaterialInfo {
  outline: OutlineRow[];
  outline_text: string;
  unit_refs: UnitReference[];
  /** Embedded PDF /PageLabels indexed by 1-based physical page, when present. */
  page_labels?: string[];
  /** Count of persisted Smart TOC hints waiting for body-page offset calibration. */
  uncalibrated_toc_count?: number;
  can_refresh_text_toc?: boolean;
}

export interface UnitReference {
  locator: number;
  source_href: string;
  title: string;
}

/**
 * A rectangle normalised to its unit box: 0..1, origin top-left, y downwards.
 *
 * Normalised because the reader re-renders at whatever zoom and width the pane
 * happens to have; storing pixels would pin a highlight to one viewport. The
 * same space is what the PDF export expects, so no second transform is needed
 * on the way out.
 */
export type NormalisedRect = [number, number, number, number];

export type ReadingTextSelector =
  | {
      type: "TextQuoteSelector";
      exact: string;
      prefix?: string;
      suffix?: string;
    }
  | {
      type: "TextPositionSelector";
      start: number;
      end: number;
    };

export interface AnnotationItem {
  annotation_id: string;
  locator: number;
  material_revision?: number;
  kind: AnnotationKind;
  color: string;
  quote: string;
  note: string;
  rects: NormalisedRect[];
  source_anchor: string;
  selectors?: ReadingTextSelector[];
  /**
   * Selector validity against the current content revision. Backend revision
   * migration marks rows "unresolved" or "ambiguous" when the stored quote
   * no longer identifies exactly one passage in the new text.
   */
  resolution?: "resolved" | "unresolved" | "ambiguous";
  /** "user" or "assistant" — the model can annotate too. */
  author: string;
  created_at: number;
  updated_at: number;
}

export interface AnnotationDraft {
  annotation_id?: string;
  locator: number;
  kind?: AnnotationKind;
  color?: string;
  quote?: string;
  note?: string;
  rects?: NormalisedRect[];
  source_anchor?: string;
  selectors?: ReadingTextSelector[];
}

export interface ReadingPosition {
  locator: number;
  source_anchor: string;
  percentage: number;
  updated_at: number;
}

export function parseReadingPosition(payload: unknown): ReadingPosition {
  if (!payload || typeof payload !== "object") {
    throw new Error("Invalid reading position response");
  }
  const position = payload as Record<string, unknown>;
  if (
    typeof position.locator !== "number" ||
    !Number.isFinite(position.locator) ||
    position.locator < 1 ||
    typeof position.source_anchor !== "string" ||
    typeof position.percentage !== "number" ||
    !Number.isFinite(position.percentage) ||
    typeof position.updated_at !== "number" ||
    !Number.isFinite(position.updated_at)
  ) {
    throw new Error("Invalid reading position response");
  }
  return position as unknown as ReadingPosition;
}

/**
 * A place the reader chose to keep, as opposed to the position above — which
 * is the single automatic "where I got to", overwritten on every move. These
 * are deliberate and plural, and each has its own id.
 */
export interface ReadingBookmark {
  bookmark_id: string;
  locator: number;
  label: string;
  source_anchor: string;
  created_at: number;
}

export interface SupportedFormats {
  extensions: string[];
  max_bytes: number;
  raw_view_extensions: string[];
}

export interface ReadingExtensionAction {
  id: string;
  label: string;
  trigger: "toolbar";
  requires: Array<"selection" | "visible_text">;
}

export interface ReadingExtensionManifest {
  id: string;
  version: string;
  name: string;
  protocol_version: "1";
  actions: ReadingExtensionAction[];
  result_types: Array<"card" | "quiz" | "feedback" | "browser_speech">;
}

export interface ReadingExtensionResult {
  type: "card" | "quiz" | "feedback" | "browser_speech";
  title: string;
  message: string;
  payload: Record<string, unknown>;
  usage_receipt?: OperationUsageReceipt;
}

export class ReadingApiError extends Error {
  constructor(
    message: string,
    public readonly usageReceipt?: OperationUsageReceipt,
    public readonly status?: number,
  ) {
    super(message);
    this.name = "ReadingApiError";
  }
}

const BASE = "/api/reading";

/** Surface the server's own message — it explains what the user can do next. */
async function unwrap<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;
  let detail = `Request failed: ${response.status}`;
  let receipt: OperationUsageReceipt | undefined;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body?.detail === "string" && body.detail) detail = body.detail;
    else if (
      typeof body?.detail === "object" &&
      body.detail !== null &&
      "message" in body.detail
    ) {
      detail = String((body.detail as { message: unknown }).message);
      receipt = readOperationUsageReceipt((body.detail as { usage_receipt?: unknown }).usage_receipt);
    }
  } catch {
    // Non-JSON error body (a proxy page, say) — keep the status line.
  }
  throw new ReadingApiError(detail, receipt, response.status);
}

export async function getSupportedFormats(): Promise<SupportedFormats> {
  return unwrap(await apiFetch(apiUrl(`${BASE}/supported-formats`)));
}

export async function listMaterials(): Promise<MaterialInfo[]> {
  return unwrap(
    await apiFetch(apiUrl(`${BASE}/materials`), { cache: "no-store" }),
  );
}

export async function uploadMaterial(
  file: File,
  options?: {
    reuse?: boolean;
    materialKind?: "auto" | "general" | "paper";
    onProgress?: (percent: number) => void;
    signal?: AbortSignal;
  },
): Promise<MaterialDetail> {
  const form = new FormData();
  form.append("file", file, file.name);
  // reuse=false asks the server to mint a separate material for content it
  // already holds, so a second copy carries its own annotations instead of
  // silently collapsing onto the first upload.
  const params = new URLSearchParams();
  if (options?.reuse === false) params.set("reuse", "false");
  if (options?.materialKind === "general" || options?.materialKind === "paper") {
    params.set("material_kind", options.materialKind);
  }
  const query = params.size ? `?${params.toString()}` : "";
  const url = apiUrl(BASE + "/materials" + query);
  if (options?.onProgress) {
    const response = await apiUpload(url, form, options.onProgress, options.signal);
    return unwrap(response);
  }
  return unwrap(
    await apiFetch(url, {
      method: "POST",
      signal: options?.signal,
      body: form,
    }),
  );
}

export async function getMaterial(materialId: string): Promise<MaterialDetail> {
  return unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}`), {
      cache: "no-store",
    }),
  );
}

export async function deleteMaterial(materialId: string): Promise<void> {
  await unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}`), {
      method: "DELETE",
    }),
  );
}

export async function getUnitText(
  materialId: string,
  locator: number,
  signal?: AbortSignal,
): Promise<{ locator: number; unit: UnitKind; text: string }> {
  return unwrap(
    await apiFetch(scopedUrl(`${BASE}/materials/${encodeURIComponent(materialId)}/units/${locator}`), {
      signal,
      cache: "no-store",
    }),
  );
}

export type MaterialSearchResponse = ResponseData<
  "get",
  "/api/reading/materials/{material_id}/search"
>;
export type MaterialSearchHit = MaterialSearchResponse["hits"][number];

export async function searchMaterialText(
  materialId: string,
  query: string,
  limit = 200,
): Promise<MaterialSearchResponse> {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  return unwrap(
    await apiFetch(
      apiUrl(`${BASE}/materials/${encodeURIComponent(materialId)}/search?${params.toString()}`),
      { cache: "no-store" },
    ),
  );
}

export interface MaterialMediaItem {
  name: string;
  locator: number;
  mime: string;
  bytes: number;
}

/** Embedded images (DOCX/PPTX) with the locator each belongs to. */
export async function getMaterialMedia(
  materialId: string,
): Promise<MaterialMediaItem[]> {
  const payload: unknown = await unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}/media`), {
      cache: "no-store",
    }),
  );
  if (!Array.isArray(payload)) return [];
  return payload.filter(
    (row): row is MaterialMediaItem =>
      Boolean(row) &&
      typeof row === "object" &&
      typeof (row as MaterialMediaItem).name === "string" &&
      Number.isFinite((row as MaterialMediaItem).locator),
  );
}

/** Public URL for one stored embedded image. */
export function materialMediaUrl(materialId: string, name: string): string {
  return apiUrl(
    `${BASE}/materials/${encodeURIComponent(materialId)}/media/${encodeURIComponent(name)}`,
  );
}

export interface ReadingTranscript {
  material_id: string;
  revision: number;
  unit_count: number;
  truncated: boolean;
  segments: {
    locator: number;
    text: string;
    title: string;
    source_href: string;
  }[];
}

export interface ReadingTranscriptPage {
  material_id: string;
  revision: number;
  unit_count: number;
  first_locator: number;
  next_locator: number | null;
  segments: ReadingTranscript["segments"];
}

/**
 * Every transcript segment of a timed material in one round trip.
 *
 * Segments follow the speaker's sentences, so a lecture has hundreds of them —
 * one request each would be hundreds of requests to draw a single panel.
 */
export async function getReadingTranscript(
  materialId: string,
  options?: { signal?: AbortSignal },
): Promise<ReadingTranscript> {
  return unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}/transcript`), {
      cache: "no-store",
      signal: options?.signal,
    }),
  );
}

/**
 * Fetch one revision-bound transcript page (`GET /materials/{id}/revisions/{revision}/transcript`).
 * Throws ReadingApiError with status=409 when a subtitle correction advances the revision.
 */
export async function getReadingTranscriptPage(
  materialId: string,
  revision: number,
  options?: { first?: number; limit?: number; signal?: AbortSignal; workspaceId?: string },
): Promise<ReadingTranscriptPage> {
  const first = Math.max(1, options?.first ?? 1);
  const limit = Math.min(500, Math.max(1, options?.limit ?? 200));
  const query = new URLSearchParams({
    first: String(first),
    limit: String(limit),
  });
  return unwrap(
    await apiFetch(
      scopedUrl(
        `${BASE}/materials/${encodeURIComponent(materialId)}/revisions/${revision}/transcript?${query}`,
        options?.workspaceId,
      ),
      {
        cache: "no-store",
        signal: options?.signal,
      },
    ),
  );
}

export async function listReadingExtensions(): Promise<
  ReadingExtensionManifest[]
> {
  const payload: unknown = await unwrap(
    await apiFetch(apiUrl(`${BASE}/extensions`), { cache: "no-store" }),
  );
  if (!Array.isArray(payload)) return [];
  return payload.filter(
    (row): row is ReadingExtensionManifest =>
      Boolean(row) &&
      typeof row === "object" &&
      typeof (row as ReadingExtensionManifest).id === "string" &&
      Array.isArray((row as ReadingExtensionManifest).actions),
  );
}

export async function runReadingExtension(
  materialId: string,
  extensionId: string,
  action: string,
  context: {
    locator: number;
    selection?: string;
    locale?: string;
    session_id?: string;
  },
  signal?: AbortSignal,
): Promise<ReadingExtensionResult> {
  // apiFetch defers timeout ownership to callers that pass a signal.
  const deadline = extensionId === "read_aloud" ? AbortSignal.timeout(8_000) : undefined;
  return unwrap(
    await apiFetch(
      apiUrl(
        `${BASE}/materials/${materialId}/extensions/${extensionId}/actions/${action}`,
      ),
      {
        method: "POST",
        signal: deadline && signal ? AbortSignal.any([signal, deadline]) : deadline ?? signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(context),
      },
    ),
  );
}

/**
 * Fetch natural speech for a stored reading unit.
 *
 * The request deliberately carries no text: the server re-reads the material
 * unit and is the only side that can decide what restricted learners may hear.
 */
export async function readReadingAloudAudio(
  materialId: string,
  context: { locator: number },
  signal?: AbortSignal,
): Promise<Blob> {
  const response = await apiFetch(
    apiUrl(`${BASE}/materials/${materialId}/read-aloud`),
    {
      method: "POST",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(context),
    },
  );
  if (response.ok) return response.blob();

  let detail = `Request failed: ${response.status}`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body?.detail === "string" && body.detail) detail = body.detail;
    else if (typeof body?.detail === "object" && body.detail !== null && "message" in body.detail) {
      detail = String((body.detail as { message: unknown }).message);
    }
  } catch {
    // Binary and proxy error bodies both fall back to the status message.
  }
  throw new Error(detail);
}

export interface ReadingQuizAnswer {
  question_id: string;
  selected_index: number;
}

export interface ReadingQuizAnswerVerdict {
  entry_id?: number | null;
  question_id: string;
  is_correct: boolean;
  result: "correct" | "incorrect" | "partial" | "ungraded";
}

export interface ReadingQuizReward {
  locator: number;
  stars: number;
  updated_at: number;
  awarded: boolean;
}

/**
 * Persist a reading Focus-Check on the server.
 *
 * The browser sends only the chosen index and shows the server's verdict
 * after the answer has been saved successfully.
 */
export interface ReadingQuizSummary {
  locator: number;
  attempted: number;
  correct: number;
  needs_review: boolean;
}

export async function submitReadingQuizAnswers(
  materialId: string,
  payload: {
    locator: number;
    source_anchor?: string;
    section_title?: string;
    session_id?: string;
    turn_id?: string;
    submission_id?: string;
    answers: ReadingQuizAnswer[];
  },
): Promise<{
  answers: ReadingQuizAnswerVerdict[];
  reward?: ReadingQuizReward;
  quiz_summary?: ReadingQuizSummary;
  grading_method?: string;
  generation_usage_receipts?: OperationUsageReceipt[];
}> {
  const data = await unwrap<{
    answers?: ReadingQuizAnswerVerdict[];
    reward?: ReadingQuizReward;
    quiz_summary?: ReadingQuizSummary;
    grading_method?: string;
    generation_usage_receipts?: OperationUsageReceipt[];
  }>(
    await apiFetch(
      apiUrl(`${BASE}/materials/${materialId}/extensions/quiz/answers`),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          locator: payload.locator,
          source_anchor: payload.source_anchor || "",
          section_title: payload.section_title || "",
          session_id: payload.session_id || "",
          turn_id: payload.turn_id || "",
          submission_id: payload.submission_id || "",
          answers: payload.answers.map((row) => ({
            question_id: row.question_id,
            selected_index: row.selected_index,
          })),
        }),
      },
    ),
  );
  return {
    answers: data.answers ?? [],
    reward: data.reward,
    quiz_summary: data.quiz_summary,
    grading_method: data.grading_method,
    generation_usage_receipts: data.generation_usage_receipts,
  };
}

export async function listReadingQuizRewards(
  materialId: string,
): Promise<{ rewards: ReadingQuizReward[]; total_stars: number }> {
  return unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}/quiz/rewards`), {
      cache: "no-store",
    }),
  );
}

/** URL of the original bytes. Served with Range support so pdf.js can stream. */
export function rawMaterialUrl(materialId: string): string {
  return apiUrl(`${BASE}/materials/${materialId}/raw`);
}

export function renderMaterialUrl(materialId: string): string {
  return apiUrl(`${BASE}/materials/${materialId}/render`);
}

export async function getReadingPosition(
  materialId: string,
): Promise<ReadingPosition> {
  return parseReadingPosition(
    await unwrap(
      await apiFetch(apiUrl(`${BASE}/materials/${materialId}/position`), {
        cache: "no-store",
      }),
    ),
  );
}

/** The pages of the section a page sits in, read from the book's own header. */
export interface MaterialSectionSpan {
  start: number;
  end: number;
  label: string;
  method: string;
}

/**
 * Ask the server which section this page belongs to.
 *
 * A document with no usable table of contents (the MIT Strang book carries two
 * cover entries) still prints its section title in the running header, so the
 * server can name the span where the workspace alone could not. ``null`` means
 * the document did not say, and the caller keeps its narrower fallback.
 */
export async function getMaterialSectionSpan(
  materialId: string,
  locator: number,
  signal?: AbortSignal,
): Promise<MaterialSectionSpan | null> {
  const payload = await unwrap(
    await apiFetch(
      apiUrl(
        `${BASE}/materials/${materialId}/section-span?locator=${Math.max(1, Math.trunc(locator))}`,
      ),
      { cache: "no-store", signal },
    ),
  );
  const span = (payload as { span?: Record<string, unknown> | null })?.span;
  if (!span) return null;
  const start = Number(span.start);
  const end = Number(span.end);
  if (!Number.isFinite(start) || !Number.isFinite(end) || start < 1 || end < start) {
    return null;
  }
  return {
    start: Math.trunc(start),
    end: Math.trunc(end),
    label: typeof span.label === "string" ? span.label : "",
    method: typeof span.method === "string" ? span.method : "running_header",
  };
}

export async function saveReadingPosition(
  materialId: string,
  position: Pick<ReadingPosition, "locator" | "source_anchor"> & Partial<Pick<ReadingPosition, "percentage">>,
): Promise<ReadingPosition> {
  const saved = parseReadingPosition(
    await unwrap(
      await apiFetch(apiUrl(`${BASE}/materials/${materialId}/position`), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(position),
      }),
    ),
  );
  // Confirmed writes invalidate resume/history without polling on every page turn.
  invalidateClientCache("navigation:");
  return saved;
}

export async function listBookmarks(
  materialId: string,
): Promise<ReadingBookmark[]> {
  const data = await unwrap<{ bookmarks?: ReadingBookmark[] }>(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}/bookmarks`), {
      cache: "no-store",
    }),
  );
  return data.bookmarks ?? [];
}

/** Keep a place. Bookmarking an already-kept locator returns that bookmark. */
export async function addBookmark(
  materialId: string,
  locator: number,
  label = "",
): Promise<ReadingBookmark> {
  return unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}/bookmarks`), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ locator, label }),
    }),
  );
}

export async function deleteBookmark(
  materialId: string,
  bookmarkId: string,
): Promise<void> {
  await unwrap(
    await apiFetch(
      apiUrl(`${BASE}/materials/${materialId}/bookmarks/${bookmarkId}`),
      { method: "DELETE" },
    ),
  );
}

export async function listAnnotations(
  materialId: string,
): Promise<AnnotationItem[]> {
  return unwrap(
    await apiFetch(scopedUrl(`${BASE}/materials/${encodeURIComponent(materialId)}/annotations`), {
      cache: "no-store",
    }),
  );
}

export async function saveAnnotation(
  materialId: string,
  draft: AnnotationDraft,
): Promise<AnnotationItem> {
  return unwrap(
    await apiFetch(scopedUrl(`${BASE}/materials/${encodeURIComponent(materialId)}/annotations`), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(draft),
    }),
  );
}

export async function deleteAnnotation(
  materialId: string,
  annotationId: string,
): Promise<void> {
  await unwrap(
    await apiFetch(
      apiUrl(`${BASE}/materials/${materialId}/annotations/${annotationId}`),
      { method: "DELETE" },
    ),
  );
}

/**
 * Fetch the annotated export as a blob.
 *
 * Deliberately a fetch rather than a plain link: the download must carry the
 * session credentials `apiFetch` attaches, and a bare `<a href>` would not.
 */
export async function fetchExport(
  materialId: string,
  fmt: ExportFormat = "auto",
): Promise<{ blob: Blob; filename: string }> {
  const response = await apiFetch(
    apiUrl(`${BASE}/materials/${materialId}/export?fmt=${fmt}`),
  );
  if (!response.ok) {
    await unwrap(response);
    throw new Error(`Export failed: ${response.status}`);
  }
  return {
    blob: await response.blob(),
    filename: filenameFromDisposition(
      response.headers.get("content-disposition"),
    ),
  };
}

export interface ConceptMapNode {
  id: string;
  label: string;
  locator: number;
  level: number;
  parent_id: string;
  annotation_count: number;
  mistake_count: number;
  due_count?: number;
  avg_retrievability?: number | null;
  exam_retrievability?: number | null;
  at_risk_entry_ids?: number[];
  misconception_tags?: string[];
  occlusion_lapses?: number;
  heat_tier?: "critical" | "warning" | "mastered" | "unreviewed";
  summary: string;
  kc_tags: string[];
}

export interface ConceptMapEdge {
  source: string;
  target: string;
  relation: string;
}

export interface ConceptMapHeatmapSummary {
  critical_nodes: number;
  warning_nodes: number;
  mastered_nodes: number;
  unreviewed_nodes: number;
  occlusion_alert_nodes: number;
}

export interface ConceptMapExamRiskSummary {
  threshold: number;
  high_risk_nodes: number;
  warning_nodes: number;
  safe_nodes: number;
  at_risk_entry_count: number;
  at_risk_entry_ids: number[];
}

export interface MaterialConceptMap {
  material_id: string;
  title: string;
  unit: UnitKind;
  unit_count: number;
  mode: "outline" | "ai";
  has_ai_cache: boolean;
  exam_date?: string | null;
  exam_days_left?: number | null;
  exam_risk_summary?: ConceptMapExamRiskSummary | null;
  heatmap_summary?: ConceptMapHeatmapSummary;
  nodes: ConceptMapNode[];
  edges: ConceptMapEdge[];
  generated_at: number;
}

export async function exportMaterialConceptMap(
  materialId: string,
  fmt: "mermaid" | "markdown" | "obsidian_canvas",
  language = "zh",
  examDate?: string,
): Promise<{ material_id: string; format: string; filename: string; content: string }> {
  const qs = new URLSearchParams({ fmt, language });
  if (examDate?.trim()) qs.set("exam_date", examDate.trim());
  return unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}/concept-map/export?${qs.toString()}`), {
      cache: "no-store",
    }),
  );
}

export async function getMaterialConceptMap(
  materialId: string,
  options?: { mode?: "auto" | "outline" | "ai"; language?: string; examDate?: string },
): Promise<MaterialConceptMap> {
  const qs = new URLSearchParams({
    mode: options?.mode ?? "auto",
    language: options?.language ?? "zh",
  });
  if (options?.examDate?.trim()) {
    qs.set("exam_date", options.examDate.trim());
  }
  return unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}/concept-map?${qs.toString()}`), {
      cache: "no-store",
    }),
  );
}

export async function generateAiConceptMap(
  materialId: string,
  language = "zh",
): Promise<MaterialConceptMap> {
  return unwrap(
    await apiFetch(apiUrl(`${BASE}/materials/${materialId}/concept-map/ai`), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language }),
    }),
  );
}

/**
 * Parse a filename out of a Content-Disposition header.
 *
 * Prefers the RFC 5987 `filename*` form so non-ASCII titles (a Chinese paper,
 * say) keep their name instead of arriving as the stripped ASCII fallback.
 */
export function filenameFromDisposition(
  header: string | null,
  fallback = "export",
): string {
  if (!header) return fallback;
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (encoded?.[1]) {
    try {
      return decodeURIComponent(encoded[1].trim());
    } catch {
      // Malformed percent-encoding — fall through to the plain form.
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain?.[1]?.trim() || fallback;
}

export type PageBilingualResponse = ResponseData<
  "post",
  "/api/reading/materials/{material_id}/pages/{locator}/bilingual"
>;

export function fetchPageBilingual(
  materialId: string,
  locator: number,
  payload: {
    target_lang?: "zh" | "en";
    selection_text?: string;
    force?: boolean;
    cache_only?: boolean;
  } = {},
): Promise<PageBilingualResponse> {
  return apiRequest(
    "post",
    "/api/reading/materials/{material_id}/pages/{locator}/bilingual",
    { path: { material_id: materialId, locator }, body: payload },
  );
}
