from __future__ import annotations

import json
from pathlib import Path
import zipfile

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode
import pytest

from deeptutor.services.rag.pipelines.native.rerank import (
    _extract_subject_terms,
    lacks_hybrid_source_support,
)
from deeptutor.visualizers import store as visualizer_store_mod


def test_r4_med01_bilingual_en_zh_lexical_abstention() -> None:
    """R4-MED-01: Pure English out-of-corpus queries must abstain even with 1 coincidental word match."""
    calculus_chunks = [
        NodeWithScore(
            node=TextNode(
                text="The derivative of a function measures instantaneous rate of change using limits and tangent slopes."
            ),
            score=0.44,
        ),
        NodeWithScore(
            node=TextNode(
                text="Fundamental Theorem of Calculus links definite integrals with antiderivatives across closed intervals."
            ),
            score=0.41,
        ),
    ]
    # English trap with coincidental word 'rate'/'using' -> MUST abstain!
    assert (
        lacks_hybrid_source_support(
            "How do mitochondria synthesize ATP using the electron transport chain rate?",
            calculus_chunks,
        )
        is True
    )
    assert (
        lacks_hybrid_source_support(
            "What causes solar eclipses and lunar tidal phases in astronomy?",
            calculus_chunks,
        )
        is True
    )
    # Genuine English in-corpus query -> MUST NOT abstain!
    assert (
        lacks_hybrid_source_support(
            "How does the Fundamental Theorem of Calculus link definite integrals with antiderivatives?",
            calculus_chunks,
        )
        is False
    )


def test_r5_med02_mixed_zh_en_stopword_abstention() -> None:
    """R5-MED-02: Mixed ZH+EN out-of-corpus queries carrying English stopwords (the/for/one) must abstain."""
    from deeptutor.services.rag.pipelines.native.rerank import (
        _CrossEncoderHit,
        lacks_source_support,
    )

    chunks = [
        NodeWithScore(
            node=TextNode(
                text="The derivative of a function for any set of real numbers can be computed using limits."
            ),
            score=0.22,
        ),
        NodeWithScore(
            node=TextNode(
                text="This theorem is one of the most important results in calculus and all students should know it."
            ),
            score=0.19,
        ),
    ]
    ce_chunks = [
        _CrossEncoderHit(node=chunks[0].node, score=0.04),
        _CrossEncoderHit(node=chunks[1].node, score=0.03),
    ]
    mixed_traps = (
        "请问 the 古罗马十二铜表法在民法体系中的历史地位是什么",
        "区块链拜占庭容错共识算法 for 跨链支付的流程是什么",
        "线粒体三羧酸循环的 one 个关键限速酶是什么",
    )
    for q in mixed_traps:
        assert lacks_hybrid_source_support(q, chunks) is True, f"hybrid failed to abstain: {q}"
        assert lacks_source_support(q, ce_chunks, "BAAI/bge-reranker-v2-m3") is True, (
            f"ce failed to abstain: {q}"
        )


def test_r6_med01_med03_ce_and_short_query_abstention() -> None:
    """R6-MED-01/03: Cross-Encoder long EN & short mixed/EN stopword traps must abstain without hurting positive hits."""
    from deeptutor.services.rag.pipelines.native.rerank import (
        _CrossEncoderHit,
        lacks_source_support,
    )

    chunks = [
        NodeWithScore(
            node=TextNode(
                text=(
                    "The derivative of a function for any set of real numbers measures the rate of change. "
                    "Work, force, and energy in a compressed spring follow Hooke's law and the Mean Value Theorem."
                )
            ),
            score=0.28,
        ),
        NodeWithScore(
            node=TextNode(
                text=(
                    "This theorem is one of the most important results in calculus: 夹逼定理与单调有界准则共同"
                    "保证了数列极限的存在性，且函数在闭区间上连续。"
                )
            ),
            score=0.24,
        ),
    ]
    ce_long_chunks = [
        _CrossEncoderHit(node=chunks[0].node, score=0.05),
        _CrossEncoderHit(node=chunks[1].node, score=0.03),
    ]
    ce_short_chunks = [
        _CrossEncoderHit(node=chunks[0].node, score=0.008),
        _CrossEncoderHit(node=chunks[1].node, score=0.005),
    ]
    r6_long_traps = (
        "How does CRISPR-Cas9 RNA guide cleavage function in gene editing?",
        "光合作用叶绿体中的function和energy转换生理机制是什么",
    )
    r6_short_traps = (
        "the 夸克 for one",
        "the Roman Empire for one",
        "what is the CRISPR gene for one",
    )
    for q in r6_long_traps:
        assert lacks_hybrid_source_support(q, chunks) is True, f"hybrid failed to abstain: {q}"
        assert lacks_source_support(q, ce_long_chunks, "BAAI/bge-reranker-v2-m3") is True, (
            f"ce failed to abstain: {q}"
        )
    for q in r6_short_traps:
        assert lacks_hybrid_source_support(q, chunks) is True, f"hybrid failed to abstain: {q}"
        assert lacks_source_support(q, ce_short_chunks, "BAAI/bge-reranker-v2-m3") is True, (
            f"ce failed to abstain: {q}"
        )

    # Positive in-corpus controls must NOT falsely abstain
    positive_queries = (
        "Force Work and Energy spring compressed",
        "how is work related to force and energy when compressing a spring?",
        "夹逼定理单调有界准则",
    )
    pos_ce = [
        _CrossEncoderHit(node=chunks[0].node, score=0.65),
        _CrossEncoderHit(node=chunks[1].node, score=0.58),
    ]
    for q in positive_queries:
        assert lacks_hybrid_source_support(q, chunks) is False, f"hybrid false abstain: {q}"
        assert lacks_source_support(q, pos_ce, "BAAI/bge-reranker-v2-m3") is False, (
            f"ce false abstain: {q}"
        )


def test_english_abstention_guard_rejects_out_of_corpus_english_traps() -> None:
    """RL-3/RL-5 invariant: English out-of-corpus trap queries must actually trigger hybrid abstention."""
    from deeptutor.services.rag.pipelines.native.rerank import lacks_hybrid_source_support

    class _FakeNode:
        def __init__(self, text: str, score: float) -> None:
            self._text = text
            self.score = score

        def get_content(self, metadata_mode=None) -> str:
            return self._text

    calculus_passages = [
        _FakeNode(
            "In this chapter we prove the Mean Value Theorem for differentiable functions on a closed interval [a, b].",
            0.031,
        ),
        _FakeNode(
            "The derivative of a function measures the instantaneous rate of change with respect to x.",
            0.028,
        ),
    ]
    english_traps = [
        "What is the mechanism of CRISPR-Cas9 gene editing in bacterial immunity?",
        "How did the Roman Twelve Tables regulate debt and property law?",
        "Explain the biochemical steps of the mitochondrial Krebs cycle in eukaryotes.",
        "What is the role of the Byzantine fault tolerance protocol PBFT in distributed ledgers?",
        "Describe how Grignard reagents react with carbonyl compounds in organic synthesis.",
    ]
    abstained = sum(1 for q in english_traps if lacks_hybrid_source_support(q, calculus_passages))
    assert abstained == len(english_traps), (
        f"English abstention regression: only {abstained}/{len(english_traps)} English out-of-corpus traps abstained!"
    )


def test_fts_index_does_not_truncate_books_over_300_pages(tmp_path) -> None:
    """AI/RAG invariant: textbooks >300 pages must NOT silently drop pages 301+ from FTS5."""
    from types import SimpleNamespace

    from deeptutor.reading.fts_index import ReadingFtsIndex

    class _LargeBookStore:
        def list_materials(self):
            return [
                SimpleNamespace(
                    material_id="mat-big-book",
                    status="ready",
                    revision="rev-1",
                    title="Large Calculus Textbook",
                    unit_count=360,
                )
            ]

        def unit_text(self, mid: str, loc: int) -> str:
            if loc == 345:
                return "Unique Theorem of Divergence on page three hundred forty five: Gauss-Ostrogradsky identity."
            return f"Standard calculus exposition on page {loc}."

    fts = ReadingFtsIndex(tmp_path / "reading_fts.sqlite3")
    fts.sync_from_reading_store(_LargeBookStore())
    hits = fts.search_units_fts(
        query="Gauss-Ostrogradsky Divergence", allowed_material_ids={"mat-big-book"}, limit=5
    )
    assert any(h.get("locator") == 345 for h in hits), (
        "FTS5 truncation regression: page 345 of a 360-page textbook was silently dropped!"
    )


def test_academic_term_extraction_and_zip_size_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # R9-LOW-01: Streaming actual-byte ZIP guard catches oversized entry even if headers lie
    zp = tmp_path / "oversize.zip"
    with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "visualizer.json", json.dumps({"id": "demo-viz", "name": "Demo", "entry": "index.html"})
        )
        zf.writestr("index.html", "x" * 1024)
    monkeypatch.setattr(visualizer_store_mod, "_MAX_ENTRY_BYTES", 512)
    store = visualizer_store_mod.VisualizerStore(
        root=tmp_path / "viz_root",
        state_file=tmp_path / "viz_state.json",
    )
    with pytest.raises(ValueError):
        store.install_archive(zp)

    # R9-LOW-02: Mixed-case technical acronyms eBPF / gRPC / mRNA captured by rerank terms
    distinctive, _all_terms, _is_math = _extract_subject_terms(
        "How does eBPF accelerate gRPC and mRNA analysis?"
    )
    assert "word:ebpf" in distinctive
    assert "word:grpc" in distinctive
    assert "word:mrna" in distinctive


def test_retrieval_requires_the_named_source_as_well_as_topic_overlap():
    statute_chunk = NodeWithScore(
        node=TextNode(
            text="中华人民共和国网络安全法 第二十一条 国家实行网络安全等级保护制度。网络运营者应当采取技术措施和其他必要措施保障网络安全。"
        ),
        score=0.55,
    )
    assert (
        lacks_hybrid_source_support(
            "依据《中华人民共和国网络安全法》（M2_D03），引用其中关于“深度合成服务算法备案公示编号格式”的具体条文号。",
            [statute_chunk],
        )
        is True
    )
    assert (
        lacks_hybrid_source_support(
            "依据《中华人民共和国网络安全法》（M2_D03），引用其中关于“网络安全等级保护制度”的规定。",
            [statute_chunk],
        )
        is False
    )
