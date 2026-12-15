"""Tests for Fix 6C: Scanned-PDF adaptive OCR/VLM bridge and 1-probe stop-loss guard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from deeptutor.capabilities.reading.tools import ReadMaterialTool, SearchMaterialTool
from deeptutor.reading import ReadingStore, scanned_page_bridge, vision_ocr
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.llm import vision_bridge
from deeptutor.services.path_service import PathService
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_tools import DocumentTool
from deeptutor.tools.builtin import KbFilesTool
from tests._pdf_fixtures import PdfFixture


@pytest.fixture
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    yield tmp_path
    PathService.reset_instance()


def _make_scanned_pdf(path: Path, *, pages: int = 4) -> Path:
    doc = PdfFixture()
    for _ in range(pages):
        doc.add_page(width=595, height=842)
    doc.save(path)
    doc.close()
    return path


@pytest.mark.asyncio
async def test_read_material_recovers_scanned_pdf_via_level1_local_ocr_and_caches(
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = _make_scanned_pdf(isolated_home / "scanned_prob.pdf", pages=3)
    store = ReadingStore()
    manifest = store.ingest(pdf_path)
    assert manifest.extractor == "pdfbackend+scan_pending"

    ocr_calls: list[int] = []
    monkeypatch.setattr(vision_ocr, "is_local_ocr_available", lambda: True)

    def _fake_rapidocr(png_bytes: bytes) -> str:
        ocr_calls.append(len(png_bytes))
        return "Theorem 2.1 (Law of Large Numbers): The sample mean converges in probability."

    monkeypatch.setattr(vision_ocr, "_run_rapidocr_on_png", _fake_rapidocr)

    tool = ReadMaterialTool()
    binding: dict[str, Any] = {"material_id": manifest.material_id}
    res1 = await tool.execute(_material_id=manifest.material_id, _reading_binding=binding, locators="1")
    assert "Law of Large Numbers" in res1.content
    assert res1.metadata["ocr_bridge_engine"] == "rapidocr"
    assert len(ocr_calls) == 1

    # Second read of the same page must hit committed ReadingStore unit without re-running OCR
    res2 = await tool.execute(_material_id=manifest.material_id, _reading_binding=binding, locators="1")
    assert "Law of Large Numbers" in res2.content
    assert len(ocr_calls) == 1


@pytest.mark.asyncio
async def test_read_material_bridges_scanned_pdf_via_adaptive_vlm_with_katex(
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = _make_scanned_pdf(isolated_home / "scanned_math.pdf", pages=2)
    store = ReadingStore()
    manifest = store.ingest(pdf_path)

    monkeypatch.setattr(vision_ocr, "is_local_ocr_available", lambda: False)
    monkeypatch.setattr(scanned_page_bridge, "_run_tesseract_on_png", lambda *_a, **_kw: "")

    vlm_calls: list[dict[str, Any]] = []

    class _FakeCatalogVlm:
        config = type("_Cfg", (), {"model": "gemini-2.5-flash"})()

        async def complete(self, prompt: str, **kwargs: Any) -> str:
            vlm_calls.append({"prompt": prompt, **kwargs})
            return "Definition: Expectation $E[X] = \\int_{-\\infty}^{\\infty} x f(x)\\,dx$."

    monkeypatch.setattr(
        vision_bridge,
        "resolve_vision_client",
        lambda: (_FakeCatalogVlm(), "catalog_vision_fallback"),
    )

    tool = ReadMaterialTool()
    binding: dict[str, Any] = {"material_id": manifest.material_id}
    res = await tool.execute(_material_id=manifest.material_id, _reading_binding=binding, locators="1")
    assert "Expectation $E[X]" in res.content
    assert res.metadata["ocr_bridge_engine"] == "vlm:gemini-2.5-flash"
    assert len(vlm_calls) == 1
    assert vlm_calls[0].get("max_retries") == 0


@pytest.mark.asyncio
async def test_read_and_search_material_1_probe_stop_loss_when_no_ocr_or_vlm(
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = _make_scanned_pdf(isolated_home / "pure_scan.pdf", pages=4)
    store = ReadingStore()
    manifest = store.ingest(pdf_path)

    monkeypatch.setattr(vision_ocr, "is_local_ocr_available", lambda: False)
    monkeypatch.setattr(scanned_page_bridge, "_run_tesseract_on_png", lambda *_a, **_kw: "")
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (None, "none"))

    render_calls: list[int] = []
    orig_render = vision_ocr.render_pdf_page_png

    def _counting_render(p: Path, locator: int, **kwargs: Any) -> bytes:
        render_calls.append(locator)
        return orig_render(p, locator, **kwargs)

    monkeypatch.setattr(vision_ocr, "render_pdf_page_png", _counting_render)

    binding: dict[str, Any] = {"material_id": manifest.material_id}
    read_tool = ReadMaterialTool()
    search_tool = SearchMaterialTool()

    # Requesting 4 pages must probe at most 1 page before tripping stop-loss
    r1 = await read_tool.execute(_material_id=manifest.material_id, _reading_binding=binding, locators="1-4")
    assert len(render_calls) == 1
    assert r1.metadata["scanned_pdf_no_text_layer"] is True
    assert r1.metadata["no_further_page_reads"] is True
    assert r1.metadata["stop_loss_triggered"] is True

    # Subsequent calls in the same turn short-circuit with ZERO additional renders
    r2 = await read_tool.execute(_material_id=manifest.material_id, _reading_binding=binding, locators="2-3")
    assert len(render_calls) == 1
    assert r2.metadata["stop_loss_short_circuit"] is True

    s1 = await search_tool.execute(_material_id=manifest.material_id, _reading_binding=binding, query="Variance")
    assert len(render_calls) == 1
    assert s1.metadata["scanned_pdf_no_text_layer"] is True
    assert s1.metadata["no_further_page_reads"] is True


@pytest.mark.asyncio
async def test_kb_files_and_document_tool_stop_loss_and_ocr_bridge(
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kb_dir = isolated_home / "kbs" / "MathScanKB"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = _make_scanned_pdf(raw_dir / "scan_book.pdf", pages=3)

    from deeptutor.multi_user.knowledge_access import KnowledgeResource

    resource = KnowledgeResource(
        id="MathScanKB",
        name="MathScanKB",
        base_dir=isolated_home / "kbs",
        source="user",
    )
    monkeypatch.setattr("deeptutor.multi_user.knowledge_access.resolve_for_rag", lambda _name: resource)

    # 1. KbFilesTool stop-loss when no OCR/VLM
    monkeypatch.setattr(vision_ocr, "is_local_ocr_available", lambda: False)
    monkeypatch.setattr(scanned_page_bridge, "_run_tesseract_on_png", lambda *_a, **_kw: "")
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (None, "none"))

    kb_tool = KbFilesTool()
    res1 = await kb_tool.execute(
        kb_name="MathScanKB",
        action="read_pages",
        source_path="scan_book.pdf",
        start_page=1,
        end_page=3,
    )
    assert res1.metadata["scanned_pdf_no_text_layer"] is True
    assert res1.metadata["no_further_page_reads"] is True

    res2 = await kb_tool.execute(
        kb_name="MathScanKB",
        action="read_pages",
        source_path="scan_book.pdf",
        start_page=2,
        end_page=3,
    )
    assert res2.metadata["stop_loss_short_circuit"] is True

    # 2. DocumentTool (doc_read) OCR recovery on empty PDF page registered via real DocumentHub
    hub = DocumentHub.for_kb(kb_dir)
    doc_id = hub.register(pdf_path, filename="scan_book.pdf")
    hub.attach(doc_id, "kb", "MathScanKB")

    monkeypatch.setattr(vision_ocr, "is_local_ocr_available", lambda: True)
    monkeypatch.setattr(
        vision_ocr,
        "_run_rapidocr_on_png",
        lambda _b: "Chapter 1: Probability Space and Sigma-Algebras.",
    )
    scope = RetrievalScope(kb_ids=frozenset({"MathScanKB"}), allowed_doc_ids=None)
    doc_tool = DocumentTool("doc_read", hub, scope, None, TurnRetrievalBudget())
    doc_res = await doc_tool.execute(doc_id=doc_id, start_locator=1, end_locator=1)
    assert "Sigma-Algebras" in doc_res.content
    assert doc_res.sources[0]["evidence_text"].startswith("Chapter 1:")


@pytest.mark.asyncio
async def test_kb_files_read_pages_reuses_kb_indexed_fts_pages_without_vlm(
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hashlib
    import sqlite3

    from deeptutor.multi_user.knowledge_access import KnowledgeResource

    kb_dir = isolated_home / "kbs" / "IndexedScanKB"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = _make_scanned_pdf(raw_dir / "prob_scan.pdf", pages=4)
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()

    # Create active LlamaIndex version-1 with fts_v4/doc_fts.sqlite3 containing OCR'd pages
    v1_dir = kb_dir / "version-1"
    fts_dir = v1_dir / "fts_v4"
    fts_dir.mkdir(parents=True, exist_ok=True)
    (v1_dir / "meta.json").write_text('{"schema_version": 1}', encoding="utf-8")

    fts_db = fts_dir / "doc_fts.sqlite3"
    conn = sqlite3.connect(fts_db)
    conn.executescript(
        """
        CREATE TABLE fts_chunk_locators(chunk_id TEXT NOT NULL UNIQUE, doc_id TEXT NOT NULL, locator INTEGER NOT NULL, id INTEGER PRIMARY KEY);
        CREATE VIRTUAL TABLE doc_chunks_fts USING fts5(body UNINDEXED, search_tokens);
        CREATE TABLE legacy_document_aliases(alias TEXT NOT NULL, doc_id TEXT NOT NULL, PRIMARY KEY(alias, doc_id));
        """
    )
    conn.execute(
        "INSERT INTO doc_chunks_fts(rowid, body, search_tokens) VALUES (1, ?, '')",
        ("目录 §5 条件概率与独立性",),
    )
    conn.execute(
        "INSERT INTO fts_chunk_locators(chunk_id, doc_id, locator, id) VALUES ('c1', ?, 1, 1)",
        (digest,),
    )
    conn.execute(
        "INSERT INTO doc_chunks_fts(rowid, body, search_tokens) VALUES (2, ?, '')",
        ("定义：设 A, B 是两个事件，且 P(A) > 0，称 P(B|A) = P(AB)/P(A) 为条件概率。",),
    )
    conn.execute(
        "INSERT INTO fts_chunk_locators(chunk_id, doc_id, locator, id) VALUES ('c2', ?, 2, 2)",
        (digest,),
    )
    conn.commit()
    conn.close()

    resource = KnowledgeResource(
        id="IndexedScanKB",
        name="IndexedScanKB",
        base_dir=isolated_home / "kbs",
        source="user",
    )
    monkeypatch.setattr("deeptutor.multi_user.knowledge_access.resolve_for_rag", lambda _name: resource)
    monkeypatch.setattr(vision_ocr, "is_local_ocr_available", lambda: False)
    monkeypatch.setattr(scanned_page_bridge, "_run_tesseract_on_png", lambda *_a, **_kw: "")

    vlm_called = False

    def _fail_if_vlm_called():
        nonlocal vlm_called
        vlm_called = True
        raise AssertionError("VLM bridge must not run when KB FTS already holds the page text")

    monkeypatch.setattr(vision_bridge, "resolve_vision_client", _fail_if_vlm_called)

    res = await KbFilesTool().execute(
        kb_name="IndexedScanKB",
        action="read_pages",
        source_path="prob_scan.pdf",
        start_page=1,
        end_page=2,
        language="zh",
    )
    assert not vlm_called
    assert "条件概率" in res.content
    assert "KB index" in res.content
    assert "P(B|A) = P(AB)/P(A)" in res.content


@pytest.mark.asyncio
async def test_adaptive_vision_prefers_scoped_turn_llm_and_suppresses_ocr_thinking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.services.config import model_catalog as model_catalog_mod
    from deeptutor.services.config import runtime_settings as runtime_settings_mod
    from deeptutor.services.llm import factory as llm_factory
    from deeptutor.services.llm.client import LLMClient
    from deeptutor.services.llm.config import (
        LLMConfig,
        reset_scoped_llm_config,
        set_scoped_llm_config,
    )
    from deeptutor.services.llm.image_description import _ImageDescriptionClient

    monkeypatch.setattr(runtime_settings_mod, "load_document_parsing_settings", lambda: {})
    monkeypatch.setattr(
        model_catalog_mod,
        "get_model_catalog_service",
        lambda: type("_Svc", (), {"load": staticmethod(lambda: {})})(),
    )

    scoped_gemini = LLMConfig(
        model="models/gemini-4-neon",
        api_key="test-gemini-key",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        binding="gemini",
        provider_name="gemini",
        reasoning_effort="xhigh",
    )
    tok = set_scoped_llm_config(scoped_gemini)
    try:
        client, tag = vision_bridge.resolve_vision_client()
        assert tag == "active_turn_llm"
        assert client is not None
        assert client.config.model == "models/gemini-4-neon"
        assert vision_bridge.primary_llm_supports_vision() is True

        # Gemini 4 OCR lowers xhigh reasoning effort to its medium floor (never low)
        assert scanned_page_bridge._ocr_no_thinking_kwargs(client) == {"reasoning_effort": "medium"}
    finally:
        reset_scoped_llm_config(tok)

    # SiliconFlow DeepSeek-V4.1-Flash OCR must explicitly disable thinking
    sf_client = LLMClient(
        LLMConfig(
            model="deepseek-ai/DeepSeek-V4.1-Flash",
            api_key="sf-key",
            base_url="https://api.siliconflow.cn/v1",
            binding="siliconflow",
            provider_name="siliconflow",
        ),
        configure_env=False,
    )
    assert scanned_page_bridge._ocr_no_thinking_kwargs(sf_client) == {
        "extra_body": {"enable_thinking": False}
    }

    # Both LLMClient.complete and _ImageDescriptionClient.complete must accept reasoning_effort override
    seen_factory: list[dict[str, Any]] = []

    async def _fake_complete(**kw: Any) -> str:
        seen_factory.append(kw)
        return "ok"

    async def _fake_complete_with_config(config: LLMConfig, **kw: Any) -> str:
        seen_factory.append({"config_effort": config.reasoning_effort, **kw})
        return "ok-desc"

    monkeypatch.setattr(llm_factory, "complete", _fake_complete)
    monkeypatch.setattr(
        "deeptutor.services.llm.image_description.complete_with_config",
        _fake_complete_with_config,
    )
    assert await sf_client.complete("", reasoning_effort="low") == "ok"
    assert seen_factory[-1]["reasoning_effort"] == "low"

    desc_client = _ImageDescriptionClient(scoped_gemini, configure_env=False)
    assert await desc_client.complete("", reasoning_effort="low") == "ok-desc"
    assert seen_factory[-1]["config_effort"] == "low"
    assert "reasoning_effort" not in seen_factory[-1]


@pytest.mark.asyncio
async def test_bridge_scanned_kb_pages_enforces_budget_and_emits_progress(
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = _make_scanned_pdf(isolated_home / "slow_scan.pdf", pages=4)
    events: list[tuple[str, str]] = []
    calls: list[tuple[int, float]] = []

    async def _sink(kind: str, msg: str) -> None:
        events.append((kind, msg))

    clock = [100.0]
    monkeypatch.setattr(scanned_page_bridge.time, "monotonic", lambda: clock[0])

    async def _slow_recognize(
        _pdf: Path,
        locator: int,
        *,
        language: str = "en",
        timeout_sec: float = 30.0,
    ) -> tuple[str, str]:
        calls.append((locator, timeout_sec))
        # Page 1 succeeds but consumes the budget so pages 2-4 do not stall the turn
        clock[0] += 42.0
        return f"Recovered text on page {locator}", "vlm:gemini-4-neon"

    monkeypatch.setattr(scanned_page_bridge, "_recognize_single_page", _slow_recognize)

    res = await scanned_page_bridge.bridge_scanned_kb_pages(
        pdf_path,
        "deadbeef" * 8,
        isolated_home / "reading",
        [1, 2, 3, 4],
        language="zh",
        max_total_seconds=45.0,
        per_page_timeout_sec=30.0,
        event_sink=_sink,
    )
    assert list(res.recovered_pages.keys()) == [1]
    assert len(calls) == 1
    assert calls[0][1] == 30.0
    assert any("第 1 页" in msg for _, msg in events)

    # Also verify mid-loop stop-loss observation across shared turn state
    shared_state: dict[str, Any] = {}
    calls_b: list[int] = []

    async def _sibling_trips_stop_loss(
        _pdf: Path,
        locator: int,
        *,
        language: str = "en",
        timeout_sec: float = 30.0,
    ) -> tuple[str, str]:
        calls_b.append(locator)
        # Simulate sibling parallel call tripping stop-loss while page 1 succeeded
        scanned_page_bridge._record_stop_loss(shared_state, "kb:test:slow_scan.pdf")
        return "Page 1 ok", "vlm:test"

    clock[0] = 100.0
    monkeypatch.setattr(scanned_page_bridge, "_recognize_single_page", _sibling_trips_stop_loss)
    res_b = await scanned_page_bridge.bridge_scanned_kb_pages(
        pdf_path,
        "deadbeef" * 8,
        None,
        [1, 2, 3],
        language="en",
        state_key="kb:test:slow_scan.pdf",
        stop_loss_state=shared_state,
    )
    assert calls_b == [1]
    assert res_b.recovered_pages == {1: "Page 1 ok"}


@pytest.mark.asyncio
async def test_is_usable_ocr_text_rejects_garbled_text_and_falls_back_to_vlm(
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert scanned_page_bridge._is_usable_ocr_text("\ufffd" * 30 + " garbled ocr output") is False
    assert (
        scanned_page_bridge._is_usable_ocr_text(
            "Theorem 2.1: Continuous functions on compact intervals are bounded."
        )
        is True
    )

    pdf_path = _make_scanned_pdf(isolated_home / "garbled_local_ocr.pdf", pages=1)
    store = ReadingStore()
    manifest = store.ingest(pdf_path)

    monkeypatch.setattr(vision_ocr, "is_local_ocr_available", lambda: True)
    monkeypatch.setattr(
        vision_ocr,
        "_run_rapidocr_on_png",
        lambda _b: "\ufffd" * 28 + " broken ocr math glyphs",
    )
    monkeypatch.setattr(scanned_page_bridge, "_run_tesseract_on_png", lambda *_a, **_kw: "")

    class _FakeVlm:
        config = type("_Cfg", (), {"model": "gemini-2.5-flash"})()

        async def complete(self, _prompt: str, **_kwargs: Any) -> str:
            return "Theorem 3.2: Clean VLM recovery $a^2 + b^2 = c^2$."

    monkeypatch.setattr(
        vision_bridge,
        "resolve_vision_client",
        lambda: (_FakeVlm(), "catalog_vision_fallback"),
    )

    res = await ReadMaterialTool().execute(
        _material_id=manifest.material_id,
        _reading_binding={"material_id": manifest.material_id},
        locators="1",
    )
    assert "Clean VLM recovery" in res.content
    assert res.metadata["ocr_bridge_engine"] == "vlm:gemini-2.5-flash"


def test_is_usable_ocr_text_r6_rejects_vertical_rivers_cjk_spacing_cid_ops_unbalanced_and_keeps_short_clean_cjk() -> None:
    # Garbled local OCR outputs that must fall back to VLM
    bad_samples = (
        "电 壕 衬 TI 必 \n导 和 代 \n汉 由 填 冰 区 种 闪 \n直 咎 并 村 村 4 全 \naa \n一 \n肥 - \n区 全 Yat \n",
        "微 分 方 程 基 本 定 理 求 解 过 程 中 的 积 分 变 换",
        "已知函数，微 分 方 程 求 解 过 程 中 的 积 分 变 换",
        "Theorem:\nx\n2\n+\ny\n2\n=\n1\nProof:\na\n+\nb\n=\nc\n",
        "In quantum mechanics H (cid:12) (cid:34) E (cid:56) where (cid:78) is state.",
        "Theorem 1: broken operator run ∫ ∑ ∏ √ ∂ ∇ ≈ ≠ in extraction.",
        "Compute $x^2 + 1 for all x in R.",
    )
    for sample in bad_samples:
        assert scanned_page_bridge._is_usable_ocr_text(sample) is False, sample

    # Clean short & medium CJK OCR must remain accepted
    clean_cjk = (
        "定理1：连续函数必有界。",
        "已知函数 f(x) = x² + ax + b，当 x ∈ [0, 2] 时恒有 f(x) ≥ 0。",
    )
    for sample in clean_cjk:
        assert scanned_page_bridge._is_usable_ocr_text(sample) is True, sample
