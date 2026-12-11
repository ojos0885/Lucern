"""Real durable turn wiring with synthetic material and fake provider transport."""

import asyncio
from types import SimpleNamespace as NS

import pytest

from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.store import ReadingStore
from deeptutor.services.llm import factory, metrics, usage_ledger
from deeptutor.services.llm.attribution import call_attribution_scope, current_call_attribution
from deeptutor.services.llm.config import LLMConfig
from deeptutor.services.llm.provider_core.base import LLMProvider, LLMResponse
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.session.turns import executor


async def noop(*args, **kwargs):
    return None


@pytest.fixture
def reading(tmp_path, monkeypatch):
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest_units(
        "a" * 16,
        filename="lesson.md",
        title="Synthetic lesson",
        units=["First unit", "Second unit", "Third unit"],
    )
    catalog = ReadingCatalogStore(store.root)
    catalog.register_manifest(manifest)
    workspace = catalog.create_workspace("Synthetic reading", [manifest.material_id])
    monkeypatch.setattr("deeptutor.reading.ReadingStore", lambda: store)
    monkeypatch.setattr("deeptutor.reading.ReadingCatalogStore", lambda: catalog)
    # These are the browser buildStartTurnInput fields, including empty selection.
    payload = {
        "type": "start_turn",
        "content": "就这一页测一测",
        "capability_once": True,
        "workspace_mode": "immersive_reading",
        "tools": [],
        "knowledge_bases": [],
        "reading_material_id": manifest.material_id,
        "reading_material_revision": manifest.revision,
        "reading_workspace_id": workspace.workspace_id,
        "reading_viewport": {"locator": 2, "selection": ""},
        "reading_references": [],
        "attachments": [],
        "language": "zh",
        "config": {},
    }
    return NS(store=store, manifest=manifest, catalog=catalog, workspace=workspace, payload=payload)


@pytest.mark.parametrize(
    "change",
    [
        {"reading_material_revision": 99},
        {"reading_viewport": {"locator": 99}},
        {"reading_viewport": {"locator": True}},
        {"config": {"topic": "Other topic"}},
        {"knowledge_bases": ["other-kb"]},
        {"book_references": [{"book_id": "b"}]},
        {"attachments": [{"filename": "other.pdf"}]},
        {"reading_references": [{"material_id": "b" * 16, "locators": [2], "revision": 1}]},
    ],
)
def test_unverified_or_multiple_source_stays_unknown(reading, change):
    assert (
        executor._validated_turn_source_reference({**reading.payload, **change}, "deep_question")
        is None
    )


def test_reference_uses_server_manifest_and_permission(reading, monkeypatch):
    payload = {**reading.payload, "reading_material_revision": None}
    assert executor._validated_turn_source_reference(payload, "chat") == {
        "material_id": reading.manifest.material_id,
        "locator": 2,
        "revision": reading.manifest.revision,
    }

    def denied(_):
        raise PermissionError("synthetic revoked grant")

    monkeypatch.setattr("deeptutor.multi_user.learning_access.assert_learning_material", denied)
    with pytest.raises(PermissionError):
        executor._validated_turn_source_reference(payload, "chat")


def test_missing_material_and_nonreading_request_stay_unknown(reading):
    assert (
        executor._validated_turn_source_reference(
            {**reading.payload, "reading_material_id": "b" * 16}, "chat"
        )
        is None
    )
    assert (
        executor._validated_turn_source_reference({**reading.payload, "workspace_mode": ""}, "chat")
        is None
    )


def test_prompt_version_is_static_bundle_hash():
    reading = executor._turn_prompt_version("chat", reading=True)
    plain = executor._turn_prompt_version("chat", reading=False)
    quiz = executor._turn_prompt_version("deep_question", reading=True)
    assert reading.startswith("bundle-sha256:chat:") and len(reading.rsplit(":", 1)[1]) == 64
    assert reading != plain != quiz
    assert reading == executor._turn_prompt_version("chat", reading=True)
    assert executor._turn_prompt_version("unknown", reading=True) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "capability,outcome",
    [
        ("chat", "completed"),
        ("deep_question", "completed"),
        ("chat", "failed"),
        ("deep_question", "cancelled"),
        ("chat", "plain"),
    ],
)
async def test_real_turn_provider_call_has_verified_anchor_and_cleans_scopes(
    reading,
    tmp_path,
    monkeypatch,
    capability,
    outcome,
):
    from deeptutor.services.model_selection import runtime as selection
    skill = NS(
        summary_entries=lambda: [],
        load_always_for_context=lambda: "",
        load_for_context=lambda _: "",
        list_skills=lambda: [],
    )
    monkeypatch.setattr(
        "deeptutor.services.skill.runtime.skill_sources",
        lambda **kwargs: [(skill, None, "account")],
    )
    monkeypatch.setattr("deeptutor.services.skill.get_skill_service", lambda: skill)
    monkeypatch.setattr(TurnRuntimeManager, "_maybe_generate_session_title", noop)
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: NS(read_l3_concat=lambda _refs, *, mission: "", emit=noop),
    )
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    config = LLMConfig(
        model="selected-alias",
        api_key="synthetic",
        profile_id="profile",
        model_id="model",
        service_name="llm",
        selection_origin="explicit_selection",
    )
    monkeypatch.setattr(selection, "resolve_llm_config_for_selection", lambda _: config)
    catalog = {
        "version": 1,
        "services": {
            "llm": {
                "active_profile_id": "profile",
                "active_model_id": "model",
                "profiles": [
                    {
                        "id": "profile",
                        "binding": "openai",
                        "base_url": "https://example.invalid/v1",
                        "api_key": "synthetic",
                        "models": [{"id": "model", "model": "selected-alias"}],
                    }
                ],
            }
        },
    }
    monkeypatch.setattr(
        "deeptutor.services.config.get_model_catalog_service", lambda: NS(load=lambda: catalog)
    )
    captured = {}

    class Builder:
        def __init__(self, *args, **kwargs):
            pass

        async def build(self, **kwargs):
            return NS(
                conversation_history=[],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    monkeypatch.setattr("deeptutor.services.session.context_builder.ContextBuilder", Builder)

    class Provider(LLMProvider):
        async def chat(self, **kwargs):
            if outcome == "failed":
                raise ValueError("synthetic provider failure")
            if outcome == "cancelled":
                raise asyncio.CancelledError
            return LLMResponse(
                content="Synthetic answer",
                reported_model="reported-alias",
                usage={"prompt_tokens": 2, "completion_tokens": 1},
            )

        def get_default_model(self):
            return "unused"

    monkeypatch.setattr(factory, "get_runtime_provider", lambda _: Provider())

    class Orchestrator:
        async def handle(self, context):
            captured["context"] = context
            _, nested = selection.activate_llm_selection(
                {"profile_id": "profile", "model_id": "model"}
            )
            try:
                await factory.complete("synthetic request")
            finally:
                selection.reset_llm_selection(nested)
            yield StreamEvent(
                type=StreamEventType.CONTENT, source=capability, content="Synthetic answer"
            )
            yield StreamEvent(type=StreamEventType.DONE, source=capability)

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", Orchestrator)
    store = SQLiteSessionStore(tmp_path / "sessions.sqlite3")
    runtime = TurnRuntimeManager(store)
    original = runtime._run_turn
    finished = asyncio.Event()

    async def observed(execution):
        try:
            await original(execution)
        finally:
            captured["after"] = current_call_attribution()
            captured["usage_after"] = metrics.current_usage.get()
            finished.set()

    monkeypatch.setattr(runtime, "_run_turn", observed)
    payload = {
        **reading.payload,
        "capability": capability,
        "llm_selection": {"profile_id": "profile", "model_id": "model"},
    }
    if capability == "deep_question":
        payload["config"] = {
            "mode": "custom",
            "num_questions": 3,
            "difficulty": "",
            "question_types": [],
            "per_type_counts": {},
        }
    if outcome == "plain":
        payload = {
            k: v
            for k, v in payload.items()
            if not k.startswith("reading_") and k != "workspace_mode"
        }
    with call_attribution_scope(operation_id="outer-operation", task_kind="outer-task"):
        _, turn = await runtime.start_turn(payload)
        await asyncio.wait_for(finished.wait(), 15)
    rows = usage_ledger.usage_records(0, float("inf"), path=tmp_path / "usage.sqlite3")
    assert len(rows) == 1
    call = rows[0]
    call["usage"] = call["summaries"][0]["call_details"][0]
    assert call["operation_id"] == call["turn_id"] == turn["id"]
    assert call["usage"]["task_kind"] == capability
    assert call["usage"]["source_reference"] == (
        None
        if outcome == "plain"
        else {
            "material_id": reading.manifest.material_id,
            "locator": 2,
            "revision": reading.manifest.revision,
        }
    )
    assert call["usage"]["prompt_version"] == executor._turn_prompt_version(
        capability, reading=outcome != "plain"
    )
    assert call["usage"]["requested_model"] == "selected-alias"
    assert call["usage"]["status"] == (
        "interrupted" if outcome == "cancelled" else "completed" if outcome == "plain" else outcome
    )
    assert captured["after"] == {"operation_id": "outer-operation", "task_kind": "outer-task"}
    assert captured["usage_after"] is None
    assert current_call_attribution() == {}
