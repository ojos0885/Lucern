"""Comprehensive unit, security, and eval benchmark tests for R82 RAG Tier 2 upgrades."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers.knowledge import pipelines as pipelines_router
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.vision_ocr import lookup_cached_page_ocr, ocr_pdf_page
from deeptutor.services.config.runtime_settings import RuntimeSettingsService
from deeptutor.services.rag.chunk_types import MetadataMode, NodeWithScore, TextNode
from deeptutor.services.rag.pipelines.native import rerank as rerank_mod
from deeptutor.services.rag.query_rewrite import (
    STRATEGY_MULTI_QUERY,
    rewrite_query,
)
from deeptutor.services.rag.service import RAGService
from deeptutor.services.rag.source_pages import build_pdf_documents, source_digest
from deeptutor.tools.builtin import _semantic_tool_result
from tests._pdf_fixtures import PdfFixture, solid_png


def _node(node_id: str, text: str, score: float = 0.5) -> NodeWithScore:
    return NodeWithScore(node=TextNode(id_=node_id, text=text), score=score)


class _FakeHttpResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._bytes = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *_args: Any) -> bool:
        return False


# ── 1. Multi-Provider Cloud Rerank API + Security / Fail-Open ────────────────


def test_cloud_rerank_supports_standard_dashscope_and_voyage_wire_formats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []

    def fake_urlopen(request: Any, timeout: float = 15.0) -> _FakeHttpResponse:
        url = request.full_url
        body = json.loads(request.data.decode("utf-8"))
        auth = request.get_header("Authorization")
        captured.append({"url": url, "body": body, "auth": auth, "timeout": timeout})
        if "dashscope" in url:
            assert "input" in body and body["input"]["query"] == "eigenvalues"
            assert body["parameters"]["return_documents"] is False
            return _FakeHttpResponse(
                {
                    "output": {
                        "results": [
                            {"index": 1, "relevance_score": 0.96},
                            {"index": 0, "relevance_score": 0.12},
                        ]
                    }
                }
            )
        if "voyageai.com" in url:
            assert body["return_documents"] is False
            return _FakeHttpResponse(
                {
                    "data": [
                        {"index": 1, "relevance_score": 0.91},
                        # Partial response resilience: provider omits low-relevance index 0
                    ]
                }
            )
        assert body["return_documents"] is False
        return _FakeHttpResponse(
            {
                "results": [
                    {"index": 1, "relevance_score": 0.95},
                    {"index": 0, "relevance_score": 0.08},
                ]
            }
        )

    monkeypatch.setattr(rerank_mod, "_cloud_open", fake_urlopen)
    nodes = [_node("n0", "irrelevant intro"), _node("n1", "exact eigenvalue theorem")]

    for url, model in [
        ("https://api.siliconflow.cn/v1/rerank", "BAAI/bge-reranker-v2-m3"),
        (
            "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank",
            "gte-rerank-v2",
        ),
        ("https://api.voyageai.com/v1/rerank", "rerank-2"),
    ]:
        ranked = rerank_mod.rerank_nodes(
            "eigenvalues",
            nodes,
            top_k=2,
            model_name=model,
            api_url=url,
            api_key="sk-secret-rerank-token",
        )
        assert ranked[0].node.node_id == "n1"
        assert ranked[0].score > 0.85

    assert len(captured) == 3
    assert all(req["auth"] == "Bearer sk-secret-rerank-token" for req in captured)


def test_cloud_rerank_fails_open_without_downloading_local_cross_encoder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_urlopen(_request: Any, timeout: float = 15.0) -> Any:
        raise TimeoutError("cloud endpoint timed out")

    local_called = False

    def forbidden_local_rerank(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal local_called
        local_called = True
        raise AssertionError("Must NEVER fall back to local sentence-transformers on cloud failure")

    monkeypatch.setattr(rerank_mod, "_cloud_open", fail_urlopen)
    monkeypatch.setattr(rerank_mod, "_ORIGINAL_RERANK_NODES", forbidden_local_rerank)

    nodes = [_node("first", "hybrid #1", 0.9), _node("second", "hybrid #2", 0.7)]
    ranked = rerank_mod.rerank_nodes(
        "matrix rank",
        nodes,
        top_k=2,
        model_name="BAAI/bge-reranker-v2-m3",
        api_url="https://api.siliconflow.cn/v1/rerank",
        api_key="sk-test",
    )
    assert [r.node.node_id for r in ranked] == ["first", "second"]
    assert local_called is False


def test_llamaindex_config_router_and_profile_export_never_leak_reranker_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket

    # This test exercises write-only credentials. Pin a public DNS answer offline.
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", port))
        ],
    )
    service = RuntimeSettingsService(tmp_path)
    monkeypatch.setattr(
        "deeptutor.services.config.get_runtime_settings_service",
        lambda: service,
    )
    app = FastAPI()
    app.include_router(pipelines_router.router, prefix="/api/v1")
    client = TestClient(app)

    # Reject non-HTTP(S) URL scheme (SSRF guard)
    bad = client.put(
        "/api/v1/knowledge-bases/rag-pipelines/llamaindex/config",
        json={"reranker_api_url": "file:///etc/passwd"},
    )
    assert bad.status_code == 400

    # Save cloud reranker config + write-only API key
    put_resp = client.put(
        "/api/v1/knowledge-bases/rag-pipelines/llamaindex/config",
        json={
            "reranker_model": "BAAI/bge-reranker-v2-m3",
            "reranker_api_url": "https://api.siliconflow.cn/v1/rerank",
            "reranker_api_key": "sk-ultra-secret-999",
            "visual_on_hit": "always",
        },
    )
    assert put_resp.status_code == 200
    put_body = put_resp.json()
    assert "reranker_api_key" not in put_body
    assert put_body["reranker_api_key_set"] is True
    assert put_body["visual_on_hit"] == "always"

    # GET never echoes plaintext key
    get_body = client.get("/api/v1/knowledge-bases/rag-pipelines/llamaindex/config").json()
    assert "reranker_api_key" not in get_body
    assert get_body["reranker_api_key_set"] is True

    # Partial PUT with empty api key preserves stored secret
    keep_resp = client.put(
        "/api/v1/knowledge-bases/rag-pipelines/llamaindex/config",
        json={"top_k": 7, "reranker_api_key": ""},
    )
    assert keep_resp.status_code == 200
    assert keep_resp.json()["reranker_api_key_set"] is True
    assert service.load_llamaindex()["reranker_api_key"] == "sk-ultra-secret-999"

    # Explicit clear removes key
    clear_resp = client.put(
        "/api/v1/knowledge-bases/rag-pipelines/llamaindex/config",
        json={"clear_reranker_api_key": True},
    )
    assert clear_resp.status_code == 200
    assert clear_resp.json()["reranker_api_key_set"] is False
    assert service.load_llamaindex()["reranker_api_key"] == ""


# ── 2. Visual-on-Hit PDF Inspection ──────────────────────────────────────────


def _make_pdf_with_diagram_and_toc(path: Path) -> Path:
    img_bytes = solid_png((48, 48), 210)

    doc = PdfFixture()
    p1 = doc.add_page(width=400, height=500)
    p1.text((40, 80), "Pure prose page defining basic linear independence.", fontsize=12)

    p2 = doc.add_page(width=400, height=500)
    p2.text((40, 60), "Circuit diagram and Kirchhoff loop analysis.", fontsize=12)
    p2.image((40, 100, 300, 320), stream=img_bytes)

    p3 = doc.add_page(width=400, height=500)
    p3.image((40, 60, 320, 360), stream=img_bytes)

    doc.bookmarks(
        [
            [1, "Chapter 1 Linear Spaces", 1],
            [1, "Chapter 2 Circuits", 2],
            [2, "2.1 Kirchhoff Loops", 2],
            [2, "2.2 Scanned Exercise Sheet", 3],
        ]
    )
    doc.save(str(path))
    doc.close()
    return path


def test_visual_on_hit_respects_mode_vision_support_dedupe_and_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kb_dir = tmp_path / "kbs" / "physics_kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    pdf_path = _make_pdf_with_diagram_and_toc(raw_dir / "notes.pdf")
    digest = source_digest(pdf_path)

    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda _kb: SimpleNamespace(base_dir=tmp_path / "kbs", name="physics_kb"),
    )
    monkeypatch.setattr(
        "deeptutor.services.rag.pipelines.native.config.visual_on_hit_mode",
        lambda: "auto",
    )

    sources = [
        {
            "title": "notes.pdf",
            "document_key": "notes.pdf",
            "physical_page": 1,
            "source_digest": digest,
            "visual_status": "unknown",
            "page_status": "searchable",
        },
        {
            "title": "notes.pdf",
            "document_key": "notes.pdf",
            "physical_page": 2,
            "source_digest": digest,
            "visual_status": "present",
            "page_status": "searchable",
        },
        # Duplicate page 2 must be deduplicated
        {
            "title": "notes.pdf",
            "document_key": "notes.pdf",
            "physical_page": 2,
            "source_digest": digest,
            "visual_status": "present",
            "page_status": "searchable",
        },
        {
            "title": "notes.pdf",
            "document_key": "notes.pdf",
            "physical_page": 3,
            "source_digest": digest,
            "visual_status": "present",
            "page_status": "needs_ocr",
        },
    ]

    # Non-vision model MUST receive model_message=None
    text_only_res = _semantic_tool_result(
        {"content": "text", "sources": sources},
        query="explain the text",
        kb_name="physics_kb",
        vision_supported=False,
    )
    assert text_only_res.model_message is None

    # Vision model in auto mode skips searchable pages (1 & 2) and attaches needs_ocr page 3 (cap=1)
    vision_res = _semantic_tool_result(
        {"content": "text", "sources": sources},
        query="explain Kirchhoff loop",
        kb_name="physics_kb",
        vision_supported=True,
    )
    assert vision_res.model_message is not None
    image_parts = [p for p in vision_res.model_message["content"] if p["type"] == "image_url"]
    assert len(image_parts) == 1
    assert vision_res.metadata["visual_on_hit_pages"] == [
        {"document_key": "notes.pdf", "page": 3},
    ]

    # Mode "off" attaches zero rendered pages
    monkeypatch.setattr(
        "deeptutor.services.rag.pipelines.native.config.visual_on_hit_mode",
        lambda: "off",
    )
    off_res = _semantic_tool_result(
        {"content": "text", "sources": sources},
        query="show diagram",
        kb_name="physics_kb",
        vision_supported=True,
    )
    assert off_res.model_message is None


# ── 3 & 4. Reading VLM OCR Cache -> KB Bridge + Zero-LLM TOC Contextual Prefix ─


def test_source_pages_reuses_reading_vlm_ocr_cache_and_injects_toc_context_verbatim(
    tmp_path: Path,
) -> None:
    kb_dir = tmp_path / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    pdf_path = _make_pdf_with_diagram_and_toc(raw_dir / "textbook.pdf")

    # Step 1: Ingest identical PDF into ReadingStore (16-char source_hash!) & run VLM OCR on page 3
    reading_root = tmp_path / "reading"
    store = ReadingStore(reading_root)
    manifest = store.ingest(pdf_path, filename="textbook.pdf")
    assert len(manifest.source_hash) == 16
    assert 3 in manifest.needs_vision_ocr_pages

    async def fake_vlm(_png: bytes, _sys: str, _usr: str) -> tuple[str, str]:
        return ("$$\\sum I_k = 0$$ Scanned Kirchhoff Current Law exercise solution.", "test-vlm")

    ocr_res = asyncio.run(ocr_pdf_page(store, manifest.material_id, 3, vision_caller=fake_vlm))
    assert ocr_res["ok"] is True

    # Confirm 64-char KB digest resolves 16-char Reading cache entry at $0!
    digest_64 = source_digest(pdf_path)
    assert len(digest_64) == 64
    cached = lookup_cached_page_ocr(reading_root, digest_64, 3)
    assert cached is not None
    assert "Kirchhoff Current Law" in cached["ocr_markdown"]

    # Step 2: Build KB PDF documents passing reading_root -> page 3 recovered at $0 & TOC injected!
    parsed = SimpleNamespace(blocks=[], engine="text_only", parser_signature="text_only:v1", markdown="")
    docs = build_pdf_documents(pdf_path, parsed, kb_dir, vision_ocr_cache_root=reading_root)
    assert len(docs) == 3

    # Page 3 rescued from Reading VLM OCR cache
    p3_doc = docs[2]
    assert p3_doc.metadata["parse_engine"] == "vision_ocr_cache"
    assert p3_doc.metadata["page_status"] == "searchable"
    assert "Kirchhoff Current Law" in p3_doc.text

    # Zero-LLM Structural Contextual Prefix: enriches MetadataMode.EMBED while Document.text stays verbatim!
    p2_doc = docs[1]
    assert "Chapter 2 Circuits > 2.1 Kirchhoff Loops" in p2_doc.metadata["section_context"]
    assert "Chapter 2 Circuits" not in p2_doc.text  # Document.text remains 100% verbatim!
    embed_view = p2_doc.get_content(metadata_mode=MetadataMode.EMBED)
    assert "Chapter 2 Circuits > 2.1 Kirchhoff Loops" in embed_view
    assert "Kirchhoff loop analysis" in embed_view


# ── 5. Adaptive Multi-Query Rewrite + RRF + Quantitative Eval Benchmark ──────


def test_multi_query_skips_exact_exercise_lookup_and_rrf_fuses_variants() -> None:
    llm_calls = 0

    async def fake_complete(query: str, **_kwargs: Any) -> str:
        nonlocal llm_calls
        llm_calls += 1
        return "1. eigenvalue decomposition diagonalizable matrix\n2. characteristic polynomial spectrum theorem"

    # Exact exercise lookup must NOT trigger LLM expansion
    ex_outcome = asyncio.run(
        rewrite_query(
            "第3章习题2.5怎么解",
            settings={"enabled": True, "strategy": STRATEGY_MULTI_QUERY, "min_query_chars": 4},
            complete_fn=fake_complete,
        )
    )
    assert llm_calls == 0
    assert ex_outcome.queries == ("第3章习题2.5怎么解",)

    # Conceptual query expands to original + 2 variants (original preserved at index 0)
    mq_outcome = asyncio.run(
        rewrite_query(
            "when is a matrix diagonalizable",
            settings={"enabled": True, "strategy": STRATEGY_MULTI_QUERY, "min_query_chars": 4},
            complete_fn=fake_complete,
        )
    )
    assert llm_calls == 1
    assert mq_outcome.applied is True
    assert mq_outcome.queries[0] == "when is a matrix diagonalizable"
    assert len(mq_outcome.queries) == 3

    # RRF fusion deduplicates shared chunks and promotes consensus hits
    fused = RAGService._fuse_multi_query_results(
        "when is a matrix diagonalizable",
        [
            {
                "sources": [
                    {"chunk_id": "c_noise", "title": "intro.pdf", "content": "intro"},
                    {"chunk_id": "c_gold", "title": "la.pdf", "content": "gold theorem", "evidence_text": "gold theorem"},
                ]
            },
            {
                "sources": [
                    {"chunk_id": "c_gold", "title": "la.pdf", "content": "gold theorem", "evidence_text": "gold theorem"},
                    {"chunk_id": "c_other", "title": "la.pdf", "content": "other"},
                ]
            },
            {
                "sources": [
                    {"chunk_id": "c_gold", "title": "la.pdf", "content": "gold theorem", "evidence_text": "gold theorem"},
                ]
            },
        ],
        top_k=2,
    )
    assert fused["retrieval_method"] == "multi_query_rrf"
    assert fused["sources"][0]["chunk_id"] == "c_gold"
    assert len(fused["sources"]) == 2
