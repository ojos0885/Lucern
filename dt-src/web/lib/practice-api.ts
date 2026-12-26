import { apiRequest, type ResponseData } from "@/shared/api/typed-client";
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'
import { apiFetch, apiUrl, type RequestOptions } from '@/lib/api'
import { VARIANT_TIMEOUT_MS } from './practice-model-status'
import { dedupedFetch, invalidateDedupedFetch } from '@/lib/focus-revalidate'
import { recoveryPrincipalVersion } from '@/lib/recovery-principal'
import type { NotebookEntry } from '@/lib/notebook-api'
import {
  publishMomentumUpdate,
  type AlchemySandbox,
  type FeynmanDefuseResult,
  type MomentumState,
  type RewardPulse,
  type RoundRecap,
  type StepAuditChallenge,
  type TriadLockChallenge,
  type XpEventResult,
} from '@/lib/feedback-experience'
import {
  currentClientClock,
  getGrowthOverview,
  publishGrowthOverview,
  publishGrowthPulse,
  type GrowthOverview,
  type GrowthXpEventKind,
  type GrowthKeepsake,
  type UnlockedAchievementNotice,
} from '@/lib/growth-api'

const ROOT = '/api/question-notebook/practice'
export type PracticeRating = 'again' | 'hard' | 'good' | 'easy'
export type PracticeConfidence = 'guess' | 'unsure' | 'certain'
export interface PracticeStudyTarget {
  exam_date: string | null
  exam_source: string
  days_to_exam: number | null
  daily_budget: number
  new_cards_per_day?: number
  extra_new_today?: number
  desired_retention: number
  base_retention?: number
  safe_dr_clamped?: boolean
  vacation_active?: boolean
  vacation_start_date?: string | null
  vacation_until?: string | null
  vacation_days?: number | null
  vacation_daily_cap?: number
  vacation_note?: string
  vacation_suppressed_due_count?: number
  needs_post_vacation_ramp?: boolean
}
export interface PracticeSummary {
  total: number
  mistakes: number
  due: number
  overdue: number
  reviewed_today: number
  unseen_bank_total?: number
  new_cards_per_day?: number
  new_completed_today?: number
  extra_new_today?: number
  new_available?: number
  new_throttled_by_reviews?: boolean
  next_due_at: number | null
  day_end: number
  timezone: string
  avg_retrievability?: number
  projected_retrievability?: number
  reviewed_due_count?: number
  reviewed_due_retrievability?: number | null
  exam_date?: string | null
  exam_source?: string
  days_to_exam?: number | null
  daily_budget?: number
  desired_retention?: number
  safe_dr_clamped?: boolean
  pre_exam_coverage_pct?: number
  overview_only_no_debt?: boolean
  suppressed_due_count?: number
  active_goal_tier?: string | null
  unavailable_workspaces?: string[]
  vacation_active?: boolean
  vacation_start_date?: string | null
  vacation_until?: string | null
  vacation_days?: number | null
  vacation_daily_cap?: number
  vacation_note?: string
  vacation_suppressed_due_count?: number
  needs_post_vacation_ramp?: boolean
  fire_saved_reviews_7d?: number
}
export interface PracticeRef {
  id: number
  content_workspace_id?: string
  content_workspace_name?: string
}
export type PracticeQuestion = ResponseData<"get","/api/question-notebook/practice/questions/{entry_id}">;
export interface PracticeCheckMisconception {
  code: string
  tag: string
  reason: string
  bridge: string
  source?: string
}
export interface PracticeCheckPrereqRootCause {
  path_id: string
  current_kp_id: string
  current_kp_name: string
  prereq_kp_id: string
  prereq_kp_name: string
  prereq_mastery: number
  lapses: number
  causal_bridge: string
  quick_drill_prompt: string
}
export type PracticeCheckResponse = ResponseData<"post","/api/question-notebook/practice/questions/{entry_id}/check">;
export type PracticeMetric = 'questions' | 'mistakes' | 'reviews'
export type PracticeCounts = Record<PracticeMetric, number> & {
  /** H2 accuracy inputs (daily and totals; source rows may omit them).
   *  `graded` counts attempts with a verdict, excluding ones where the answer
   *  had been revealed; `revealed` is that excluded count. */
  graded?: number
  correct?: number
  revealed?: number
}
export interface PracticeCalibration {
  samples: number
  brier_score: number | null
  calibration_accuracy_pct: number | null
  hypercorrection_traps: number
  lucky_guesses_intercepted: number
  overconfidence_rate: number
}
export interface DelayedRetentionBucket {
  key: string
  label: string
  samples: number
  hits: number
  rate_pct: number | null
}
export interface DelayedRetentionMetrics {
  samples: number
  hits: number
  rate_pct: number | null
  sufficient_samples: boolean
  buckets: DelayedRetentionBucket[]
}
export interface TransferMasteryMetrics {
  samples: number
  passed: number
  rate_pct: number | null
  sufficient_samples: boolean
}
export interface SchedulerCalibrationBin {
  label: string
  samples: number
  predicted_avg_pct: number | null
  actual_avg_pct: number | null
}
export interface SchedulerCalibrationMetrics {
  samples: number
  log_loss: number | null
  expected_calibration_error: number | null
  sufficient_samples: boolean
  bins: SchedulerCalibrationBin[]
}
export interface LocalExperimentArmMetrics {
  kcs: number
  delayed_samples: number
  delayed_hits?: number
  delayed_rate_pct: number | null
  transfer_samples: number
  transfer_hits?: number
  transfer_rate_pct: number | null
}
export interface LocalExperimentSummary {
  experiment_id: string
  title_zh: string
  title_en: string
  treatment_label_zh: string
  treatment_label_en: string
  control_label_zh: string
  control_label_en: string
  enabled: boolean
  override: 'auto' | 'treatment' | 'control' | string
  treatment: LocalExperimentArmMetrics
  control: LocalExperimentArmMetrics
  sufficient_samples: boolean
  min_samples_per_arm?: number
  posterior_prob_treatment_better_pct?: number | null
}
export interface TutorGuardMetrics {
  problem_turns: number
  leaked_turns: number
  first_turn_leakage_rate_pct: number | null
  try_first_turns: number
  student_try_first_rate_pct: number | null
  consistency_mismatches: number
}
export interface RoiWeaknessSummary {
  kc_id: string
  kc_label: string
  mastery_pct: number
  retrievability_pct: number
  due_cards: number
  lapses: number
  roi_score: number
  status: string
  action_href: string
}
export interface PracticeNorthStar {
  delayed_retention: DelayedRetentionMetrics
  transfer_mastery: TransferMasteryMetrics
  scheduler_calibration: SchedulerCalibrationMetrics
  tutor_guard?: TutorGuardMetrics
  experiments: LocalExperimentSummary[]
  top_roi_weaknesses?: RoiWeaknessSummary[]
}
export interface PracticeAnalytics {
  timezone: string
  days: number
  start_date: string
  end_date: string
  updated_at: number
  daily: (PracticeCounts & { date: string })[]
  sources: (PracticeCounts & { source: string })[]
  totals: PracticeCounts
  calibration?: PracticeCalibration
  north_star?: PracticeNorthStar
}
export const updateLocalExperiment = (
  experimentId: string,
  body: { enabled?: boolean; override?: 'auto' | 'treatment' | 'control' },
  workspaceId?: string
) =>
  apiRequest("put", "/api/question-notebook/practice/experiments/{experiment_id}", { workspaceId: workspaceId === '*' ? '' : workspaceId, path: {"experiment_id": experimentId}, body: body })
export interface UnifiedQueueItem {
  kind: 'practice' | 'mastery' | 'sprint'
  id: string
  kc_id: string
  kc_label: string
  title: string
  subtitle: string
  retrievability: number | null
  p_mastery: number | null
  href: string
}
export interface CanonicalKcMastery {
  kc_id: string
  label: string
  p_mastery: number
  verified_attempts: number
  card_count: number
  due_count: number
  avg_retrievability: number | null
  next_review_at: number | null
  status: 'mastered' | 'in_progress' | 'weak' | string
}
export type UnifiedTodayQueue = ResponseData<"get","/api/question-notebook/practice/today-queue">;
export const getUnifiedTodayQueue = (workspaceId?: string) => {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  const scopedWs = workspaceId === '*' ? '' : (workspaceId ?? '')
  const key = `unified-today-queue:${recoveryPrincipalVersion()}:${scopedWs}:${tz}`
  return dedupedFetch(
    key,
    () =>
      apiRequest("get", "/api/question-notebook/practice/today-queue", { workspaceId: workspaceId === '*' ? '' : workspaceId, query: {"timezone": tz} }),
    5_000,
  )
}
export const getPracticeAnalytics = (courseId = '', days = 30, workspaceId?: string) =>
  request<PracticeAnalytics>(
    `/analytics?${params(courseId)}&days=${days}&all_workspaces=${workspaceId === '*'}`,
    undefined,
    workspaceId === '*' ? '' : workspaceId
  )
export interface ImportPreview {
  token: string | null
  total: number
  valid: number
  source_total?: number
  truncated?: boolean
  omitted_count?: number
  match_only_count?: number
  max_rows?: number
  revlog_cards_detected?: number
  revlog_omitted_count?: number
  warnings?: string[]
  errors: { row: number; message: string }[]
  samples: { question: string; question_type: string; correct_answer: string; tags: string[] }[]
}
export class PracticeRequestError extends Error {
  constructor(
    message: string,
    public status: number,
    public code?: string,
    public retryable?: boolean
  ) {
    super(message)
  }
}
async function request<T>(path: string, init?: RequestOptions, workspaceId?: string): Promise<T> {
  const response = await apiFetch(
    apiUrl(workspaceId === undefined ? `${ROOT}${path}` : scopedUrl(`${ROOT}${path}`, workspaceId)),
    { cache: 'no-store', ...init }
  )
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    // The hint endpoints explain themselves in a structured detail; keep both
    // the human message and the machine fields so the UI can offer a retry
    // only when the server says one could help.
    const detail = (body as { detail?: unknown }).detail
    const structured = detail && typeof detail === 'object' ? (detail as {
      message?: string
      code?: string
      retryable?: boolean
    }) : undefined
    throw new PracticeRequestError(
      structured?.message ||
        (typeof detail === 'string' ? detail : `Request failed: ${response.status}`),
      response.status,
      structured?.code,
      structured?.retryable
    )
  }
  return response.json() as Promise<T>
}
const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})
function params(courseId = ''): string {
  return new URLSearchParams({
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
    course_id: courseId,
  }).toString()
}
export const getPracticeSummary = (courseId = '', workspaceId?: string) =>
  request<PracticeSummary>(
    `/summary?${params(courseId)}&all_workspaces=${workspaceId === '*'}`,
    undefined,
    workspaceId === '*' ? '' : workspaceId
  )
export const getPracticeQueue = (
  courseId = '',
  workspaceId?: string,
  limit?: number,
  allowManualOverride = false
) => {
  const limitParam =
    typeof limit === 'number' && Number.isFinite(limit) && limit > 0
      ? `&limit=${Math.floor(limit)}`
      : ''
  const overrideParam = allowManualOverride ? '&allow_manual_review_override=true' : ''
  return request<PracticeQuestion[]>(
    `/queue?${params(courseId)}&all_workspaces=${workspaceId === '*'}${limitParam}${overrideParam}`,
    undefined,
    workspaceId === '*' ? '' : workspaceId
  )
}
export const getPracticeQuestion = (id: number, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/questions/{entry_id}", { workspaceId: workspaceId, path: {"entry_id": id} })
export const checkPracticeAnswer = (
  id: number,
  answer: string,
  workspaceId?: string,
  language?: string,
  pyodideStdout?: string
) => {
  const body: Record<string, string> = { answer }
  if (language) body.language = language
  if (pyodideStdout !== undefined) body.pyodide_stdout = pyodideStdout
  return apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/check", { workspaceId: workspaceId, path: {"entry_id": id}, body: body })
}
export const getPracticeStudyTarget = (workspaceId?: string) => {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return apiRequest("get", "/api/question-notebook/practice/study-target", { workspaceId: workspaceId === '*' ? '' : workspaceId, query: {"timezone": tz} })
}
export const updatePracticeStudyTarget = (
  body: {
    exam_date?: string | null
    daily_budget?: number
    new_cards_per_day?: number
    add_extra_new_today?: number
    desired_retention?: number
  },
  workspaceId?: string
) => {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return apiRequest("put", "/api/question-notebook/practice/study-target", { workspaceId: workspaceId === '*' ? '' : workspaceId, body: { ...body, timezone: tz } })
}
export const savePracticeReview = (
  id: number,
  body: {
    request_id: string
    version: number
    rating: PracticeRating
    answer: string
    self_report?: boolean
    grade_token?: string
    confidence?: PracticeConfidence
    timezone?: string
    partner_id?: string
    language?: string
    response_time_ms?: number
    manual_rating?: boolean
  },
  workspaceId?: string
) => {
  const tz = body.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/review", { workspaceId: workspaceId, path: {"entry_id": id}, body: { ...body, timezone: tz } }).then((res) => {
    invalidateDedupedFetch('unified-today-queue:')
    void getGrowthOverview(workspaceId)
      .then((ov) => publishGrowthOverview(ov))
      .catch(() => {})
    return res
  })
}
export const overridePracticeFluency = (id: number, requestId: string, workspaceId?: string) =>
  apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/fluency-override", { workspaceId: workspaceId, path: {"entry_id": id}, body: { request_id: requestId } })
export function previewPracticeImport(file: File, target: 'bank' | 'mistakes', courseId = '', options: { signal?: AbortSignal; workspaceId?: string } = {}) {
  const data = new FormData()
  data.append('file', file)
  data.append('target', target)
  data.append('course_id', courseId)
  return request<ImportPreview>('/import/preview', { method: 'POST', body: data, signal: options.signal }, options.workspaceId)
}
export const commitPracticeImport = (token: string, includeEntryIds = false, options: { signal?: AbortSignal; workspaceId?: string } = {}) =>
  request<{ created: number; duplicates: number; entry_ids?: number[] }>('/import/commit',
    { ...json({ token, include_entry_ids: includeEntryIds }), signal: options.signal }, options.workspaceId).then((res) => {
    invalidateDedupedFetch('unified-today-queue:')
    return res
  })
export async function downloadPracticeTemplate(format: 'csv' | 'xlsx') {
  const response = await apiFetch(apiUrl(`${ROOT}/import/template?format=${format}`))
  if (!response.ok) throw new Error(`Request failed: ${response.status}`)
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `practice-template.${format}`
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// ---- T6 graded hints -------------------------------------------------------
export type PracticeHint = ResponseData<"get","/api/question-notebook/practice/questions/{entry_id}/hint">;
export type PracticeHintState = ResponseData<"get","/api/question-notebook/practice/questions/{entry_id}/hint-state">;
export const getPracticeHint = (id: number, level: 1 | 2, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/questions/{entry_id}/hint", { workspaceId: workspaceId, path: {"entry_id": id}, query: {"level": level} })
export const revealPracticeSolution = (id: number, workspaceId?: string) =>
  apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/reveal", { workspaceId: workspaceId, path: {"entry_id": id}, body: { confirm: true } })
export const getPracticeHintState = (id: number, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/questions/{entry_id}/hint-state", { workspaceId: workspaceId, path: {"entry_id": id} })

/** Stored reference answer — only fetched after the learner asks to see it. */
export type PracticeReference = ResponseData<"post","/api/question-notebook/practice/questions/{entry_id}/reference">;
export const getPracticeReference = (
  id: number,
  workspaceId?: string,
  phase?: 'pre_attempt_peek' | 'post_attempt_flip'
) =>
  apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/reference", { workspaceId: workspaceId, path: {"entry_id": id}, body: phase ? { phase } : {} })

// ---- T7 mastery evidence ---------------------------------------------------
export type MasteryState = 'independent' | 'pending' | 'hinted' | 'revealed' | 'unmastered' | 'unattempted' | 'self_marked'
export type PracticeEvidence = ResponseData<"get","/api/question-notebook/practice/questions/{entry_id}/evidence">;
export type EvidenceSummary = ResponseData<"get","/api/question-notebook/practice/evidence/summary">;
export const getPracticeEvidence = (id: number, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/questions/{entry_id}/evidence", { workspaceId: workspaceId, path: {"entry_id": id} })
export const markPracticeMastery = (id: number, mastered: boolean, workspaceId?: string) =>
  apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/mastery-mark", { workspaceId: workspaceId, path: {"entry_id": id}, body: { mastered } })
export const getEvidenceSummary = (workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/evidence/summary", { workspaceId: workspaceId })

export interface EvidenceGroup {
  key: string
  label: string
  total: number
  counts: Record<string, number>
  rates: Record<string, number>
  denominator: number
}
export type EvidenceGroupedSummary = ResponseData<"get","/api/question-notebook/practice/evidence/summary/grouped">;
export const EVIDENCE_BATCH_LIMIT = 200
export type EvidenceBatchPage = ResponseData<"get","/api/question-notebook/practice/evidence/batch">;
export const getEvidenceBatch = (ids: number[], workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/evidence/batch", { workspaceId: workspaceId, query: {"entry_ids": ids.join(',')} })
export const getEvidenceGroups = (groupBy: 'chapter' | 'topic', workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/evidence/summary/grouped", { workspaceId: workspaceId, query: {"group_by": groupBy} })

// ---- T15 corrections -------------------------------------------------------
export type PracticeUndoResult = ResponseData<"post","/api/question-notebook/practice/questions/{entry_id}/undo">;

/** Undo the latest recorded attempt; the server restores the state it replaced. */
export const undoPracticeReview = (id: number, requestId: string, workspaceId?: string) =>
  apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/undo", { workspaceId: workspaceId, path: {"entry_id": id}, body: { request_id: requestId } }).then((res) => {
    invalidateDedupedFetch('unified-today-queue:')
    return res
  })

export type AppealReason = 'condition_missing' | 'calculation_error' | 'proof_gap' | 'other'

export type PracticeAppeal = ResponseData<"post","/api/question-notebook/practice/questions/{entry_id}/appeal">;

/** 「我认为判错了」 — the recorded answer and verdict are kept as evidence. */
export const appealPracticeReview = (
  id: number,
  body: { reason: AppealReason; note?: string; request_id?: string; answer?: string },
  workspaceId?: string
) => apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/appeal", { workspaceId: workspaceId, path: {"entry_id": id}, body: body })

export const listPracticeAppeals = (id: number, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/questions/{entry_id}/appeals", { workspaceId: workspaceId, path: {"entry_id": id} })

// ---- Stage 1 momentum, step-audit & honest round recap ---------------------
export const getPracticeMomentum = (workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/momentum", { workspaceId: workspaceId })

export interface EnrichedXpEventResult extends XpEventResult {
  baseXp?: number
  bonusXp?: number
  questBonusXp?: number
  inGoldenWindow?: boolean
  resonanceBonusXp?: number
  triggeredRelics?: string[]
  attunementBonusXp?: number
  archetypeBonusXp?: number
  stipulationBonusXp?: number
  newlyUnlockedAchievements?: UnlockedAchievementNotice[]
  newlyDroppedKeepsake?: GrowthKeepsake | null
  overview?: GrowthOverview
}

export async function recordLearningXpEvent(
  body: {
    request_id: string
    kind: GrowthXpEventKind
    correct?: boolean | null
    xp_override?: number
    label?: string
    partner_id?: string
    domain?: string
    stipulations?: string[]
  },
  _workspaceId = activeWorkspaceId(),
  _signal?: AbortSignal,
): Promise<EnrichedXpEventResult> {
  // Gamified growth XP progression was moved to side/exam-rails-and-gamification.
  return {
    eventId: body.request_id,
    xpDelta: 0,
    leveledUp: false,
    previousLevel: 1,
    newLevel: 1,
    newlyUnlockedReward: null,
    momentum: {
      comboCount: 0,
      shieldAvailable: false,
      momentumTotal: 0,
      redeemedBounties: 0,
    },
  }
}

export const getPracticeStepAudit = (id: number, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/questions/{entry_id}/step-audit", { workspaceId: workspaceId, path: {"entry_id": id} })

export const getPracticeTriadLock = (id: number, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/questions/{entry_id}/triad-lock", { workspaceId: workspaceId, path: {"entry_id": id} })

export const defuseFeynmanBomb = (
  id: number,
  body: { explanation: string; language?: string },
  workspaceId?: string
) => apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/feynman-defuse", { workspaceId: workspaceId, path: {"entry_id": id}, body: body })

export const getPracticeAlchemySandbox = (id: number, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/questions/{entry_id}/alchemy-sandbox", { workspaceId: workspaceId, path: {"entry_id": id} })

export const getPracticeRoundRecap = (
  body: {
    ids: number[]
    again_ids: number[]
    partner_id?: string
    language?: string
    duration_sec?: number
    capture_memory?: boolean
  },
  workspaceId?: string
) => apiRequest("post", "/api/question-notebook/practice/round-recap", { workspaceId: workspaceId, body: body })

export interface CardQualityAuditItem {
  entry_id: number
  question: string
  correct_answer: string
  knowledge_point_id: string
  review_count: number
  lapses: number
  lapse_rate_pct: number
  open_appeals: number
  familiar_skips: number
  suspended: boolean
  quality_score: number
  issues: string[]
  severity: 'high' | 'medium'
}

export type CardQualityAuditResponse = ResponseData<"get","/api/question-notebook/practice/quality-audit">;

export type RecallDraftGradeResult = ResponseData<"post","/api/question-notebook/practice/questions/{entry_id}/recall-draft">;

export const gradeRecallDraft = (
  entryId: number,
  draft: string,
  workspaceId?: string
) =>
  apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/recall-draft", { workspaceId: workspaceId === '*' ? '' : workspaceId, path: {"entry_id": entryId}, body: { answer: draft } })

export const getCardQualityAudit = (limit = 12, workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/quality-audit", { workspaceId: workspaceId === '*' ? '' : workspaceId, query: {"limit": limit} })

export const suspendPracticeCard = (
  entryId: number,
  suspended: boolean,
  workspaceId?: string
) =>
  apiRequest("post", "/api/question-notebook/practice/questions/{entry_id}/suspend", { workspaceId: workspaceId === '*' ? '' : workspaceId, path: {"entry_id": entryId}, body: { suspended } })

export interface Phase2LessonInfo {
  path_id: string
  path_name: string
  module_name?: string
  kp_id: string
  kp_name: string
  href: string
}

export type DailySessionPrepareResponse = ResponseData<"post","/api/question-notebook/practice/daily-session/prepare">;

export type PersonalizedFsrsProfile = ResponseData<"get","/api/question-notebook/practice/fsrs-profile">;
export type FsrsOperationResponse = ResponseData<"post","/api/question-notebook/practice/fsrs-profile/easy-days">;

export const getPersonalizedFsrsProfile = (workspaceId?: string) =>
  apiRequest("get", "/api/question-notebook/practice/fsrs-profile", { workspaceId: workspaceId === '*' ? '' : workspaceId })

export const refitPersonalizedFsrsProfile = (workspaceId?: string) =>
  apiRequest("post", "/api/question-notebook/practice/fsrs-profile/refit", { workspaceId: workspaceId === '*' ? '' : workspaceId })

export const resetPersonalizedFsrsProfile = (workspaceId?: string) =>
  apiRequest("post", "/api/question-notebook/practice/fsrs-profile/reset", { workspaceId: workspaceId === '*' ? '' : workspaceId })

export const updateFsrsEasyDays = (
  body: {
    weekday_weights?: number[] | Record<string, number> | null
    specific_dates?: string[] | null
    apply_now?: boolean
    dry_run?: boolean
    timezone?: string
    horizon_days?: number
  },
  workspaceId?: string
) => {
  const tz = body.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return apiRequest("post", "/api/question-notebook/practice/fsrs-profile/easy-days", {
    workspaceId: workspaceId === '*' ? '' : workspaceId,
    body: { ...body, timezone: tz },
  })
}

export const scheduleFsrsBreak = (
  body: {
    break_days: number
    spread_days?: number
    break_start_date?: string | null
    direction?: 'advance' | 'postpone'
    timezone?: string
    dry_run?: boolean
  },
  workspaceId?: string
) => {
  const tz = body.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return apiRequest("post", "/api/question-notebook/practice/fsrs-profile/schedule-break", {
    workspaceId: workspaceId === '*' ? '' : workspaceId,
    body: { ...body, timezone: tz },
  })
}

export const disperseFsrsSiblings = (
  body: {
    group_strategy?: 'auto' | 'knowledge_point'
    timezone?: string
    dry_run?: boolean
  } = {},
  workspaceId?: string
) => {
  const tz = body.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return apiRequest("post", "/api/question-notebook/practice/fsrs-profile/disperse-siblings", {
    workspaceId: workspaceId === '*' ? '' : workspaceId,
    body: { ...body, timezone: tz },
  })
}

export const remedyFsrsHardMisuse = (
  body: {
    start_ts: number
    end_ts: number
    note?: string
    dry_run?: boolean
  },
  workspaceId?: string
) =>
  apiRequest("post", "/api/question-notebook/practice/fsrs-profile/hard-remedy", {
    workspaceId: workspaceId === '*' ? '' : workspaceId,
    body,
  })

export const undoFsrsHardMisuse = (
  body: {
    batch_id?: string | null
    force?: boolean
  } = {},
  workspaceId?: string
) =>
  apiRequest("post", "/api/question-notebook/practice/fsrs-profile/hard-remedy/undo", {
    workspaceId: workspaceId === '*' ? '' : workspaceId,
    body,
  })

export const prepareDailySession = (
  workspaceId?: string,
  limit?: number,
  language = 'zh',
  allowManualOverride = false
) => {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return apiRequest("post", "/api/question-notebook/practice/daily-session/prepare", { workspaceId: workspaceId === '*' ? '' : workspaceId, body: {
      timezone: tz,
      limit: typeof limit === 'number' && limit > 0 ? Math.floor(limit) : undefined,
      language,
      all_workspaces: workspaceId === '*',
      allow_manual_review_override: allowManualOverride,
    } })
}

export type IsomorphicVariantResponse = ResponseData<
  "post", "/api/question-notebook/practice/entries/{entry_id}/isomorphic-variant"
>
export const requestIsomorphicVariant = (
  entryId: number,
  body: {
    misconception_code?: string
    seed?: string
    language?: string
    variant_id?: string
    student_answer?: string
  } = {},
  workspaceId?: string
) =>
  apiRequest("post", "/api/question-notebook/practice/entries/{entry_id}/isomorphic-variant", {
    workspaceId: workspaceId === '*' ? '' : workspaceId,
    timeoutMs: body.variant_id ? undefined : VARIANT_TIMEOUT_MS,
    path: { entry_id: entryId },
    body,
  })
