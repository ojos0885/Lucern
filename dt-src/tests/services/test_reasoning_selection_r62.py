import pytest
from pydantic import ValidationError
from deeptutor.core.turn_request import LLMSelection as RequestSelection
from deeptutor.services.model_selection.llm import LLMSelection
from deeptutor.services.llm.reasoning_params import build_openai_compatible_reasoning_kwargs
from deeptutor.services.provider_registry import find_by_name

@pytest.mark.parametrize('effort',['none','minimal','low','medium','high','xhigh','max','adaptive'])
def test_request_and_runtime_keep_conversation_reasoning(effort):
    request=RequestSelection(profile_id='p',model_id='m',reasoning_effort=effort)
    restored=LLMSelection.from_payload(request.model_dump(exclude_none=True))
    assert restored.reasoning_effort==effort
    assert restored.to_dict()['reasoning_effort']==effort

def test_unsupported_request_value_rejected():
    with pytest.raises(ValidationError): RequestSelection(profile_id='p',model_id='m',reasoning_effort='fastest')

@pytest.mark.parametrize('effort',['high','max'])
def test_siliconflow_effort_reaches_wire(effort):
    kwargs=build_openai_compatible_reasoning_kwargs(binding='siliconflow',spec=find_by_name('siliconflow'),model='deepseek-ai/DeepSeek-V4.1-Flash',reasoning_effort=effort)
    assert kwargs['reasoning_effort']==effort
