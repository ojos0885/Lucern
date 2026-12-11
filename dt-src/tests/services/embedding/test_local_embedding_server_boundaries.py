"""Additional offline review tests; import existing server fakes, no model loading."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

spec = importlib.util.spec_from_file_location('server_review_fakes', Path(__file__).with_name('test_local_embedding_server.py'))
support = importlib.util.module_from_spec(spec)
spec.loader.exec_module(support)
server = support.server

@pytest.mark.parametrize('pairs', [[('q'*4001,'d')], [('q','d'*32001)], [('q','d')]*129])
def test_character_and_document_caps_reject_before_forward(server,pairs):
    reranker, seen = support.make_window_reranker(server)
    with pytest.raises(ValueError,match='bounded request'):
        reranker.predict_windowed(pairs)
    assert seen == []

def test_query_token_budget_reserves_more_than_overlap_before_forward(server):
    reranker, seen = support.make_window_reranker(server)
    def tokenizer(*args,**kw):
        assert len(args)==1
        return {'input_ids':[[1]*444]}
    tokenizer.num_special_tokens_to_add = lambda **kw:4
    reranker.tokenizer=tokenizer
    with pytest.raises(ValueError,match='insufficient space'):
        reranker.predict_windowed([('query','doc')])
    assert seen == []

@pytest.mark.parametrize('values', [[float('nan'),1.0],[float('inf'),1.0],[1.0]])
def test_nonfinite_or_partial_forward_results_fail(server,values):
    reranker, _ = support.make_window_reranker(server)
    reranker.model=lambda **kw:SimpleNamespace(logits=support.Tensor(values))
    with pytest.raises(ValueError):
        reranker.predict_windowed([('q','a'),('q','b')],batch_size=2)

@pytest.mark.asyncio
async def test_rejected_window_request_does_not_echo_query_or_text(server,caplog):
    server._reranker, seen=support.make_window_reranker(server)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app),base_url='http://local.test') as client:
        response=await client.post('/v1/rerank',json={'query':'PRIVATE_QUERY'*400,
            'documents':['PRIVATE_DOCUMENT'],'windowing':True})
    assert response.status_code==422
    assert response.json()['detail']['code']=='windowing_input_unavailable'
    assert 'PRIVATE_' not in response.text+caplog.text
    assert seen == []


@pytest.mark.asyncio
async def test_health_model_path_hash_matches_client_without_exposing_path(server,monkeypatch,tmp_path):
    import ast
    from deeptutor.services.rag.pipelines.native import rerank
    model=str(tmp_path/'PRIVATE_MODEL_DIRECTORY/weights')
    monkeypatch.setattr(server,'RERANK_MODEL',model)
    health=await server.health()
    assert health['rerank_model_path_sha256']==rerank._local_model_path_sha(model)
    assert 'PRIVATE_MODEL_DIRECTORY' not in str(health)
    bodies=[]
    for path in (Path(server.__file__),Path(rerank.__file__)):
        tree=ast.parse(path.read_text(encoding='utf-8'))
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_local_model_path_sha')
        bodies.append(ast.dump(function,include_attributes=False))
    assert bodies[0]==bodies[1]
