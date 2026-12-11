"""Response fields serialized by the learning API."""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from . import ResponsePayload


class GetRecentActivitiesResponseItem(ResponsePayload):
    capability: str
    message_count: int
    session_ref: str
    status: str
    summary: str
    timestamp: int | float
    title: str


GetRecentActivitiesResponse = list[GetRecentActivitiesResponseItem]


class GetStarterSuggestionsResponseSuggestionsItem(ResponsePayload):
    label: str = None


class GetStarterSuggestionsResponse(ResponsePayload):
    fingerprint: str = None
    generated_at: int | float = None
    language: str = None
    refresh_failed: bool = None
    stale: bool
    status: str = None
    suggestions: list[GetStarterSuggestionsResponseSuggestionsItem] = None


class RefreshStarterSuggestionsResponseSuggestionsItem(ResponsePayload):
    prompt: str = None


class RefreshStarterSuggestionsResponse(ResponsePayload):
    fingerprint: str
    generated_at: int | float
    language: str
    stale: bool
    status: str
    suggestions: list[RefreshStarterSuggestionsResponseSuggestionsItem] = None


class GetSourceLibraryResponseItemsItem(ResponsePayload):
    assigned: bool
    available: bool = None
    content_workspace_id: str
    content_workspace_name: str
    embedding_signature: str = None
    id: str
    name: str
    needs_admin_reindex: bool = None
    provenance_label: str
    read_only: bool
    source: str
    workspace_id: str = None


class GetSourceLibraryResponse(ResponsePayload):
    can_create: bool = None
    has_more: bool = None
    items: list[GetSourceLibraryResponseItemsItem] = None
    limit: int = None
    offset: int = None
    total: int = None
    unavailable_workspaces: list[str] = None


class GetLearningLibraryResponseItemsItemCollectionsItem(ResponsePayload):
    title: str
    workspace_id: str


class GetLearningLibraryResponseItemsItemLearnerProfileOption1(ResponsePayload):
    notes: str
    preferences: str
    prior_knowledge: str
    target_level: str
    teaching_strategy: Literal["probe_first"] | Literal["teach_first"] = None
    time_budget: str
    updated_at: int | float


class GetLearningLibraryResponseItemsItemMapCounts(ResponsePayload):
    learning: int | float
    mastered: int | float
    new: int | float
    total: int | float


class GetLearningLibraryResponseItemsItemMapModulesItemKnowledgePointsItem(ResponsePayload):
    id: str
    mastery: int | float
    name: str
    override_note: str
    type: str


class GetLearningLibraryResponseItemsItemMapModulesItem(ResponsePayload):
    boss_best_score_pct: int | float | None = None
    boss_checkpoint_passed: bool = None
    gain_delta_pct: int | float | None = None
    id: str
    knowledge_points: list[GetLearningLibraryResponseItemsItemMapModulesItemKnowledgePointsItem]
    mastered: int | float
    name: str
    objective: str
    order: int | float
    pretest_score_pct: int | float | None = None
    total: int | float


class GetLearningLibraryResponseItemsItemMap(ResponsePayload):
    complete: bool
    counts: GetLearningLibraryResponseItemsItemMapCounts
    due_reviews: int | float
    modules: list[GetLearningLibraryResponseItemsItemMapModulesItem]
    name: str


class GetLearningLibraryResponseItemsItemMetadata(ResponsePayload):
    created_at: int | float
    description: str
    emoji: str
    goal: str
    map_seed: int | float
    path_id: str
    status: Literal["active"] | Literal["archived"]
    updated_at: int | float


class GetLearningLibraryResponseItemsItemNext(ResponsePayload):
    action: str
    forgetting_risk: int | float
    gate: str
    knowledge_point_id: str
    knowledge_point_name: str
    knowledge_point_type: str
    mastery: int | float
    pending_prompt: str
    reason: str
    session_id: str
    status: str
    threshold: int | float


class GetLearningLibraryResponseItemsItemReviewSettingsStrategyOption1(ResponsePayload):
    builtin: bool
    desired_retention: float | None
    intervals: dict[str, list[int]]
    name: str
    template_id: str


class GetLearningLibraryResponseItemsItemReviewSettings(ResponsePayload):
    desired_retention: int | float
    scope: Literal["path"]
    strategy: GetLearningLibraryResponseItemsItemReviewSettingsStrategyOption1 | None = None


class GetLearningLibraryResponseItemsItemReviewsItem(ResponsePayload):
    desired_retention: int | float
    due: bool
    due_at: int | float
    evidence_id: str = None
    evidence_source: str = None
    forgetting_risk: int | float
    id: str
    knowledge_point_id: str
    knowledge_point_name: str
    knowledge_type: str
    lapse_count: int | float
    priority: int | float
    reason: str
    recent_failure: bool
    retrievability: int | float
    stability: int | float


class GetLearningLibraryResponseItemsItemSourcesItem(ResponsePayload):
    available: bool
    created_at: int | float
    excerpt: str
    id: str
    kind: (
        Literal["knowledge_base"]
        | Literal["book"]
        | Literal["notebook"]
        | Literal["partner_group"]
        | Literal["goal"]
        | Literal["file"]
        | Literal["chat"]
        | Literal["question_bank"]
        | Literal["cowriter"]
    )
    label: str
    position: int | float
    source_id: str


class GetLearningLibraryResponseItemsItemTabsItemMaterial(ResponsePayload):
    content_id: str
    content_workspace_id: str = None
    content_workspace_name: str = None
    cover_url: str
    created_at: int | float
    duration_seconds: int | float
    error_code: str
    error_detail: str
    filename: str
    integrity_status: str = None
    is_retracted: bool = None
    knowledge_base: str | None = None
    last_opened_at: int | float
    material_id: str
    material_kind: Literal["general"] | Literal["paper"] = None
    mime: str
    progress: int | float
    quiz_stars: int | float = None
    render_mode: (
        Literal["text"] | Literal["pdf"] | Literal["epub"] | Literal["video"] | Literal["audio"]
    )
    retraction_notice: str = None
    size_bytes: int | float = None
    source_kind: (
        Literal["file"]
        | Literal["video"]
        | Literal["audio"]
        | Literal["web"]
        | Literal["youtube"]
        | Literal["bilibili"]
    )
    source_url: str
    status: Literal["failed"] | Literal["queued"] | Literal["processing"] | Literal["ready"]
    title: str
    unit_count: int | float = None
    updated_at: int | float


class GetLearningLibraryResponseItemsItemTabsItem(ResponsePayload):
    added_at: int | float
    material: GetLearningLibraryResponseItemsItemTabsItemMaterial
    opened: bool
    pinned: bool
    tab_order: int | float


class GetLearningLibraryResponseItemsItem(ResponsePayload):
    active_material_id: str | None = None
    collections: list[GetLearningLibraryResponseItemsItemCollectionsItem] = None
    color: str = None
    content_id: str = None
    content_workspace_id: str = None
    content_workspace_name: str = None
    cover_url: str = None
    created_at: int | float = None
    description: str = None
    duration_seconds: int | float = None
    error_code: str = None
    error_detail: str = None
    filename: str = None
    integrity_status: str = None
    is_retracted: bool = None
    knowledge_base: str | None = None
    last_opened_at: int | float = None
    last_studied_at: int | float = None
    learner_profile: GetLearningLibraryResponseItemsItemLearnerProfileOption1 | None = None
    map: GetLearningLibraryResponseItemsItemMap = None
    material_id: str = None
    material_kind: Literal["general"] | Literal["paper"] = None
    metadata: GetLearningLibraryResponseItemsItemMetadata = None
    mime: str = None
    name: str = None
    next: GetLearningLibraryResponseItemsItemNext = None
    path_id: str = None
    path_revision: int | float = None
    progress: int | float = None
    quiz_stars: int | float = None
    render_mode: (
        Literal["text"] | Literal["pdf"] | Literal["epub"] | Literal["video"] | Literal["audio"]
    ) = None
    retraction_notice: str = None
    review_settings: GetLearningLibraryResponseItemsItemReviewSettings = None
    reviews: list[GetLearningLibraryResponseItemsItemReviewsItem] = None
    session_count: int | float = None
    size_bytes: int | float = None
    source_kind: (
        Literal["file"]
        | Literal["video"]
        | Literal["audio"]
        | Literal["web"]
        | Literal["youtube"]
        | Literal["bilibili"]
    ) = None
    source_url: str = None
    sources: list[GetLearningLibraryResponseItemsItemSourcesItem] = None
    status: Literal["failed"] | Literal["queued"] | Literal["processing"] | Literal["ready"] = None
    tabs: list[GetLearningLibraryResponseItemsItemTabsItem] = None
    title: str = None
    unit_count: int | float = None
    updated_at: int | float = None
    workspace_id: str = None


class GetLearningLibraryResponse(ResponsePayload):
    can_create: bool
    has_more: bool = None
    items: list[GetLearningLibraryResponseItemsItem]
    limit: int = None
    offset: int = None
    total: int = None
    unavailable_workspaces: list[str]


class GetActivityEntryResponseContent(ResponsePayload):
    status: str
    summary: str


class GetActivityEntryResponse(ResponsePayload):
    capability: str
    content: GetActivityEntryResponseContent
    id: str = None


class OverviewResponseLastSession(ResponsePayload):
    next_focus: str
    summary: str
    updated_at: str


class OverviewResponseMission(ResponsePayload):
    level: str
    topic: str
    updated_at: str
    why: str


class OverviewResponseRecordsItem(ResponsePayload):
    created_at: str
    id: str
    insight: str
    title: str


class OverviewResponse(ResponsePayload):
    injected_context: str
    last_session: OverviewResponseLastSession
    mission: OverviewResponseMission
    records: list[OverviewResponseRecordsItem]
    updated_at: str
    version: int | float


class UpdateMissionResponse(ResponsePayload):
    injected_context: str = None


DeleteMissionResponse = UpdateMissionResponse


UpdateLastSessionResponse = UpdateMissionResponse


DeleteLastSessionResponse = UpdateMissionResponse


class CreateRecordResponse(ResponsePayload):
    overview: UpdateMissionResponse


PatchRecordResponse = CreateRecordResponse


class RemoveRecordResponse(ResponsePayload):
    deleted: str
    overview: UpdateMissionResponse


# ── Phase 1 Strictly Typed DTOs (Zero `dict[str, Any]`) ─────────────────────


class StrictLearningPayload(ResponsePayload):
    """Strictly typed Phase 1 DTO base disallowing untyped extra fields."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class TextbookKcLinkRequest(StrictLearningPayload):
    material_id: str = Field(min_length=1, max_length=128)
    subject_id: str = Field(min_length=1, max_length=64)
    unit_id: str = Field(default="", max_length=64)
    atlas_kc_id: str = Field(min_length=1, max_length=128)
    kc_name_zh: str = Field(default="", max_length=200)
    locator_from: int = Field(default=1, ge=1)
    locator_to: int = Field(default=1, ge=1)
    label: str = Field(default="", max_length=160)
    path_id: str = Field(default="", max_length=128)


class TextbookKcLinkResponse(StrictLearningPayload):
    link_id: str
    material_id: str
    subject_id: str
    unit_id: str = ""
    atlas_kc_id: str
    kc_name_zh: str = ""
    locator_from: int = Field(default=1, ge=1)
    locator_to: int = Field(default=1, ge=1)
    label: str = ""
    path_id: str = ""
    created_at: float
    fsrs_polluted: bool = False

    @model_validator(mode="after")
    def _enforce_zero_fsrs_pollution(self) -> TextbookKcLinkResponse:
        self.fsrs_polluted = False
        return self


class TextbookKcLinkListResponse(StrictLearningPayload):
    links: list[TextbookKcLinkResponse] = Field(default_factory=list)


class DeleteTextbookKcLinkResponse(StrictLearningPayload):
    deleted: bool
