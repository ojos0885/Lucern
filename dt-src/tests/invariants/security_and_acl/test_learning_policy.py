from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

ROUTERS = Path(__file__).resolve().parents[3] / "deeptutor" / "api" / "routers"


@pytest.mark.parametrize(
    ("module", "routes"),
    [
        (
            "knowledge/pipelines",
            {
                "set_rag_provider_mode",
                "update_llamaindex_pipeline_config",
                "test_llamaindex_rerank",
                "get_rag_pipeline_preflight",
                "get_rag_model_options",
                "set_rag_active_model",
            },
        ),
        (
            "knowledge/connectors",
            {
                "connect_obsidian_vault",
                "probe_linked_folder_route",
                "connect_linked_folder_route",
            },
        ),
        ("knowledge/indexing_and_sources", {"link_folder"}),
        ("capabilities_settings", {"put_capabilities_settings"}),
        ("memory", {"put_memory_settings"}),
        ("system", {"test_llm_connection", "test_embeddings_connection", "test_search_connection"}),
    ],
)
def test_global_route_registration_requires_admin(module, routes):
    tree = ast.parse((ROUTERS / f"{module}.py").read_text(encoding="utf-8"))
    protected = {
        fn.name
        for fn in tree.body
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        for decorator in fn.decorator_list
        if isinstance(decorator, ast.Call)
        for kw in decorator.keywords
        if kw.arg == "dependencies"
        if "Depends(require_admin)" in ast.unparse(kw.value)
    }
    assert routes <= protected


def test_subprocess_opt_in_applies_to_new_and_existing_settings(tmp_path):
    from deeptutor.services.config.runtime_settings import RuntimeSettingsService

    settings = RuntimeSettingsService(tmp_path, process_env={})
    assert settings.load_system()["sandbox_allow_subprocess"] is False
    assert (
        settings.save_system({"sandbox_allow_subprocess": "invalid"})["sandbox_allow_subprocess"]
        is False
    )
    assert (
        settings.save_system({"sandbox_allow_subprocess": True})["sandbox_allow_subprocess"] is True
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason", ["companion", "policy unavailable", "account disabled", "application user"]
)
async def test_execution_policy_denies_before_backend_dispatch(
    monkeypatch, minimal_context, reason
):
    from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
    from deeptutor.core import request_context
    from deeptutor.multi_user import context, tool_access
    from deeptutor.services import sandbox
    from deeptutor.services.sandbox.config import SandboxSettings
    from deeptutor.services.sandbox.spec import ExecRequest, IsolationLevel

    service = sandbox.SandboxService(SandboxSettings())
    level = IsolationLevel.APPLICATION if reason == "application user" else IsolationLevel.SYSTEM
    backend = SimpleNamespace(level=level, exec=AsyncMock())
    monkeypatch.setattr(service, "_backend", backend)
    monkeypatch.setattr(service, "_healthy", True)
    monkeypatch.setattr(sandbox, "get_sandbox_service", lambda: service)
    monkeypatch.setattr(
        request_context,
        "get_lan_companion_device",
        lambda: {} if reason == "companion" else None,
    )
    override = Mock(return_value=False if reason == "account disabled" else None)
    if reason == "policy unavailable":
        override.side_effect = RuntimeError("grants unavailable")
    monkeypatch.setattr(tool_access, "exec_override", override)
    monkeypatch.setattr(
        context, "get_current_user", lambda: SimpleNamespace(is_admin=reason != "application user")
    )
    pipeline = object.__new__(AgenticLoopPipeline)
    assert await pipeline._exec_allowed(minimal_context) is False
    assert (await service.run(ExecRequest(command=""), user_id="reader")).error
    backend.exec.assert_not_awaited()


def test_linked_locations_require_explicit_roots_when_authenticated(tmp_path, monkeypatch):
    from deeptutor.services import auth
    from deeptutor.services.rag import linked_kb

    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    root = tmp_path / "approved"
    root.mkdir()
    document = root / "note.txt"
    document.write_text("note", encoding="utf-8")
    monkeypatch.delenv(linked_kb.LINK_ROOTS_ENV, raising=False)
    with pytest.raises(ValueError, match=linked_kb.LINK_ROOTS_ENV):
        linked_kb.assert_path_allowed(str(root))
    with pytest.raises(ValueError, match=linked_kb.LINK_ROOTS_ENV):
        linked_kb.assert_file_path_allowed(str(document))
    monkeypatch.setenv(linked_kb.LINK_ROOTS_ENV, str(root))
    assert linked_kb.assert_path_allowed(str(root)) == root
    assert linked_kb.assert_file_path_allowed(str(document)) == document
    with pytest.raises(ValueError, match="outside"):
        linked_kb.assert_path_allowed(str(tmp_path))


@pytest.mark.asyncio
async def test_reranker_config_binds_retained_credentials_to_saved_origin(monkeypatch):
    from fastapi import HTTPException

    from deeptutor.api.routers.knowledge import pipelines
    from deeptutor.services import config

    saved = {"reranker_api_url": "https://127.0.0.1/saved", "reranker_api_key": "fixture"}
    service = SimpleNamespace(
        load_llamaindex=lambda **_: saved, save_llamaindex=Mock(side_effect=dict)
    )
    monkeypatch.setattr(config, "get_runtime_settings_service", lambda: service)
    for key in (None, ""):
        request = pipelines.LlamaIndexConfigUpdate(
            reranker_api_url="https://127.0.0.2/new", reranker_api_key=key
        )
        with pytest.raises(HTTPException) as error:
            await pipelines.update_llamaindex_pipeline_config(request)
        assert error.value.status_code == 400
    service.save_llamaindex.assert_not_called()
    for url, key, expected in [
        ("https://127.0.0.1:443/updated", "", "fixture"),
        ("https://127.0.0.2/new", "replacement", "replacement"),
    ]:
        data = await pipelines.update_llamaindex_pipeline_config(
            pipelines.LlamaIndexConfigUpdate(reranker_api_url=url, reranker_api_key=key)
        )
        assert "reranker_api_key" not in data
        assert service.save_llamaindex.call_args.args[0]["reranker_api_key"] == expected


def test_authenticated_proposal_owner_and_hint_cache_are_account_scoped(monkeypatch):
    from deeptutor.multi_user import context
    from deeptutor.services import auth, reading_hints
    from deeptutor.services.learning.proposal_store import proposal_owner_and_workspace

    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    keys = []
    for user_id in ("reader-a", "reader-b"):
        monkeypatch.setattr(
            context, "get_current_user_or_none", lambda: SimpleNamespace(id=user_id)
        )
        owner, _ = proposal_owner_and_workspace()
        assert owner == user_id
        keys.append(
            reading_hints._cache_key("collection", "material", 1, 2, "session", account_id=owner)
        )
    assert keys[0] != keys[1]
    monkeypatch.setattr(context, "get_current_user_or_none", lambda: None)
    with pytest.raises(PermissionError):
        proposal_owner_and_workspace()
    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    assert proposal_owner_and_workspace()[0] == "local"


@pytest.mark.parametrize("selection", [[], ["revoked"]])
def test_reading_exports_validate_every_selected_material_before_access(monkeypatch, selection):
    from unittest.mock import Mock

    from deeptutor.multi_user import learning_access
    from deeptutor.reading import knowledge_capture as capture

    workspace = SimpleNamespace(
        title="Library",
        tabs=[
            SimpleNamespace(material=SimpleNamespace(material_id=mid, title=mid))
            for mid in ("available", "revoked")
        ],
    )
    catalog = SimpleNamespace(get_workspace=lambda _: workspace)
    reading = Mock()
    reading.annotations.return_value = []
    reading.manifest.return_value = SimpleNamespace(unit="page")
    reading.iter_units.return_value = [(1, "Assigned text")]
    monkeypatch.setattr(
        learning_access,
        "current_learning_policy",
        lambda: {"reading": {"material_ids": ["available"]}},
    )
    kwargs = dict(material_ids=selection, catalog=catalog, reading_store=reading)
    if selection:
        with pytest.raises(PermissionError):
            capture.organize_workspace_notes("collection", **kwargs)
        with pytest.raises(PermissionError):
            capture.mastery_source_records("collection", **kwargs)
        assert not reading.method_calls
    else:
        notes = capture.organize_workspace_notes("collection", **kwargs)
        records = capture.mastery_source_records("collection", **kwargs)
        assert notes.material_ids == ("available",)
        assert [record["id"] for record in records] == ["available"]
        assert {args for _, args, _ in reading.method_calls} == {("available",)}


@pytest.mark.asyncio
async def test_hint_rechecks_current_material_before_reading_or_generation(monkeypatch):
    from deeptutor import reading
    from deeptutor.multi_user import learning_access
    from deeptutor.services import reading_hints

    monkeypatch.setattr(
        learning_access, "current_learning_policy", lambda: {"reading": {"material_ids": []}}
    )
    monkeypatch.setattr(
        reading,
        "ReadingCatalogStore",
        lambda: SimpleNamespace(
            get_workspace=lambda _: SimpleNamespace(active_material_id="removed"),
        ),
    )
    generator = AsyncMock()
    monkeypatch.setattr(reading_hints, "_generate", generator)
    with pytest.raises(PermissionError):
        await reading_hints.get_ask_hint("collection", locator=1)
    generator.assert_not_awaited()


def test_workspace_writes_serialize_through_the_filtered_read_projection():
    tree = ast.parse((ROUTERS / "reading.py").read_text(encoding="utf-8"))
    writes = {
        "create_workspace",
        "update_workspace",
        "add_workspace_material",
        "reorder_workspace_materials",
        "activate_workspace_material",
        "remove_workspace_material",
    }
    filtered = {
        fn.name
        for fn in tree.body
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        for ret in ast.walk(fn)
        if isinstance(ret, ast.Return)
        if "_workspace_payload(row)" in ast.unparse(ret)
    }
    assert writes <= filtered


@pytest.mark.asyncio
async def test_video_clip_and_result_routes_respect_material_assignment(monkeypatch):
    from fastapi import HTTPException

    from deeptutor.api.routers import reading
    from deeptutor.multi_user import learning_access

    monkeypatch.setattr(
        learning_access, "current_learning_policy", lambda: {"reading": {"material_ids": []}}
    )
    with pytest.raises(HTTPException) as read:
        reading.get_video_clip_destinations("removed", 1, 1, 2, "collection")
    with pytest.raises(HTTPException) as write:
        reading.save_video_clip("removed", 1, 1, 2, "board", "collection")
    with pytest.raises(HTTPException) as result:
        await reading.video_study_result("removed", "turn")
    assert [failure.value.status_code for failure in (read, write, result)] == [403, 403, 403]


@pytest.mark.asyncio
async def test_mastery_generation_requires_reading_surface_even_with_no_selection(monkeypatch):
    from fastapi import HTTPException

    from deeptutor.api.routers import mastery_path
    from deeptutor.multi_user import learning_access

    monkeypatch.setattr(
        learning_access, "current_learning_policy", lambda: {"allowed_surfaces": ["chat"]}
    )
    with pytest.raises(HTTPException) as failure:
        await mastery_path.generate_from_reading(
            "course", mastery_path.GenerateFromReadingRequest(workspace_id="collection")
        )
    assert failure.value.status_code == 403


@pytest.mark.asyncio
async def test_practice_overview_applies_material_and_session_scope_to_all_counts(
    tmp_path, monkeypatch
):
    from deeptutor.services.practice import storage
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    session_store = SQLiteSessionStore(tmp_path / "practice.db")
    bank = storage.PracticeStore(session_store.db_path)
    now = 1_700_000_000
    for session, material in [("one", "assigned"), ("two", "removed"), ("three", "assigned")]:
        await session_store.ensure_notebook_session(session, session)
        await session_store.upsert_notebook_entries(
            session,
            [
                {
                    "question_id": "q",
                    "question": "What is 2 + 2?",
                    "correct_answer": "4",
                    "is_correct": False,
                    "user_answer": "3",
                    "material_id": material,
                }
            ],
        )
        entry = await session_store.find_notebook_entry(session, "q")
        with bank.connect() as db:
            db.execute(
                "UPDATE notebook_entries SET origin_type='external_import' WHERE id=?",
                (entry["id"],),
            )
            db.execute(
                "UPDATE practice_review_state SET due_at=? WHERE entry_id=?",
                (now - 10, entry["id"]),
            )
            db.execute(
                "INSERT INTO practice_review_events(request_id,entry_id,rating,answer,reviewed_at,outcome_json) "
                "VALUES (?,?, 'good','4',?,'{}')",
                (session, entry["id"], now),
            )
    monkeypatch.setattr(storage, "assigned_reading_material_ids", lambda: {"assigned"})
    monkeypatch.setattr(storage, "compute_card_retrievability", lambda row, when, *, weights: 0.3)
    for sessions, expected in [(None, 2), (["one", "two"], 1), (["two"], 0), ([], 0)]:
        result = bank.overview("UTC", sessions, now)
        assert result["total"] == result["due"] == result["reviewed_today"] == expected
        assert result["new_completed_today"] == expected
        assert result["avg_retrievability"] == (0.3 if expected else 1.0)
