"""Round 69 P0.2 (Q1 + Q2): Per-Problem Episode Boundaries in Multi-Turn Sessions,
100% Default Try-First Activation, Cross-Session Concept Re-Ask Pivot, and Pre-Staged Micro-Check Reuse."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice.experiments import update_experiment_config
from deeptutor.services.practice.tutor_guard import detect_problem_episode_state
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.skill.service import SkillService


def test_r69_p02_default_auto_mode_activates_try_first_100_percent_without_coin_flip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q1: Out-of-the-box `auto` mode activates `try_first` on 100% of problem-solving prompts
    instead of randomly dropping 50% into `direct`."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "ab_default"))
    cle.set_pedagogy_mode("auto")

    prompts = [f"求解定积分 $\\int_0^{k} {k}x^{{2}} dx$ 的值" for k in range(1, 31)]
    modes = [
        cle.resolve_effective_pedagogy_mode(None, user_text=p, has_prior_user_attempt=False)
        for p in prompts
    ]
    assert modes == ["try_first"] * 30

    # Explicit developer override to control still works cleanly
    update_experiment_config("exp_try_first_coach", override="control")
    assert (
        cle.resolve_effective_pedagogy_mode(
            None, user_text=prompts[0], has_prior_user_attempt=False
        )
        == "direct"
    )


def test_r69_p02_multi_turn_problem_episode_state_machine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q1: Switching from concept -> Problem 1 -> student attempt -> Problem 2 -> stuck -> new image
    inside ONE study session resets Try-First & Spoiler-Gate on every new problem episode."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "ep_state"))
    cle.set_pedagogy_mode("auto")

    # Turn 1: Fresh session concept query
    history: list[dict[str, str]] = []
    t1_q = "什么是拉格朗日中值定理？"
    assert cle.classify_learning_intent(t1_q) == "concept_explain"
    history.append({"role": "user", "content": t1_q})
    history.append({"role": "assistant", "content": "拉格朗日中值定理指出闭区间连续开区间可导时存在中值点 [p.128]。"})

    # Turn 2: First problem in session AFTER a concept turn -> MUST be a brand-new problem episode!
    t2_q = "证明：当 x > 0 时，\\ln(1+x) > \\frac{x}{1+x}"
    ep2 = detect_problem_episode_state(t2_q, history)
    assert ep2 == {"is_new_problem_episode": True, "has_prior_problem_attempt": False}
    assert (
        cle.resolve_effective_pedagogy_mode(
            None, user_text=t2_q, has_prior_user_attempt=ep2["has_prior_problem_attempt"]
        )
        == "try_first"
    )
    history.append({"role": "user", "content": t2_q})
    history.append({"role": "assistant", "content": "构造辅助函数 $f(t)=\\ln(1+t)$，第一步你会选哪个闭区间套用中值定理？"})

    # Turn 3: Student replies with their Step-1 attempt -> continues episode in `coach` mode!
    t3_q = "我先令区间为 [0, x]，得到 f(x)-f(0) = f'(c) x"
    ep3 = detect_problem_episode_state(t3_q, history)
    assert ep3 == {"is_new_problem_episode": False, "has_prior_problem_attempt": True}
    assert (
        cle.resolve_effective_pedagogy_mode(
            None, user_text=t3_q, has_prior_user_attempt=ep3["has_prior_problem_attempt"]
        )
        == "coach"
    )
    history.append({"role": "user", "content": t3_q})
    history.append({"role": "assistant", "content": "✅ 第一步完全正确！接下来由 $0 < c < x$ 比较 $1/(1+c)$ 与 $1/(1+x)$ 的大小？"})

    # Turn 4: Student moves on to a completely new problem in the SAME session -> resets to new episode!
    t4_q = "设三阶实对称矩阵 A 的特征值为 1, 2, 3，求行列式 \\det(2A) 的值"
    ep4 = detect_problem_episode_state(t4_q, history)
    assert ep4 == {"is_new_problem_episode": True, "has_prior_problem_attempt": False}
    assert (
        cle.resolve_effective_pedagogy_mode(
            None, user_text=t4_q, has_prior_user_attempt=ep4["has_prior_problem_attempt"]
        )
        == "try_first"
    )
    history.append({"role": "user", "content": t4_q})
    history.append({"role": "assistant", "content": "利用数乘行列式性质，第一步 $2A$ 的三个特征值分别是多少？"})

    # Turn 5: Student asks for a hint -> `stuck_hint` continues episode in `coach` mode
    t5_q = "我没思路，给一步提示吧"
    ep5 = detect_problem_episode_state(t5_q, history)
    assert ep5 == {"is_new_problem_episode": False, "has_prior_problem_attempt": True}

    # Turn 6: Student uploads a new problem photo -> resets to new episode!
    ep6 = detect_problem_episode_state("这道题怎么做？", history, mm_mode="blank_problem_image")
    assert ep6 == {"is_new_problem_episode": True, "has_prior_problem_attempt": False}


def test_new_exercise_with_same_topic_keeps_first_turn_guard():
    prior = [
        {"role": "user", "content": "求解方程 $2x + 7 = 11$"},
        {"role": "assistant", "content": "第一步可以先把常数移到等号右侧。"},
    ]
    assert detect_problem_episode_state("求解方程 $2x - 7 = 11$", prior) == {
        "is_new_problem_episode": True,
        "has_prior_problem_attempt": False,
    }
    assert detect_problem_episode_state("我先化简得到 $2x = 4$，对吗？", prior)["has_prior_problem_attempt"]


@pytest.mark.asyncio
async def test_r69_p02_turn_executor_activates_spoiler_gate_on_turn2_after_concept_turn1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end TurnRuntimeManager verification: Turn 1 is a concept reply; Turn 2 in the SAME
    session is a new math problem whose leaked final answer MUST still be gated on the live stream!"""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "exec_t2"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "exec_t2_home"))
    cle.set_pedagogy_mode("coach")

    store = SQLiteSessionStore(tmp_path / "exec_t2.db")
    session = await store.create_session("chat", "第三章连续学习会话")
    sid = session["id"]
    # Seed Turn 1 (concept Q&A) in the same session!
    u1 = await store.add_message(sid, "user", "什么是定积分的换元法？")
    await store.add_message(
        sid,
        "assistant",
        "定积分换元法要求换元函数单调可导并同步变换上下限 [p.88]。",
        parent_message_id=int(u1["id"]) if isinstance(u1, dict) else int(u1),
    )

    monkeypatch.setattr(
        "deeptutor.services.practice.tutor_guard.solve_reference_solution",
        AsyncMock(
            return_value={
                "canonical_question": "求解定积分 $\\int_0^1 x e^x dx$",
                "final_answer": "1",
                "key_steps": ["令 $u=x, dv=e^x dx$"],
                "explanation": "分部积分得 1",
                "knowledge_point": "定积分与换元积分",
            }
        ),
    )
    monkeypatch.setattr(cle, "_call_llm_json", AsyncMock(return_value=None))
    radar = Mock(return_value="测试错因画像：分部积分边界")
    monkeypatch.setattr("deeptutor.services.cognition.memory_prompt.dynamic_cognition", radar)

    full_reply = (
        "这道题适合分部积分法降次。第一步你会令 $u$ 和 $dv$ 分别等于什么？\n\n"
        "如果算到底，最终答案是 $1$。"
    )

    class HistoryWithTurn1Builder:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def build(self, **_kwargs):
            return SimpleNamespace(
                conversation_history=[
                    {"role": "user", "content": "什么是定积分的换元法？"},
                    {"role": "assistant", "content": "定积分换元法要求换元函数单调可导并同步变换上下限 [p.88]。"},
                ],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    prompt_profiles = []
    pedagogy_snapshots = []

    class LeakingTurn2Orchestrator:
        async def handle(self, context):
            prompt_profiles.append(context.metadata.get("learner_profile_prompt", ""))
            pedagogy_snapshots.append(context.metadata.get("turn_pedagogy_snapshot", ""))
            for idx in range(0, len(full_reply), 4):
                yield StreamEvent(
                    type=StreamEventType.CONTENT,
                    content=full_reply[idx : idx + 4],
                    metadata={"call_kind": "llm_final_response"},
                )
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
        "deeptutor.services.session.context_builder.ContextBuilder", HistoryWithTurn1Builder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", LeakingTurn2Orchestrator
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

    runtime = TurnRuntimeManager(store)
    _, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": r"求解定积分 $\int_0^1 x e^x dx$",
            "session_id": sid,
            "capability": "chat",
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

    streamed_text = "".join(streamed_chunks)
    assert done_ev is not None
    assert "分部积分法" in streamed_text
    assert "最终答案" not in streamed_text
    assert done_ev["metadata"]["turn_guard"]["leaked"] is True
    radar.assert_called_once()
    assert radar.call_args.kwargs["query"] == r"求解定积分 $\int_0^1 x e^x dx$"
    assert radar.call_args.kwargs["language"] == "zh"
    assert prompt_profiles[0] == ""
    assert "测试错因画像：分部积分边界" in pedagogy_snapshots[0]


@pytest.mark.asyncio
async def test_r69_p02_concept_intent_reask_pivot_and_fast_staged_microcheck(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q2:
    1. '什么是...' / '何为...' / 'What is ...' route to `concept_explain` -> `concept_probe`,
       while 'What page...' stays `factual_lookup`.
    2. Cross-session repeated concept queries inject the strategy-pivot prompt block.
    3. `generate_turn_micro_check` reuses an existing audited `practice_staged_cards` row in < 2ms
       with ZERO LLM calls!"""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "q2_data"))
    cle.set_pedagogy_mode("auto")

    for q in ("什么是特征值？", "何为条件概率？", "企业增值税的定义是什么？", "What is conditional probability?"):
        assert cle.classify_learning_intent(q) == "concept_explain", q
        assert cle.resolve_effective_pedagogy_mode(None, user_text=q) == "concept_probe", q
    assert cle.classify_learning_intent("What page is Bayes theorem defined on?") == "factual_lookup"

    store = SQLiteSessionStore(tmp_path / "reask.db")
    s1 = await store.create_session("chat", "昨日概率会话")
    await store.add_message(s1["id"], "user", "什么是条件概率？")
    await store.add_message(s1["id"], "assistant", "教材定义：设 A, B 是两个事件...")

    s2 = await store.create_session("chat", "今日概率重问")
    m_cur = await store.add_message(s2["id"], "user", "怎么理解条件概率？")

    radar = cle.build_learner_blindspot_radar(
        store.db_path,
        user_text="怎么理解条件概率？",
        language="zh",
        session_id=s2["id"],
        exclude_message_id=int(m_cur["id"]) if isinstance(m_cur, dict) else int(m_cur),
    )
    assert "跨会话概念重问变轨提示" in radar
    assert "第 2 次询问「条件概率」" in radar
    assert "直觉破冰" in radar
    assert "易混边界对照" in radar

    # Seed pre-staged card for `turn_fast_99` and verify zero-LLM instant reuse!
    assistant_id = await store.add_message(s2["id"], "assistant", "条件概率的样本空间是条件事件。")
    with sqlite3.connect(store.db_path) as conn:
        cle.ensure_closed_loop_tables(conn)
        conn.execute(
            """INSERT INTO turns(id, session_id, status, created_at, updated_at, assistant_message_id)
               VALUES (?, ?, 'completed', ?, ?, ?)""",
            ("turn_fast_99", s2["id"], time.time(), time.time(), assistant_id),
        )
        conn.execute(
            """
            INSERT INTO practice_staged_cards(
                draft_id, session_id, turn_id, question, question_type,
                correct_answer, explanation, knowledge_point_id, material_id, material_title,
                locator, status, created_at
            ) VALUES (?, ?, ?, ?, 'fill_in_blank', ?, ?, ?, 'mat_prob', '概率论浙大版', 25, 'auto_enqueued', ?)
            """,
            (
                "draft_fast_99",
                s2["id"],
                "turn_fast_99",
                "当 $P(A) > 0$ 时，条件概率定义为 $P(B|A) = $ ____",
                "P(AB)/P(A)",
                "条件概率等于积事件概率除以缩减样本空间概率 [p.25]",
                "条件概率与贝叶斯推断",
                time.time(),
            ),
        )
        conn.commit()

    llm_spy = AsyncMock(side_effect=AssertionError("LLM must NOT be called on fast staged-card reuse!"))
    monkeypatch.setattr(cle, "_call_llm_json", llm_spy)

    mc = await cle.generate_turn_micro_check(
        store.db_path,
        user_prompt="怎么理解条件概率？",
        assistant_answer="条件概率本质是样本空间缩减到事件 A 内部后的相对占比。",
        session_id=s2["id"],
        turn_id=str(assistant_id),
        mode="generative",
        language="zh",
    )
    assert mc["question_mode"] == "generative"
    assert mc["question"] == "当 $P(A) > 0$ 时，条件概率定义为 $P(B|A) = $ ____"
    assert mc["solver_verified"] is True
    assert mc["locator"] == 25
    assert llm_spy.await_count == 0

    async def from_turn(session_id=s2["id"], material_id="mat_prob", locator=25):
        return await cle.generate_turn_micro_check(
            store.db_path,
            assistant_answer="另一次讲解中只讨论相对频数。",
            session_id=session_id,
            turn_id="turn_fast_99",
            material_id=material_id,
            locator=locator,
            mode="generative",
        )

    fallback = AsyncMock(return_value={"question": "如何定义相对频数？", "expected_answer": "频数除以总次数"})
    monkeypatch.setattr(cle, "_call_llm_json", fallback)
    for args in ({"session_id": s1["id"]}, {"locator": 30}, {"material_id": "mat_other"}):
        mismatched = await from_turn(**args)
        assert mismatched["question"] != mc["question"]
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE practice_staged_cards SET status='pending' WHERE draft_id='draft_fast_99'")
    unverified = await from_turn()
    assert unverified["question"] != mc["question"]
    assert unverified["solver_verified"] is False
    assert cle.detect_repeated_concept_queries(store.db_path, user_text="什么是条件概率密度？") is None
