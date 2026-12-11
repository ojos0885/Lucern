"""Tests for M10-Fast §2 ExploreContext Buckets 0–3 deterministic fast pass."""

from __future__ import annotations

from typing import Any

import pytest

from deeptutor.agents.loop.deterministic_audit import get_evidence_ledger
from deeptutor.capabilities.explore_context import ExploreContextCapability
from deeptutor.capabilities.explore_context import explorer as explorer_mod
from deeptutor.capabilities.explore_context.capability import classify_explore_strategy
from deeptutor.capabilities.protocol import PromptBlock
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEventType
from deeptutor.runtime.stream_bus import StreamBus
from tests.capabilities.test_explore_context_capability import (
    _FakeChunk,
    _FakeClient,
    _FakeDelta,
)


def _ctx(query: str = "解释本页公式", **metadata: Any) -> UnifiedContext:
    manifest = metadata.pop("_manifest", "")
    return UnifiedContext(
        session_id="fast-pass",
        user_message=query,
        source_manifest=manifest,
        metadata=metadata,
    )


def test_bucket_classification_and_patch20_has_sources() -> None:
    cap = ExploreContextCapability()
    assert cap.owned_tools == ()

    # Bucket 0: stale carried sources, empty fresh_source_ids, no explicit ref
    b0 = classify_explore_strategy(
        _ctx(
            source_index={"at-old": "Long old attachment " * 300},
            fresh_source_ids=[],
        )
    )
    assert b0.bucket == "bucket0_skip"
    assert b0.has_sources is True  # Patch #20: non-hs/pg

    # Bucket 1: short fresh sources <= 16,000 chars
    b1 = classify_explore_strategy(
        _ctx(
            source_index={"at-short": "Short note $x+1=2$."},
            fresh_source_ids=["at-short"],
        )
    )
    assert b1.bucket == "bucket1_direct" and b1.has_sources is True

    # Bucket 2: long non-isolated sources > 16,000 chars -> local extraction (BM25 + search_units)
    b2 = classify_explore_strategy(
        _ctx(
            source_index={"rd-book-r1-4": "[Page 4]\nTheorem 1.1\n$$\nE = mc^2\n$$\n" * 600},
            fresh_source_ids=["rd-book-r1-4"],
        )
    )
    assert b2.bucket == "bucket2_local_extract" and b2.has_sources is True

    # Bucket 3: large hs-* transcript -> fast_loop + physical isolation (has_sources=False)
    b3 = classify_explore_strategy(
        _ctx(
            source_index={"hs-1": "Transcript line\n" * 400},
            history_references=["hs-1"],
        )
    )
    assert b3.bucket == "bucket3_explorer" and b3.has_sources is False


@pytest.mark.asyncio
async def test_bucket0_skips_preloop_zero_llm_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_if_called(*_a: Any, **_kw: Any):
        raise AssertionError("Bucket 0 must never call any LLM")

    monkeypatch.setattr(explorer_mod, "llm_stream", fail_if_called)
    monkeypatch.setattr(explorer_mod, "build_openai_client", fail_if_called)

    cap = ExploreContextCapability()
    ctx = _ctx(
        source_index={"at-stale": "Very long carried doc " * 400},
        fresh_source_ids=[],
    )
    result = await cap.pre_loop(ctx, StreamBus(), usage=None)
    assert result is None
    lat = ctx.extension("turn_latency")
    assert lat["explore_path"] == "bucket0_skip"
    assert "explore_ms" in lat


@pytest.mark.asyncio
async def test_bucket1_direct_inject_wraps_untrusted_and_skips_llm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*_a: Any, **_kw: Any):
        raise AssertionError("Bucket 1 must never call any LLM")

    monkeypatch.setattr(explorer_mod, "llm_stream", fail_if_called)
    monkeypatch.setattr(explorer_mod, "build_openai_client", fail_if_called)

    cap = ExploreContextCapability()
    ctx = _ctx(
        source_index={"at-1": "Short formula: $a^2 + b^2 = c^2$."},
        fresh_source_ids=["at-1"],
        _manifest="[Attached Sources]\n- id=at-1 type=attachment",
    )
    block = await cap.pre_loop(ctx, StreamBus(), usage=None)
    assert isinstance(block, PromptBlock)
    assert "<untrusted_document" in block.content
    assert "a^2 + b^2 = c^2" in block.content
    assert ctx.extension("turn_latency")["explore_path"] == "bucket1_direct"
    assert "at-1" in get_evidence_ledger(ctx).allowed_source_ids


@pytest.mark.asyncio
async def test_bucket2_deterministic_rag_emits_read_source_and_preserves_formula_neighbors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*_a: Any, **_kw: Any):
        raise AssertionError("Bucket 2 must execute deterministically with 0 LLM calls")

    monkeypatch.setattr(explorer_mod, "llm_stream", fail_if_called)
    monkeypatch.setattr(explorer_mod, "build_openai_client", fail_if_called)

    # Exceed 16,000 chars so classify_explore_strategy selects bucket2_local_extract.
    # Page 4 holds the matching query and an unclosed `$$` math fence -> ±1 guard pulls Page 5!
    filler = "Background notation and introductory remarks about sample spaces.\n" * 65
    p1 = "Page 1 general preface.\n" + filler
    p2 = "Page 2 definitions.\n" + filler
    p3 = "Page 3 axioms.\n" + filler
    p4 = "Page 4 conditional probability definition:\n$$\nP(B\\mid A) = \\frac{P(A \\cap B)}{P(A)}"
    p5 = "$$\nwhere P(A) > 0 is required for normalization on page 5."
    p6 = "Page 6 unrelated historical note.\n" + filler

    cap = ExploreContextCapability()
    ctx = _ctx(
        query="conditional probability definition",
        source_index={
            "rd-mat7-r1-1": p1,
            "rd-mat7-r1-2": p2,
            "rd-mat7-r1-3": p3,
            "rd-mat7-r1-4": p4,
            "rd-mat7-r1-5": p5,
            "rd-mat7-r1-6": p6,
        },
        fresh_source_ids=["rd-mat7-r1-1", "rd-mat7-r1-2", "rd-mat7-r1-3", "rd-mat7-r1-4", "rd-mat7-r1-5", "rd-mat7-r1-6"],
        _manifest="[Attached Sources]\n- id=rd-mat7-r1-4 type=reading name='notes.pdf'",
    )
    bus = StreamBus()
    block = await cap.pre_loop(ctx, bus, usage=None)
    events = list(bus._history)

    assert isinstance(block, PromptBlock)
    assert "P(B\\mid A)" in block.content
    assert "P(A) > 0 is required" in block.content  # +1 cross-page formula guard pulled page 5
    assert ctx.extension("turn_latency")["explore_path"] == "bucket2_local_extract"

    tool_results = [e for e in events if e.type == StreamEventType.TOOL_RESULT]
    assert tool_results
    assert all(e.metadata["tool"] == "read_source" for e in tool_results)
    assert "rd-mat7-r1-4" in get_evidence_ledger(ctx).allowed_source_ids
    assert {4, 5}.issubset(get_evidence_ledger(ctx).all_allowed_pages())


@pytest.mark.asyncio
async def test_bucket3_enforces_max_2_rounds_and_8s_timeout_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert explorer_mod.MAX_LOOP_ROUNDS == 2
    assert explorer_mod.EXPLORE_TIMEOUT_SECONDS == 8.0

    monkeypatch.setattr(explorer_mod, "EXPLORE_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(explorer_mod, "can_use_native_tool_calling", lambda **_kw: True)

    async def hang_create(**_kwargs: Any):
        import asyncio

        await asyncio.sleep(5.0)
        return _FakeClient([[_FakeChunk(_FakeDelta(content="too late"))]])

    class _HangingCompletions:
        async def create(self, **kwargs: Any):
            return await hang_create(**kwargs)

    hanging_client = type(
        "_HangClient", (), {"chat": type("_Chat", (), {"completions": _HangingCompletions()})()}
    )()
    monkeypatch.setattr(explorer_mod, "build_openai_client", lambda _cfg: hanging_client)

    cap = ExploreContextCapability()
    ctx = _ctx(
        query="what happened in transcript?",
        source_index={"hs-session-1": "User asked about Markov chains.\n" * 200},
        history_references=["session-1"],
    )
    block = await cap.pre_loop(ctx, StreamBus(), usage=None)
    assert isinstance(block, PromptBlock)
    assert "<untrusted_document" in block.content
    assert ctx.extension("turn_latency")["explore_timed_out"] is True
    assert ctx.extension("turn_latency")["explore_path"] == "bucket3_explorer"
