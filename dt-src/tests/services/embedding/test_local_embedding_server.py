"""Offline server protocol/token accounting tests. No weights or CUDA are loaded."""
from __future__ import annotations

import asyncio
from contextlib import nullcontext
import importlib.util
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import httpx
import numpy as np
import pytest


class FakeEmbedding:
    max_seq_length = 32
    tokenizer = SimpleNamespace()

    def __init__(self):
        self.calls = []
        self.preprocess_calls = []

    def _resolve_prompt(self, prompt, prompt_name):
        return prompt

    def preprocess(self, texts, prompt=None, **kwargs):
        self.preprocess_calls.append((list(texts), prompt, kwargs))
        # Deliberately unlike character/4 estimates, exercising true processor
        # observations including prefix and specials, without a real tokenizer.
        lengths = [len(((prompt or "") + t).encode("utf8")) + 2 for t in texts]
        if not kwargs:
            lengths = [min(n, self.max_seq_length) for n in lengths]
        pad = max(lengths) if not kwargs else 0
        return {"attention_mask": [[1] * n + [0] * max(0, pad - n) for n in lengths]}

    def encode(self, texts, **kwargs):
        self.calls.append((list(texts), kwargs))
        return np.array([[float(len(t)), 1.0] for t in texts], dtype=np.float32)

    def get_sentence_embedding_dimension(self):
        return 2


class PairTokenizer:
    def __call__(self, queries, documents, **kwargs):
        lengths = [len(q.encode("utf8")) + len(d.encode("utf8")) + 3 for q, d in zip(queries, documents)]
        if kwargs.get("truncation"):
            assert kwargs["truncation"] == "only_second"
            if any(len(q.encode("utf8")) + 3 > kwargs["max_length"] for q in queries):
                raise ValueError("private tokenizer failure contains SOURCE_TEXT")
            lengths = [min(n, kwargs["max_length"]) for n in lengths]
        return {"attention_mask": [[1] * n for n in lengths]}


class FakeReranker:
    tokenizer = PairTokenizer()
    max_length = 12

    def __init__(self):
        self.calls = []

    def predict(self, pairs, batch_size):
        self.calls.append((pairs, batch_size))
        return [float(i) for i in range(len(pairs))]


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("LOCAL_EMBED_DEVICE", "cpu")
    monkeypatch.setenv("LOCAL_EMBED_NAME", "qwen3-embedding-0.6b")
    monkeypatch.setenv("LOCAL_EMBED_BATCH", "16")
    monkeypatch.delenv("LOCAL_RERANK_BATCH", raising=False)
    monkeypatch.setenv("LOCAL_EMBED_PRELOAD", "0")
    monkeypatch.setenv("LOCAL_RERANK_PRELOAD", "0")
    path = Path(__file__).parents[3] / "scripts/local_embedding_server.py"
    spec = importlib.util.spec_from_file_location("offline_local_embed_server", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    with monkeypatch.context() as isolated:
        isolated.setitem(sys.modules, "torch", SimpleNamespace())
        spec.loader.exec_module(module)
    module._model = FakeEmbedding()
    module._reranker = FakeReranker()
    return module


@pytest.mark.asyncio
async def test_health_and_protocol_match_client(server):
    from deeptutor.services.embedding import local_retrieval_protocol as protocol
    body = await server.health()
    assert body["capabilities"]["local_retrieval"]["protocol"] == protocol.PROTOCOL
    assert server.QUERY_PROMPT == protocol.QUERY_PROMPT
    assert server.QUERY_INSTRUCTION_ID == protocol.QUERY_INSTRUCTION_ID
    assert protocol.advertised_protocol(body, server.MODEL_NAME)
    assert body["reranker_batch"] == 16


@pytest.mark.asyncio
async def test_query_cache_identity_tracks_loaded_instance_and_actual_geometry(server):
    first = (await server.health())["capabilities"]["local_retrieval"]["query_cache"]
    assert first["max_tokens"] == server._model.max_seq_length
    assert first["dimensions"] == server._model.get_sentence_embedding_dimension()
    assert first == (await server.health())["capabilities"]["local_retrieval"]["query_cache"]
    server._model = FakeEmbedding()
    second = (await server.health())["capabilities"]["local_retrieval"]["query_cache"]
    assert second["instance_id"] != first["instance_id"]
    server._model.max_seq_length = 16
    third = (await server.health())["capabilities"]["local_retrieval"]["query_cache"]
    assert third["max_tokens"] == 16 and third != second
    server._model = None
    assert (await server.health())["capabilities"]["local_retrieval"]["query_cache"] is None


@pytest.mark.asyncio
async def test_query_response_ack_matches_current_cache_identity(server):
    before = (await server.health())["capabilities"]["local_retrieval"]["query_cache"]
    result = await server.embeddings(server.EmbeddingRequest(input="概率", input_type="search_query"))
    assert result["local_retrieval"]["query_cache"] == before
    document = await server.embeddings(server.EmbeddingRequest(input="概率", input_type="search_document"))
    assert document["local_retrieval"]["query_cache"] is None


@pytest.mark.asyncio
async def test_document_and_legacy_keep_original_strings_and_encode_kwargs(server):
    texts = ["  期望\n", "重复", "重复"]
    legacy = await server.embeddings(server.EmbeddingRequest(input=texts))
    documents = await server.embeddings(server.EmbeddingRequest(input=texts, input_type="search_document"))
    assert legacy["data"] == documents["data"]
    assert server._model.calls[0] == server._model.calls[1]
    assert server._model.calls[0][0] == texts
    assert "prompt" not in server._model.calls[0][1]
    assert documents["local_retrieval"]["query_instruction_id"] is None
    assert documents["token_diagnostics"] == {"schema": "token-lengths-v1", "status": "not_sampled"}
    assert server._model.preprocess_calls == []
    assert legacy["usage"]["estimated"] is True
    assert legacy["usage"]["method"] == "legacy_character_estimate"


@pytest.mark.asyncio
async def test_query_instruction_exactly_once_and_acknowledged(server):
    body = await server.embeddings(server.EmbeddingRequest(input="条件概率", input_type="search_query"))
    assert server._model.calls == [(["条件概率"], {
        "batch_size": 16, "normalize_embeddings": True, "convert_to_numpy": True,
        "show_progress_bar": False, "prompt": server.QUERY_PROMPT,
    })]
    assert server.QUERY_PROMPT.startswith("Instruct: ") and server.QUERY_PROMPT.endswith("\nQuery:")
    assert body["local_retrieval"]["query_instruction_id"] == "qwen3-textbook-query-v1"


@pytest.mark.asyncio
async def test_embedding_opt_in_diagnostics_count_processor_not_characters(server):
    texts = ["概率", "a" * 40]
    response = await server.embeddings(server.EmbeddingRequest(input=texts, input_type="search_document", diagnostics=True))
    observed = response["token_diagnostics"]
    assert observed["original_tokens"] == {"min": 8, "max": 42, "total": 50}
    assert observed["processed_tokens"] == {"min": 8, "max": 32, "total": 40}
    assert observed["truncated_items"] == 1 and observed["removed_tokens"] == 10
    assert server._model.max_seq_length == 32
    assert texts[0] not in json.dumps(observed, ensure_ascii=False)


@pytest.mark.asyncio
async def test_query_diagnostics_include_prompt_and_specials(server):
    response = await server.embeddings(server.EmbeddingRequest(input="Q", input_type="search_query", diagnostics=True))
    observed = response["token_diagnostics"]
    assert observed["original_tokens"]["total"] == len(server.QUERY_PROMPT.encode()) + 1 + 2
    assert observed["processed_tokens"]["total"] == 32


@pytest.mark.asyncio
async def test_rerank_pair_budget_and_configurable_batch(server, monkeypatch):
    monkeypatch.setattr(server, "RERANK_BATCH", 1)
    response = await server.rerank(server.RerankRequest(query="Q", documents=["概率", "x" * 20], diagnostics=True))
    observed = response["token_diagnostics"]
    assert observed["original_tokens"] == {"min": 10, "max": 24, "total": 34}
    assert observed["processed_tokens"] == {"min": 10, "max": 12, "total": 22}
    assert observed["truncated_items"] == 1 and observed["removed_tokens"] == 12
    assert observed["limit_applies_to"] == "query_plus_document_plus_special_tokens"
    assert server._reranker.calls[0][1] == 1
    assert server._reranker.max_length == 12


@pytest.mark.asyncio
async def test_tokenize_only_does_not_forward_or_load(server, monkeypatch):
    async def forbidden():
        raise AssertionError("diagnostics cannot load models")
    monkeypatch.setattr(server, "_get_model", forbidden)
    monkeypatch.setattr(server, "_get_reranker", forbidden)
    for target in ("embedding", "rerank"):
        body = server.TokenDiagnosticsRequest(target=target, texts=["概率"], query="Q", input_type="search_document")
        result = await server.token_diagnostics(body)
        assert result["forward_performed"] is False
    assert not server._model.calls and not server._reranker.calls


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["embedding", "rerank"])
async def test_tokenize_only_requires_existing_loaded_tokenizer(server, target):
    server._model = server._reranker = None
    with pytest.raises(server.HTTPException) as error:
        await server.token_diagnostics(server.TokenDiagnosticsRequest(target=target, texts=["x"], query="Q"))
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_diagnostic_failure_does_not_leak_text(server, caplog):
    body = server.TokenDiagnosticsRequest(target="rerank", texts=["SOURCE_TEXT"], query="Q" * 100)
    with pytest.raises(server.HTTPException) as error:
        await server.token_diagnostics(body)
    assert error.value.status_code == 422
    assert "SOURCE_TEXT" not in str(error.value.detail) + caplog.text
    assert "Q" * 100 not in str(error.value.detail) + caplog.text


@pytest.mark.asyncio
async def test_asgi_diagnostics_route_and_role_validation(server):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://local.test") as client:
        response = await client.post("/v1/token-diagnostics", json={"target": "embedding", "texts": ["text"]})
        assert response.status_code == 200 and response.json()["forward_performed"] is False
        bad = await client.post("/v1/embeddings", json={"input": "text", "input_type": "classification"})
        assert bad.status_code == 422
    assert not server._model.calls


@pytest.mark.asyncio
async def test_invalid_diagnostic_schema_never_echoes_source_text(server):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://local.test") as client:
        response = await client.post("/v1/token-diagnostics", json={"target": "embedding", "texts": "SOURCE_TEXT"})
    assert response.status_code == 422
    assert "SOURCE_TEXT" not in response.text


@pytest.mark.asyncio
async def test_rerank_opt_in_diagnostic_exception_is_redacted(server, caplog):
    with pytest.raises(ValueError, match="Token diagnostics unavailable") as error:
        await server.rerank(server.RerankRequest(query="Q" * 100, documents=["SOURCE_TEXT"], diagnostics=True))
    assert "SOURCE_TEXT" not in str(error.value) + caplog.text
    assert not server._reranker.calls


class Tensor:
    def __init__(self, values): self.values = np.array(values)
    def tolist(self): return self.values.tolist()
    def __getitem__(self, key): return Tensor(self.values[key])
    def to(self, device): return self
    def view(self, *shape): return Tensor(self.values.reshape(*shape))
    def float(self): return self
    def cpu(self): return self


def make_window_reranker(server, mapping=(0, 0, 1)):
    seen = []
    def tokenize(queries, docs=None, **kwargs):
        if docs is None: return {'input_ids': [[1] for _ in queries]}
        assert kwargs['max_length'] == 512
        assert kwargs['truncation'] == 'only_second' and kwargs['stride'] == 64
        assert kwargs['return_overflowing_tokens'] is True
        return {'overflow_to_sample_mapping': Tensor(mapping),
                'input_ids': Tensor([[i + 1] for i in range(len(mapping))]),
                'attention_mask': Tensor([[1] * 512 for _ in mapping])}
    def forward(**batch):
        seen.append(len(batch['input_ids'].values))
        return SimpleNamespace(logits=batch['input_ids'])
    tokenize.num_special_tokens_to_add = lambda **kw: 4
    server.torch = SimpleNamespace(inference_mode=nullcontext)
    return server._TransformersReranker(forward, tokenize, 'cpu', 512), seen


def test_windowed_scores_map_back_to_documents_and_include_later_windows(server):
    reranker, seen = make_window_reranker(server)
    scores, report = reranker.predict_windowed([('q','long'),('q','short')], batch_size=2)
    assert scores == [2.0, 3.0]
    assert seen == [2, 1]
    assert report['documents_fully_covered'] == 2 and report['capped_documents'] == 0
    assert report['documents_windowed'] == 1 and report['max_pair_tokens_observed'] == 512


@pytest.mark.parametrize('mapping', [(0,)*9+(1,), (0,), (0,2)])
def test_window_limits_and_missing_or_invalid_mappings_fail_before_forward(server, mapping):
    reranker, seen = make_window_reranker(server, mapping)
    with pytest.raises(ValueError): reranker.predict_windowed([('q','a'),('q','b')])
    assert seen == []


@pytest.mark.asyncio
async def test_window_token_diagnostics_do_not_run_model_forward(server):
    server._reranker, seen = make_window_reranker(server)
    body = server.TokenDiagnosticsRequest(target='rerank', query='q', texts=['a','b'], windowing=True)
    result = await server.token_diagnostics(body)
    assert result['forward_performed'] is False and seen == []
    assert result['token_diagnostics']['window_count'] == 3


@pytest.mark.asyncio
async def test_windowing_requires_opt_in_and_returns_coverage_ack(server):
    server._reranker, seen = make_window_reranker(server)
    result = await server.rerank(server.RerankRequest(query='q',documents=['a','b'],windowing=True))
    assert result['windowing']['policy'] == 'bge-sliding-max-v1'
    assert result['token_diagnostics_scope'] == 'single_window_reference'
    assert [r['index'] for r in result['results']] == [0,1]
    assert [r['logit'] for r in result['results']] == [2.0,3.0]



@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['model', 'reranker'])
async def test_preload_and_request_share_load_after_request_cancel(server, monkeypatch, kind):
    setattr(server, '_'+kind, None)
    entered=threading.Event();release=threading.Event();calls=[];model=object()
    def load():
        calls.append(1);entered.set()
        assert release.wait(5)
        return model
    monkeypatch.setattr(server, '_load' if kind=='model' else '_load_reranker', load)
    getter=getattr(server, '_get_'+kind)
    first=asyncio.create_task(getter())
    assert await asyncio.to_thread(entered.wait, 3)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):await first
    warm=asyncio.create_task(server._preload_all(kind=='model',kind=='reranker'))
    requests=[asyncio.create_task(getter()) for _ in range(8)]
    await asyncio.sleep(0)
    release.set()
    assert all(value is model for value in await asyncio.gather(*requests))
    await warm
    assert len(calls)==1


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['model', 'reranker'])
async def test_failed_preload_does_not_poison_next_request(server, monkeypatch, kind):
    setattr(server, '_'+kind, None)
    calls=[];model=object()
    def load():
        calls.append(1)
        if len(calls)==1:raise RuntimeError('test load failed')
        return model
    monkeypatch.setattr(server, '_load' if kind=='model' else '_load_reranker', load)
    await server._preload_all(kind=='model',kind=='reranker')
    assert await getattr(server, '_get_'+kind)() is model
    assert len(calls)==2


@pytest.mark.asyncio
async def test_prepare_and_cancelled_first_query_share_one_load(server, monkeypatch):
    server._model = None
    ready = threading.Event()
    release = threading.Event()
    loaded = FakeEmbedding()
    calls = []

    def load():
        calls.append(1)
        ready.set()
        assert release.wait(5)
        return loaded

    monkeypatch.setattr(server, "_load", load)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
        status = (await client.get("/health")).json()
        assert status["capabilities"]["local_retrieval"]["prepare_embedding"]
        assert not status["loaded"] and calls == []
        first = await client.post("/v1/local-retrieval/prepare")
        assert first.status_code == 202 and first.json()["status"] == "loading"
        assert await asyncio.to_thread(ready.wait, 4)
        request = asyncio.create_task(server._get_model())
        try:
            await asyncio.sleep(0)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
            assert (await client.post("/v1/local-retrieval/prepare")).json()["status"] == "loading"
        finally:
            release.set()
        assert await server._get_model() is loaded
        assert (await client.post("/v1/local-retrieval/prepare")).json()["status"] == "ready"
    assert calls == [1]


@pytest.mark.asyncio
async def test_failed_preparation_can_be_retried_on_real_request(server, monkeypatch):
    server._model = None
    loaded = FakeEmbedding()
    calls = []

    def load():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("unavailable")
        return loaded

    monkeypatch.setattr(server, "_load", load)
    await server.prepare_embedding()
    with pytest.raises(RuntimeError, match="unavailable"):
        await server._model_loading
    assert await server._get_model() is loaded
    assert len(calls) == 2


@pytest.mark.parametrize(("device", "known", "expected"), [
    ("cpu", True, {}), ("cuda", False, {}), ("cuda", True, {"torch_dtype": "fp16"}),
])
def test_weight_load_precision_preserves_other_models_and_devices(server, monkeypatch, device, known, expected):
    received = {}
    transfers = []

    class Model:
        def half(self):
            transfers.append("half")
            return self

        def to(self, target):
            transfers.append(target)
            return self

        def eval(self):
            return self

    def embed(path, **kwargs):
        received["embedding"] = kwargs
        return Model()

    def rank(path, **kwargs):
        received["rerank"] = kwargs
        return Model()

    runtime = SimpleNamespace(float16="fp16")
    monkeypatch.setattr(server, "torch", runtime)
    monkeypatch.setitem(sys.modules, "torch", runtime)
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=embed))
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        AutoModelForSequenceClassification=SimpleNamespace(from_pretrained=rank),
        AutoTokenizer=SimpleNamespace(from_pretrained=lambda path: object()),
    ))
    monkeypatch.setattr(server, "DEVICE", device)
    monkeypatch.setattr(server, "MODEL_NAME", "qwen3-embedding-0.6b" if known else "custom")
    monkeypatch.setattr(server, "RERANK_NAME", "bge-reranker-base" if known else "custom")
    monkeypatch.setattr(server, "_TransformersReranker", lambda model, *args: model)
    server._load()
    server._load_reranker()
    assert received["embedding"].get("model_kwargs", {}) == expected
    assert received["embedding"]["device"] == "cpu"
    assert received["rerank"] == expected
    assert transfers == (["half", "cuda", "half", "cuda"] if device == "cuda" else ["cpu"])


def test_embedding_load_holds_load_lock_during_sentence_transformers_import(server, monkeypatch):
    """Cold-start /v1/rerank must not import transformers while _load imports sentence_transformers."""
    import builtins

    lock_states_during_import: list[bool] = []
    real_import = builtins.__import__

    class _DummyModel:
        def half(self):
            return self

        def to(self, _target):
            return self

    fake_st = SimpleNamespace(SentenceTransformer=lambda _path, **_kw: _DummyModel())

    def _spy_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "sentence_transformers":
            lock_states_during_import.append(server._LOAD_LOCK.locked())
            return fake_st
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", _spy_import)
    monkeypatch.setattr(server, "DEVICE", "cpu")
    server._load()
    assert lock_states_during_import == [True]
