"""Shared academic value contracts for Tier 1 (Asset Studio) and Tier 2+3 (Academic Rigor).

Enforces Conflict C6 single source of truth while strictly obeying ``.importlinter``
``core-purity``: imports ONLY Python stdlib and ``pydantic``.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# ── Shared Enums & Value Primitives ───────────────────────────────────────────

AuditSeverity = Literal["blocker", "warning", "info"]
AuditPillar = Literal[
    "tier1_asset",
    "pillar_a_notation",
    "pillar_b_preflight",
    "pillar_c_matrix",
    "pillar_d_rebuttal",
]
AuditCategory = Literal[
    "notation_undefined",
    "notation_overloaded",
    "notation_style_drift",
    "equation_ref_broken",
    "double_blind_leak",
    "metadata_residue",
    "cross_ref_integrity",
    "venue_constraint",
    "citation_integrity",
    "hedging_tone",
    "omml_fidelity",
    "promise_diff_gap",
    "rebuttal_todo_blocker",
    "matrix_comparability",
    "contrasting_evidence",
    "asset_hallucination",
]
VenuePresetId = Literal[
    "neurips",
    "icml",
    "iclr",
    "cvpr",
    "acl",
    "ieee",
    "nature",
    "science",
    "cn_core",
]
AssetKind = Literal["schematic", "data_plot", "table", "slide_deck", "composite_figure"]
AcademicIntegrityMode = Literal[
    "original_creation",
    "cite_original",
    "adapt_skeleton",
    "data_replot_verified",
]


class LocationAnchor(BaseModel):
    doc_id: str | None = None
    block_id: str | None = None  # BlockNote UUID or legacy p_{sha1[:10]}
    line_start: int = 0
    line_end: int = 0
    char_start: int = 0
    char_end: int = 0
    section_path: list[str] = Field(default_factory=list)
    neighbor_anchors: list[dict[str, str]] = Field(default_factory=list)  # {id, side: before|after}
    text_fingerprint: str | None = None
    material_id: str | None = None
    page_no: int | None = None  # 1-based physical page
    quote_snippet: str | None = None


class EvidenceAnchor(BaseModel):
    doc_id: str  # ReadingStore material_id
    citekey: str = ""
    page: int = Field(ge=0)  # 1-based physical page (0 if non-PDF)
    quote_snippet: str = Field(default="", max_length=280)
    char_span: tuple[int, int] | None = None
    bbox_or_table_id: str | None = None  # "Table 2" | "rect:x0,y0,x1,y1"
    source_channel: Literal[
        "pdf_text",
        "visual_table_ocr",
        "media_caption",
        "human_verified",
    ] = "pdf_text"


# ── Unified Audit Bus Contracts ───────────────────────────────────────────────


class AutoFixPatch(BaseModel):
    kind: Literal[
        "propose_block_replace",
        "propose_block_insert",
        "strip_metadata",
        "sync_ref_number",
        "spec_patch",
    ]
    old_text: str | None = None
    replacement_text: str | None = None
    target_anchor: LocationAnchor | None = None
    spec_patch: dict[str, Any] | None = None


class AuditIssue(BaseModel):
    id: str  # Deterministic SHA-1 fingerprint
    rule_id: str  # e.g. "NOT-001", "DBL-003", "P2D-001", "MISSING_LABEL"
    pillar: AuditPillar
    category: AuditCategory
    severity: AuditSeverity
    title: str
    title_key: str = ""  # i18n key
    message: str
    target_id: str = ""  # Tier 1 entity/relation/slide target id
    location: LocationAnchor | None = None
    fix_suggestion: str = ""
    auto_fixable: bool = False
    suggested_patch: AutoFixPatch | dict[str, Any] | None = None
    evidence: dict[str, Any] | None = None
    dismissed: bool = False


class CleanroomReceipt(BaseModel):
    artifact_kind: Literal["docx", "xlsx", "overleaf_zip", "pdf"]
    clean_room_verified: bool  # True ONLY after secondary read-back confirms 0 residue
    stripped_fields: list[dict[str, str]] = Field(default_factory=list)  # {part, field, redaction}
    remaining_warnings: list[str] = Field(default_factory=list)
    input_sha256: str
    output_sha256: str
    scrubbed_at: float


class AuditSummary(BaseModel):
    blockers: int = 0
    warnings: int = 0
    infos: int = 0
    export_allowed: bool = True


class AcademicAuditReport(BaseModel):
    schema_version: Literal[1] = 1
    report_id: str
    doc_id: str | None = None
    doc_revision: int | None = None
    ir_digest: str = ""
    preset_id: VenuePresetId = "neurips"
    zero_token: bool = True
    offline_degraded: bool = False
    skipped_online_checks: list[str] = Field(default_factory=list)
    passed: bool = True
    summary: AuditSummary = Field(default_factory=AuditSummary)
    issues: list[AuditIssue] = Field(default_factory=list)
    symbol_report: dict[str, Any] | None = None  # SymbolScopeReport projection
    cleanroom_preview: CleanroomReceipt | None = None
    metrics: dict[str, int | float | str | bool] = Field(default_factory=dict)
    generated_at: float


# ── Unified TableSpec (C6: Merges S1 LaTeX/Stats + S4 Provenance/Comparability) ──


class DataTableSource(BaseModel):
    columns: list[str]
    rows: list[list[str | float | int | None]]
    source_sha256: str
    sample_sizes: dict[str, int] = Field(default_factory=dict)


class TableColumnSpec(BaseModel):
    key: str
    label: str
    align: Literal["l", "c", "r"] = "c"
    group_header: str = ""  # S1: \multicolumn header
    direction: Literal["up", "down", "none"] = "none"
    higher_is_better: bool | None = None
    unit_hint: str | None = None
    highlight_best: bool = True  # Auto-suspended when comparability_conflict_detected=True
    precision: int = Field(default=2, ge=0, le=6)
    std_key: str | None = None  # S1: mean ± std column pairing


class TableCellSpec(BaseModel):
    display: str
    raw_latex: str | None = None
    bold: bool = False  # \textbf{} (forbidden on comparability conflict)
    underline: bool = False  # \underline{}
    footnote_markers: list[str] = Field(default_factory=list)
    provenance: list[EvidenceAnchor] = Field(default_factory=list)


class TableRowSpec(BaseModel):
    row_id: str
    row_group: str | None = None  # S1: \multirow value
    cells: dict[str, TableCellSpec]


class TableFootnote(BaseModel):
    marker: str
    text: str


class TableSpec(BaseModel):
    schema_version: Literal[1] = 1
    id: str = "tab:main_results"
    title: str = ""
    caption: str = ""
    label_tex: str = "tab:main_results"
    row_group_col: str | None = None  # S1: \multirow grouping col
    data: DataTableSource | None = None  # S1: raw structured table backing
    columns: list[TableColumnSpec] = Field(default_factory=list)
    rows: list[TableRowSpec] = Field(default_factory=list)
    footnotes: list[TableFootnote] = Field(default_factory=list)
    bibtex_bundle: str | None = None
    source_module: Literal["tier1_studio", "pillar_a_notation", "pillar_c_matrix"] = "tier1_studio"
    comparability_conflict_detected: bool = False


# ── Shared ManuscriptIR & ManuscriptSnapshot ──────────────────────────────────


class SectionNode(BaseModel):
    id: str
    block_id: str | None = None
    level: Literal[1, 2, 3, 4, 5, 6]
    number: str = ""
    title: str
    line_start: int
    line_end: int
    word_count: int = 0
    kind: Literal[
        "abstract",
        "body",
        "acknowledgements",
        "references",
        "appendix",
        "checklist",
        "other",
    ] = "body"


class MathRegion(BaseModel):
    id: str
    display: bool
    env_name: str
    raw_latex: str
    expanded_latex: str
    labels: list[dict[str, Any]] = Field(default_factory=list)  # [{key, tag, anchor_id, row_index}]
    section_id: str | None = None
    block_id: str | None = None
    line_start: int
    line_end: int
    prose_before: str = ""
    prose_after: str = ""


class CrossRefNode(BaseModel):
    kind: Literal["figure", "table", "equation", "section", "algorithm", "appendix"]
    target_key: str
    parsed_number: str | None = None
    raw_text: str
    direction: Literal["definition", "reference"]
    resolved: bool
    location: LocationAnchor


class ManuscriptAssetRef(BaseModel):
    url: str
    caption: str = ""
    block_id: str | None = None
    line: int = 0
    local_asset_name: str | None = None
    width_px: int | None = None
    height_px: int | None = None
    effective_dpi: float | None = None
    has_exif_or_text_meta: bool | None = None


class ManuscriptIR(BaseModel):
    ir_version: Literal[1] = 1
    ir_digest: str
    source_kind: Literal["markdown_blocks", "markdown_plain", "latex"]
    word_count_body: int = 0
    word_count_abstract: int = 0
    word_count_references: int = 0
    estimated_pages: float = 0.0
    macros: dict[str, dict[str, Any]] = Field(default_factory=dict)
    sections: list[SectionNode] = Field(default_factory=list)
    math_regions: list[MathRegion] = Field(default_factory=list)
    cross_refs: list[CrossRefNode] = Field(default_factory=list)
    citation_keys: list[str] = Field(default_factory=list)
    assets: list[ManuscriptAssetRef] = Field(default_factory=list)
    footnotes: list[dict[str, Any]] = Field(default_factory=list)
    block_hashes: dict[str, str] = Field(default_factory=dict)


class ManuscriptSnapshot(BaseModel):
    snapshot_id: str
    doc_id: str
    label: str
    created_at: float
    source_revision: int
    ir_digest: str
    blocks_json: list[dict[str, Any]] | None = None
    markdown_text: str
    section_number_map: dict[str, str] = Field(default_factory=dict)
    label_number_map: dict[str, str] = Field(default_factory=dict)
    block_hashes: dict[str, str] = Field(default_factory=dict)


# ── Shared Rebuttal & Promise-to-Diff Contracts (S4 §3.2 #5) ──────────────────


PromiseTargetKind = Literal["section", "figure", "table", "equation", "appendix"]
PromiseDiffStatus = Literal[
    "verified_modified",
    "unmodified_promise",
    "target_missing",
    "ref_number_drifted",
    "unbound",
]
ReviewSeverity = Literal["fatal", "major", "minor", "clarity"]
RebuttalStrategy = Literal[
    "accept_and_revise",
    "clarify_misunderstanding",
    "polite_pushback_with_evidence",
    "add_experiment",
]
ReviewPointStatus = Literal["todo", "drafting", "revised_verified", "done"]
RebuttalPlatform = Literal["openreview", "cmt_pdf", "journal_letter"]


class PromiseDiffTarget(BaseModel):
    kind: PromiseTargetKind
    promised_ref: str
    baseline_ref: str | None = None
    current_ref: str | None = None
    drifted: bool = False


class PromiseDiffLink(BaseModel):
    id: str
    review_point_id: str
    promise_text: str
    promise_char_span: tuple[int, int]
    referenced_targets: list[PromiseDiffTarget] = Field(default_factory=list)
    bound_block_ids: list[str] = Field(default_factory=list)
    neighbor_anchors: list[dict[str, str]] = Field(default_factory=list)
    text_fingerprint: str = ""
    baseline_snapshot_id: str = ""
    diff_status: PromiseDiffStatus = "unbound"
    substantive_token_delta: int = 0
    diff_excerpt_before: str | None = None
    diff_excerpt_after: str | None = None


class TodoPlaceholder(BaseModel):
    text: str
    char_span: tuple[int, int]


class ReviewPoint(BaseModel):
    id: str
    reviewer_id: str
    point_index: int = 0
    raw_quote: str
    summary: str = ""
    severity: ReviewSeverity = "major"
    strategy: RebuttalStrategy = "accept_and_revise"
    shared_concern_id: str | None = None
    draft_response: str = ""
    evidence_anchors: list[EvidenceAnchor] = Field(default_factory=list)
    attached_matrix_ids: list[str] = Field(default_factory=list)
    promise_links: list[PromiseDiffLink] = Field(default_factory=list)
    todo_placeholders: list[TodoPlaceholder] = Field(default_factory=list)
    tone_issues: list[AuditIssue] = Field(default_factory=list)
    status: ReviewPointStatus = "todo"


class SharedConcernCluster(BaseModel):
    id: str
    title: str
    point_ids: list[str] = Field(default_factory=list)
    master_response_draft: str | None = None


class RebuttalBudgetState(BaseModel):
    platform: RebuttalPlatform = "openreview"
    char_limit: int | None = None
    current_chars: int = 0
    page_limit: int | None = None
    estimated_pages: float = 0.0
    over_budget: bool = False


class RebuttalAuditSummary(BaseModel):
    unfulfilled_promises: int = 0
    drifted_refs: int = 0
    unresolved_todos: int = 0
    retracted_citations: int = 0
    tone_warnings: int = 0
    export_blocked: bool = False


class RebuttalMatrix(BaseModel):
    schema_version: Literal[1] = 1
    doc_id: str
    venue_preset_id: VenuePresetId = "neurips"
    baseline_snapshot_id: str | None = None
    shared_concerns: list[SharedConcernCluster] = Field(default_factory=list)
    points: list[ReviewPoint] = Field(default_factory=list)
    budget: RebuttalBudgetState = Field(default_factory=RebuttalBudgetState)
    audit_summary: RebuttalAuditSummary = Field(default_factory=RebuttalAuditSummary)
    updated_at: float = 0.0


__all__ = [
    "AcademicAuditReport",
    "AcademicIntegrityMode",
    "AssetKind",
    "AuditCategory",
    "AuditIssue",
    "AuditPillar",
    "AuditSeverity",
    "AuditSummary",
    "AutoFixPatch",
    "CleanroomReceipt",
    "CrossRefNode",
    "DataTableSource",
    "EvidenceAnchor",
    "LocationAnchor",
    "ManuscriptAssetRef",
    "ManuscriptIR",
    "ManuscriptSnapshot",
    "MathRegion",
    "PromiseDiffLink",
    "PromiseDiffStatus",
    "PromiseDiffTarget",
    "PromiseTargetKind",
    "RebuttalAuditSummary",
    "RebuttalBudgetState",
    "RebuttalMatrix",
    "RebuttalPlatform",
    "RebuttalStrategy",
    "ReviewPoint",
    "ReviewPointStatus",
    "ReviewSeverity",
    "SectionNode",
    "SharedConcernCluster",
    "TableCellSpec",
    "TableColumnSpec",
    "TableFootnote",
    "TableRowSpec",
    "TableSpec",
    "TodoPlaceholder",
    "VenuePresetId",
]
