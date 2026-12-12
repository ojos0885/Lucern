"""Account-level stores stay shared; workspace-bound work stays in its workspace."""

from __future__ import annotations

import asyncio
import json

import pytest

from deeptutor.multi_user.paths import get_current_path_service
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.workspace.context import workspace_context
from tests.services.workspace import test_data_scope

account = test_data_scope.account


def test_knowledge_library_lists_only_the_viewing_workspace(account, monkeypatch):
    from deeptutor.multi_user import knowledge_access
    from deeptutor.services.workspace import knowledge

    # The library page includes all account stores, regardless of their name.
    # Private stores still belong exclusively to their viewing workspace.
    catalog = [
        {"id": "account:kb:general", "name": "general", "workspace_id": ""},
        {"id": "account:kb:atlas", "name": "atlas", "workspace_id": ""},
        {"id": "workspace:ws_b:kb:private", "name": "private", "workspace_id": "ws_b"},
        {"id": "workspace:ws_a:kb:physics", "name": "physics", "workspace_id": "ws_a"},
    ]
    monkeypatch.setattr(knowledge, "knowledge_catalog", lambda: catalog)
    request = knowledge.library_request.set(True)
    try:
        for viewer, expected in (
            ("", ["general", "atlas"]),
            ("ws_a", ["general", "atlas", "physics"]),
            ("ws_b", ["general", "atlas", "private"]),
            (None, ["general", "atlas", "private", "physics"]),
        ):
            token = knowledge.library_viewer.set(viewer)
            try:
                names = [row["name"] for row in knowledge_access.list_visible_knowledge_bases()]
            finally:
                knowledge.library_viewer.reset(token)
            assert names == expected
    finally:
        knowledge.library_request.reset(request)


def test_knowledge_catalog_excludes_archived_and_runtime_respects_empty_selection(account):
    from deeptutor.multi_user.knowledge_access import (
        current_kb_manager,
        list_visible_knowledge_bases,
    )
    from deeptutor.services.workspace.knowledge import knowledge_catalog

    old = account.create_workspace("Old")["workspace_id"]
    with workspace_context(old):
        current_kb_manager().register_connected_entry(
            "archived", {"type": "obsidian", "vault_path": "/unused"}
        )
    assert any(row["workspace_id"] == old for row in knowledge_catalog())
    account.update_workspace(old, archived=True)
    assert all(row["workspace_id"] != old for row in knowledge_catalog())
    empty = account.create_workspace("Empty", resources={"knowledge_bases": []})
    with workspace_context(empty["workspace_id"]):
        assert list_visible_knowledge_bases() == []


def test_learning_journal_moves_with_workspace_data(account):
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.workspace.data_migration import FEATURES, _feature_path

    target = account.create_workspace("Journal")["workspace_id"]
    assert "learning_journal" in FEATURES
    seen = set()
    for scope in ("", target):
        with workspace_context(scope):
            paths = get_path_service()
            assert _feature_path(paths, "learning_journal") == paths.get_learning_journal_dir()
            seen.add(paths.get_learning_journal_dir())
    assert len(seen) == 2


def test_dashboard_rows_name_the_request_workspace(account):
    from deeptutor.api.routers import dashboard

    target = account.create_workspace("Named")["workspace_id"]

    async def read():
        return [{"id": 1}]

    with workspace_context(target):
        rows = asyncio.run(dashboard._workspace_rows(read))
    assert rows == [{"id": 1, "content_workspace_id": target, "content_workspace_name": "Named"}]


def test_personas_are_shared_and_adopt_personas_written_in_a_workspace(account):
    from deeptutor.services.persona import service as persona_service

    target = account.create_workspace("Personas")["workspace_id"]
    with workspace_context(target):
        legacy = get_current_path_service().get_workspace_dir() / "personas" / "coach"
    legacy.mkdir(parents=True)
    (legacy / "PERSONA.md").write_text(
        "---\nname: coach\ndescription: Brisk\n---\nBe brisk.\n", encoding="utf-8"
    )
    persona_service._instances.clear()
    for scope in ("", target):
        with workspace_context(scope):
            names = [item.name for item in persona_service.get_persona_service().list_personas()]
            assert "coach" in names
    assert not legacy.exists()
