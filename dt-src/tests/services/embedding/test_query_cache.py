import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
import sqlite3
import struct
import time

import httpx
import pytest

from deeptutor.services.embedding import query_cache as cache
from deeptutor.services.embedding.adapters.base import EmbeddingRequest
from deeptutor.services.embedding.adapters.openai_compatible import OpenAICompatibleEmbeddingAdapter
from deeptutor.services.embedding.local_retrieval_protocol import PROTOCOL, VERSION, QUERY_INSTRUCTION_ID

MODEL='qwen3-embedding-0.6b'
ENDPOINT='http://127.0.0.1:8124/v1/embeddings'


def health():
    return {'loaded':True,'dim':2,'capabilities':{'local_retrieval':{
        'protocol':PROTOCOL,'version':VERSION,'model':MODEL,'query_instruction_id':QUERY_INSTRUCTION_ID,
        'input_types':['search_query','search_document'],
        'query_cache':{'schema':cache.SCHEMA,'instance_id':'a'*64,'model':MODEL,
                       'query_instruction_id':QUERY_INSTRUCTION_ID,'dimensions':2,'max_tokens':1024,'normalize':True}}}}


def key(query='概率', contract=None, endpoint=ENDPOINT):
    return cache.query_key(endpoint=endpoint,model=MODEL,contract=contract or cache.cache_contract(health(),MODEL),query=query)


def test_key_changes_for_text_endpoint_and_every_semantic_contract_field():
    original=key()
    assert original!=key(' 概率')!=key('概率\n')
    assert original!=key(endpoint='http://127.0.0.1:8125/v1/embeddings')
    for field,value in [('instance_id','b'*64),('query_instruction_id','next-v2'),('dimensions',3),
                        ('max_tokens',512),('normalize',False),('model','other'),('schema','next')]:
        contract=cache.cache_contract(health(),MODEL);contract[field]=value
        assert key(contract=contract)!=original
    with pytest.raises(ValueError):key(endpoint='https://api.example.test/v1/embeddings')


@pytest.mark.parametrize('change',[
    lambda x:x.update(loaded=False),lambda x:x.update(dim=3),
    lambda x:x['capabilities']['local_retrieval'].pop('query_cache'),
    lambda x:x['capabilities']['local_retrieval']['query_cache'].update(instance_id='not-an-identity'),
    lambda x:x['capabilities']['local_retrieval']['query_cache'].update(dimensions=True),
    lambda x:x['capabilities']['local_retrieval']['query_cache'].update(normalize=False),
])
def test_incomplete_or_incompatible_cache_extension_is_not_used(change):
    body=health();change(body)
    assert cache.cache_contract(body,MODEL) is None


def test_disk_roundtrip_exact_vectors_without_query_text(tmp_path):
    path=tmp_path/'cache.sqlite3';store=cache.QueryVectorCache(path)
    private_query='不要把这条私人学习问题保存在缓存正文'
    k=key(private_query);vector=[-0.0,0.1234567890123456]
    assert store.get(k,dimension=2) is None and not path.exists()
    assert store.put(k,vector)
    got=cache.QueryVectorCache(path).get(k,dimension=2)
    assert struct.pack('<2d',*got)==struct.pack('<2d',*vector)
    assert private_query.encode('utf8') not in path.read_bytes()
    assert store.get(k,dimension=3) is None


def test_corrupt_value_is_miss_and_does_not_overwrite_database(tmp_path):
    path=tmp_path/'cache.sqlite3';store=cache.QueryVectorCache(path);k=key()
    store.put(k,[1.0,0.0])
    with sqlite3.connect(path) as db:db.execute('UPDATE query_vectors SET checksum=?',('bad',))
    before=path.read_bytes()
    assert store.get(k,dimension=2) is None
    assert path.read_bytes()==before


def test_fifo_entry_and_payload_budgets(tmp_path):
    path=tmp_path/'cache.sqlite3';store=cache.QueryVectorCache(path,max_entries=3,max_payload_bytes=32)
    for i in range(20):assert store.put(key(str(i)),[float(i),0.0])
    assert store.get(key('0'),dimension=2) is None
    assert store.get(key('19'),dimension=2)==[19.0,0.0]
    with sqlite3.connect(path) as db:
        count,total=db.execute('SELECT count(*),sum(length(vector)) FROM query_vectors').fetchone()
    assert count<=3 and total<=32 and path.stat().st_size<=cache.MAX_DATABASE_BYTES


@pytest.mark.parametrize('mode',['corrupt','foreign-v0','foreign-v1','future-schema'])
def test_foreign_or_broken_database_is_preserved(tmp_path,mode):
    path=tmp_path/'cache.sqlite3'
    if mode=='corrupt':path.write_bytes(b'not sqlite; preserve me')
    else:
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE learning_records (value TEXT)')
            if mode=='foreign-v1':db.execute('PRAGMA user_version=1')
            if mode=='future-schema':db.execute('PRAGMA user_version=7')
    before=path.read_bytes();store=cache.QueryVectorCache(path)
    assert store.get(key(),dimension=2) is None
    assert store.put(key(),[1.0,0.0]) is False
    assert path.read_bytes()==before


def test_locked_database_quickly_falls_back(tmp_path):
    path=tmp_path/'cache.sqlite3';store=cache.QueryVectorCache(path);store.put(key(),[1.0,0.0])
    with sqlite3.connect(path) as db:
        db.execute('BEGIN EXCLUSIVE')
        started=time.monotonic()
        assert not store.put(key('second'),[0.0,1.0])
        assert time.monotonic()-started<1.5


def test_parallel_connections_never_return_mixed_vectors(tmp_path):
    store=cache.QueryVectorCache(tmp_path/'cache.sqlite3')
    def run(i):
        k=key(str(i));vector=[float(i),float(i+1)]
        if store.put(k,vector):assert store.get(k,dimension=2)==vector
    with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(run,range(20)))


@pytest.mark.parametrize('vector',[[],[True],[float('nan')],[float('inf')],['x']])
def test_invalid_vectors_never_enter_cache(tmp_path,vector):
    store=cache.QueryVectorCache(tmp_path/'cache.sqlite3')
    with pytest.raises(ValueError):store.put(key(),vector)
    assert not store.path.exists()


def setup_transport(monkeypatch,tmp_path):
    state={'health':health(),'get':0,'post':0,'health_error':False,'ack':True}
    store=cache.QueryVectorCache(tmp_path/'cache.sqlite3')
    monkeypatch.setattr(cache,'current_cache',lambda:store)
    async def get(self,url,**kw):
        state['get']+=1
        if state['health_error']:raise httpx.ConnectError('offline')
        return httpx.Response(200,json=deepcopy(state['health']),request=httpx.Request('GET',url))
    async def post(self,url,**kw):
        state['post']+=1;body=kw['json'];role=body.get('input_type')
        contract=deepcopy(state['health']['capabilities']['local_retrieval'].get('query_cache'))
        result={'model':MODEL,'data':[{'index':i,'embedding':[float(state['post']),0.0]} for i,_ in enumerate(body['input'])],
                'local_retrieval':{'protocol':PROTOCOL,'version':VERSION,'input_type':role,
                                   'query_instruction_id':QUERY_INSTRUCTION_ID if role=='search_query' else None,
                                   'query_cache':contract if state['ack'] else None}}
        return httpx.Response(200,json=result,request=httpx.Request('POST',url))
    monkeypatch.setattr(httpx.AsyncClient,'get',get);monkeypatch.setattr(httpx.AsyncClient,'post',post)
    def adapter(url=ENDPOINT):return OpenAICompatibleEmbeddingAdapter({'model':MODEL,'base_url':url,'api_key':'','dimensions':2,'send_dimensions':False})
    return state,store,adapter


@pytest.mark.asyncio
async def test_same_query_skips_post_but_refreshes_identity_and_survives_new_adapter(monkeypatch,tmp_path):
    state,store,make=setup_transport(monkeypatch,tmp_path);adapter=make()
    request=EmbeddingRequest(texts=['概率'],model=MODEL,input_type='search_query')
    first=await adapter.embed(request)
    second=await adapter.embed(request)
    third=await make().embed(request)
    assert first.embeddings==second.embeddings==third.embeddings==[[1.0,0.0]]
    assert state['post']==1 and state['get']==3
    assert second.usage['cache_hit'] and second.usage['total_tokens']==0
    state['health']['capabilities']['local_retrieval']['query_cache']['instance_id']='b'*64
    assert (await adapter.embed(request)).embeddings==[[2.0,0.0]]
    assert state['post']==2


@pytest.mark.asyncio
async def test_cache_becomes_available_after_initial_model_preload(monkeypatch,tmp_path):
    state,store,make=setup_transport(monkeypatch,tmp_path)
    loaded=deepcopy(state['health'])
    state['health']['loaded']=False
    state['health']['dim']=None
    state['health']['capabilities']['local_retrieval']['query_cache']=None
    adapter=make()
    request=EmbeddingRequest(texts=['概率'],model=MODEL,input_type='search_query')
    assert (await adapter.embed(request)).embeddings==[[1.0,0.0]]
    assert not store.path.exists()
    state['health']=loaded
    assert (await adapter.embed(request)).embeddings==[[2.0,0.0]]
    hit=await adapter.embed(request)
    assert hit.embeddings==[[2.0,0.0]] and hit.usage['cache_hit']
    assert state['post']==2 and state['get']==3


@pytest.mark.asyncio
async def test_documents_remote_multi_input_and_missing_ack_do_not_use_query_cache(monkeypatch,tmp_path):
    state,store,make=setup_transport(monkeypatch,tmp_path)
    for role,url,texts in [('search_document',ENDPOINT,['概率']),('search_query','https://remote.example/v1/embeddings',['概率']),
                           ('search_query',ENDPOINT,['概率','概率'])]:
        adapter=make(url)
        for _ in range(2):await adapter.embed(EmbeddingRequest(texts=texts,model=MODEL,input_type=role))
    assert state['post']==6 and not store.path.exists()
    state['ack']=False;adapter=make()
    for _ in range(2):await adapter.embed(EmbeddingRequest(texts=['概率'],model=MODEL,input_type='search_query'))
    assert state['post']==8 and not store.path.exists()


@pytest.mark.asyncio
async def test_health_failure_never_reuses_cached_vector_and_later_recovers(monkeypatch,tmp_path):
    state,store,make=setup_transport(monkeypatch,tmp_path);adapter=make()
    request=EmbeddingRequest(texts=['概率'],model=MODEL,input_type='search_query')
    await adapter.embed(request)
    state['health_error']=True
    assert (await adapter.embed(request)).embeddings==[[2.0,0.0]]
    state['health_error']=False
    assert (await adapter.embed(request)).embeddings==[[1.0,0.0]]
    assert state['post']==2 and state['get']==3


@pytest.mark.asyncio
async def test_cache_path_is_resolved_in_current_scope_each_time(monkeypatch,tmp_path):
    state,_,make=setup_transport(monkeypatch,tmp_path);adapter=make()
    stores=[cache.QueryVectorCache(tmp_path/'alice.sqlite3'),cache.QueryVectorCache(tmp_path/'bob.sqlite3')]
    active=[0]
    monkeypatch.setattr(cache,'current_cache',lambda:stores[active[0]])
    req=EmbeddingRequest(texts=['概率'],model=MODEL,input_type='search_query')
    assert (await adapter.embed(req)).embeddings==[[1.0,0.0]]
    active[0]=1
    assert (await adapter.embed(req)).embeddings==[[2.0,0.0]]
    active[0]=0
    assert (await adapter.embed(req)).embeddings==[[1.0,0.0]]
