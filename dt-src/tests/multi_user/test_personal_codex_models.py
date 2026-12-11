"""Legacy owner-bound profiles stay private and cannot be selected."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from deeptutor.multi_user import model_access, personal_models

CODEX_PROFILE = "llm-profile-openai-codex-managed"
SHARED_PROFILE = "llm-profile-shared-key"


def _codex_profile(model_id: str, model: str) -> dict[str, Any]:
    """The shape ``sync_codex_catalog`` publishes — note the empty api_key:
    a managed Codex profile carries no secret, the token lives in the
    owner's credential store."""
    return {
        "id": CODEX_PROFILE,
        "name": "OpenAI Codex",
        "binding": "openai_codex",
        "api_key": "",
        "owner_bound": True,
        "read_only": True,
        "managed_by": "openai_codex_oauth",
        "models": [{"id": model_id, "name": model_id, "model": model}],
    }


def _write_catalog(path: Path, profiles: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"version": 1, "services": {"llm": {"profiles": profiles}}}),
        encoding="utf-8",
    )


def _seed_legacy_catalog(as_user, uid: str, model_id: str, model: str) -> None:
    """Simulate a completed OAuth sign-in for *uid* by writing the profile
    exactly where the service publishes it: that owner's own catalog."""
    with as_user(uid):
        _write_catalog(
            personal_models.owner_catalog_service().path, [_codex_profile(model_id, model)]
        )


def _admin_catalog(profiles: list[dict[str, Any]]) -> dict[str, Any]:
    return {"services": {"llm": {"profiles": profiles}}}


@pytest.fixture
def no_grants(monkeypatch):
    monkeypatch.setattr(model_access, "load_grant", lambda _uid=None: {"models": {"llm": []}})


def test_personal_catalog_is_the_users_own_file_not_the_shared_one(as_user, mu_isolated_root):
    """The whole isolation argument rests on this: nothing a user does can
    reach the catalog the administrator manages."""
    with as_user("u_alice"):
        alice_path = personal_models.owner_catalog_service().path
    with as_user("root", role="admin"):
        admin_path = personal_models.owner_catalog_service().path

    assert alice_path != admin_path
    assert "users/u_alice" in alice_path.as_posix()
    assert alice_path.is_relative_to((mu_isolated_root / "data" / "users" / "u_alice").resolve())


def test_retired_owner_profile_is_not_exposed_as_a_personal_model(
    as_user,
    monkeypatch,
    no_grants,
):
    monkeypatch.setattr(model_access, "admin_catalog", lambda: _admin_catalog([]))
    _seed_legacy_catalog(as_user, "u_alice", "m-sol", "gpt-5.6-sol")
    with as_user("u_alice"):
        assert model_access.redacted_model_access()["llm"] == []
        assert model_access.has_capability_access("llm") is False
        with pytest.raises(PermissionError):
            model_access.apply_allowed_llm_selection(
                {"profile_id": CODEX_PROFILE, "model_id": "m-sol"}
            )


def test_one_users_codex_is_invisible_to_another(as_user, monkeypatch, no_grants):
    monkeypatch.setattr(model_access, "admin_catalog", lambda: _admin_catalog([]))
    _seed_legacy_catalog(as_user, "u_alice", "m-sol", "gpt-5.6-sol")

    with as_user("u_bob"):
        assert model_access.redacted_model_access()["llm"] == []
        assert model_access.has_capability_access("llm") is False
        with pytest.raises(PermissionError):
            model_access.apply_allowed_llm_selection(
                {"profile_id": CODEX_PROFILE, "model_id": "m-sol"}
            )


def test_administrator_never_sees_a_users_personal_sign_in(as_user, monkeypatch, no_grants):
    """Two claims at once: the admin's own view is unchanged (it resolves
    straight from the catalog they manage), and asking for a user's grants
    does not surface that user's personal login."""
    monkeypatch.setattr(model_access, "admin_catalog", lambda: _admin_catalog([]))
    _seed_legacy_catalog(as_user, "u_alice", "m-sol", "gpt-5.6-sol")

    with as_user("root", role="admin"):
        assert model_access.redacted_model_access("u_alice")["llm"] == []
        assert personal_models.personal_llm_rows() == []


def test_retired_personal_profile_preserves_shared_key_grant(as_user, monkeypatch):
    shared = {
        "id": SHARED_PROFILE,
        "name": "Team key",
        "models": [{"id": "m-team", "name": "Team model", "model": "gpt-4o"}],
    }
    monkeypatch.setattr(model_access, "admin_catalog", lambda: _admin_catalog([shared]))
    monkeypatch.setattr(
        model_access,
        "load_grant",
        lambda _uid=None: {
            "models": {"llm": [{"profile_id": SHARED_PROFILE, "model_ids": ["m-team"]}]}
        },
    )
    _seed_legacy_catalog(as_user, "u_alice", "m-sol", "gpt-5.6-sol")

    with as_user("u_alice"):
        rows = model_access.redacted_model_access()["llm"]
        assert [(r["model_id"], r["source"]) for r in rows] == [
            ("m-team", "admin"),
        ]


def test_merge_is_a_no_op_without_a_personal_sign_in(as_user, monkeypatch, no_grants):
    catalog = _admin_catalog([{"id": SHARED_PROFILE, "models": []}])
    with as_user("u_alice"):
        assert personal_models.merge_personal_llm_profiles(catalog) is catalog


def test_reading_options_does_not_create_a_catalog_file(as_user, monkeypatch, no_grants):
    """A user who never touched Codex must not get a settings file written on
    every options request."""
    monkeypatch.setattr(model_access, "admin_catalog", lambda: _admin_catalog([]))
    with as_user("u_alice"):
        catalog_path = personal_models.owner_catalog_service().path
        assert model_access.redacted_model_access()["llm"] == []
        assert not catalog_path.exists()
