"""Round 67 P0.2: Streaming Spoiler Gate, Zero-Race DONE Push & Multimodal Problem/Scratchpad Routing."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice.experiments import update_experiment_config
from deeptutor.services.practice.grading import GradeResult
from deeptutor.services.practice.tutor_guard import (
    StreamingSpoilerGate,
    classify_multimodal_turn_mode,
    solve_reference_solution,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.skill.service import SkillService


def test_streaming_spoiler_gate_blocks_split_chunk_spoilers_with_zero_flash() -> None:
    """Q3: Even 2-char token chunks splitting `最终答案是` / `\\boxed{-1/6}` never leak onto the wire."""
    raw = (
        "我们先观察 $x \\to 0$ 时分子分母均趋于 $0$，可以考虑把 $\\sin x$ 作三阶泰勒展开。你会写出 $\\sin x$ 的前三项吗？\n\n"
        "如果直接算到底，可得最终答案是 $\\boxed{-1/6}$。"
    )
    gate = StreamingSpoilerGate(
        user_prompt="计算极限 $\\lim_{x \\to 0} \\frac{\\sin x - x}{x^3}$",
        language="zh",
        hold_chars=48,
    )
    emitted_parts: list[str] = []
    for i in range(0, len(raw), 2):
        chunk = raw[i : i + 2]
        emitted_parts.append(gate.feed(chunk, expected_answer="-1/6"))
    emitted_parts.append(gate.flush(expected_answer="-1/6"))

    live_wire = "".join(emitted_parts)
    assert gate.tripped is True
    assert "泰勒展开" in live_wire
    assert "最终答案" not in live_wire
    assert "-1/6" not in live_wire
    assert "\\boxed" not in live_wire
    assert gate.full_text == raw
    assert gate.trip_offset == len(live_wire)


def test_streaming_spoiler_gate_flushes_compliant_response_completely() -> None:
    compliant = "这道定积分适合使用分部积分法降次。第一步你会令 $u$ 和 $dv$ 分别等于什么？试着写出一行式子！"
    gate = StreamingSpoilerGate(user_prompt="求解 $\\int_0^1 x e^x dx$", language="zh")
    out = "".join(gate.feed(compliant[i : i + 3], expected_answer="1") for i in range(0, len(compliant), 3))
    out += gate.flush(expected_answer="1")
    assert gate.tripped is False
    assert out == compliant


def test_streaming_spoiler_gate_does_not_regrade_the_same_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    reply = "".join(f"第{step}行先写关系式 x + {step} = {step + 2}，再比较式子。\n" for step in range(1, 21))
    grade = Mock(return_value=GradeResult(False, "exact"))
    monkeypatch.setattr("deeptutor.services.practice.tutor_guard.grade_deterministic", grade)
    gate = StreamingSpoilerGate(language="zh")
    out = "".join(gate.feed(reply[idx : idx + 4], expected_answer="42") for idx in range(0, len(reply), 4))
    out += gate.flush(expected_answer="42")

    assert out == reply
    assert grade.call_count > 0
    assert grade.call_count == len({call.args for call in grade.call_args_list})


def test_streaming_spoiler_gate_waits_for_a_complete_equation_candidate() -> None:
    prefix = "先用另一组样本验证计算格式，再继续原题。示例中取 n = 1"
    rest = "0 比较结果，你会先展开哪一项？"
    gate = StreamingSpoilerGate()
    visible = gate.feed(prefix, expected_answer="1") + gate.feed(rest, expected_answer="1")
    visible += gate.flush(expected_answer="1")
    assert not gate.tripped
    assert visible == prefix + rest

    finished = StreamingSpoilerGate()
    finished.feed(prefix, expected_answer="1")
    finished.flush(expected_answer="1")
    assert finished.tripped


@pytest.mark.asyncio
async def test_multimodal_blank_problem_vs_scratchpad_routing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Q4: Blank problem screenshots route to Try-First + multimodal reference solver,
    while half-written student scratchpads route to ProcessBench Step-K localization."""
    assert (
        classify_multimodal_turn_mode("", has_image=True, extracted_text="")
        == "blank_problem_image"
    )
    assert (
        classify_multimodal_turn_mode("这道题怎么做？", has_image=True)
        == "blank_problem_image"
    )
    assert (
        classify_multimodal_turn_mode("帮我看看我的草稿哪一步错了", has_image=True)
        == "scratchpad_check"
    )
    assert (
        classify_multimodal_turn_mode(
            "x^2 - 5x + 6 = 0\n(x - 1)(x - 6) = 0\nx = 1, 6 对吗？",
            has_image=False,
        )
        == "scratchpad_check"
    )
    # Escape hatch always wins
    assert (
        classify_multimodal_turn_mode("直接给完整答案", has_image=True)
        == "none"
    )

    prompt_block = cle.build_pedagogy_prompt_block("zh", style="scratchpad_check")
    assert "ProcessBench" in prompt_block
    assert "k-1" in prompt_block
    assert "严禁剧透后续步骤与最终答案" in prompt_block

    mock_llm = AsyncMock(
        return_value={
            "canonical_question": "求定积分 $\\int_0^1 2x dx$",
            "final_answer": "1",
            "key_steps": ["先求 $2x$ 的原函数 $x^2$"],
            "explanation": "原函数 $x^2$ 代入上下限得 $1$。",
            "knowledge_point": "牛顿-莱布尼茨公式",
            "is_scratchpad": False,
        }
    )
    monkeypatch.setattr(cle, "_call_llm_json", mock_llm)
    img_url = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    solved = await solve_reference_solution("", language="zh", image_data_url=img_url)
    assert solved["final_answer"] == "1"
    assert mock_llm.await_args.kwargs["image_data_url"] == img_url


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario", ["plain", "interleaved_progress", "slow_reference", "reader_viewport", "direct_scratchpad"]
)
async def test_turn_executor_streams_zero_spoiler_and_attaches_turn_guard_to_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    """End-to-end TurnRuntimeManager test:
    1) Live streamed CONTENT deltas never emit leaked final answer;
    2) DONE event carries `turn_guard` immediately (0ms race);
    3) Persisted SQLite assistant message retains 100% of full text for `显示完整解`."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_r67_p02"))
    cle.set_pedagogy_mode("direct" if scenario == "direct_scratchpad" else "coach")
    update_experiment_config("exp_try_first_coach", override="treatment")

    full_reply = (
        "我们先用分部积分法，把幂函数 $x$ 选作 $u$ 以便求导降次。你能先写出 $\\int x e^x dx$ 的分部积分第一步展开式吗？\n\n"
        "顺便直接算完：代入上下限 $0$ 到 $1$，最终答案是 $1$。"
    )
    if scenario == "reader_viewport":
        full_reply = "目录里可以找到该公式所在的章节。"
        monkeypatch.setattr(
            "deeptutor.services.session.turns.executor._reading_viewport_image_attachments",
            lambda *_args: [{
                "type": "image", "url": "/api/attachments/test-page.png", "base64": "YQ==",
                "mime_type": "image/png", "id": "test-page",
            }],
        )

    ref_release = asyncio.Event()
    ref_calls = 0

    async def reference(*_args, **_kwargs):
        nonlocal ref_calls
        ref_calls += 1
        if scenario == "slow_reference" and ref_calls == 1:
            await ref_release.wait()
        return {
            "final_answer": "17" if scenario == "interleaved_progress" else "1",
            "key_steps": ["使用分部积分法"],
        }

    monkeypatch.setattr("deeptutor.services.practice.tutor_guard.solve_reference_solution", reference)

    class FakeContextBuilder:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def build(self, **_kwargs):
            return SimpleNamespace(
                conversation_history=[],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    class LeakingStreamOrchestrator:
        async def handle(self, context):
            split = full_reply.index("最终答") + len("最终答") if scenario == "interleaved_progress" else len(full_reply)
            for segment in (full_reply[:split], full_reply[split:]):
                for idx in range(0, len(segment), 4):
                    yield StreamEvent(
                        type=StreamEventType.CONTENT,
                        content=segment[idx : idx + 4],
                        metadata={"call_kind": "llm_final_response"},
                    )
                if scenario == "interleaved_progress" and segment == full_reply[:split]:
                    yield StreamEvent(type=StreamEventType.PROGRESS, content="模型正在继续输出")
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata={},
            )

    async def _noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder", FakeContextBuilder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", LeakingStreamOrchestrator
    )
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )
    monkeypatch.setattr(
        "deeptutor.services.skill.get_skill_service",
        lambda: SkillService(root=tmp_path / "skills", builtin_root=None),
    )
    monkeypatch.setattr(
        "deeptutor.services.persona.get_persona_service",
        lambda: SimpleNamespace(load_for_context=lambda _name: ""),
    )

    runtime = TurnRuntimeManager(SQLiteSessionStore(tmp_path / "stream_gate.db"))
    request_content = {
        "reader_viewport": "这个公式在哪一页？",
        "direct_scratchpad": "帮我检查我的草稿：这道题算到一半对吗？",
    }.get(scenario, r"求解定积分 $\int_0^1 x e^x dx$")
    session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": request_content,
            "session_id": None,
            "capability": "chat",
            **({"workspace_mode": "immersive_reading"} if scenario == "reader_viewport" else {}),
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "zh",
            "config": {},
        }
    )
    streamed_chunks: list[str] = []
    done_ev: dict | None = None
    async for ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        if ev["type"] == "content":
            streamed_chunks.append(ev.get("content") or "")
        elif ev["type"] == "done":
            done_ev = ev
            ref_release.set()

    live_concat = "".join(streamed_chunks)
    assert done_ev is not None
    if scenario == "reader_viewport":
        assert live_concat == full_reply
        assert "turn_guard" not in done_ev["metadata"]
        assert ref_calls == 0
        return
    if scenario == "direct_scratchpad":
        assert live_concat == full_reply
        assert done_ev["metadata"]["turn_guard"]["pedagogy_mode"] == "direct"
        return

    assert "分部积分法" in live_concat
    assert "最终答" not in live_concat
    assert ref_calls == 1

    tg = done_ev["metadata"].get("turn_guard")
    assert tg is not None
    assert tg["leaked"] is True
    assert tg["leak_fold_char_offset"] == len(live_concat)
    assert "最终答案是 $1$" in tg["full_content"]

    msgs = await runtime.store.get_messages(session["id"])
    asst_msg = [m for m in msgs if m["role"] == "assistant"][-1]
    assert "最终答案是 $1$" in asst_msg["content"]
