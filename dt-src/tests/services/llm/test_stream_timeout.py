"""Tests for configurable provider stream idle timeout policy."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from deeptutor.runtime.agentic import labeled_step
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.config.runtime_settings import (
    DEFAULT_SYSTEM_SETTINGS,
    RuntimeSettingsService,
)
from deeptutor.services.llm import stream_progress, stream_timeout
from deeptutor.services.llm.provider_core import response_recovery


def test_runtime_settings_normalizes_and_renders_stream_idle_timeout(tmp_path) -> None:
    svc = RuntimeSettingsService(
        settings_dir=tmp_path,
        process_env={},
    )
    loaded = svc.load_system()
    assert loaded["llm_stream_idle_timeout_seconds"] == DEFAULT_SYSTEM_SETTINGS[
        "llm_stream_idle_timeout_seconds"
    ]
    assert loaded["llm_stream_idle_timeout_seconds"] == 120
    assert svc.render_environment()["DEEPTUTOR_STREAM_IDLE_TIMEOUT_SECONDS"] == "120"

    # Clamp lower and upper bounds to [30, 1800].
    svc.save_system({**loaded, "llm_stream_idle_timeout_seconds": 5})
    assert svc.load_system()["llm_stream_idle_timeout_seconds"] == 30

    svc.save_system({**loaded, "llm_stream_idle_timeout_seconds": 9999})
    assert svc.load_system()["llm_stream_idle_timeout_seconds"] == 1800

    svc.save_system({**loaded, "llm_stream_idle_timeout_seconds": 600})
    assert svc.load_system()["llm_stream_idle_timeout_seconds"] == 600
    assert svc.render_environment()["DEEPTUTOR_STREAM_IDLE_TIMEOUT_SECONDS"] == "600"


def test_runtime_settings_honors_stream_idle_timeout_env_override(tmp_path) -> None:
    svc = RuntimeSettingsService(
        settings_dir=tmp_path,
        process_env={"DEEPTUTOR_STREAM_IDLE_TIMEOUT_SECONDS": "420"},
    )
    assert svc.load_system()["llm_stream_idle_timeout_seconds"] == 420

    clamped_low = RuntimeSettingsService(
        settings_dir=tmp_path / "low",
        process_env={"DEEPTUTOR_STREAM_IDLE_TIMEOUT_SECONDS": "1"},
    )
    assert clamped_low.load_system()["llm_stream_idle_timeout_seconds"] == 30

    clamped_high = RuntimeSettingsService(
        settings_dir=tmp_path / "high",
        process_env={"DEEPTUTOR_STREAM_IDLE_TIMEOUT_SECONDS": "5000"},
    )
    assert clamped_high.load_system()["llm_stream_idle_timeout_seconds"] == 1800


def test_effective_stream_base_timeouts_honors_config_and_preserves_monkeypatches(
    monkeypatch,
) -> None:
    monkeypatch.setattr(stream_timeout, "get_stream_idle_timeout_seconds", lambda: 600)

    assert stream_progress.effective_stream_base_timeouts(
        stream_progress.DEFAULT_STREAM_OPEN_TIMEOUT_S,
        stream_progress.DEFAULT_STREAM_IDLE_TIMEOUT_S,
    ) == (600.0, 600.0)

    # Tight unit-test monkeypatches remain effective.
    assert stream_progress.effective_stream_base_timeouts(
        0.04,
        stream_progress.DEFAULT_STREAM_IDLE_TIMEOUT_S,
    ) == (0.04, 600.0)
    assert stream_progress.effective_stream_base_timeouts(
        stream_progress.DEFAULT_STREAM_OPEN_TIMEOUT_S,
        0.01,
    ) == (600.0, 0.01)


@pytest.mark.asyncio
async def test_guarded_responses_extends_progress_deadline_above_default(monkeypatch) -> None:
    captured_timeouts: list[float] = []
    real_bounded = response_recovery.bounded

    async def spy_bounded(awaitable, seconds):
        captured_timeouts.append(seconds)
        return await real_bounded(awaitable, seconds)

    monkeypatch.setattr(response_recovery, "bounded", spy_bounded)

    async def events():
        yield SimpleNamespace(
            type="response.completed",
            sequence_number=1,
            response=SimpleNamespace(id="resp_1", status="completed"),
        )

    progress = response_recovery._SemanticProgress()
    out = [
        ev
        async for ev in response_recovery.guarded_responses(
            events(), progress=progress, idle_s=600.0
        )
    ]
    assert len(out) == 1
    assert captured_timeouts
    assert captured_timeouts[0] > 500.0


@pytest.mark.asyncio
async def test_labeled_step_use_short_final_idle_timeout_false_uses_full_budget(
    monkeypatch,
) -> None:
    monkeypatch.setattr(labeled_step, "_FINAL_LABEL_IDLE_TIMEOUT_S", 0.01)
    monkeypatch.setattr(labeled_step, "_MODEL_PROGRESS_IDLE_TIMEOUT_S", 1.0)
    monkeypatch.setattr(labeled_step, "_STREAM_OPEN_TIMEOUT_S", 1.0)

    async def slow_stream():
        yield SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="FINAL\nPart 1 "), finish_reason=None)],
            usage=None,
        )
        await asyncio.sleep(0.05)
        yield SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="Part 2"), finish_reason="stop")],
            usage=None,
        )

    class _FakeClient:
        class chat:
            class completions:
                @staticmethod
                async def create(**_kwargs):
                    return slow_stream()

    step = await labeled_step.run_labeled_step(
        client=_FakeClient(),
        model="gpt-test",
        messages=[{"role": "user", "content": "write"}],
        completion_kwargs={},
        tool_schemas=None,
        allowed_labels=("FINAL",),
        final_labels=frozenset({"FINAL"}),
        tool_label=None,
        stream=StreamBus(),
        source="test",
        stage="report",
        iter_meta={},
        use_short_final_idle_timeout=False,
    )
    assert step.label == "FINAL"
    assert step.text == "Part 1 Part 2"
    assert step.stream_idle_timeout is False
