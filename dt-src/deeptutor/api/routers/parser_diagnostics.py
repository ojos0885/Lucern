from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, Query

from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.services.diagnostics.local_doctor import run_local_doctor_self_heal_and_snapshot
from deeptutor.services.diagnostics.parser_diagnostics import detect_optional_parser_plugins
from deeptutor.services.session import get_sqlite_session_store

router = APIRouter()


def _db_path() -> Path:
    return Path(get_sqlite_session_store().db_path)


@router.get(
    "/parser-plugins",
    response_model=settings_responses.GetParserPluginsResponse,
    response_model_exclude_unset=True,
)
async def get_parser_plugins():
    """WP-P2.1 / SYN-33: Probe optional desktop high-precision parser plugins (Docling/MinerU/RapidOCR)."""
    return await asyncio.to_thread(detect_optional_parser_plugins)


@router.post(
    "/doctor/self-heal",
    response_model=settings_responses.PostDoctorSelfHealResponse,
    response_model_exclude_unset=True,
)
async def post_doctor_self_heal(apply_safe_heal: bool = Query(default=True)):
    """SYN-32: Execute safe local SQLite self-heal & emit zero-PII reproducible diagnostic snapshot."""
    return await asyncio.to_thread(
        run_local_doctor_self_heal_and_snapshot,
        _db_path(),
        apply_safe_heal=apply_safe_heal,
    )
