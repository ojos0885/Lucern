"""F2 Track B backend tests: prompt callout prefix, STEM guardrail gating, scan_ocr_required & parse_cache upgrade, scan_pending abstain_hint, and read_pages cache-first bridge."""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
import random
import time

import pytest
import yaml

from deeptutor.reading.extract import Extraction, extract_material
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.doc_hub.ingest import (
    ingest_kb_sources,
    maybe_upgrade_doc_from_parse_cache,
)
from deeptutor.services.parsing import cache as parse_cache
from deeptutor.services.practice.math_verifier import build_stem_accuracy_guardrail
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_router import DocumentRetrievalRouter
from deeptutor.services.rag.document_tools import native_kb_files
from deeptutor.services.rag.native_search import search_registered
from deeptutor.tools.builtin import RAGTool, _prepare_semantic_tool_result
from tests._pdf_fixtures import PdfFixture


def _noisy_png_bytes(size: tuple[int, int] = (140, 110), seed: int = 11) -> bytes:
    from PIL import Image as PILImage

    rng = random.Random(seed)
    raw = bytes(rng.randrange(256) for _ in range(size[0] * size[1] * 3))
    image = PILImage.frombytes("RGB", size, raw)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf(path: Path, page_count: int = 3) -> Path:
    doc = PdfFixture()
    for idx in range(1, page_count + 1):
        page = doc.add_page(width=400, height=500)
        page.image((30, 30, 360, 420), stream=_noisy_png_bytes(seed=idx))
    doc.save(str(path))
    doc.close()
    return path


def _write_ready_parse_cache(
    cache_root: Path,
    source_digest: str,
    sig_hash: str,
    *,
    engine: str,
    stem: str,
    blocks: list[dict],
    markdown: str,
) -> Path:
    workdir = parse_cache.signature_dir(cache_root, source_digest[:16], sig_hash)
    auto_dir = workdir / "auto"
    auto_dir.mkdir(parents=True, exist_ok=True)
    (auto_dir / f"{stem}.md").write_text(markdown, encoding="utf-8")
    (auto_dir / f"{stem}_content_list.json").write_text(
        json.dumps(blocks, ensure_ascii=False), encoding="utf-8"
    )
    parse_cache.write_manifest(
        workdir,
        {
            "engine": engine,
            "signature": sig_hash,
            "source_hash": source_digest[:16],
            "source_digest": source_digest,
            "source_name": f"{stem}.pdf",
        },
    )
    return workdir


def test_agentic_chat_prompts_require_blockquote_prefix_for_callouts() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    for lang in ("zh", "en"):
        prompt_path = repo_root / "deeptutor" / "agents" / "chat" / "prompts" / lang / "agentic_chat.yaml"
        data = yaml.safe_load(prompt_path.read_text(encoding="utf-8"))
        policy = str(data["typography_policy"])
        for tag in ("KEY", "TIP", "DEF", "WARN"):
            assert f"> [!{tag}]" in policy, f"{lang} typography_policy missing '> [!{tag}]'"


@pytest.mark.parametrize(
    "query,lang",
    [
        ("什么是梯度下降？", "zh"),
        ("用直觉解释特征值和特征向量", "zh"),
        ("什么是导数和积分？它们有什么几何意义？", "zh"),
        ("比较协方差和相关系数的区别", "zh"),
        ("explain intuition of Bayes theorem", "en"),
        ("compare covariance vs correlation", "en"),
        ("What is the intuition behind matrix rank?", "en"),
        ("函数的泰勒展开有什么几何直觉？", "zh"),
        ("为什么要求矩阵是对称正定的？", "zh"),
        ("求解释什么是特征值", "zh"),
        ("求极限的ε-δ定义是什么？", "zh"),
        ("Why is Bayes' theorem important, and how do we determine when to use it?", "en"),
    ],
)
def test_stem_guardrail_skips_pure_conceptual_queries(query: str, lang: str) -> None:
    assert build_stem_accuracy_guardrail(query, lang) == ""


@pytest.mark.parametrize(
    "query,lang",
    [
        ("求矩阵特征值与行列式", "zh"),
        ("用化学方程式配平法分析氧化还原", "zh"),
        ("求杂交子代基因型比例", "zh"),
        ("计算 f(x) = x^2 在 [0, 1] 的定积分", "zh"),
        ("f(x) = x^2", "zh"),
        ("解方程 x^2 - 5x + 6 = 0", "zh"),
        ("证明勾股定理", "zh"),
        ("对 sin(x)*cos(x) 求导", "zh"),
        ("Calculate 12 * 13 + 7", "en"),
        ("Solve x^2 - 4 = 0", "en"),
        ("Prove that the square root of 2 is irrational", "en"),
        ("Derive the Euler-Lagrange equation", "en"),
        ("求 f(x) = x^2 的导数", "zh"),
        ("证明拉格朗日中值定理", "zh"),
        ("Calculate integral of sin(x) from 0 to pi", "en"),
        ("计算矩阵 [[1,2],[3,4]] 的行列式", "zh"),
        ("配平化学方程式 Fe + O2 -> Fe3O4", "zh"),
        ("1+1=?", "zh"),
    ],
)
def test_stem_guardrail_protects_calculations_equations_proofs_and_derivations(
    query: str, lang: str
) -> None:
    res = build_stem_accuracy_guardrail(query, lang)
    assert res != ""
    assert "exec" in res


def test_ingest_marks_scan_ocr_required_and_upgrades_in_place_from_parse_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    global_cache = tmp_path / "account_data" / "parse_cache"
    ws_root = tmp_path / "workspaces" / "ws_scan" / ".deeptutor" / "data"
    kb_dir = ws_root / "knowledge_bases" / "scan_kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    (kb_dir / "metadata.json").write_text(json.dumps({"name": "scan_kb"}), encoding="utf-8")

    pdf_path = _make_scanned_pdf(raw_dir / "scanned_book.pdf", page_count=3)
    digest = parse_cache.source_digest_from_path(pdf_path)

    from deeptutor.services import path_service
    from deeptutor.services.path_service import PathService

    ws_paths = PathService(workspace_root=ws_root)
    monkeypatch.setattr(path_service, "get_path_service", lambda: ws_paths)
    monkeypatch.setattr(
        path_service,
        "get_parse_cache_roots",
        lambda: (ws_paths.get_parse_cache_root(), global_cache),
    )

    class FakeParser:
        def active_engine(self) -> str:
            return "text_only"

        def supports(self, source_path, *, engine=None) -> bool:
            return False

    monkeypatch.setattr("deeptutor.services.parsing.get_parse_service", lambda: FakeParser())

    async def fake_vectors(hub, *, kb_id, doc_id, chunks):
        return {"embedded": 0, "reused": 0, "mode": "disabled"}

    monkeypatch.setattr("deeptutor.services.rag.vector_retrieval.index_native_vectors", fake_vectors)

    # 1) Initial ingest with no parse_cache -> scan_ocr_required: true & searchable_text_ratio < 0.05
    ok = asyncio.run(ingest_kb_sources(kb_dir, [pdf_path], replace=True))
    assert ok is True

    receipt = json.loads((kb_dir / "doc-ir-index.json").read_text(encoding="utf-8"))
    assert receipt["schema"] == "lucern.doc-ir.v1"
    assert receipt["ready"] is True
    assert receipt["scan_ocr_required"] is True
    assert receipt["searchable_text_ratio"] < 0.05

    kb_meta = json.loads((kb_dir / "metadata.json").read_text(encoding="utf-8"))
    assert kb_meta["scan_ocr_required"] is True
    assert kb_meta["searchable_text_ratio"] < 0.05

    # 2) Later MinerU parse_cache arrives -> query-time / open-time upgrade updates IR + FTS + receipts
    blocks = [
        {"type": "text", "text_level": 1, "page_idx": 0, "text": "第1章 矩阵与特征值"},
        {"type": "text", "page_idx": 0, "text": "特征值分解与谱定理的完整证明。"},
        {"type": "text", "page_idx": 1, "text": "正定矩阵的判定条件。"},
        {"type": "text", "page_idx": 2, "text": "奇异值分解的应用。"},
    ]
    _write_ready_parse_cache(
        global_cache,
        digest,
        "sig_mineru_later",
        engine="mineru",
        stem="scanned_book",
        blocks=blocks,
        markdown="# 第1章 矩阵与特征值\n\n特征值分解与谱定理的完整证明。\n",
    )

    hub = DocumentHub.for_kb(kb_dir)
    doc_id = digest[:16]
    upgraded = maybe_upgrade_doc_from_parse_cache(hub, doc_id, kb_dir=kb_dir)
    assert upgraded is True

    updated_receipt = json.loads((kb_dir / "doc-ir-index.json").read_text(encoding="utf-8"))
    assert updated_receipt["schema"] == "lucern.doc-ir.v1"
    assert updated_receipt["ready"] is True
    assert updated_receipt["scan_ocr_required"] is False
    assert updated_receipt["searchable_text_ratio"] >= 0.05

    updated_meta = json.loads((kb_dir / "metadata.json").read_text(encoding="utf-8"))
    assert updated_meta["scan_ocr_required"] is False
    assert updated_meta["searchable_text_ratio"] >= 0.05

    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3", read_only=True)
    hits = fts.search_chunks("谱定理", kb_ids=frozenset({"scan_kb"}), allowed_doc_ids={doc_id})
    assert len(hits) >= 1


def test_scan_pending_abstain_hint_suppresses_rag_retry_loops(
    tmp_path: Path,
) -> None:
    hub = DocumentHub(tmp_path / "hub")
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")

    raw_scan = tmp_path / "scan_no_toc.pdf"
    raw_scan.write_bytes(b"%PDF-1.4\n%scan-no-toc")
    extraction = Extraction(
        units=tuple("" for _ in range(10)),
        unit="page",
        extractor="pdfbackend+scan_pending",
        render_mode="pdf",
        outline=(),
    )
    doc_id = hub.register(raw_scan, extraction=extraction)
    hub.attach(doc_id, "kb", "scan_kb")

    router = DocumentRetrievalRouter(hub, fts)
    scope = RetrievalScope(frozenset({"scan_kb"}), allowed_doc_ids=None)
    bundle = asyncio.run(router.retrieve(scope, "贝叶斯定理", TurnRetrievalBudget()))
    result = bundle.as_result("贝叶斯定理")

    assert result["short_circuited"] is True
    assert result["empty_shell_short_circuit"]["scan_pending"] is True
    hint = result["empty_shell_short_circuit"]["abstain_hint"]
    assert "Do NOT retry" in hint

    # _prepare_semantic_tool_result must emit abstain_hint without retry appendix
    content, meta, failed, *_ = _prepare_semantic_tool_result(
        {**result, "abstain_hint": hint},
        query="贝叶斯定理",
        kb_name="scan_kb",
        vision_supported=False,
    )
    assert failed is False
    assert "Do NOT retry" in content
    assert "try that targeted query" not in content
    assert meta["abstained"] is True


def test_scoped_rag_tool_honors_abstain_hint_on_scan_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kb_dir = tmp_path / "kbs" / "scan_kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    pdf_path = raw_dir / "scan.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%scan")

    from types import SimpleNamespace

    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda kb_name: SimpleNamespace(name=kb_name, base_dir=str(tmp_path / "kbs")),
    )

    async def fake_rag_search(**kwargs):
        return {
            "query": kwargs["query"],
            "sources": [],
            "abstained": True,
            "short_circuited": True,
            "scan_pending": True,
            "abstain_hint": "This PDF is a scanned/image-only document. Do NOT retry `rag` text search.",
        }

    monkeypatch.setattr("deeptutor.tools.rag_tool.rag_search", fake_rag_search)
    tool = RAGTool()
    res = asyncio.run(tool.execute(query="条件概率", kb_name="scan_kb", source_path="scan.pdf"))
    assert res.success is True
    assert "Do NOT retry" in res.content
    assert "Rephrase the query" not in res.content
    assert res.metadata["abstained"] is True


def test_read_pages_checks_parse_cache_before_vlm_bridge_and_writes_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws_root = tmp_path / "data"
    kb_dir = ws_root / "knowledge_bases" / "kb_scan"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    pdf_path = _make_scanned_pdf(raw_dir / "textbook.pdf", page_count=3)
    digest = parse_cache.source_digest_from_path(pdf_path)

    from deeptutor.services import path_service
    from deeptutor.services.path_service import PathService

    paths = PathService(workspace_root=ws_root)
    monkeypatch.setattr(path_service, "get_path_service", lambda: paths)
    monkeypatch.setattr(
        path_service,
        "get_parse_cache_roots",
        lambda: (paths.get_parse_cache_root(),),
    )

    # Register empty-shell scanned PDF in hub + doc-ir-index.json
    hub = DocumentHub.for_kb(kb_dir)
    doc_id = hub.register(pdf_path, extraction=extract_material(pdf_path))
    hub.attach(doc_id, "kb", "kb_scan")
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": [doc_id]}),
        encoding="utf-8",
    )

    from types import SimpleNamespace

    resource = SimpleNamespace(name="kb_scan", base_dir=str(ws_root / "knowledge_bases"))
    bridge_calls: list[list[int]] = []

    async def fake_bridge(pdf_arg, digest_arg, cache_root_arg, empty_pages, **kwargs):
        bridge_calls.append(list(empty_pages))
        from deeptutor.reading.scanned_page_bridge import ScannedBridgeResult

        return ScannedBridgeResult(
            recovered_pages={p: f"OCR recovered text for page {p}" for p in empty_pages},
            engine="vlm:test-vision",
        )

    monkeypatch.setattr(
        "deeptutor.reading.scanned_page_bridge.bridge_scanned_kb_pages",
        fake_bridge,
    )

    # First call: no parse_cache yet -> calls bridge once AND writes back to data/parse_cache
    res1 = asyncio.run(
        native_kb_files(
            resource,
            "read_pages",
            {"source_path": "textbook.pdf", "start_page": 1, "end_page": 2, "_vision_supported": False},
        )
    )
    assert res1 is not None
    assert bridge_calls == [[1, 2]]
    assert "OCR recovered text for page 1" in res1.content
    assert "OCR recovered text for page 2" in res1.content

    # Second call: hits local data/parse_cache (<10ms, zero bridge calls!)
    bridge_calls.clear()
    t0 = time.perf_counter()
    res2 = asyncio.run(
        native_kb_files(
            resource,
            "read_pages",
            {"source_path": "textbook.pdf", "start_page": 1, "end_page": 2, "_vision_supported": False},
        )
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert res2 is not None
    assert bridge_calls == []
    assert elapsed_ms < 250.0
    assert "OCR recovered text for page 1" in res2.content
    assert res2.sources[0]["view"] in {"parse_cache", "canonical"}

    # Direct read_pages parse_cache path when IR still has empty pages (e.g. ratio < 0.05 or partial cache)
    monkeypatch.setattr(
        "deeptutor.services.doc_hub.ingest.maybe_upgrade_doc_from_parse_cache",
        lambda *args, **kwargs: False,
    )
    res3 = asyncio.run(
        native_kb_files(
            resource,
            "read_pages",
            {"source_path": "textbook.pdf", "start_page": 1, "end_page": 2, "_vision_supported": False},
        )
    )
    assert res3 is not None
    assert bridge_calls == []
    assert "OCR recovered text for page 1" in res3.content
