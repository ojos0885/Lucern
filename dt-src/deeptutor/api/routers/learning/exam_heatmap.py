"""Exam Heatmap & M0 Micro-Patch API routes (mounted under /api/mastery-paths/exam-heatmap)."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import exam_heatmap as eh_responses
from deeptutor.learning.stem_placement import load_m0_micro_pack
from deeptutor.runtime.resource_guard import get_resource_guard
from deeptutor.services.exam_heatmap.exam_weight_analyzer import render_exam_set_csv
from deeptutor.services.exam_heatmap.kc_mapper import map_question_to_kc
from deeptutor.services.exam_heatmap.roi_engine import compute_exam_overlay
from deeptutor.services.exam_heatmap.store import ExamHeatmapStore, ParseJobConflictError
from deeptutor.services.exam_heatmap.worker import get_exam_parse_worker

router = APIRouter()


class ExamSetMemberIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    material_id: str = Field(min_length=1, max_length=128)
    exam_year: int | None = Field(default=None, ge=1980, le=2100)
    paper_label: str = Field(default="", max_length=200)


class CreateExamSetRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=200)
    target_scope_kind: Literal["atlas_subject", "custom_path"] = "atlas_subject"
    target_scope_id: str = Field(min_length=1, max_length=128)
    kaoyan_track: Literal["M1", "M2", "M3"] | None = None
    members: list[ExamSetMemberIn] = Field(default_factory=list)

    @field_validator("kaoyan_track", mode="before")
    @classmethod
    def _norm_track(cls, value: Any) -> Any:
        if value is None:
            return None
        s = str(value).strip().upper()
        if not s:
            return None
        if s in {"MATH1", "M1"}:
            return "M1"
        if s in {"MATH2", "M2"}:
            return "M2"
        if s in {"MATH3", "M3"}:
            return "M3"
        return value


class StartExamParseRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    material_ids: list[str] | None = None
    allow_llm_disambig: bool = True
    use_offline_ocr_if_available: bool = True
    force_reparse: bool = False


class PatchExamEvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mapped_kc_id: str | None = Field(default=None, max_length=160)
    secondary_kc_ids: list[str] | None = None
    points: float | None = Field(default=None, gt=0.0, le=200.0)
    exam_year: int | None = Field(default=None, ge=1980, le=2100)
    is_archived: bool | None = None


def _normalize_track_param(track: str) -> Literal["M1", "M2", "M3"]:
    up = str(track or "M1").strip().upper()
    if up == "MATH1":
        return "M1"
    if up == "MATH2":
        return "M2"
    if up == "MATH3":
        return "M3"
    if up in {"M1", "M2", "M3"}:
        return up  # type: ignore[return-value]
    raise HTTPException(status_code=422, detail=f"Invalid track: {track!r}")


def _assert_materials_allowed(material_ids: list[str]) -> None:
    from deeptutor.multi_user.learning_access import assert_learning_material

    for mid in material_ids:
        try:
            assert_learning_material(mid)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc


def _create_set_sync(payload: CreateExamSetRequest) -> dict[str, Any]:
    _assert_materials_allowed([m.material_id for m in payload.members])
    if payload.target_scope_kind == "custom_path":
        from deeptutor.multi_user.learning_access import assert_learning_path_access

        try:
            assert_learning_path_access(payload.target_scope_id)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
    store = ExamHeatmapStore()
    return store.create_set(
        name=payload.name,
        target_scope_kind=payload.target_scope_kind,
        target_scope_id=payload.target_scope_id,
        kaoyan_track=payload.kaoyan_track,
        members=[m.model_dump() for m in payload.members],
    )


@router.post(
    "/sets",
    status_code=201,
    response_model=eh_responses.ExamPaperSetSummary,
    operation_id="create_exam_paper_set",
    openapi_extra={"x-contract-surface": "browser"},
)
async def create_exam_paper_set_endpoint(payload: CreateExamSetRequest):
    return await asyncio.to_thread(_create_set_sync, payload)


@router.get(
    "/sets",
    response_model=eh_responses.ExamPaperSetListResponse,
    operation_id="list_exam_paper_sets",
    openapi_extra={"x-contract-surface": "browser"},
)
async def list_exam_paper_sets_endpoint(
    scope_kind: str | None = Query(default=None, max_length=32),
    scope_id: str | None = Query(default=None, max_length=128),
):
    sets = await asyncio.to_thread(
        lambda: ExamHeatmapStore().list_sets(scope_kind=scope_kind, scope_id=scope_id)
    )
    return {"sets": sets}


def _start_parse_sync(set_id: str, payload: StartExamParseRequest) -> dict[str, Any]:
    store = ExamHeatmapStore()
    try:
        srow = store.get_set(set_id, scoped=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if srow is None:
        raise HTTPException(status_code=404, detail="Exam paper set not found")
    members = store.get_set_members(set_id)
    _assert_materials_allowed([m["material_id"] for m in members])
    worker = get_exam_parse_worker()
    try:
        return worker.enqueue_parse_job(
            set_id,
            store=store,
            material_ids=payload.material_ids,
            allow_llm_disambig=payload.allow_llm_disambig,
            use_offline_ocr_if_available=payload.use_offline_ocr_if_available,
            force_reparse=payload.force_reparse,
            run_async=True,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ParseJobConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "parse_job_already_running",
                "active_job_id": exc.active_job_id,
            },
        ) from exc


@router.post(
    "/sets/{set_id}/parse",
    status_code=202,
    response_model=eh_responses.StartExamSetParseResponse,
    operation_id="start_exam_set_parse",
    openapi_extra={"x-contract-surface": "browser"},
)
async def start_exam_set_parse_endpoint(set_id: str, payload: StartExamParseRequest):
    return await asyncio.to_thread(_start_parse_sync, set_id, payload)


def _get_job_sync(job_id: str) -> dict[str, Any]:
    try:
        job = ExamHeatmapStore().get_job(job_id, scoped=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if job is None:
        raise HTTPException(status_code=404, detail="Parse job not found")
    job["resource_guard_level"] = str(get_resource_guard().level)
    return job


@router.get(
    "/jobs/{job_id}",
    response_model=eh_responses.ExamParseJobStatusResponse,
    operation_id="get_exam_parse_job",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_exam_parse_job_endpoint(job_id: str):
    return await asyncio.to_thread(_get_job_sync, job_id)


def _resume_job_sync(job_id: str) -> dict[str, Any]:
    store = ExamHeatmapStore()
    try:
        existing = store.get_job(job_id, scoped=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if existing is None:
        raise HTTPException(status_code=404, detail="Parse job not found")
    members = store.get_set_members(existing["set_id"])
    _assert_materials_allowed([m["material_id"] for m in members])
    worker = get_exam_parse_worker()
    try:
        return worker.resume_job(job_id, store=store, run_async=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Parse job not found") from exc
    except ParseJobConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "parse_job_already_running",
                "active_job_id": exc.active_job_id,
            },
        ) from exc


@router.post(
    "/jobs/{job_id}/resume",
    response_model=eh_responses.StartExamSetParseResponse,
    operation_id="resume_exam_parse_job",
    openapi_extra={"x-contract-surface": "browser"},
)
async def resume_exam_parse_job_endpoint(job_id: str):
    return await asyncio.to_thread(_resume_job_sync, job_id)


def _cancel_job_sync(job_id: str) -> dict[str, Any]:
    try:
        job = get_exam_parse_worker().cancel_job(job_id, store=ExamHeatmapStore())
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if job is None:
        raise HTTPException(status_code=404, detail="Parse job not found")
    job["resource_guard_level"] = str(get_resource_guard().level)
    return job


@router.post(
    "/jobs/{job_id}/cancel",
    response_model=eh_responses.ExamParseJobStatusResponse,
    operation_id="cancel_exam_parse_job",
    openapi_extra={"x-contract-surface": "browser"},
)
async def cancel_exam_parse_job_endpoint(job_id: str):
    return await asyncio.to_thread(_cancel_job_sync, job_id)


def _get_inbox_sync(set_id: str, tier: str, limit: int, offset: int) -> dict[str, Any]:
    store = ExamHeatmapStore()
    try:
        srow = store.get_set(set_id, scoped=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if srow is None:
        raise HTTPException(status_code=404, detail="Exam paper set not found")
    tiers = tuple(t.strip() for t in str(tier or "low,medium").split(",") if t.strip())
    inbox = store.get_inbox(set_id, tiers=tiers, limit=limit, offset=offset, scoped=True)
    for item in inbox["items"]:
        mapped = map_question_to_kc(
            item.get("quote_snippet") or "",
            scope_kind=srow["target_scope_kind"],
            scope_id=srow["target_scope_id"],
            allow_llm_disambig=False,
        )
        item["top_candidates"] = mapped.get("top_candidates") or []
    return inbox


@router.get(
    "/sets/{set_id}/inbox",
    response_model=eh_responses.ExamSetInboxResponse,
    operation_id="get_exam_set_inbox",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_exam_set_inbox_endpoint(
    set_id: str,
    tier: str = Query(default="low,medium", max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    return await asyncio.to_thread(_get_inbox_sync, set_id, tier, limit, offset)


def _export_set_csv_sync(set_id: str) -> tuple[str, bytes]:
    store = ExamHeatmapStore()
    try:
        summary = store.get_set_summary(set_id, scoped=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if summary is None:
        raise HTTPException(status_code=404, detail="Exam paper set not found")
    evidence_rows = store.list_all_set_evidence(set_id)
    ocr_pages = store.get_ocr_needed_pages_for_set(set_id)
    members = store.get_set_members(set_id)
    kc_name_map: dict[str, str] = {}
    try:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        reg = get_atlas_registry()
        for ev in evidence_rows:
            kid = str(ev.get("mapped_kc_id") or "").strip()
            if kid and kid not in kc_name_map:
                spec = reg.get_kc_or_none(kid)
                if spec is not None and spec.name_zh:
                    kc_name_map[kid] = str(spec.name_zh)
    except Exception:
        pass
    csv_bytes = render_exam_set_csv(
        summary,
        evidence_rows,
        ocr_pages,
        members=members,
        kc_name_map=kc_name_map,
    )
    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", str(set_id)).strip("_") or "exam_set"
    return f"exam-set-{safe_id}.csv", csv_bytes


@router.get(
    "/sets/{set_id}/export.csv",
    response_class=WireResponse,
    responses=media_response("text/csv; charset=utf-8"),
    operation_id="export_exam_set_csv",
)
async def export_exam_set_csv_endpoint(set_id: str):
    filename, csv_bytes = await asyncio.to_thread(_export_set_csv_sync, set_id)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _patch_evidence_sync(evidence_id: str, payload: PatchExamEvidenceRequest) -> dict[str, Any]:
    store = ExamHeatmapStore()
    try:
        existing = store.get_evidence(evidence_id, scoped=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if existing is None:
        raise HTTPException(status_code=404, detail="Exam evidence not found")
    _assert_materials_allowed([existing["source_doc_id"]])
    try:
        updated = store.patch_evidence(
            evidence_id,
            mapped_kc_id=payload.mapped_kc_id,
            secondary_kc_ids=payload.secondary_kc_ids,
            points=payload.points,
            exam_year=payload.exam_year,
            is_archived=payload.is_archived,
            scoped=True,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Exam evidence not found")
    return updated


@router.patch(
    "/evidence/{evidence_id}",
    response_model=eh_responses.PatchExamEvidenceResponse,
    operation_id="patch_exam_evidence",
    openapi_extra={"x-contract-surface": "browser"},
)
async def patch_exam_evidence_endpoint(evidence_id: str, payload: PatchExamEvidenceRequest):
    return await asyncio.to_thread(_patch_evidence_sync, evidence_id, payload)


def _get_overlay_sync(
    *,
    scope_kind: str,
    scope_id: str,
    path_id: str | None,
    track: Literal["M1", "M2", "M3"],
    set_id: str | None,
    mode: Literal["official_only", "user_set_only", "blended"],
    alpha_official: float,
) -> dict[str, Any]:
    if path_id:
        from deeptutor.multi_user.learning_access import assert_learning_path_access

        try:
            assert_learning_path_access(path_id)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
    if set_id:
        store = ExamHeatmapStore()
        try:
            s_summary = store.get_set_summary(set_id, scoped=True)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if s_summary is None:
            raise HTTPException(status_code=404, detail="Exam paper set not found")
    try:
        return compute_exam_overlay(
            scope_kind=scope_kind,
            scope_id=scope_id,
            path_id=path_id,
            track=track,
            set_id=set_id,
            mode=mode,
            alpha_official=alpha_official,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get(
    "/overlay",
    response_model=eh_responses.ExamHeatmapOverlayResponse,
    operation_id="get_exam_heatmap_overlay",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_exam_heatmap_overlay_endpoint(
    scope_kind: Literal["atlas_subject", "custom_path"] = Query(default="atlas_subject"),
    scope_id: str = Query(default="u_calc", min_length=1, max_length=128),
    path_id: str | None = Query(default=None, max_length=128),
    track: str = Query(default="M1", max_length=16),
    set_id: str | None = Query(default=None, max_length=128),
    mode: Literal["official_only", "user_set_only", "blended"] = Query(default="blended"),
    alpha_official: float = Query(default=0.65, ge=0.0, le=1.0),
):
    clean_track = _normalize_track_param(track)
    return await asyncio.to_thread(
        _get_overlay_sync,
        scope_kind=scope_kind,
        scope_id=scope_id,
        path_id=path_id,
        track=clean_track,
        set_id=set_id,
        mode=mode,
        alpha_official=alpha_official,
    )


@router.get(
    "/m0-pack",
    response_model=eh_responses.M0MicroPatchPackResponse,
    operation_id="get_m0_micro_pack",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_m0_micro_pack_endpoint(
    subject_id: str = Query(default="u_calc", min_length=1, max_length=64),
):
    pack = await asyncio.to_thread(load_m0_micro_pack, subject_id)
    if pack is None:
        raise HTTPException(status_code=404, detail=f"No M0 micro-patch pack for subject {subject_id!r}")
    return pack
