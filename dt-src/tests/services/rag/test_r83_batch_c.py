"""R83 Batch C tests: kb_files outline + read_pages (VLM OCR cache, bounds, security) & rerank health."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from deeptutor.services.rag.pipelines.native import rerank as rerank_mod
from deeptutor.tools.builtin import KbFilesTool
from tests._pdf_fixtures import PdfFixture


def _make_textbook_pdf(path: Path) -> None:
    doc = PdfFixture()
    for i, body in enumerate(
        [
            "Chapter 1: Foundations of Linear Algebra",
            "Section 1.1: Vector Spaces and Basis",
            "Theorem 2.1 (Part 1): Let T be a linear operator...",
            "Theorem 2.1 (Part 2): Therefore det(T - lambda I) = 0.",
            "Chapter 2: Eigenvalues and Diagonalization",
            "Section 2.2: Spectral Theorem for Symmetric Matrices",
        ],
        start=1,
    ):
        page = doc.add_page()
        page.text((72, 72), body)
    doc.bookmarks(
        [
            [1, "Chapter 1: Foundations", 1],
            [2, "1.1 Vector Spaces", 2],
            [1, "Chapter 2: Eigenvalues", 5],
            [2, "2.2 Spectral Theorem", 6],
        ]
    )
    doc.save(path)
    doc.close()


@pytest.mark.asyncio
async def test_kb_files_outline_and_read_pages_with_bounds_and_traversal_defense(
    tmp_path: Path, monkeypatch
):
    base_dir = tmp_path / "kbs"
    kb_dir = base_dir / "linear_alg"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    pdf_path = raw_dir / "textbook.pdf"
    _make_textbook_pdf(pdf_path)

    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda name: SimpleNamespace(base_dir=base_dir, name="linear_alg"),
    )

    tool = KbFilesTool()

    # 1. Outline returns TOC with computed page spans and chapter filtering
    outline = await tool.execute(
        kb_name="linear_alg",
        action="outline",
        source_path="textbook.pdf",
    )
    assert outline.success is True
    assert outline.metadata["total_pages"] == 6
    assert len(outline.metadata["entries"]) == 4
    assert outline.metadata["entries"][0]["start_page"] == 1
    assert outline.metadata["entries"][0]["end_page"] == 4
    assert "Chapter 2: Eigenvalues (p.5-6)" in outline.content

    filtered = await tool.execute(
        kb_name="linear_alg",
        action="outline",
        source_path="textbook.pdf",
        chapter_query="spectral",
    )
    assert len(filtered.metadata["entries"]) == 1
    assert filtered.metadata["entries"][0]["start_page"] == 6

    # 2. read_pages reads contiguous cross-page proof and clamps >4 page requests
    pages = await tool.execute(
        kb_name="linear_alg",
        action="read_pages",
        source_path="textbook.pdf",
        start_page=3,
        end_page=10,
    )
    assert pages.success is True
    assert pages.metadata["start_page"] == 3
    assert pages.metadata["end_page"] == 6
    assert pages.metadata["page_range_clamped"] is True
    assert "Theorem 2.1 (Part 1)" in pages.content
    assert "Theorem 2.1 (Part 2)" in pages.content
    assert "Untrusted source evidence" in pages.content
    assert pages.model_message is None  # No images unless explicitly requested

    # 3. The read_pages window allows up to four source images for a vision model.
    visual_pages = await tool.execute(
        kb_name="linear_alg",
        action="read_pages",
        source_path="textbook.pdf",
        start_page=3,
        end_page=6,
        include_page_images=True,
        _vision_supported=True,
    )
    assert visual_pages.model_message is not None
    image_parts = [
        p for p in visual_pages.model_message["content"] if p.get("type") == "image_url"
    ]
    assert len(image_parts) == 4
    assert len(visual_pages.metadata["visual_on_hit_pages"]) == 4

    # 4. Path traversal is strictly rejected
    with pytest.raises(ValueError):
        await tool.execute(
            kb_name="linear_alg",
            action="read_pages",
            source_path="../secret.pdf",
            start_page=1,
        )


def test_cloud_rerank_health_tracks_consecutive_failures_and_resets_on_recovery(monkeypatch):
    rerank_mod.clear_reranker_cache()
    assert rerank_mod.get_cloud_rerank_health()["consecutive_failures"] == 0

    def _boom(req, timeout):
        raise TimeoutError("timed out")

    monkeypatch.setattr(rerank_mod, "_cloud_open", _boom)

    from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode

    nodes = [
        NodeWithScore(node=TextNode(id_="n0", text="a"), score=0.5),
        NodeWithScore(node=TextNode(id_="n1", text="b"), score=0.4),
    ]
    rerank_mod.rerank_nodes(
        "q",
        nodes,
        top_k=2,
        model_name="BAAI/bge-reranker-v2-m3",
        api_url="https://api.siliconflow.cn/v1/rerank",
        api_key="sk-test",
    )
    rerank_mod.rerank_nodes(
        "q",
        nodes,
        top_k=2,
        model_name="BAAI/bge-reranker-v2-m3",
        api_url="https://api.siliconflow.cn/v1/rerank",
        api_key="sk-test",
    )
    health = rerank_mod.get_cloud_rerank_health()
    assert health["consecutive_failures"] == 2
    assert health["last_error"] == "TimeoutError"

    # Recovery resets consecutive failures to 0
    import json

    class _OkResp:
        def read(self):
            return json.dumps(
                {"results": [{"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.1}]}
            ).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(rerank_mod, "_cloud_open", lambda req, timeout: _OkResp())
    rerank_mod.rerank_nodes(
        "q",
        nodes,
        top_k=2,
        model_name="BAAI/bge-reranker-v2-m3",
        api_url="https://api.siliconflow.cn/v1/rerank",
        api_key="sk-test",
    )
    assert rerank_mod.get_cloud_rerank_health()["consecutive_failures"] == 0
