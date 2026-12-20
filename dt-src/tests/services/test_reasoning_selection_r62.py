from pydantic import ValidationError
import pytest

from deeptutor.core.turn_request import LLMSelection as RequestSelection
from deeptutor.services.llm.reasoning_params import build_openai_compatible_reasoning_kwargs
from deeptutor.services.model_selection.llm import LLMSelection
from deeptutor.services.provider_registry import find_by_name


@pytest.mark.parametrize(
    "effort", ["none", "minimal", "low", "medium", "high", "xhigh", "max", "adaptive"]
)
def test_request_and_runtime_keep_conversation_reasoning(effort):
    request = RequestSelection(profile_id="p", model_id="m", reasoning_effort=effort)
    restored = LLMSelection.from_payload(request.model_dump(exclude_none=True))
    assert restored.reasoning_effort == effort
    assert restored.to_dict()["reasoning_effort"] == effort


def test_unsupported_request_value_rejected():
    with pytest.raises(ValidationError):
        RequestSelection(profile_id="p", model_id="m", reasoning_effort="fastest")


@pytest.mark.parametrize("effort", ["high", "max"])
def test_siliconflow_effort_reaches_wire(effort):
    kwargs = build_openai_compatible_reasoning_kwargs(
        binding="siliconflow",
        spec=find_by_name("siliconflow"),
        model="deepseek-ai/DeepSeek-V4.1-Flash",
        reasoning_effort=effort,
    )
    assert kwargs["reasoning_effort"] == effort


@pytest.mark.parametrize(
    "model",
    ["deepseek-ai/DeepSeek-V4.1-Flash", "Pro/deepseek-ai/DeepSeek-V4", "Pro/zai-org/GLM-5.2"],
)
def test_siliconflow_effort_menu_and_transport_agree(model):
    from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

    assert supported_reasoning_efforts("siliconflow", model) == ["high", "max"]
    assert supported_reasoning_efforts(
        "siliconflow", model, metadata={"codex_supported_reasoning_levels": ["high"]}
    ) == ["high"]
    for effort, expected in (
        ("medium", "high"),
        ("high", "high"),
        ("xhigh", "max"),
        ("max", "max"),
    ):
        assert build_openai_compatible_reasoning_kwargs(
            spec=find_by_name("siliconflow"),
            binding="siliconflow",
            model=model,
            reasoning_effort=effort,
        ) == {"extra_body": {"enable_thinking": True}, "reasoning_effort": expected}
    for effort in ("none", "minimal"):
        assert build_openai_compatible_reasoning_kwargs(
            spec=find_by_name("siliconflow"),
            binding="siliconflow",
            model=model,
            reasoning_effort=effort,
        ) == {"extra_body": {"enable_thinking": False}}


def test_siliconflow_qwen_stays_binary():
    assert build_openai_compatible_reasoning_kwargs(
        binding="siliconflow",
        spec=find_by_name("siliconflow"),
        model="Qwen/Qwen3-32B",
        reasoning_effort="high",
    ) == {"extra_body": {"enable_thinking": True}}
