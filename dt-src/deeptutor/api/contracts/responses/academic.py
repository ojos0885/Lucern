"""Response fields serialized by the academic API."""

from __future__ import annotations

from . import ResponsePayload


class PostCowriterPreExportAuditResponseCitationCheck(ResponsePayload):
    cited_pages: list[int]
    local_index_checked: bool
    unverified_pages: list[int]
    verified_pages: list[int]


class PostCowriterPreExportAuditResponseFormulaCheckFallbacksItem(ResponsePayload):
    index: int | float
    latex: str
    reason: str


class PostCowriterPreExportAuditResponseFormulaCheck(ResponsePayload):
    fallback_count: int
    fallbacks: list[PostCowriterPreExportAuditResponseFormulaCheckFallbacksItem]
    native_omml_ok: int
    total_formulas: int


class PostCowriterPreExportAuditResponse(ResponsePayload):
    citation_check: PostCowriterPreExportAuditResponseCitationCheck
    export_ready: bool
    formula_check: PostCowriterPreExportAuditResponseFormulaCheck
    synergy_id: str
