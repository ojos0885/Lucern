"""Tests for NotebookSummarizeAgent — extra_headers forwarding."""

from __future__ import annotations

import pytest

from deeptutor.services.llm.config import LLMConfig


def _make_cfg(**overrides):
    defaults = dict(
        model="gpt-4o-mini",
        api_key="test-key",
        base_url="https://api.example.com/v1",
        binding="openai",
        provider_name="openai",
        provider_mode="standard",
    )
    defaults.update(overrides)
    return LLMConfig(**defaults)


def test_summarize_agent_stores_extra_headers(monkeypatch) -> None:
    """Agent should pick up extra_headers from LLMConfig."""
    cfg = _make_cfg(extra_headers={"X-Gateway": "prod"})
    monkeypatch.setattr(
        "deeptutor.agents.notebook.summarize_agent.get_llm_config",
        lambda: cfg,
    )

    from deeptutor.agents.notebook.summarize_agent import NotebookSummarizeAgent

    agent = NotebookSummarizeAgent(language="en")
    assert agent.extra_headers == {"X-Gateway": "prod"}


def test_summarize_agent_empty_extra_headers(monkeypatch) -> None:
    """Agent should default to empty dict when config has no extra_headers."""
    cfg = _make_cfg()
    monkeypatch.setattr(
        "deeptutor.agents.notebook.summarize_agent.get_llm_config",
        lambda: cfg,
    )

    from deeptutor.agents.notebook.summarize_agent import NotebookSummarizeAgent

    agent = NotebookSummarizeAgent(language="en")
    assert agent.extra_headers == {}


@pytest.mark.asyncio
async def test_summarize_agent_forwards_extra_headers(monkeypatch) -> None:
    """extra_headers must reach the underlying llm_stream call."""
    cfg = _make_cfg(extra_headers={"X-Gateway": "prod"})
    monkeypatch.setattr(
        "deeptutor.agents.notebook.summarize_agent.get_llm_config",
        lambda: cfg,
    )
    captured: dict[str, object] = {}

    async def _fake_llm_stream(**kwargs):
        captured.update(kwargs)
        yield "summary text"

    monkeypatch.setattr(
        "deeptutor.agents.notebook.summarize_agent.llm_stream",
        _fake_llm_stream,
    )

    from deeptutor.agents.notebook.summarize_agent import NotebookSummarizeAgent

    agent = NotebookSummarizeAgent(language="en")
    chunks: list[str] = []
    async for c in agent.stream_summary(
        title="Test",
        record_type="chat",
        user_query="What is X?",
        output="X is Y.",
    ):
        chunks.append(c)

    assert "".join(chunks) == "summary text"
    assert captured.get("extra_headers") == {"X-Gateway": "prod"}


@pytest.mark.asyncio
async def test_summarize_agent_omits_extra_headers_when_empty(monkeypatch) -> None:
    """When no extra_headers configured, they should not appear in kwargs."""
    cfg = _make_cfg()
    monkeypatch.setattr(
        "deeptutor.agents.notebook.summarize_agent.get_llm_config",
        lambda: cfg,
    )
    captured: dict[str, object] = {}

    async def _fake_llm_stream(**kwargs):
        captured.update(kwargs)
        yield "ok"

    monkeypatch.setattr(
        "deeptutor.agents.notebook.summarize_agent.llm_stream",
        _fake_llm_stream,
    )

    from deeptutor.agents.notebook.summarize_agent import NotebookSummarizeAgent

    agent = NotebookSummarizeAgent(language="en")
    async for _ in agent.stream_summary(
        title="T",
        record_type="chat",
        user_query="q",
        output="o",
    ):
        pass

    assert "extra_headers" not in captured


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["complete", "error", "close"])
async def test_summary_operation_has_real_session_and_closes_provider(monkeypatch, tmp_path, ending):
    from types import SimpleNamespace as NS
    from deeptutor.services.llm import metrics, usage_ledger
    from deeptutor.services.llm.attribution import call_attribution_scope, current_call_attribution
    from deeptutor.agents.notebook import summarize_agent

    monkeypatch.setattr(summarize_agent, "get_llm_config", lambda: _make_cfg())
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.db")
    operations, closed = [], []

    async def stream(**kwargs):
        operations.append(metrics.current_operation.get())
        meter = metrics.CallMeasurement(model=kwargs['model'])
        status = "interrupted"
        try:
            yield "归一化常数为21/4。"
            if ending == "error":
                status = "failed"
                raise RuntimeError("provider failure")
            status = "completed"
        finally:
            meter.finish(NS(model=kwargs['model'], usage={"prompt_tokens": 10, "completion_tokens": 5}), status=status)
            closed.append(True)

    monkeypatch.setattr(summarize_agent, "llm_stream", stream)
    agent = summarize_agent.NotebookSummarizeAgent(language="zh")
    with call_attribution_scope(operation_id="outer", task_kind="parent"):
        generator = agent.stream_summary(title="归一化", record_type="chat", user_query="求c", output="c=21/4",
            metadata={"session_id": "actual-session", "material_id": "material-real", "private_text": "must not enter ledger"})
        assert await anext(generator) == "归一化常数为21/4。"
        if ending == "close":
            await generator.aclose()
        elif ending == "error":
            with pytest.raises(RuntimeError, match="provider failure"):
                await anext(generator)
        else:
            with pytest.raises(StopAsyncIteration):
                await anext(generator)
        assert current_call_attribution() == {"operation_id": "outer", "task_kind": "parent"}
    assert closed == [True]
    assert metrics.current_usage.get() is None and metrics.current_operation.get() is None
    rows = usage_ledger.usage_records(0, 9999999999)
    assert len(rows) == 1 and rows[0]['session_id'] == 'actual-session' and rows[0]['turn_id'] == ''
    call = rows[0]['summaries'][0]['call_details'][0]
    assert call['task_kind'] == 'notebook_summary' and call['prompt_version'] == 'notebook-summary-v1'
    assert call['source_reference'] == {'material_id': 'material-real'}
    assert call['total_tokens'] == 15 and call['operation_id'] != 'outer'
    assert operations[0].receipt()['status'] == {'complete': 'completed', 'error': 'failed', 'close': 'cancelled'}[ending]
