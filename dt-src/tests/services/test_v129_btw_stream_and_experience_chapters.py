"""Tests for v1.2.9 Reader Speed UX backend:
- POST /api/chat/btw/stream (true SSE streaming, prereq concepts, zero-tool lightweight path,
  analogy_directive slot, cancellation safety, offline fallback, zero DB/FSRS mutation)
- 3 flagship open experience chapters (Lagrange MVT, Eigenvalues & Diagonalization, CLT)
  with pre-embedded click-to-ask hooks and native 3-page HD PDF ingestion.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sqlite3
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers.btw import router as btw_router
from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.services.llm import LLMConfigError
from deeptutor.services.practice import sample_packs as samples
from deeptutor.services.session import btw_service
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _parse_sse(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def test_btw_stream_endpoint_emits_true_deltas_strips_think_and_parses_prereqs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_kwargs: dict[str, Any] = {}

    async def fake_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        captured_kwargs["prompt"] = prompt
        captured_kwargs["system_prompt"] = system_prompt
        captured_kwargs["kwargs"] = kwargs
        chunks = [
            "<thi",
            "nk>internal scratchpad</thi",
            "nk>闭区间 $[a,b]$ 连续保证端点不跳变，",
            "开区间 $(a,b)$ 可导保证内部有平滑切线 [p.2]。",
            "\n[[PRE",
            "REQ]] 罗尔定理 | 导数斜率 $f'(\\xi)$ | 最值定理",
        ]
        for ch in chunks:
            await asyncio.sleep(0)
            yield ch

    monkeypatch.setattr(btw_service, "stream", fake_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    app = FastAPI()
    app.include_router(btw_router, prefix="/api/chat")
    client = TestClient(app)

    resp = client.post(
        "/api/chat/btw/stream",
        json={
            "question": "为什么必须闭区间连续、开区间可导？",
            "context_excerpt": "拉格朗日中值定理",
            "locator": "2",
            "analogy_directive": "用高速公路区间测速做类比",
            "language": "zh",
        },
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]

    events = _parse_sse(resp.text)
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert names[-1] == "done"
    delta_events = [data["text"] for name, data in events if name == "delta"]
    assert len(delta_events) >= 2
    joined_delta = "".join(delta_events)
    assert "<think>" not in joined_delta
    assert "internal scratchpad" not in joined_delta
    assert "[[PREREQ]]" not in joined_delta
    assert "闭区间 $[a,b]$ 连续" in joined_delta

    meta = events[0][1]
    assert meta["locator"] == 2
    assert meta["mode"] == "fast_intuition"
    assert meta["analogy_applied"] is True

    done = events[-1][1]
    assert done["status"] == "ok"
    assert done["source"] == "llm"
    assert 2 <= len(done["prereq_concepts"]) <= 3
    labels = [c["label"] for c in done["prereq_concepts"]]
    assert "罗尔定理" in labels
    assert any("f'(\\xi)" in lbl for lbl in labels)

    # Zero-tool lightweight routing & analogy directive injection
    assert captured_kwargs["kwargs"]["tools"] is None
    assert captured_kwargs["kwargs"]["max_retries"] == 0
    assert "高速公路区间测速" in captured_kwargs["system_prompt"]


@pytest.mark.asyncio
async def test_btw_stream_synthesizes_prereqs_when_llm_omits_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        yield "特征向量在矩阵变换下保持原直线方向不变，只发生倍率 $\\lambda$ 的伸缩。"

    monkeypatch.setattr(btw_service, "stream", fake_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    events = []
    async for ev in btw_service.stream_btw_question(
        question="特征向量在几何上为什么不拐弯？",
        language="zh",
    ):
        events.append(ev)

    done = [ev["data"] for ev in events if ev["event"] == "done"][0]
    assert done["status"] == "ok"
    assert 2 <= len(done["prereq_concepts"]) <= 3
    assert all(c["id"] and c["label"] and c["question"] for c in done["prereq_concepts"])


@pytest.mark.asyncio
async def test_btw_stream_cancellation_closes_upstream_generator_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed = False

    async def slow_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        nonlocal closed
        try:
            yield "第一段"
            await asyncio.sleep(5)
            yield "不会到达"
        finally:
            closed = True

    monkeypatch.setattr(btw_service, "stream", slow_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    gen = btw_service.stream_btw_question(question="测试取消安全性", language="zh")
    first = await gen.__anext__()
    assert first["event"] == "meta"
    second = await gen.__anext__()
    assert second["event"] == "delta"
    await gen.aclose()
    assert closed is True


@pytest.mark.asyncio
async def test_btw_stream_offline_experience_fallback_and_generic_no_llm(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Force unconfigured LLM path using the real stream sentinel
    monkeypatch.setattr(btw_service, "stream", btw_service._ORIGINAL_STREAM)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: False)

    # 1. Experience chapter question -> instant prebaked_offline answer + 3 prereqs
    exp_events = [
        ev
        async for ev in btw_service.stream_btw_question(
            question="为什么必须闭区间连续、开区间可导？",
            context_excerpt="拉格朗日中值定理",
            locator="2",
            language="zh",
        )
    ]
    exp_done = [ev["data"] for ev in exp_events if ev["event"] == "done"][0]
    assert exp_done["status"] == "ok"
    assert exp_done["source"] == "prebaked_offline"
    assert "闭区间" in exp_done["answer"]
    assert len(exp_done["prereq_concepts"]) == 3

    # 2. Generic unconfigured question -> graceful no_llm_configured fallback with copyable_prompt
    gen_events = [
        ev
        async for ev in btw_service.stream_btw_question(
            question="Explain quantum chromodynamics confinement in one paragraph",
            language="en",
            chat_db_path=tmp_path / "missing.db",
            learning_db_path=tmp_path / "missing_mastery.db",
        )
    ]
    gen_done = [ev["data"] for ev in gen_events if ev["event"] == "done"][0]
    assert gen_done["status"] == "no_llm_configured"
    assert gen_done["source"] == "fallback"
    assert gen_done["copyable_prompt"]
    assert not (tmp_path / "missing.db").exists()
    assert not (tmp_path / "missing_mastery.db").exists()


@pytest.mark.asyncio
async def test_btw_stream_handles_llm_config_error_and_never_lowers_reasoning_effort(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_kwargs: dict[str, Any] = {}

    class _FakeCfg:
        model = "deepseek-r1"
        provider_name = "deepseek"
        binding = "deepseek"
        effective_url = None
        base_url = None
        reasoning_effort = "low"

    async def fake_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        seen_kwargs.update(kwargs)
        yield "直观结论：中心极限定理来自独立误差的组合抵消。"

    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: _FakeCfg())
    monkeypatch.setattr(btw_service, "stream", fake_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    _ = [ev async for ev in btw_service.stream_btw_question(question="为什么会出现钟形曲线？", language="zh")]
    assert seen_kwargs.get("reasoning_effort") == "medium"

    # Also verify LLMConfigError fallback mid-call
    async def broken_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        if False:
            yield ""
        raise LLMConfigError("missing api key")

    monkeypatch.setattr(btw_service, "stream", broken_stream)
    err_events = [
        ev async for ev in btw_service.stream_btw_question(question="任意普通问题", language="zh")
    ]
    err_done = [ev["data"] for ev in err_events if ev["event"] == "done"][0]
    assert err_done["status"] == "no_llm_configured"
    assert err_done["copyable_prompt"]


@pytest.mark.asyncio
@pytest.mark.parametrize("pack_id", samples.OPEN_EXPERIENCE_CHAPTER_IDS)
async def test_open_experience_chapters_install_native_pdf_hooks_and_clean_removal(
    tmp_path: Path, pack_id: str
) -> None:
    db_path = tmp_path / "experience.db"
    SQLiteSessionStore(db_path)
    reading_root = tmp_path / "reading"
    catalog = ReadingCatalogStore(reading_root)
    store = ReadingStore(reading_root)

    expected_pages = int(samples.OPEN_EXPERIENCE_CHAPTERS[pack_id]["page_count"])
    status_zh = samples.get_sample_packs_status(
        db_path, reading_store=store, catalog=catalog, language="zh"
    )
    meta = next(p for p in status_zh["packs"] if p["pack_id"] == pack_id)
    assert meta["experience_chapter"] is True
    assert meta["page_count"] == expected_pages
    assert len(meta["quick_hooks"]) == 3
    assert all(h["label"] and h["prompt"] and 1 <= h["locator"] <= expected_pages for h in meta["quick_hooks"])

    zh_res = await samples.install_sample_pack(
        pack_id, db_path=db_path, reading_store=store, catalog=catalog, language="zh"
    )
    en_res = await samples.install_sample_pack(
        pack_id, db_path=db_path, reading_store=store, catalog=catalog, language="en"
    )
    assert zh_res["material_id"] != en_res["material_id"]
    assert len(zh_res["quick_hooks"]) == 3
    assert len(en_res["quick_hooks"]) == 3

    for lang_key, res in (("zh", zh_res), ("en", en_res)):
        mat_id = res["material_id"]
        manifest = store.manifest(mat_id)
        assert manifest.render_mode == "pdf"
        assert manifest.has_raw_view is True
        assert manifest.unit_count == expected_pages
        assert len(store.outline(mat_id)) == expected_pages
        (ann,) = store.annotations(mat_id)
        assert ann.locator == 1
        assert ann.quote in store.unit_text(mat_id, 1)
        hooks_key = f"quick_hooks_{lang_key}"
        for hook in samples.OPEN_EXPERIENCE_CHAPTERS[pack_id][hooks_key]:
            page_txt = store.unit_text(mat_id, int(hook["locator"]))
            assert hook["highlight_quote"] in page_txt

        with sqlite3.connect(db_path) as conn:
            q_rows = conn.execute(
                "SELECT question_id, section_title FROM notebook_entries WHERE material_id=? ORDER BY section_title",
                (mat_id,),
            ).fetchall()
        assert len(q_rows) == 3
        assert all(row[1] in {f"p.{n}" for n in range(1, expected_pages + 1)} for row in q_rows)

    # Idempotent reopen returns identical descriptor
    zh_again = await samples.install_sample_pack(
        pack_id, db_path=db_path, reading_store=store, catalog=catalog, language="zh"
    )
    assert zh_again == zh_res

    cleaned = samples.remove_sample_packs(
        db_path=db_path, reading_store=store, catalog=catalog, pack_id=pack_id
    )
    assert cleaned["removed_materials"] == 2
    assert cleaned["removed_questions"] == 6


@pytest.mark.asyncio
async def test_btw_stream_forwards_clean_base64_str_for_openai_and_anthropic_vision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: image_base64 must pass raw base64 str (not bytes) into llm.factory._apply_inline_image_data."""
    from deeptutor.services.llm.factory import _apply_inline_image_data

    sample_png_b64 = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    seen_kwargs: dict[str, Any] = {}

    async def fake_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        seen_kwargs.update(kwargs)
        yield "这张公式截图标注了拉格朗日中值定理的割线斜率。"

    monkeypatch.setattr(btw_service, "stream", fake_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    _ = [
        ev
        async for ev in btw_service.stream_btw_question(
            question="解释框选公式",
            image_base64=f"data:image/jpeg;base64,{sample_png_b64}",
            image_mime_type="image/png",
            language="zh",
        )
    ]

    assert isinstance(seen_kwargs["image_data"], str)
    assert seen_kwargs["image_data"] == sample_png_b64
    assert seen_kwargs["image_mime_type"] == "image/jpeg"

    openai_msgs = _apply_inline_image_data(
        [{"role": "user", "content": "explain"}],
        binding="openai",
        model="gpt-4o",
        image_data=seen_kwargs["image_data"],
        image_mime_type=seen_kwargs["image_mime_type"],
    )
    url = openai_msgs[0]["content"][1]["image_url"]["url"]
    assert url == f"data:image/jpeg;base64,{sample_png_b64}"
    assert "b'" not in url and 'b"' not in url

    anthropic_msgs = _apply_inline_image_data(
        [{"role": "user", "content": "explain"}],
        binding="anthropic",
        model="claude-3-7-sonnet",
        image_data=seen_kwargs["image_data"],
        image_mime_type=seen_kwargs["image_mime_type"],
    )
    serialized = json.dumps(anthropic_msgs)
    assert sample_png_b64 in serialized


def test_parse_prereq_concepts_preserves_pipes_inside_math_and_normalizes_delimiters() -> None:
    """Regression: pipes inside $P(A|B)$ and $|x|$ must never be split into broken fragments."""
    raw = r"条件概率 $P(A|B)$ | 绝对值 $|x|$ | 切线斜率 `\(f'(\xi)\)`"
    items = btw_service._parse_prereq_concepts(
        raw,
        question="test",
        context_excerpt=None,
        page_excerpt="",
        language="zh",
    )
    labels = [item["label"] for item in items]
    assert labels == [
        r"条件概率 $P(A|B)$",
        r"绝对值 $|x|$",
        r"切线斜率 $f'(\xi)$",
    ]


@pytest.mark.asyncio
async def test_btw_stream_llm_config_error_offline_fallback_applies_spoiler_firewall(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: LLMConfigError offline experience fallback must still run _apply_spoiler_firewall."""
    called = False

    def spy_firewall(answer: str, **kwargs: Any) -> tuple[str, bool, str]:
        nonlocal called
        called = True
        return ("受保护提示：请先检查端点连续性与内部可导性。", True, "防剧透已生效")

    async def broken_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        if False:
            yield ""
        raise LLMConfigError("no key")

    monkeypatch.setattr(btw_service, "stream", broken_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)
    monkeypatch.setattr(btw_service, "_apply_spoiler_firewall", spy_firewall)

    events = [
        ev
        async for ev in btw_service.stream_btw_question(
            question="为什么拉格朗日中值定理必须闭区间连续？",
            language="zh",
        )
    ]
    done = [ev["data"] for ev in events if ev["event"] == "done"][0]
    assert called is True
    assert done["spoiler_guarded"] is True
    assert done["spoiler_notice"] == "防剧透已生效"
    assert "受保护提示" in done["answer"]


def test_experience_chapter_pdfs_load_authentic_textbooks_without_replacement_glyphs() -> None:
    """Open-source textbook experience PDFs must parse cleanly with zero replacement glyphs or empty pages."""
    for pid, spec in samples.OPEN_EXPERIENCE_CHAPTERS.items():
        for zh in (True, False):
            pdf_bytes, prepared, _ = samples._render_experience_chapter_pdf(spec, zh=zh)
            assert pdf_bytes.startswith(b"%PDF-")
            assert len(prepared.extraction.units) == int(spec["page_count"])
            assert not prepared.extraction.scan_empty_pages, f"{pid} zh={zh} has empty pages"
            for unit in prepared.extraction.units:
                assert "\ufffd" not in unit, f"{pid} zh={zh} contains U+FFFD replacement glyph"


@pytest.mark.asyncio
async def test_btw_stream_integrates_analogy_bridge_and_respects_scene_silence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Cross-Boost integration: /btw/stream auto-compiles Analogy Bridge when configured and stays 0-char silent on paper / page_lookup."""
    from deeptutor.services.settings import cognitive_profile as cp

    profile = cp.UnifiedLearningProfile(
        initialized=True,
        cognitive_band="undergrad_exam",
        learning_worldview=cp.LearningWorldviewPrefs(
            presets=["game_systems"],
            analogy_strength="auto",
        ),
    )
    monkeypatch.setattr(cp, "get_account_learning_profile", lambda: profile)

    reading_root = tmp_path / "reading"
    paper_id = "abcdef123456"
    paper_dir = reading_root / paper_id
    paper_dir.mkdir(parents=True)
    (paper_dir / "manifest.json").write_text(
        json.dumps({"material_id": paper_id, "material_kind": "paper"}),
        encoding="utf-8",
    )

    seen_prompts: list[str] = []

    async def fake_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        seen_prompts.append(system_prompt)
        yield "直观解释完成。"

    monkeypatch.setattr(btw_service, "stream", fake_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    # 1. Structural question without paper/lookup -> analogy bridge enabled
    events_active = [
        ev
        async for ev in btw_service.stream_btw_question(
            question="特征值和特征向量的本质直觉是什么？",
            language="zh",
            reading_root=reading_root,
        )
    ]
    assert events_active[0]["data"]["analogy_applied"] is True
    assert "ANALOGY_BRIDGE" in seen_prompts[-1]

    # 2. Same user + page_lookup -> strict scene silence
    events_lookup = [
        ev
        async for ev in btw_service.stream_btw_question(
            question="特征值这个定义在书上第几页？",
            language="zh",
            reading_root=reading_root,
        )
    ]
    assert events_lookup[0]["data"]["analogy_applied"] is False
    assert "ANALOGY_BRIDGE" not in seen_prompts[-1]

    # 3. Same user + material_kind == "paper" -> strict scene silence
    events_paper = [
        ev
        async for ev in btw_service.stream_btw_question(
            question="为什么注意力矩阵里特征值分布会集中？",
            material_id=paper_id,
            language="zh",
            reading_root=reading_root,
        )
    ]
    assert events_paper[0]["data"]["analogy_applied"] is False
    assert "ANALOGY_BRIDGE" not in seen_prompts[-1]


@pytest.mark.asyncio
async def test_btw_stream_retry_resets_splitter_after_unclosed_think_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: retry after an unclosed <think> on attempt 1 must reset _FastStreamSplitter."""
    calls: list[int] = []

    async def fake_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        calls.append(int(kwargs.get("max_tokens") or 0))
        if len(calls) == 1:
            yield "<think>reasoning spent entire budget before closing tag"
            return
        yield "切线斜率等于两端点割线斜率 [p.3]。\n[[PREREQ]] 罗尔定理 | 闭区间连续"

    monkeypatch.setattr(btw_service, "stream", fake_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    events = [
        ev
        async for ev in btw_service.stream_btw_question(
            question="解释拉格朗日中值定理的几何意义",
            locator=3,
            language="zh",
        )
    ]
    done = [ev["data"] for ev in events if ev["event"] == "done"][0]
    assert len(calls) == 2
    assert calls[1] >= btw_service._REASONING_BTW_RETRY_MAX_TOKENS
    assert "切线斜率等于两端点割线斜率" in done["answer"]
    assert len(done["prereq_concepts"]) >= 2


def test_offline_experience_fast_reply_covers_all_18_open_textbook_hooks() -> None:
    """All 3 open-source textbook chapters x 3 hooks x (zh, en) must match accurate offline replies."""
    from deeptutor.services.practice.sample_packs import OPEN_EXPERIENCE_CHAPTERS

    for pack_id, spec in OPEN_EXPERIENCE_CHAPTERS.items():
        for lang, key in (("zh", "quick_hooks_zh"), ("en", "quick_hooks_en")):
            for hook in spec[key]:
                hit = btw_service._match_offline_experience_fast_reply(
                    question=hook["prompt"],
                    context_excerpt=hook["highlight_quote"],
                    page_excerpt=hook["highlight_quote"],
                    page_num=hook["locator"],
                    language=lang,  # type: ignore[arg-type]
                )
                assert hit is not None, f"Offline fallback missed {pack_id}/{lang}/{hook['id']}"
                answer, prereqs = hit
                assert answer.strip()
                assert prereqs
                if hook["id"] == "mvt-counterexample":
                    assert "|x|" in answer, f"Wrong MVT counterexample reply for {lang}: {answer}"
                elif hook["id"] == "mvt-auxiliary":
                    assert "h(x)" in answer, f"Stale MVT auxiliary notation for {lang}: {answer}"
                elif hook["id"] == "clt-failure":
                    assert ("柯西" in answer) or ("Cauchy" in answer)


def test_whiteboard_causal_tree_normalizer_handles_node_and_condition_product_keys() -> None:
    """Regression: offline causal_dependency_tree schemas with 'node' or 'condition'/'product' must never emit 节点 1."""
    from deeptutor.learning.whiteboard_compiler import MicroChartDataNormalizer

    fermat_spec = MicroChartDataNormalizer._normalize_causal_tree(
        {
            "root": "极值点",
            "children": [
                {
                    "node": "导数为零",
                    "children": [{"node": "闭区间端点值相等", "children": [{"node": "罗尔定理成立"}]}],
                }
            ],
        },
        "费马引理与罗尔定理的因果关系",
        {},
        lang="zh",
    )
    labels = [n.label_zh for n in fermat_spec.nodes]
    assert labels == ["极值点", "导数为零", "闭区间端点值相等", "罗尔定理成立"]

    chem_spec = MicroChartDataNormalizer._normalize_causal_tree(
        {
            "root": "卤代烃",
            "branches": [
                {"condition": "水溶液", "product": "醇"},
                {"condition": "醇溶液", "product": "烯烃"},
            ],
        },
        "卤代烃反应条件与产物",
        {},
        lang="zh",
    )
    assert [n.label_zh for n in chem_spec.nodes] == ["卤代烃", "醇", "烯烃"]
    assert [e.edge_label_zh for e in chem_spec.edges] == ["水溶液", "醇溶液"]


@pytest.mark.asyncio
async def test_reasoning_reader_finishes_late_first_delta_without_restarting(monkeypatch):
    from types import SimpleNamespace

    clock = [100.0]
    calls = []
    cfg = SimpleNamespace(model="deepseek-ai/DeepSeek-V4.1-Flash", reasoning_effort="high")

    async def late_stream(**kwargs):
        calls.append(kwargs)
        clock[0] += 89
        yield "只有两个时刻的读数，不能据此确定中间任意时刻的水位。" * 3
        clock[0] += 3
        yield "还需同一基准下的中间观测。"

    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: cfg)
    monkeypatch.setattr(btw_service, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)
    monkeypatch.setattr(btw_service, "stream", late_stream)
    events = [
        e async for e in btw_service.stream_btw_question(question="中间时刻呢？", language="zh")
    ]
    assert events[-1]["event"] == "done"
    assert "中间观测" in events[-1]["data"]["answer"]
    assert len(calls) == 1 and calls[0].get("reasoning_effort", "high") == "high"


@pytest.mark.asyncio
async def test_reader_timeout_is_explained_without_replaying_request(monkeypatch):
    calls = []

    async def delayed(**kwargs):
        calls.append(kwargs)
        raise TimeoutError()
        yield ""

    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)
    monkeypatch.setattr(btw_service, "stream", delayed)
    events = [e async for e in btw_service.stream_btw_question(question="为什么？", language="zh")]
    assert len(calls) == 1
    assert events[-1]["event"] == "error"
    assert "超时" in events[-1]["data"]["message"]
