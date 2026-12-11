from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import settings as settings_router
from deeptutor.api.routers.settings_domains import common as settings_common
from deeptutor.api.routers.settings_domains import preferences as settings_preferences
from deeptutor.services.config.model_catalog import CATALOG_SECRET_MASK
from deeptutor.services.config.settings_draft import SettingsDraftService


class _FakeCatalogService:
    def __init__(self, catalog: dict[str, Any]) -> None:
        self.catalog = deepcopy(catalog)

    def load(self) -> dict[str, Any]:
        return deepcopy(self.catalog)


def _catalog(api_key: str) -> dict[str, Any]:
    return {
        "services": {
            "llm": {
                "active_profile_id": "p1",
                "profiles": [
                    {
                        "id": "p1",
                        "name": "Review profile",
                        "api_key": api_key,
                        "models": [],
                    }
                ],
            }
        }
    }


@pytest.mark.asyncio
async def test_saving_a_manual_draft_leaves_runtime_credentials_untouched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    live = _catalog("sk-live")
    catalog_service = _FakeCatalogService(live)
    draft_path = tmp_path / "settings_draft.json"
    draft_service = SettingsDraftService(path=draft_path)
    monkeypatch.setattr(settings_common, "get_model_catalog_service", lambda: catalog_service)
    monkeypatch.setattr(settings_common, "get_settings_draft_service", lambda: draft_service)
    guarded = []

    def guard() -> None:
        guarded.append(True)

    monkeypatch.setattr(settings_common, "_require_settings_admin", guard)
    payload = settings_preferences.SettingsDraftPayload(
        catalog=_catalog(CATALOG_SECRET_MASK),
        extensions={"memory": {"enabled": False}},
    )
    response = await settings_preferences.update_personal_settings(
        settings_preferences.SettingsUpdate(pending=payload)
    )

    assert guarded == [True]
    assert response["pending"]["extensions"] == payload.extensions
    assert (
        response["pending"]["catalog"]["services"]["llm"]["profiles"][0]["api_key"]
        == CATALOG_SECRET_MASK
    )
    assert (await settings_preferences.get_settings())["pending"] == response["pending"]
    assert draft_service.load()["catalog"] == live
    assert catalog_service.load() == live


def test_retired_preset_routes_cannot_change_a_parked_draft(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    draft_service = SettingsDraftService(path=tmp_path / "settings_draft.json")
    monkeypatch.setattr(settings_common, "get_settings_draft_service", lambda: draft_service)
    saved = draft_service.save({"extensions": {"memory": {"enabled": False}}})
    app = FastAPI()
    app.include_router(settings_router.router, prefix="/api/settings")

    with TestClient(app) as client:
        assert client.get("/api/settings/presets").status_code == 404
        assert client.post("/api/settings/presets/university_study/draft", json={}).status_code == 404

    assert draft_service.load() == saved
