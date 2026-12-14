"""Unit & integration tests for deterministic scanned-PDF 2-page auto-prefetch
and compact JPEG rendering (Task 2).
"""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

from PIL import Image, ImageDraw
import pytest

from deeptutor.agents.loop.agent_loop import AgentLoop
from deeptutor.agents.loop.deterministic_audit import get_evidence_ledger
from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.agentic.messages import with_transient_model_messages
from deeptutor.runtime.agentic.usage import UsageTracker
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.rag.source_visuals import page_image
from tests._pdf_fixtures import PdfFixture


def _make_scanned_kb(tmp_path: Path, kb_name: str = "calc_kb", num_pages: int = 6) -> tuple[Path, Path]:
    """Create a synthetic multi-page scanned PDF KB (photographic scan texture, no text layer)."""
    import random

    kb_dir = tmp_path / kb_name
    raw = kb_dir / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    pdf_path = raw / "scanned_book.pdf"
    pdf = PdfFixture()
    rng = random.Random(42)
    for pno in range(1, num_pages + 1):
        img_path = tmp_path / f"scan_p{pno}.png"
        # Realistic scanned-paper grain so lossless PNG vs JPEG compression reflects real scans.
        w, h = 600, 840
        raw_pixels = bytes(rng.randint(220, 250) for _ in range(w * h * 3))
        im = Image.frombytes("RGB", (w, h), raw_pixels)
        draw = ImageDraw.Draw(im)
        for row in range(14):
            draw.line((40, 60 + row * 50, 560, 60 + row * 50), fill=(30 + pno * 10, 35, 45), width=2)
        draw.text((50, 25), f"Scanned Textbook Page {pno}", fill=(10, 10, 10))
        im.save(img_path)
        page = pdf.add_page()
        page.image((0, 0, 595, 842), filename=str(img_path))
    pdf.save(pdf_path)
    pdf.close()
    return kb_dir, pdf_path


def test_page_image_prefer_compact_jpeg_opt_in_and_preserves_png_default(tmp_path: Path) -> None:
    kb_dir, _ = _make_scanned_kb(tmp_path, num_pages=2)

    rec_png, bytes_png = page_image(kb_dir, "scanned_book.pdf", 1)
    assert rec_png["mime_type"] == "image/png"
    assert bytes_png.startswith(b"\x89PNG")

    rec_jpg, bytes_jpg = page_image(kb_dir, "scanned_book.pdf", 1, prefer_compact_jpeg=True)
    assert rec_jpg["mime_type"] == "image/jpeg"
    assert bytes_jpg.startswith(b"\xff\xd8\xff")
    with Image.open(io.BytesIO(bytes_png)) as im_png, Image.open(io.BytesIO(bytes_jpg)) as im_jpg:
        assert im_jpg.width * im_jpg.height <= 1_600_000
        assert im_jpg.width * im_jpg.height < im_png.width * im_png.height
    assert len(bytes_jpg) < len(bytes_png)

    # Region crops keep high-detail PNG even when prefer_compact_jpeg=True
    rec_crop, bytes_crop = page_image(
        kb_dir,
        "scanned_book.pdf",
        1,
        region=[0.0, 0.0, 0.5, 0.5],
        prefer_compact_jpeg=True,
    )
    assert rec_crop["mime_type"] == "image/png"
    assert bytes_crop.startswith(b"\x89PNG")


def test_with_transient_model_messages_places_turn_seed_after_user_without_mutating() -> None:
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "Explain chapter 2"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "tc1"}]},
        {"role": "tool", "tool_call_id": "tc1", "content": "ok"},
    ]
    transient = [
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAA"}}], "_after_turn_seed": True},
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,BBB"}}], "_after_tool_call_id": "tc1"},
    ]
    snapshot = list(msgs)
    projected = with_transient_model_messages(msgs, transient)
    assert msgs == snapshot
    assert [m["role"] for m in projected] == ["system", "user", "user", "assistant", "tool", "user"]
    assert projected[2]["content"][0]["image_url"]["url"].endswith("AAA")
    assert projected[5]["content"][0]["image_url"]["url"].endswith("BBB")


@pytest.mark.asyncio
async def test_scanned_pdf_toc_prefetch_attaches_2_compact_jpegs_and_answers_in_one_round(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kb_dir, _ = _make_scanned_kb(tmp_path, kb_name="calc_kb", num_pages=6)
    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda name: SimpleNamespace(base_dir=tmp_path, name=name),
    )
    monkeypatch.setattr(
        "deeptutor.reading.vision_ocr.lookup_cached_page_ocr",
        lambda *_a, **_kw: None,
    )

    redirect_result = {
        "success": True,
        "metadata": {
            "evidence_status": "scanned_redirect",
            "scanned_redirect": {
                "toc_status": "matched",
                "explicit_pages": False,
                "next_tool_call": {
                    "tool": "kb_files",
                    "action": "read_pages",
                    "kb_name": "calc_kb",
                    "source_path": "scanned_book.pdf",
                    "start_page": 2,
                    "end_page": 5,
                    "include_page_images": True,
                },
            },
        },
        "sources": [],
    }

    ctx = UnifiedContext(
        session_id="scan_prefetch_1",
        user_message="请讲一下第二章牛顿莱布尼茨公式",
        knowledge_bases=["calc_kb"],
        language="zh",
    )
    bus = StreamBus()
    captured_requests: list[list[dict[str, Any]]] = []

    class _FakeStream:
        def __init__(self) -> None:
            self._done = False

        def __aiter__(self) -> "_FakeStream":
            return self

        async def __anext__(self) -> Any:
            if self._done:
                raise StopAsyncIteration
            self._done = True
            delta = SimpleNamespace(
                content="根据第 2–3 页图像，牛顿-莱布尼茨公式给出了定积分与原函数的联系。",
                reasoning_content=None,
                tool_calls=None,
            )
            choice = SimpleNamespace(delta=delta, finish_reason="stop", provider_specific_fields=None)
            return SimpleNamespace(choices=[choice], usage=None)

        async def close(self) -> None:
            return None

    class _FakeClient:
        def __init__(self) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        async def _create(self, **kwargs: Any) -> _FakeStream:
            captured_requests.append(list(kwargs["messages"]))
            return _FakeStream()

    class _PrefetchPipeline:
        language = "zh"
        binding = "gemini"
        model = "gemini-4-neon"
        base_url = "https://generativelanguage.googleapis.com/v1beta"
        llm_config = SimpleNamespace(
            binding="gemini", model="gemini-4-neon", base_url=base_url, wire_api="chat", metadata={}
        )
        reasoning_effort = "medium"
        event_source = "chat"
        event_stage = "answering"
        usage = UsageTracker(model="gemini-4-neon")
        loop_max_tokens = 4096
        initial_tool_choice = None
        max_rounds = 4
        _model_turn_start = 1
        emit_result = False
        reasoning_budget_recovery = SimpleNamespace(strategy="retry_once", max_tokens=4096)

        @staticmethod
        def effective_max_rounds(_ctx: Any) -> int:
            return 4

        @staticmethod
        def effective_respond_max_tokens(_ctx: Any) -> int:
            return 4096

        @staticmethod
        def measure_context_budget(_req: Any) -> None:
            return None

        @staticmethod
        def _t(key: str, default: str = "", **_kw: Any) -> str:
            return default or key

        @staticmethod
        def _completion_kwargs(*, max_tokens: int, **_kw: Any) -> dict[str, Any]:
            return {"max_tokens": max_tokens, "temperature": 0.0}

        @staticmethod
        async def _guard_context_window(*_a: Any, **_kw: Any) -> None:
            return None

        @staticmethod
        def _capability_buffers_visible_output(_ctx: Any) -> bool:
            return False

        @staticmethod
        def _capability_settlement_recovery(_ctx: Any) -> None:
            return None

        @staticmethod
        def _capability_finish_instruction(_ctx: Any, _text: str) -> str:
            return ""

        @staticmethod
        def _capability_final_text_override(_ctx: Any, _text: str) -> str | None:
            return None

        @staticmethod
        def _capability_pre_loop_seed(_ctx: Any) -> str:
            return ""

        @staticmethod
        async def _capability_pre_loop_briefings(_ctx: Any, _stream: Any) -> str:
            return ""

        @staticmethod
        def _build_loop_messages(*, context: UnifiedContext, kb_seed: str = "", **_kw: Any) -> list[dict[str, Any]]:
            return [
                {"role": "system", "content": "You are a tutor."},
                {"role": "user", "content": f"{kb_seed}\n\n{context.user_message}"},
            ]

        async def _execute_tool_call(self, *_a: Any, **_kw: Any) -> dict[str, Any]:
            return redirect_result

        async def _retrieve_kb_seed_block(self, context: UnifiedContext, stream: StreamBus) -> str:
            context.extension("kb_lookup").pop("transient_model_messages", None)
            seed_res = await AgenticLoopPipeline._seed_search_one_kb(
                self,
                "calc_kb",
                context.user_message,
                stream,
                {},
                single_kb=True,
                context=context,
            )
            assert seed_res is not None
            text, kb_sources = seed_res
            assert [s["page"] for s in kb_sources] == [2, 3]
            return text

    pipeline = _PrefetchPipeline()
    loop = AgentLoop(
        pipeline=pipeline,  # type: ignore[arg-type]
        context=ctx,
        stream=bus,
        client=_FakeClient(),
        enabled_tools=[],
        tool_schemas=[
            {
                "type": "function",
                "function": {"name": "kb_files", "parameters": {"type": "object", "properties": {}}},
            }
        ],
    )
    out = await loop.run()
    # Answered in ONE LLM round (no Round-1 echo to kb_files!)
    assert len(captured_requests) == 1
    assert "牛顿-莱布尼茨公式" in out["response"]

    # Round-1 request saw the 2 prefetched compact JPEG page images AND continuation hint for 4..5
    req_msgs = captured_requests[0]
    user_seed_text = req_msgs[1]["content"]
    assert "2–3" in user_seed_text
    assert '"start_page": 4' in user_seed_text and '"end_page": 5' in user_seed_text
    img_urls = [
        part["image_url"]["url"]
        for msg in req_msgs
        if isinstance(msg.get("content"), list)
        for part in msg["content"]
        if isinstance(part, dict) and part.get("type") == "image_url"
    ]
    assert len(img_urls) == 2
    assert all(url.startswith("data:image/jpeg;base64,") for url in img_urls)

    # Durable model_turn MUST NEVER persist base64 images
    model_turn_json = json.dumps(ctx.runtime.model_turn, ensure_ascii=False)
    assert "data:image/" not in model_turn_json
    assert "image_url" not in model_turn_json

    # Grounding ledger recorded physical pages 2 & 3
    ledger = get_evidence_ledger(ctx)
    assert {2, 3}.issubset(ledger.allowed_pages.get("*", set()))


@pytest.mark.asyncio
async def test_scanned_pdf_prefetch_prefers_ocr_cache_and_degrades_gracefully(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _make_scanned_kb(tmp_path, kb_name="calc_kb", num_pages=4)
    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda name: SimpleNamespace(base_dir=tmp_path, name=name),
    )

    redirect_result = {
        "success": True,
        "metadata": {
            "evidence_status": "scanned_redirect",
            "scanned_redirect": {
                "toc_status": "matched",
                "explicit_pages": False,
                "next_tool_call": {
                    "tool": "kb_files",
                    "action": "read_pages",
                    "kb_name": "calc_kb",
                    "source_path": "scanned_book.pdf",
                    "start_page": 1,
                    "end_page": 3,
                    "include_page_images": True,
                },
            },
        },
        "sources": [],
    }

    # 1. When Vision OCR cache covers ALL prefetched pages and no diagram is requested -> zero images!
    long_ocr = "定理 1.1（拉格朗日中值定理）：若函数 f(x) 在闭区间 [a, b] 上连续，在开区间 (a, b) 内可导，则至少存在一点 c 使得 f'(c) = (f(b)-f(a))/(b-a)。"
    monkeypatch.setattr(
        "deeptutor.reading.vision_ocr.lookup_cached_page_ocr",
        lambda _root, _digest, pno: {"ocr_markdown": f"[p.{pno}] {long_ocr}"},
    )
    ctx_ocr = UnifiedContext(session_id="ocr_1", user_message="拉格朗日中值定理的条件是什么？")
    stub_vision = SimpleNamespace(
        language="zh",
        binding="gemini",
        model="gemini-4-neon",
        llm_config=SimpleNamespace(metadata={}),
        event_source="chat",
        event_stage="retrieve",
        _t=lambda k, default="": default,
        _execute_tool_call=AsyncMock(return_value=redirect_result),
    )
    res_ocr = await AgenticLoopPipeline._seed_search_one_kb(
        stub_vision, "calc_kb", "拉格朗日中值定理的条件是什么？", None, {}, single_kb=True, context=ctx_ocr
    )
    assert res_ocr is not None
    text_ocr, sources_ocr = res_ocr
    assert "拉格朗日中值定理" in text_ocr
    assert [s["page"] for s in sources_ocr] == [1, 2]
    assert all(s["view"] == "vision_ocr_cache" for s in sources_ocr)
    assert not ctx_ocr.extension("kb_lookup").get("transient_model_messages")

    # 1b. Even with OCR cache, when user asks about a diagram/figure, compact JPEG images ARE attached!
    ctx_fig = UnifiedContext(session_id="ocr_fig", user_message="请解释图2.1中的曲线走势")
    res_fig = await AgenticLoopPipeline._seed_search_one_kb(
        stub_vision, "calc_kb", "请解释图2.1中的曲线走势", None, {}, single_kb=True, context=ctx_fig
    )
    assert res_fig is not None
    t_msgs = ctx_fig.extension("kb_lookup").get("transient_model_messages") or []
    assert len(t_msgs) == 1
    assert any(
        isinstance(p, dict) and p.get("type") == "image_url"
        for p in t_msgs[0]["content"]
    )

    # 2. When active LLM does NOT support vision -> gracefully degrades to JSON redirect hint
    ctx_novis = UnifiedContext(session_id="novis_1", user_message="拉格朗日中值定理")
    stub_novis = SimpleNamespace(
        language="zh",
        binding="deepseek",
        model="deepseek-chat",
        llm_config=SimpleNamespace(metadata={}),
        event_source="chat",
        event_stage="retrieve",
        _t=lambda k, default="": default,
        _execute_tool_call=AsyncMock(return_value=redirect_result),
    )
    res_novis = await AgenticLoopPipeline._seed_search_one_kb(
        stub_novis, "calc_kb", "拉格朗日中值定理", None, {}, single_kb=True, context=ctx_novis
    )
    assert res_novis is not None
    text_novis, sources_novis = res_novis
    assert "scanned_book.pdf" in text_novis and "kb_files" in text_novis
    assert sources_novis == []
    assert not ctx_novis.extension("kb_lookup").get("transient_model_messages")

    # 3. When PDF file is missing -> degrades cleanly without raising
    (tmp_path / "calc_kb" / "raw" / "scanned_book.pdf").unlink()
    ctx_miss = UnifiedContext(session_id="miss_1", user_message="拉格朗日中值定理")
    res_miss = await AgenticLoopPipeline._seed_search_one_kb(
        stub_vision, "calc_kb", "拉格朗日中值定理", None, {}, single_kb=True, context=ctx_miss
    )
    assert res_miss is not None
    text_miss, sources_miss = res_miss
    assert "kb_files" in text_miss
    assert sources_miss == []
    assert not ctx_miss.extension("kb_lookup").get("transient_model_messages")
