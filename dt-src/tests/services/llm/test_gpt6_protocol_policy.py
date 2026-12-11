from types import SimpleNamespace as N
from unittest.mock import AsyncMock

import pytest

from deeptutor.runtime.agentic import client as agentic
from deeptutor.services.llm.exceptions import LLMConfigError
from deeptutor.services.llm.openai_model_policy import (
    apply_gpt6_request_policy, gpt6_family, openai_reasoning_effort,
)
from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
from deeptutor.services.provider_registry import find_by_name

TOOLS = [{"type": "function", "function": {"name": "lookup", "description": "Read a book", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}]


def provider(model="gpt-6-astra", wire="auto", binding="openai"):
    return OpenAICompatProvider(api_key="test-key", api_base="https://api.openai.com/v1", default_model=model, spec=find_by_name(binding), provider_name=binding, wire_api=wire, configure_env=False)


@pytest.mark.parametrize("model", ["gpt-6-astra", "openai/gpt-6-astra", "gpt-6-astra-2026-09-01", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-sol", "gpt-6-luna"])
@pytest.mark.parametrize("effort", [None, "high", "max"])
def test_known_models_route_reasoning_tools_to_responses_without_circuit_fallback(model, effort):
    p = provider(model)
    p._record_responses_failure(model, effort)
    p._record_responses_failure(model, effort)
    assert p._should_use_responses_api(model, effort, TOOLS)


@pytest.mark.parametrize("model", ["gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra"])
def test_forced_chat_reports_actionable_error_before_sending(model):
    with pytest.raises(LLMConfigError, match="Responses"):
        provider(model, "chat_completions")._should_use_responses_api(model, "none", TOOLS)


@pytest.mark.parametrize("model", ["gpt-6-sol", "gpt-6-luna"])
def test_explicit_non_reasoning_chat_remains_available_where_supported(model):
    assert not provider(model, "chat_completions")._should_use_responses_api(model, "none", TOOLS)


@pytest.mark.parametrize("model,requested,actual", [("gpt-6-astra", "none", "low"), ("gpt-6.1-sol", "none", "low"), ("gpt-6.1-terra", "none", "none"), ("gpt-6-luna", "none", "none"), ("gpt-6-astra", "high", "high"), ("gpt-6-sol", "minimal", "low")])
def test_valid_reasoning_is_preserved_and_legacy_off_values_mapped(model, requested, actual):
    assert openai_reasoning_effort(model, requested) == actual
    body=provider(model)._build_responses_body([{"role":"user","content":"hello"}], TOOLS, model, 200, .5, requested, "auto")
    apply_gpt6_request_policy(body, model, responses=True)
    assert body["reasoning"]["effort"] == actual


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_actual_provider_create_uses_responses_retains_tools_and_usage(stream):
    p=provider()
    item=N(type="function_call", id="fc_test", call_id="call_test", name="lookup", arguments='{"query":"probability"}')
    completed=N(id="resp_test", status="completed", model="gpt-6-astra", output=[item], usage=N(input_tokens=10,output_tokens=8,total_tokens=18,input_tokens_details=N(cached_tokens=0),output_tokens_details=N(reasoning_tokens=3)))
    async def events():
        yield N(type="response.output_item.added",item=item)
        yield N(type="response.output_item.done",item=item)
        yield N(type="response.completed",response=completed)
    create=AsyncMock(return_value=events() if stream else completed)
    chat=AsyncMock(side_effect=AssertionError("invalid Chat Completions fallback"))
    p._client=N(responses=N(create=create),chat=N(completions=N(create=chat)))
    call=p.chat_stream if stream else p.chat
    response=await call(messages=[{"role":"user","content":"Read a book"}],tools=TOOLS,reasoning_effort="high",temperature=.4,top_p=.8,top_logprobs=2,logprobs=True,max_completion_tokens=256)
    assert response.finish_reason != "error",response.content
    assert response.tool_calls[0].name == "lookup"
    assert response.usage["total_tokens"] == 18
    body=create.call_args.kwargs
    assert body['reasoning']['effort']=='high' and body['max_output_tokens']==256
    assert body['tools'][0]['name']=='lookup'
    assert 'reasoning.encrypted_content' in body['include']
    assert not {'temperature','top_p','top_logprobs','logprobs','max_tokens','max_completion_tokens'} & body.keys()
    chat.assert_not_called()


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_responses_rejection_never_retries_incompatible_chat(stream):
    p=provider()
    class Rejection(Exception):
        status_code=400
    create=AsyncMock(side_effect=Rejection('Responses endpoint is not supported'))
    chat=AsyncMock(side_effect=AssertionError('must not send tools to Chat'))
    p._client=N(responses=N(create=create),chat=N(completions=N(create=chat)))
    result=await (p.chat_stream if stream else p.chat)(messages=[{'role':'user','content':'hello'}],tools=TOOLS,reasoning_effort='high')
    assert result.finish_reason=='error'
    assert create.call_count==1
    chat.assert_not_called()


@pytest.mark.parametrize("binding", ["openai", "custom"])
@pytest.mark.parametrize("wire", ["auto", "responses", "chat_completions"])
def test_agentic_factory_uses_same_adapter_for_gpt6(binding, wire):
    c=agentic._build_openai_client(agentic.LLMClientConfig(binding=binding, model='gpt-6-astra',api_key='test-key',base_url='https://gateway.example/v1',wire_api=wire),disable_ssl_verify=False)
    assert isinstance(c, agentic._ProviderOpenAIAdapter)


def test_non_openai_gateway_and_other_models_keep_their_protocol():
    assert not provider('openai/gpt-6-astra',binding='openrouter')._should_use_responses_api(None,'high',TOOLS)
    assert not provider('deepseek-v4-pro',binding='custom')._should_use_responses_api(None,'high',TOOLS)
    assert gpt6_family('my-gpt-6-astra') is None
    assert gpt6_family('gpt-6-astra-custom') is None
