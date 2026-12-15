"""SocraticDrill HTTP endpoints mounted under ``/api/reading`` (M2-02)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter

from deeptutor.api.contracts.responses import reading as reading_responses
from deeptutor.multi_user.learning_access import assert_learning_material
from deeptutor.reading.socratic_drill import SocraticDrillService
from deeptutor.reading.socratic_drill_models import (
    DrillAnswerRequest,
    DrillOptInMemoryRequest,
    StartDrillRequest,
)

router = APIRouter()


def _reading():
    from deeptutor.api.routers import reading as reading_mod

    return reading_mod


def _service() -> SocraticDrillService:
    return SocraticDrillService()


@router.post(
    "/materials/{material_id}/socratic-drills",
    response_model=reading_responses.SocraticDrillPublicViewResponse,
)
async def start_socratic_drill_endpoint(
    material_id: str,
    payload: StartDrillRequest,
) -> dict[str, Any]:
    reading_mod = _reading()
    try:
        assert_learning_material(material_id)
        view = await _service().start_drill(
            material_id,
            page_from=payload.page_from,
            page_to=payload.page_to,
            language=payload.language,
            session_id=payload.session_id,
        )
        return view.model_dump()
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.get(
    "/socratic-drills/{drill_id}",
    response_model=reading_responses.SocraticDrillPublicViewResponse,
)
async def get_socratic_drill_endpoint(drill_id: str) -> dict[str, Any]:
    reading_mod = _reading()
    try:
        svc = _service()
        material_id = await asyncio.to_thread(svc.get_drill_material_id, drill_id)
        assert_learning_material(material_id)
        view = await asyncio.to_thread(svc.get_drill, drill_id)
        return view.model_dump()
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/socratic-drills/{drill_id}/answer",
    response_model=reading_responses.DrillAnswerEndpointResponse,
)
async def submit_socratic_drill_answer_endpoint(
    drill_id: str,
    payload: DrillAnswerRequest,
) -> dict[str, Any]:
    reading_mod = _reading()
    try:
        svc = _service()
        material_id = await asyncio.to_thread(svc.get_drill_material_id, drill_id)
        assert_learning_material(material_id)
        resp = await svc.submit_answer(
            drill_id,
            item_id=payload.item_id,
            answer_text=payload.answer_text,
            input_mode=payload.input_mode,
        )
        return resp.model_dump()
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/socratic-drills/{drill_id}/opt-in-memory",
    response_model=reading_responses.DrillOptInMemoryEndpointResponse,
)
async def opt_in_socratic_drill_memory_endpoint(
    drill_id: str,
    payload: DrillOptInMemoryRequest,
) -> dict[str, Any]:
    reading_mod = _reading()
    try:
        svc = _service()
        material_id = await asyncio.to_thread(svc.get_drill_material_id, drill_id)
        assert_learning_material(material_id)
        if payload.practice_today_variant:
            from deeptutor.multi_user.learning_access import assigned_reading_material_ids

            resp = await svc.opt_in_memory_and_practice_today(
                drill_id,
                item_ids=payload.item_ids,
                practice_today_variant=True,
                allowed_material_ids=assigned_reading_material_ids(),
            )
        else:
            resp = await asyncio.to_thread(
                svc.opt_in_memory,
                drill_id,
                item_ids=payload.item_ids,
            )
        return resp.model_dump()
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc
