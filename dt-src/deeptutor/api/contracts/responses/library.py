"""Response fields serialized by the library API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from . import ResponsePayload


class ListLibraryFilesResponseItem(ResponsePayload):
    created_at: int | float = None
    filename: str = None
    id: str = None
    is_deleted: bool = None
    library_path: str = None
    mime_type: str = None
    sha256: str = None
    size_bytes: int = None
    updated_at: int | float = None


ListLibraryFilesResponse = list[ListLibraryFilesResponseItem]


AddLibraryFileResponse = ListLibraryFilesResponseItem


SearchLibraryFilesResponse = list[ListLibraryFilesResponseItem]


class GetLibraryFileResponse(ResponsePayload):
    created_at: int | float = None
    deleted_at: int | float | None = None
    filename: str = None
    id: str = None
    is_deleted: bool = None
    library_path: str = None
    mime_type: str = None
    sha256: str = None
    size_bytes: int = None
    updated_at: int | float = None


class DeleteLibraryFileResponse(ResponsePayload):
    deleted: bool
    id: str


class RestoreLibraryFileResponse(ResponsePayload):
    id: str
    restored: bool


class DetectAutoMaskBoxesEndpointResponseBoxesItem(ResponsePayload):
    id: str
    label: str
    x0: int | float
    x1: int | float
    y0: int | float
    y1: int | float


class DetectAutoMaskBoxesEndpointResponse(ResponsePayload):
    box_count: int
    boxes: list[DetectAutoMaskBoxesEndpointResponseBoxesItem]
    is_raster_fallback: bool
    message: str = None
    tier: Literal["vector_pdf"] | Literal["raster_fallback"] | Literal["vlm_assist"]
    zero_token: bool


class GetPaperSkeletonEndpointResponseCachedFiveCOption1(ResponsePayload):
    cached: bool = None
    category: str
    clarity: str
    context: str
    contributions: str
    correctness: str
    language: str
    worth_reading_note: str


class GetPaperSkeletonEndpointResponseClosedLoopOption1(ResponsePayload):
    cards_generated: int | float = None
    cognition_synced: bool = None
    core_claim: str = None
    open_critique: str = None
    pass_stage: int | float = None
    saved_note_id: str = None
    saved_notebook_id: str = None
    stage: str = None
    verdict: str = None


class GetPaperSkeletonEndpointResponseFiguresAndTablesItem(ResponsePayload):
    caption: str
    kind: Literal["figure"] | Literal["table"]
    locator: int | float


class GetPaperSkeletonEndpointResponseOpenreviewOption1RebuttalsItem(ResponsePayload):
    body: str
    title: str


class GetPaperSkeletonEndpointResponseOpenreviewOption1ReviewsItem(ResponsePayload):
    questions: str
    rating: str
    strengths: str
    summary: str
    weaknesses: str


class GetPaperSkeletonEndpointResponseOpenreviewOption1(ResponsePayload):
    avg_rating: int | float | None
    forum_id: str
    forum_url: str
    rebuttals: list[GetPaperSkeletonEndpointResponseOpenreviewOption1RebuttalsItem]
    reviews: list[GetPaperSkeletonEndpointResponseOpenreviewOption1ReviewsItem]
    reviews_count: int
    venue: str


class GetPaperSkeletonEndpointResponseOutlineItem(ResponsePayload):
    level: int | float
    locator: int | float
    title: str


class GetPaperSkeletonEndpointResponseReferencesPreviewItemLocalLibraryMatchOption1(
    ResponsePayload
):
    integrity_status: str
    is_retracted: bool = None
    material_id: str
    pass_stage: int
    retraction_notice: str
    title: str
    verdict: str


class GetPaperSkeletonEndpointResponseReferencesPreviewItem(ResponsePayload):
    is_retracted: bool = None
    label: str
    local_library_match: (
        GetPaperSkeletonEndpointResponseReferencesPreviewItemLocalLibraryMatchOption1 | None
    ) = None
    locator: int | float
    raw: str
    ref_num: int
    year: int | None


class GetPaperSkeletonEndpointResponse(ResponsePayload):
    abstract: str
    arxiv_id: str
    authors: list[str]
    cached_five_c: GetPaperSkeletonEndpointResponseCachedFiveCOption1 | None
    cited_by_count: int | float | None
    citekey: str
    closed_loop: GetPaperSkeletonEndpointResponseClosedLoopOption1 | None = None
    doi: str
    figures_and_tables: list[GetPaperSkeletonEndpointResponseFiguresAndTablesItem]
    github_url: str
    has_arxiv_html: bool
    integrity_status: str
    is_retracted: bool
    material_id: str
    material_kind: Literal["paper"] | Literal["general"]
    openreview: GetPaperSkeletonEndpointResponseOpenreviewOption1 | None
    outline: list[GetPaperSkeletonEndpointResponseOutlineItem]
    pass_stage: int
    references_count: int
    references_preview: list[GetPaperSkeletonEndpointResponseReferencesPreviewItem]
    retraction_check_incomplete: bool
    retraction_notice: str
    title: str
    unit_count: int | float
    venue: str
    verdict: str
    year: int | float | None
    zero_token: bool


GeneratePaperFiveCEndpointResponse = GetPaperSkeletonEndpointResponseCachedFiveCOption1


class ResolveInlineCitationEndpointResponseEnrichment(ResponsePayload):
    citation_intents: list[str]
    cited_by_count: int | float | None
    doi: str
    integrity_status: str = None
    intent_status: str
    is_retracted: bool
    oa_pdf_url: str
    retraction_check_incomplete: bool = None
    retraction_notice: str = None
    title: str
    tldr: str
    year: int | float | None


class ResolveInlineCitationEndpointResponseLocalLibraryMatchOption1(ResponsePayload):
    integrity_status: str = None
    is_retracted: bool = None
    material_id: str
    pass_stage: int
    retraction_notice: str = None
    title: str
    verdict: str


class ResolveInlineCitationEndpointResponseSymbolMatchOption1(ResponsePayload):
    definition: str = None
    locator: int | float = None
    quote: str = None
    symbol: str = None


class ResolveInlineCitationEndpointResponse(ResponsePayload):
    enrichment: ResolveInlineCitationEndpointResponseEnrichment
    local_library_match: ResolveInlineCitationEndpointResponseLocalLibraryMatchOption1 | None
    query: str
    raw_reference: str
    resolved: bool
    symbol_match: ResolveInlineCitationEndpointResponseSymbolMatchOption1 | None
    target_locator: int
    tier: str


class TranslateReadingPageBilingualEndpointResponsePairsItem(ResponsePayload):
    formula_integrity: str
    index: int | float
    protected_math_count: int
    source: str
    translation: str


class TranslateReadingPageBilingualEndpointResponse(ResponsePayload):
    cache_miss: bool = None
    cached: bool
    formula_integrity: str = None
    locator: int
    material_id: str
    pairs: list[TranslateReadingPageBilingualEndpointResponsePairsItem]
    source_mode: str
    target_lang: Literal["zh"] | Literal["en"]


class ResolvePrerequisiteBridgeEndpointResponsePriorCardHitsItem(ResponsePayload):
    answer: str
    entry_id: int
    lapses: int
    material_title: str
    question: str
    review_count: int


class ResolvePrerequisiteBridgeEndpointResponsePriorReadingHitsItem(ResponsePayload):
    locator: int | float
    material_id: str
    material_title: str
    snippet: str


class ResolvePrerequisiteBridgeEndpointResponse(ResponsePayload):
    concept: str
    found_in_user_history: bool
    micro_patch: str
    prior_card_hits: list[ResolvePrerequisiteBridgeEndpointResponsePriorCardHitsItem]
    prior_reading_hits: list[ResolvePrerequisiteBridgeEndpointResponsePriorReadingHitsItem]
    zero_token: bool


class CreatePaperClosedLoopCardsEndpointResponseCardsItem(ResponsePayload):
    committed_entry_id: int | float | None
    correct_answer: str
    deduplicated: bool
    draft_id: str
    locator: int
    question: str
    status: str


class CreatePaperClosedLoopCardsEndpointResponse(ResponsePayload):
    cards: list[CreatePaperClosedLoopCardsEndpointResponseCardsItem]
    closed_loop: GetPaperSkeletonEndpointResponseClosedLoopOption1
    created_count: int
    deduplicated_count: int
    enqueued_count: int
    material_id: str


class SavePaperReviewNoteEndpointResponse(ResponsePayload):
    closed_loop: GetPaperSkeletonEndpointResponseClosedLoopOption1
    is_retracted: bool
    material_id: str
    notebook_id: str
    notebook_name: str
    record_id: str
    title: str


class UpsertPaperAuditStateEndpointResponse(ResponsePayload):
    closed_loop: GetPaperSkeletonEndpointResponseClosedLoopOption1
    material_id: str


class RunPaperCodeAuditEndpointResponseFilesInspectedItem(ResponsePayload):
    path: str
    status: str
    truncated: bool
    url: str


class RunPaperCodeAuditEndpointResponseResultsItem(ResponsePayload):
    claim: str
    code_quote: str = None
    code_url: str = None
    interpretation: str = None
    paper_page: int | float = None
    paper_quote: str = None
    status: str


class RunPaperCodeAuditEndpointResponse(ResponsePayload):
    auto_proposed: bool
    checks_count: int
    commit: str
    discrepancies_count: int | float
    execution: str
    files_inspected: list[RunPaperCodeAuditEndpointResponseFilesInspectedItem]
    matches_count: int | float
    material_id: str
    repository: str
    requested_ref: str
    results: list[RunPaperCodeAuditEndpointResponseResultsItem]
    scope: str


class VerifyPaperEquationEndpointResponse(ResponsePayload):
    engine: str
    equivalent: bool | None
    expr_a: str
    expr_b: str
    parsed_a: str
    parsed_b: str
    reason: str


class GetCitationSnowballEndpointResponseEdgesItem(ResponsePayload):
    relation: str
    source: str
    target: str


class GetCitationSnowballEndpointResponseNodesItem(ResponsePayload):
    arxiv_id: str
    authors: list[str]
    cited_by_count: int
    doi: str
    id: str
    import_identifier: str
    is_retracted: bool
    local_material_id: str
    local_verdict: str
    oa_pdf_url: str
    role: Literal["seed"] | Literal["prior"] | Literal["derivative"]
    status: Literal["in_library"] | Literal["legal_oa_available"] | Literal["metadata_only"]
    title: str
    venue: str
    year: int | None


class GetCitationSnowballEndpointResponseSummary(ResponsePayload):
    derivative_count: int | float
    in_library_count: int | float
    legal_oa_count: int | float
    prior_count: int | float
    retracted_count: int | float
    total_nodes: int


class GetCitationSnowballEndpointResponse(ResponsePayload):
    cached: bool
    edges: list[GetCitationSnowballEndpointResponseEdgesItem]
    max_nodes_cap: int | float
    nodes: list[GetCitationSnowballEndpointResponseNodesItem]
    notice: str = None
    offline_mode: bool
    seed_material_id: str
    summary: GetCitationSnowballEndpointResponseSummary = None


class PreviewEvidenceMatrixEndpointResponsePapersItem(ResponsePayload):
    cached: bool
    citekey: str
    material_id: str
    table_pages: list[int]
    title: str
    visual_pages_cached: int
    visual_pages_uncached: int


class PreviewEvidenceMatrixEndpointResponse(ResponsePayload):
    cached_papers: int
    columns: list[str]
    estimated_input_tokens: int
    estimated_llm_calls: int
    estimated_output_tokens: int
    estimated_vlm_table_calls: int
    papers: list[PreviewEvidenceMatrixEndpointResponsePapersItem]
    quantitative_columns_detected: bool
    reused_vlm_table_cache_pages: int
    schema_hash: str
    total_papers: int
    uncached_papers: int
    visual_table_verify: bool


class ExtractEvidenceMatrixEndpointResponseExports(ResponsePayload):
    bibtex: str
    csv: str
    latex: str
    markdown: str


class ExtractEvidenceMatrixEndpointResponseMetricAlertsItemPapersItem(ResponsePayload):
    citekey: str
    material_id: str
    title: str


class ExtractEvidenceMatrixEndpointResponseMetricAlertsItemSamplesItem(ResponsePayload):
    citekey: str
    material_id: str
    primary_number: int | float
    title: str
    unit: str
    value_text: str


class ExtractEvidenceMatrixEndpointResponseMetricAlertsItem(ResponsePayload):
    column: str
    kind: str
    max_value: int | float = None
    message: str
    min_value: int | float = None
    papers: list[ExtractEvidenceMatrixEndpointResponseMetricAlertsItemPapersItem] = None
    sample_count: int = None
    samples: list[ExtractEvidenceMatrixEndpointResponseMetricAlertsItemSamplesItem] = None
    severity: str
    units: list[str] = None
    zero_token: bool = None


class ExtractEvidenceMatrixEndpointResponseRowsItemCellsValue(ResponsePayload):
    page_no: int | float | None
    value: str
    verbatim_quote: str
    verification_badge: str


class ExtractEvidenceMatrixEndpointResponseRowsItem(ResponsePayload):
    bibtex: str
    cached: bool
    cells: dict[str, ExtractEvidenceMatrixEndpointResponseRowsItemCellsValue]
    citekey: str
    fallback_used: bool
    integrity_status: str = None
    is_retracted: bool
    material_id: str
    retraction_notice: str = None
    title: str
    venue: str
    visual_table_pages: list[int | float]
    year: int | float | None


class ExtractEvidenceMatrixEndpointResponseStats(ResponsePayload):
    cache_hits: int
    llm_calls: int
    total_papers: int
    unverified_cells: int | float
    verified_text_cells: int | float
    verified_visual_cells: int | float
    vlm_table_pages_used: int
    vlm_unconfigured_skipped: int = None


class ExtractEvidenceMatrixEndpointResponse(ResponsePayload):
    columns: list[str]
    exports: ExtractEvidenceMatrixEndpointResponseExports
    metric_alerts: list[ExtractEvidenceMatrixEndpointResponseMetricAlertsItem] = None
    rows: list[ExtractEvidenceMatrixEndpointResponseRowsItem]
    schema_hash: str
    stats: ExtractEvidenceMatrixEndpointResponseStats
    visual_table_verify: bool


class CompareEvidenceMatrixQuadruplesEndpointResponseQuadruplesItem(ResponsePayload):
    citekey: str
    dataset: str
    material_id: str
    metric: str
    setting_or_split: str
    title: str = None
    value: str
    verbatim_quote: str = None


class CompareEvidenceMatrixQuadruplesEndpointResponse(ResponsePayload):
    column: str
    fallback_used: bool = None
    quadruples: list[CompareEvidenceMatrixQuadruplesEndpointResponseQuadruplesItem]
    rationale: str
    verdict: (
        Literal["different_experimental_conditions"]
        | Literal["consistent"]
        | Literal["direct_conflict"]
        | Literal["insufficient_evidence"]
    )


class SendEvidenceMatrixToCoWriterEndpointResponseAuditSummary(ResponsePayload):
    hedging_issues: int
    overall_status: Literal["warning"] | Literal["pass"] | Literal["retracted_alert"]
    retracted_count: int
    unverified_citations: int
    verified_citations: int


class SendEvidenceMatrixToCoWriterEndpointResponse(ResponsePayload):
    audit_summary: SendEvidenceMatrixToCoWriterEndpointResponseAuditSummary = None
    document_id: str
    docx_export_url: str = None
    papers_count: int
    title: str
    url: str


class GetPaperJournalClubOutlineEndpointResponseSlidesItem(ResponsePayload):
    bullets: list[str]
    index: int
    title: str
    layout: str | None = None
    rhythm_tag: str | None = None
    svg_preview: str | None = None
    math_overlays: list[dict[str, Any]] | None = None


class GetPaperJournalClubOutlineEndpointResponse(ResponsePayload):
    citekey: str
    marp_markdown: str
    material_id: str
    slide_count: int
    slides: list[GetPaperJournalClubOutlineEndpointResponseSlidesItem]
    title: str
    zero_token: bool
    narrative_arc: str | None = None
    page_rhythm: list[str] | None = None


LectureProviderLiteral = (
    Literal["youtube"]
    | Literal["bilibili"]
    | Literal["mooc"]
    | Literal["baidu_pan"]
    | Literal["quark_pan"]
    | Literal["xuetangx"]
    | Literal["chaoxing"]
    | Literal["coursera"]
    | Literal["edx"]
    | Literal["yuketang"]
    | Literal["ocw"]
    | Literal["open163"]
    | Literal["smartedu"]
    | Literal["trusted"]
    | Literal["local"]
)


class OpenBrowserSidecarStudyResponse(ResponsePayload):
    bvid: str
    canonical_url: str
    episode: int
    material_id: str
    provider: LectureProviderLiteral
    title: str
    workspace_id: str


class AskBrowserSidecarResponse(ResponsePayload):
    answer: str
    vision_required: bool
    vision_used: bool


class TranscribeBrowserSidecarChunkResponseSegmentsItem(ResponsePayload):
    clock: str = None
    end: int | float = None
    end_ms: int = None
    source: str = None
    start: int | float
    start_ms: int = None
    text: str


class TranscribeBrowserSidecarChunkResponse(ResponsePayload):
    engine: str
    message: str
    ok: bool
    segments: list[TranscribeBrowserSidecarChunkResponseSegmentsItem]
    text: str


class BuildBrowserSidecarDigestResponseChaptersItem(ResponsePayload):
    clock: str
    end_clock: str
    end_seconds: int
    index: int
    key_points: list[str]
    keywords: list[str]
    segment_count: int = None
    start_seconds: int
    summary: str
    title: str


class BuildBrowserSidecarDigestResponseConceptMapEdgesItem(ResponsePayload):
    relation: str | None = None
    source: str
    target: str


class BuildBrowserSidecarDigestResponseConceptMapNodesItem(ResponsePayload):
    clock: str
    id: str
    kind: Literal["concept"] | Literal["chapter"] | Literal["root"] | Literal["blackboard"]
    label: str
    summary: str = None
    timestamp_seconds: int


class BuildBrowserSidecarDigestResponseConceptMap(ResponsePayload):
    edges: list[BuildBrowserSidecarDigestResponseConceptMapEdgesItem]
    mermaid: str
    nodes: list[BuildBrowserSidecarDigestResponseConceptMapNodesItem]
    title: str


class BuildBrowserSidecarDigestResponse(ResponsePayload):
    chapters: list[BuildBrowserSidecarDigestResponseChaptersItem]
    concept_map: BuildBrowserSidecarDigestResponseConceptMap
    duration_clock: str
    duration_seconds: int | float
    executive_summary: str
    generation_mode: str = "deterministic_fallback"
    key_takeaways: list[str]
    llm_enhanced: bool
    provider: LectureProviderLiteral
    segment_count: int
    segments: list[TranscribeBrowserSidecarChunkResponseSegmentsItem]
    title: str


class GenerateBrowserSidecarCardsResponseCardsItem(ResponsePayload):
    clock: str
    correct_answer: str
    draft_id: str
    explanation: str
    question: str
    question_id: str
    section_title: str
    timestamp_seconds: int


class GenerateBrowserSidecarCardsResponse(ResponsePayload):
    cards: list[GenerateBrowserSidecarCardsResponseCardsItem]
    created_count: int
    llm_enhanced: bool
    origin_ref: str = None
    practice_href: str
    staged_count: int


class BlackboardFrameToFsrsCardResponseCardOption1(ResponsePayload):
    clock: str
    correct_answer: str
    explanation: str
    question: str
    question_id: str
    section_title: str
    timestamp_seconds: int


class BlackboardFrameToFsrsCardResponse(ResponsePayload):
    card: BlackboardFrameToFsrsCardResponseCardOption1 | None
    clock: str
    draft_id: str | None = None
    extracted_ocr: str
    message: str
    ok: bool
    practice_href: str = None
    saved: bool
    staged: bool = False
    timestamp_seconds: int
    vision_required: bool
    vision_used: bool


class SaveBrowserSidecarToLibraryResponse(ResponsePayload):
    asset_count: int = 0
    chapter_count: int
    char_count: int
    material_id: str
    ok: bool
    read_href: str
    segment_count: int
    title: str
    workspace_id: str


class LinkSidecarWorkspaceResponse(ResponsePayload):
    material_id: str
    ok: bool
    workspace_id: str
    workspace_title: str = ""


class GetBrowserSidecarStateResponseDigestOption1ChaptersItem(ResponsePayload):
    clock: str
    end_clock: str
    end_seconds: int | float
    index: int | float
    key_points: list[str]
    keywords: list[str]
    segment_count: int | float = None
    start_seconds: int | float
    summary: str
    title: str


class GetBrowserSidecarStateResponseDigestOption1ConceptMapNodesItem(ResponsePayload):
    clock: str
    id: str
    kind: Literal["concept"] | Literal["chapter"] | Literal["root"] | Literal["blackboard"]
    label: str
    summary: str = None
    timestamp_seconds: int | float


class GetBrowserSidecarStateResponseDigestOption1ConceptMap(ResponsePayload):
    edges: list[BuildBrowserSidecarDigestResponseConceptMapEdgesItem]
    mermaid: str
    nodes: list[GetBrowserSidecarStateResponseDigestOption1ConceptMapNodesItem]
    title: str


class GetBrowserSidecarStateResponseDigestOption1SegmentsItem(ResponsePayload):
    clock: str = None
    end: int | float = None
    source: str = None
    start: int | float
    text: str


class GetBrowserSidecarStateResponseDigestOption1(ResponsePayload):
    chapters: list[GetBrowserSidecarStateResponseDigestOption1ChaptersItem]
    concept_map: GetBrowserSidecarStateResponseDigestOption1ConceptMap
    duration_clock: str
    duration_seconds: int | float
    executive_summary: str
    key_takeaways: list[str]
    llm_enhanced: bool
    provider: LectureProviderLiteral
    segment_count: int | float
    segments: list[GetBrowserSidecarStateResponseDigestOption1SegmentsItem]
    title: str


class GetBrowserSidecarStateResponseMessagesItem(ResponsePayload):
    content: str
    frameUrl: str = None
    id: str
    role: Literal["user"] | Literal["assistant"]
    seconds: int | float = None


class GetBrowserSidecarStateResponseNotesItem(ResponsePayload):
    cardSaved: bool = None
    frameUrl: str = None
    id: str
    seconds: int | float
    text: str


class GetBrowserSidecarStateResponseSubtitlesItem(ResponsePayload):
    id: str
    seconds: int | float
    source: str = None
    text: str


class GetBrowserSidecarStateResponse(ResponsePayload):
    digest: GetBrowserSidecarStateResponseDigestOption1 | None
    found: bool
    messages: list[GetBrowserSidecarStateResponseMessagesItem]
    notes: list[GetBrowserSidecarStateResponseNotesItem]
    raw_transcript: str
    subtitles: list[GetBrowserSidecarStateResponseSubtitlesItem]
    updated_at: int | float | None


class PutBrowserSidecarStateResponse(ResponsePayload):
    material_id: str
    note_count: int
    ok: bool
    subtitle_count: int
    updated_at: int | float
    workspace_id: str


class LectureCheckpointItem(ResponsePayload):
    canonical_url: str
    current_seconds: int | float
    episode: int
    material_id: str
    playback_rate: int | float
    provider: str
    scroll_y: int | float
    tab_id: str
    title: str
    updated_at: int | float
    workspace_id: str


class ListLectureCheckpointsResponse(ResponsePayload):
    checkpoints: list[LectureCheckpointItem]


class PutLectureCheckpointResponse(ResponsePayload):
    checkpoint: LectureCheckpointItem
    ok: bool


class DeleteLectureCheckpointResponse(ResponsePayload):
    deleted: bool
    ok: bool
    tab_id: str


class MediaTranscriptCueItem(ResponsePayload):
    confidence: int | float = 1.0
    end_ms: int
    seq: int
    source: str
    start_ms: int
    text: str
    translated_text: str = ""
    updated_at: int | float = None


class AppendMediaTranscriptCuesResponse(ResponsePayload):
    cues: list[MediaTranscriptCueItem]
    inserted_count: int
    material_id: str
    total_count: int


class ListMediaTranscriptCuesResponse(ResponsePayload):
    cues: list[MediaTranscriptCueItem]
    limit: int
    material_id: str
    offset: int
    total_count: int


class ListOutputsResponseItem(ResponsePayload):
    id: str = ""
    kind: Literal["note", "card", "mistake", "comparison"] = "note"
    title: str = ""
    prompt: str = ""
    body: str | None = None
    revision: int = 1
    updated_at: float = 0.0
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    source_count: int
    fsrs_synced: bool | None = None


ListOutputsResponse = list[ListOutputsResponseItem]


class AnswerDraftResponse(ResponsePayload):
    body: str
    message_id: str
    session_id: str
    title: str


class SaveOutputResponse(ResponsePayload):
    id: str = ""
    kind: Literal["note", "card", "mistake", "comparison"] = "note"
    title: str = ""
    prompt: str = ""
    body: str = ""
    revision: int = 1
    updated_at: float = 0.0
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    origin: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    fsrs_synced: bool | None = None


class SendOutputToFsrsResponse(ResponsePayload):
    ok: bool


class ListChapterStudiesResponseStudiesItemGoalsItem(ResponsePayload):
    self_checked: bool
    text: str


class ListChapterStudiesResponseStudiesItem(ResponsePayload):
    content_workspace_id: str = None
    content_workspace_name: str = None
    goals: list[ListChapterStudiesResponseStudiesItemGoalsItem]
    material_id: str
    material_revision: int | float
    next_focus: str
    note: str
    page_from: int | float
    page_to: int | float
    progress_source: str = None
    resume_available: bool = None
    resume_locator: int | float
    session_id: str
    study_id: str
    title: str
    updated_at: int | float
    version: int | float
    workspace_id: str


class ListChapterStudiesResponse(ResponsePayload):
    studies: list[ListChapterStudiesResponseStudiesItem]
    unavailable_workspaces: list[str] = None


class SaveChapterCheckpointResponse(ResponsePayload):
    study: ListChapterStudiesResponseStudiesItem


class LookupChapterStudyResponseStudyOption1GoalsItem(ResponsePayload):
    self_checked: bool = None
    text: str = None


class LookupChapterStudyResponseStudyOption1(ResponsePayload):
    goals: list[LookupChapterStudyResponseStudyOption1GoalsItem] = None
    material_id: str = None
    material_revision: int = None
    next_focus: str = None
    note: str = None
    page_from: int = None
    page_to: int = None
    progress_source: str = None
    resume_locator: int = None
    session_id: str = None
    study_id: str = None
    title: str = None
    updated_at: int | float = None
    version: int = None
    workspace_id: str = None


class LookupChapterStudyResponse(ResponsePayload):
    study: LookupChapterStudyResponseStudyOption1 | None


class GetChapterStudyResponseRecordedAnswersItem(ResponsePayload):
    entry_id: int = None
    locator: int
    result: str


class GetChapterStudyResponseStudy(ResponsePayload):
    goals: list[LookupChapterStudyResponseStudyOption1GoalsItem] = None
    material_id: str = None
    material_revision: int = None
    next_focus: str = None
    note: str = None
    page_from: int = None
    page_to: int = None
    progress_source: str = None
    resume_available: bool
    resume_locator: int = None
    session_id: str = None
    study_id: str = None
    title: str = None
    updated_at: int | float = None
    version: int = None
    workspace_id: str = None


class GetChapterStudyResponse(ResponsePayload):
    answers_truncated: bool
    entries: list[LookupChapterStudyResponseStudyOption1] = None
    next_before_version: int | None
    recorded_answers: list[GetChapterStudyResponseRecordedAnswersItem]
    study: GetChapterStudyResponseStudy


class PostSyncOutlineBilinksResponse(ResponsePayload):
    doc_id: str
    inline_cards_detected: int
    links_indexed: int


class GetOutlineBilinksResponseIncomingNotesItem(ResponsePayload):
    doc_id: str
    heading_context: str
    href: str
    locator: int
    matched_link: str
    snippet: str
    title: str


class GetOutlineBilinksResponseInlineOutlineCardsItem(ResponsePayload):
    back: str
    front: str
    heading_context: str
    locator: int


class GetOutlineBilinksResponseLinkedCardsItem(ResponsePayload):
    entry_id: int
    href: str
    kc_id: str
    material_id: str
    material_title: str
    question: str


class GetOutlineBilinksResponseLinkedPassagesItem(ResponsePayload):
    href: str
    locator: int
    material_id: str
    material_title: str
    snippet: str


class GetOutlineBilinksResponseOutgoingLinksItem(ResponsePayload):
    heading_context: str
    href: str
    kind: str
    locator: int
    snippet: str
    target: str


class GetOutlineBilinksResponse(ResponsePayload):
    doc_id: str
    elapsed_ms: int | float
    feature_id: str
    incoming_notes: list[GetOutlineBilinksResponseIncomingNotesItem]
    inline_outline_cards: list[GetOutlineBilinksResponseInlineOutlineCardsItem]
    inline_outline_cards_count: int
    linked_cards: list[GetOutlineBilinksResponseLinkedCardsItem]
    linked_passages: list[GetOutlineBilinksResponseLinkedPassagesItem]
    material_id: str
    outgoing_links: list[GetOutlineBilinksResponseOutgoingLinksItem]
    zero_llm_tokens: bool


class PostOutlineNodeToCardResponse(ResponsePayload):
    deduplicated: bool
    draft_id: str
    feature_id: str
    heading: str
    locator: int
    zero_llm_tokens: bool


class PostExtractNoteOutlineCardsResponse(ResponsePayload):
    created_count: int
    deduplicated_count: int
    detected_count: int
    doc_id: str
    draft_ids: list[str]
    feature_id: str
    zero_llm_tokens: bool


class GetStudyChaptersResponseChaptersItem(ResponsePayload):
    end_locator: int | float
    node_id: str
    start_locator: int | float
    title: str


class GetStudyChaptersResponse(ResponsePayload):
    chapters: list[GetStudyChaptersResponseChaptersItem]
    extraction_mode: str


class MatrixColumnSpecResponse(ResponsePayload):
    fts_query_terms: list[str] = []
    higher_is_better: bool | None = None
    key: str
    label: str
    label_zh: str = ""
    unit_hint: str | None = None
    value_type: Literal["text", "numeric", "categorical", "url_or_bool"] = "text"


class PreviewEvidenceMatrixV2PaperItem(ResponsePayload):
    cached: bool
    candidate_pages: list[int]
    citekey: str
    estimated_input_tokens: int
    excluded_ref_pages: list[int]
    material_id: str
    signals: dict[str, list[str]]
    title: str
    visual_pages_cached: int
    visual_pages_uncached: int
    visual_table_pages: list[int]


class PreviewEvidenceMatrixV2Response(ResponsePayload):
    cached_papers: int
    columns: list[MatrixColumnSpecResponse]
    domain_preset: Literal["ai_ml_benchmark", "biomed_pico", "social_empirical", "custom"]
    estimated_input_tokens: int
    estimated_llm_calls: int
    estimated_output_tokens: int
    estimated_vlm_table_calls: int
    max_columns_cap: int
    max_papers_cap: int
    papers: list[PreviewEvidenceMatrixV2PaperItem]
    reused_vlm_table_cache_pages: int
    schema_hash: str
    schema_id: str
    schema_version: int
    total_papers: int
    uncached_papers: int


class GroundedMatrixCellResponse(ResponsePayload):
    comparability_warning: dict[str, Any] | None = None
    evidence_anchors: list[dict[str, Any]]
    human_verified: bool
    normalized_value: dict[str, Any] | None = None
    override_note: str | None = None
    recall_gap_suspect: bool
    scanned_candidate_pages: list[int]
    status: Literal["reported", "inferred_from_table", "not_reported", "ambiguous"]
    unscanned_hint_pages: list[int]
    value: str


class GroundedMatrixRowResponse(ResponsePayload):
    bibtex: str
    cached: bool
    cells: dict[str, GroundedMatrixCellResponse]
    citekey: str
    content_hash: str
    is_retracted: bool
    material_id: str
    retraction_notice: str | None = None
    scanned_pages: list[int]
    title: str
    venue: str
    visual_table_pages: list[int]
    year: int | None = None


class GroundedMatrixStatsResponse(ResponsePayload):
    cached_papers: int
    human_verified_cells: int
    not_reported_cells: int
    recall_gap_suspect_cells: int
    reported_cells: int
    table_inferred_cells: int
    total_papers: int


class ExtractEvidenceMatrixV2Response(ResponsePayload):
    columns: list[MatrixColumnSpecResponse]
    comparability_issues: list[dict[str, Any]]
    domain_preset: Literal["ai_ml_benchmark", "biomed_pico", "social_empirical", "custom"]
    rows: list[GroundedMatrixRowResponse]
    schema_hash: str
    schema_id: str
    schema_version: int
    stats: GroundedMatrixStatsResponse
    table_spec: dict[str, Any] | None = None


class ExpandRecallMatrixV2Response(ResponsePayload):
    cell: GroundedMatrixCellResponse
    column_key: str
    material_id: str
    scanned_pages: list[int]
    targeted_pages: list[int]


class PatchMatrixV2CellOverrideResponse(ResponsePayload):
    cell: GroundedMatrixCellResponse
    column_key: str
    material_id: str
    persisted: bool
    updated_at: float | None = None
