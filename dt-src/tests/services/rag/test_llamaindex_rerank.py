"""Optional cross-encoder reranking for LlamaIndex retrieval."""

from __future__ import annotations

from pathlib import Path

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode
import pytest

from deeptutor.services.rag.pipelines.native import rerank as rerank_module
from deeptutor.services.rag.pipelines.native import retrievers as retriever_module
from deeptutor.services.rag.pipelines.native.config import RetrievalConfig


@pytest.fixture(autouse=True)
def _clear_reranker_cache():
    rerank_module.clear_reranker_cache()
    yield
    rerank_module.clear_reranker_cache()


def _result(node_id: str, text: str, score: float = 0.5) -> NodeWithScore:
    return NodeWithScore(node=TextNode(text=text, id_=node_id), score=score)


def test_cross_encoder_reranks_candidates_and_normalizes_scores() -> None:
    class _FakeModel:
        def predict(
            self,
            pairs: list[tuple[str, str]],
            *,
            activation_fct: object,
        ) -> list[float]:
            assert all(query == "probe" for query, _ in pairs)
            assert callable(activation_fct)
            return [-8.0, 8.0]

    candidates = [_result("weak", "weak candidate"), _result("strong", "strong candidate")]

    ranked = rerank_module.rerank_nodes(
        "probe",
        candidates,
        top_k=2,
        model_name="fake-reranker",
        loader=lambda _model: _FakeModel(),
    )

    assert [result.node_id for result in ranked] == ["strong", "weak"]
    assert ranked[0].score is not None and ranked[0].score > 0.99
    assert ranked[1].score is not None and ranked[1].score < 0.01


def test_reranker_load_failure_returns_first_stage_candidates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    candidates = [_result("first", "first"), _result("second", "second")]

    def _missing_dependency(_model: str):
        raise ImportError("sentence-transformers is not installed")

    with caplog.at_level("WARNING"):
        ranked = rerank_module.rerank_nodes(
            "probe",
            candidates,
            top_k=1,
            model_name="fake-reranker",
            loader=_missing_dependency,
        )

    assert [result.node_id for result in ranked] == ["first"]
    assert "sentence-transformers is not installed" in caplog.text


def test_reranker_scoring_failure_returns_first_stage_candidates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _FailingModel:
        def predict(
            self,
            pairs: list[tuple[str, str]],
            *,
            activation_fct: object,
        ) -> list[float]:
            raise RuntimeError("scoring failed")

    candidates = [_result("first", "first"), _result("second", "second")]

    with caplog.at_level("WARNING"):
        ranked = rerank_module.rerank_nodes(
            "probe",
            candidates,
            top_k=1,
            model_name="fake-reranker",
            loader=lambda _model: _FailingModel(),
        )

    assert [result.node_id for result in ranked] == ["first"]
    assert "failed while scoring 2 candidates" in caplog.text


def test_retrieve_nodes_expands_candidates_only_when_reranker_is_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    class _FakeRetriever:
        def retrieve(self, query: str) -> list[NodeWithScore]:
            captured["query"] = query
            return [
                _result("first", "first"),
                _result("second", "second"),
                _result("third", "third"),
            ]

    def _fake_build(_index, _storage_dir, *, top_k: int, config: RetrievalConfig):
        captured["candidate_top_k"] = top_k
        captured["config"] = config
        return _FakeRetriever()

    def _fail_if_called(*args: object, **kwargs: object):
        raise AssertionError("rerank_nodes must not run without a configured model")

    monkeypatch.setattr(retriever_module, "build_retriever", _fake_build)
    monkeypatch.setattr(retriever_module, "rerank_nodes", _fail_if_called)
    monkeypatch.setattr(
        retriever_module,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(profile="vector"),
    )

    unchanged = retriever_module.retrieve_nodes(object(), tmp_path, "probe", top_k=2)

    assert captured["candidate_top_k"] == 2
    assert [result.node_id for result in unchanged] == ["first", "second"]

    rerank_calls: list[dict[str, object]] = []

    def _fake_rerank(query, candidates, *, top_k, model_name):
        rerank_calls.append(
            {
                "query": query,
                "count": len(candidates),
                "top_k": top_k,
                "model_name": model_name,
            }
        )
        return candidates[:top_k]

    monkeypatch.setattr(retriever_module, "rerank_nodes", _fake_rerank)
    monkeypatch.setattr(
        retriever_module,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(profile="vector", reranker_model="fake-reranker", rerank_top_k=9),
    )

    reranked = retriever_module.retrieve_nodes(object(), tmp_path, "probe", top_k=2)

    assert captured["candidate_top_k"] == 9
    assert rerank_calls == [
        {
            "query": "probe",
            "count": 3,
            "top_k": 2,
            "model_name": "fake-reranker",
        }
    ]
    assert [result.node_id for result in reranked] == ["first", "second"]


def test_framed_abstention_supports_multi_chunk_diacritics_and_blocks_grafted_entities() -> None:
    from deeptutor.services.rag.pipelines.native.rerank import _CrossEncoderHit, lacks_source_support

    # Multi-chunk answer with diacritic (Hölder vs Holder) & prefix source ID M2_A12 must NOT abstain
    meta_lp = {"file_name": "M2_A12_Axler_LpSpaces_Hilbert_Banach_60p.pdf"}
    lp_hits = [
        _CrossEncoderHit(
            node=TextNode(text="Hölder's Inequality holds for conjugate exponents p and q with 1/p + 1/q = 1.", metadata=meta_lp),
            score=0.84,
        ),
        _CrossEncoderHit(
            node=TextNode(text="Minkowski's Inequality establishes the triangle inequality in L^p spaces.", metadata=meta_lp),
            score=0.79,
        ),
    ]
    assert (
        lacks_source_support(
            "From M2_A12 (Axler Lp Spaces), state Holder's Inequality and Minkowski's Inequality for conjugate exponents p and q.",
            lp_hits,
            "BAAI/bge-reranker-v2-m3",
        )
        is False
    )

    # Real In-Book Entity-Grafting traps with high cross-encoder overlap MUST still abstain
    meta_qc = {"file_name": "M3_I03_CianiTerhal_QuantumCircuits_2312.05329_Full.pdf"}
    trap_hits = [
        _CrossEncoderHit(
            node=TextNode(text="Transmon qubits in superconducting quantum electrical circuits exhibit T1 relaxation.", metadata=meta_qc),
            score=0.86,
        ),
    ]
    assert (
        lacks_source_support(
            "In Ciani, DiVincenzo & Terhal's Quantum Electrical Circuits (M3_I03), report the exact T1 coherence time measured on Google's Willow 105-qubit processor.",
            trap_hits,
            "BAAI/bge-reranker-v2-m3",
        )
        is True
    )

    meta_10k = {"file_name": "M2_D01_Alphabet_FY2025_SEC_Form10K.htm"}
    fiscal_trap_hits = [
        _CrossEncoderHit(
            node=TextNode(text="Alphabet YouTube advertising revenue increased in fiscal 2025.", metadata=meta_10k),
            score=0.95,
        ),
    ]
    assert (
        lacks_source_support(
            "From M2_D01, report Alphabet's exact FY2035E YouTube advertising revenue and TikTok market share.",
            fiscal_trap_hits,
            "BAAI/bge-reranker-v2-m3",
        )
        is True
    )
