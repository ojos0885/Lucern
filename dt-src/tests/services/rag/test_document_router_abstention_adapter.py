"""The document router consumes the existing model's decision and probability unchanged."""

import pytest

from deeptutor.services.rag import abstention_calibrator


@pytest.mark.parametrize("verdict", [None, (True, 0.45), (False, 0.62)])
def test_router_verdict_delegates_to_hybrid_model_without_rethresholding(monkeypatch, verdict):
    nodes = [{"text": "lens", "score": 0.83, "metadata": {"doc_id": "book"}}]
    calls = []

    def predict(query, evidence, **signals):
        calls.append((query, evidence, signals))
        return verdict

    monkeypatch.setattr(abstention_calibrator, "predict_abstention", predict)
    result = abstention_calibrator.score_abstention_probability(
        "optics",
        nodes,
        mode="hybrid",
        dense_scores=[0.83],
        rrf_top1=0.016,
    )
    assert calls == [
        ("optics", nodes, {"mode": "hybrid_14d", "dense_scores": [0.83], "rrf_top1": 0.016})
    ]
    assert result == (None if verdict is None else {"abstain": verdict[0], "p_abstain": verdict[1]})
