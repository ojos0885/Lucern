"""Response models for Academic Rigor Tier 2 endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from deeptutor.core.academic_contracts import (
    AuditIssue,
    ManuscriptSnapshot,
    RebuttalMatrix,
)

from . import ResponsePayload


class PreFlightPresetsResponse(ResponsePayload):
    presets: list[dict[str, Any]]


class LocalAuthorProfileResponse(ResponsePayload):
    author_names: list[str]
    affiliations: list[str]
    lab_and_city_terms: list[str]
    emails_and_domains: list[str]
    repo_prefixes: list[str]
    grant_ids: list[str]
    custom_keywords: list[str]


class NotationTableResponse(ResponsePayload):
    format: str
    rendered: str
    table_spec: dict[str, Any]


class EquationDependencyDAGResponse(ResponsePayload):
    schema_version: int
    material_id: str
    revision: int
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]


class ManuscriptSnapshotsListResponse(ResponsePayload):
    doc_id: str
    snapshots: list[ManuscriptSnapshot]


class ManuscriptSnapshotResponse(ResponsePayload):
    snapshot: ManuscriptSnapshot


class RebuttalWorkspaceResponse(ResponsePayload):
    matrix: RebuttalMatrix
    issues: list[AuditIssue] = Field(default_factory=list)


class RebuttalEvidenceSearchResponse(ResponsePayload):
    query: str
    results: list[dict[str, Any]]
