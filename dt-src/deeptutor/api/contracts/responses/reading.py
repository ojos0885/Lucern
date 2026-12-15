"""Response fields serialized by the reading API."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, JsonValue

from . import ResponsePayload


class PageRepairContextResponse(ResponsePayload):
    tasks: str
    text: str


class RunPageVisionOcrResponse(ResponsePayload):
    applied: bool
    bbox_key: str
    cached: bool
    fts_reindexed: bool
    glossary_entry_count: int
    locator: int
    markdown: str = None
    message: str = None
    field_model_used: str = Field(default=None, alias="model_used")
    ok: bool
    revision: int
    vision_required: bool


class RunBatchVisionOcrResponsePagesItem(ResponsePayload):
    applied: bool
    revision: int


class RunBatchVisionOcrResponse(ResponsePayload):
    cache_hits: int
    fts_reindexed: bool = None
    glossary_entry_count: int = None
    ok: bool
    pages: list[RunBatchVisionOcrResponsePagesItem] = None
    revision: int = None
    succeeded: int
    total: int
    vision_required: bool


class GetMaterialFormulaAnomaliesResponsePagesItem(ResponsePayload):
    corrupted: bool
    score: int | float


class GetMaterialFormulaAnomaliesResponse(ResponsePayload):
    count: int
    material_id: str
    pages: list[GetMaterialFormulaAnomaliesResponsePagesItem]


class HealPageFormulasEndpointResponse(ResponsePayload):
    after_anomaly: GetMaterialFormulaAnomaliesResponsePagesItem = None
    applied: bool = None
    bbox_key: str = None
    before_anomaly: GetMaterialFormulaAnomaliesResponsePagesItem
    cached: bool = None
    fts_reindexed: bool = None
    glossary_entry_count: int = None
    healed: bool
    locator: int
    markdown: str = None
    field_model_used: str = Field(default=None, alias="model_used")
    ok: bool
    reason: str = None
    revision: int = None
    skipped: bool
    tier: str = None
    vision_required: bool = None


class RunLocalOcrBatchEndpointResponsePagesItem(ResponsePayload):
    applied: bool
    cached: bool
    field_model_used: str = Field(alias="model_used")
    ok: bool
    revision: int


class RunLocalOcrBatchEndpointResponse(ResponsePayload):
    cache_hits: int
    local_ocr_available: bool
    message: str = None
    ok: bool
    pages: list[RunLocalOcrBatchEndpointResponsePagesItem] = None
    revision: int = None
    succeeded: int
    total: int


class StartLocalOcrJobEndpointResponse(ResponsePayload):
    cache_hits: int
    job_id: str
    local_ocr_available: bool
    material_id: str
    message: str
    processed: int
    revision: int
    started_at: int | float
    status: str
    succeeded: int
    total: int
    updated_at: int | float


class GetLocalOcrJobEndpointResponse(ResponsePayload):
    local_ocr_available: bool
    local_formula_ocr_available: bool = False
    umi_ocr_available: bool = False
    material_id: str
    processed: int
    status: str
    succeeded: int
    total: int
    job_id: str | None = None
    cache_hits: int | None = None
    revision: int | None = None
    message: str | None = None
    started_at: int | float | None = None
    updated_at: int | float | None = None
    vision_model_available: bool = False
    vision_model_source: Literal["primary_llm", "dedicated_vlm", "catalog_vlm", "none"] = "none"
    vision_model_name: str = ""


class CancelLocalOcrJobEndpointResponse(ResponsePayload):
    cache_hits: int = None
    cancelled: bool
    job_id: str = None
    local_ocr_available: bool = None
    material_id: str
    message: str = None
    processed: int = None
    revision: int = None
    started_at: int | float = None
    status: str
    succeeded: int = None
    total: int = None
    updated_at: int | float = None


class ListLibraryMaterialsResponseCounts(ResponsePayload):
    all: int
    by_kind: dict[str, int | float]
    failed: int
    processing: int
    unassigned: int


class ListLibraryMaterialsResponseMaterialsItemCollectionsItem(ResponsePayload):
    title: str
    workspace_id: str


class ListLibraryMaterialsResponseMaterialsItem(ResponsePayload):
    collections: list[ListLibraryMaterialsResponseMaterialsItemCollectionsItem] = None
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
    classification_source: Literal["auto"] | Literal["user"] = None
    paper_meta: dict[str, JsonValue] = None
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


class ListLibraryMaterialsResponse(ResponsePayload):
    counts: ListLibraryMaterialsResponseCounts = None
    materials: list[ListLibraryMaterialsResponseMaterialsItem]


class DuplicateCheckResponseMatchesItemQuery(ResponsePayload):
    filename: str = None
    url: str = None


class DuplicateCheckResponseMatchesItem(ResponsePayload):
    collections: list[ListLibraryMaterialsResponseMaterialsItemCollectionsItem]
    kind: Literal["same_content"] | Literal["same_name"]
    material: ListLibraryMaterialsResponseMaterialsItem
    query: DuplicateCheckResponseMatchesItemQuery


class DuplicateCheckResponse(ResponsePayload):
    matches: list[DuplicateCheckResponseMatchesItem]


class LookupVideoStudyResponse(ResponsePayload):
    saved: bool


class OpenVideoStudyResponse(ResponsePayload):
    material_id: str
    resumed: bool
    session_id: str
    workspace_id: str


class ListWorkspacesResponseWorkspacesItemTabsItemMaterial(ResponsePayload):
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
    classification_source: Literal["auto"] | Literal["user"] = None
    paper_meta: dict[str, JsonValue] = None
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


class ListWorkspacesResponseWorkspacesItemTabsItem(ResponsePayload):
    added_at: int | float
    material: ListWorkspacesResponseWorkspacesItemTabsItemMaterial
    opened: bool
    pinned: bool
    tab_order: int | float


class ListWorkspacesResponseWorkspacesItem(ResponsePayload):
    active_material_id: str | None
    color: str = None
    content_workspace_id: str = None
    content_workspace_name: str = None
    created_at: int | float
    description: str
    last_studied_at: int | float = None
    tabs: list[ListWorkspacesResponseWorkspacesItemTabsItem]
    title: str
    updated_at: int | float
    workspace_id: str


class ListWorkspacesResponse(ResponsePayload):
    workspaces: list[ListWorkspacesResponseWorkspacesItem]


class GetWorkspaceResponseWorkspace(ResponsePayload):
    last_studied_at: list[int | float] = None


class GetWorkspaceResponse(ResponsePayload):
    workspace: GetWorkspaceResponseWorkspace


class GetWorkspaceAskHintResponse(ResponsePayload):
    generated_at: int | float
    hint: str = None
    material_id: str


UpdateWorkspaceResponse = GetWorkspaceResponse


class DeleteWorkspaceResponse(ResponsePayload):
    status: str
    workspace_id: str


class AddWorkspaceMaterialResponseWorkspaceTabsItem(ResponsePayload):
    added_at: int | float
    material: ListLibraryMaterialsResponseMaterialsItem
    opened: bool
    pinned: bool
    tab_order: int | float


class AddWorkspaceMaterialResponseWorkspace(ResponsePayload):
    active_material_id: str | None
    color: str = None
    content_workspace_id: str = None
    content_workspace_name: str = None
    created_at: int | float
    description: str
    last_studied_at: int | float = None
    tabs: list[AddWorkspaceMaterialResponseWorkspaceTabsItem]
    title: str
    updated_at: int | float
    workspace_id: str


class AddWorkspaceMaterialResponse(ResponsePayload):
    workspace: AddWorkspaceMaterialResponseWorkspace


ReorderWorkspaceMaterialsResponse = GetWorkspaceResponse


ActivateWorkspaceMaterialResponse = AddWorkspaceMaterialResponse


RemoveWorkspaceMaterialResponse = GetWorkspaceResponse


class ListReadingSessionsResponseSessionsItem(ResponsePayload):
    active_material_id: str | None
    created_at: int | float
    linked_session_ids: list[str] = None
    session_id: str
    title: str
    updated_at: int | float
    workspace_id: str


class ListReadingSessionsResponse(ResponsePayload):
    sessions: list[ListReadingSessionsResponseSessionsItem]


class DeleteReadingSessionResponse(ResponsePayload):
    session_id: str
    status: str


class LinkReadingSessionResponse(ResponsePayload):
    linked_session_ids: list[str]
    session_id: str


UnlinkReadingSessionResponse = LinkReadingSessionResponse


class OrganizeReadingNotesResponseNotes(ResponsePayload):
    annotation_count: int | float
    markdown: str
    material_ids: list[str]
    title: str
    workspace_id: str


class OrganizeReadingNotesResponse(ResponsePayload):
    notes: OrganizeReadingNotesResponseNotes


class CaptureReadingToNotebookResponseNotes(ResponsePayload):
    annotation_count: int
    markdown: str
    title: str
    workspace_id: str


class CaptureReadingToNotebookResponse(ResponsePayload):
    notes: CaptureReadingToNotebookResponseNotes
    success: bool


class MaterialSearchHit(ResponsePayload):
    locator: int
    match_index: int
    match_text: str
    snippet: str


class SearchSingleMaterialResponse(ResponsePayload):
    empty_text_pages_count: int
    hits: list[MaterialSearchHit]
    query: str
    total_hits: int
    truncated: bool
    unit_count: int


class EpubPairingCandidatesResponseItemReasons(ResponsePayload):
    author: bool
    different_language: bool
    identifier: bool
    title: int | float
    toc: int | float


class EpubPairingCandidatesResponseItem(ResponsePayload):
    author: str
    language: str
    reasons: EpubPairingCandidatesResponseItemReasons
    score: int | float


EpubPairingCandidatesResponse = list[EpubPairingCandidatesResponseItem]


class RemoveEpubPairingResponse(ResponsePayload):
    pairing_id: str
    status: str


class DeleteMaterialResponse(ResponsePayload):
    deleted: bool
    material_id: str
    removed_from: list[dict[str, str]]
    status: str


class LocalTranscriptionStatusResponse(ResponsePayload):
    dependencies_ready: bool
    engine: str
    field_model_ready: bool = Field(alias="model_ready")


CancelLocalTranscriptionResponse = LocalTranscriptionStatusResponse


class ImportTimedSubtitlesResponse(ResponsePayload):
    segments: int


class GetMaterialKeyframesResponseItemsItem(ResponsePayload):
    archived: bool = False
    caption: str
    card_linked: bool = False
    full_image_url: str | None = None
    id: str
    image_url: str | None
    kind: str
    locator: int
    ocr_text: str = ""
    pinned: bool = False
    revisited_timestamps: list[int | float] = []
    sharpness: int | float
    time_label: str
    timestamp: int | float


class GetMaterialKeyframesResponse(ResponsePayload):
    can_extract_local_video: bool
    items: list[GetMaterialKeyframesResponseItemsItem]
    material_id: str
    source_mode: str


class AutoCaptureMaterialKeyframeResponse(ResponsePayload):
    accepted: bool
    duplicate_of_id: str | None = None
    keyframe: GetMaterialKeyframesResponseItemsItem | None = None
    material_id: str
    reason: str
    total_items: int


ExtractMaterialKeyframesResponse = GetMaterialKeyframesResponse


CaptureMaterialKeyframeResponse = GetMaterialKeyframesResponse


PatchMaterialKeyframeResponse = GetMaterialKeyframesResponse


class GetTranscriptResponseSegmentsItem(ResponsePayload):
    locator: int | float
    source_href: str
    text: str
    title: str


class GetTranscriptResponse(ResponsePayload):
    material_id: str
    revision: int | float
    segments: list[GetTranscriptResponseSegmentsItem]
    truncated: bool
    unit_count: int | float


class GetMaterialSectionSpanResponseSpanOption1(ResponsePayload):
    chapter: str
    end: int
    label: str
    method: Literal["running_header"]
    sample: str
    section: str
    start: int


class GetMaterialSectionSpanResponse(ResponsePayload):
    locator: int
    span: GetMaterialSectionSpanResponseSpanOption1 | None


class ListMaterialMediaResponseItem(ResponsePayload):
    bytes: int | float
    locator: int | float
    mime: str
    name: str


ListMaterialMediaResponse = list[ListMaterialMediaResponseItem]


class GetMaterialSymbolGlossaryResponseEntriesItem(ResponsePayload):
    context_quote: str
    definition: str
    first_locator: int | float
    id: str
    kind: Literal["symbol"] | Literal["term"]
    occurrences: list[int | float]
    plain_symbol: str
    symbol: str
    unit_kind: str


class GetMaterialSymbolGlossaryResponse(ResponsePayload):
    entries: list[GetMaterialSymbolGlossaryResponseEntriesItem]
    material_id: str
    revision: int | float
    symbol_count: int | float
    term_count: int | float
    unit_count: int | float
    unit_kind: str
    updated_at: int | float | None = None


RebuildMaterialSymbolGlossaryResponse = GetMaterialSymbolGlossaryResponse


class TrackMaterialSymbolLookupResponseStagedCardOcclusionOption1Option2BoxesItem(ResponsePayload):
    id: str
    label: str
    x0: int | float
    x1: int | float
    y0: int | float
    y1: int | float


class TrackMaterialSymbolLookupResponseStagedCardOcclusionOption1Option2(ResponsePayload):
    active_box_id: str
    bbox: list[int] | None
    boxes: list[TrackMaterialSymbolLookupResponseStagedCardOcclusionOption1Option2BoxesItem]
    image_data_url: str
    locator: int
    material_id: str
    mode: str


class TrackMaterialSymbolLookupResponseStagedCard(ResponsePayload):
    correct_answer: str = None
    created_at: int | float = None
    deduplicated: bool
    draft_id: str
    occlusion: TrackMaterialSymbolLookupResponseStagedCardOcclusionOption1Option2 | None = None
    quality_issues: list[str]
    quality_score: int
    question: str = None
    question_type: str = None
    source_kind: str
    status: str


class TrackMaterialSymbolLookupResponse(ResponsePayload):
    lookup_count: int
    material_id: str
    staged_card: TrackMaterialSymbolLookupResponseStagedCard = None
    staged_card_id: str | None = None
    suggest_fsrs_card: bool
    symbol: str


class DeleteAnnotationResponse(ResponsePayload):
    annotation_id: str
    status: str


class ExportResponse(ResponsePayload):
    filename: str


class BrowserConnectionResponseActiveRouteOption2Option2Option2(ResponsePayload):
    mode: str
    proxy_url: str | None


class BrowserConnectionResponseActiveRouteOption2Option3Option2(ResponsePayload):
    mode: str


class BrowserConnectionResponse(ResponsePayload):
    active_port: int = None
    active_route: (
        str
        | BrowserConnectionResponseActiveRouteOption2Option2Option2
        | BrowserConnectionResponseActiveRouteOption2Option3Option2
    ) = None
    fallback_active: bool = None
    mode: str = None
    strategy: str


class GetMaterialConceptMapResponseEdgesItem(ResponsePayload):
    relation: str
    source: str
    target: str


class GetMaterialConceptMapResponseExamRiskSummaryOption1(ResponsePayload):
    at_risk_entry_count: int
    at_risk_entry_ids: list[int]
    high_risk_nodes: int | float
    safe_nodes: int | float
    threshold: int | float
    warning_nodes: int | float


class GetMaterialConceptMapResponseHeatmapSummary(ResponsePayload):
    critical_nodes: int | float
    mastered_nodes: int | float
    occlusion_alert_nodes: int | float
    unreviewed_nodes: int | float
    warning_nodes: int | float


class GetMaterialConceptMapResponseNodesItem(ResponsePayload):
    annotation_count: int
    at_risk_entry_ids: list[int] = None
    avg_retrievability: int | float | None = None
    due_count: int = None
    exam_retrievability: int | float | None = None
    heat_tier: (
        Literal["mastered"] | Literal["critical"] | Literal["warning"] | Literal["unreviewed"]
    ) = None
    id: str
    kc_tags: list[str]
    label: str
    level: int | float
    locator: int
    misconception_tags: list[str] = None
    mistake_count: int
    occlusion_lapses: int = None
    parent_id: str
    summary: str


class GetMaterialConceptMapResponse(ResponsePayload):
    edges: list[GetMaterialConceptMapResponseEdgesItem]
    exam_date: str | None = None
    exam_days_left: int | float | None = None
    exam_risk_summary: GetMaterialConceptMapResponseExamRiskSummaryOption1 | None = None
    generated_at: int | float
    has_ai_cache: bool
    heatmap_summary: GetMaterialConceptMapResponseHeatmapSummary = None
    material_id: str
    mode: Literal["outline"] | Literal["ai"]
    nodes: list[GetMaterialConceptMapResponseNodesItem]
    title: str
    unit: (
        Literal["page"]
        | Literal["chapter"]
        | Literal["slide"]
        | Literal["section"]
        | Literal["segment"]
    )
    unit_count: int


class ExportMaterialConceptMapResponse(ResponsePayload):
    content: str
    filename: str
    format: str
    material_id: str


GenerateMaterialAiConceptMapResponse = GetMaterialConceptMapResponse


class RunExtensionActionResponseUsageReceiptCallDetailsItem(ResponsePayload):
    call_id: str = None
    estimated: bool = None
    fallback_reason: str | None = None
    model: str | None = None
    field_model_id: str | None = Field(default=None, alias="model_id")
    profile_id: str | None = None
    provider: str | None = None
    reported_model: str | None = None
    requested_model: str | None = None
    selection_origin: str | None = None
    status: str = None
    total_tokens: int | float = None


class RunExtensionActionResponseUsageReceiptSourceReferenceOption1(ResponsePayload):
    locator: int | float = None
    material_id: str = None
    revision: int | float = None


class RunExtensionActionResponseUsageReceipt(ResponsePayload):
    call_details: list[RunExtensionActionResponseUsageReceiptCallDetailsItem]
    complete: bool = None
    operation_id: str
    pending_calls: int | float = None
    prompt_version: str | None = None
    reported_model: str | None = None
    requested_model: str | None = None
    schema_version: Literal[1]
    session_id: str | None = None
    source_reference: RunExtensionActionResponseUsageReceiptSourceReferenceOption1 | None = None
    status: str
    task_kind: str
    total_calls: int | float = None


class RunExtensionActionResponse(ResponsePayload):
    message: str
    title: str
    type: Literal["card"] | Literal["quiz"] | Literal["feedback"] | Literal["browser_speech"]
    usage_receipt: RunExtensionActionResponseUsageReceipt = None


class SubmitQuizAnswersResponseAnswersItem(ResponsePayload):
    entry_id: int | None = None
    is_correct: bool
    question_id: str
    result: Literal["correct"] | Literal["incorrect"] | Literal["partial"] | Literal["ungraded"]


class SubmitQuizAnswersResponseGenerationUsageReceiptsItem(ResponsePayload):
    call_details: list[RunExtensionActionResponseUsageReceiptCallDetailsItem] = None
    complete: bool = None
    operation_id: str
    pending_calls: int | float = None
    prompt_version: str | None = None
    reported_model: str | None = None
    requested_model: str | None = None
    schema_version: Literal[1]
    session_id: str | None = None
    source_reference: RunExtensionActionResponseUsageReceiptSourceReferenceOption1 | None = None
    status: str
    task_kind: str
    total_calls: int | float = None


class SubmitQuizAnswersResponseQuizSummary(ResponsePayload):
    attempted: int
    correct: int | float
    locator: int
    needs_review: bool


class SubmitQuizAnswersResponseReward(ResponsePayload):
    awarded: bool
    locator: int | float
    stars: int | float
    updated_at: int | float


class SubmitQuizAnswersResponse(ResponsePayload):
    answers: list[SubmitQuizAnswersResponseAnswersItem]
    generation_usage_receipts: list[SubmitQuizAnswersResponseGenerationUsageReceiptsItem] = None
    grading_method: str = None
    quiz_summary: SubmitQuizAnswersResponseQuizSummary = None
    reward: SubmitQuizAnswersResponseReward = None


class ListQuizRewardsResponse(ResponsePayload):
    gamification_disabled: bool
    total_stars: int


class BrowseInvidiousResponseOption1VideosItemVideoThumbnailsItem(ResponsePayload):
    url: str


class BrowseInvidiousResponseOption1VideosItem(ResponsePayload):
    author: str
    lengthSeconds: int | float
    title: str
    videoId: str
    videoThumbnails: list[BrowseInvidiousResponseOption1VideosItemVideoThumbnailsItem] = None


class BrowseInvidiousResponseOption1(ResponsePayload):
    videos: list[BrowseInvidiousResponseOption1VideosItem] = None


class BrowseInvidiousResponseOption3ItemVideosItem(ResponsePayload):
    author: str
    lengthSeconds: int | float
    title: str
    videoId: str


class BrowseInvidiousResponseOption3Item(ResponsePayload):
    playlistId: str
    title: str
    videoCount: int | float
    videos: list[BrowseInvidiousResponseOption3ItemVideosItem] = None


BrowseInvidiousResponse = (
    BrowseInvidiousResponseOption1
    | list[BrowseInvidiousResponseOption1VideosItem]
    | list[BrowseInvidiousResponseOption3Item]
)


class GetInvidiousAccountStatusResponse(ResponsePayload):
    authorize_url: str = None
    connected: bool
    needs_reauthorization: bool = None
    scopes: list[str] = None


class DisconnectInvidiousAccountResponse(ResponsePayload):
    authorize_url: str = None
    connected: bool
    needs_reauthorization: bool = None


class ResolveVideoResponsePlayback(ResponsePayload):
    kind: str
    provider: str
    start_seconds: int | float
    video_id: str


class ResolveVideoResponse(ResponsePayload):
    playback: ResolveVideoResponsePlayback = None


GetVideoMaterialResponse = ResolveVideoResponse


RefreshVideoTranscriptResponse = ResolveVideoResponse


class ListVideoNotesResponseItem(ResponsePayload):
    body: str
    created_at: int | float
    locator: int
    material_id: str
    note_id: str
    notebook_id: str
    quote: str
    time_seconds: int | float
    updated_at: int | float


ListVideoNotesResponse = list[ListVideoNotesResponseItem]


CreateVideoNoteResponse = ListVideoNotesResponseItem


UpdateVideoNoteResponse = ListVideoNotesResponseItem


class UpdateVideoMarkResponse(ResponsePayload):
    author: str
    created_at: str
    kind: str
    note: str
    quote: str
    reviewed_at: str = None
    source: str
    start_seconds: int | float
    updated_at: str


class VideoMarkSuggestion(ResponsePayload):
    author: Literal["assistant"]
    kind: Literal["key_point", "question", "review"]
    start_seconds: float
    end_seconds: float
    start_locator: int
    end_locator: int
    note: str
    quote: str
    source: str
    metadata: dict[str, JsonValue]


class SuggestVideoMarksResponse(ResponsePayload):
    suggestions: list[VideoMarkSuggestion]


class SocraticDrillItemPublicResponse(ResponsePayload):
    item_id: str
    index: int
    question: str
    locator: int
    followup_count: int
    max_followups: int
    active_followup_prompt: str = ""
    resolved: bool = False
    final_verdict: Literal["solid", "partial", "misconception", "slip", "unclear"] | None = None
    blindspot_summary: str = ""
    evidence_quote: str = ""
    routed_destination: Literal["none", "fsrs_staged", "paper_note", "fsrs_opt_in"] = "none"
    routed_ref_id: str = ""


class SocraticDrillPublicViewResponse(ResponsePayload):
    drill_id: str
    material_id: str
    material_revision: int
    track: Literal["textbook", "paper"]
    page_from: int
    page_to: int
    status: Literal["active", "completed", "abandoned"]
    current_index: int
    total_items: int
    items: list[SocraticDrillItemPublicResponse]


class DrillAnswerEndpointResponse(ResponsePayload):
    item_id: str
    verdict: Literal["solid", "partial", "misconception", "slip", "unclear"]
    what_is_solid: str
    misalignment: str
    missing_link: str
    needs_followup: bool
    followup_prompt: str = ""
    unlocked_next: bool
    routed_destination: Literal["none", "fsrs_staged", "paper_note", "fsrs_opt_in"] = "none"
    routed_ref_id: str = ""
    session: SocraticDrillPublicViewResponse


class DrillOptInMemoryEndpointResponse(ResponsePayload):
    committed_count: int
    entry_ids: list[int]
    immediate_practice_ready: bool = False
    same_day_variant: dict[str, JsonValue] | None = None


class OcrCapabilitiesResponse(ResponsePayload):
    local_formula_ocr_available: bool
    umi_ocr_available: bool
    umi_ocr_url: str
    vlm_available: bool
    active_pack_id: str | None = None
    recommended_engine: str
    probe_reason: str = ""


class OcrExtractResponse(ResponsePayload):
    ok: bool
    markdown: str = ""
    latex: str = ""
    engine: str = ""
    elapsed_ms: int | float = 0
    ingest_id: str | None = None
    mutates_verified_mastered: bool = False
    mutates_fsrs: bool = False
    reason: str = ""


class AudioChunkUploadResponse(ResponsePayload):
    material_id: str
    job_id: str
    chunk_index: int
    received_chunks: int
    total_chunks: int
    finalize: bool
    status: str


class KnowledgeSheetSummaryItem(ResponsePayload):
    deck_id: str
    workspace_id: str
    primary_material_id: str
    source_material_ids: list[str]
    title: str
    subtitle: str = ""
    subject_id: str
    language: str = "zh"
    active_ai_rev: int
    material_revision: int
    status: Literal["ready", "partial"] = "ready"
    page_count: int
    created_at: float
    updated_at: float


class ListKnowledgeSheetsResponse(ResponsePayload):
    items: list[KnowledgeSheetSummaryItem]


class KnowledgeSheetHeatmapSummary(ResponsePayload):
    critical_nodes: int
    warning_nodes: int
    mastered_nodes: int
    unreviewed_nodes: int
    occlusion_alert_nodes: int


class SnapshotMetaItem(ResponsePayload):
    snapshot_id: str
    seq: int
    baseRev: int | None = None
    created_at: float
    label: str
    override_count: int


class GetKnowledgeSheetResponse(ResponsePayload):
    deck: dict[str, JsonValue]
    status: Literal["ready", "partial"] = "ready"
    workspace_id: str
    exam_date: str | None = None
    exam_days_left: int | None = None
    heatmap_summary: KnowledgeSheetHeatmapSummary
    snapshots: list[SnapshotMetaItem] = []


class DeleteKnowledgeSheetResponse(ResponsePayload):
    ok: bool
    deck_id: str


class PatchKnowledgeSheetOverridesResponse(ResponsePayload):
    deck: dict[str, JsonValue]
    user_overrides: dict[str, JsonValue]
    snapshots: list[SnapshotMetaItem]
    heatmap_summary: KnowledgeSheetHeatmapSummary
    updated_at: float


class RollbackKnowledgeSheetSnapshotResponse(ResponsePayload):
    deck: dict[str, JsonValue]
    user_overrides: dict[str, JsonValue]
    snapshots: list[SnapshotMetaItem]
    restored_snapshot_id: str
    heatmap_summary: KnowledgeSheetHeatmapSummary


class SheetPatchOpItem(ResponsePayload):
    op: str
    page_id: str
    node_id: str | None = None
    node: dict[str, JsonValue] | None = None
    edge: dict[str, JsonValue] | None = None
    edge_id: str | None = None
    slot_patch: dict[str, JsonValue] | None = None
    previous: dict[str, JsonValue] | None = None


class SheetBudgetWarning(ResponsePayload):
    overflow_ratio: float
    suggestion: Literal["none", "split_subpage"]


class ExpandBranchVerification(ResponsePayload):
    katex_errors: int
    unverified_anchors: int
    sympy_checked: int


class ExpandKnowledgeSheetBranchResponse(ResponsePayload):
    patch_id: str
    deck_id: str
    base_ai_rev: int
    new_ai_rev: int
    target_node_id: str
    ops: list[SheetPatchOpItem]
    inverse_ops: list[SheetPatchOpItem]
    protected_override_ids: list[str]
    budget_warning: SheetBudgetWarning
    verification: ExpandBranchVerification
    deck: dict[str, JsonValue]
    heatmap_summary: KnowledgeSheetHeatmapSummary


class StagedSheetCardResultItem(ResponsePayload):
    draft_id: str
    deduplicated: bool
    status: str
    source_kind: str
    quality_score: int
    quality_issues: list[str]
    question: str = ""
    correct_answer: str = ""


class StageKnowledgeSheetCardsResponse(ResponsePayload):
    created_count: int
    deduplicated_count: int
    total_cards: int
    cards: list[StagedSheetCardResultItem]
    over_daily_soft_cap: bool
    advisory: str = ""


class SaveKnowledgeSheetOutcomeResponse(ResponsePayload):
    outcome_id: str
    revision: int
    title: str
    links_indexed: int
    metadata: dict[str, JsonValue]
