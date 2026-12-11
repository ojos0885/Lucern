"""Response fields serialized by the memory API."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from deeptutor.services.memory.store import DocOverview

from . import ResponsePayload


class GetOverviewResponse(ResponsePayload):
    backups: list[str]
    docs: list[DocOverview]


class ResolveEntryResponse(ResponsePayload):
    entry_id: str
    key: str = None
    layer: str


class ListBackupsResponseBackupsItem(ResponsePayload):
    files: list[str] = None
    name: str = None


class ListBackupsResponse(ResponsePayload):
    backups: list[ListBackupsResponseBackupsItem] = None


class GetDocResponse(ResponsePayload):
    content: str
    key: str
    layer: str


class PutDocResponse(ResponsePayload):
    key: str
    layer: str
    saved: bool


class CreateDocEntryResponse(ResponsePayload):
    entry: dict[str, str]
    key: str
    layer: str


class UpdateDocEntryResponse(ResponsePayload):
    entry: dict[str, str] | None
    key: str
    layer: str


class DeleteEntryResponse(ResponsePayload):
    deleted: str
    key: str
    layer: str


class ResetDocResponse(ResponsePayload):
    key: str
    layer: str
    removed_doc: bool
    removed_meta: bool
    reset: bool


class StartRunResponseParams(ResponsePayload):
    language: str = None


class StartRunResponse(ResponsePayload):
    ended_at: str | None
    error: str | None
    event_count: int
    id: str
    key: str
    language: str
    layer: str
    mode: str = None
    params: StartRunResponseParams = None
    started_at: str
    status: str = None
    undo_count: int


class GetRunResponse(ResponsePayload):
    ended_at: str = None
    event_count: int = None
    id: str = None
    key: str = None
    language: str = None
    layer: str = None
    mode: str = None
    params: StartRunResponseParams = None
    started_at: str = None
    status: str = None
    undo_count: int = None


class CancelRunResponse(ResponsePayload):
    cancelled: bool
    run_id: str


class UndoRunEditResponse(ResponsePayload):
    run_id: str
    undo_count: int
    undone: bool


class ListRunsResponse(ResponsePayload):
    runs: list[StartRunResponse]


class GetDocLinesResponseLinesItem(ResponsePayload):
    entry_id: str | None = None
    kind: str = None
    number: int = None
    section: str | None = None
    text: str = None


class GetDocLinesResponse(ResponsePayload):
    key: str
    layer: str
    lines: list[GetDocLinesResponseLinesItem] = None


class GetMemorySettingsEndpointResponseAudit(ResponsePayload):
    l2_budget: int = None
    l3_budget: int = None


class GetMemorySettingsEndpointResponseChunking(ResponsePayload):
    boundary: str = None
    max_chunk_chars: int = None
    min_chunk_chars: int = None
    overlap_ratio: int | float = None


class GetMemorySettingsEndpointResponseDedup(ResponsePayload):
    auto_after_update: bool = None
    iterations: int = None


class GetMemorySettingsEndpointResponseMerge(ResponsePayload):
    auto_after_audit: bool = None
    auto_after_dedup: bool = None
    auto_after_update: bool = None


class GetMemorySettingsEndpointResponseReference(ResponsePayload):
    drop_invalid_refs: bool = None
    enforce_required: bool = None


class GetMemorySettingsEndpointResponse(ResponsePayload):
    audit: GetMemorySettingsEndpointResponseAudit = None
    chunking: GetMemorySettingsEndpointResponseChunking = None
    dedup: GetMemorySettingsEndpointResponseDedup = None
    merge: GetMemorySettingsEndpointResponseMerge = None
    reference: GetMemorySettingsEndpointResponseReference = None
    update: GetMemorySettingsEndpointResponseAudit = None


PutMemorySettingsResponse = GetMemorySettingsEndpointResponse


class ApplyDocOpsResponseResultsItem(ResponsePayload):
    detail: str
    entry_id: str | None
    status: Literal["applied"]


class ApplyDocOpsResponse(ResponsePayload):
    accepted: bool
    reason: str
    results: list[ApplyDocOpsResponseResultsItem] = None


class GetTraceResponseEventsItemPayload(ResponsePayload):
    text: str = None


class GetTraceResponseEventsItem(ResponsePayload):
    id: str = None
    kind: str = None
    payload: GetTraceResponseEventsItemPayload = None
    surface: str = None
    ts: str = None


class GetTraceResponse(ResponsePayload):
    events: list[GetTraceResponseEventsItem] = None
    limit: int
    offset: int
    surface: str


class ClearTraceResponse(ResponsePayload):
    removed_files: int
    surface: str


class ClearTraceDayResponse(ResponsePayload):
    day: str
    deleted: bool
    surface: str


class GetSnapshotResponseEntitiesItem(ResponsePayload):
    content: str
    fingerprint: str
    id: str
    label: str
    ts: str


class GetSnapshotResponsePendingChangesItem(ResponsePayload):
    entity_id: str
    kind: str = None
    label: str
    new_fingerprint: str | None
    prev_fingerprint: str | None
    ts: str


class GetSnapshotResponse(ResponsePayload):
    entities: list[GetSnapshotResponseEntitiesItem]
    last_refresh: str | None
    pending_changes: list[GetSnapshotResponsePendingChangesItem]
    surface: str


class RefreshSnapshotResponse(ResponsePayload):
    changes: list[GetSnapshotResponsePendingChangesItem]
    last_refresh: str | None
    surface: str


class GetChangesResponse(ResponsePayload):
    changes: list[GetSnapshotResponsePendingChangesItem]
    limit: int
    offset: int
    surface: str


class ClearSnapshotChangesResponse(ResponsePayload):
    cleared: bool
    surface: str


class GetTemporalCognitionResponseEdgesItem(ResponsePayload):
    concept_key: str
    concept_label: str
    edge_id: str
    evidence_ref: str
    invalid_at: str | None
    source_event_id: str | None
    summary: str
    superseded_by: str | None
    supersedes: str | None
    valid_from: str


class GetTemporalCognitionResponseStats(ResponsePayload):
    total_edges: int = None


class GetTemporalCognitionResponse(ResponsePayload):
    edges: list[GetTemporalCognitionResponseEdgesItem]
    stats: GetTemporalCognitionResponseStats


class PostTemporalCognitionResponse(ResponsePayload):
    paused: bool
    skipped: bool
    transitioned: bool


class GetMemoryRecordingResponse(ResponsePayload):
    paused: bool
    updated_at: str | None


class PutMemoryRecordingResponse(ResponsePayload):
    paused: bool
    updated_at: str


class GetMemoryBlindspotsResponseActiveItem(ResponsePayload):
    lapses: int
    material_match: bool
    overlap: int
    score: int
    source: str
    tag: str = None


class GetMemoryBlindspotsResponseMemoryAuditsItem(ResponsePayload):
    queued: bool


class GetMemoryBlindspotsResponse(ResponsePayload):
    active: list[GetMemoryBlindspotsResponseActiveItem]
    memory_audits: list[GetMemoryBlindspotsResponseMemoryAuditsItem]


class DismissMemoryBlindspotResponseDismissed(ResponsePayload):
    dismissed_at: int | float
    reason: str
    tag: str
    tag_key: str


class DismissMemoryBlindspotResponse(ResponsePayload):
    dismissed: DismissMemoryBlindspotResponseDismissed
    ok: bool


class RestoreMemoryBlindspotResponse(ResponsePayload):
    ok: bool
    restored: bool
    tag: str


class CoreMemoryCardResponse(ResponsePayload):
    schema_version: Literal[1] = 1
    language: Literal["zh", "en"] = "zh"
    subject_id: str = ""
    path_id: str = ""
    weak_spots: list[str] = Field(default_factory=list)
    recent_breakthrough: str = ""
    pace_preference: str = ""
    rendered_text: str = ""
    char_count: int = 0
    token_estimate: int = 0
    user_overridden: bool = False
    updated_at: str = ""
