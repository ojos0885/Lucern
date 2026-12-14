"""First-run model setup and sample-workbook flashcards."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.services.onboarding.readiness import is_llm_configured as _is_llm_configured
from deeptutor.services.onboarding.zero_key_onboarding import (
    detect_smart_paste,
    get_hosted_trial_config,
    get_zero_key_readiness,
    translate_connection_error,
)
from deeptutor.services.session import get_sqlite_session_store

router = APIRouter()


class SmartPasteRequest(BaseModel):
    raw_text: str = Field(..., min_length=1, max_length=8000)


class ErrorTranslateRequest(BaseModel):
    status_code: int | None = None
    raw_error: str = Field(default="", max_length=2000)
    language: str = Field(default="zh", max_length=16)


class WebAiStageReplyRequest(BaseModel):
    reply_text: str = Field(..., min_length=4, max_length=24000)
    source_title: str = Field(default="", max_length=160)
    material_id: str = Field(default="", max_length=120)
    page: int | None = Field(default=None, ge=1)


_BAND_SAMPLE_PACK_ORDER: dict[str, tuple[str, ...]] = {
    "foundational": ("stem_math", "humanities_reading", "exam_cert"),
    "undergrad_exam": ("exam_cert", "stem_math", "humanities_reading"),
    "research_pro": ("humanities_reading", "stem_math", "exam_cert"),
}


def _cognitive_profile_hydration() -> tuple[dict[str, Any], str]:
    from deeptutor.services.settings.cognitive_profile import (
        WorkspaceLearningOverride,
        get_account_learning_profile,
        get_workspace_learning_override,
        resolve_effective_learning_profile,
    )

    account = get_account_learning_profile()
    try:
        workspace = get_workspace_learning_override()
    except Exception:
        workspace = WorkspaceLearningOverride()
    effective = resolve_effective_learning_profile(
        account=account,
        workspace_override=workspace,
    )
    summary = {
        "initialized": effective.initialized,
        "cognitive_band": effective.cognitive_band,
        "sub_band": effective.sub_band,
        "ui_surface_preset": effective.ui_surface_preset,
        "show_all_pro_tools": effective.show_all_pro_tools,
        "focus_spoiler_lock": effective.focus_spoiler_lock,
        "auto_adapt_mastery": effective.auto_adapt_mastery,
        "preferred_name": effective.preferred_name,
        "use_name_in_tutor": effective.use_name_in_tutor,
        "study_goal": effective.study_goal,
        "local_avatar": effective.local_avatar,
        "source_scope": effective.source_scope,
        "has_workspace_override": effective.has_workspace_override,
    }
    return summary, effective.cognitive_band


def _order_sample_packs_by_band(packs: list[str], cognitive_band: str) -> list[str]:
    preferred = _BAND_SAMPLE_PACK_ORDER.get(
        cognitive_band, _BAND_SAMPLE_PACK_ORDER["undergrad_exam"]
    )
    rank = {pack_id: idx for idx, pack_id in enumerate(preferred)}
    return sorted(packs, key=lambda pack_id: rank.get(pack_id, len(preferred)))


@router.get(
    "/readiness",
    response_model=settings_responses.OnboardingReadinessResponse,
    response_model_exclude_unset=True,
)
async def onboarding_readiness(probe_local: bool = Query(default=False)):
    """Return available model setup options and the local hardware recommendation."""
    llm_ok = await asyncio.to_thread(_is_llm_configured)
    payload = dict(
        await asyncio.to_thread(
            get_zero_key_readiness, llm_configured=llm_ok, probe_local=probe_local
        )
    )
    summary, band = await asyncio.to_thread(_cognitive_profile_hydration)
    payload["cognitive_profile"] = summary
    if isinstance(payload.get("sample_packs"), list):
        payload["sample_packs"] = _order_sample_packs_by_band(
            list(payload["sample_packs"]), band
        )
    return payload


@router.post(
    "/trial/activate",
    response_model=settings_responses.ActivateHostedTrialResponse,
    response_model_exclude_unset=True,
)
async def activate_hosted_trial():
    """Activate server-configured hosted trial relay without exposing relay credentials to the browser."""
    from deeptutor.api.routers.settings_domains.catalog import _runtime_catalog_write
    from deeptutor.api.routers.settings_domains.common import (
        _require_settings_admin,
        get_model_catalog_service,
    )
    from deeptutor.services.settings.provider_edit import merge_provider_edit

    def _activate_sync():
        _require_settings_admin()
        cfg = get_hosted_trial_config()
        if not cfg:
            raise HTTPException(
                status_code=503,
                detail="Hosted trial relay is not configured on this instance.",
            )

        service = get_model_catalog_service()
        current = service.load()
        trial_profile = {
            "id": "lucern-hosted-trial",
            "name": f"{cfg['label']} ({cfg['quota_limit']} turns)",
            "binding": cfg["binding"],
            "provider": cfg["binding"],
            "base_url": cfg["base_url"],
            "api_key": cfg["api_key"],
            "api_version": "",
            "models": [
                {
                    "id": "lucern-trial-model",
                    "name": cfg["model"],
                    "model": cfg["model"],
                }
            ],
        }
        try:
            proposed = merge_provider_edit(
                current,
                "llm",
                trial_profile,
                active_model_id="lucern-trial-model",
                activate=True,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        with _runtime_catalog_write():
            service.apply(proposed)
        return {
            "ok": True,
            "provider_label": cfg["label"],
            "model": cfg["model"],
            "quota_limit": cfg["quota_limit"],
        }

    return await asyncio.to_thread(_activate_sync)


@router.post(
    "/smart-paste",
    response_model=settings_responses.OnboardingSmartPasteResponse,
    response_model_exclude_unset=True,
)
def onboarding_smart_paste(payload: SmartPasteRequest):
    """Extract API key + provider guess from pasted key, `.env`, or `curl` snippet."""
    return detect_smart_paste(payload.raw_text)


@router.post(
    "/translate-error",
    response_model=settings_responses.OnboardingTranslateErrorResponse,
    response_model_exclude_unset=True,
)
def onboarding_translate_error(payload: ErrorTranslateRequest):
    """Translate raw HTTP/network errors into calm beginner-friendly recovery guidance."""
    return translate_connection_error(payload.status_code, payload.raw_error, language=payload.language)


@router.post(
    "/web-ai-bridge/stage-reply",
    response_model=settings_responses.OnboardingWebAiStageReplyResponse,
    response_model_exclude_unset=True,
)
async def onboarding_web_ai_stage_reply(payload: WebAiStageReplyRequest):
    """Stage flashcards from a pasted sample-workbook reply in the learner's inbox."""
    from deeptutor.multi_user.learning_access import (
        assert_learning_material,
        assert_learning_surface,
    )
    from deeptutor.services.onboarding.zero_key_onboarding import parse_web_ai_reply_with_meta

    assert_learning_surface("practice")
    assert_learning_material(payload.material_id.strip())
    parsed = parse_web_ai_reply_with_meta(
        payload.reply_text,
        source_title=payload.source_title,
        page=payload.page,
    )
    cards = parsed["cards"]
    if not cards:
        return {
            "staged_count": 0,
            "cards": [],
            "unparsed_count": parsed["unparsed_count"],
            "unparsed_lines": parsed["unparsed_lines"],
        }

    db_path = Path(get_sqlite_session_store().db_path)

    def _stage_all() -> list[dict[str, Any]]:
        from deeptutor.services.practice.card_inbox import stage_card_to_inbox

        staged: list[dict[str, Any]] = []
        for card in cards:
            row = stage_card_to_inbox(
                db_path,
                question=card["question"],
                correct_answer=card["answer"],
                explanation=card["citation"] or "Web-AI Clipboard Bridge",
                source_kind="web_ai_bridge",
                material_id=payload.material_id.strip(),
                material_title=payload.source_title.strip(),
                locator=int(payload.page or 0),
            )
            staged.append(row)
        return staged

    staged_rows = await asyncio.to_thread(_stage_all)
    return {
        "staged_count": len(staged_rows),
        "cards": staged_rows,
        "unparsed_count": parsed["unparsed_count"],
        "unparsed_lines": parsed["unparsed_lines"],
    }
