"""FastAPI router for Interactive Learning Lab 2.0 (`/api/lab/*`, ADR-LAB-2.0).

Security invariant: NEVER imports or delegates to backend `SandboxService` or
`RestrictedSubprocessBackend`. All arbitrary Python execution occurs inside the
client browser's opaque-origin Pyodide Worker.
"""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from deeptutor.api.contracts.responses.lab import (
    CreateLabSnapshotRequest,
    CreateLabSnapshotResponse,
    DeleteLabSnapshotResponse,
    GetLabSnapshotResponse,
    LabRuntimeStatusResponse,
    ListLabSnapshotsResponse,
    VerifyLabEquationRequest,
    VerifyLabEquationResponse,
    VerifyLabStepsRequest,
    VerifyLabStepsResponse,
)

router = APIRouter()


def _caller_key(request: Request) -> str:
    user = getattr(request.state, "user", None)
    if user is not None:
        uid = getattr(user, "id", None) or getattr(user, "user_id", None)
        if uid:
            return f"user:{uid}"
    client = request.client.host if request.client else "local"
    return f"ip:{client}"


@router.post("/snapshots", response_model=CreateLabSnapshotResponse)
async def create_lab_snapshot_endpoint(
    payload: CreateLabSnapshotRequest,
) -> CreateLabSnapshotResponse:
    from deeptutor.services.lab.snapshots import LabSnapshotError, create_lab_snapshot

    try:
        res = await asyncio.to_thread(
            create_lab_snapshot,
            mode=payload.mode,
            title=payload.title,
            origin=payload.origin.model_dump(exclude_none=True),
            state_json=payload.state_json,
            summary_metrics=[m.model_dump(exclude_none=True) for m in payload.summary_metrics],
            stdout_excerpt=payload.stdout_excerpt,
            svg_preview=payload.svg_preview,
        )
        return CreateLabSnapshotResponse(**res)
    except LabSnapshotError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/snapshots", response_model=ListLabSnapshotsResponse)
async def list_lab_snapshots_endpoint(
    mode: Literal["math", "reactive", "pyodide"] | None = Query(default=None),
    limit: int = Query(default=40, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ListLabSnapshotsResponse:
    from deeptutor.services.lab.snapshots import LabSnapshotError, list_lab_snapshots

    try:
        res = await asyncio.to_thread(
            list_lab_snapshots,
            mode=mode,
            limit=limit,
            offset=offset,
        )
        return ListLabSnapshotsResponse(**res)
    except LabSnapshotError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/snapshots/{snapshot_id}", response_model=GetLabSnapshotResponse)
async def get_lab_snapshot_endpoint(snapshot_id: str) -> GetLabSnapshotResponse:
    from deeptutor.services.lab.snapshots import LabSnapshotError, get_lab_snapshot

    try:
        res = await asyncio.to_thread(get_lab_snapshot, snapshot_id)
        return GetLabSnapshotResponse(**res)
    except LabSnapshotError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.delete("/snapshots/{snapshot_id}", response_model=DeleteLabSnapshotResponse)
async def delete_lab_snapshot_endpoint(snapshot_id: str) -> DeleteLabSnapshotResponse:
    from deeptutor.services.lab.snapshots import LabSnapshotError, delete_lab_snapshot

    try:
        res = await asyncio.to_thread(delete_lab_snapshot, snapshot_id)
        return DeleteLabSnapshotResponse(**res)
    except LabSnapshotError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/verify-equation", response_model=VerifyLabEquationResponse)
async def verify_lab_equation_endpoint(
    payload: VerifyLabEquationRequest,
    request: Request,
) -> VerifyLabEquationResponse:
    from deeptutor.services.lab.verifier import LabVerificationError, verify_lab_equation

    try:
        res = await verify_lab_equation(
            payload.expr_a,
            payload.expr_b,
            user_key=_caller_key(request),
        )
        return VerifyLabEquationResponse(**res)
    except LabVerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/verify-steps", response_model=VerifyLabStepsResponse)
async def verify_lab_steps_endpoint(
    payload: VerifyLabStepsRequest,
    request: Request,
) -> VerifyLabStepsResponse:
    from deeptutor.services.lab.verifier import LabVerificationError, verify_lab_steps

    try:
        res = await verify_lab_steps(
            payload.steps_text,
            expected_answer=payload.expected_answer,
            question=payload.question,
            language=payload.language,
            user_key=_caller_key(request),
        )
        return VerifyLabStepsResponse(**res)
    except LabVerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/runtime-status", response_model=LabRuntimeStatusResponse)
def get_lab_runtime_status_endpoint() -> LabRuntimeStatusResponse:
    from deeptutor.services.lab.verifier import get_lab_runtime_status

    res = get_lab_runtime_status()
    return LabRuntimeStatusResponse(**res)
