"""Figure references need source prose, not image order or a model's transcript."""
import asyncio
from dataclasses import replace

import pytest

from deeptutor.services import reading_hints as h
from tests.reading.test_reading_hints import _material


@pytest.fixture(autouse=True)
def clear_cache():
    h._cache.clear()
    h._inflight.clear()


@pytest.mark.parametrize("source,question,supported", [
    ("[图片 1: image-01.png]", "我为什么看到图1里的边界不同？", False),
    ("![Figure 1](scan.png)", "Why do I see this in Figure 1?", False),
    ('<img alt="图1" src="scan.png">', "我该怎样理解图1？", False),
    ("图1 联合密度的积分区域", "我该怎样理解 Figure 1?", True),
    ("Figure 2–3: domain", "我怎样理解图２－３中的边界？", True),
    ("表2.1 统计结果", "Why do I see this in Table 2.1?", True),
    ("图12 联合密度", "我该怎样理解图1？", False),
    ("图1.2 积分区域", "我该怎样理解图1？", False),
    ("函数是x^2，定义域0<x<1。", "我为什么要固定x再积分？", True),
])
def test_numbered_references_require_the_same_label_in_source_prose(source, question, supported):
    material = replace(_material(), unit_text=source)
    assert h._has_unsupported_source_label(question, material) is not supported


def test_selection_can_support_a_label_but_title_and_transcript_cannot():
    material = replace(_material(), title="图1", transcript=[("assistant", "图1解释了条件")])
    assert h._has_unsupported_source_label("我怎样理解图1？", material)
    assert not h._has_unsupported_source_label("我怎样理解图1？", replace(material, selection="图1 积分区域"))


def test_render_omits_asset_order_without_mutating_source_or_real_caption():
    source = "图2 积分区域\n[图片 1: image-01.png]"
    material = replace(_material(), unit_text=source)
    rendered = h._render(material, True)
    assert "图2 积分区域" in rendered and "图片 1" not in rendered and "image-01.png" not in rendered
    assert material.unit_text == source


@pytest.mark.asyncio
async def test_rejected_model_label_returns_static_placeholder_and_is_cached(monkeypatch):
    material = replace(_material(), unit_text="[图片 1: image-01.png]", transcript=[])
    calls = 0

    async def collect(*args):
        return material

    async def generate(*args):
        nonlocal calls
        calls += 1
        return "我为什么看到图1里的边界不同？"

    monkeypatch.setattr(h, "_collect", collect)
    monkeypatch.setattr(h, "_call_llm", generate)
    monkeypatch.setattr(h, "_response_language", lambda: "zh")
    first, concurrent = await asyncio.gather(h.get_ask_hint("w", "s", 1), h.get_ask_hint("w", "s", 1))
    cached = await h.get_ask_hint("w", "s", 1)
    assert first == concurrent == cached and first["hint"] == "" and calls == 1
    assert set(first) == {"hint", "material_id", "generated_at"}
    await h.get_ask_hint("w", "another-session", 1)
    assert calls == 2


@pytest.mark.asyncio
async def test_transport_failure_recovers_after_brief_cooldown_measured_from_failure(monkeypatch):
    calls = 0
    clock = [100.0]
    monkeypatch.setattr(h.time, "time", lambda: clock[0])
    monkeypatch.setattr(h._hint_cache, "now", lambda: clock[0])

    async def collect(*args):
        return _material()

    async def generate(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            clock[0] += 12.0
            raise asyncio.TimeoutError()
        return "Why do I need a residual connection here?"

    monkeypatch.setattr(h, "_collect", collect)
    monkeypatch.setattr(h, "_call_llm", generate)
    monkeypatch.setattr(h, "_response_language", lambda: "en")
    first = await h.get_ask_hint("w", "s", 1)
    assert first["hint"] == "" and first["generated_at"] == 112.0
    clock[0] = 141.0
    assert await h.get_ask_hint("w", "s", 1) == first
    assert calls == 1
    clock[0] = 143.0
    recovered = await h.get_ask_hint("w", "s", 1)
    assert recovered["hint"] and calls == 2
    assert await h.get_ask_hint("w", "s", 1) == recovered and calls == 2


@pytest.mark.asyncio
async def test_failure_cooldown_is_scoped_to_workspace_and_session(monkeypatch):
    calls = 0

    async def collect(*args):
        return _material()

    async def fail(*args):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0)
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(h, "_collect", collect)
    monkeypatch.setattr(h, "_call_llm", fail)
    first, concurrent = await asyncio.gather(h.get_ask_hint("w", "s", 1), h.get_ask_hint("w", "s", 1))
    assert first == concurrent and first["hint"] == "" and calls == 1
    assert await h.get_ask_hint("w", "s", 1) == first and calls == 1
    await h.get_ask_hint("w", "another-session", 1)
    await h.get_ask_hint("another-workspace", "s", 1)
    assert calls == 3
    assert set(first) == {"hint", "material_id", "generated_at"}


@pytest.mark.asyncio
async def test_completed_rejected_hint_keeps_normal_context_ttl(monkeypatch):
    clock = [100.0]
    calls = 0
    monkeypatch.setattr(h.time, "time", lambda: clock[0])
    monkeypatch.setattr(h._hint_cache, "now", lambda: clock[0])

    async def collect(*args):
        return replace(_material(), unit_text="[图片 1: image-01.png]")

    async def generate(*args):
        nonlocal calls
        calls += 1
        return "我怎样理解图1里的边界？"

    monkeypatch.setattr(h, "_collect", collect)
    monkeypatch.setattr(h, "_call_llm", generate)
    monkeypatch.setattr(h, "_response_language", lambda: "zh")
    first = await h.get_ask_hint("w", "s", 1)
    assert first["hint"] == ""
    clock[0] = 131.0
    assert await h.get_ask_hint("w", "s", 1) == first and calls == 1
    clock[0] = 1901.0
    await h.get_ask_hint("w", "s", 1)
    assert calls == 2


@pytest.mark.asyncio
async def test_selected_passage_failure_is_not_retained_in_cache(monkeypatch):
    calls = 0

    async def collect(*args):
        return replace(_material(), selection="A privately selected passage")

    async def fail(*args):
        nonlocal calls
        calls += 1
        raise asyncio.TimeoutError()

    monkeypatch.setattr(h, "_collect", collect)
    monkeypatch.setattr(h, "_call_llm", fail)
    await h.get_ask_hint("w", "s", 1, "A privately selected passage")
    await h.get_ask_hint("w", "s", 1, "A privately selected passage")
    assert calls == 2 and h._cache == {} and h._inflight == {}
