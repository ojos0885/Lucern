"""Shared settings services and models."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import HTTPException, Response, status
from pydantic import BaseModel

from deeptutor.multi_user.context import get_current_user
from deeptutor.services.config import get_model_catalog_service, get_runtime_settings_service
from deeptutor.services.config.settings_draft import get_settings_draft_service
from deeptutor.services.path_service import get_path_service
from deeptutor.services.settings.interface_settings import DEFAULT_UI_SETTINGS as INTERFACE_DEFAULTS
from deeptutor.services.settings.interface_settings import (
    migrate_ui_theme,
    resolve_display_settings,
    resolve_languages,
    sanitize_enabled_tools,
)
from deeptutor.tools.builtin import USER_TOGGLEABLE_TOOL_NAMES

logger = logging.getLogger(__name__)


def _settings_file():
    return get_path_service().get_settings_file("interface")


DEFAULT_SIDEBAR_NAV_ORDER = {
    "start": ["/", "/history", "/knowledge-bases", "/notebooks"],
    "learnResearch": ["/question", "/solver", "/research", "/co_writer"],
}


DEFAULT_UI_SETTINGS = {
    # theme / language / response_language come from the module that owns
    # interface.json, so the two readers of that file can't drift on what a
    # fresh install defaults to.
    **INTERFACE_DEFAULTS,
    "sidebar_description": "Lucern · 澄灯",
    "sidebar_nav_order": DEFAULT_SIDEBAR_NAV_ORDER,
    # User-toggleable chat tools. Default = all on; the /settings/tools page
    # is the single switchboard. Removed names (e.g. tools that ship later
    # and the user hasn't seen yet) are ignored on read; missing names from a
    # legacy file fall back to the default (all on).
    "enabled_optional_tools": list(USER_TOGGLEABLE_TOOL_NAMES),
    # When true, chat auto-plays each assistant reply via TTS. Per-user UI
    # preference (not catalog); the chat surface also keeps a per-session
    # override on top of this global default.
    "voice_autoplay": False,
    # When true, TTS verbalizes LaTeX into spoken math. When false, formulas
    # are unwrapped from $ / $$ only. Default true (matches INTERFACE_DEFAULTS).
    "voice_math_speak": True,
    # Seconds the chat UI waits for any turn event before declaring the
    # connection timed out. Bumped from 60 → 180 so slow tools (image/video
    # generation) don't trip it; user-adjustable in Settings > Network.
    "chat_response_timeout": 180,
}


class CatalogPayload(BaseModel):
    catalog: dict[str, Any]


def load_ui_settings() -> dict[str, Any]:
    settings_file = _settings_file()
    if settings_file.exists():
        try:
            with open(settings_file, encoding="utf-8") as handle:
                saved = migrate_ui_theme(json.load(handle))
                # resolve_languages owns the legacy migration (a file predating
                # the UI/response split inherits its one language into both).
                merged = {
                    **DEFAULT_UI_SETTINGS,
                    **saved,
                    **resolve_languages(saved),
                    **resolve_display_settings(saved),
                }
                # Filter persisted enabled_optional_tools to current
                # toggleable set so retired tool names can't leak into
                # the per-turn payload.
                merged["enabled_optional_tools"] = sanitize_enabled_tools(
                    merged.get("enabled_optional_tools")
                )
                return merged
        except Exception:
            pass
    defaults = DEFAULT_UI_SETTINGS.copy()
    defaults["enabled_optional_tools"] = sanitize_enabled_tools(None)
    return defaults


def private_draft_response(response: Response) -> None:
    """Draft extensions are visible only to their owner during the apply flow."""
    response.headers["Cache-Control"] = "no-store"


def _require_settings_admin() -> None:
    if not get_current_user().is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Model configuration is managed by an administrator.",
        )


__all__ = [
    "_require_settings_admin",
    "_settings_file",
    "get_current_user",
    "get_model_catalog_service",
    "get_runtime_settings_service",
    "get_settings_draft_service",
    "load_ui_settings",
]
