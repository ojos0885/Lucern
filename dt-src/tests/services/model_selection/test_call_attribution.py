"""Model identity and task fallback must describe the request actually executed."""

from copy import deepcopy
from types import SimpleNamespace as NS

import pytest

from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
from deeptutor.services.llm import config as configs
from deeptutor.services.llm import factory, metrics, usage_ledger
from deeptutor.services.llm.attribution import (
    attribution_for_config,
    call_attribution_scope,
    current_call_attribution,
)
from deeptutor.services.llm.config import LLMConfig
from deeptutor.services.llm.provider_core.base import LLMProvider, LLMResponse
from deeptutor.services.model_selection import runtime, tasks


def catalog():
    def profile(name, models):
        return {
            "id": name,
            "binding": "openai",
            "base_url": "https://example.invalid/v1",
            "api_key": "not-a-real-key",
            "models": [{"id": model_id, "model": model} for model_id, model in models],
        }

    return {
        "version": 1,
        "services": {
            "llm": {
                "active_profile_id": "chat-profile",
                "active_model_id": "chat-model",
                "profiles": [profile("chat-profile", [("chat-model", "chat-alias")])],
            },
            "task": {
                "active_profile_id": "task-profile",
                "active_model_id": "task-model",
                "profiles": [
                    profile(
                        "task-profile",
                        [("task-model", "task-alias"), ("override-model", "override-alias")],
                    )
                ],
            },
        },
    }


class Provider(LLMProvider):
    async def chat(self, **kwargs):
        return LLMResponse(content="ok", usage={"prompt_tokens": 1, "completion_tokens": 1})

    def get_default_model(self):
        return "not-used"


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    monkeypatch.setattr(factory, "get_runtime_provider", lambda _: Provider())


@pytest.mark.parametrize(
    "service,selection,profile,model,origin",
    [
        ("llm", None, "chat-profile", "chat-model", "active_default"),
        (
            "llm",
            {"profile_id": "chat-profile", "model_id": "chat-model"},
            "chat-profile",
            "chat-model",
            "explicit_selection",
        ),
        ("task", None, "task-profile", "task-model", "active_default"),
    ],
)
def test_resolved_metadata_comes_from_same_catalog_snapshot(
    service, selection, profile, model, origin
):
    resolved = resolve_llm_runtime_config(catalog(), service_name=service, llm_selection=selection)
    converted = runtime.llm_config_from_resolved(resolved)
    assert (
        converted.profile_id,
        converted.model_id,
        converted.service_name,
        converted.selection_origin,
    ) == (profile, model, service, origin)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode,origin,reason,expected_profile,expected_model",
    [
        ("default", "task_default", None, "task-profile", "task-model"),
        ("override", "task_override", None, "task-profile", "override-model"),
        ("reference", "task_default", None, "chat-profile", "chat-model"),
        ("inherit", "task_inherit", None, "outer-profile", "outer-model"),
        ("empty", "task_inherit", None, "outer-profile", "outer-model"),
        (
            "invalid_reference",
            "task_fallback",
            "task_selection_unavailable",
            "outer-profile",
            "outer-model",
        ),
        (
            "invalid_override",
            "task_fallback",
            "task_override_invalid",
            "task-profile",
            "task-model",
        ),
        ("unreadable", "task_fallback", "task_catalog_unavailable", "outer-profile", "outer-model"),
        (
            "activation_failure",
            "task_fallback",
            "task_activation_failed",
            "outer-profile",
            "outer-model",
        ),
    ],
)
async def test_task_selection_and_fallback_record_actual_identity(
    monkeypatch, mode, origin, reason, expected_profile, expected_model
):
    data = catalog()
    task = data["services"]["task"]
    if mode == "override":
        task["overrides"] = {
            "reading_quiz": {
                "mode": "profiles",
                "active_profile_id": "task-profile",
                "active_model_id": "override-model",
            }
        }
    if mode in {"reference", "invalid_reference"}:
        task.update(
            mode="reference",
            selection={
                "profile_id": "chat-profile" if mode == "reference" else "missing",
                "model_id": "chat-model",
            },
        )
    if mode == "inherit":
        task["mode"] = "inherit"
    if mode == "empty":
        data["services"]["task"] = {"profiles": []}
    if mode == "invalid_override":
        task["overrides"] = {"reading_quiz": {"mode": "broken", "api_key": "NEVER-PERSIST"}}

    def load():
        if mode == "unreadable":
            raise RuntimeError("NEVER-PERSIST")
        return deepcopy(data)

    monkeypatch.setattr(tasks, "get_model_catalog_service", lambda: NS(load=load))
    if mode == "activation_failure":
        monkeypatch.setattr(
            runtime,
            "llm_config_from_resolved",
            lambda _: (_ for _ in ()).throw(ValueError("NEVER-PERSIST")),
        )
    outer = LLMConfig(
        model="outer-alias",
        api_key="test",
        provider_name="openai",
        profile_id="outer-profile",
        model_id="outer-model",
        service_name="llm",
        selection_origin="explicit_selection",
    )
    token = configs.set_scoped_llm_config(outer)
    try:
        with call_attribution_scope(**attribution_for_config(outer)):
            with metrics.operation_usage_scope(task_kind="reading_quiz") as operation:
                with tasks.task_llm_scope(tasks.TaskKind.READING_QUIZ):
                    await factory.complete("PRIVATE", max_retries=0)
            assert configs.get_llm_config() is outer
        call = operation.calls[0]
        assert (call["profile_id"], call["model_id"]) == (expected_profile, expected_model)
        assert call["selection_origin"] == origin
        assert call.get("fallback_reason") == reason
        assert call["task_kind"] == "reading_quiz"
        if mode == "reference":
            assert call["service_name"] == "llm"
        assert "NEVER-PERSIST" not in str(call)
    finally:
        configs.reset_scoped_llm_config(token)


def test_selection_tokens_restore_both_contexts_and_nested_fallback(monkeypatch):
    first = runtime.llm_config_from_resolved(resolve_llm_runtime_config(catalog()))
    second = first.model_copy(update={"profile_id": "second-profile", "model_id": "second-model"})
    monkeypatch.setattr(
        runtime,
        "resolve_llm_config_for_selection",
        lambda selection: first if selection == "first" else second,
    )
    with call_attribution_scope(
        task_kind="reading_quiz",
        selection_origin="task_fallback",
        fallback_reason="task_catalog_unavailable",
    ):
        _, one = runtime.activate_llm_selection("first")
        try:
            assert current_call_attribution()["selection_origin"] == "explicit_selection"
            assert current_call_attribution()["fallback_reason"] is None
            _, two = runtime.activate_llm_selection("second")
            try:
                assert configs.get_llm_config() is second
                assert current_call_attribution()["profile_id"] == "second-profile"
            finally:
                runtime.reset_llm_selection(two)
            assert configs.get_llm_config() is first
            assert current_call_attribution()["profile_id"] == "chat-profile"
        finally:
            runtime.reset_llm_selection(one)
        assert current_call_attribution()["selection_origin"] == "task_fallback"
    assert current_call_attribution() == {}
