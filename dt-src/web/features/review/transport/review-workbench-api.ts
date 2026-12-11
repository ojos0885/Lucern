import { apiRequest } from "@/shared/api/typed-client";
import { ApiError } from "@/shared/api/errors";
import {
  invalidateClientCache,
  readClientCache,
  withClientCache,
} from "@/lib/client-cache";
import { readPrincipalLocal, writePrincipalLocal } from "@/lib/principal-storage";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { browserStorage } from "@/shared/storage";
import type {
  NotebookEntryListResponse,
  NotebookEntryFilter,
  QuestionBankStats,
} from "@/lib/notebook-api";
import {
  getPracticeSummary,
  getUnifiedTodayQueue,
  type DailySessionPrepareResponse,
  type PracticeSummary,
  type UnifiedTodayQueue,
} from "@/lib/practice-api";
import {
  fetchReviewReminderPrefs,
  fetchStagedCards,
  type ReviewReminderPrefs,
  type StagedCardListResponse,
} from "@/lib/closed-loop-api";
import type { ApiScopeFilterParams, ReviewGradeBand, ReviewPracticeMode } from "../model/review-scope";

export interface ModuleOverviewNode {
  module_id: string;
  name: string;
  order: number;
  total_kcs: number;
  covered_kcs: number;
  total_cards: number;
  due_count: number;
  overdue_count: number;
  avg_mastery_pct: number | null;
  covered_avg_mastery_pct?: number | null;
  avg_retrievability_pct: number | null;
}

export interface SubjectOverviewNode {
  subject_id: string;
  grade_band: ReviewGradeBand;
  track: "stem" | "course" | "material" | "category";
  name: string;
  activated: boolean;
  linked_path_id: string;
  content_workspace_id: string;
  total_kcs: number;
  covered_kcs: number;
  total_cards: number;
  due_count: number;
  overdue_count: number;
  unresolved_mistakes: number;
  leech_count: number;
  avg_mastery_pct: number | null;
  covered_avg_mastery_pct?: number | null;
  avg_retrievability_pct: number | null;
  modules: ModuleOverviewNode[];
}

export interface SubjectsOverviewResponse {
  timezone: string;
  total_cards: number;
  total_due: number;
  total_overdue: number;
  uncategorized_count: number;
  backfill_pending: boolean;
  unavailable_workspaces: string[];
  stem_groups: Record<string, SubjectOverviewNode[]>;
  custom_subjects: SubjectOverviewNode[];
}

export type EpistemicTier =
  | "unseen"
  | "learning"
  | "provisional_mastered"
  | "mastered_fresh"
  | "mastered_decaying"
  | "misconception_active"
  | "self_claimed";

export interface DiagnosisKcItem {
  kc_id: string;
  name: string;
  module_id: string;
  bkt_p_known: number;
  retrievability: number | null;
  epistemic_tier: EpistemicTier;
  card_count: number;
  due_count: number;
  unresolved_mistakes: number;
  verified_attempts: number;
  roi_score: number;
  fire_implicit_credited: boolean;
  fire_last_credited_at: number | null;
  fire_consecutive_implicit: number;
}

export interface ModuleEvidenceCounts {
  independent: number;
  pending: number;
  hinted: number;
  revealed: number;
  unmastered: number;
}

export interface ModuleMasteryRow {
  module_id: string;
  name: string;
  order: number;
  total_kcs: number;
  covered_kcs: number;
  avg_mastery_pct: number | null;
  covered_avg_mastery_pct?: number | null;
  due_count: number;
  unresolved_mistakes: number;
  evidence_counts: ModuleEvidenceCounts;
  kcs: DiagnosisKcItem[];
}

export interface MisconceptionSampleEntry {
  entry_id: number;
  content_workspace_id: string;
}

export interface MisconceptionRankItem {
  code: string;
  tag: string;
  bridge: string;
  hit_count: number;
  last_hit_at: number;
  prerequisite_atlas_id: string;
  sample_entry_ids: number[];
  sample_entries?: MisconceptionSampleEntry[];
}

export interface PrereqRootCauseChain {
  weak_kc_id: string;
  weak_kc_name: string;
  weak_module_id: string;
  prereq_kc_id: string;
  prereq_kc_name: string;
  prereq_subject_id: string;
  prereq_subject_name: string;
  hop_depth: 1 | 2;
  prereq_mastery_pct: number | null;
  trigger_misconception_code: string;
  recommended_detour_path_id: string;
}

export interface SubjectDiagnosisKpis {
  covered_kcs: number;
  total_kcs: number;
  avg_mastery_pct: number | null;
  covered_avg_mastery_pct?: number | null;
  avg_r_pct: number | null;
  independent_accuracy_pct: number | null;
  independent_graded: number;
  window_independent_graded?: number;
  due_count: number;
  unresolved_mistakes: number;
  leech_count: number;
}

export interface DiagnosisDailyTrendPoint {
  date: string;
  attempts: number;
  graded: number;
  correct: number;
  accuracy_pct: number | null;
}

export interface SubjectDiagnosisResponse {
  subject_id: string;
  subject_name: string;
  grade_band: string;
  days: 7 | 30;
  kpis: SubjectDiagnosisKpis;
  modules: ModuleMasteryRow[];
  top_misconceptions: MisconceptionRankItem[];
  prereq_root_causes: PrereqRootCauseChain[];
  daily_trend?: DiagnosisDailyTrendPoint[];
}

export interface LaunchPrereqDetourRequest {
  weak_kc_id: string;
  prereq_kc_id: string;
  prereq_subject_id?: string;
  recommended_detour_path_id?: string;
}

export interface LaunchPrereqDetourResponse {
  status:
    | "pushed"
    | "already_active"
    | "stack_full"
    | "create_required"
    | "needs_path"
    | "cycle_blocked"
    | "rejected"
    | string;
  href: string;
  path_id?: string;
  message?: string;
}

export type HistoryVerdictFilter =
  | "all"
  | "independent"
  | "wrong"
  | "hinted"
  | "revealed"
  | "appealed"
  | "cram";

export type HistorySourceFilter =
  | "all"
  | "practice"
  | "mastery_path"
  | "immersive_reading"
  | "deep_question"
  | "placement"
  | "import";

export interface PracticeHistoryAttemptItem {
  attempt_key: string;
  entry_id: number | null;
  request_id: string;
  session_run_id: string;
  occurred_at: number;
  subject_id: string;
  subject_name: string;
  module_id: string;
  module_name: string;
  kc_id: string;
  kc_label: string;
  question_preview: string;
  user_answer_preview: string;
  verdict_badge: string;
  rating: string;
  is_correct: boolean | null;
  hint_level_used: number;
  answer_revealed: boolean;
  is_cram: boolean;
  has_open_appeal: boolean;
  misconception_code: string;
  misconception_tag: string;
  response_time_ms: number | null;
  source: string;
  has_handwriting: boolean;
  has_step_audit: boolean;
  content_workspace_id: string;
  content_workspace_name: string;
}

export interface PracticeHistorySessionRun {
  session_run_id: string;
  started_at: number;
  ended_at: number;
  subject_summary: string;
  attempt_count: number;
  correct_count: number;
  accuracy_pct: number | null;
  total_duration_ms: number;
  mistake_entry_ids: number[];
}

export interface PracticeHistoryPageResponse {
  items: PracticeHistoryAttemptItem[];
  session_runs: PracticeHistorySessionRun[];
  next_cursor: string | null;
  has_more: boolean;
  unavailable_workspaces: string[];
}

export interface PracticeHistoryQuery extends ApiScopeFilterParams {
  verdict?: HistoryVerdictFilter;
  source?: HistorySourceFilter;
  date_from?: number;
  date_to?: number;
  has_handwriting?: boolean;
  search?: string;
  session_run_id?: string;
  include_undone?: boolean;
  group_by?: "timeline" | "session_run";
  cursor?: string;
  limit?: number;
  all_workspaces?: boolean;
}

export interface AttemptStepVerdict {
  index: number;
  text: string;
  status: "valid" | "error" | "unverified" | string;
  hint?: string;
}

export interface AttemptRubricItem {
  criterion: string;
  points: number;
  earned: number;
  hit: boolean;
  comment?: string;
}

export interface QuestionAttemptRecord {
  attempt_key: string;
  request_id: string;
  session_run_id: string;
  occurred_at: number;
  user_answer: string;
  rating: string;
  is_correct: boolean | null;
  hint_level_used: number;
  answer_revealed: boolean;
  is_cram: boolean;
  confidence: string | null;
  cbm_quadrant: string;
  misconception_code: string;
  misconception_tag: string;
  misconception_bridge: string;
  response_time_ms: number | null;
  grading_mode: string;
  score_earned: number | null;
  score_max: number | null;
  feedback_summary: string;
  transcribed_steps: string[];
  step_verdicts: AttemptStepVerdict[];
  earliest_error_step: number | null;
  rubric_items: AttemptRubricItem[];
  scratchpad_image_urls: string[];
  appeal?: { status: string; reason: string; note?: string } | null;
}

export interface QuestionAttemptArchiveResponse {
  entry: {
    id: number;
    question: string;
    question_type: string;
    options: Record<string, string>;
    correct_answer: string;
    explanation: string;
    grade_band?: string;
    subject_id?: string;
    subject_name?: string;
    module_id?: string;
    module_name?: string;
    knowledge_point_id?: string;
    kc_label?: string;
    source?: string;
    material_id?: string;
    material_title?: string;
    section_id?: string;
    section_title?: string;
    session_id?: string;
    session_title?: string;
    resolved?: boolean;
    bookmarked?: boolean;
    links?: {
      material?: {
        status?: string;
        kind?: string;
        material_id?: string;
        title?: string;
        section_id?: string;
        page?: number | null;
        workspace_id?: string;
      } | null;
      session?: {
        status?: string;
        session_id?: string;
        title?: string;
        message_id?: number | null;
      } | null;
    };
  };
  review_state: {
    stability: number | null;
    difficulty: number | null;
    retrievability: number | null;
    due_at: number | null;
    lapses: number;
    review_count: number;
    suspended: boolean;
    fire_implicit_credited?: boolean;
    fire_last_credited_at?: number | null;
    fire_consecutive_implicit?: number;
  } | null;
  attempts: QuestionAttemptRecord[];
  transfer_challenges: Array<{
    challenge_id: string;
    question: string;
    verdict?: string;
    created_at: number;
  }>;
}

export interface EntryTaxonomyUpdateRequest {
  kc_label?: string;
  kc_id?: string;
  grade_band?: string | null;
  subject_id?: string | null;
  module_id?: string | null;
  merge_old_alias?: boolean;
  merge_old_kc?: boolean;
}

export interface EntryTaxonomyUpdateResponse {
  entry_id: number;
  kc_id: string;
  kc_label: string;
  grade_band?: string;
  subject_id?: string;
  module_id?: string;
  taxonomy_source?: string;
}

function resolveTz(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

function normalizeWorkspaceArg(workspaceId?: string): string | undefined {
  if (workspaceId === "*") return "";
  return workspaceId;
}

const REVIEW_SWR_STORAGE_PREFIX = "lucern.review_swr.v1:";

function readReviewSwrStorage<T>(cacheKey: string): T | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const raw = readPrincipalLocal(`${REVIEW_SWR_STORAGE_PREFIX}${cacheKey}`);
    if (!raw) return undefined;
    const parsed = JSON.parse(raw) as { v?: number; data?: T } | null;
    if (!parsed || parsed.v !== 1 || parsed.data === undefined) return undefined;
    return parsed.data;
  } catch {
    return undefined;
  }
}

function writeReviewSwrStorage<T>(cacheKey: string, data: T): void {
  if (typeof window === "undefined") return;
  try {
    writePrincipalLocal(
      `${REVIEW_SWR_STORAGE_PREFIX}${cacheKey}`,
      JSON.stringify({ v: 1, savedAt: Date.now(), data }),
    );
  } catch {
    /* best-effort SWR persistence */
  }
}

function clearReviewSwrStorage(): void {
  if (typeof window === "undefined") return;
  try {
    const entries = browserStorage.listRaw("local", REVIEW_SWR_STORAGE_PREFIX);
    for (const [key] of entries) {
      browserStorage.removeRaw("local", key);
    }
  } catch {
    /* best-effort cleanup */
  }
}

export function subjectsOverviewCacheKey(
  options: { workspaceId?: string; allWorkspaces?: boolean } = {},
): string {
  const allWorkspaces =
    options.allWorkspaces ??
    (options.workspaceId === "*" || options.workspaceId === undefined);
  return `review:subjects-overview:${allWorkspaces ? "all" : (options.workspaceId ?? "")}`;
}

export function readCachedSubjectsOverview(
  options: { workspaceId?: string; allWorkspaces?: boolean } = {},
): SubjectsOverviewResponse | undefined {
  const key = subjectsOverviewCacheKey(options);
  const mem = readClientCache<SubjectsOverviewResponse>(key, {
    scope: "account",
    allowStale: true,
  });
  if (mem) return mem;
  return readReviewSwrStorage<SubjectsOverviewResponse>(key);
}

export function getSubjectsOverview(
  options: { workspaceId?: string; allWorkspaces?: boolean; timezone?: string; force?: boolean } = {},
): Promise<SubjectsOverviewResponse> {
  const allWorkspaces =
    options.allWorkspaces ?? (options.workspaceId === "*" || options.workspaceId === undefined);
  const key = subjectsOverviewCacheKey(options);
  return withClientCache<SubjectsOverviewResponse>(
    key,
    async () => {
      const res = (await apiRequest(
        "get",
        "/api/question-notebook/practice/subjects/overview" as never,
        {
          workspaceId: normalizeWorkspaceArg(options.workspaceId),
          skipAuthRedirect: true,
          query: {
            timezone: options.timezone || resolveTz(),
            all_workspaces: allWorkspaces,
          },
        } as never,
      )) as unknown as SubjectsOverviewResponse;
      writeReviewSwrStorage(key, res);
      return res;
    },
    { ttlMs: 30_000, scope: "account", force: options.force },
  );
}

export function subjectDiagnosisCacheKey(
  subjectId: string,
  options: { moduleId?: string; days?: 7 | 30; workspaceId?: string; allWorkspaces?: boolean } = {},
): string {
  const allWorkspaces =
    options.allWorkspaces ?? (options.workspaceId === "*" || options.workspaceId === undefined);
  const wsPart = allWorkspaces ? "all" : (options.workspaceId ?? "");
  return `review:subject-diagnosis:${wsPart}:${subjectId}:${options.moduleId ?? ""}:${options.days ?? 30}`;
}

export function readCachedSubjectDiagnosis(
  subjectId: string,
  options: { moduleId?: string; days?: 7 | 30; workspaceId?: string; allWorkspaces?: boolean } = {},
): SubjectDiagnosisResponse | undefined {
  if (!subjectId) return undefined;
  const key = subjectDiagnosisCacheKey(subjectId, options);
  const mem = readClientCache<SubjectDiagnosisResponse>(key, {
    scope: "account",
    allowStale: true,
  });
  if (mem) return mem;
  return readReviewSwrStorage<SubjectDiagnosisResponse>(key);
}

export function getSubjectDiagnosis(
  subjectId: string,
  options: { moduleId?: string; days?: 7 | 30; workspaceId?: string; allWorkspaces?: boolean; force?: boolean } = {},
): Promise<SubjectDiagnosisResponse> {
  const allWorkspaces =
    options.allWorkspaces ?? (options.workspaceId === "*" || options.workspaceId === undefined);
  const query: Record<string, unknown> = {
    days: options.days ?? 30,
    timezone: resolveTz(),
    all_workspaces: allWorkspaces,
  };
  if (options.moduleId) query.module_id = options.moduleId;
  const key = subjectDiagnosisCacheKey(subjectId, options);
  return withClientCache<SubjectDiagnosisResponse>(
    key,
    async () => {
      const res = (await apiRequest(
        "get",
        "/api/question-notebook/practice/subjects/{subject_id}/diagnosis" as never,
        {
          workspaceId: normalizeWorkspaceArg(options.workspaceId),
          path: { subject_id: subjectId },
          query,
        } as never,
      )) as unknown as SubjectDiagnosisResponse;
      writeReviewSwrStorage(key, res);
      return res;
    },
    { ttlMs: 30_000, scope: "account", force: options.force },
  );
}

export async function launchPrereqDetour(
  subjectId: string,
  body: LaunchPrereqDetourRequest,
  workspaceId?: string,
): Promise<LaunchPrereqDetourResponse> {
  const allWorkspaces = workspaceId === "*" || workspaceId === undefined;
  const res = (await apiRequest(
    "post",
    "/api/question-notebook/practice/subjects/{subject_id}/launch-prereq-detour" as never,
    {
      workspaceId: normalizeWorkspaceArg(workspaceId),
      path: { subject_id: subjectId },
      query: { all_workspaces: allWorkspaces },
      body,
    } as never,
  )) as unknown as LaunchPrereqDetourResponse;
  invalidateReviewOverviewCache();
  return res;
}

export function getPracticeHistory(
  params: PracticeHistoryQuery = {},
  workspaceId?: string,
): Promise<PracticeHistoryPageResponse> {
  const query: Record<string, unknown> = {
    timezone: resolveTz(),
    all_workspaces: params.all_workspaces ?? workspaceId === "*",
    limit: params.limit ?? 30,
  };
  if (params.grade_band) query.grade_band = params.grade_band;
  if (params.subject_id !== undefined && params.subject_id !== "") query.subject_id = params.subject_id;
  if (params.grade_band === "custom" && params.subject_id === "") query.subject_id = "";
  if (params.module_id) query.module_id = params.module_id;
  if (params.kc_id) query.kc_id = params.kc_id;
  if (params.misconception_code) query.misconception_code = params.misconception_code;
  if (params.course_id) query.course_id = params.course_id;
  if (params.material_id) query.material_id = params.material_id;
  if (params.verdict && params.verdict !== "all") query.verdict = params.verdict;
  if (params.source && params.source !== "all") query.source = params.source;
  if (typeof params.date_from === "number") query.date_from = params.date_from;
  if (typeof params.date_to === "number") query.date_to = params.date_to;
  if (params.has_handwriting) query.has_handwriting = true;
  if (params.search) query.search = params.search;
  if (params.session_run_id) query.session_run_id = params.session_run_id;
  if (params.include_undone) query.include_undone = true;
  if (params.group_by) query.group_by = params.group_by;
  if (params.cursor) query.cursor = params.cursor;

  return apiRequest(
    "get",
    "/api/question-notebook/practice/history" as never,
    {
      workspaceId: normalizeWorkspaceArg(workspaceId),
      query,
    } as never,
  ) as unknown as Promise<PracticeHistoryPageResponse>;
}

export function getQuestionAttemptArchive(
  entryId: number,
  workspaceId?: string,
): Promise<QuestionAttemptArchiveResponse> {
  return apiRequest(
    "get",
    "/api/question-notebook/practice/questions/{entry_id}/attempts" as never,
    {
      workspaceId: normalizeWorkspaceArg(workspaceId),
      path: { entry_id: entryId },
      query: { timezone: resolveTz() },
    } as never,
  ) as unknown as Promise<QuestionAttemptArchiveResponse>;
}

export function buildAttemptArtifactImageUrl(
  artifactId: string,
  imageId: string,
  workspaceId?: string,
): string {
  const path = `/api/question-notebook/practice/artifacts/${encodeURIComponent(artifactId)}/image/${encodeURIComponent(imageId)}`;
  const ws = normalizeWorkspaceArg(workspaceId);
  return ws === undefined ? path : scopedUrl(path, ws);
}

export async function patchEntryTaxonomy(
  entryId: number,
  body: EntryTaxonomyUpdateRequest,
  workspaceId?: string,
): Promise<EntryTaxonomyUpdateResponse> {
  const res = (await apiRequest(
    "patch",
    "/api/question-notebook/practice/entries/{entry_id}/taxonomy" as never,
    {
      workspaceId: normalizeWorkspaceArg(workspaceId),
      path: { entry_id: entryId },
      body,
    } as never,
  )) as unknown as EntryTaxonomyUpdateResponse;
  invalidateReviewOverviewCache();
  return res;
}

export async function updateEntryKcAndTaxonomy(
  entryId: number,
  body: EntryTaxonomyUpdateRequest,
  workspaceId?: string,
): Promise<EntryTaxonomyUpdateResponse> {
  const res = (await apiRequest(
    "put",
    "/api/question-notebook/practice/entries/{entry_id}/kc" as never,
    {
      workspaceId: normalizeWorkspaceArg(workspaceId),
      path: { entry_id: entryId },
      body,
    } as never,
  )) as unknown as EntryTaxonomyUpdateResponse;
  invalidateReviewOverviewCache();
  return res;
}

export function scopedPracticeSummaryCacheKey(
  scope: ApiScopeFilterParams,
  workspaceId?: string,
): string {
  return `review:summary:${workspaceId ?? "*"}:${JSON.stringify({
    course_id: scope.course_id ?? "",
    grade_band: scope.grade_band ?? "",
    subject_id: scope.subject_id ?? "",
    module_id: scope.module_id ?? "",
    kc_id: scope.kc_id ?? "",
    misconception_code: scope.misconception_code ?? "",
    material_id: scope.material_id ?? "",
  })}`;
}

export function readCachedScopedPracticeSummary(
  scope: ApiScopeFilterParams,
  workspaceId?: string,
): PracticeSummary | undefined {
  return readClientCache<PracticeSummary>(
    scopedPracticeSummaryCacheKey(scope, workspaceId),
    { scope: "account", allowStale: true },
  );
}

export function invalidateReviewOverviewCache(): void {
  invalidateClientCache("review:");
  clearReviewSwrStorage();
}

export function getScopedPracticeSummary(
  scope: ApiScopeFilterParams,
  workspaceId?: string,
  options?: { force?: boolean },
): Promise<PracticeSummary> {
  const query: Record<string, unknown> = {
    timezone: resolveTz(),
    course_id: scope.course_id ?? "",
    all_workspaces: workspaceId === "*",
  };
  if (scope.grade_band) query.grade_band = scope.grade_band;
  if (scope.subject_id !== undefined && scope.subject_id !== "") query.subject_id = scope.subject_id;
  if (scope.module_id) query.module_id = scope.module_id;
  if (scope.kc_id) query.kc_id = scope.kc_id;
  if (scope.misconception_code) query.misconception_code = scope.misconception_code;
  if (scope.material_id) query.material_id = scope.material_id;

  return withClientCache<PracticeSummary>(
    scopedPracticeSummaryCacheKey(scope, workspaceId),
    () =>
      apiRequest(
        "get",
        "/api/question-notebook/practice/summary" as never,
        {
          workspaceId: normalizeWorkspaceArg(workspaceId),
          query,
        } as never,
      ) as unknown as Promise<PracticeSummary>,
    { ttlMs: 15_000, scope: "account", force: options?.force },
  );
}

export function prepareScopedDailySession(
  body: ApiScopeFilterParams & {
    mode?: ReviewPracticeMode | "daily";
    limit?: number;
    language?: string;
    all_workspaces?: boolean;
    allow_manual_review_override?: boolean;
  },
  workspaceId?: string,
): Promise<DailySessionPrepareResponse> {
  const normalizedMode = body.mode === "interleaved" ? "daily" : body.mode;
  return apiRequest(
    "post",
    "/api/question-notebook/practice/daily-session/prepare" as never,
    {
      workspaceId: normalizeWorkspaceArg(workspaceId),
      body: {
        timezone: resolveTz(),
        all_workspaces: workspaceId === "*",
        ...body,
        ...(normalizedMode ? { mode: normalizedMode } : {}),
      },
    } as never,
  ) as unknown as Promise<DailySessionPrepareResponse>;
}

export function getScopedPracticeQueue(
  scope: ApiScopeFilterParams,
  options: {
    workspaceId?: string;
    limit?: number;
    allowManualOverride?: boolean;
    mode?: ReviewPracticeMode;
  } = {},
): Promise<Array<{ entry: { id: number }; state: Record<string, unknown>; content_workspace_id?: string; content_workspace_name?: string }>> {
  const query: Record<string, unknown> = {
    timezone: resolveTz(),
    course_id: scope.course_id ?? "",
    all_workspaces: options.workspaceId === "*",
  };
  if (options.limit && options.limit > 0) query.limit = Math.floor(options.limit);
  if (options.allowManualOverride) query.allow_manual_review_override = true;
  if (options.mode) query.mode = options.mode;
  if (scope.grade_band) query.grade_band = scope.grade_band;
  if (scope.subject_id) query.subject_id = scope.subject_id;
  if (scope.module_id) query.module_id = scope.module_id;
  if (scope.kc_id) query.kc_id = scope.kc_id;
  if (scope.misconception_code) query.misconception_code = scope.misconception_code;
  if (scope.material_id) query.material_id = scope.material_id;

  return apiRequest(
    "get",
    "/api/question-notebook/practice/queue" as never,
    {
      workspaceId: normalizeWorkspaceArg(options.workspaceId),
      query,
    } as never,
  ) as unknown as Promise<Array<{ entry: { id: number }; state: Record<string, unknown>; content_workspace_id?: string; content_workspace_name?: string }>>;
}

export function listScopedNotebookEntries(
  filter: NotebookEntryFilter & {
    grade_band?: string;
    subject_id?: string;
    module_id?: string;
  },
  workspaceId?: string,
): Promise<NotebookEntryListResponse> {
  const query: Record<string, unknown> = {};
  if (filter.mistakes_only) query.mistakes_only = true;
  if (filter.category_id !== undefined) query.category_id = filter.category_id;
  if (filter.uncategorized) query.uncategorized = true;
  if (filter.bookmarked !== undefined) query.bookmarked = filter.bookmarked;
  if (filter.is_correct !== undefined && filter.is_correct !== null) {
    query.is_correct = filter.is_correct;
  }
  if (filter.source) query.source = filter.source;
  if (filter.material_id) query.material_id = filter.material_id;
  if (filter.section_id) query.section_id = filter.section_id;
  if (filter.assessment_type) query.assessment_type = filter.assessment_type;
  if (filter.result) query.result = filter.result;
  if (filter.mastery_path_id) query.mastery_path_id = filter.mastery_path_id;
  if (filter.knowledge_point_id) query.knowledge_point_id = filter.knowledge_point_id;
  if (filter.resolved !== undefined) query.resolved = filter.resolved;
  if (filter.score_trend) query.score_trend = filter.score_trend;
  if (filter.search) query.search = filter.search;
  if (filter.sort) query.sort = filter.sort;
  if (filter.limit !== undefined) query.limit = filter.limit;
  if (filter.offset !== undefined) query.offset = filter.offset;
  if (filter.course_id) query.course_id = filter.course_id;
  if (filter.grade_band) query.grade_band = filter.grade_band;
  if (filter.subject_id !== undefined && filter.subject_id !== "") query.subject_id = filter.subject_id;
  if (filter.grade_band === "custom" && filter.subject_id === "") query.subject_id = "";
  if (filter.module_id) query.module_id = filter.module_id;

  return apiRequest(
    "get",
    "/api/question-notebook/entries" as never,
    {
      workspaceId: normalizeWorkspaceArg(workspaceId),
      query,
    } as never,
  ) as unknown as Promise<NotebookEntryListResponse>;
}

export function getScopedQuestionBankStats(
  filter: {
    course_id?: string;
    grade_band?: string;
    subject_id?: string;
    module_id?: string;
  },
  workspaceId?: string,
): Promise<QuestionBankStats> {
  const query: Record<string, unknown> = {};
  if (filter.course_id) query.course_id = filter.course_id;
  if (filter.grade_band) query.grade_band = filter.grade_band;
  if (filter.subject_id !== undefined && filter.subject_id !== "") {
    query.subject_id = filter.subject_id;
  }
  if (filter.grade_band === "custom" && filter.subject_id === "") {
    query.subject_id = "";
  }
  if (filter.module_id) query.module_id = filter.module_id;

  return apiRequest(
    "get",
    "/api/question-notebook/stats" as never,
    {
      workspaceId: normalizeWorkspaceArg(workspaceId),
      query,
    } as never,
  ) as unknown as Promise<QuestionBankStats>;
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

export interface ReviewWorkbenchBootstrapResponse {
  subjects_overview: SubjectsOverviewResponse;
  practice_summary: PracticeSummary;
  staged_cards: StagedCardListResponse | null;
  today_queue: UnifiedTodayQueue | null;
  reminder_prefs: ReviewReminderPrefs | null;
  pre_review_pitfall?: PreReviewPitfallCardPayload | null;
  degraded_widgets?: string[];
}

export interface ReviewWorkbenchBootstrapOptions {
  workspaceId?: string;
  allWorkspaces?: boolean;
  timezone?: string;
  stagedLimit?: number;
  includeToday?: boolean;
  force?: boolean;
  useFallback?: boolean;
}

function hasNarrowApiScope(scope: ApiScopeFilterParams): boolean {
  return Boolean(
    scope.grade_band ||
      scope.subject_id !== undefined ||
      scope.module_id ||
      scope.kc_id ||
      scope.misconception_code ||
      scope.course_id ||
      scope.material_id,
  );
}

export function stagedCardsCacheKey(limit = 12): string {
  return `review:staged-cards:${limit}`;
}

export function unifiedTodayQueueCacheKey(workspaceId?: string): string {
  return `review:today-queue:${workspaceId ?? "*"}`;
}

export function reminderPrefsCacheKey(workspaceId?: string): string {
  return `review:reminder-prefs:${workspaceId ?? ""}`;
}

export async function seedWorkbenchBootstrapCaches(
  data: ReviewWorkbenchBootstrapResponse,
  scope: ApiScopeFilterParams = {},
  options: ReviewWorkbenchBootstrapOptions = {},
): Promise<void> {
  const allWorkspaces =
    options.allWorkspaces ??
    (options.workspaceId === "*" || options.workspaceId === undefined);
  const ovKey = subjectsOverviewCacheKey({
    workspaceId: options.workspaceId,
    allWorkspaces,
  });
  const sumKey = scopedPracticeSummaryCacheKey(scope, options.workspaceId);
  const stagedLimit = options.stagedLimit ?? 12;
  const reminderWs =
    options.workspaceId === "*" || options.workspaceId === undefined
      ? activeWorkspaceId()
      : options.workspaceId;

  const tasks: Array<Promise<unknown>> = [];
  if (data.subjects_overview) {
    writeReviewSwrStorage(ovKey, data.subjects_overview);
    tasks.push(
      withClientCache(ovKey, () => Promise.resolve(data.subjects_overview), {
        ttlMs: 30_000,
        scope: "account",
        force: true,
      }),
    );
  }
  if (data.practice_summary) {
    tasks.push(
      withClientCache(sumKey, () => Promise.resolve(data.practice_summary), {
        ttlMs: 15_000,
        scope: "account",
        force: true,
      }),
    );
  }
  if (data.staged_cards) {
    tasks.push(
      withClientCache(
        stagedCardsCacheKey(stagedLimit),
        () => Promise.resolve(data.staged_cards as StagedCardListResponse),
        { ttlMs: 15_000, scope: "account", force: true },
      ),
    );
  }
  if (data.today_queue) {
    tasks.push(
      withClientCache(
        unifiedTodayQueueCacheKey(options.workspaceId),
        () => Promise.resolve(data.today_queue as UnifiedTodayQueue),
        { ttlMs: 15_000, scope: "account", force: true },
      ),
    );
  }
  if (data.reminder_prefs) {
    tasks.push(
      withClientCache(
        reminderPrefsCacheKey(reminderWs),
        () => Promise.resolve(data.reminder_prefs as ReviewReminderPrefs),
        { ttlMs: 30_000, scope: "account", force: true },
      ),
    );
  }
  await Promise.all(tasks);
}

function isAuthBootstrapError(err: unknown): boolean {
  if (err instanceof ApiError) {
    return err.status === 401 || err.status === 403;
  }
  if (err && typeof err === "object" && "status" in err) {
    const status = (err as { status?: unknown }).status;
    return status === 401 || status === 403;
  }
  return false;
}

export async function getWorkbenchBootstrap(
  scope: ApiScopeFilterParams = {},
  options: ReviewWorkbenchBootstrapOptions = {},
): Promise<ReviewWorkbenchBootstrapResponse> {
  const allWorkspaces =
    options.allWorkspaces ??
    (options.workspaceId === "*" || options.workspaceId === undefined);
  const includeToday = options.includeToday ?? true;
  const stagedLimit = options.stagedLimit ?? 12;
  const timezone = options.timezone || resolveTz();

  const query: Record<string, unknown> = {
    timezone,
    all_workspaces: allWorkspaces,
    staged_limit: stagedLimit,
    include_today: includeToday,
  };
  if (options.workspaceId && options.workspaceId !== "*") {
    query.workspace_id = options.workspaceId;
  }
  if (scope.course_id) query.course_id = scope.course_id;
  if (scope.grade_band) query.grade_band = scope.grade_band;
  if (scope.subject_id !== undefined && scope.subject_id !== "") {
    query.subject_id = scope.subject_id;
  }
  if (scope.grade_band === "custom" && scope.subject_id === "") {
    query.subject_id = "";
  }
  if (scope.module_id) query.module_id = scope.module_id;
  if (scope.kc_id) query.kc_id = scope.kc_id;
  if (scope.misconception_code) {
    query.misconception_code = scope.misconception_code;
  }

  try {
    const res = (await apiRequest(
      "get",
      "/api/question-notebook/practice/workbench-bootstrap" as never,
      {
        workspaceId: normalizeWorkspaceArg(options.workspaceId),
        skipAuthRedirect: true,
        query,
      } as never,
    )) as unknown as ReviewWorkbenchBootstrapResponse;

    if (res && res.subjects_overview && res.practice_summary) {
      await seedWorkbenchBootstrapCaches(res, scope, options);
      return res;
    }
    throw new Error("Invalid workbench bootstrap payload");
  } catch (err) {
    if (isAuthBootstrapError(err) || options.useFallback === false) {
      throw err;
    }
    /* Fall back to the 5 parallel endpoints if workbench-bootstrap returns 404/unavailable. */
  }

  const narrow = hasNarrowApiScope(scope);
  const reminderWs =
    options.workspaceId === "*" || options.workspaceId === undefined
      ? activeWorkspaceId()
      : options.workspaceId;

  const overviewPromise = getSubjectsOverview({
    workspaceId: options.workspaceId,
    allWorkspaces,
    timezone,
    force: options.force,
  });
  const summaryPromise = narrow
    ? getScopedPracticeSummary(scope, options.workspaceId, {
        force: options.force,
      })
    : getPracticeSummary("", options.workspaceId);

  if (!includeToday) {
    const [subjects_overview, practice_summary] = await Promise.all([
      overviewPromise,
      summaryPromise,
    ]);
    const out: ReviewWorkbenchBootstrapResponse = {
      subjects_overview,
      practice_summary,
      staged_cards: null,
      today_queue: null,
      reminder_prefs: null,
    };
    await seedWorkbenchBootstrapCaches(out, scope, options);
    return out;
  }

  const [ovRes, sumRes, stagedRes, queueRes, prefsRes] = await Promise.allSettled([
    overviewPromise,
    summaryPromise,
    fetchStagedCards(stagedLimit),
    getUnifiedTodayQueue(options.workspaceId),
    fetchReviewReminderPrefs(reminderWs),
  ]);

  if (ovRes.status === "rejected") throw ovRes.reason;
  if (sumRes.status === "rejected") throw sumRes.reason;

  const degraded_widgets: string[] = [];
  const staged_cards = stagedRes.status === "fulfilled" ? stagedRes.value : null;
  if (stagedRes.status === "rejected") degraded_widgets.push("staged_cards");
  const today_queue = queueRes.status === "fulfilled" ? queueRes.value : null;
  if (queueRes.status === "rejected") degraded_widgets.push("today_queue");
  const reminder_prefs = prefsRes.status === "fulfilled" ? prefsRes.value : null;
  if (prefsRes.status === "rejected") degraded_widgets.push("reminder_prefs");

  const out: ReviewWorkbenchBootstrapResponse = {
    subjects_overview: ovRes.value,
    practice_summary: sumRes.value,
    staged_cards,
    today_queue,
    reminder_prefs,
    ...(degraded_widgets.length ? { degraded_widgets } : {}),
  };
  await seedWorkbenchBootstrapCaches(out, scope, options);
  return out;
}
