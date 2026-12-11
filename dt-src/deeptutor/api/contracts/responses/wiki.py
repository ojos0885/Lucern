"""Pydantic request and response contracts for Personal Wiki and PdfPreciseAnchor APIs.

Strictly free of heavy top-level imports so lazy router loading and cold-start
budgets remain unaffected.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from . import ResponsePayload

CanonicalIngestSourceKind = Literal[
    "ocr_formula",
    "umi_ocr",
    "lecture_asr",
    "web_ai_relay",
    "notebook_clip",
    "co_writer_import",
    "manual_clip",
]
AcceptedIngestSourceKind = Literal[
    "ocr_formula",
    "umi_ocr",
    "lecture_asr",
    "web_ai_relay",
    "notebook_clip",
    "co_writer_import",
    "manual_clip",
    "offline_ocr",
    "lecture_transcript",
]
AnchorSourceKind = Literal[
    "mineru_middle",
    "pdf_text_layer",
    "user_selection",
    "locator_only",
]


def _normalize_workspace_wire(value: str | None) -> str:
    raw = str(value or "").strip()
    return "" if raw in {"", "default"} else raw


# ── Shared PdfPreciseAnchor Payloads (Contract 2) ─────────────────────────────


class PdfPreciseAnchorPayload(ResponsePayload):
    schema_version: Literal[1] = 1
    anchor_id: str = ""
    content_workspace_id: str = ""
    reading_collection_id: str = ""
    material_id: str = ""
    sha256: str = ""
    page_1based: int = Field(default=1, ge=1)
    bbox_norm: list[float] | None = None
    bboxes: list[list[float]] | None = None
    quote_hash: str = ""
    fallback_quote: str = ""
    source_kind: AnchorSourceKind = "mineru_middle"

    @model_validator(mode="after")
    def _normalize_wire_fields(self) -> PdfPreciseAnchorPayload:
        self.content_workspace_id = _normalize_workspace_wire(self.content_workspace_id)
        if len(self.fallback_quote) > 200:
            self.fallback_quote = self.fallback_quote[:200]
        return self


class PdfPreciseAnchorRequest(BaseModel):
    content_workspace_id: str | None = Field(default=None, max_length=160)
    reading_workspace_id: str | None = Field(default=None, max_length=160)
    reading_collection_id: str = Field(default="", max_length=160)
    material_id: str = Field(min_length=1, max_length=160)
    sha256: str = Field(default="", max_length=128)
    pdf_sha256: str | None = Field(default=None, max_length=128)
    page_1based: int = Field(ge=1)
    bbox_norm: list[float] | None = None
    bboxes: list[list[float]] | None = None
    fallback_quote: str = Field(default="", max_length=2000)
    source_kind: AnchorSourceKind = "mineru_middle"


class PdfPreciseAnchorResponse(PdfPreciseAnchorPayload):
    bbox_grid_1000: list[float] | None = None


class PdfPreciseAnchorResolveRequest(BaseModel):
    anchor_id: str | None = Field(default=None, max_length=160)
    content_workspace_id: str | None = Field(default=None, max_length=160)
    reading_workspace_id: str | None = Field(default=None, max_length=160)
    reading_collection_id: str = Field(default="", max_length=160)
    material_id: str = Field(default="", max_length=160)
    sha256: str = Field(default="", max_length=128)
    pdf_sha256: str | None = Field(default=None, max_length=128)
    page_1based: int | None = Field(default=None, ge=1)
    bbox_norm: list[float] | None = None
    fallback_quote: str = Field(default="", max_length=2000)


class PdfPreciseAnchorResolveResponse(PdfPreciseAnchorResponse):
    resolution_level: Literal[
        "L1_bbox",
        "L2_text_layer",
        "L3_pdfium",
        "L4_page_only",
    ] = "L4_page_only"
    sha256_matched: bool = True


# ── Wiki Tree & Page Detail ───────────────────────────────────────────────────


class WikiTreePageNode(ResponsePayload):
    page_key: str
    page_kind: str = ""
    title: str
    subject_id: str = ""
    atlas_kc_id: str = ""
    material_id: str = ""
    section_key: str = ""
    level: int = 1
    locator_from: int | None = None
    locator_to: int | None = None
    compiled_rev: int = 0
    lint_status: str = "clean"
    is_dirty: bool = False
    open_lint_count: int = 0
    pending_review_count: int = 0
    mastery_tier_readonly: str = ""
    m_live_readonly: float | None = None
    retrievability_readonly: float | None = None
    updated_at: float | None = None


class WikiTreeSubjectNode(ResponsePayload):
    subject_id: str
    title: str = ""
    name_zh: str = ""
    name_en: str = ""
    grade_band: str = ""
    is_intl: bool = False
    kc_count: int = 0
    compiled_count: int = 0
    stale_count: int = 0
    open_lint_count: int = 0
    pages: list[WikiTreePageNode] = Field(default_factory=list)


class WikiTreeBookNode(ResponsePayload):
    material_id: str
    title: str
    book_root_key: str = ""
    section_count: int = 0
    open_lint_count: int = 0
    sections: list[WikiTreePageNode] = Field(default_factory=list)


class WikiTreeResponse(ResponsePayload):
    subjects: list[WikiTreeSubjectNode] = Field(default_factory=list)
    books: list[WikiTreeBookNode] = Field(default_factory=list)
    special_pages: list[WikiTreePageNode] = Field(default_factory=list)
    stale_count: int = 0
    open_lint_count: int = 0


class WikiPageMeta(ResponsePayload):
    page_key: str
    page_kind: str
    title: str
    subject_id: str = ""
    atlas_kc_id: str = ""
    material_id: str = ""
    section_key: str = ""
    rel_path: str = ""
    compiled_rev: int = 0
    compiled_hash: str = ""
    user_section_hash: str = ""
    lint_status: str = "clean"
    is_dirty: bool = False
    aliases: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    last_compiled_at: float | None = None
    updated_at: float | None = None


class WikiPageBlock(ResponsePayload):
    block_id: str = ""
    id: str = ""
    title: str
    markdown: str = ""
    readonly: bool = True


class WikiRevisionItem(ResponsePayload):
    revision_id: str
    page_key: str
    base_compiled_rev: int = 0
    author_kind: str
    status: str
    compiled_md: str = ""
    user_section_md: str = ""
    diff_summary: str = ""
    model_id: str = ""
    safety_checked: bool = True
    created_at: float = 0.0
    decided_at: float | None = None


class WikiHonestMasteryReadonly(ResponsePayload):
    epistemic_tier: str = "unknown"
    m_live: float | None = None
    retrievability: float | None = None
    verified_attempts: int = 0
    fsrs_consecutive_lapses: int = 0
    readonly_notice: str = ""


class WikiLintFindingItem(ResponsePayload):
    finding_id: str
    page_key: str
    atlas_kc_id: str = ""
    rule_code: str
    severity: str
    status: str
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    dedup_key: str = ""
    created_at: float = 0.0
    updated_at: float = 0.0


class WikiPageDetailResponse(ResponsePayload):
    page_meta: WikiPageMeta
    blocks: list[WikiPageBlock] = Field(default_factory=list)
    compiled_md: str = ""
    user_section_md: str = ""
    user_section_hash: str = ""
    anchors: list[PdfPreciseAnchorPayload] = Field(default_factory=list)
    pending_revisions: list[WikiRevisionItem] = Field(default_factory=list)
    recent_revisions: list[WikiRevisionItem] = Field(default_factory=list)
    lint_findings: list[WikiLintFindingItem] = Field(default_factory=list)
    honest_mastery: WikiHonestMasteryReadonly = Field(default_factory=WikiHonestMasteryReadonly)


# ── Compile, User Section & Revision Decisions ───────────────────────────────


class WikiCompileRequest(BaseModel):
    mode: Literal["deterministic", "llm_refine"] = "deterministic"


class WikiCompileResponse(ResponsePayload):
    page_key: str
    mode: Literal["deterministic", "llm_refine"]
    status: str
    compiled_rev: int = 0
    compiled_hash: str = ""
    revision_id: str = ""
    job_id: str = ""
    message: str = ""


class WikiUserSectionUpdateRequest(BaseModel):
    markdown: str = Field(max_length=200_000)
    expected_user_hash: str = Field(default="", max_length=128)


class WikiUserSectionUpdateResponse(ResponsePayload):
    page_key: str
    user_section_md: str
    user_section_hash: str
    revision_id: str = ""
    updated_at: float = 0.0


class WikiRevisionDecisionRequest(BaseModel):
    action: Literal["approve", "reject", "rollback"]


class WikiRevisionDecisionResponse(ResponsePayload):
    revision_id: str
    page_key: str
    action: Literal["approve", "reject", "rollback"]
    status: str
    compiled_rev: int = 0
    applied: bool = False


# ── Unified External Ingest & Legacy Import (Contract 4) ──────────────────────


class WikiIngestRequest(BaseModel):
    source_kind: AcceptedIngestSourceKind
    idempotency_key: str = Field(min_length=1, max_length=256)
    target_kc_id: str = Field(default="", max_length=160)
    material_id: str = Field(default="", max_length=160)
    page_1based: int | None = Field(default=None, ge=1)
    bbox_norm: list[float] | None = None
    audio_timestamp_sec: float | None = Field(default=None, ge=0.0)
    locator_or_timestamp_sec: int | float | None = None
    title: str = Field(default="", max_length=300)
    excerpt_markdown: str = Field(default="", max_length=100_000)
    markdown_body: str | None = Field(default=None, max_length=100_000)
    reading_collection_id: str = Field(default="", max_length=160)
    content_workspace_id: str | None = Field(default=None, max_length=160)
    reading_workspace_id: str | None = Field(default=None, max_length=160)
    pdf_sha256: str = Field(default="", max_length=128)
    fallback_quote: str = Field(default="", max_length=2000)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _normalize_aliases(self) -> WikiIngestRequest:
        alias_map = {
            "offline_ocr": "ocr_formula",
            "lecture_transcript": "lecture_asr",
        }
        self.source_kind = alias_map.get(self.source_kind, self.source_kind)  # type: ignore[assignment]
        if not self.excerpt_markdown and self.markdown_body:
            self.excerpt_markdown = self.markdown_body
        if self.locator_or_timestamp_sec is not None:
            loc = self.locator_or_timestamp_sec
            if self.source_kind == "lecture_asr" or (
                isinstance(loc, float) and not loc.is_integer()
            ):
                if self.audio_timestamp_sec is None and float(loc) >= 0.0:
                    self.audio_timestamp_sec = float(loc)
            elif self.page_1based is None:
                page_val = int(loc)
                if page_val >= 1:
                    self.page_1based = page_val
        if self.content_workspace_id is None and self.reading_workspace_id is not None:
            self.content_workspace_id = self.reading_workspace_id
        return self


class WikiIngestResponse(ResponsePayload):
    ingest_id: str
    target_page_key: str
    deduplicated: bool = False
    mutates_verified_mastered: Literal[False] = False
    mutates_fsrs: Literal[False] = False


class WikiLegacyImportRequest(BaseModel):
    source: Literal["all", "notebook", "co_writer"] = "all"
    notebook_ids: list[str] = Field(default_factory=list, max_length=200)
    doc_ids: list[str] = Field(default_factory=list, max_length=200)


class WikiLegacyImportResponse(ResponsePayload):
    imported_count: int = 0
    skipped_count: int = 0
    compiled_pages: list[str] = Field(default_factory=list)
    mutates_verified_mastered: Literal[False] = False
    mutates_fsrs: Literal[False] = False


# ── Reverse Memory Linter ─────────────────────────────────────────────────────


class WikiLintListResponse(ResponsePayload):
    findings: list[WikiLintFindingItem] = Field(default_factory=list)
    total: int = 0
    open_count: int = 0


class WikiLintRunRequest(BaseModel):
    page_key: str | None = Field(default=None, max_length=256)


class WikiLintRunResponse(ResponsePayload):
    findings: list[WikiLintFindingItem] = Field(default_factory=list)
    new_count: int = 0
    open_count: int = 0
    scanned_pages: int = 0


class WikiLintUpdateRequest(BaseModel):
    status: Literal["acknowledged", "resolved", "dismissed"]


class WikiLintUpdateResponse(ResponsePayload):
    finding: WikiLintFindingItem


# ── Obsidian 3-Way Safe Mirror ────────────────────────────────────────────────


class WikiObsidianVaultInfo(ResponsePayload):
    name: str
    vault_path: str
    exists: bool = False


class WikiObsidianConflictItem(ResponsePayload):
    page_key: str
    conflict_file_rel: str = ""
    conflict_status: str = "conflict_pending"


class WikiObsidianStatusResponse(ResponsePayload):
    vaults: list[WikiObsidianVaultInfo] = Field(default_factory=list)
    selected_vault_path: str = ""
    mirror_subdir: str = "Lucern/Wiki"
    synced_pages: int = 0
    pending_conflicts: list[WikiObsidianConflictItem] = Field(default_factory=list)
    last_synced_at: float | None = None


class WikiObsidianSyncRequest(BaseModel):
    vault_path: str = Field(min_length=1, max_length=1024)
    direction: Literal["push", "pull", "bidirectional"] = "bidirectional"
    dry_run: bool = False


class WikiObsidianSyncResponse(ResponsePayload):
    vault_path: str
    mirror_dir: str = ""
    direction: Literal["push", "pull", "bidirectional"]
    dry_run: bool = False
    pushed_files: list[str] = Field(default_factory=list)
    pulled_user_edits: list[str] = Field(default_factory=list)
    pending_reviews: list[str] = Field(default_factory=list)
    conflicts: list[WikiObsidianConflictItem] = Field(default_factory=list)
    ignored_frontmatter_keys: list[str] = Field(default_factory=list)


# ── Zero-Key Web-AI Relay (Batch W3) ──────────────────────────────────────────


RelayStrategy = Literal["hint_first", "full_analysis", "mistake_diagnosis"]


class WikiWebAiRelayPromptRequest(BaseModel):
    entry_id: int | None = Field(default=None, ge=1)
    kc_id: str = Field(default="", max_length=160)
    material_id: str = Field(default="", max_length=160)
    locator: int | None = Field(default=None, ge=1)
    strategy: RelayStrategy = "hint_first"
    question: str = Field(default="", max_length=4000)
    user_answer: str = Field(default="", max_length=2000)
    language: Literal["zh", "en"] = "zh"


class WikiWebAiRelayPromptResponse(ResponsePayload):
    strategy: RelayStrategy
    prompt_text: str
    prompt_digest: str
    target_page_key: str = ""
    suggested_providers: list[str] = Field(
        default_factory=lambda: ["ChatGPT", "DeepSeek", "Claude", "Kimi"]
    )


class WikiWebAiRelayImportRequest(BaseModel):
    raw_reply: str = Field(min_length=1, max_length=40_000)
    prompt_digest: str = Field(default="", max_length=128)
    strategy: RelayStrategy = "hint_first"
    entry_id: int | None = Field(default=None, ge=1)
    kc_id: str = Field(default="", max_length=160)
    material_id: str = Field(default="", max_length=160)
    locator: int | None = Field(default=None, ge=1)
    apply_to_wiki: bool = True
    apply_to_mistake: bool = False
    stage_flashcard: bool = False


class WikiWebAiRelayImportResponse(ResponsePayload):
    relay_id: str
    injection_blocked: bool = False
    blocked_reason: str = ""
    dropped_urls: list[str] = Field(default_factory=list)
    parse_mode: Literal["json", "qa_cards", "markdown_sections", "plain_text"] = "plain_text"
    summary_markdown: str = ""
    parsed_cards_count: int = 0
    wiki_ingest_id: str = ""
    target_page_key: str = ""
    applied_to_mistake: bool = False
    staged_card_ids: list[str] = Field(default_factory=list)
    paper_guard_applied: bool = False
    mutates_verified_mastered: Literal[False] = False
    mutates_fsrs: Literal[False] = False
