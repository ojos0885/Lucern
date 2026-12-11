"""API tests for GET/PUT /api/settings/learning-profile, learner auth, and bootstrap hydration."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import pytest

from deeptutor.api import main as api_main
from deeptutor.api.contracts.continue_learning import ContinueLearningResponse
from deeptutor.api.routers import auth as auth_router
from deeptutor.api.routers import dashboard as dashboard_router
from deeptutor.api.routers import onboarding as onboarding_router
from deeptutor.multi_user import grants, identity
from deeptutor.services import auth as auth_service


@pytest.fixture()
def authed_client(mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch):
    """TestClient against the real FastAPI app with isolated multi-user storage & AUTH_ENABLED=True."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", "learning-profile-test-secret-0123456789")
    auth_router.reset_login_rate_limiter()

    admin = identity.save_user(
        "admin_u", auth_service.hash_password("admin-pass-1234"), role="admin"
    )
    standard = identity.save_user(
        "std_u",
        auth_service.hash_password("std-pass-1234"),
        role="user",
        preset="standard",
    )
    learner = identity.save_user(
        "learner_u",
        auth_service.hash_password("learner-pass-1234"),
        role="user",
        preset="learner",
    )
    # Give learner_u a strict reading-only grant to verify personal learning-profile
    # still returns 200 (zero 403) even without chat/books surfaces.
    strict_grant = grants.learner_grant(learner["id"])
    strict_grant["learning_policy"]["allowed_surfaces"] = ["reading"]
    grants.save_grant(learner["id"], strict_grant)

    tokens = {
        "admin": auth_service.create_token("admin_u", "admin", admin["id"]),
        "standard": auth_service.create_token("std_u", "user", standard["id"]),
        "learner": auth_service.create_token("learner_u", "user", learner["id"]),
    }
    client = TestClient(api_main.app)
    yield client, tokens
    auth_router.reset_login_rate_limiter()


def test_learning_profile_defaults_to_undergrad_exam(authed_client) -> None:
    client, tokens = authed_client
    resp = client.get(
        "/api/settings/learning-profile?scope=effective",
        headers={"Authorization": f"Bearer {tokens['standard']}"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["scope"] == "effective"
    assert body["account"]["initialized"] is False
    assert body["effective"]["cognitive_band"] == "undergrad_exam"
    assert body["effective"]["ui_surface_preset"] == "exam_prep"
    assert body["effective"]["source_scope"] == "default"
    assert body["effective"]["has_workspace_override"] is False


def test_learning_profile_account_workspace_and_effective_scopes(authed_client) -> None:
    client, tokens = authed_client
    headers = {"Authorization": f"Bearer {tokens['admin']}"}

    # 1. Save account defaults
    put_acc = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "research_pro",
            "show_all_pro_tools": True,
            "learning_worldview": {
                "preset": "software_architecture",
                "custom_domain": "",
            },
            "pedagogy_rhythm": {
                "feynman_first": "off",
                "one_bite": "off",
            },
        },
    )
    assert put_acc.status_code == 200, put_acc.text
    acc_body = put_acc.json()
    assert acc_body["scope"] == "account"
    assert acc_body["account"]["initialized"] is True
    assert acc_body["account"]["cognitive_band"] == "research_pro"
    assert acc_body["account"]["show_all_pro_tools"] is True
    assert acc_body["effective"]["cognitive_band"] == "research_pro"
    assert acc_body["effective"]["ui_surface_preset"] == "research_studio"
    assert acc_body["effective"]["source_scope"] == "account"

    # 2. Save workspace override
    put_ws = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={
            "scope": "workspace",
            "cognitive_band": "foundational",
            "sub_band": "junior_high",
            "pedagogy_rhythm": {
                "feynman_first": "strict",
                "one_bite": "always",
            },
        },
    )
    assert put_ws.status_code == 200, put_ws.text
    ws_body = put_ws.json()
    assert ws_body["scope"] == "workspace"
    assert ws_body["workspace"]["cognitive_band"] == "foundational"
    assert ws_body["workspace"]["sub_band"] == "junior_high"
    assert ws_body["effective"]["cognitive_band"] == "foundational"
    assert ws_body["effective"]["sub_band"] == "junior_high"
    assert ws_body["effective"]["ui_surface_preset"] == "focused_study"
    assert ws_body["effective"]["pedagogy_rhythm"]["feynman_first"] == "strict"
    assert ws_body["effective"]["source_scope"] == "workspace"
    assert ws_body["effective"]["has_workspace_override"] is True

    # 3. GET with scope=account / workspace / effective reflects persisted state
    for query_scope in ("account", "workspace", "effective"):
        got = client.get(
            f"/api/settings/learning-profile?scope={query_scope}",
            headers=headers,
        )
        assert got.status_code == 200
        assert got.json()["scope"] == query_scope
        assert got.json()["account"]["cognitive_band"] == "research_pro"
        assert got.json()["workspace"]["cognitive_band"] == "foundational"
        assert got.json()["effective"]["cognitive_band"] == "foundational"

    # 4. Clear workspace override restores account defaults in effective
    cleared = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={"scope": "workspace", "clear": True},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["effective"]["has_workspace_override"] is False
    assert cleared.json()["effective"]["cognitive_band"] == "research_pro"
    assert cleared.json()["effective"]["source_scope"] == "account"


@pytest.mark.parametrize("role_key", ["admin", "standard", "learner"])
def test_learning_profile_zero_403_for_all_account_roles(authed_client, role_key: str) -> None:
    client, tokens = authed_client
    headers = {"Authorization": f"Bearer {tokens[role_key]}"}

    get_resp = client.get("/api/settings/learning-profile?scope=effective", headers=headers)
    assert get_resp.status_code == 200, f"{role_key} GET failed: {get_resp.text}"

    put_resp = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "undergrad_exam",
            "focus_spoiler_lock": True,
        },
    )
    assert put_resp.status_code == 200, f"{role_key} PUT failed: {put_resp.text}"
    assert put_resp.json()["effective"]["focus_spoiler_lock"] is True


@pytest.mark.parametrize(
    "bad_domain",
    [
        "physics<script>",
        "math>tag",
        "bad\x00ctrl",
        "bad\nnewline",
        "x" * 61,
    ],
)
def test_learning_profile_rejects_unsafe_custom_domain_with_422(
    authed_client, bad_domain: str
) -> None:
    client, tokens = authed_client
    resp = client.put(
        "/api/settings/learning-profile",
        headers={"Authorization": f"Bearer {tokens['standard']}"},
        json={
            "scope": "account",
            "learning_worldview": {
                "preset": "custom",
                "custom_domain": bad_domain,
            },
        },
    )
    assert resp.status_code == 422


def test_onboarding_readiness_and_continue_learning_hydrate_cognitive_profile(
    authed_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, tokens = authed_client
    headers = {"Authorization": f"Bearer {tokens['standard']}"}

    monkeypatch.setattr(onboarding_router, "_is_llm_configured", lambda: False)
    monkeypatch.setattr(
        onboarding_router,
        "get_zero_key_readiness",
        lambda *, llm_configured, probe_local: {
            "llm_configured": llm_configured,
            "zero_key_ready": True,
            "hosted_trial": {
                "available": False,
                "quota_limit": 0,
                "model_label": "",
                "provider_label": "",
            },
            "lanes": [
                {"id": "zero_key_sample", "requires_api_key": False, "ready_now": True},
            ],
            "zero_key_capabilities": [],
            "sample_packs": ["exam_cert", "stem_math", "humanities_reading"],
            "local_ai": {
                "hardware": {
                    "cpu_cores": 8,
                    "gpu_vram_gb": 0,
                    "has_discrete_gpu": False,
                    "ollama_download_url": "https://ollama.com",
                    "pull_command": "ollama pull qwen2.5:7b",
                    "ram_gb": 16,
                    "ram_observed": True,
                    "recommended_model": "qwen2.5:7b",
                    "summary_en": "ok",
                    "summary_zh": "ok",
                    "tier": "mid",
                },
                "ready_base_url": "",
                "ready_for_one_click": False,
                "ready_model": "",
                "ready_runtime": "",
            },
            "beginner_cloud_providers": [],
        },
    )
    monkeypatch.setattr(dashboard_router, "_continue_reading", lambda: None)

    async def _no_sessions(*, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        return []

    import deeptutor.services.session as session_mod

    monkeypatch.setattr(
        session_mod,
        "get_session_store",
        lambda: SimpleNamespace(list_sessions=_no_sessions),
    )

    # Set band to foundational -> stem_math should sort first
    client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={"scope": "account", "initialized": True, "cognitive_band": "foundational", "sub_band": "junior_high"},
    )
    r_found = client.get("/api/settings/onboarding/readiness", headers=headers)
    assert r_found.status_code == 200, r_found.text
    found_json = r_found.json()
    assert found_json["cognitive_profile"]["cognitive_band"] == "foundational"
    assert found_json["cognitive_profile"]["sub_band"] == "junior_high"
    assert found_json["cognitive_profile"]["ui_surface_preset"] == "focused_study"
    assert found_json["sample_packs"][0] == "stem_math"

    c_found = client.get("/api/dashboard/continue-learning", headers=headers)
    assert c_found.status_code == 200, c_found.text
    c_json = c_found.json()
    assert c_json["cognitive_profile"]["cognitive_band"] == "foundational"
    assert c_json["sample_packs"][0] == "stem_math"

    # Switch band to research_pro -> humanities_reading should sort first
    client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={"scope": "account", "initialized": True, "cognitive_band": "research_pro"},
    )
    r_res = client.get("/api/settings/onboarding/readiness", headers=headers)
    assert r_res.status_code == 200
    assert r_res.json()["cognitive_profile"]["cognitive_band"] == "research_pro"
    assert r_res.json()["sample_packs"][0] == "humanities_reading"

    c_res = client.get("/api/dashboard/continue-learning", headers=headers)
    assert c_res.status_code == 200
    assert c_res.json()["cognitive_profile"]["cognitive_band"] == "research_pro"
    assert c_res.json()["sample_packs"][0] == "humanities_reading"


def test_continue_learning_response_keeps_v01_backward_compatibility() -> None:
    legacy = {"resume": None, "session": None, "server_time": 1700000080}
    validated = ContinueLearningResponse.model_validate(legacy)
    assert validated.model_dump() == legacy
