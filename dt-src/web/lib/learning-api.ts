import type { LearningOrigin } from "@/lib/learning-library";
import type {
  PathKind,
  SourceSliceRef,
  StopLineSpec,
} from "@/features/pedagogy/model/stop-line";
import { apiRequest } from "@/shared/api/typed-client";
import i18n from "i18next";
import {
  completeBackgroundTask,
  registerBackgroundTask,
} from "@/lib/background-tasks";
import { masteryTopicRoute } from "@/lib/learning-routes";
import { activeWorkspaceId, navigateTask, scopedUrl } from "@/lib/workspace-scope";
import { apiUrl, apiFetch } from "./api";

export interface ModuleInit {
  id: string;
  name: string;
  order: number;
  pass_threshold?: number;
  knowledge_points: {
    id: string;
    client_ref?: string;
    name: string;
    type: string;
    module_id: string;
    prerequisite_ids?: string[];
    prerequisite_refs?: string[];
    topic_source_ids?: string[];
    topic_source_refs?: string[];
  }[];
}

export interface LearningKnowledgePoint {
  id: string;
  name: string;
  type: string;
  required_visual_tasks?: string[];
}

export interface LearningModule {
  id: string;
  name: string;
  order: number;
  pass_threshold: number;
  knowledge_points: LearningKnowledgePoint[];
}

export interface ProgressDetail {
  book_id: string;
  modules: LearningModule[];
  mastery_levels: Record<string, number>;
  current_module_id?: string;
  current_stage?: string;
  diagnostic?: unknown;
}

export async function fetchProgress(bookId: string): Promise<ProgressDetail> {
  const res = await apiFetch(apiUrl(`/api/mastery-paths/progress/${bookId}`));
  if (!res.ok) throw new Error(`Failed to fetch progress: ${res.status}`);
  return res.json() as Promise<ProgressDetail>;
}

export async function initModules(bookId: string, modules: ModuleInit[]) {
  const res = await apiFetch(
    apiUrl(`/api/mastery-paths/progress/${bookId}/init-modules`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ modules }),
    },
  );
  if (!res.ok) throw new Error(`Failed to init modules: ${res.status}`);
  return res.json();
}

// ── Mastery map (the dashboard view) ──────────────────────────────────────
// Mirrors deeptutor/learning/policy.py map_summary + next_objective.

export type ObjectiveStatus = "new" | "learning" | "mastered";
export type ObjectiveRetentionState =
  | "verified"
  | "pending_confirmation"
  | "decay_warning"
  | "decaying"
  | "familiar"
  | "learning"
  | "new";

export interface MapKnowledgePoint {
  id: string;
  name: string;
  type: string;
  prerequisite_ids: string[];
  topic_source_ids: string[];
  status: ObjectiveStatus;
  mastery: number;
  live_mastery?: number;
  acquisition_score?: number;
  retention_state?: ObjectiveRetentionState;
  decay_warning?: boolean;
  review_lapse_streak?: number;
  mastery_source: "system" | "learner" | "";
  override_note: string;
  deferred?: boolean;
}

export interface MapModule {
  id: string;
  name: string;
  /**
   * What this module is for, in one sentence, written when the outline was
   * designed. Empty on outlines built before module objectives existed — every
   * reader falls back to the module name.
   */
  objective: string;
  order: number;
  mastered: number;
  total: number;
  boss_checkpoint_passed?: boolean;
  boss_best_score_pct?: number | null;
  pretest_score_pct?: number | null;
  gain_delta_pct?: number | null;
  stop_line?: StopLineSpec | null;
  source_slices?: SourceSliceRef[];
  knowledge_points: MapKnowledgePoint[];
}

export interface MasteryMap {
  /** What to call this path — see policy.path_display_name. */
  name: string;
  counts: { mastered: number; learning: number; new: number; total: number };
  due_reviews: number;
  complete: boolean;
  modules: MapModule[];
}

export interface NextStep {
  action: string;
  knowledge_point_id: string;
  knowledge_point_name: string;
  knowledge_point_type: string;
  status: string;
  gate: string;
  mastery: number;
  threshold: number;
  reason: string;
  forgetting_risk: number;
  /** The outstanding question's text, when `action` is `answer_pending`. */
  pending_prompt: string;
  /** Session that owns an outstanding question; empty for non-pending steps. */
  session_id: string;
}

export interface MasteryMapResult {
  book_id: string;
  name: string;
  path_revision: number;
  next: NextStep;
  map: MasteryMap;
}

// ── Visual learning board ─────────────────────────────────────────────────

export interface BoardCard {
  id: string;
  name: string;
  type: string;
  module_id: string;
  module_name: string;
  status: ObjectiveStatus;
  mastery_level: number;
  live_mastery?: number;
  retention_state?: ObjectiveRetentionState;
  next_review_at: number | null;
  position: { column: number; row: number };
}

export interface BoardModule {
  id: string;
  name: string;
  order: number;
  mastered: number;
  total: number;
  cards: BoardCard[];
}

export interface BoardResult {
  book_id: string;
  name: string;
  path_revision: number;
  cards: BoardCard[];
  modules: BoardModule[];
}

export async function fetchMasteryMap(
  pathId: string,
  init?: RequestInit,
): Promise<MasteryMapResult> {
  const res = await apiFetch(
    apiUrl(`/api/mastery-paths/progress/${encodeURIComponent(pathId)}/map`),
    init,
  );
  if (!res.ok) throw new Error(`Failed to fetch mastery map: ${res.status}`);
  return res.json() as Promise<MasteryMapResult>;
}

export async function fetchLearningBoard(
  pathId: string,
  init?: RequestInit,
): Promise<BoardResult> {
  const res = await apiFetch(
    apiUrl(
      `/api/mastery-paths/progress/${encodeURIComponent(pathId)}/board`,
    ),
    init,
  );
  if (!res.ok) throw new Error(`Failed to fetch learning board: ${res.status}`);
  return res.json() as Promise<BoardResult>;
}

/** Rename a path. An empty name restores the derived display name. */
export async function renameProgress(pathId: string, name: string) {
  const res = await apiFetch(
    apiUrl(`/api/mastery-paths/progress/${encodeURIComponent(pathId)}`),
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    },
  );
  if (!res.ok) throw new Error(`Failed to rename path: ${res.status}`);
  return res.json() as Promise<{ status: string; name: string }>;
}

// ── Activity feed ─────────────────────────────────────────────────────────
// Mirrors deeptutor/learning/models.py MasteryEvent. Every committed change to
// a path emits one, numbered by the path's revision — which is what lets the
// dashboard follow along with a tutoring session running in another tab.

export interface MasteryEvent {
  id: number;
  revision: number;
  event_type: string;
  payload: Record<string, unknown>;
  session_id: string;
  turn_id: string;
  created_at: number;
}

export async function fetchProgressEvents(
  pathId: string,
  afterRevision = 0,
  init?: RequestInit,
): Promise<MasteryEvent[]> {
  const res = await apiFetch(
    apiUrl(
      `/api/mastery-paths/progress/${encodeURIComponent(pathId)}/events?after_revision=${afterRevision}`,
    ),
    init,
  );
  if (!res.ok) throw new Error(`Failed to fetch path events: ${res.status}`);
  return (await res.json()).events as MasteryEvent[];
}

// ── One objective's evidence trail ────────────────────────────────────────
// Mirrors deeptutor/learning/policy.py objective_report.

export interface ObjectiveAttempt {
  independent?: boolean;
  question_id: string;
  prompt: string;
  answer: string;
  is_correct: boolean;
  error_type: string;
  at: number;
}

export interface ObjectiveReview {
  due_at: number | null;
  interval_index: number;
  consecutive_correct: number;
  consecutive_wrong: number;
  stability: number;
  retrievability: number;
  desired_retention: number;
  lapse_count: number;
  forgetting_risk: number;
  reason: string;
  recent_failure?: boolean;
}

export interface LearningEvidence {
  knowledge_point_id: string;
  timestamp: number;
  source: string;
  assessment_type: "quiz" | "qualitative" | "review";
  result: "correct" | "incorrect" | "partial";
  quality: number | null;
  hints_used: number;
  attempt_count: number;
  confidence: number | null;
  response_time: number | null;
  session_id: string;
  turn_id: string;
  visual_context?: { task?: string; sources?: { image_url: string; url: string; source_path: string }[]; hints_used?: number };
}

export interface ObjectiveErrorRecord {
  id: string;
  error_type: string;
  status: string;
  self_attribution: string;
  retries: number;
  created_at: number;
}

export interface ObjectiveReport {
  id: string;
  name: string;
  type: string;
  module_name: string;
  status: ObjectiveStatus;
  gate: "quantitative" | "qualitative";
  mastered: boolean;
  assessed_mastered: boolean;
  explained?: { summary: string; timestamp: number };
  required_visual_tasks?: string[];
  demonstrated_visual_tasks?: string[];
  mastery_source: "system" | "learner" | "";
  override_note: string;
  mastery: number;
  threshold: number;
  attempts: ObjectiveAttempt[];
  correct_count: number;
  explanation: string;
  review: ObjectiveReview | null;
  // These fields were added after the initial objective report contract.
  // Keep them optional so older API responses and embedded consumers remain
  // readable while the current server includes both values.
  evidence?: LearningEvidence[];
  evidence_count?: number;
  errors: ObjectiveErrorRecord[];
}

export async function fetchObjectiveReport(
  pathId: string,
  objectiveId: string,
  init?: RequestInit,
): Promise<ObjectiveReport> {
  const res = await apiFetch(
    apiUrl(
      `/api/mastery-paths/progress/${encodeURIComponent(pathId)}/objectives/${encodeURIComponent(objectiveId)}`,
    ),
    init,
  );
  if (!res.ok) throw new Error(`Failed to fetch objective: ${res.status}`);
  return (await res.json()).objective as ObjectiveReport;
}

export interface ProgressSummary {
  book_id: string;
  name: string;
  modules_count: number;
  kp_count: number;
  current_stage: string;
  avg_mastery_pct: number;
  updated_at: number;
}

export interface ProgressListResult {
  summaries: ProgressSummary[];
  errors: { book_id: string; error: string }[];
}

export async function fetchAllProgress(): Promise<ProgressListResult> {
  const res = await apiFetch(apiUrl("/api/mastery-paths/progress"));
  if (!res.ok) throw new Error(`Failed to fetch all progress: ${res.status}`);
  return res.json();
}

export async function deleteProgress(bookId: string) {
  const res = await apiFetch(
    apiUrl(`/api/mastery-paths/progress/${encodeURIComponent(bookId)}`),
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(`Failed to delete progress: ${res.status}`);
  return res.json();
}

export async function redoProgress(bookId: string) {
  const res = await apiFetch(
    apiUrl(`/api/mastery-paths/progress/${encodeURIComponent(bookId)}/redo`),
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`Failed to redo progress: ${res.status}`);
  return res.json();
}

/** Drop an outstanding question, keeping every mastery level already earned. */
export async function skipPendingQuestion(bookId: string) {
  const res = await apiFetch(
    apiUrl(
      `/api/mastery-paths/progress/${encodeURIComponent(bookId)}/skip-question`,
    ),
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`Failed to skip question: ${res.status}`);
  return res.json();
}

export async function importFromBook(
  bookId: string,
  chapters: { title: string; knowledge_points: string[] }[],
) {
  const res = await apiFetch(
    apiUrl(
      `/api/mastery-paths/progress/${encodeURIComponent(bookId)}/import-from-book`,
    ),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chapters }),
    },
  );
  if (!res.ok) throw new Error(`Failed to import from book: ${res.status}`);
  return res.json();
}

export async function generateModulesFromNotebook(
  bookId: string,
  notebookId: string,
  records: { id: string; type: string; title: string; output: string }[],
): Promise<{ modules: ModuleInit[] }> {
  const taskId = `mastery:notebook:${bookId}:${Date.now()}`;
  const targetHref = masteryTopicRoute(bookId, activeWorkspaceId());
  const startPath =
    typeof window !== "undefined" ? window.location.pathname : "";
  const label = bookId;
  registerBackgroundTask({
    id: taskId,
    kind: "mastery",
    label,
    href: targetHref,
    workspaceId: activeWorkspaceId() || null,
    startedAt: Date.now(),
    meta: { masteryPathId: bookId },
  });
  try {
    const res = await apiFetch(
      apiUrl(
        `/api/mastery-paths/progress/${encodeURIComponent(bookId)}/generate-from-notebook`,
      ),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ notebook_id: notebookId, records }),
      },
    );
    if (!res.ok)
      throw new Error(`Failed to generate modules from notebook: ${res.status}`);
    const payload = (await res.json()) as { modules: ModuleInit[] };
    const currentPath =
      typeof window !== "undefined" ? window.location.pathname : startPath;
    completeBackgroundTask(taskId, {
      status: "completed",
      label,
      href: targetHref,
      message: i18n.t("studio.taskMasteryCompletedNotice", {
        title: label,
        defaultValue: 'Study path "{{title}}" is ready',
      }),
      actionLabel: i18n.t("studio.taskCompletedReturnBtn", {
        defaultValue: "Return to view",
      }),
      isViewing: Boolean(startPath && currentPath === startPath),
      onNavigate: (href) => {
        if (typeof window !== "undefined") {
          navigateTask(href, (target) => window.location.assign(target));
        }
      },
    });
    return payload;
  } catch (err) {
    const currentPath =
      typeof window !== "undefined" ? window.location.pathname : startPath;
    completeBackgroundTask(taskId, {
      status: "error",
      label,
      href: targetHref,
      message:
        err instanceof Error
          ? err.message
          : i18n.t("Mastery Path creation failed.", {
              defaultValue: "Mastery Path creation failed.",
            }),
      isViewing: Boolean(startPath && currentPath === startPath),
    });
    throw err;
  }
}

// ── Mastery Path V2 product surface ──────────────────────────────────────

// Mirrors deeptutor/learning/models.py TopicSourceKind.
export type TopicSourceKind =
  | "goal"
  | "book"
  | "notebook"
  | "knowledge_base"
  | "file"
  | "chat"
  | "question_bank"
  | "cowriter"
  | "partner_group";

export interface TopicSource {
  id: string;
  kind: TopicSourceKind;
  source_id: string;
  label: string;
  excerpt: string;
  position: number;
  available: boolean;
  metadata: Record<string, unknown>;
  created_at: number;
}

export interface TopicSourceInput {
  id?: string;
  client_ref?: string;
  kind: TopicSourceKind;
  source_id?: string;
  label: string;
  excerpt?: string;
  available?: boolean;
  metadata?: Record<string, unknown>;
}

export interface TopicMetadata {
  path_id: string;
  goal: string;
  description: string;
  emoji: string;
  path_kind?: PathKind;
  sprint_deliverable?: string;
  map_seed: number;
  status: "active" | "archived";
  created_at: number;
  updated_at: number;
}

export interface TopicReview {
  id: string;
  knowledge_point_id: string;
  knowledge_point_name: string;
  knowledge_type: string;
  due_at: number;
  priority: number;
  due: boolean;
  forgetting_risk: number;
  reason: string;
  stability: number;
  retrievability: number;
  desired_retention: number;
  lapse_count: number;
  recent_failure: boolean;
  evidence_source?: string;
  evidence_id?: string;
}

export interface MasteryReviewSettings {
  desired_retention: number;
  scope: "path";
  strategy?: ReviewStrategy | null;
}

export type ReviewIntervalType = "memory" | "concept" | "procedure" | "design";

export interface ReviewStrategy {
  template_id: string;
  name: string;
  description: string;
  builtin: boolean;
  desired_retention: number | null;
  intervals: Record<ReviewIntervalType, number[]>;
  created_at: number;
  updated_at: number;
}

export interface ReviewStrategyInput {
  name: string;
  description?: string;
  desired_retention?: number | null;
  intervals: Record<ReviewIntervalType, number[]>;
}

export interface MasteryTopic extends LearningOrigin {
  path_id: string;
  name: string;
  metadata: TopicMetadata;
  sources: TopicSource[];
  path_revision: number;
  next: NextStep;
  map: MasteryMap;
  reviews: TopicReview[];
  review_settings?: MasteryReviewSettings;
  /** Null until the tutor has asked the learner about themselves. */
  learner_profile: LearnerProfile | null;
  atlas_subject_id?: string | null;
  grade_band?: string | null;
  placement_completed?: boolean;
  placement_exempted_count?: number;
  weak_prereq_count?: number;
  session_count: number;
  updated_at: number;
}

/** One selected document the generated outline did not account for. */
export interface TopicCoverageGap {
  /** The source it came from — a knowledge base name, or a file's own label. */
  label: string;
  document: string;
}

/**
 * How much of the learner's selected material the outline accounts for.
 *
 * `reported: false` means the model named no materials at all, so nothing can
 * be concluded — showing every document as missed would send the learner
 * regenerating an outline that may already cover them.
 */
export interface TopicCoverage {
  documents: number;
  covered: number;
  missing: TopicCoverageGap[];
  reported: boolean;
}

export interface TopicDraft {
  description: string;
  modules: ModuleInit[];
  /** Server-hydrated source states (for example KB retrieval availability). */
  sources?: TopicSourceInput[];
  /** Regions this material justifies — scales with the documents selected. */
  module_limit?: number;
  coverage?: TopicCoverage;
}

export interface GenerateTopicInput {
  name: string;
  goal: string;
  sources: TopicSourceInput[];
  /** Documents a previous draft missed, to be covered by this one. */
  must_cover?: string[];
  path_kind?: PathKind;
  sprint_deliverable?: string;
}

export interface CreateTopicInput extends Omit<GenerateTopicInput, "name"> {
  /**
   * Optional: a goal the learner did not name is named after its own goal
   * text, server-side, and stays renameable afterwards.
   */
  name?: string;
  description?: string;
  emoji?: string;
  /** Empty when the outline is to be designed in the goal's first session. */
  modules: ModuleInit[];
}

/** Mirrors deeptutor/learning/models.py LearnerProfile. */
export interface LearnerProfile {
  prior_knowledge: string;
  target_level: string;
  time_budget: string;
  preferences: string;
  teaching_strategy?: "probe_first" | "teach_first";
  kaoyan_track?: KaoyanTrack | null;
  notes: string;
  updated_at: number;
}

export interface UpdateLearnerProfileInput {
  prior_knowledge?: string;
  target_level?: string;
  time_budget?: string;
  preferences?: string;
  teaching_strategy?: "probe_first" | "teach_first";
  kaoyan_track?: KaoyanTrack | null;
  notes?: string;
  clear_fields?: string[];
}

export interface TopicSession {
  session_id: string;
  title: string;
  created_at: number;
  updated_at: number;
  status: string;
  active_turn_id: string;
  message_count: number;
  last_message: string;
  pinned: boolean;
  archived: boolean;
  has_pending_question: boolean;
}

function withWorkspaceParam(path: string, workspaceId?: string): string {
  if (!workspaceId) return path;
  const separator = path.includes("?") ? "&" : "?";
  return `${path}${separator}dt_workspace=${encodeURIComponent(workspaceId)}`;
}

async function masteryJson<T>(
  path: string,
  init?: RequestInit,
  action = "load mastery data",
): Promise<T> {
  const res = await apiFetch(apiUrl(path), init);
  if (!res.ok) {
    let detail = "";
    try {
      const payload = (await res.json()) as { detail?: string };
      detail = payload.detail ? `: ${payload.detail}` : "";
    } catch {
      // The status remains actionable when an upstream proxy returns HTML.
    }
    throw new Error(`Failed to ${action} (${res.status})${detail}`);
  }
  return res.json() as Promise<T>;
}

export async function fetchMasteryTopics(
  init?: RequestInit,
): Promise<MasteryTopic[]> {
  const result = await masteryJson<{ topics: MasteryTopic[] }>(
    "/api/mastery-paths/topics",
    init,
    "load topics",
  );
  if (!Array.isArray(result.topics)) {
    throw new Error(
      "Failed to load topics: the server returned an invalid response",
    );
  }
  return result.topics;
}

/** Just enough to name a topic. See ``fetchMasteryTopicIndex``. */
export interface MasteryTopicLabel {
  path_id: string;
  name: string;
  emoji: string;
  content_workspace_id?: string;
  content_workspace_name?: string;
}

/**
 * The id → name map, without each topic's knowledge map and source excerpts.
 *
 * The sidebar groups study conversations under their topic and reloads on
 * every stream end, so it wants the labels and nothing else; `fetchMasteryTopics`
 * would ship kilobytes per topic to render a header.
 */
export async function fetchMasteryTopicIndex(
  init?: RequestInit,
): Promise<MasteryTopicLabel[]> {
  const result = await masteryJson<{ topics: MasteryTopicLabel[] }>(
    "/api/mastery-paths/topics/index",
    init,
    "load topic index",
  );
  return Array.isArray(result.topics) ? result.topics : [];
}

/** One question the learner could ask here — "" when there is none to offer. */
export async function fetchMasteryAskHint(
  pathId: string,
  sessionId: string,
  init?: RequestInit,
  workspaceId?: string,
): Promise<string> {
  const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  const result = await masteryJson<{ hint?: string }>(
    withWorkspaceParam(
      `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/ask-hint${query}`,
      workspaceId,
    ),
    init,
    "load ask hint",
  );
  return typeof result.hint === "string" ? result.hint : "";
}

export function fetchMasteryTopic(
  pathId: string,
  init?: RequestInit,
  workspaceId?: string,
): Promise<MasteryTopic> {
  return masteryJson(
    withWorkspaceParam(
      `/api/mastery-paths/topics/${encodeURIComponent(pathId)}`,
      workspaceId,
    ),
    init,
    "load topic",
  );
}

export function updateMasteryLearnerProfile(
  pathId: string,
  input: UpdateLearnerProfileInput,
  workspaceId?: string,
): Promise<MasteryTopic> {
  return masteryJson(
    withWorkspaceParam(
      `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/learner-profile`,
      workspaceId,
    ),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
    "update learner profile",
  );
}

export function updateMasteryReviewSettings(
  pathId: string,
  desiredRetention: number,
): Promise<MasteryTopic> {
  return masteryJson(
    `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/review-settings`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ desired_retention: desiredRetention }),
    },
    "update review target",
  );
}

export function fetchMasteryReviewStrategies(
  init?: RequestInit,
): Promise<{ strategies: ReviewStrategy[] }> {
  return masteryJson(
    "/api/mastery-paths/review-strategies",
    init,
    "load review strategies",
  );
}

export function createMasteryReviewStrategy(
  input: ReviewStrategyInput,
): Promise<ReviewStrategy> {
  return masteryJson("/api/mastery-paths/review-strategies", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  }, "create review strategy");
}

export function updateMasteryReviewStrategy(
  templateId: string,
  input: ReviewStrategyInput,
): Promise<ReviewStrategy> {
  return masteryJson(
    `/api/mastery-paths/review-strategies/${encodeURIComponent(templateId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
    "update review strategy",
  );
}

export function duplicateMasteryReviewStrategy(
  templateId: string,
  name: string,
): Promise<ReviewStrategy> {
  return masteryJson(
    `/api/mastery-paths/review-strategies/${encodeURIComponent(templateId)}/duplicate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    },
    "duplicate review strategy",
  );
}

export function deleteMasteryReviewStrategy(
  templateId: string,
): Promise<{ deleted: boolean }> {
  return masteryJson(
    `/api/mastery-paths/review-strategies/${encodeURIComponent(templateId)}`,
    { method: "DELETE" },
    "delete review strategy",
  );
}

export function bindMasteryReviewStrategy(
  pathId: string,
  templateId: string,
): Promise<MasteryTopic> {
  return masteryJson(
    `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/review-strategy`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ template_id: templateId }),
    },
    "update review strategy",
  );
}

/** Change what a conversation is doing, from the learner's own mode buttons. */
export async function setMasterySessionMode(
  pathId: string,
  sessionId: string,
  mode: string,
  workspaceId?: string,
): Promise<{ session_id: string; mode: string }> {
  return masteryJson(
    withWorkspaceParam(
      `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/sessions/${encodeURIComponent(
        sessionId,
      )}/mode`,
      workspaceId,
    ),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    },
  );
}

export async function generateMasteryTopicDraft(
  input: GenerateTopicInput,
): Promise<TopicDraft> {
  const taskId = `mastery:draft:${Date.now()}`;
  const label =
    input.goal?.trim() ||
    i18n.t("Mastery Path", { defaultValue: "Mastery Path" });
  const targetHref = "/learning/mastery";
  const startPath =
    typeof window !== "undefined" ? window.location.pathname : "";
  registerBackgroundTask({
    id: taskId,
    kind: "mastery",
    label,
    href: targetHref,
    workspaceId: activeWorkspaceId() || null,
    startedAt: Date.now(),
  });
  try {
    const draft = await masteryJson<TopicDraft>(
      "/api/mastery-paths/topics/draft",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(input),
      },
      "generate learning route",
    );
    const currentPath =
      typeof window !== "undefined" ? window.location.pathname : startPath;
    completeBackgroundTask(taskId, {
      status: "completed",
      label,
      href: targetHref,
      message: i18n.t("studio.taskMasteryCompletedNotice", {
        title: label,
        defaultValue: 'Study path "{{title}}" is ready',
      }),
      actionLabel: i18n.t("studio.taskCompletedReturnBtn", {
        defaultValue: "Return to view",
      }),
      isViewing: Boolean(startPath && currentPath === startPath),
      onNavigate: (href) => {
        if (typeof window !== "undefined") {
          navigateTask(href, (target) => window.location.assign(target));
        }
      },
    });
    return draft;
  } catch (err) {
    const currentPath =
      typeof window !== "undefined" ? window.location.pathname : startPath;
    completeBackgroundTask(taskId, {
      status: "error",
      label,
      href: targetHref,
      message:
        err instanceof Error
          ? err.message
          : i18n.t("Mastery Path creation failed.", {
              defaultValue: "Mastery Path creation failed.",
            }),
      isViewing: Boolean(startPath && currentPath === startPath),
    });
    throw err;
  }
}

export function createMasteryTopic(
  input: CreateTopicInput,
): Promise<MasteryTopic> {
  return masteryJson(
    "/api/mastery-paths/topics",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
    "create topic",
  );
}

export function updateMasteryTopicMap(
  pathId: string,
  modules: ModuleInit[],
): Promise<MasteryTopic> {
  return masteryJson(
    `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/map`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ modules }),
    },
    "update route",
  );
}

export function setMasteryObjectiveOverride(
  pathId: string,
  objectiveId: string,
  mastered: boolean,
  note = "",
): Promise<{ status: string; path_revision: number; map: MasteryMap }> {
  return masteryJson(
    `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/objectives/${encodeURIComponent(objectiveId)}/override`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mastered, note }),
    },
    mastered ? "mark objective mastered" : "restore objective assessment",
  );
}

export async function fetchMasteryTopicSessions(
  pathId: string,
  init?: RequestInit,
  workspaceId?: string,
): Promise<TopicSession[]> {
  const result = await masteryJson<{
    path_id: string;
    sessions: TopicSession[];
  }>(
    withWorkspaceParam(
      `/api/mastery-paths/topics/${encodeURIComponent(pathId)}/sessions`,
      workspaceId,
    ),
    init,
    "load topic sessions",
  );
  if (!Array.isArray(result.sessions)) {
    throw new Error(
      "Failed to load topic sessions: the server returned an invalid response",
    );
  }
  return result.sessions;
}

// ── Phase 1: Step-Scaffold Runtime, 3-Tier Pacing & Textbook KC Bridge ───

export type CbmConfidence = "certain" | "unsure" | "guess";

export type MasteryTier =
  | "unseen"
  | "placement_provisional"
  | "practiced_assisted"
  | "provisional_mastered"
  | "verified_mastered";

export type LessonPhase =
  | "p1_hook"
  | "p2_build"
  | "p3_l0_demo"
  | "p4_l1_scaffold"
  | "p5_l2_transfer";

export type DisciplineFamily = "math" | "physics" | "chemistry" | "biology";
export type KnowledgeTier = "A" | "B" | "C";
export type StudyGoal =
  | "sync_class"
  | "self_study"
  | "remediate_gaps"
  | "exam_sprint";
export type KaoyanTrack = "all" | "M1" | "M2" | "M3";

export interface StepScaffoldRubricItemView {
  id: string;
  point_zh: string;
  required: boolean;
}

export interface StepScaffoldStepView {
  step_id: string;
  step_index: number;
  kc_id: string;
  prompt_zh: string;
  prompt_en: string;
  answer_type: "numeric" | "symbolic" | "equation" | "choice" | "short";
  options: string[] | Record<string, string>;
  quantity_kind: "default" | "temp_point" | "temp_diff";
  enforce_target_unit: boolean;
  unit_suffix: string | null;
  completed: boolean;
  hint_level_used: number;
  max_hints: number;
  action_zh: string;
  why_zh: string;
  worked_answer: string | null;
}

export interface KaoyanDistractorSummary {
  expr: string;
  misconception_code: string;
  trap_diagnosis_zh: string;
}

export interface KaoyanTrapSummary {
  item_id: string;
  sub_kc_id?: string;
  subject_id?: string;
  unit_id?: string;
  name_zh?: string;
  kaoyan_tracks?: string[];
  stem_zh?: string;
  answer_expr?: string;
  distractors?: KaoyanDistractorSummary[];
  socratic_hint_zh?: string;
  solution_zh?: string;
  trap_takeaway_zh: string;
}

export interface KaoyanStep0BranchSummary {
  route_name_zh: string;
  trigger_condition_zh?: string;
  is_optimal?: boolean;
  outcome_zh?: string;
}

export interface KaoyanStep0TreeSummary {
  item_id: string;
  sub_kc_id?: string;
  subject_id?: string;
  unit_id?: string;
  name_zh?: string;
  routing_family_id?: string;
  kaoyan_tracks?: string[];
  stem_zh?: string;
  step0_visual_signal_zh: string;
  decision_branches?: KaoyanStep0BranchSummary[];
  chosen_route_zh: string;
  primary_misconception_code?: string;
  solution_steps_zh?: string[];
  final_answer_zh?: string;
}

export interface KaoyanMultiMethodCardSummary {
  card_id: string;
  sub_kc_id?: string;
  subject_id?: string;
  unit_id?: string;
  name_zh?: string;
  kaoyan_tracks?: string[];
  mini_example_stem_zh?: string;
  standard_method_zh: string;
  fast_shortcut_zh: string;
  counterexample_elimination_zh?: string;
  applicability_boundary_zh?: string;
}

export interface KaoyanEnrichmentSummary {
  kc_id: string;
  traps: KaoyanTrapSummary[];
  step0_trees: KaoyanStep0TreeSummary[];
  multi_method_cards: KaoyanMultiMethodCardSummary[];
  trap_count: number;
  step0_count: number;
  multi_method_count: number;
}

export interface StepScaffoldSessionResponse {
  session_id: string;
  path_id: string;
  problem_id: string;
  atlas_kc_id: string;
  subject_id: string;
  unit_id: string;
  kc_name_zh: string;
  mode: "L0" | "L1" | "L2";
  phase: LessonPhase;
  discipline_family: DisciplineFamily;
  mastery_tier: MasteryTier;
  stem_zh: string;
  stem_en: string;
  angle: string;
  unseen: boolean;
  explicit_worked_example_mode: boolean;
  can_use_hints: boolean;
  cbm_required: boolean;
  current_step_index: number;
  total_steps: number;
  completed_step_ids: string[];
  hint_levels_used: Record<string, number>;
  steps: StepScaffoldStepView[];
  concept_rubric: StepScaffoldRubricItemView[];
  completed: boolean;
  independent_pass: boolean;
  visualizer_engine: string;
  visualizer_template_id: string;
  visualizer_html?: string;
  diagram_svg?: string;
  remix_available?: boolean;
  recommended_remix_seed?: number | null;
  kaoyan_enrichment?: KaoyanEnrichmentSummary | null;
}

export interface StepScaffoldStartRequest {
  atlas_kc_id: string;
  mode?: "L0" | "L1" | "L2";
  seed?: number;
  language?: "zh" | "en";
}

export interface StepSubmitRequest {
  session_id: string;
  step_id: string;
  answer?: string;
  confidence?: CbmConfidence | null;
  sub_scaffold_answer?: string | null;
  language?: "zh" | "en";
}

export interface StepSubmitResponse {
  session_id: string;
  step_id: string;
  step_index: number;
  is_correct: boolean;
  sub_scaffold_correct: boolean | null;
  hint_level_used: number;
  misconception_code: string;
  misconception_tag_zh: string;
  bridge_zh: string;
  bridge_en: string;
  feedback_zh: string;
  feedback_en: string;
  grading_tier: string;
  next_step_index: number;
  session_completed: boolean;
  independent_pass: boolean;
  mastery_updated: boolean;
  mastery_tier: MasteryTier;
  verified_attempts_incremented: boolean;
  phase: LessonPhase;
  rollback_target_phase: "" | "p2_build" | "p4_l1_scaffold";
  rollback_step_index: number | null;
  confidence: CbmConfidence | null;
  cbm_quadrant: string;
  fire_credited_labels?: string[];
  fire_credited_kp_ids?: string[];
  exam_variants?: Record<string, unknown> | null;
}

export interface StepHintRequest {
  session_id: string;
  step_id: string;
  level?: 1 | 2 | 3 | null;
  sub_answer?: string | null;
  language?: "zh" | "en";
}

export interface StepHintResponse {
  session_id: string;
  step_id: string;
  step_index: number;
  level: 1 | 2 | 3;
  kind: "text_hint" | "sub_scaffold" | "worked_step";
  prompt_zh: string;
  prompt_en: string;
  sub_answer_type: "" | "numeric" | "symbolic" | "equation" | "choice" | "short";
  sub_options: string[] | Record<string, string>;
  quantity_kind: "default" | "temp_point" | "temp_diff";
  enforce_target_unit: boolean;
  unit_suffix: string | null;
  sub_answer_checked: boolean | null;
  sub_answer_correct: boolean | null;
  worked_step: string | null;
  why_zh: string;
  hint_level_used: number;
  mastery_blocked: boolean;
}

export interface DailyPlanSlotResponse {
  day_index: number;
  budget_minutes: number;
  buckets: Record<string, number>;
  m0_patch_kcs: string[];
  new_lesson_kcs: string[];
  interleave_review_kcs: string[];
  delayed_recall_kcs: string[];
  unit_checkpoint_id: string | null;
}

export interface WeeklyPacingPlanResponse {
  path_id: string;
  subject_id: string;
  week_start: string;
  study_goal: StudyGoal;
  weekly_minutes_budget: number;
  study_days_per_week: number;
  daily_budget_minutes: number;
  target_exam_date: string | null;
  current_school_unit_id: string | null;
  active_unfolded_tiers: KnowledgeTier[];
  overdue_cap_applied: boolean;
  deferred_overdue_count: number;
  deferred_c_tier_kcs: string[];
  burnout_rescheduled: boolean;
  burnout_notice_zh: string;
  burnout_notice_en: string;
  kaoyan_track?: KaoyanTrack | null;
  kaoyan_track_active_count?: number | null;
  kaoyan_track_pruned_count?: number | null;
  kaoyan_track_notice_zh?: string;
  kaoyan_track_notice_en?: string;
  kaoyan_pruned_kc_ids?: string[];
  days: DailyPlanSlotResponse[];
}

export interface PacingPreferencesUpdateRequest {
  study_goal?: StudyGoal | null;
  weekly_minutes_budget?: number | null;
  study_days_per_week?: number | null;
  target_exam_date?: string | null;
  current_school_unit_id?: string | null;
  active_unfolded_tiers?: KnowledgeTier[] | null;
  kaoyan_track?: KaoyanTrack | null;
}

export interface TextbookKcLinkRequest {
  material_id: string;
  subject_id: string;
  unit_id?: string;
  atlas_kc_id: string;
  kc_name_zh?: string;
  locator_from?: number;
  locator_to?: number;
  label?: string;
  path_id?: string;
}

export interface TextbookKcLinkResponse {
  link_id: string;
  material_id: string;
  subject_id: string;
  unit_id: string;
  atlas_kc_id: string;
  kc_name_zh: string;
  locator_from: number;
  locator_to: number;
  label: string;
  path_id: string;
  created_at: number;
  fsrs_polluted: boolean;
}

export function startStepScaffoldSession(
  pathId: string,
  payload: StepScaffoldStartRequest,
  workspaceId?: string,
): Promise<StepScaffoldSessionResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/topics/{path_id}/step-scaffold/start" as never,
    {
      path: { path_id: pathId },
      body: payload,
      fallbackMessage: "Failed to start step scaffold session",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<StepScaffoldSessionResponse>;
}

export function fetchStepScaffoldSession(
  sessionId: string,
  workspaceId?: string,
): Promise<StepScaffoldSessionResponse> {
  return apiRequest(
    "get",
    "/api/mastery-paths/step-scaffold/{session_id}" as never,
    {
      path: { session_id: sessionId },
      fallbackMessage: "Failed to load step scaffold session",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<StepScaffoldSessionResponse>;
}

export function submitStepScaffoldAnswer(
  sessionId: string,
  payload: StepSubmitRequest,
  workspaceId?: string,
): Promise<StepSubmitResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/step-scaffold/{session_id}/submit" as never,
    {
      path: { session_id: sessionId },
      body: payload,
      fallbackMessage: "Failed to submit step answer",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<StepSubmitResponse>;
}

export function requestStepScaffoldHint(
  sessionId: string,
  payload: StepHintRequest,
  workspaceId?: string,
): Promise<StepHintResponse> {
  return apiRequest(
    "post",
    "/api/mastery-paths/step-scaffold/{session_id}/hint" as never,
    {
      path: { session_id: sessionId },
      body: payload,
      fallbackMessage: "Failed to load step hint",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<StepHintResponse>;
}

export function fetchWeeklyPacingPlan(
  pathId: string,
  workspaceId?: string,
): Promise<WeeklyPacingPlanResponse> {
  return apiRequest(
    "get",
    "/api/mastery-paths/topics/{path_id}/weekly-plan" as never,
    {
      path: { path_id: pathId },
      fallbackMessage: "Failed to load weekly pacing plan",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WeeklyPacingPlanResponse>;
}

export function updatePacingPreferences(
  pathId: string,
  payload: PacingPreferencesUpdateRequest,
  workspaceId?: string,
): Promise<WeeklyPacingPlanResponse> {
  return apiRequest(
    "put",
    "/api/mastery-paths/topics/{path_id}/pacing-preferences" as never,
    {
      path: { path_id: pathId },
      body: payload,
      fallbackMessage: "Failed to update pacing preferences",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WeeklyPacingPlanResponse>;
}

export async function listTextbookKcLinks(
  materialId: string,
  workspaceId?: string,
): Promise<TextbookKcLinkResponse[]> {
  const res = (await apiRequest(
    "get",
    "/api/reading/materials/{material_id}/kc-links" as never,
    {
      path: { material_id: materialId },
      fallbackMessage: "Failed to load textbook links",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  )) as unknown as
    | TextbookKcLinkResponse[]
    | { links?: TextbookKcLinkResponse[] };
  if (Array.isArray(res)) return res;
  return Array.isArray(res?.links) ? res.links : [];
}

export function createTextbookKcLink(
  materialId: string,
  payload: TextbookKcLinkRequest,
  workspaceId?: string,
): Promise<TextbookKcLinkResponse> {
  return apiRequest(
    "post",
    "/api/reading/materials/{material_id}/kc-links" as never,
    {
      path: { material_id: materialId },
      body: payload,
      fallbackMessage: "Failed to bind textbook page",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<TextbookKcLinkResponse>;
}

export function deleteTextbookKcLink(
  materialId: string,
  linkId: string,
  workspaceId?: string,
): Promise<{ deleted: boolean }> {
  return apiRequest(
    "delete",
    "/api/reading/materials/{material_id}/kc-links/{link_id}" as never,
    {
      path: { material_id: materialId, link_id: linkId },
      fallbackMessage: "Failed to remove textbook link",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<{ deleted: boolean }>;
}

// ── Phase 4.5 Batch B: 0-API Offline KC Pack ──────────────────────────────

export interface OfflinePitfallItem {
  code: string;
  tip_zh: string;
}

export interface OfflineFeynmanCardView {
  sub_kc_id: string;
  subject_id: string;
  unit_id: string;
  topic_id: string;
  tier: string;
  name_zh: string;
  intuition_30s_zh: string;
  why_invent_zh: string;
  boundary_counterexample_zh: string;
  top3_pitfalls_zh: OfflinePitfallItem[];
}

export interface OfflineStepBranchView {
  step_id: string;
  why_this_step_zh: string;
  everyday_analogy_zh: string;
}

export interface OfflineMisconceptionBranchView {
  code: string;
  socratic_zh: string;
}

export interface OfflineKcPackResponse {
  kc_id: string;
  subject_id: string;
  feynman_card: OfflineFeynmanCardView | null;
  step_branches: Record<string, OfflineStepBranchView>;
  misconception_branches: Record<string, OfflineMisconceptionBranchView>;
  has_prebaked_tree: boolean;
}

const offlineKcPackCache = new Map<string, OfflineKcPackResponse | null>();

export function clearOfflineKcPackCache(): void {
  offlineKcPackCache.clear();
}

export async function fetchOfflineKcPack(
  kcId: string,
  workspaceId?: string,
): Promise<OfflineKcPackResponse | null> {
  const cleanKcId = (kcId || "").trim();
  if (!cleanKcId) return null;
  if (offlineKcPackCache.has(cleanKcId)) {
    return offlineKcPackCache.get(cleanKcId) ?? null;
  }
  try {
    const res = await apiFetch(
      apiUrl(
        scopedUrl(
          `/api/mastery-paths/offline-pack/${encodeURIComponent(cleanKcId)}`,
          workspaceId,
        ),
      ),
    );
    if (res.status === 404) {
      offlineKcPackCache.set(cleanKcId, null);
      return null;
    }
    if (!res.ok) {
      return null;
    }
    const payload = (await res.json()) as OfflineKcPackResponse | null;
    if (!payload || typeof payload !== "object") {
      return null;
    }
    offlineKcPackCache.set(cleanKcId, payload);
    return payload;
  } catch {
    return null;
  }
}
