"""Draft-only protocol checks using HTTP fakes, never a real service/model."""

import importlib.util
import io
import json
import os
from pathlib import Path
import time
import urllib.error
from urllib.parse import urlsplit
import urllib.request

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode
import pytest

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8123/v1/rerank"


@pytest.fixture
def draft(monkeypatch):
    from deeptutor.services.rag.pipelines.native import rerank as module

    module.clear_reranker_cache()
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "1")
    monkeypatch.setenv("DEEPTUTOR_RERANK_REMOTE", "1")
    monkeypatch.setenv("DEEPTUTOR_RERANK_URL", URL)
    return module


def capability():
    return {
        "rerank_model": "bge-reranker-base",
        "rerank_windowing": {
            "supported": True,
            "policy": "bge-sliding-max-v1",
            "max_length": 512,
            "stride": 64,
            "max_windows_per_document": 8,
        },
    }


def response(count=2):
    return {
        "model": "bge-reranker-base",
        "results": [{"index": i, "logit": float(i)} for i in reversed(range(count))],
        "windowing": {
            "applied": True,
            "policy": "bge-sliding-max-v1",
            "document_count": count,
            "window_count": count + 1,
            "documents_windowed": 1,
            "documents_fully_covered": count,
            "capped_documents": 0,
            "max_windows_per_document": 8,
            "stride": 64,
            "input_limit": 512,
            "max_pair_tokens_observed": 512,
        },
    }


def http_fake(monkeypatch, draft, health=None, result=None, error=None):
    calls = []

    def local_open(req, timeout):
        calls.append((req.full_url, req.method, json.loads(req.data) if req.data else None))
        if req.method == "GET":
            return io.BytesIO(json.dumps(capability() if health is None else health).encode())
        if error:
            raise error
        return io.BytesIO(json.dumps(response() if result is None else result).encode())

    monkeypatch.setattr(draft, "_local_open", local_open)
    return calls


def test_negotiated_request_has_role_ack_coverage_and_original_result_order(monkeypatch, draft):
    calls = http_fake(monkeypatch, draft)
    assert draft._remote_rerank_logits(
        URL, "private query", ["private1", "private2"], "BAAI/bge-reranker-base"
    ) == [0.0, 1.0]
    assert calls[0] == ("http://127.0.0.1:8123/health", "GET", None)
    assert calls[1][2] == {
        "query": "private query",
        "documents": ["private1", "private2"],
        "model": "BAAI/bge-reranker-base",
        "windowing": True,
    }


@pytest.mark.parametrize(
    "url,model",
    [
        ("https://example.test/v1/rerank", "bge-reranker-base"),
        ("http://localhost:8123/v1/rerank", "bge-reranker-base"),
        (URL, "other-model"),
        ("http://127.0.0.1:8123/v1/rerank?token=secret", "bge-reranker-base"),
        ("http://user:secret@127.0.0.1:8123/v1/rerank", "bge-reranker-base"),
    ],
)
def test_remote_ineligible_keeps_original_payload_without_discovery(monkeypatch, draft, url, model):
    monkeypatch.setattr(
        draft,
        "_local_open",
        lambda *a, **k: pytest.fail("Must not discover remote/ineligible endpoint"),
    )
    payloads = []

    def remote(req, timeout):
        payloads.append(json.loads(req.data))
        return io.BytesIO(json.dumps(response()).encode())

    monkeypatch.setattr(draft, "_configured_open", remote)
    if urlsplit(url).username:
        with pytest.raises(ValueError, match="restricted address"):
            draft._remote_rerank_logits(url, "q", ["a", "b"], model)
        assert payloads == []
        return
    assert draft._remote_rerank_logits(url, "q", ["a", "b"], model) == [0.0, 1.0]
    assert payloads == [{"query": "q", "documents": ["a", "b"], "model": model}]


def test_explicit_legacy_retains_payload_and_existing_fallback(monkeypatch, draft):
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "0")
    calls = http_fake(monkeypatch, draft, health={"rerank_model": "bge-reranker-base"})
    payloads = []

    def legacy(req, timeout):
        payloads.append(json.loads(req.data))
        raise OSError("offline legacy service")

    monkeypatch.setattr(draft, "_configured_open", legacy)
    sentinel = object()
    monkeypatch.setattr(draft, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: sentinel)
    assert (
        draft.rerank_nodes(
            "q", [NodeWithScore(node=TextNode(text="a"))], top_k=1, model_name="bge-reranker-base"
        )
        is sentinel
    )
    assert len(calls) == 1 and "windowing" not in payloads[0]


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.pop("windowing"),
        lambda b: b["windowing"].update(documents_fully_covered=1),
        lambda b: b["windowing"].update(capped_documents=1),
        lambda b: b["windowing"].update(window_count=20),
        lambda b: b["windowing"].update(documents_windowed=0),
        lambda b: b["windowing"].update(input_limit=8192),
        lambda b: b["results"][0].update(index=0),
        lambda b: b["results"][0].update(logit=float("nan")),
    ],
)
def test_negotiated_invalid_ack_or_scores_never_fallback(monkeypatch, draft, change, caplog):
    body = response()
    change(body)
    http_fake(monkeypatch, draft, result=body)
    monkeypatch.setattr(
        draft, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: pytest.fail("Must not load another model")
    )
    nodes = [
        NodeWithScore(node=TextNode(text="PRIVATE_BODY_ONE")),
        NodeWithScore(node=TextNode(text="PRIVATE_BODY_TWO")),
    ]
    with pytest.raises(draft.LocalRerankProtocolError) as caught:
        draft.rerank_nodes("PRIVATE_QUERY", nodes, top_k=1, model_name="bge-reranker-base")
    assert "PRIVATE_" not in str(caught.value) + caplog.text


@pytest.mark.parametrize(
    "failure",
    [OSError("PRIVATE_BODY"), urllib.error.HTTPError(URL, 422, "PRIVATE_QUERY", {}, None)],
)
def test_negotiated_transport_422_cannot_downgrade_or_echo_text(
    monkeypatch, draft, failure, caplog
):
    calls = http_fake(monkeypatch, draft, error=failure)
    monkeypatch.setattr(
        draft, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: pytest.fail("Must not load another model")
    )
    with pytest.raises(draft.LocalRerankProtocolError) as caught:
        draft.rerank_nodes(
            "PRIVATE_QUERY",
            [NodeWithScore(node=TextNode(text="PRIVATE_BODY"))],
            top_k=1,
            model_name="bge-reranker-base",
        )
    assert len(calls) == 2 and "PRIVATE_" not in str(caught.value) + caplog.text


def test_short_ttl_and_url_model_change_never_reuse_other_config(monkeypatch, draft):
    clock = [10.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    calls = http_fake(monkeypatch, draft)
    assert draft._local_rerank_policy(URL, "bge-reranker-base")
    assert draft._local_rerank_policy(URL, "bge-reranker-base")
    assert len(calls) == 1
    clock[0] += draft._WINDOW_CAPABILITY_TTL + 1
    assert draft._local_rerank_policy(URL, "bge-reranker-base") and len(calls) == 2
    assert (
        draft._local_rerank_policy(URL.replace("8123", "8124"), "bge-reranker-base")
        and len(calls) == 3
    )
    assert draft._local_rerank_policy(URL, "BAAI/bge-reranker-base") and len(calls) == 4
    assert not draft._local_rerank_policy(URL, "other-model")
    assert draft._local_rerank_policy(URL, "bge-reranker-base") and len(calls) == 5
    draft.clear_reranker_cache()
    assert draft._local_rerank_policy(URL, "bge-reranker-base") and len(calls) == 6


def test_capability_refresh_failure_after_success_does_not_downgrade(monkeypatch, draft):
    http_fake(monkeypatch, draft)
    assert draft._local_rerank_policy(URL, "bge-reranker-base")
    draft._WINDOW_CAPABILITY = (draft._WINDOW_CAPABILITY[0], 0.0, True)

    def fail(*a, **k):
        raise OSError("PRIVATE_BODY")

    monkeypatch.setattr(draft, "_local_open", fail)
    with pytest.raises(draft.LocalRerankProtocolError):
        draft._local_rerank_policy(URL, "bge-reranker-base")


def test_local_transport_disables_proxy_and_redirect(monkeypatch, draft):
    import httpx

    from deeptutor.utils.pinned_http import PinnedTransport

    calls = []

    def dispatch(transport, request):
        calls.append((str(request.url), transport.route(str(request.url))))
        return httpx.Response(302, headers={"location": "https://next.example/"})

    monkeypatch.setattr(PinnedTransport, "handle_request", dispatch)
    with pytest.raises(urllib.error.HTTPError) as caught:
        draft._local_open(urllib.request.Request(URL), 5)
    assert caught.value.code == 302
    assert calls == [(URL, {"trust_env": False})]


def test_default_local_scoring_uses_body_preserves_visual_caption_short_section_and_original_nodes(
    monkeypatch, draft
):
    monkeypatch.delenv("DEEPTUTOR_RERANK_WINDOWING")
    body = response()
    body.pop("windowing")  # Body-only does not require a window acknowledgement.
    calls = http_fake(monkeypatch, draft, result=body)
    nodes = [
        NodeWithScore(
            node=TextNode(
                text="[Source visual] 图注：正态曲线\nSection: 方差",
                metadata={
                    "caption": "正态曲线",
                    "file_path": "TECHNICAL_PATH",
                    "source_digest": "TECHNICAL_HASH",
                },
            )
        ),
        NodeWithScore(
            node=TextNode(
                text="§ 2.1 条件概率",
                metadata={"parser_signature": "TECHNICAL_SIGNATURE", "page": 42},
            )
        ),
    ]
    original = [node.node.model_dump() for node in nodes]
    ranked = draft.rerank_nodes("q", nodes, top_k=2, model_name="bge-reranker-base")
    assert calls[1][2]["documents"] == [node.node.text for node in nodes]
    assert "windowing" not in calls[1][2]
    assert "TECHNICAL_" not in json.dumps(calls[1][2])
    assert ranked[0].node is nodes[1].node and ranked[1].node is nodes[0].node
    assert [node.node.model_dump() for node in nodes] == original


def local_identity_without_windows():
    return {
        "rerank_model": "bge-reranker-base",
        "capabilities": {
            "local_retrieval": {
                "protocol": "deeptutor-local-retrieval",
                "version": 1,
                "query_instruction_id": "qwen3-textbook-query-v1",
            }
        },
    }


def test_body_policy_can_use_existing_local_protocol_without_window_capability(monkeypatch, draft):
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "0")
    calls = http_fake(
        monkeypatch,
        draft,
        health=local_identity_without_windows(),
        result={"results": [{"index": 0, "logit": 1.0}]},
    )
    node = TextNode(text="正文", metadata={"file_path": "TECHNICAL_PATH"})
    ranked = draft.rerank_nodes(
        "q", [NodeWithScore(node=node)], top_k=1, model_name="bge-reranker-base"
    )
    assert calls[1][2]["documents"] == ["正文"] and "windowing" not in calls[1][2]
    assert ranked[0].node is node


@pytest.mark.parametrize("health", [{}, local_identity_without_windows()])
def test_explicit_window_request_cannot_be_ignored_when_service_lacks_support(
    monkeypatch, draft, health
):
    calls = http_fake(monkeypatch, draft, health=health)
    monkeypatch.setattr(
        draft, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: pytest.fail("No hidden local model")
    )
    with pytest.raises(draft.LocalRerankProtocolError, match="explicitly requested"):
        draft.rerank_nodes(
            "q", [NodeWithScore(node=TextNode(text="a"))], top_k=1, model_name="bge-reranker-base"
        )
    assert len(calls) == 1


def test_unknown_legacy_service_keeps_llm_metadata_payload(monkeypatch, draft):
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "0")
    http_fake(monkeypatch, draft, health={})
    calls = []

    def legacy(req, timeout):
        calls.append(json.loads(req.data))
        return io.BytesIO(json.dumps({"results": [{"index": 0, "logit": 1.0}]}).encode())

    monkeypatch.setattr(draft, "_configured_open", legacy)
    node = TextNode(text="正文", metadata={"file_path": "EXISTING_REMOTE_METADATA"})
    draft.rerank_nodes("q", [NodeWithScore(node=node)], top_k=1, model_name="bge-reranker-base")
    assert "EXISTING_REMOTE_METADATA" in calls[0]["documents"][0]
    assert "windowing" not in calls[0]


def test_empty_body_does_not_invent_semantic_metadata_fallback(monkeypatch, draft):
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "0")
    calls = http_fake(monkeypatch, draft, result={"results": [{"index": 0, "logit": 0.0}]})
    node = TextNode(text="", metadata={"caption": "caption only", "file_path": "TECHNICAL_PATH"})
    ranked = draft.rerank_nodes(
        "q", [NodeWithScore(node=node)], top_k=1, model_name="bge-reranker-base"
    )
    assert calls[1][2]["documents"] == [""]
    assert ranked[0].node is node and node.metadata["caption"] == "caption only"


def test_negotiated_body_only_failure_does_not_load_another_model(monkeypatch, draft):
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "0")
    http_fake(monkeypatch, draft, error=OSError("PRIVATE_TEXT"))
    monkeypatch.setattr(
        draft, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: pytest.fail("No hidden local model")
    )
    with pytest.raises(draft.LocalRerankProtocolError):
        draft.rerank_nodes(
            "q",
            [NodeWithScore(node=TextNode(text="body"))],
            top_k=1,
            model_name="bge-reranker-base",
        )


def test_absolute_model_path_requires_matching_service_hash_not_model_substring(
    monkeypatch, draft, tmp_path
):
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "0")
    model = str(tmp_path / "neutral-name/weights")  # Deliberately contains no BGE name.
    health = capability()
    health["rerank_model_path_sha256"] = draft._local_model_path_sha(model)
    calls = http_fake(
        monkeypatch, draft, health=health, result={"results": [{"index": 0, "logit": 1.0}]}
    )
    node = TextNode(text="正文", metadata={"file_path": "TECHNICAL_PATH"})
    ranked = draft.rerank_nodes("q", [NodeWithScore(node=node)], top_k=1, model_name=model)
    assert calls[1][2]["documents"] == ["正文"] and calls[1][2]["model"] == model
    assert ranked[0].node is node


@pytest.mark.parametrize("window", ["0", "1"])
def test_advertised_wrong_path_hash_cannot_silently_fallback(
    monkeypatch, draft, tmp_path, window, caplog
):
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", window)
    model = str(tmp_path / "PRIVATE_MODEL_DIR")
    health = capability()
    health["rerank_model_path_sha256"] = "f" * 64
    calls = http_fake(monkeypatch, draft, health=health)
    monkeypatch.setattr(
        draft, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: pytest.fail("No hidden model fallback")
    )
    with pytest.raises(draft.LocalRerankProtocolError, match="does not match") as caught:
        draft.rerank_nodes(
            "q", [NodeWithScore(node=TextNode(text="body"))], top_k=1, model_name=model
        )
    assert len(calls) == 1 and "PRIVATE_MODEL_DIR" not in str(caught.value) + caplog.text


def test_missing_path_hash_retains_unknown_legacy_payload_and_explicit_window_rejects(
    monkeypatch, draft, tmp_path
):
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "0")
    model = str(tmp_path / "bge-reranker-base")
    http_fake(monkeypatch, draft)  # Name/capability alone cannot bind this path.
    seen = []

    def legacy(req, timeout):
        seen.append(json.loads(req.data))
        return io.BytesIO(json.dumps({"results": [{"index": 0, "logit": 1.0}]}).encode())

    monkeypatch.setattr(draft, "_configured_open", legacy)
    draft.rerank_nodes(
        "q",
        [NodeWithScore(node=TextNode(text="body", metadata={"file_path": "OLD_METADATA"}))],
        top_k=1,
        model_name=model,
    )
    assert "OLD_METADATA" in seen[0]["documents"][0]
    monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", "1")
    with pytest.raises(draft.LocalRerankProtocolError, match="explicitly requested"):
        draft.rerank_nodes(
            "q", [NodeWithScore(node=TextNode(text="body"))], top_k=1, model_name=model
        )


def test_path_hash_normalizes_dot_segments_case_and_separators(draft, tmp_path):
    target = tmp_path / "some-model/weights"
    equivalent = str(target.parent / "extra/../weights")
    if os.name == "nt":
        equivalent = equivalent.replace("/", "\\").upper()
    assert draft._local_model_path_sha(str(target)) == draft._local_model_path_sha(equivalent)


@pytest.mark.parametrize(
    "path",
    [
        r"\\server\share\bge-reranker-base",
        r"\\?\C:\weights",
        r"\\.\C:\weights",
        r"C:relative\bge",
        r"relative\model",
    ],
)
def test_unc_device_and_relative_paths_do_not_qualify_for_discovery(draft, path):
    assert draft._local_model_path_sha(path) is None
    assert draft._window_health_url(URL, path) is None


@pytest.mark.skipif(os.name != "nt", reason="Windows junction/UNC path policy")
def test_path_resolving_to_unc_is_rejected_after_normalization(monkeypatch, draft, tmp_path):
    original = str(tmp_path / "local-alias")
    with monkeypatch.context() as local:
        local.setattr(Path, "resolve", lambda *a, **kw: Path(r"\\server\share\weights"))
        assert draft._local_model_path_sha(original) is None


@pytest.mark.parametrize("flag", [None, "0", "1"])
def test_per_request_coverage_with_default_launch_does_not_change_other_requests(
    monkeypatch, draft, flag
):
    if flag is None:
        monkeypatch.delenv("DEEPTUTOR_RERANK_WINDOWING", raising=False)
    else:
        monkeypatch.setenv("DEEPTUTOR_RERANK_WINDOWING", flag)
    calls = http_fake(monkeypatch, draft)
    nodes = [NodeWithScore(node=TextNode(text=t)) for t in ["definition", "formula at end"]]
    draft.rerank_nodes("q", nodes, top_k=2, model_name="bge-reranker-base", windowing=True)
    draft.rerank_nodes("q", nodes, top_k=2, model_name="bge-reranker-base")
    posts = [c[2] for c in calls if c[1] == "POST"]
    assert posts[0]["windowing"] is True
    assert posts[1].get("windowing", False) == (flag == "1")
    assert os.environ.get("DEEPTUTOR_RERANK_WINDOWING") == flag


def test_explicit_coverage_on_default_launch_rejects_missing_ack(monkeypatch, draft):
    monkeypatch.delenv("DEEPTUTOR_RERANK_WINDOWING", raising=False)
    value = response()
    value.pop("windowing")
    http_fake(monkeypatch, draft, result=value)
    monkeypatch.setattr(
        draft, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: pytest.fail("No truncating fallback")
    )
    with pytest.raises(draft.LocalRerankProtocolError, match="acknowledge"):
        draft.rerank_nodes(
            "q",
            [NodeWithScore(node=TextNode(text=t)) for t in ["a", "b"]],
            top_k=2,
            model_name="bge-reranker-base",
            windowing=True,
        )


@pytest.mark.parametrize("value", [1, "1", {}, []])
def test_invalid_per_request_windowing_is_rejected_before_transport(monkeypatch, draft, value):
    monkeypatch.setattr(draft, "_local_open", lambda *a, **kw: pytest.fail("No transport"))
    with pytest.raises(ValueError, match="boolean"):
        draft.rerank_nodes(
            "q",
            [NodeWithScore(node=TextNode(text="a"))],
            top_k=1,
            model_name="bge-reranker-base",
            windowing=value,
        )
