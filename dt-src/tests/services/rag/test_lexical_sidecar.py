"""Real small BM25 corpora, no model/API calls or existing user indexes."""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import hashlib
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode
import pytest

from deeptutor.services.rag.pipelines.native import retrievers as sidecar
from deeptutor.services.rag.pipelines.native.lexical_tokenizer import tokenize_lexical
from deeptutor.services.rag.pipelines.native.retrieval_diagnostics import (
    capture_retrieval_trace,
    traced,
)


@pytest.fixture(autouse=True)
def clear_cache():
    sidecar.clear_lexical_cache()
    yield
    sidecar.clear_lexical_cache()


def make_index(path):
    nodes = [
        TextNode(
            id_="a",
            text="随机变量的概率分布与期望。",
            metadata={"page_index": 1, "source_digest": "pdf"},
        ),
        TextNode(
            id_="b",
            text="状态转移矩阵描述离散随机过程。数学表达式 P(A|B)。",
            metadata={"page_index": 2, "source_digest": "pdf"},
        ),
        TextNode(
            id_="c",
            text="Independent events obey P(A)P(B). α and variance.",
            metadata={"page_index": 3, "source_digest": "pdf"},
        ),
    ]
    path.mkdir(exist_ok=True)
    (path / "docstore.json").write_text(
        json.dumps({n.node_id: n.text for n in nodes}), encoding="utf8"
    )
    (path / "default__vector_store.json").write_bytes(b"untouched vector bytes")
    old = path / "bm25_retriever"
    old.mkdir(exist_ok=True)
    (old / "legacy.json").write_bytes(b"retained old lexical bytes")
    return SimpleNamespace(docstore=SimpleNamespace(docs={n.node_id: n for n in nodes}))


def existing_inputs(path):
    return {
        p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in path.rglob("*")
        if p.is_file() and sidecar.SIDECAR_DIRNAME not in p.parts
    }


def test_chinese_overlaps_without_whole_sentence_match():
    assert "c2:概率" in tokenize_lexical("概率论中的随机变量")
    assert set(tokenize_lexical("随机变量")) & set(tokenize_lexical("连续随机变量服从概率分布"))
    assert tokenize_lexical("的的的的").count("c1:的") == 1


@pytest.mark.parametrize("query", ["熵", "x", "μ", "Ｐ(A|B)", "方差 variance", "第13章习题2.1"])
def test_short_and_mixed_queries_remain_searchable(query):
    assert tokenize_lexical(query)


def test_greek_nfkc_and_latex_are_consistent():
    assert tokenize_lexical("µ α ∑") == tokenize_lexical(r"\mu \alpha \sum")
    assert tokenize_lexical("Ｐ(A|B)") == tokenize_lexical(r"P \left( A \mid B \right)")


def test_conditional_joint_product_and_reference_tokens_differ():
    tokens = [set(tokenize_lexical(q)) for q in ("P(A|B)", "P(AB)", "P(A)P(B)")]
    assert len({frozenset(t) for t in tokens}) == 3
    assert "expr:P(A|B)" in tokens[0] and "expr:P(AB)" in tokens[1]
    assert "reference:章:13" in tokenize_lexical("第13章")
    assert "reference:exercise:13" in tokenize_lexical("习题13")
    assert not tokenize_lexical(" ，。！？ | + ")


@pytest.mark.parametrize(
    "query,expected", [("P(A|B)", "conditional"), ("P(AB)", "joint"), ("P(A)P(B)", "product")]
)
def test_math_expression_retrieval_preserves_probability_meaning(query, expected):
    nodes = [
        TextNode(id_=name, text=text)
        for name, text in (("conditional", "P(A|B)"), ("joint", "P(AB)"), ("product", "P(A)P(B)"))
    ]
    retriever = sidecar.LexicalBM25Retriever(nodes, top_k=1)
    assert retriever.retrieve(query)[0].node.node_id == expected


def test_real_sidecar_roundtrip_preserves_vectors_and_legacy(tmp_path):
    index = make_index(tmp_path)
    before = existing_inputs(tmp_path)
    first = sidecar.lexical_retriever(index, tmp_path, top_k=2)
    assert first.retrieve("状态转移矩阵")[0].node.node_id == "b"
    assert first.retrieve("quuxzoon") == []
    assert (tmp_path / sidecar.SIDECAR_DIRNAME / "doc_fts.sqlite3").is_file()
    with capture_retrieval_trace() as cached_trace:
        sidecar.lexical_retriever(index, tmp_path, top_k=2)
    assert cached_trace.to_dict()["lexical"]["state"] == "loaded"
    sidecar.clear_lexical_cache()
    with capture_retrieval_trace() as trace:
        second = sidecar.lexical_retriever(index, tmp_path, top_k=1)
    assert second.retrieve("状态转移矩阵")[0].node.node_id == "b"
    assert trace.to_dict()["lexical"]["state"] == "loaded"
    assert existing_inputs(tmp_path) == before


def test_nonempty_chinese_query_with_no_overlap_returns_no_random_zero_hits(tmp_path):
    index = make_index(tmp_path)
    retriever = sidecar.lexical_retriever(index, tmp_path, top_k=20)
    assert retriever.retrieve("火山岩浆quuxzoon") == []
    assert len(retriever.retrieve("概率")) <= 3


def test_docstore_changes_create_new_fingerprint_without_reembedding(tmp_path):
    index = make_index(tmp_path)
    sidecar.lexical_retriever(index, tmp_path, top_k=2)
    original = tmp_path / sidecar.SIDECAR_DIRNAME / "doc_fts.sqlite3"
    index.docstore.docs["a"].text = "新增的天气术语：台风气象。"
    (tmp_path / "docstore.json").write_text("changed docstore bytes", encoding="utf8")
    updated = sidecar.lexical_retriever(index, tmp_path, top_k=2)
    assert updated.retrieve("台风气象")[0].node.node_id == "a"
    assert original.is_file()
    assert (tmp_path / "default__vector_store.json").read_bytes() == b"untouched vector bytes"


def test_corrupt_index_does_not_overwrite_unreadable_source(tmp_path):
    index = make_index(tmp_path)
    before = existing_inputs(tmp_path)
    sidecar.lexical_retriever(index, tmp_path, top_k=2)
    path = tmp_path / sidecar.SIDECAR_DIRNAME / "doc_fts.sqlite3"
    path.write_bytes(b"corrupt projection")
    retriever = sidecar.lexical_retriever(index, tmp_path, top_k=2)
    assert retriever.retrieve("状态转移矩阵")[0].node.node_id == "b"
    assert retriever.sidecar_state == "temporary_sqlite"
    assert existing_inputs(tmp_path) == before


def test_tokenizer_change_rebuilds_postings(tmp_path, monkeypatch):
    from deeptutor.services.rag.pipelines.native import retrievers as fts_compat

    index = make_index(tmp_path)
    sidecar.lexical_retriever(index, tmp_path, top_k=2)
    monkeypatch.setattr(fts_compat, "TOKEN_FINGERPRINT", "different-production-policy")
    assert sidecar.lexical_retriever(index, tmp_path, top_k=2).sidecar_state == "rebuilt"


def test_failed_transaction_preserves_previous_searches(tmp_path):
    from deeptutor.services.rag.pipelines.native.retrievers import open_node_retriever

    index = make_index(tmp_path)
    reader = sidecar.lexical_retriever(index, tmp_path, top_k=2)

    def interrupted():
        yield index.docstore.docs["c"]
        raise RuntimeError("input unavailable")

    with pytest.raises(RuntimeError):
        open_node_retriever(tmp_path, top_k=2, nodes=interrupted, force=True)
    assert reader.retrieve("状态转移矩阵")[0].node.node_id == "b"


def test_readonly_cache_uses_working_temporary_keywords(tmp_path, monkeypatch):
    from deeptutor.services.rag.pipelines.native import retrievers as fts_compat

    index = make_index(tmp_path)
    real = fts_compat.DocumentFtsIndex

    def denied(path, *args, **kwargs):
        if path.is_relative_to(tmp_path):
            raise PermissionError("read-only source")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(fts_compat, "DocumentFtsIndex", denied)
    with capture_retrieval_trace() as trace:
        reader = sidecar.lexical_retriever(index, tmp_path, top_k=2)
    assert reader.retrieve("状态转移矩阵")[0].node.node_id == "b"
    assert trace.to_dict()["lexical"]["state"] == "temporary_sqlite"


@pytest.mark.skipif(os.name != "nt", reason="Windows extended-length path namespace")
def test_cold_index_accepts_equivalent_windows_target_anchor(tmp_path, monkeypatch):
    index = make_index(tmp_path)
    root = tmp_path.resolve()
    plain = str(root)
    extended = Path("\\\\?\\UNC\\" + plain[2:] if plain.startswith("\\\\") else "\\\\?\\" + plain)
    assert extended.samefile(root)
    target = root / sidecar.SIDECAR_DIRNAME / "doc_fts.sqlite3"
    original = Path.resolve

    def resolve_during_creation(self, *args, **kwargs):
        if self == target:
            return extended / target.relative_to(root)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve_during_creation)
    rows = sidecar.lexical_retriever(index, root, top_k=2).retrieve("状态转移矩阵")
    assert rows[0].node.node_id == "b"
    assert target.is_file()


@pytest.mark.parametrize("component", ["directory", "file"])
@pytest.mark.parametrize("kind", ["symlink", "reparse"])
def test_sidecar_rejects_redirected_components_before_open(tmp_path, monkeypatch, component, kind):
    index = make_index(tmp_path)
    folder = tmp_path / sidecar.SIDECAR_DIRNAME
    target = folder / "doc_fts.sqlite3"
    redirected = folder if component == "directory" else target
    original = Path.lstat

    def redirected_attributes(self, *args, **kwargs):
        if self == redirected:
            return SimpleNamespace(
                st_mode=stat.S_IFLNK if kind == "symlink" else stat.S_IFREG,
                st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT if kind == "reparse" else 0,
            )
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", redirected_attributes)
    with pytest.raises(ValueError, match="Invalid lexical index location"):
        sidecar.lexical_retriever(index, tmp_path, top_k=2)
    assert not folder.exists()


def test_concurrent_publication_never_exposes_incomplete_corpus(tmp_path):
    index = make_index(tmp_path)
    before = existing_inputs(tmp_path)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda force: sidecar.lexical_retriever(
                    index, tmp_path, top_k=2, force_rebuild=force
                ).retrieve("状态转移矩阵"),
                (False, True, False, True, True, False, False, True),
            )
        )
    assert all(rows[0].node.node_id == "b" for rows in results)
    assert existing_inputs(tmp_path) == before


def test_trace_worker_context_contains_scores_not_query_or_body(tmp_path):
    node = TextNode(
        id_="safe-id",
        text="SECRET SOURCE BODY",
        metadata={"source_digest": "digest", "page_index": 17},
    )

    class Fake:
        calls = 0

        def retrieve(self, query):
            self.calls += 1
            return [NodeWithScore(node=node, score=0.5)]

    fake = Fake()
    with capture_retrieval_trace() as trace:
        wrapped = traced(fake, "vector")
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(copy_context().run, wrapped.retrieve, "SECRET QUERY").result()
    result = trace.to_dict()
    assert fake.calls == 1
    assert result["stages"][0]["candidates"][0]["page_index"] == 17
    assert "SECRET" not in json.dumps(result)


def test_four_stage_trace_observes_actual_calls_once(tmp_path, monkeypatch):
    from deeptutor.services.rag.pipelines.native import retrievers
    from deeptutor.services.rag.pipelines.native.config import RetrievalConfig

    index = make_index(tmp_path)
    calls = {"vector": 0, "rerank": 0}

    class FakeVector:
        def retrieve(self, query):
            calls["vector"] += 1
            return [NodeWithScore(node=index.docstore.docs["a"], score=0.8)]

    index.as_retriever = lambda similarity_top_k: FakeVector()
    monkeypatch.setattr(
        retrievers,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(reranker_model="test-only", rerank_top_k=2),
    )

    def rerank(query, nodes, *, top_k, model_name):
        calls["rerank"] += 1
        return [hit for hit in nodes if hit.node.node_id == "b"][:top_k]

    monkeypatch.setattr(retrievers, "rerank_nodes", rerank)
    with capture_retrieval_trace() as trace:
        results = retrievers.retrieve_nodes(index, tmp_path, "状态转移矩阵", top_k=1)
    value = trace.to_dict()
    assert results[0].node.node_id == "b"
    assert calls == {"vector": 1, "rerank": 1}
    assert [row["stage"] for row in value["stages"]] == ["vector", "lexical", "fusion", "rerank"]
    assert value["query_rewrite"] is False and value["fusion_num_queries"] == 1
    assert "状态转移矩阵" not in json.dumps(value, ensure_ascii=False)


def test_trace_rewrite_is_unknown_until_actual_configuration_recorded():
    from deeptutor.services.rag.pipelines.native.retrieval_diagnostics import (
        record_retrieval_config,
    )

    with capture_retrieval_trace() as trace:
        assert trace.to_dict()["query_rewrite"] is None
        record_retrieval_config(3)
        assert trace.to_dict()["query_rewrite"] is True
        assert trace.to_dict()["fusion_num_queries"] == 3


@pytest.mark.parametrize(
    "metadata,expected,basis",
    [
        (
            {"visual_asset_id": "asset", "source_document_id": "a" * 64, "page": "5000"},
            4999,
            "source_visual_physical_page",
        ),
        (
            {
                "visual_asset_id": "asset",
                "source_document_id": "a" * 64,
                "page": 5,
                "page_count": 4,
            },
            None,
            "unverified_or_missing_physical_page",
        ),
        (
            {"visual_asset_id": "asset", "source_document_id": "unproven", "page": 5},
            None,
            "unverified_or_missing_physical_page",
        ),
        ({"page": 5}, None, "unverified_or_missing_physical_page"),
        ({"source_digest": "a" * 64, "page_index": 0, "page_count": 1}, 0, "source_page_index"),
    ],
)
def test_trace_visual_page_requires_source_provenance(metadata, expected, basis):
    from deeptutor.services.rag.pipelines.native.retrieval_diagnostics import record_stage

    with capture_retrieval_trace() as trace:
        record_stage(
            "vector",
            [NodeWithScore(node=TextNode(text="not logged", metadata=metadata), score=1.0)],
            0.0,
        )
    row = trace.to_dict()["stages"][0]["candidates"][0]
    assert row["page_index"] == expected and row["page_basis"] == basis


def test_multichar_search_ignores_incidental_characters_but_keeps_explicit_single_terms():
    nodes = [
        TextNode(id_="weak", text="蒸汽机的改进。向量胶片。"),
        TextNode(id_="strong", text="概率计算；矩阵的秩。"),
        TextNode(id_="math", text="P(A|B) 条件概率。"),
    ]
    retriever = sidecar.LexicalBM25Retriever.from_defaults(nodes=nodes, similarity_top_k=3)
    assert not retriever.retrieve("蒸发黑洞")
    assert not retriever.retrieve("胶子物理")
    assert [h.node.node_id for h in retriever.retrieve("蒸")] == ["weak"]
    assert "strong" in [h.node.node_id for h in retriever.retrieve("秩与概率")]
    assert "math" in [h.node.node_id for h in retriever.retrieve("P(A|B)")]


def test_cross_encoder_abstention_requires_both_signals_and_known_score_scale():
    from deeptutor.services.rag.pipelines.native.rerank import _CrossEncoderHit, lacks_source_support

    query = "玻璃转变"
    paper = TextNode(id_="one", text="动态矩阵在运算中改变。")
    low = [_CrossEncoderHit(node=paper, score=0.0002)]
    assert lacks_source_support(query, low, "BAAI/bge-reranker-base")
    assert lacks_source_support(query, low, r"D:\models\BAAI--bge-reranker-base\snapshots\master")
    assert not lacks_source_support(query, low, "another-scoring-model")
    assert not lacks_source_support(query, [_CrossEncoderHit(node=paper, score=0.7)], "bge-reranker-base")
    assert not lacks_source_support("矩阵", low, "bge-reranker-base")
    generic = [_CrossEncoderHit(node=TextNode(text="行列式的定义和性质"), score=0.0001)]
    assert lacks_source_support("请说明黑洞蒸发的定义和出处。", generic, "bge-reranker-base")
    assert not lacks_source_support("请说明行列式的定义和出处。", generic, "bge-reranker-base")
    assert not lacks_source_support("定义", generic, "bge-reranker-base")
    assert not lacks_source_support("秩", [_CrossEncoderHit(node=TextNode(text="秩"), score=0)], "bge-reranker-base")
    assert not lacks_source_support(query, [_CrossEncoderHit(node=paper, score=None)], "bge-reranker-base")


def test_weak_long_chinese_subject_requires_more_than_incidental_pairs():
    from deeptutor.services.rag.pipelines.native.rerank import _CrossEncoderHit, lacks_source_support

    query = "玻璃表面纹理的变化"
    weak = _CrossEncoderHit(node=TextNode(text="玻璃工件的表面涂层"), score=0.20)
    assert lacks_source_support(query, [weak], "bge-reranker-base")
    assert not lacks_source_support("玻璃", [weak], "bge-reranker-base")
    # R7-HIGH-01: short symbolic formula queries stay exempt, while appending P(A) to a long ungrounded query still abstains.
    assert not lacks_source_support("玻璃表面 P(A)", [weak], "bge-reranker-base")
    assert lacks_source_support(query + " P(A)", [weak], "bge-reranker-base")
    assert not lacks_source_support(query, [weak], "different-model")

    phrase = _CrossEncoderHit(node=TextNode(text="表面纹理变化特征"), score=0.03)
    assert not lacks_source_support(query, [weak, phrase], "bge-reranker-base")
    several_pairs = _CrossEncoderHit(node=TextNode(text="玻璃，表面，纹理，变化"), score=0.12)
    assert not lacks_source_support(query, [several_pairs], "bge-reranker-base")
    strong = _CrossEncoderHit(node=TextNode(text="同义改写"), score=0.25)
    assert not lacks_source_support(query, [weak, strong], "bge-reranker-base")


@pytest.mark.parametrize(("query", "incidental"), [
    ("河岸植物为什么出现垂直分布？", "为什么本题需要独立测量？"),
    ("复杂几何图中的对称变换", "这张插图中的圆形标记。"),
    ("孔隙曲折度与扩散速率之间的关系", "讨论测试强度之间的关系。"),
])
def test_weak_rerank_needs_subject_overlap_beyond_question_phrases(query, incidental):
    from deeptutor.services.rag.pipelines.native.rerank import _CrossEncoderHit, lacks_source_support

    weak = _CrossEncoderHit(node=TextNode(text=incidental), score=0.04)
    assert lacks_source_support(query, [weak], "bge-reranker-base")
    supported = _CrossEncoderHit(node=TextNode(text=query), score=0.04)
    assert not lacks_source_support(query, [weak, supported], "bge-reranker-base")


@pytest.mark.parametrize(("query", "text", "score"), [
    ("为什么", "说明为什么会出现这个现象", 0.001),
    ("秩之间的关系", "它们之间的关系值得讨论", 0.15),
    ("孔隙和 P(A) 的关系", "讨论它们的关系", 0.04),
    ("解释《十万个为什么》中的内容", "《十万个为什么》科普丛书", 0.04),
    ("河岸植物为什么出现垂直分布？", "沿山坡分层生长", 0.25),
])
def test_question_phrase_filter_preserves_short_literal_formula_and_high_score_queries(query, text, score):
    from deeptutor.services.rag.pipelines.native.rerank import _CrossEncoderHit, lacks_source_support

    hit = _CrossEncoderHit(node=TextNode(text=text), score=score)
    assert not lacks_source_support(query, [hit], "bge-reranker-base")


def test_failed_cross_encoder_never_rejects_a_low_vector_score(monkeypatch):
    from deeptutor.services.rag.pipelines.native import rerank

    original = NodeWithScore(node=TextNode(text="矩阵"), score=0.0001)
    monkeypatch.setattr(rerank, "_cross_encoder", lambda *args: None)
    result = rerank.rerank_nodes("天文学", [original], top_k=1, model_name="bge-reranker-base", loader=lambda _: None)
    assert result == [original]
    assert not rerank.lacks_source_support("天文学", result, "bge-reranker-base")
