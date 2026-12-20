from __future__ import annotations

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.core.context import TurnRuntimeContext, UnifiedContext
from deeptutor.services.llm.utils import clean_thinking_tags
from deeptutor.utils.json_parser import parse_json_response


def test_r70_q2_static_system_prefix_and_tail_pedagogy_snapshot_preserve_prompt_cache():
    """Round 70 Batch 1 (Q2 + U1.3):
    When per-turn dynamic pedagogy (`turn_pedagogy_snapshot`) changes across turns in a study
    session, the leading `system` prompt and all prior historical messages MUST remain 100%
    byte-identical for provider Prefix Prompt Cache reuse, while new pedagogy guidance appends
    at the tail for this turn only."""
    pipeline = AgenticChatPipeline(language="zh")
    # Both turns are in an existing chat. The one-time setup offer is a
    # different capability and intentionally changes the system prompt.
    past_chat = [
        {"role": "user", "content": "我们学高等数学。"},
        {"role": "assistant", "content": "我们先复习积分。"},
    ]

    ctx_turn_1 = UnifiedContext(
        session_id="sess_r70_cache",
        user_message="第1题：求定积分 \\int_0^1 2x dx",
        language="zh",
        conversation_history=past_chat,
        metadata={
            "learner_profile_prompt": "学习者画像：大二理工科，备考高等数学。",
            "turn_pedagogy_snapshot": "【先想后讲护栏】第1题首次提问，先给切入点并暂留最后一步计算。",
        },
    )
    msgs_1 = pipeline._build_loop_messages(
        context=ctx_turn_1,
        enabled_tools=[],
        kb_seed="",
        include_tool_manifest=False,
    )
    assert msgs_1[0]["role"] == "system"
    # Per-learner content must not fragment the shared system prefix.
    assert "学习者画像：大二理工科" not in msgs_1[0]["content"]
    profile = [m for m in msgs_1 if m.get("_context_snapshot") == "learner_profile"]
    assert len(profile) == 1
    assert "学习者画像：大二理工科" in profile[0]["content"]
    assert "【先想后讲护栏】" not in msgs_1[0]["content"]

    ped_snaps_1 = [m for m in msgs_1 if m.get("_ephemeral_turn")]
    assert len(ped_snaps_1) == 1
    assert "【先想后讲护栏】" in ped_snaps_1[0]["content"]
    # Dynamic pedagogy snapshot sits right before the current user message
    assert msgs_1[-2] == ped_snaps_1[0]
    assert "第1题" in msgs_1[-1]["content"]

    # Simulate Turn 2 where pedagogy pivots to cross-session concept re-ask guidance:
    # `model_history` carries the exact frozen Turn-1 exchange.
    frozen_history = [
        *(m for m in msgs_1[1:] if not m.get("_ephemeral_turn")),
        {"role": "assistant", "content": "提示：2x 的原函数是什么？试着代上下限算一下。"},
    ]
    ctx_turn_2 = UnifiedContext(
        session_id="sess_r70_cache",
        user_message="顺便问下，什么是条件概率？",
        language="zh",
        conversation_history=past_chat,
        runtime=TurnRuntimeContext(model_history=frozen_history),
        metadata={
            "learner_profile_prompt": "学习者画像：大二理工科，备考高等数学。",
            "turn_pedagogy_snapshot": "【跨会话概念重问变轨提示】禁止复读定义，改用生活玩具算例+易混对比。",
        },
    )
    msgs_2 = pipeline._build_loop_messages(
        context=ctx_turn_2,
        enabled_tools=[],
        kb_seed="",
        include_tool_manifest=False,
    )

    # 100% byte-identical system prompt AND frozen historical prefix!
    assert msgs_2[0] == msgs_1[0]
    assert msgs_2[1 : 1 + len(frozen_history)] == frozen_history
    assert msgs_2[-2]["_ephemeral_turn"] is True
    assert all("【先想后讲护栏】" not in str(m["content"]) for m in msgs_2)
    assert "【跨会话概念重问变轨提示】" in msgs_2[-2]["content"]
    assert "什么是条件概率" in msgs_2[-1]["content"]


def test_r70_u11_and_u12_think_tag_safety_and_json_fence_after_code_block():
    """Verify U1.1 (<think> prose kept intact) and U1.2 (JSON fence picked after Python fence)."""
    reply = "<think>先推导一步</think>在解析模型输出时，`<think>` 标签用于包裹内部推理过程，最终答案为 42。"
    cleaned = clean_thinking_tags(reply)
    assert "`<think>` 标签用于包裹内部推理过程" in cleaned
    assert "最终答案为 42" in cleaned
    assert "先推导一步" not in cleaned

    mixed_code_and_json = (
        "参考实现如下：\n"
        "```python\n"
        "def solve(x):\n"
        "    return {'not': 'json'}\n"
        "```\n\n"
        "结构化判分结果：\n"
        "```json\n"
        '{"passed": true, "score": 100}\n'
        "```"
    )
    parsed = parse_json_response(mixed_code_and_json)
    assert parsed == {"passed": True, "score": 100}
