"""Response fields serialized by the practice API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from . import ResponsePayload


class UpsertSingleEntryResponseUserAnswerImagesItem(ResponsePayload):
    filename: str = None
    id: str = None
    mime_type: str = None
    url: str = None


class UpsertSingleEntryResponse(ResponsePayload):
    ai_judgment: str = None
    assessment_type: str = None
    attempt_count: int = None
    bookmarked: bool = None
    correct_answer: str = None
    created_at: int | float = None
    difficulty: str = None
    explanation: str = None
    followup_session_id: str = None
    hints_used: int = None
    id: int = None
    is_correct: bool | None = None
    kc_label: str = None
    knowledge_point_id: str = None
    mastery_path_id: str = None
    material_id: str = None
    material_title: str = None
    origin_ref: str = None
    origin_type: str = None
    question: str = None
    question_id: str = None
    question_type: str = None
    resolved: bool = None
    result: str = None
    score_trend: str = None
    section_id: str = None
    section_title: str = None
    session_id: str = None
    session_title: str = None
    source: str = None
    turn_id: str = None
    updated_at: int | float = None
    user_answer: str = None
    user_answer_images: list[UpsertSingleEntryResponseUserAnswerImagesItem] = None


class LookupEntryResponse(ResponsePayload):
    ai_judgment: str = None
    assessment_type: str = None
    attempt_count: int = None
    bookmarked: bool = None
    correct_answer: str = None
    created_at: int | float = None
    difficulty: str = None
    explanation: str = None
    followup_session_id: str = None
    hints_used: int = None
    id: int = None
    is_correct: bool | None = None
    kc_label: str = None
    knowledge_point_id: str = None
    mastery_path_id: str = None
    material_id: str = None
    material_title: str = None
    options: dict[str, str | dict[str, Any]] = None
    origin_ref: str = None
    origin_type: str = None
    question: str = None
    question_id: str = None
    question_type: str = None
    resolved: bool = None
    result: str = None
    score_trend: str = None
    section_id: str = None
    section_title: str = None
    session_id: str = None
    session_title: str = None
    source: str = None
    turn_id: str = None
    updated_at: int | float = None
    user_answer: str = None


class UpdateEntryResponse(ResponsePayload):
    id: int
    updated: bool


class DeleteEntryResponse(ResponsePayload):
    deleted: bool
    id: int


class BulkLinkEntriesResponse(ResponsePayload):
    category_id: int
    link: bool
    requested: int


class AddEntryToCategoryResponse(ResponsePayload):
    added: bool
    category_id: int
    entry_id: int


class RemoveEntryFromCategoryResponse(ResponsePayload):
    category_id: int
    entry_id: int
    removed: bool


class RenameCategoryResponse(ResponsePayload):
    id: int
    name: str
    updated: bool


DeleteCategoryResponse = DeleteEntryResponse


class DeferResponse(ResponsePayload):
    days: int
    group: Literal["mistakes", "mastery"]
    moved: int


class PauseResponse(ResponsePayload):
    moved: int
    paused: Literal["mistakes", "mastery"]


class ListLocalExperimentsResponseExperimentsItem(ResponsePayload):
    enabled: bool
    override: str


class ListLocalExperimentsResponse(ResponsePayload):
    experiments: list[ListLocalExperimentsResponseExperimentsItem]


class UpdateLocalExperimentResponse(ResponsePayload):
    control_label_en: str
    control_label_zh: str
    enabled: bool
    experiment_id: str
    override: Literal["auto", "treatment", "control"]
    title_en: str
    title_zh: str
    treatment_label_en: str
    treatment_label_zh: str


class GetStagedCardsResponseAutoEnqueuedItemsItem(ResponsePayload):
    correct_answer: str
    created_at: int | float
    draft_id: str
    explanation: str
    knowledge_point_id: str
    locator: int | float
    material_id: str
    material_title: str
    question: str
    question_type: str
    session_id: str
    source_excerpt: str
    status: str
    turn_id: str


class GetStagedCardsResponse(ResponsePayload):
    acceptance_rate_pct: int | float | None
    accepted_count: int
    auto_enqueued_count: int = None
    auto_enqueued_items: list[GetStagedCardsResponseAutoEnqueuedItemsItem] = None
    discarded_count: int
    items: list[GetStagedCardsResponseAutoEnqueuedItemsItem]
    pending_count: int


class DecideOneStagedCardResponse(ResponsePayload):
    committed_entry_id: int | float | None
    draft_id: str
    status: str


class DecideManyStagedCardsResponse(ResponsePayload):
    action: str
    count: int


class GetUnifiedTodayLearningQueueResponseBreakdown(ResponsePayload):
    mastery: int
    practice: int
    sprint: int
    course_study: int = 0


class GetUnifiedTodayLearningQueueResponseItemsItem(ResponsePayload):
    content_workspace_id: str | None = None
    href: str
    id: str
    kc_id: str
    kc_label: str
    kind: Literal["practice"] | Literal["mastery"] | Literal["sprint"] | Literal["course_study"]
    p_mastery: int | float | None
    retrievability: int | float | None
    subtitle: str
    title: str


class GetUnifiedTodayLearningQueueResponseKcMasterySummaryItem(ResponsePayload):
    avg_retrievability: int | float | None
    card_count: int | float
    due_count: int | float
    kc_id: str
    label: str
    next_review_at: int | float | None
    p_mastery: int | float
    status: str
    verified_attempts: int | float


class GetUnifiedTodayLearningQueueResponse(ResponsePayload):
    breakdown: GetUnifiedTodayLearningQueueResponseBreakdown
    daily_budget: int
    estimated_minutes: int
    items: list[GetUnifiedTodayLearningQueueResponseItemsItem]
    kc_mastery_summary: list[GetUnifiedTodayLearningQueueResponseKcMasterySummaryItem]
    new_available: int = None
    total_due: int
    unseen_bank_total: int = None


class DeleteDraftResponse(ResponsePayload):
    deleted: bool


class UndoReviewResponseMomentumStateProgressionNextRewardOption1(ResponsePayload):
    desc: str
    descEn: str
    level: int | float
    minXp: int | float = None
    title: str
    titleEn: str


class UndoReviewResponseMomentumStateProgressionTiersItem(ResponsePayload):
    badge: str
    current: bool
    level: int | float
    minXp: int | float
    rewardDesc: str
    rewardDescEn: str
    rewardTitle: str
    rewardTitleEn: str
    title: str
    titleEn: str
    unlocked: bool


class UndoReviewResponseMomentumStateProgression(ResponsePayload):
    badge: str
    bondInteractions: int | float
    bondLevel: int | float
    bondTitle: str
    bondTitleEn: str
    comboCount: int | float
    currentXp: int | float
    isMaxLevel: bool
    level: int | float
    levelMinXp: int | float
    nextLevelXp: int | float
    nextReward: UndoReviewResponseMomentumStateProgressionNextRewardOption1 | None
    progressRatio: int | float
    redeemedBounties: int | float
    tiers: list[UndoReviewResponseMomentumStateProgressionTiersItem]
    title: str
    titleEn: str
    xpToNext: int | float


class UndoReviewResponseMomentumState(ResponsePayload):
    accuracyRate: int | float
    comboCount: int
    correctCount: int
    gamificationDisabled: bool
    lapseCount: int
    momentumTotal: int
    progression: UndoReviewResponseMomentumStateProgression = None
    redeemedBounties: int
    resolvedMistakes: int
    reviewCount: int
    shieldAvailable: bool


class UndoReviewResponse(ResponsePayload):
    already_undone: bool = None
    due_at: int | float | None = None
    entry_id: int
    momentum_state: UndoReviewResponseMomentumState = None
    restored: bool = None
    review_count: int = None
    undone: bool


class PracticeQualityAuditResponseItemsItem(ResponsePayload):
    correct_answer: str
    entry_id: int
    familiar_skips: int | float
    issues: list[str]
    knowledge_point_id: str
    lapse_rate_pct: int | float
    lapses: int
    open_appeals: int | float
    quality_score: int
    question: str
    review_count: int
    severity: Literal["high"] | Literal["medium"]
    suspended: bool


class PracticeQualityAuditResponse(ResponsePayload):
    flagged_count: int
    items: list[PracticeQualityAuditResponseItemsItem]
    suspended_count: int
    total_audited: int


class PracticeSuspendCardResponse(ResponsePayload):
    entry_id: int
    suspended: bool


class CheckResponseMisconceptionOption1(ResponsePayload):
    bridge: str
    code: str
    reason: str
    source: str = None
    tag: str


class CheckResponsePrerequisiteRootCauseOption1(ResponsePayload):
    causal_bridge: str
    current_kp_id: str
    current_kp_name: str
    lapses: int
    path_id: str
    prereq_kp_id: str
    prereq_kp_name: str
    prereq_mastery: int | float
    quick_drill_prompt: str


class CheckResponse(ResponsePayload):
    client_pyodide_required: bool = None
    correct: bool | None
    correct_answer: str = None
    explanation: str = None
    grading_feedback: str = None
    grading_tier: str = None
    assessment_modality: (
        Literal["stem_symbolic"]
        | Literal["verbal_reasoning"]
        | Literal["exam_mcq"]
        | Literal["concept_written"]
        | None
    ) = None
    misconception: CheckResponseMisconceptionOption1 | None = None
    prerequisite_root_cause: CheckResponsePrerequisiteRootCauseOption1 | None = None
    pyodide_harness: str = None


class PracticeGradeRecallDraftResponse(ResponsePayload):
    entry_id: int
    matched_key: str | None
    misconception_bridge: str = None
    misconception_code: str = None
    misconception_option_text: str = None
    misconception_reason: str = None
    misconception_tag: str = None
    verdict: Literal["correct"] | Literal["distractor"] | Literal["undetermined"]


class ReviewResponseAbAssignments(ResponsePayload):
    exp_fire_credit: str = None
    exp_try_first_coach: str = None


class ReviewResponseMasterySync(ResponsePayload):
    revoked: bool
    tier: str


class ReviewResponseNormalState(ResponsePayload):
    card_state: str
    difficulty: int | float | None
    ease: int | float
    effective_retention: int | float
    exam_capped: bool
    familiar_skip: bool = None
    lapses: int
    last_review_at: int | float
    lucky_guess_clamped: bool
    review_count: int
    stability: int | float | None
    streak: int
    version: int


class ReviewResponseRewardPulseOption1InsightOption1(ResponsePayload):
    evidenceQuote: str = None
    kind: str
    label: str


class ReviewResponseRewardPulseOption1PartnerReactionOption1(ResponsePayload):
    message: str
    partnerId: str
    streak: int
    tone: str


class ReviewResponseRewardPulseOption1PartnerReactionOption2(ResponsePayload):
    avatar_variant: Literal["linyu", "suhe", "vesper", "aqi", "artifact", "classic"] = None
    hook_key: str
    mood: Literal["idle", "alert", "delight", "sigh"]
    partner_id: str
    partner_name: str = None
    utterance: str


class ReviewResponseRewardPulseOption1(ResponsePayload):
    accuracyRate: int | float
    bountyRedeemed: bool
    comboCount: int
    correctCount: int
    eventId: str
    gateCleared: bool = None
    insight: ReviewResponseRewardPulseOption1InsightOption1 | None = None
    lapseCount: int
    momentumDelta: int
    partnerReaction: (
        ReviewResponseRewardPulseOption1PartnerReactionOption1
        | ReviewResponseRewardPulseOption1PartnerReactionOption2
        | None
    ) = None
    reviewCount: int
    shieldAvailable: bool
    shieldConsumed: bool
    tone: (
        Literal["hit"]
        | Literal["hint"]
        | Literal["miss"]
        | Literal["bounty"]
        | Literal["insight"]
        | Literal["gate_clear"]
        | Literal["secret_reveal"]
    )


class ReviewResponse(ResponsePayload):
    ab_assignments: ReviewResponseAbAssignments = None
    artifact_id: str = None
    card_state: str = None
    cbm_quadrant: str | None = None
    closed_book_retest_id: str = None
    confidence_status: str = None
    confirmed_after_delay: bool = None
    correct: bool | None
    cram_only: bool = None
    difficulty: int | float | None = None
    due_at: int | float | None = None
    ease: int | float | None = None
    effective_retention: int | float | None = None
    entry_id: int
    exam_capped: bool = None
    familiar_skip: bool = None
    fire_credited_count: int = None
    fire_credited_labels: list[str] = None
    fluency_modulated: bool = None
    fluency_overridden: bool = None
    fluency_state: str | None = None
    generative_recall: bool = None
    grade_image_only: bool = None
    grade_token: str = None
    grading_mode: str = None
    grading_tier: str = None
    hypercorrection_alert: bool = None
    interval_days: int | float | None = None
    is_cram: bool = None
    is_mistake: bool
    lapses: int = None
    last_review_at: int | float | None = None
    lucky_guess_clamped: bool = None
    lucky_guess_intercepted: bool = None
    mastered: bool
    mastery_sync: ReviewResponseMasterySync = None
    misconception_code: str = None
    normal_due_at: int | float = None
    normal_interval_days: int | float = None
    normal_state: ReviewResponseNormalState = None
    pending_confirmation: bool = None
    predicted_retrievability: int | float = None
    rating: Literal["again"] | Literal["hard"] | Literal["good"] | Literal["easy"]
    recall_draft_verdict: (
        Literal["correct"] | Literal["distractor"] | Literal["undetermined"] | None
    ) = None
    requested_rating: Literal["again"] | Literal["hard"] | Literal["good"] | Literal["easy"] = None
    response_time_ms: int | None = None
    review_count: int = None
    reward_pulse: ReviewResponseRewardPulseOption1 | None = None
    rubric_score_ratio: int | float = None
    self_report: bool
    session_run_id: str = None
    stability: int | float | None = None
    streak: int = 0
    target_pace_ms: int = None
    version: int


class PracticeOverrideFluencyResponse(ResponsePayload):
    due_at: int | float
    fluency_modulated: bool
    fluency_overridden: bool
    fluency_state: str = None
    interval_days: int | float
    rating: Literal["again"] | Literal["hard"] | Literal["good"] | Literal["easy"]


PracticeMomentumResponse = UndoReviewResponseMomentumState


class PracticeStepAuditResponse(ResponsePayload):
    claim: str
    entry_id: int
    expected_verdict: Literal["green"] | Literal["red"]
    prompt: str
    rationale: str
    steps: list[str]
    title: str


class PracticeTriadLockResponseItemsItem(ResponsePayload):
    expected: bool
    id: str
    statement: str
    tag: str


class PracticeTriadLockResponse(ResponsePayload):
    entry_id: int
    items: list[PracticeTriadLockResponseItemsItem]
    title: str


class PracticeFeynmanDefuseResponse(ResponsePayload):
    defused: bool
    entry_id: int
    feedback: str
    insight: ReviewResponseRewardPulseOption1InsightOption1 | None = None
    partnerReaction: (
        ReviewResponseRewardPulseOption1PartnerReactionOption1
        | ReviewResponseRewardPulseOption1PartnerReactionOption2
        | None
    ) = None


class PracticeAlchemySandboxResponseIngredientsItem(ResponsePayload):
    id: str
    label: str
    role: str


class PracticeAlchemySandboxResponseTimelineStepsItem(ResponsePayload):
    id: str
    text: str


class PracticeAlchemySandboxResponse(ResponsePayload):
    entry_id: int
    ingredients: list[PracticeAlchemySandboxResponseIngredientsItem]
    synthesis_result: str
    timeline_steps: list[PracticeAlchemySandboxResponseTimelineStepsItem]
    title: str
    valid_pair: list[str]


class PracticeRoundRecapResponseFieldNoteDraftOption1(ResponsePayload):
    created_at: int | float
    evidence_quote: str = None
    id: str
    observation: str
    partner_id: str
    status: Literal["pending"] | Literal["confirmed"] | Literal["dismissed"]
    topic: str
    updated_at: int | float


class PracticeRoundRecapResponseItemsItem(ResponsePayload):
    bug_tag: str = None
    due_at: int | float
    feedback_summary: str = None
    grade_band: str = None
    grading_mode: str = None
    id: int | float
    interval_days: int | float
    is_mistake: int | float
    knowledge_point_id: str = None
    last_artifact_id: str = None
    last_correct: bool | None = None
    last_is_cram: int | float = None
    last_misconception_code: str = None
    last_rating: str | None = None
    last_request_id: str | None = None
    last_reviewed_at: int | float | None = None
    last_session_run_id: str = None
    material_title: str = None
    module_id: str = None
    question: str
    question_type: str = None
    review_count: int | float
    score_earned: int | float | None = None
    score_max: int | float | None = None
    scratchpad_image_urls: list[str] = None
    section_title: str = None
    streak: int | float
    subject_id: str = None


class PracticeRoundRecapResponseMomentum(ResponsePayload):
    comboCount: int | float
    momentumTotal: int | float
    progression: UndoReviewResponseMomentumStateProgression = None
    redeemedBounties: int | float
    shieldAvailable: bool


class PracticeRoundRecapResponse(ResponsePayload):
    againCount: int
    clearedCount: int
    durationSec: int
    fieldNoteDraft: PracticeRoundRecapResponseFieldNoteDraftOption1 | None = None
    items: list[PracticeRoundRecapResponseItemsItem]
    momentum: PracticeRoundRecapResponseMomentum
    partnerReaction: (
        ReviewResponseRewardPulseOption1PartnerReactionOption1
        | ReviewResponseRewardPulseOption1PartnerReactionOption2
        | None
    ) = None
    total: int


class ImportPreviewResponseErrorsItem(ResponsePayload):
    message: str
    row: int | float


class ImportPreviewResponseSamplesItem(ResponsePayload):
    correct_answer: str
    difficulty: str
    explanation: str
    options: dict[str, str]
    question: str
    question_id: str = None
    question_type: str
    tags: list[str]
    user_answer: str


class ImportPreviewResponse(ResponsePayload):
    errors: list[ImportPreviewResponseErrorsItem]
    samples: list[ImportPreviewResponseSamplesItem]
    token: str | None
    total: int
    valid: int


class ImportCommitResponse(ResponsePayload):
    created: int | float
    duplicates: int | float
    entry_ids: list[int | float] = None
    total: int = None


class ReadPedagogyModeResponse(ResponsePayload):
    mode: str


class ClosedLoopStatsResponseTopRoiWeaknessesItem(ResponsePayload):
    action_href: str
    due_cards: int
    kc_id: str
    kc_label: str
    lapses: int | float
    mastery_pct: int | float
    retrievability_pct: int | float
    roi_score: int | float
    status: str


class ClosedLoopStatsResponse(ResponsePayload):
    active_blindspot_tags: list[str] = None
    captured_micro_checks: int
    cascaded_saved_count: int = None
    due_mistakes_count: int = None
    illusions_caught_count: int
    pedagogy_mode: Literal["auto"] | Literal["direct"] | Literal["coach"]
    recommended_href: str = None
    recommended_kind: (
        Literal["practice_transfer"] | Literal["mastery_focus"] | Literal["reading_check"]
    ) = None
    recommended_minutes: int = None
    top_roi_weaknesses: list[ClosedLoopStatsResponseTopRoiWeaknessesItem] = None
    transfer_verified_count: int


class MicroCheckGenerateResponseExtractiveClozeOption1Option2(ResponsePayload):
    hint: str
    prompt: str
    source_sentence: str


class MicroCheckGenerateResponse(ResponsePayload):
    blindspot_tag: str
    check_id: str
    extractive_cloze: MicroCheckGenerateResponseExtractiveClozeOption1Option2 | None
    is_offline_fallback: bool
    locator: int = None
    material_title: str = None
    options: dict[str, str]
    prompt_hint: str = None
    question: str
    question_mode: Literal["choice"] | Literal["generative"] = None
    solver_verified: bool


class MicroCheckCommitResponse(ResponsePayload):
    blindspot_tag: str
    check_id: str
    correct_answer: str
    entry_id: int
    explanation: str
    grading_tier: str = None
    is_correct: bool
    misconception_bridge: str = None
    misconception_code: str = None
    misconception_reason: str = None
    misconception_tag: str = None
    pending_confirmation: bool = None
    question_mode: Literal["choice"] | Literal["generative"] = None
    scheduled_in_days: int
    synced_mastery_kps: list[str] = None


class CreateEntryTransferChallengeResponse(ResponsePayload):
    challenge_id: str
    diagnosis_detail: str
    diagnosis_tag: str
    entry_id: int
    options: dict[str, str]
    prompt_hint: str = None
    question: str
    question_mode: Literal["choice"] | Literal["generative"] = None
    solver_verified: bool = None
    status: str = None
    was_original_correct: bool


class DiagnoseEntryDerivationStepsResponse(ResponsePayload):
    broken_step_number: int
    broken_step_text: str
    bug_tag: str
    detected_misconception: dict[str, str]
    diag_id: str
    diagnosis: str
    entry_id: int
    fix_guide: str
    misconception_persisted: bool
    total_steps: int


class VerifyEntryTransferChallengeResponse(ResponsePayload):
    challenge_id: str
    correct_answer: str
    diagnosis_tag: str
    entry_id: int
    explanation: str
    passed: bool
    question_mode: Literal["choice"] | Literal["generative"] = None
    scheduled_in_days: int
    synced_mastery_kps: list[str] = None
    verdict: Literal["transfer_mastered"] | Literal["illusion_caught"] | Literal["still_blocked"]


class MasteryPlacementGenerateResponseQuestionsItem(ResponsePayload):
    cascaded_count: int = None
    cascaded_names: list[str] = None
    item_id: str
    kp_id: str
    kp_name: str
    module_name: str
    options: dict[str, str]
    question: str


class MasteryPlacementGenerateResponse(ResponsePayload):
    all_mastered: bool
    path_id: str
    potential_exempted_total: int = None
    questions: list[MasteryPlacementGenerateResponseQuestionsItem]
    token: str
    topic_name: str


class MasteryPlacementSubmitResponseMapCounts(ResponsePayload):
    learning: int
    mastered: int
    new: int
    total: int


class MasteryPlacementSubmitResponseMapModulesItemKnowledgePointsItem(ResponsePayload):
    decay_warning: bool = None
    deferred: bool = None
    id: str
    live_mastery: int | float = None
    mastery: int | float
    mastery_source: Literal[""] | Literal["system"] | Literal["learner"]
    name: str
    override_note: str
    prerequisite_ids: list[str]
    retention_state: (
        Literal["new"]
        | Literal["learning"]
        | Literal["verified"]
        | Literal["pending_confirmation"]
        | Literal["decay_warning"]
        | Literal["decaying"]
        | Literal["familiar"]
    ) = None
    review_lapse_streak: int = None
    status: Literal["mastered"] | Literal["new"] | Literal["learning"]
    topic_source_ids: list[str]
    type: str


class MasteryPlacementSubmitResponseMapModulesItem(ResponsePayload):
    boss_best_score_pct: int | float | None = None
    boss_checkpoint_passed: bool = None
    gain_delta_pct: int | float | None = None
    id: str
    knowledge_points: list[MasteryPlacementSubmitResponseMapModulesItemKnowledgePointsItem]
    mastered: int
    name: str
    objective: str
    order: int
    pretest_score_pct: int | float | None = None
    total: int


class MasteryPlacementSubmitResponseMap(ResponsePayload):
    complete: bool
    counts: MasteryPlacementSubmitResponseMapCounts
    due_reviews: int
    modules: list[MasteryPlacementSubmitResponseMapModulesItem]
    name: str


class MasteryPlacementSubmitResponseResultsItem(ResponsePayload):
    cascaded_names: list[str] = None
    correct_answer: str
    explanation: str
    item_id: str
    kp_id: str
    kp_name: str
    module_name: str
    passed: bool
    unverifiable_reason: str = None
    user_answer: str
    verifiable: bool = None


class MasteryPlacementSubmitResponse(ResponsePayload):
    cascaded_exempted_count: int = None
    cascaded_objective_names: list[str] = None
    direct_passed_count: int = None
    exempted_count: int
    exempted_objective_ids: list[str]
    map: MasteryPlacementSubmitResponseMap
    path_id: str
    remaining_weak_objectives: list[str]
    results: list[MasteryPlacementSubmitResponseResultsItem]
    total_tested: int


class SmartImportExtractResponseItemsItem(ResponsePayload):
    correct_answer: str
    explanation: str
    item_id: str
    options: dict[str, str]
    page_locator: int | float = None
    question: str
    question_type: str
    tags: list[str]
    verification_note: str = None
    verified_by_solver: bool = None


class SmartImportExtractResponse(ResponsePayload):
    has_more_pages: bool = None
    items: list[SmartImportExtractResponseItemsItem]
    next_page_start: int | None = None
    scanned_page_end: int = None
    scanned_page_start: int | float = None
    source_label: str
    target: Literal["mistakes"] | Literal["bank"]
    token: str
    total: int
    total_pages: int = None
    vision_message: str = None
    vision_mode: str = None
    vision_required: bool = None


class SmartImportCommitResponse(ResponsePayload):
    entry_ids: list[int]
    imported_count: int
    synced_mastery_kps: list[str]
    target: str


class AnnotationToRecallCardResponse(ResponsePayload):
    blindspot_tag: str
    entry_id: int
    expected_answer: str
    locator: int
    question: str
    question_id: str


class AnnotationsBatchCardsPreviewResponseItemsItem(ResponsePayload):
    already_imported: bool = None
    correct_answer: str
    explanation: str = None
    item_id: str
    material_id: str = None
    page_locator: int | float = None
    question: str
    question_type: str
    tags: list[str] = None


class AnnotationsBatchCardsPreviewResponse(ResponsePayload):
    items: list[AnnotationsBatchCardsPreviewResponseItemsItem]
    material_id: str
    material_title: str
    skipped_citations: int
    skipped_short: int
    token: str


class AnnotationsBatchCardsCommitResponse(ResponsePayload):
    entry_ids: list[int]
    imported_count: int
    skipped_duplicates: int


class SprintGradeRecallResponseItemsItem(ResponsePayload):
    expected_answer: str
    feedback: str
    index: int
    passed: bool
    prompt: str


class SprintGradeRecallResponse(ResponsePayload):
    accuracy: int | float
    items: list[SprintGradeRecallResponseItemsItem]
    missed_count: int
    mistake_entry_ids: list[int]
    passed_count: int
    recommended_rating: Literal["again"] | Literal["hard"] | Literal["good"] | Literal["easy"]
    reflection_summary: str
    total: int


class KaoyanAutoPlanResponseTasksItem(ResponsePayload):
    due_date: str
    minutes: int
    source_blindspot: str = None
    subject_id: str
    title: str


class KaoyanAutoPlanResponse(ResponsePayload):
    blindspots_used: list[str]
    tasks: list[KaoyanAutoPlanResponseTasksItem]
    week_start: str


class ReadInlineSourceSnippetResponse(ResponsePayload):
    has_formula_garble: bool
    locator: int
    material_id: str
    page_image_url: str
    render_mode: str
    text: str
    title: str
    unit_count: int


class CreateEntryMicroRemediationResponseMathLabOption1FunctionsItem(ResponsePayload):
    color: str = None
    expr: str
    label: str = None


class CreateEntryMicroRemediationResponseMathLabOption1Integral(ResponsePayload):
    enabled: bool
    field_from: int | float = Field(default=None, alias="from")
    func_index: int | float = None
    to: int | float = None


class CreateEntryMicroRemediationResponseMathLabOption1ParamsItem(ResponsePayload):
    initial: int | float
    label: str
    max: int | float
    min: int | float
    name: str
    step: int | float


class CreateEntryMicroRemediationResponseMathLabOption1Tangent(ResponsePayload):
    enabled: bool
    func_index: int | float = None
    initial_x: int | float = None


class CreateEntryMicroRemediationResponseMathLabOption1VectorsItem(ResponsePayload):
    color: str = None
    label: str = None
    x: str | int | float
    y: str | int | float


class CreateEntryMicroRemediationResponseMathLabOption1View(ResponsePayload):
    x_max: int | float
    x_min: int | float
    y_max: int | float
    y_min: int | float


class CreateEntryMicroRemediationResponseMathLabOption1(ResponsePayload):
    functions: list[CreateEntryMicroRemediationResponseMathLabOption1FunctionsItem] = None
    integral: CreateEntryMicroRemediationResponseMathLabOption1Integral = None
    params: list[CreateEntryMicroRemediationResponseMathLabOption1ParamsItem] = None
    tangent: CreateEntryMicroRemediationResponseMathLabOption1Tangent = None
    vectors: list[CreateEntryMicroRemediationResponseMathLabOption1VectorsItem] = None
    view: CreateEntryMicroRemediationResponseMathLabOption1View


class CreateEntryMicroRemediationResponse(ResponsePayload):
    core_bridge: str
    entry_id: int
    from_distractor_tag: bool = None
    has_formula_garble: bool
    has_source: bool
    locator: int
    material_id: str
    material_title: str
    math_lab: CreateEntryMicroRemediationResponseMathLabOption1 | None = None
    misconception_code: str = None
    page_image_url: str
    prerequisite_root_cause: CheckResponsePrerequisiteRootCauseOption1 | None = None
    trap_hit: str
    why_wrong: str


class ReadCognitiveHabitLedgerResponseCognitiveHabitsItem(ResponsePayload):
    count: int | float
    id: str
    label: str
    prescription: str


class ReadCognitiveHabitLedgerResponse(ResponsePayload):
    active_blindspots_count: int
    cognitive_habits: list[ReadCognitiveHabitLedgerResponseCognitiveHabitsItem]
    delayed_retention_rate: int | float | None
    delayed_retention_samples: int
    first_pass_transfer_rate: int | float
    graduated_blindspots_count: int
    total_transfer_tested: int
    transfer_sufficient_samples: bool = None
    verified_mastered_count: int | float


class RunCourseBootstrapResponseChapterSpineItem(ResponsePayload):
    kp_count: int
    module_id: str
    name: str
    page_end: int
    page_start: int
    reading_href: str


class RunCourseBootstrapResponse(ResponsePayload):
    chapter_spine: list[RunCourseBootstrapResponseChapterSpineItem] = None
    course_title: str
    mastery_href: str
    material_id: str = None
    message: str = None
    modules_count: int
    objectives_count: int
    ok: bool = None
    path_id: str
    practice_href: str
    reading_href: str = None
    seeded_questions: int = None
    seeded_questions_count: int
    status: str = None
    toc_source: str = None
    total_pages: int = None
    vision_required: bool = None


class GradeEntrySubmissionResponseCodeCounterexampleOption1(ResponsePayload):
    actual: str
    expected: str
    input: str


class GradeEntrySubmissionResponseRubricItemsItem(ResponsePayload):
    comment: str
    criterion: str
    earned: int | float
    hit: bool
    points: int | float


class GradeEntrySubmissionResponseStepVerdictsItem(ResponsePayload):
    hint: str = None
    index: int | float
    status: str
    text: str


class GradeEntrySubmissionResponse(ResponsePayload):
    artifact_id: str = None
    bug_tag: str
    code_counterexample: GradeEntrySubmissionResponseCodeCounterexampleOption1 | None = None
    earliest_error_step: int | float | None
    earliest_error_text: str
    entry_id: int
    error_category: (
        Literal["reading_misread"]
        | Literal["premise_misuse"]
        | Literal["algebra_slip"]
        | Literal["complete"]
    )
    feedback_summary: str
    grade_token: str = None
    grading_mode: (
        Literal["symbolic_verified"]
        | Literal["symbolic_partial"]
        | Literal["code_unit_test"]
        | Literal["ai_rubric"]
        | Literal["ai_rubric_strict"]
        | Literal["multimodal_rubric"]
        | Literal["multimodal_rubric_strict"]
    )
    key_point_checklist: list[str] = None
    misconception_code: str = None
    passed: bool
    rubric_items: list[GradeEntrySubmissionResponseRubricItemsItem]
    score_earned: int | float
    score_max: int | float
    score_ratio: int | float
    scratchpad_image_urls: list[str] = None
    step_verdicts: list[GradeEntrySubmissionResponseStepVerdictsItem] = None
    transcribed_steps: list[str]


class CaptureChatTurnQuestionResponse(ResponsePayload):
    blindspot_tag: str
    entry_id: int
    practice_href: str
    question: str
    question_id: str
    synced_mastery_kps: list[str]


class BuildExamCheatsheetResponseMetricItem(ResponsePayload):
    detail: str = ""
    key: str
    label: str
    value: str


class BuildExamCheatsheetResponseRedlineItem(ResponsePayload):
    count: int | None = None
    prescription: str
    source: Literal["habit", "subject_rule"] = "subject_rule"
    title: str


class BuildExamCheatsheetResponseFormulaMistakeItem(ResponsePayload):
    formula_or_prompt: str
    key_conclusion: str
    kind: Literal["mistake", "formula"] = "formula"
    pitfall_tip: str = ""
    source_label: str = ""
    title: str


class BuildExamCheatsheetResponseTrapItem(ResponsePayload):
    detail: str
    tag: str


class BuildExamCheatsheetResponsePriorityKpItem(ResponsePayload):
    kp_id: str
    tier: str = "A"
    title: str


class BuildExamCheatsheetResponse(ResponsePayload):
    formulas_and_mistakes: list[BuildExamCheatsheetResponseFormulaMistakeItem] | None = None
    habits_count: int
    illusions_count: int
    markdown: str
    metrics: list[BuildExamCheatsheetResponseMetricItem] | None = None
    pinned_notes_count: int = 0
    priority_kps: list[BuildExamCheatsheetResponsePriorityKpItem] | None = None
    redlines: list[BuildExamCheatsheetResponseRedlineItem] | None = None
    stubborn_count: int
    subject_id: str | None = None
    title: str
    transfer_traps: list[BuildExamCheatsheetResponseTrapItem] | None = None
    weak_kps_count: int


class CreateReadingActiveBriefResponseExtractiveClozeOption1(ResponsePayload):
    expected_answer: str
    hint: str
    prompt: str
    source_sentence: str


class CreateReadingActiveBriefResponseGateQuestion(ResponsePayload):
    blindspot_tag: str
    check_id: str = None
    correct_answer: str
    expected_answer: str = None
    explanation: str
    options: dict[str, str]
    prompt_hint: str = None
    question: str
    question_mode: Literal["choice"] | Literal["cloze"] = None


class CreateReadingActiveBriefResponsePageSymbolsItem(ResponsePayload):
    cross_page: bool
    definition: str
    first_locator: int | float
    kind: str
    symbol: str


class CreateReadingActiveBriefResponse(ResponsePayload):
    core_formula_and_boundary: str
    extractive_cloze: CreateReadingActiveBriefResponseExtractiveClozeOption1 | None = None
    gate_question: CreateReadingActiveBriefResponseGateQuestion
    has_formula_garble: bool
    is_offline_fallback: bool = None
    killer_counterexample: str
    locator: int
    material_id: str
    material_title: str
    page_symbols: list[CreateReadingActiveBriefResponsePageSymbolsItem] = None
    skeleton: list[str]
    vision_used: bool


class GetPracticeStudyTargetResponse(ResponsePayload):
    active_goal_plan_id: str | None
    active_goal_tier: str | None
    active_verification_gate: str | None
    base_retention: int | float = None
    daily_budget: int | float
    days_to_exam: int | None
    desired_retention: int | float
    exam_date: str | None
    exam_source: str
    extra_new_today: int = None
    new_cards_per_day: int | float = None
    overview_only_no_debt: bool
    require_closed_book_verification: bool
    require_step_audit: bool
    safe_dr_clamped: bool = False
    tier_governed_retention: bool
    triage_dr_lock: bool
    vacation_active: bool = False
    vacation_start_date: str | None = None
    vacation_until: str | None = None
    vacation_days: int | None = None
    vacation_daily_cap: int = 0
    vacation_note: str = ""
    vacation_suppressed_due_count: int = 0
    needs_post_vacation_ramp: bool = False


UpdatePracticeStudyTargetResponse = GetPracticeStudyTargetResponse


class VacationModeResponse(ResponsePayload):
    vacation_active: bool
    vacation_start_date: str | None = None
    vacation_until: str | None = None
    vacation_days: int | None = None
    vacation_daily_cap: int = 0
    vacation_note: str = ""
    needs_post_vacation_ramp: bool = False
    timezone: str = "UTC"


class VacationResumeResponse(ResponsePayload):
    ok: bool
    vacation_active: Literal[False] = False
    needs_post_vacation_ramp: Literal[False] = False
    rescheduled_count: int
    kept_today: int
    spread_days: int
    per_day_counts: dict[str, int] = Field(default_factory=dict)


class CreateVideoSlideMicroCheckResponse(ResponsePayload):
    blindspot_tag: str
    check_id: str
    expected_answer: str = None
    extractive_cloze: CreateReadingActiveBriefResponseExtractiveClozeOption1 | None = None
    is_offline_fallback: bool = None
    locator: int
    material_id: str
    material_title: str
    options: dict[str, str]
    prompt_hint: str = None
    question: str
    question_mode: Literal["choice"] | Literal["generative"]
    slide_takeaway: str
    solver_verified: bool
    time_label: str
    timestamp: int | float
    vision_used: bool


class GetPracticeTurnGuardResponseGuardOption1Option1(ResponsePayload):
    assistant_message_id: int | None
    followup_question: str
    full_content: str = None
    is_first_turn: bool
    knowledge_point: str
    leak_fold_char_offset: int | None
    leaked: bool
    pedagogy_mode: str
    session_id: str
    student_attempt_correct: bool | None
    student_attempt_graded: bool
    student_tried_first: bool
    turn_id: str
    tutor_consistency: str


class GetPracticeTurnGuardResponse(ResponsePayload):
    guard: GetPracticeTurnGuardResponseGuardOption1Option1 | None


class SkipColdStartDiagnosticEndpointResponse(ResponsePayload):
    linked_path_id: str = None
    material_id: str
    status: str


class StartChapterBossCheckpointEndpointResponseQuestionsItem(ResponsePayload):
    is_unseen_transfer: bool
    item_id: str
    kc_id: str
    kc_name: str
    options: dict[str, str]
    question: str
    question_type: str


class StartChapterBossCheckpointEndpointResponse(ResponsePayload):
    checkpoint_id: str
    hints_enabled: bool
    mode: Literal["boss"] | Literal["pretest"] = None
    module_id: str
    module_name: str
    pass_threshold_pct: int | float
    path_id: str
    questions: list[StartChapterBossCheckpointEndpointResponseQuestionsItem]
    time_limit_sec: int | float
    unseen_transfer_count: int | float
    unverifiable_reason: str = None
    verifiable: bool = None


class SubmitChapterBossCheckpointEndpointResponseResultsItem(ResponsePayload):
    correct: bool | None
    expected_answer: str
    explanation: str
    grading_tier: str
    is_unseen_transfer: bool
    item_id: str
    kc_id: str
    kc_name: str
    user_answer: str


class SubmitChapterBossCheckpointEndpointResponse(ResponsePayload):
    best_score_pct: int | float | None = None
    checkpoint_id: str
    elapsed_sec: int
    feedback_summary: str
    gain_delta_pct: int | float | None = None
    mode: Literal["boss"] | Literal["pretest"] = None
    module_id: str
    module_name: str
    next_module_locked: bool
    passed: bool
    path_id: str
    pretest_score_pct: int | float | None = None
    queued_entry_ids: list[int | float]
    queued_phase1_count: int
    results: list[SubmitChapterBossCheckpointEndpointResponseResultsItem]
    score_earned: int
    score_pct: int | float
    score_total: int
    timed_out: bool
    unverifiable_reason: str = None
    verifiable: bool = None
    verified_chapter_mastery: bool


class GetKcRegistryEndpointResponseCoverage(ResponsePayload):
    coverage_pct: int | float
    tagged_entries: int
    total_entries: int
    untagged_entries: int


class GetKcRegistryEndpointResponseKcsItem(ResponsePayload):
    entry_count: int | float
    kc_id: str
    label: str
    refinement_tier: str
    source_path_id: str


class GetKcRegistryEndpointResponse(ResponsePayload):
    coverage: GetKcRegistryEndpointResponseCoverage
    kcs: list[GetKcRegistryEndpointResponseKcsItem]


class TriggerKcBackfillEndpointResponseLlmRefinementOption1(ResponsePayload):
    attempted: int = None
    refined: int
    skipped_reason: str = None


class TriggerKcBackfillEndpointResponse(ResponsePayload):
    coverage_pct: int | float
    distinct_kcs: int
    llm_refinement: TriggerKcBackfillEndpointResponseLlmRefinementOption1 | None = None
    tagged_entries: int
    total_entries: int
    untagged_entries: int
    updated: int


class RetagEntryKcEndpointResponse(ResponsePayload):
    alias_recorded: bool
    entry_id: int
    grade_band: str = None
    kc_id: str
    kc_label: str
    merged_siblings: int | float
    module_id: str = None
    previous_kc_id: str
    subject_id: str = None
    taxonomy_source: str = None


class UndoAutoEnqueuedCardEndpointResponse(ResponsePayload):
    draft_id: str
    status: str
    suspended_entry_id: int | None


class GetReminderPrefsEndpointResponse(ResponsePayload):
    asked_once: bool
    calendar_event_id: str
    enabled: bool
    reminder_time: str
    timezone: str
    updated_at: int | float


UpdateReminderPrefsEndpointResponse = GetReminderPrefsEndpointResponse


class SyncReminderCalendarEndpointResponse(ResponsePayload):
    event_id: str
    prefs: GetReminderPrefsEndpointResponse
    reminder_time: str
    synced: bool
    timezone: str
    title: str


class GetCardInboxEndpointResponseLeechesItem(ResponsePayload):
    correct_answer: str
    entry_id: int
    explanation: str
    knowledge_point_id: str
    lapses: int
    material_id: str
    material_title: str
    question: str
    review_count: int
    stability: int | float


class GetCardInboxEndpointResponse(ResponsePayload):
    accepted_today_count: int
    advisory: str
    daily_soft_cap: int | float
    leech_count: int
    leeches: list[GetCardInboxEndpointResponseLeechesItem]
    over_daily_soft_cap: bool
    pending_count: int


class StageCardToInboxEndpointResponseOcclusionOption1Option2BoxesItem(ResponsePayload):
    id: str
    label: str
    x0: int | float
    x1: int | float
    y0: int | float
    y1: int | float


class StageCardToInboxEndpointResponseOcclusionOption1Option2(ResponsePayload):
    active_box_id: str
    bbox: list[int] | None
    boxes: list[StageCardToInboxEndpointResponseOcclusionOption1Option2BoxesItem]
    image_data_url: str
    locator: int
    material_id: str
    mode: str


class StageCardToInboxEndpointResponse(ResponsePayload):
    correct_answer: str = None
    created_at: int | float = None
    deduplicated: bool
    draft_id: str
    occlusion: StageCardToInboxEndpointResponseOcclusionOption1Option2 | None = None
    quality_issues: list[str]
    quality_score: int
    question: str = None
    question_type: str = None
    source_kind: str
    status: str


class StageImageOcclusionEndpointResponse(ResponsePayload):
    cards: list[StageCardToInboxEndpointResponse]
    created_count: int | float
    total_cards: int


SuspendLeechEndpointResponse = PracticeSuspendCardResponse


class SplitLeechEndpointResponseCardsItem(ResponsePayload):
    answer: str
    question: str


class SplitLeechEndpointResponse(ResponsePayload):
    cards: list[SplitLeechEndpointResponseCardsItem] = None
    entry_id: int = None
    preview_token: str = None
    reason: str = None
    status: (
        Literal["preview"]
        | Literal["model_required"]
        | Literal["model_timeout"]
        | Literal["provider_error"]
        | Literal["invalid_model_output"]
        | Literal["verification_failed"]
    )


class CommitSplitEndpointResponseStagedChildrenItem(ResponsePayload):
    draft_id: str


class CommitSplitEndpointResponse(ResponsePayload):
    parent_entry_id: int
    parent_suspended: bool
    staged_children: list[CommitSplitEndpointResponseStagedChildrenItem]
    status: str


class AnalyzeExamTriageEndpointResponseActionsItem(ResponsePayload):
    detail: str
    id: str
    label: str


class AnalyzeExamTriageEndpointResponseCounts(ResponsePayload):
    at_risk: int
    critical: int
    high_risk_total: int
    safe: int


class AnalyzeExamTriageEndpointResponseCurrentStudyTarget(ResponsePayload):
    active_goal_plan_id: str | None
    active_goal_tier: str | None
    active_verification_gate: str | None
    base_retention: int | float
    days_to_exam: int | None
    desired_retention: int | float
    exam_source: str
    extra_new_today: int
    overview_only_no_debt: bool
    require_closed_book_verification: bool
    require_step_audit: bool
    subject_targets: dict[str, Any] = None
    tier_governed_retention: bool
    triage_dr_lock: bool


class AnalyzeExamTriageEndpointResponseTopRiskCardsItem(ResponsePayload):
    entry_id: int
    grade_band: str = None
    knowledge_point_id: str
    lapses: int
    material_id: str
    material_title: str
    module_id: str = None
    predicted_exam_retrievability: int | float
    question: str
    review_count: int
    risk_bucket: Literal["critical"] | Literal["at_risk"] | Literal["safe"]
    subject_id: str = None


class AnalyzeExamTriageEndpointResponseWorkload(ResponsePayload):
    focus_cram_limit: int
    overload_ratio: int | float
    overloaded: bool
    recommended_desired_retention: int | float
    recommended_new_cards_per_day: int
    required_daily_minutes: int | float


class AnalyzeExamTriageEndpointResponse(ResponsePayload):
    actions: list[AnalyzeExamTriageEndpointResponseActionsItem]
    avg_exam_readiness_pct: int | float
    reviewed_card_count: int | None = None
    reviewed_exam_recall_pct: float | None = None
    counts: AnalyzeExamTriageEndpointResponseCounts
    current_study_target: AnalyzeExamTriageEndpointResponseCurrentStudyTarget
    daily_minutes: int
    days_left: int | float
    exam_date: str
    module_id: str = None
    subject_id: str = None
    top_risk_cards: list[AnalyzeExamTriageEndpointResponseTopRiskCardsItem]
    total_active_cards: int
    workload: AnalyzeExamTriageEndpointResponseWorkload
    zero_token: bool


class ApplyExamStopBleedingEndpointResponse(ResponsePayload):
    applied: bool
    material_id: str = None
    previous_target: AnalyzeExamTriageEndpointResponseCurrentStudyTarget
    recommended_desired_retention: int | float
    subject_id: str = None
    updated_target: AnalyzeExamTriageEndpointResponseCurrentStudyTarget


class GenerateOrGradeIsomorphicVariantEndpointResponseGraded(ResponsePayload):
    cleared_rows: int = None
    clears_misconception_alert: bool
    correct: bool | None
    matched_trap: bool
    persisted: bool = None
    reason: str


class IsomorphicVariantUnavailable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_id: int
    status: Literal[
        "model_required",
        "model_timeout",
        "provider_error",
        "invalid_model_output",
        "verification_failed",
    ]
    reason: str | None = None


class IsomorphicVariantQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_id: int
    status: Literal["ready"]
    variant_id: str
    isomorphic_variant: Literal[True]
    verification_badge: str
    verified_by: str
    assessment_modality: (
        Literal["stem_symbolic"]
        | Literal["verbal_reasoning"]
        | Literal["exam_mcq"]
        | Literal["concept_written"]
    ) = "stem_symbolic"
    question_mode: Literal["choice"] | Literal["symbolic"] | Literal["written"] = "symbolic"
    misconception_code: str
    misconception_tag: str
    question: str
    options: dict[str, str] = Field(default_factory=dict)
    hint: str
    bridge: str


class IsomorphicVariantAssessment(IsomorphicVariantQuestion):
    graded: GenerateOrGradeIsomorphicVariantEndpointResponseGraded
    explanation: str
    selected_option: str = ""
    wrong_option_reason: str = ""


GenerateOrGradeIsomorphicVariantEndpointResponse = (
    IsomorphicVariantAssessment | IsomorphicVariantQuestion | IsomorphicVariantUnavailable
)


class BuildExamCramQueueEndpointResponseItemsItem(ResponsePayload):
    correct_answer: str
    entry_id: int
    grade_band: str = None
    knowledge_point_id: str
    lapses: int
    material_id: str
    material_title: str
    module_id: str = None
    predicted_exam_retrievability: int | float
    question: str
    subject_id: str = None


class BuildExamCramQueueEndpointResponse(ResponsePayload):
    cram_only: bool
    days_left: int | float
    entry_ids: list[int]
    exam_date: str
    items: list[BuildExamCramQueueEndpointResponseItemsItem]
    mutates_fsrs: bool
    threshold: int | float
    total_high_risk: int


class GradeA4WorksheetReturnEndpointResponseItemsItem(ResponsePayload):
    correct: bool
    entry_id: int
    grading_tier: str = None
    idempotent_replay: bool
    rating: str = None
    reason: str = None
    request_id: str
    status: str


class GradeA4WorksheetReturnEndpointResponse(ResponsePayload):
    correct_count: int
    graded_count: int
    items: list[GradeA4WorksheetReturnEndpointResponseItemsItem]
    replayed_count: int
    total: int
    worksheet_id: str


class ParseA4WorksheetPhotoEndpointResponseItemsItem(ResponsePayload):
    entry_id: int
    transcribed_answer: str


class ParseA4WorksheetPhotoEndpointResponse(ResponsePayload):
    detail: str = None
    items: list[ParseA4WorksheetPhotoEndpointResponseItemsItem]
    lines_text: str
    provider_model: str = None
    status: str
    worksheet_id: str


class ListPracticeExportFiltersEndpointResponseKcsItem(ResponsePayload):
    count: int
    tag: str


class ListPracticeExportFiltersEndpointResponseMaterialsItem(ResponsePayload):
    count: int
    id: str
    title: str


class ListPracticeExportFiltersEndpointResponse(ResponsePayload):
    kcs: list[ListPracticeExportFiltersEndpointResponseKcsItem]
    materials: list[ListPracticeExportFiltersEndpointResponseMaterialsItem]


class ExportPracticeCardsEndpointResponseItemsItem(ResponsePayload):
    citation: str
    correct_answer: str
    explanation: str
    id: int
    is_mistake: bool
    kc_tag: str
    lapses: int
    options: dict[str, str | dict[str, Any]]
    question: str
    question_type: str
    user_answer: str


class ExportPracticeCardsEndpointResponse(ResponsePayload):
    items: list[ExportPracticeCardsEndpointResponseItemsItem]
    total: int


class PushPracticeToAnkiConnectEndpointResponse(ResponsePayload):
    deck_name: str
    duplicates_or_skipped: int
    total: int


class StartTarnPocketEndpointResponseAvailableIpsItem(ResponsePayload):
    ip: str
    is_virtual: bool = None
    label: str = None
    recommended: bool


class StartTarnPocketEndpointResponse(ResponsePayload):
    available_ips: list[StartTarnPocketEndpointResponseAvailableIpsItem]
    pair_url: str | None
    paired: bool = None
    pending_scratchpads: int
    qr_svg: str | None
    running: bool


StopTarnPocketEndpointResponse = StartTarnPocketEndpointResponse


GetTarnPocketStatusEndpointResponse = StartTarnPocketEndpointResponse


class GetSamplePacksStatusEndpointResponseInstalledItem(ResponsePayload):
    installed_at: int | float
    language: str
    material_id: str
    practice_href: str
    question_count: int
    read_href: str
    title: str
    workspace_id: str


class GetSamplePacksStatusEndpointResponsePacksItem(ResponsePayload):
    page_count: int
    question_count: int


class GetSamplePacksStatusEndpointResponse(ResponsePayload):
    installed: list[GetSamplePacksStatusEndpointResponseInstalledItem]
    packs: list[GetSamplePacksStatusEndpointResponsePacksItem]


class InstallSamplePackEndpointResponse(ResponsePayload):
    practice_href: str
    read_href: str


class RemoveSamplePacksEndpointResponse(ResponsePayload):
    removed_materials: int
    removed_packs: list[str]
    removed_questions: int


class DetectLocalZoteroEndpointResponse(ResponsePayload):
    candidates: list[str]
    found: bool
    path: str


class ListObsidianVaultsEndpointResponseVaultsItem(ResponsePayload):
    name: str
    vault_path: str


class ListObsidianVaultsEndpointResponse(ResponsePayload):
    vaults: list[ListObsidianVaultsEndpointResponseVaultsItem]


class SyncToObsidianVaultEndpointResponse(ResponsePayload):
    materials_count: int
    mistakes_count: int
    tarn_folder: str
    vault_path: str
    written_files: list[str]


class ImportFromObsidianVaultEndpointResponsePreviewItem(ResponsePayload):
    correct_answer: str
    question: str


class ImportFromObsidianVaultEndpointResponse(ResponsePayload):
    preview: list[ImportFromObsidianVaultEndpointResponsePreviewItem]
    preview_only: bool


class ImportBibliographyEndpointResponseItemsItem(ResponsePayload):
    kind: str
    material_kind: str
    title: str


class ImportBibliographyEndpointResponse(ResponsePayload):
    imported_count: int
    items: list[ImportBibliographyEndpointResponseItemsItem]
    note_count: int
    pdf_count: int
    read_href: str
    skipped_count: int
    skipped_reasons: list[dict[str, str]]
    total_count: int
    truncated: bool


class ImportPaperByIdentifierEndpointResponse(ResponsePayload):
    has_arxiv_html: bool
    has_openreview: bool
    ingest_status: Literal["pdf_imported"] | Literal["paywalled_metadata_only"]
    is_retracted: bool
    material_id: str
    material_kind: Literal["paper"] | Literal["general"]
    read_href: str = None
    title: str
    workspace_id: str = None


class DetectZoteroHybridEndpointResponseCollectionsItem(ResponsePayload):
    key: str
    name: str


class DetectZoteroHybridEndpointResponse(ResponsePayload):
    collections: list[DetectZoteroHybridEndpointResponseCollectionsItem]
    hybrid_ready: bool
    local_api_online: bool
    local_api_url: str
    sqlite_candidates: list[str]
    sqlite_found: bool
    sqlite_path: str


class GetAcademicPrefsEndpointResponse(ResponsePayload):
    external_bilingual_cli: str
    offline_mode: bool
    openalex_email: str
    openalex_key_configured: bool
    semantic_scholar_key_configured: bool
    unpaywall_email: str


UpdateAcademicPrefsEndpointResponse = GetAcademicPrefsEndpointResponse


class ListStudyPacksBuiltinsEndpointResponseBuiltinsItem(ResponsePayload):
    installed: bool
    kc_count: int
    persona_name: str
    question_count: int


class ListStudyPacksBuiltinsEndpointResponse(ResponsePayload):
    builtins: list[ListStudyPacksBuiltinsEndpointResponseBuiltinsItem]


class ExportStudyPackEndpointResponseSampleQuestionsItem(ResponsePayload):
    correct_answer: str
    explanation: str
    kc_tag: str
    options: dict[str, str]
    question: str
    question_type: str


class ExportStudyPackEndpointResponseSprintTemplate(ResponsePayload):
    daily_minutes: int
    new_cards_per_day: int
    strategy: str


class ExportStudyPackEndpointResponse(ResponsePayload):
    description: str
    domain: str
    pack_id: str
    persona: dict[str, str] | None
    recommended_skills: list[str]
    sample_questions: list[ExportStudyPackEndpointResponseSampleQuestionsItem]
    sprint_template: ExportStudyPackEndpointResponseSprintTemplate
    title: str


class ImportStudyPackEndpointResponse(ResponsePayload):
    daily_quota_applied: int | None
    kc_count: int
    kc_registered_count: int
    mastery_href: str
    mastery_path_id: str
    pack_id: str
    persona_applied: str
    recommended_new_cards_per_day: int | None
    seeded_questions: int
    target_pool: str
    title: str


class GetWebdavSyncConfigEndpointResponseRollingBackupsItem(ResponsePayload):
    created_at: int | float
    size_bytes: int


class GetWebdavSyncConfigEndpointResponse(ResponsePayload):
    allow_lan_webdav: bool = False
    auto_sync: bool
    base_url: str
    enabled: bool
    has_password: bool
    last_pull_at: int | float | None = None
    last_push_at: int | float | None = None
    last_sha256: str
    last_status: str
    last_sync_at: int | float | None = None
    password: str
    preset: str
    remote_folder: str
    rolling_backups: list[GetWebdavSyncConfigEndpointResponseRollingBackupsItem]
    schema_version: str = "lucern.sync.v3"
    username: str


UpdateWebdavSyncConfigEndpointResponse = GetWebdavSyncConfigEndpointResponse


class TestWebdavSyncEndpointResponse(ResponsePayload):
    detail: str = None
    ok: bool
    status: str


class PushWebdavSyncEndpointResponse(ResponsePayload):
    bytes_uploaded: int
    card_count: int
    event_count: int
    ok: bool
    pushed_at: int | float


class PullWebdavSyncEndpointResponseBackup(ResponsePayload):
    card_count: int
    size_bytes: int


class PullWebdavSyncEndpointResponse(ResponsePayload):
    backup: PullWebdavSyncEndpointResponseBackup
    deleted_cards: int
    inserted_cards: int
    merged_events: int
    ok: bool
    pulled_at: int | float
    updated_cards: int
    updated_states: int


class CreateWebdavPairLinkEndpointResponse(ResponsePayload):
    ok: bool
    pair_url: str
    pin: str
    qr_svg: str | None
    use_proxy: bool


class RollbackWebdavSyncEndpointResponse(ResponsePayload):
    deleted_cards: int
    inserted_cards: int
    merged_events: int
    ok: bool
    updated_cards: int
    updated_states: int


class GetDueRemindersConfigEndpointResponse(ResponsePayload):
    channel: str
    enabled: bool
    has_webhook: bool
    language: str
    last_sent_slot: str
    last_status: str
    min_due_count: int
    pocket_hint_url: str
    schedule_times: list[str]
    timezone: str
    webhook_url: str


UpdateDueRemindersConfigEndpointResponse = GetDueRemindersConfigEndpointResponse


class TestDueRemindersEndpointResponsePayloadContent(ResponsePayload):
    text: str


class TestDueRemindersEndpointResponsePayloadText(ResponsePayload):
    content: str


class TestDueRemindersEndpointResponsePayload(ResponsePayload):
    body: str = None
    content: TestDueRemindersEndpointResponsePayloadContent = None
    desp: str = None
    group: str = None
    msg_type: str = None
    msgtype: str = None
    text: TestDueRemindersEndpointResponsePayloadText = None
    title: str = None
    url: str = None


class TestDueRemindersEndpointResponse(ResponsePayload):
    channel: str = None
    dry_run: bool = None
    due_count: int
    payload: TestDueRemindersEndpointResponsePayload = None
    reason: str = None
    sent: bool


class GetRetentionContractEndpointResponse(ResponsePayload):
    backlog_alert: bool
    backlog_pool_count: int
    comeback_gap_detected: bool = False
    completed: bool
    completed_via: str
    daily_budget: int
    days_since_last_review: int | None = None
    desired_retention: float = 0.9
    due_today_count: int
    frozen_count: int = 0
    maintenance_mode: str = "standard"
    min_cards: int
    overdue_count: int
    progress_pct: int
    reading_actions_today: int
    recommended_spread_days: int
    remaining: int
    reviewed_today: int
    today_target_cards: int
    total_cards: int


class SetMaintenanceModeEndpointResponse(ResponsePayload):
    affected_cards: int
    desired_retention: float
    mode: str
    ok: bool


class SmoothOverdueBacklogEndpointResponse(ResponsePayload):
    kept_today: int
    ok: bool
    per_day_counts: dict[str, int] = None
    rescheduled_count: int
    spread_days: int = None


class ListCuratedPacksEndpointResponsePacksItem(ResponsePayload):
    card_count: int
    category: str
    installed: bool
    installed_count: int
    pack_id: str
    source: str
    summary: str
    title: str


class ListCuratedPacksEndpointResponse(ResponsePayload):
    packs: list[ListCuratedPacksEndpointResponsePacksItem]
    total: int


class InstallCuratedPackEndpointResponse(ResponsePayload):
    installed_count: int
    ok: bool
    pack_id: str
    practice_href: str
    title: str


class RemoveCuratedPackEndpointResponse(ResponsePayload):
    ok: bool
    pack_id: str
    removed_count: int


class GenerateAudioBriefEndpointResponseSegmentsItem(ResponsePayload):
    citation: str = None
    entry_id: int | float = None
    id: str
    kind: str
    pause_seconds: int | float
    text: str


class GenerateAudioBriefEndpointResponse(ResponsePayload):
    audio_available: bool
    audio_url: str
    brief_id: str
    cached: bool
    cram_only: bool = None
    estimated_seconds: int
    exam_date: str = None
    fallback_reason: str
    item_count: int
    language: Literal["zh"] | Literal["en"]
    material_id: str = None
    mode: Literal["paper"] | Literal["daily_mistakes"]
    segments: list[GenerateAudioBriefEndpointResponseSegmentsItem]
    targeted_entry_ids: list[int] = None
    title: str
    voice_tier: str


class SyncPaperToObsidianEndpointResponse(ResponsePayload):
    citekey: str
    material_id: str
    ok: bool
    preserved_user_notes: bool
    relative_path: str


class GetClosedBookRetestsResponseRetestsItem(ResponsePayload):
    attempts: int | float
    due_at: int | float
    entry_id: int | float
    hints_used: int | float
    kc_id: str
    question: str
    retest_id: str
    status: str


class GetClosedBookRetestsResponse(ResponsePayload):
    count: int
    retests: list[GetClosedBookRetestsResponseRetestsItem]
    synergy_id: str


class PostRegisterClosedBookResponse(ResponsePayload):
    blocked: bool | None = None
    due_at: int | float = None
    entry_id: int = None
    gate_triggered: bool
    hints_used: int = None
    kc_id: str = None
    mastery_cap_status: str
    reason: str = None
    retest_id: str = None
    synergy_id: str


class PostSubmitClosedBookResponse(ResponsePayload):
    blocked: bool | None = None
    already_passed: bool = None
    attempts: int = None
    closed_book_passed: bool
    derivation_verified: bool = None
    detected_misconception: str = None
    due_at: int | float = None
    earliest_error_step: int | None = None
    early_submission_blocked: bool = None
    entry_id: int
    final_answer_correct: bool = None
    hints_used: int
    is_correct: bool
    kc_id: str
    mastery_unlocked: bool
    misconception_code: str = None
    reason: str
    remaining_hours: int | float = None
    remaining_seconds: int | float = None
    retest_id: str
    synergy_id: str


class SetMaterialTargetResponse(ResponsePayload):
    exam_date: str | None
    tier: (
        Literal["L0_overview"]
        | Literal["L1_pass60"]
        | Literal["L2_solid80"]
        | Literal["L3_high90"]
        | Literal["L4_mastery95"]
        | None
    )


class BootstrapModuleOverviewNode(ResponsePayload):
    module_id: str
    name: str
    order: int = 0
    total_kcs: int = 0
    covered_kcs: int = 0
    total_cards: int = 0
    due_count: int = 0
    overdue_count: int = 0
    avg_mastery_pct: int | None = None
    covered_avg_mastery_pct: int | None = None
    avg_retrievability_pct: int | None = None


class BootstrapSubjectOverviewNode(ResponsePayload):
    subject_id: str
    grade_band: Literal["junior_high", "high_school", "university", "custom"]
    track: Literal["stem", "course", "material", "category"]
    name: str
    activated: bool
    linked_path_id: str = ""
    content_workspace_id: str = ""
    total_kcs: int = 0
    covered_kcs: int = 0
    total_cards: int = 0
    due_count: int = 0
    overdue_count: int = 0
    unresolved_mistakes: int = 0
    leech_count: int = 0
    avg_mastery_pct: int | None = None
    covered_avg_mastery_pct: int | None = None
    avg_retrievability_pct: int | None = None
    modules: list[BootstrapModuleOverviewNode] = Field(default_factory=list)


class BootstrapSubjectsOverview(ResponsePayload):
    timezone: str
    total_cards: int
    total_due: int
    total_overdue: int
    uncategorized_count: int
    backfill_pending: bool = False
    unavailable_workspaces: list[str] = Field(default_factory=list)
    stem_groups: dict[str, list[BootstrapSubjectOverviewNode]] = Field(default_factory=dict)
    custom_subjects: list[BootstrapSubjectOverviewNode] = Field(default_factory=list)


class BootstrapPracticeSummary(ResponsePayload):
    total: int
    mistakes: int
    due: int
    overdue: int
    reviewed_today: int
    unseen_bank_total: int = 0
    new_cards_per_day: int = 15
    new_completed_today: int = 0
    extra_new_today: int = 0
    new_available: int = 0
    new_throttled_by_reviews: bool = False
    next_due_at: float | None = None
    day_end: float
    timezone: str
    avg_retrievability: float = 1.0
    projected_retrievability: float = 1.0
    reviewed_due_count: int = 0
    reviewed_due_retrievability: float | None = None
    exam_date: str | None = None
    exam_source: str = "none"
    days_to_exam: int | None = None
    daily_budget: int = 20
    desired_retention: float = 0.9
    pre_exam_coverage_pct: float = 100.0
    overview_only_no_debt: bool = False
    suppressed_due_count: int = 0
    active_goal_tier: str | None = None
    safe_dr_clamped: bool = False
    vacation_active: bool = False
    vacation_start_date: str | None = None
    vacation_until: str | None = None
    vacation_days: int | None = None
    vacation_daily_cap: int = 0
    vacation_note: str = ""
    vacation_suppressed_due_count: int = 0
    needs_post_vacation_ramp: bool = False
    fire_saved_reviews_7d: int = 0
    unavailable_workspaces: list[str] = Field(default_factory=list)


class PreReviewPitfallCardPayload(ResponsePayload):
    finding_id: str
    page_key: str
    atlas_kc_id: str = ""
    kc_title: str = ""
    severity: str = "warning"
    summary: str = ""
    preview: str = ""
    retrievability: float | None = None
    top_reason_dim: str = ""
    updated_at: float = 0.0


class ReviewWorkbenchBootstrapResponse(ResponsePayload):
    subjects_overview: BootstrapSubjectsOverview
    practice_summary: BootstrapPracticeSummary
    staged_cards: GetStagedCardsResponse | None = None
    today_queue: GetUnifiedTodayLearningQueueResponse | None = None
    reminder_prefs: GetReminderPrefsEndpointResponse | None = None
    pre_review_pitfall: PreReviewPitfallCardPayload | None = None
    degraded_widgets: list[str] = Field(default_factory=list)


# ── Batch W3: Mistake Triage, Mistakes Index & Teacher Taste Feedback ─────────


class MistakeTriageUpsertResponse(ResponsePayload):
    tag_id: str
    entry_id: int
    kc_id: str = ""
    material_id: str = ""
    chapter_key: str = ""
    reason_dim: Literal[
        "formula_theorem_gap",
        "reasoning_derail_step_k",
        "calculation_slip",
    ]
    derail_step_k: int | None = None
    note_short: str = ""
    anchor_id: str = ""
    wiki_synced_at: float
    compiled_pages: list[str] = Field(default_factory=list)
    mutates_verified_mastered: Literal[False] = False
    mutates_fsrs: Literal[False] = False


class MistakesIndexAnchorSummary(ResponsePayload):
    schema_version: Literal[1] = 1
    anchor_id: str = ""
    content_workspace_id: str = ""
    reading_collection_id: str = ""
    material_id: str = ""
    sha256: str = ""
    page_1based: int = 1
    bbox_norm: list[float] | None = None
    bboxes: list[list[float]] = Field(default_factory=list)
    quote_hash: str = ""
    fallback_quote: str = ""
    source_kind: str = "locator_only"


class MistakesIndexSubjectBucket(ResponsePayload):
    subject_id: str
    label: str = ""
    count: int = 0


class MistakesIndexChapterBucket(ResponsePayload):
    chapter_key: str
    count: int = 0


class MistakesIndexMaterialBucket(ResponsePayload):
    material_id: str
    material_title: str = ""
    count: int = 0
    chapters: list[MistakesIndexChapterBucket] = Field(default_factory=list)


class MistakesIndexItem(ResponsePayload):
    entry_id: int
    question: str
    correct_answer: str = ""
    user_answer: str = ""
    explanation: str = ""
    subject_id: str = ""
    kc_id: str = ""
    kc_label: str = ""
    material_id: str = ""
    material_title: str = ""
    chapter_key: str = ""
    page_1based: int | None = None
    anchor_id: str = ""
    anchor: MistakesIndexAnchorSummary | None = None
    wiki_page_key: str = ""
    reason_dim: str = ""
    derail_step_k: int | None = None
    note_short: str = ""
    confidence: float | None = None
    high_confidence_blindspot: bool = False
    updated_at: float = 0.0


class MistakesIndexResponse(ResponsePayload):
    total: int
    untagged_count: int
    dim_counts: dict[str, int] = Field(default_factory=dict)
    subjects: list[MistakesIndexSubjectBucket] = Field(default_factory=list)
    materials: list[MistakesIndexMaterialBucket] = Field(default_factory=list)
    items: list[MistakesIndexItem] = Field(default_factory=list)


class TasteFeedbackUpsertResponse(ResponsePayload):
    feedback_id: str
    problem_hash: str
    subject_id: str = ""
    kc_id: str = ""
    verdict: Literal["gem", "awkward"]
    reason_code: str = ""
    date_bucket: str
    updated_at: float


class TasteFeedbackExportRecord(ResponsePayload):
    problem_hash: str
    subject_id: str = ""
    kc_id: str = ""
    verdict: Literal["gem", "awkward"]
    reason_code: str = ""
    date_bucket: str


class TasteFeedbackExportResponse(ResponsePayload):
    jsonl: str
    records: list[TasteFeedbackExportRecord] = Field(default_factory=list)
    total_count: int
    gem_count: int
    awkward_count: int
    pii_stripped: Literal[True] = True
    schema_fields: list[str] = Field(default_factory=list)


# ── Batch E3: FSRS Memory Bento & 180-Day Consistency Heatmap ───────────────


class PracticeFsrsBentoForecastItem(ResponsePayload):
    date: str
    mature_count: int = 0
    consolidating_count: int = 0
    total_count: int = 0


class PracticeFsrsBentoMaturityBucket(ResponsePayload):
    tier: str
    count: int = 0
    share_pct: float = 0.0


class PracticeFsrsBentoRetentionWeekItem(ResponsePayload):
    week_start: str
    samples: int = 0
    hits: int = 0
    retention_pct: float | None = None


class PracticeFsrsBentoHourlyAccuracyItem(ResponsePayload):
    hour: int
    samples: int = 0
    hits: int = 0
    accuracy_pct: float | None = None


class PracticeFsrsBentoHeatmapDayItem(ResponsePayload):
    date: str
    review_count: int = 0
    correct_count: int = 0
    intensity_level: int = 0


class PracticeFsrsBentoWeeklyRhythmItem(ResponsePayload):
    date: str
    weekday_index: int
    review_count: int = 0
    estimated_minutes: float = 0.0


class PracticeFsrsBentoResponse(ResponsePayload):
    timezone: str
    updated_at: float
    target_retention_pct: float
    total_active_cards: int = 0
    forecast_30d: list[PracticeFsrsBentoForecastItem] = Field(default_factory=list)
    maturity_buckets: list[PracticeFsrsBentoMaturityBucket] = Field(default_factory=list)
    retention_12w: list[PracticeFsrsBentoRetentionWeekItem] = Field(default_factory=list)
    hourly_accuracy_24h: list[PracticeFsrsBentoHourlyAccuracyItem] = Field(default_factory=list)
    peak_hour: int | None = None
    heatmap_180d: list[PracticeFsrsBentoHeatmapDayItem] = Field(default_factory=list)
    weekly_rhythm_7d: list[PracticeFsrsBentoWeeklyRhythmItem] = Field(default_factory=list)
    active_days_180d: int = 0
    current_streak_days: int = 0
