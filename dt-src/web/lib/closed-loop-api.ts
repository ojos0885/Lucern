import { apiRequest, type ResponseData } from "@/shared/api/typed-client";
import { apiFetch, apiUrl } from "@/lib/api";
import { practiceModelErrorMessage, VARIANT_TIMEOUT_MS } from "./practice-model-status";
import { dedupedFetch, invalidateDedupedFetch } from "@/lib/focus-revalidate";
import { recoveryPrincipalVersion } from "@/lib/recovery-principal";
import { scopedUrl } from "@/lib/workspace-scope";
import type { MasteryMap } from "@/lib/learning-api";
import type { MathLabPayload } from "@/lib/math-lab-eval";
import {
  isValidPedagogyMode,
  notifyClosedLoopUpdated,
  setLocalPedagogy,
  type PedagogyMode,
  type TurnGuardRecord,
} from "@/lib/closed-loop-events";

export {
  emitLiveTurnGuard,
  fetchPedagogyMode,
  getPedagogyModeSnapshot,
  getServerPedagogyModeSnapshot,
  getServerUnifiedDueCountSnapshot,
  getUnifiedDueCountSnapshot,
  notifyClosedLoopUpdated,
  setUnifiedDueCount,
  subscribeClosedLoopUpdates,
  subscribeLiveTurnGuards,
  subscribePedagogyMode,
  subscribeUnifiedDueCount,
  updatePedagogyMode,
  usePedagogyMode,
  useUnifiedDueCount,
  type PedagogyMode,
  type TurnGuardRecord,
} from "@/lib/closed-loop-events";

export type QuestionMode = "choice" | "generative";

export interface RoiWeaknessItem {
  kc_id: string;
  kc_label: string;
  mastery_pct: number;
  retrievability_pct: number;
  due_cards: number;
  lapses: number;
  roi_score: number;
  status: string;
  action_href: string;
}

export type ClosedLoopStats = ResponseData<"get","/api/question-notebook/practice/closed-loop/stats">;

export type MicroCheckItem = ResponseData<"post","/api/question-notebook/practice/micro-check/generate">;

export type MicroCheckCommitResult = ResponseData<"post","/api/question-notebook/practice/micro-check/commit">;

export type TransferChallengeItem = ResponseData<"post","/api/question-notebook/practice/{entry_id}/transfer-challenge">;

export type TransferVerifyResult = ResponseData<"post","/api/question-notebook/practice/{entry_id}/transfer-verify">;

export type StepDiagnosisResult = ResponseData<"post","/api/question-notebook/practice/{entry_id}/diagnose-steps">;

export interface PlacementQuestionItem {
  item_id: string;
  kp_id: string;
  kp_name: string;
  module_name: string;
  cascaded_count?: number;
  cascaded_names?: string[];
  question: string;
  options: Record<string, string>;
}

export type PlacementGenerateResponse = ResponseData<"post","/api/question-notebook/practice/mastery-placement/generate">;

export interface PlacementGradedItem {
  item_id: string;
  kp_id: string;
  kp_name: string;
  module_name: string;
  verifiable?: boolean;
  unverifiable_reason?: string;
  passed: boolean;
  user_answer: string;
  correct_answer: string;
  explanation: string;
  cascaded_names?: string[];
}

export type PlacementSubmitResponse = ResponseData<"post","/api/question-notebook/practice/mastery-placement/submit">;

const ROOT = "/api/question-notebook/practice";

export async function fetchClosedLoopStats(): Promise<ClosedLoopStats> {
  const responseData = await apiRequest("get", "/api/question-notebook/practice/closed-loop/stats", { skipAuthRedirect: true, fallbackMessage: "Failed to load closed-loop stats" });
  const data = responseData;
  if (isValidPedagogyMode(data.pedagogy_mode)) {
    setLocalPedagogy(data.pedagogy_mode);
  }
  return data;
}

export async function generateMicroCheck(payload: {
  user_prompt?: string;
  assistant_answer: string;
  session_id?: string;
  turn_id?: string;
  material_id?: string;
  material_title?: string;
  locator?: number;
  mode?: QuestionMode;
  language?: string;
}): Promise<MicroCheckItem> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/micro-check/generate", { fallbackMessage: "Failed to generate micro-check", body: payload });
  return responseData;
}

export async function commitMicroCheck(payload: {
  check_id: string;
  user_answer: string;
  session_title?: string;
  language?: string;
}): Promise<MicroCheckCommitResult> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/micro-check/commit", { fallbackMessage: "Failed to commit micro-check", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function createTransferChallenge(
  entryId: number,
  payload: {
    user_answer?: string;
    was_correct: boolean;
    mode?: QuestionMode;
    focus_bug?: string;
    language?: string;
  },
  workspaceId?: string,
): Promise<TransferChallengeItem> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/{entry_id}/transfer-challenge", { timeoutMs: VARIANT_TIMEOUT_MS, workspaceId: workspaceId, fallbackMessage: "Failed to generate isomorphic transfer challenge", path: {"entry_id": entryId}, body: payload });
  const result = responseData;
  if (!result.challenge_id) {
    throw new Error(practiceModelErrorMessage(result.status));
  }
  return result as TransferChallengeItem;
}

export async function verifyTransferChallenge(
  entryId: number,
  payload: {
    challenge_id: string;
    answer: string;
  },
  workspaceId?: string,
): Promise<TransferVerifyResult> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/{entry_id}/transfer-verify", { workspaceId: workspaceId, fallbackMessage: "Failed to verify isomorphic transfer challenge", path: {"entry_id": entryId}, body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function diagnoseDerivationSteps(
  entryId: number,
  payload: {
    steps_text: string;
    language?: string;
  },
  workspaceId?: string,
): Promise<StepDiagnosisResult> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/{entry_id}/diagnose-steps", { workspaceId: workspaceId, fallbackMessage: "Failed to diagnose derivation steps", path: {"entry_id": entryId}, body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function generateMasteryPlacement(payload: {
  path_id: string;
  max_questions?: number;
  language?: string;
}): Promise<PlacementGenerateResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/mastery-placement/generate", { fallbackMessage: "Failed to generate placement quiz", body: payload });
  return responseData;
}

export async function submitMasteryPlacement(payload: {
  path_id: string;
  token: string;
  answers: Record<string, string>;
  language?: string;
}): Promise<PlacementSubmitResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/mastery-placement/submit", { fallbackMessage: "Failed to submit placement quiz", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export interface SmartHarvestedItem {
  item_id: string;
  question: string;
  question_type: string;
  options: Record<string, string>;
  correct_answer: string;
  explanation: string;
  tags: string[];
  page_locator?: number;
  verified_by_solver?: boolean;
  verification_note?: string;
}

export type SmartHarvestPreviewResponse = ResponseData<"post","/api/question-notebook/practice/import/smart-extract">;

export type SmartHarvestCommitResponse = ResponseData<"post","/api/question-notebook/practice/import/smart-commit">;

export async function smartExtractQuestions(payload: {
  target: "mistakes" | "bank";
  raw_text?: string;
  file_base64?: string;
  filename?: string;
  mime_type?: string;
  language?: string;
  page_start?: number;
  page_end?: number;
  material_id?: string;
  locator?: number;
  bbox?: [number, number, number, number];
  strict_vision?: boolean;
}): Promise<SmartHarvestPreviewResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/import/smart-extract", { fallbackMessage: "Failed to extract questions", body: payload });
  return responseData;
}

export async function smartCommitQuestions(payload: {
  token: string;
  selected_ids?: string[];
  overrides?: Array<Record<string, unknown>>;
  target?: "mistakes" | "bank";
}): Promise<SmartHarvestCommitResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/import/smart-commit", { fallbackMessage: "Failed to commit extracted questions", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export type AnnotationCardResponse = ResponseData<"post","/api/question-notebook/practice/annotations/to-card">;

export async function convertAnnotationToCard(
  payload: {
    quote: string;
    note?: string;
    material_id?: string;
    material_title?: string;
    locator?: number;
    timestamp_seconds?: number;
    source_kind?: "reading" | "video";
    image_url?: string;
    language?: string;
  },
  workspaceId?: string,
): Promise<AnnotationCardResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/annotations/to-card", { workspaceId: workspaceId, fallbackMessage: "Failed to create recall card from highlight", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export interface AnnotationBatchCardItem {
  item_id: string;
  question: string;
  correct_answer: string;
  explanation?: string;
  tags?: string[];
  material_id?: string;
  page_locator?: number;
  already_imported?: boolean;
}

export type AnnotationBatchPreviewResponse = ResponseData<"post","/api/question-notebook/practice/annotations/batch-cards/preview">;

export async function previewAnnotationsBatchCards(
  payload: {
    material_id: string;
    material_title?: string;
    annotations: Array<{
      annotation_id?: string;
      kind?: string;
      locator?: number;
      quote?: string;
      note?: string;
    }>;
    language?: string;
  },
  workspaceId?: string,
): Promise<AnnotationBatchPreviewResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/annotations/batch-cards/preview", { workspaceId: workspaceId, fallbackMessage: "Failed to preview highlight flashcards", body: payload });
  return responseData;
}

export async function commitAnnotationsBatchCards(
  payload: {
    token: string;
    selected_ids?: string[];
    overrides?: Array<Record<string, unknown>>;
  },
  workspaceId?: string,
): Promise<{ imported_count: number; skipped_duplicates: number; entry_ids: number[] }> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/annotations/batch-cards/commit", { workspaceId: workspaceId, fallbackMessage: "Failed to commit highlight flashcards", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export interface SprintGradeItem {
  index: number;
  prompt: string;
  passed: boolean;
  feedback: string;
  expected_answer: string;
}

export type SprintGradeResponse = ResponseData<"post","/api/question-notebook/practice/sprint/grade-recall">;

export async function gradeSprintRecall(
  payload: {
    plan_title?: string;
    topic_title?: string;
    material_id?: string;
    items: Array<{
      prompt: string;
      expected_answer?: string;
      user_answer?: string;
      locator?: number;
    }>;
    language?: string;
  },
  workspaceId?: string,
): Promise<SprintGradeResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/sprint/grade-recall", { workspaceId: workspaceId, fallbackMessage: "Failed to grade sprint recall answers", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export interface KaoyanSmartTask {
  subject_id: string;
  title: string;
  due_date: string;
  minutes: number;
  source_blindspot?: string;
}

export type KaoyanAutoPlanResponse = ResponseData<"post","/api/question-notebook/practice/kaoyan/auto-plan">;

export async function generateSmartKaoyanPlan(
  payload: {
    subjects: Array<{ id: string; label: string }>;
    week_start: string;
    language?: string;
  },
  workspaceId?: string,
): Promise<KaoyanAutoPlanResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/kaoyan/auto-plan", { workspaceId: workspaceId, fallbackMessage: "Failed to generate smart Kaoyan plan", body: payload });
  return responseData;
}

export interface PrerequisiteRootCause {
  path_id: string;
  current_kp_id: string;
  current_kp_name: string;
  prereq_kp_id: string;
  prereq_kp_name: string;
  prereq_mastery: number;
  lapses: number;
  causal_bridge: string;
  quick_drill_prompt: string;
}

export type MicroRemediationResponse = ResponseData<"post","/api/question-notebook/practice/{entry_id}/micro-remediate">;

export interface SourceSnippetResponse {
  material_id: string;
  title: string;
  locator: number;
  unit_count: number;
  render_mode: string;
  text: string;
  has_formula_garble: boolean;
  page_image_url: string;
}

export interface CognitiveHabitItem {
  id: string;
  label: string;
  count: number;
  prescription: string;
}

export interface CognitiveHabitLedger {
  cognitive_habits: CognitiveHabitItem[];
  total_transfer_tested: number;
  first_pass_transfer_rate: number;
  transfer_sufficient_samples?: boolean;
  graduated_blindspots_count: number;
  active_blindspots_count: number;
  verified_mastered_count: number;
  delayed_retention_rate: number | null;
  delayed_retention_samples: number;
}

export interface CourseBootstrapChapterSpineItem {
  module_id: string;
  name: string;
  page_start: number;
  page_end: number;
  kp_count: number;
  reading_href: string;
}

export type CourseBootstrapResponse = ResponseData<"post","/api/question-notebook/practice/course-bootstrap">;

export async function requestMicroRemediation(
  entryId: number,
  payload: {
    wrong_answer: string;
    language?: string;
  },
  workspaceId?: string,
): Promise<MicroRemediationResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/{entry_id}/micro-remediate", { workspaceId: workspaceId, fallbackMessage: "Failed to generate micro-remediation", path: {"entry_id": entryId}, body: payload });
  return responseData;
}

export async function fetchInlineSourceSnippet(
  materialId: string,
  locator = 1,
  workspaceId?: string,
): Promise<SourceSnippetResponse> {
  const qs = new URLSearchParams({
    material_id: materialId,
    locator: String(Math.max(1, locator || 1)),
  });
  const response = await apiFetch(
    scopedUrl(`${ROOT}/source-snippet?${qs.toString()}`, workspaceId),
    {
      skipAuthRedirect: true,
    },
  );
  if (!response?.ok) {
    throw new Error("Failed to load source snippet");
  }
  return (await response.json()) as SourceSnippetResponse;
}

export async function fetchCognitiveHabitLedger(
  language = "zh",
): Promise<CognitiveHabitLedger> {
  const qs = new URLSearchParams({ language });
  const response = await apiFetch(
    apiUrl(`${ROOT}/cognitive-ledger?${qs.toString()}`),
    {
      skipAuthRedirect: true,
    },
  );
  if (!response?.ok) {
    throw new Error("Failed to load cognitive habit ledger");
  }
  return (await response.json()) as CognitiveHabitLedger;
}

export async function bootstrapCourseClosedLoop(payload: {
  course_title: string;
  raw_text?: string;
  file_base64?: string;
  filename?: string;
  mime_type?: string;
  language?: string;
}): Promise<CourseBootstrapResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/course-bootstrap", { fallbackMessage: "Failed to bootstrap course", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export interface RubricItem {
  criterion: string;
  points: number;
  earned: number;
  hit: boolean;
  comment: string;
}

export interface StepVerdictItem {
  index: number;
  text: string;
  status: "valid" | "error" | "unverified" | string;
  hint?: string;
}

export interface CodeCounterexample {
  input: string;
  expected: string;
  actual: string;
}

export type StepCheckResponse = ResponseData<"post","/api/question-notebook/practice/step-check">;

export type SubjectiveGradeResponse = ResponseData<"post","/api/question-notebook/practice/{entry_id}/grade-submission">;

export interface ReadingActiveBriefGate {
  check_id?: string;
  question_mode?: "choice" | "cloze";
  blindspot_tag: string;
  question: string;
  options: Record<string, string>;
  correct_answer: string;
  expected_answer?: string;
  prompt_hint?: string;
  explanation: string;
}

export interface ReadingSymbolNote {
  symbol: string;
  kind: string;
  definition: string;
  first_locator: number;
  cross_page: boolean;
}

export interface ExtractiveClozePayload {
  prompt: string;
  expected_answer: string;
  source_sentence: string;
  hint: string;
}

export type ReadingActiveBriefResponse = ResponseData<"post","/api/question-notebook/practice/reading-brief">;

export type VideoSlideMicroCheckResponse = ResponseData<"post","/api/question-notebook/practice/slide-micro-check">;

export type TurnCaptureResponse = ResponseData<"post","/api/question-notebook/practice/capture-turn-question">;

export type ExamCheatsheetResponse = ResponseData<"post","/api/question-notebook/practice/exam-cheatsheet">;

export async function gradeSubjectiveSubmission(
  entryId: number,
  payload: {
    user_answer?: string;
    image_base64?: string;
    language?: string;
    exam_mode?: boolean;
  },
  workspaceId?: string,
): Promise<SubjectiveGradeResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/{entry_id}/grade-submission", { workspaceId: workspaceId, fallbackMessage: "Failed to grade submission", path: {"entry_id": entryId}, body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function checkDerivationSteps(payload: {
  steps_text: string;
  expected_answer?: string;
  question?: string;
  language?: string;
}): Promise<StepCheckResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/step-check", { fallbackMessage: "Failed to verify derivation steps", body: payload });
  return responseData;
}

export interface ChapterCheckpointQuestion {
  item_id: string;
  kc_id: string;
  kc_name: string;
  question: string;
  question_type: string;
  options: Record<string, string>;
  is_unseen_transfer: boolean;
}

export type ChapterCheckpointSession = ResponseData<"post","/api/question-notebook/practice/chapter-checkpoint/start">;

export interface ChapterCheckpointGradedItem {
  item_id: string;
  kc_id: string;
  kc_name: string;
  is_unseen_transfer: boolean;
  user_answer: string;
  expected_answer: string;
  correct: boolean | null;
  grading_tier: string;
  explanation: string;
}

export type ChapterCheckpointResult = ResponseData<"post","/api/question-notebook/practice/chapter-checkpoint/{checkpoint_id}/submit">;

export async function startChapterCheckpoint(payload: {
  path_id: string;
  module_id: string;
  mode?: "boss" | "pretest";
  language?: string;
}): Promise<ChapterCheckpointSession> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/chapter-checkpoint/start", { fallbackMessage: "Failed to start chapter checkpoint", body: payload });
  return responseData;
}

export async function submitChapterCheckpoint(
  checkpointId: string,
  payload: {
    answers: Record<string, string>;
    elapsed_sec?: number;
    language?: string;
  },
): Promise<ChapterCheckpointResult> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/chapter-checkpoint/{checkpoint_id}/submit", { fallbackMessage: "Failed to submit chapter checkpoint", path: {"checkpoint_id": checkpointId}, body: payload });
  const res = responseData;
  notifyClosedLoopUpdated();
  return res;
}

export async function captureTurnAsMistake(payload: {
  user_prompt?: string;
  assistant_answer?: string;
  session_id?: string;
  turn_id?: string;
  material_id?: string;
  material_title?: string;
  locator?: number;
  language?: string;
}): Promise<TurnCaptureResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/capture-turn-question", { fallbackMessage: "Failed to save turn as mistake", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function generateExamCheatsheet(payload: {
  course_filter?: string;
  path_id?: string;
  language?: string;
}): Promise<ExamCheatsheetResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/exam-cheatsheet", {
    fallbackMessage: "Failed to generate exam cheatsheet",
    body: payload as never,
  });
  return responseData;
}

export async function generateReadingActiveBrief(payload: {
  material_id: string;
  locator?: number;
  language?: string;
}): Promise<ReadingActiveBriefResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/reading-brief", { fallbackMessage: "Failed to generate reading active brief", body: payload });
  return responseData;
}

export async function generateVideoSlideMicroCheck(payload: {
  material_id: string;
  keyframe_id?: string;
  timestamp?: number;
  time_label?: string;
  caption?: string;
  language?: string;
}): Promise<VideoSlideMicroCheckResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/slide-micro-check", { fallbackMessage: "Failed to generate video slide micro-check", body: payload });
  return responseData;
}

export interface StagedCardItem {
  draft_id: string;
  session_id: string;
  turn_id: string;
  material_id: string;
  material_title: string;
  locator: number;
  knowledge_point_id: string;
  question: string;
  question_type: string;
  correct_answer: string;
  explanation: string;
  source_excerpt: string;
  status: string;
  created_at: number;
}

export type StagedCardListResponse = ResponseData<"get","/api/question-notebook/practice/staged-cards">;

export interface ReviewReminderPrefs {
  enabled: boolean;
  reminder_time: string;
  asked_once: boolean;
  timezone: string;
  calendar_event_id: string;
  updated_at: number;
}

export type ReviewReminderCalendarSyncResponse = ResponseData<"post","/api/question-notebook/practice/reminder-calendar-sync">;

export async function fetchStagedCards(limit = 20): Promise<StagedCardListResponse> {
  const responseData = await apiRequest("get", "/api/question-notebook/practice/staged-cards", { fallbackMessage: "Failed to load staged cards", query: {"limit": limit} });
  return responseData;
}

export async function decideStagedCard(
  draftId: string,
  action: "accept" | "discard"
): Promise<{ draft_id: string; status: string; committed_entry_id: number | null }> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/staged-cards/{draft_id}/decide", { fallbackMessage: "Failed to decide staged card", path: {"draft_id": draftId}, body: { action } });
  return responseData;
}

export async function batchDecideStagedCards(
  draftIds: string[],
  action: "accept" | "discard"
): Promise<{ action: string; count: number }> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/staged-cards/batch-decide", { fallbackMessage: "Failed to batch decide staged cards", body: { draft_ids: draftIds, action } });
  return responseData;
}

export async function fetchTurnGuard(
  turnOrMessageId: string,
): Promise<TurnGuardRecord | null> {
  if (!turnOrMessageId.trim()) return null;
  const response = await apiFetch(
    apiUrl(`${ROOT}/turn-guard/${encodeURIComponent(turnOrMessageId.trim())}`),
  );
  if (!response?.ok) return null;
  const data = (await response.json()) as { guard?: TurnGuardRecord | null };
  return data?.guard ?? null;
}

export async function fetchSessionTurnGuards(
  sessionId: string,
): Promise<Record<string, TurnGuardRecord>> {
  if (!sessionId.trim()) return {};
  const response = await apiFetch(
    apiUrl(`${ROOT}/session-guards/${encodeURIComponent(sessionId.trim())}`),
  );
  if (!response?.ok) return {};
  const data = (await response.json()) as {
    guards?: Record<string, TurnGuardRecord>;
  };
  return data?.guards ?? {};
}

export interface EncodingLadderStartPayload {
  user_prompt?: string;
  assistant_answer?: string;
  kc_id?: string;
  kc_label?: string;
  session_id?: string;
  turn_id?: string;
  path_id?: string;
  material_id?: string;
  assessment_modality?: "stem_symbolic" | "verbal_reasoning" | "exam_mcq" | "concept_written";
  language?: string;
}

export type EncodingLadderState = ResponseData<"post","/api/question-notebook/practice/encoding-ladder/start">;

export type EncodingLadderSubmitResult = ResponseData<"post","/api/question-notebook/practice/encoding-ladder/{ladder_id}/submit">;

export async function startEncodingLadder(
  payload: EncodingLadderStartPayload,
): Promise<EncodingLadderState> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/encoding-ladder/start", { fallbackMessage: "Failed to start worked-example fading ladder", body: payload });
  return responseData;
}

export async function submitEncodingLadderStep(
  ladderId: string,
  payload: {
    step: "completion" | "independent";
    answer: string;
    self_explanation?: string;
    language?: string;
  },
): Promise<EncodingLadderSubmitResult> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/encoding-ladder/{ladder_id}/submit", { fallbackMessage: "Failed to grade fading ladder step", path: {"ladder_id": ladderId}, body: payload });
  return responseData;
}

export interface ColdStartDiagnosticQuestion {
  item_id: string;
  unit_locator: number;
  kc_id: string;
  kc_label: string;
  question: string;
  hint: string;
  question_type: string;
  options: Record<string, string>;
}

export interface ColdStartDiagnosticKcNode {
  kc_id: string;
  label: string;
  p_mastery: number;
  status: string;
  verified_attempts: number;
  next_review_at: number | null;
}

export type ColdStartDiagnosticStatus = ResponseData<"get","/api/question-notebook/practice/cold-start-diagnostic/status">;

export type ColdStartDiagnosticSubmitResponse = ResponseData<"post","/api/question-notebook/practice/cold-start-diagnostic/submit">;

export type ReadingUnitCheckpointResponse = ResponseData<"post","/api/question-notebook/practice/reading-unit/complete">;

export interface CanonicalKcItem {
  kc_id: string;
  label: string;
  source_path_id: string;
  refinement_tier: string;
  entry_count: number;
}

export type KcRegistryResponse = ResponseData<"get","/api/question-notebook/practice/kc/registry">;

export type KcBackfillResponse = ResponseData<"post","/api/question-notebook/practice/kc/backfill">;

export type KcRetagResponse = ResponseData<"put","/api/question-notebook/practice/entries/{entry_id}/kc">;

export async function getColdStartDiagnosticStatus(
  materialId: string,
): Promise<ColdStartDiagnosticStatus> {
  const responseData = await apiRequest("get", "/api/question-notebook/practice/cold-start-diagnostic/status", { fallbackMessage: "Failed to check cold-start diagnostic status", query: {"material_id": materialId} });
  return responseData;
}

export async function generateColdStartDiagnostic(payload: {
  material_id: string;
  language?: string;
  force?: boolean;
}): Promise<ColdStartDiagnosticStatus> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/cold-start-diagnostic/generate", { fallbackMessage: "Failed to generate cold-start diagnostic", body: payload });
  return responseData;
}

export async function submitColdStartDiagnostic(payload: {
  material_id: string;
  answers: Record<string, string>;
  language?: string;
}): Promise<ColdStartDiagnosticSubmitResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/cold-start-diagnostic/submit", { fallbackMessage: "Failed to submit cold-start diagnostic", body: payload });
  return responseData;
}

export async function skipColdStartDiagnostic(
  materialId: string,
  language = "zh",
): Promise<{ material_id: string; status: string; linked_path_id?: string }> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/cold-start-diagnostic/skip", { fallbackMessage: "Failed to skip cold-start diagnostic", body: { material_id: materialId, language } });
  return responseData;
}

export async function completeReadingUnitCheckpoint(payload: {
  check_id: string;
  material_id: string;
  locator: number;
  language?: string;
}, workspaceId?: string): Promise<ReadingUnitCheckpointResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/reading-unit/complete", { workspaceId: workspaceId, fallbackMessage: "Failed to complete reading unit checkpoint", body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function fetchKcRegistry(limit = 200): Promise<KcRegistryResponse> {
  const responseData = await apiRequest("get", "/api/question-notebook/practice/kc/registry", { skipAuthRedirect: true, fallbackMessage: "Failed to fetch KC registry", query: {"limit": limit} });
  return responseData;
}

export async function triggerKcBackfill(payload?: {
  limit?: number;
  use_llm?: boolean;
  language?: string;
}): Promise<KcBackfillResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/kc/backfill", { fallbackMessage: "Failed to backfill KC tags", body: payload ?? {} });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function retagEntryKc(
  entryId: number,
  payload: { kc_label: string; kc_id?: string; merge_old_alias?: boolean },
): Promise<KcRetagResponse> {
  const responseData = await apiRequest("put", "/api/question-notebook/practice/entries/{entry_id}/kc", { fallbackMessage: "Failed to update question KC tag", path: {"entry_id": entryId}, body: payload });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function undoAutoEnqueuedCard(
  draftId: string,
): Promise<{ draft_id: string; status: string; suspended_entry_id: number | null }> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/staged-cards/{draft_id}/undo-auto", { fallbackMessage: "Failed to remove auto-enqueued card", path: {"draft_id": draftId} });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}

export async function fetchReviewReminderPrefs(workspaceId?: string): Promise<ReviewReminderPrefs> {
  const key = `review-reminder-prefs:${recoveryPrincipalVersion()}:${workspaceId ?? ""}`;
  return dedupedFetch(
    key,
    async () => {
      const responseData = await apiRequest("get", "/api/question-notebook/practice/reminder-prefs", { skipAuthRedirect: true, workspaceId: workspaceId, fallbackMessage: "Failed to load review reminder preferences" });
      return responseData;
    },
    5_000,
  );
}

export async function updateReviewReminderPrefs(payload: {
  enabled?: boolean;
  reminder_time?: string;
  asked_once?: boolean;
  timezone?: string;
}, workspaceId?: string): Promise<ReviewReminderPrefs> {
  const responseData = await apiRequest("put", "/api/question-notebook/practice/reminder-prefs", { workspaceId: workspaceId, fallbackMessage: "Failed to update review reminder preferences", body: payload });
  const result = responseData;
  invalidateDedupedFetch("review-reminder-prefs:");
  notifyClosedLoopUpdated();
  return result;
}

export async function syncReviewReminderCalendar(payload?: {
  reminder_time?: string;
  timezone?: string;
  language?: string;
}, workspaceId?: string): Promise<ReviewReminderCalendarSyncResponse> {
  const responseData = await apiRequest("post", "/api/question-notebook/practice/reminder-calendar-sync", { workspaceId: workspaceId, fallbackMessage: "Failed to sync review reminder to calendar", body: payload ?? {} });
  const result = responseData;
  notifyClosedLoopUpdated();
  return result;
}
