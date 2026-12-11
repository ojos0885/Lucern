"""Strictly typed OpenAPI response & request contracts for `/api/lab/*` (ADR-LAB-2.0).

Zero `dict[str, Any]` / zero `additionalProperties: True` so all 7 Lab routes pass
`test_openapi_contract_ratchets.py` quality checks with full TS contract generation.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictLabModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LabOriginModel(StrictLabModel):
    source: str = "direct"
    workspaceId: str | None = None
    materialId: str | None = None
    materialTitle: str | None = None
    locator: int | None = None
    sessionId: str | None = None
    entryId: int | None = None
    noteDocId: str | None = None
    conceptHint: str | None = None


class LabSummaryMetricModel(StrictLabModel):
    label: str
    value: str
    unit: str | None = None


class CreateLabSnapshotRequest(StrictLabModel):
    mode: Literal["math", "reactive", "pyodide"]
    title: str = Field(..., min_length=1, max_length=160)
    origin: LabOriginModel = Field(default_factory=LabOriginModel)
    state_json: str = Field(..., min_length=2)
    summary_metrics: list[LabSummaryMetricModel] = Field(default_factory=list)
    stdout_excerpt: str = ""
    svg_preview: str = ""


class CreateLabSnapshotResponse(StrictLabModel):
    snapshot_id: str
    mode: Literal["math", "reactive", "pyodide"]
    title: str
    created_at: float
    fingerprint_sha256: str
    replay_url: str


class LabSnapshotSummaryItem(StrictLabModel):
    snapshot_id: str
    mode: Literal["math", "reactive", "pyodide"]
    title: str
    summary_metrics: list[LabSummaryMetricModel]
    fingerprint_sha256: str
    created_at: float
    replay_url: str


class ListLabSnapshotsResponse(StrictLabModel):
    items: list[LabSnapshotSummaryItem]
    total: int


class GetLabSnapshotResponse(StrictLabModel):
    snapshot_id: str
    schema_version: Literal["lucern.lab_snapshot/v1"]
    mode: Literal["math", "reactive", "pyodide"]
    title: str
    origin: LabOriginModel
    state_json: str
    summary_metrics: list[LabSummaryMetricModel]
    stdout_excerpt: str
    svg_preview: str
    fingerprint_sha256: str
    created_at: float
    backlink_count: int


class DeleteLabSnapshotResponse(StrictLabModel):
    deleted: bool
    snapshot_id: str


class VerifyLabEquationRequest(StrictLabModel):
    expr_a: str = Field(..., min_length=1, max_length=220)
    expr_b: str = Field(..., min_length=1, max_length=220)


class VerifyLabEquationResponse(StrictLabModel):
    equivalent: bool | None
    reason: str
    normalized_a: str
    normalized_b: str


class VerifyLabStepsRequest(StrictLabModel):
    steps_text: str = Field(..., min_length=1, max_length=4000)
    expected_answer: str = Field(default="", max_length=220)
    question: str = Field(default="", max_length=1000)
    language: str = Field(default="zh", max_length=16)


class LabStepVerdictItem(StrictLabModel):
    index: int
    text: str
    status: str
    hint: str


class VerifyLabStepsResponse(StrictLabModel):
    steps: list[LabStepVerdictItem]
    earliest_error_step: int | None
    error_category: str
    socratic_followup: str
    all_valid: bool
    verification_tier: str


class LabRuntimeStatusResponse(StrictLabModel):
    pressure_level: Literal["NORMAL", "PRESSURE", "CRITICAL", "SUSPENDED"]
    sympy_available: bool
    local_pyodide_hint: bool
