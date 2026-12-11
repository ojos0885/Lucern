"""Tests for M1: Semantic-Wave 5-Move Explanation Router & Grounded Answer Review Exemption."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from pydantic import ValidationError
import pytest
import yaml

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.agent_loop import AgentLoop
from deeptutor.api.contracts.turn_protocol import (
    ExplanationMove as ProtocolExplanationMove,
)
from deeptutor.api.contracts.turn_protocol import (
    PedagogyTurnClientConfig as ProtocolPedagogyTurnClientConfig,
)
from deeptutor.api.contracts.turn_protocol import (
    StartTurnCommand,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.turn_request import (
    ExplanationMove,
    PedagogyTurnClientConfig,
    TurnRequest,
)
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.cognition.explanation_router import (
    MAX_EXPLANATION_SNAPSHOT_CHARS,
    route_explanation_move,
)
from deeptutor.services.cognition.pedagogy_policy import (
    ContextOverrideSignal,
    compile_interaction_policy,
)
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager

DEEPTUTOR_ROOT = Path(__file__).resolve().parents[2] / "deeptutor"


# ---------------------------------------------------------------------------
# 1. Deterministic 5-Move zh/en classification & 4 explicit overrides
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "language", "expected_move"),
    [
        ("请通俗解释一下什么是拉格朗日中值定理？", "zh", "explain"),
        ("Explain what entropy means in information theory.", "en", "explain"),
        ("为什么要引入特征值和特征向量？它的动机是什么？", "zh", "why_invent"),
        ("Why did mathematicians invent Lebesgue integration?", "en", "why_invent"),
        ("极大似然估计和最大后验估计的区别是什么？", "zh", "distinguish"),
        ("Compare and contrast convergence in probability vs almost sure convergence.", "en", "distinguish"),
        ("为什么不能直接把极限 $\\lim(f(x)g(x))$ 拆开再套用这个误区？错在哪里？", "zh", "misconception"),
        ("I always get confused about covariance zero vs independence — why is that wrong?", "en", "misconception"),
        ("拉格朗日中值定理在这本书的第几页？", "zh", "lookup"),
        ("What page is Bayes theorem defined on?", "en", "lookup"),
    ],
)
def test_5_move_deterministic_zh_en_classification(
    query: str, language: str, expected_move: str
) -> None:
    decision = route_explanation_move(user_text=query, language=language)
    assert decision.move == expected_move
    assert decision.source == "heuristic"
    assert decision.explicit_move is None
    assert decision.preserve_scaffolds_in_grounded_review is (expected_move != "lookup")
    assert 0 < len(decision.prompt_block) <= MAX_EXPLANATION_SNAPSHOT_CHARS


def test_page_lookup_flag_and_deep_explain_override() -> None:
    d_page = route_explanation_move(
        user_text="为什么这页要这样定义？",
        language="zh",
        is_page_lookup=True,
    )
    assert d_page.move == "lookup"
    assert d_page.preserve_scaffolds_in_grounded_review is False

    # Question mentioning a page number but asking for intuition stays explain (not lookup)
    d_deep = route_explanation_move(
        user_text="第5页的梯度定义怎么直观理解？",
        language="zh",
        is_page_lookup=False,
    )
    assert d_deep.move == "explain"
    assert d_deep.preserve_scaffolds_in_grounded_review is True


@pytest.mark.parametrize(
    ("explicit_move", "expected_move", "expected_preserve"),
    [
        ("plain_analogy", "explain", True),
        ("counterexample", "distinguish", True),
        ("why_invent", "why_invent", True),
        ("strict_textbook", "lookup", False),
    ],
)
@pytest.mark.parametrize("language", ["zh", "en"])
def test_explicit_explanation_move_overrides_heuristics_and_lookup(
    explicit_move: ExplanationMove,
    expected_move: str,
    expected_preserve: bool,
    language: str,
) -> None:
    # Conflicting text ("What page is it on?") + is_page_lookup=True must still honor explicit chip
    decision = route_explanation_move(
        user_text="What page is this definition on? 第几页？",
        explicit_move=explicit_move,
        language=language,
        is_page_lookup=True,
    )
    assert decision.source == "explicit"
    assert decision.explicit_move == explicit_move
    assert decision.move == expected_move
    assert decision.preserve_scaffolds_in_grounded_review is expected_preserve
    assert 0 < len(decision.prompt_block) <= MAX_EXPLANATION_SNAPSHOT_CHARS


# ---------------------------------------------------------------------------
# 2. Contract validation & re-exports
# ---------------------------------------------------------------------------


def test_pedagogy_turn_client_config_explanation_move_and_extra_forbid() -> None:
    assert ProtocolPedagogyTurnClientConfig is PedagogyTurnClientConfig
    assert ProtocolExplanationMove is ExplanationMove

    default_cfg = PedagogyTurnClientConfig()
    assert default_cfg.explanation_move is None
    default_cmd = StartTurnCommand(
        protocol_version="2.0",
        content="Explain Bayes rule",
        pedagogy_turn=default_cfg,
    )
    assert "explanation_move" not in default_cmd.to_payload()["pedagogy_turn"]

    for move in ("plain_analogy", "counterexample", "why_invent", "strict_textbook", None):
        cfg = PedagogyTurnClientConfig(explanation_move=move)  # type: ignore[arg-type]
        assert cfg.explanation_move == move
        cmd = StartTurnCommand(
            protocol_version="2.0",
            content="Explain Bayes rule",
            pedagogy_turn=cfg,
        )
        payload = cmd.to_payload()
        assert payload["pedagogy_turn"]["explanation_move"] == move

    with pytest.raises(ValidationError):
        PedagogyTurnClientConfig(explanation_move="invalid_move")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        PedagogyTurnClientConfig(explanation_move="plain_analogy", unknown_extra="nope")  # type: ignore[call-arg]

    req = TurnRequest(
        content="Explain eigenvalue",
        pedagogy_turn=PedagogyTurnClientConfig(explanation_move="why_invent"),
    )
    assert req.to_payload()["pedagogy_turn"]["explanation_move"] == "why_invent"


# ---------------------------------------------------------------------------
# 3. Compact <=280 char snapshot budget, <1ms latency, 0 LLM calls
# ---------------------------------------------------------------------------


def test_explanation_router_latency_budget_and_zero_llm_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_llm(**_kwargs):
        raise AssertionError("explanation_router must never invoke an LLM")

    monkeypatch.setattr("deeptutor.services.llm.complete", fail_llm)

    # Check all explicit & heuristic blocks strictly <= 280 chars
    samples = [
        ("什么是熵？", None),
        ("为什么要发明矩阵的秩？", None),
        ("正定和半正定怎么区分？", None),
        ("为什么这个推导错了？", None),
        ("拉格朗日定理在第几页？", None),
        ("解释定理", "plain_analogy"),
        ("解释定理", "counterexample"),
        ("解释定理", "why_invent"),
        ("解释定理", "strict_textbook"),
    ]
    for lang in ("zh", "en"):
        for text, explicit in samples:
            d = route_explanation_move(
                user_text=text, explicit_move=explicit, language=lang  # type: ignore[arg-type]
            )
            assert 0 < len(d.prompt_block) <= 280

    # Benchmark 200 calls -> average & p95 < 1.0ms
    t0 = time.perf_counter()
    durations: list[float] = []
    for _ in range(200):
        d = route_explanation_move(
            user_text="Why did we invent eigenvectors and how do they differ from singular vectors?",
            language="en",
        )
        durations.append(d.elapsed_ms)
    total_ms = (time.perf_counter() - t0) * 1000.0
    durations.sort()
    assert total_ms / 200.0 < 1.0
    assert durations[int(0.95 * len(durations))] < 1.0


# ---------------------------------------------------------------------------
# 4. preserve_scaffolds_in_grounded_review across policy, loop & executor
# ---------------------------------------------------------------------------


def test_pedagogy_policy_preserve_scaffolds_defaults_and_exclusions() -> None:
    for move in (None, "explain", "why_invent", "distinguish", "misconception", "plain_analogy", "counterexample"):
        pol = compile_interaction_policy(
            context=ContextOverrideSignal(explanation_move=move),
            language="zh",
        )
        assert pol.preserve_scaffolds_in_grounded_review is True, f"Expected True for {move}"

    for move in ("lookup", "strict_textbook"):
        pol = compile_interaction_policy(
            context=ContextOverrideSignal(explanation_move=move),
            language="zh",
        )
        assert pol.preserve_scaffolds_in_grounded_review is False, f"Expected False for {move}"

    assert (
        compile_interaction_policy(
            context=ContextOverrideSignal(is_page_lookup=True, explanation_move="explain"),
            language="en",
        ).preserve_scaffolds_in_grounded_review
        is False
    )
    assert (
        compile_interaction_policy(
            context=ContextOverrideSignal(material_kind="paper", explanation_move="explain"),
            language="en",
        ).preserve_scaffolds_in_grounded_review
        is False
    )
    assert (
        compile_interaction_policy(
            context=ContextOverrideSignal(video_study_task="points", explanation_move="explain"),
            language="en",
        ).preserve_scaffolds_in_grounded_review
        is False
    )


@pytest.mark.asyncio
async def test_agent_loop_review_preserve_scaffolds_and_legacy_parity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reviewed_instructions: list[str] = []

    async def fake_call_llm(self_loop, *, messages, **_kwargs):
        reviewed_instructions.append(messages[-1]["content"])
        return SimpleNamespace(
            text="Reviewed output.",
            visible_text="Reviewed output.",
            tool_calls=[],
            finish_reason="stop",
            reasoning_content="",
            thinking_blocks=[],
            response_output_items=[],
            completion_metadata={},
            deferred_completion_metadata=None,
            deferred_chunk_metadata=None,
        )

    monkeypatch.setattr(AgentLoop, "_call_llm", fake_call_llm)
    draft = SimpleNamespace(
        text="Draft answer.",
        deferred_completion_metadata=None,
        deferred_chunk_metadata=None,
    )

    for lang in ("zh", "en"):
        pipeline = AgenticChatPipeline(language=lang)

        # 1. Explicit pedagogy context without strict/lookup -> preserves scaffolds
        reviewed_instructions.clear()
        ctx_explain = UnifiedContext(
            session_id=f"s_exp_{lang}",
            language=lang,
            metadata={"explanation_move": "explain"},
        )
        loop_explain = AgentLoop(
            pipeline=pipeline,
            context=ctx_explain,
            stream=StreamBus(),
            client=None,
            enabled_tools=[],
            tool_schemas=None,
        )
        await loop_explain._review_answer([], draft, [])  # type: ignore[arg-type]
        if lang == "zh":
            assert "保留教学所需的 1 个类比（含边界）或 3 行同类短例题" in reviewed_instructions[0]
        else:
            assert "analogy failure boundary" in reviewed_instructions[0]

        # 2. lookup / strict_textbook -> omits preserve directive
        for excluded_move in ("lookup", "strict_textbook"):
            reviewed_instructions.clear()
            ctx_excl = UnifiedContext(
                session_id=f"s_{excluded_move}_{lang}",
                language=lang,
                metadata={"explanation_move": excluded_move, "preserve_scaffolds_in_grounded_review": False},
            )
            loop_excl = AgentLoop(
                pipeline=pipeline,
                context=ctx_excl,
                stream=StreamBus(),
                client=None,
                enabled_tools=[],
                tool_schemas=None,
            )
            await loop_excl._review_answer([], draft, [])  # type: ignore[arg-type]
            assert "保留教学所需的 1 个类比（含边界）或 3 行同类短例题" not in reviewed_instructions[0]
            assert "Preserve pedagogical scaffolds" not in reviewed_instructions[0]

    # 3. Bare synthetic strict_answer_review=True without pedagogy context keeps exact equality
    pipeline_en = AgenticChatPipeline(language="en")
    monkeypatch.setitem(
        pipeline_en._prompts,
        "grounded_answer_review",
        {
            **pipeline_en._prompts["grounded_answer_review"],
            "instruction": "GENERAL_REVIEW_ONLY",
        },
    )
    reviewed_instructions.clear()
    ctx_bare = UnifiedContext(
        session_id="s_bare",
        language="en",
        metadata={"turn_id": "t1", "strict_answer_review": True},
    )
    loop_bare = AgentLoop(
        pipeline=pipeline_en,
        context=ctx_bare,
        stream=StreamBus(),
        client=None,
        enabled_tools=[],
        tool_schemas=None,
    )
    await loop_bare._review_answer([], draft, [])  # type: ignore[arg-type]
    assert reviewed_instructions[0] == "GENERAL_REVIEW_ONLY"


def test_executor_wires_explanation_router_and_preserves_zone_a_and_try_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "exec_router_data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "exec_router_home"))
    cle.set_pedagogy_mode("auto")

    captured_contexts: list[UnifiedContext] = []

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

    class CapturingOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_contexts.append(context)
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="Direct answer.",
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
        "deeptutor.services.session.context_builder.ContextBuilder",
        FakeContextBuilder,
    )
    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", CapturingOrchestrator)
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )

    async def _run_turn(payload: dict) -> UnifiedContext:
        runtime = TurnRuntimeManager(SQLiteSessionStore(tmp_path / "session.db"))
        monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())
        _, turn = await runtime.start_turn(payload)
        events = [e async for e in runtime.subscribe_turn(turn["id"], after_seq=0)]
        assert not [e for e in events if e["type"] == "error"]
        return captured_contexts[-1]

    # 1. Explicit chip bypasses feynman_invite and injects compact directive
    ctx_chip = asyncio.run(
        _run_turn(
            {
                "type": "start_turn",
                "content": "为什么傅里叶变换能把卷积变成乘积？",
                "capability": "chat",
                "language": "zh",
                "pedagogy_turn": {"explanation_move": "why_invent"},
                "config": {"auto_route": False},
            }
        )
    )
    assert ctx_chip.metadata["pedagogy_stage"] != "feynman_invite"
    assert ctx_chip.metadata["explanation_move"] == "why_invent"
    assert ctx_chip.metadata["preserve_scaffolds_in_grounded_review"] is True
    assert "why_invent" in ctx_chip.metadata["turn_pedagogy_snapshot"]

    # 2. Explicit strict_textbook sets preserve_scaffolds_in_grounded_review=False
    ctx_strict = asyncio.run(
        _run_turn(
            {
                "type": "start_turn",
                "content": "解释极限的 epsilon-delta 定义",
                "capability": "chat",
                "language": "zh",
                "pedagogy_turn": {"explanation_move": "strict_textbook"},
                "config": {"auto_route": False},
            }
        )
    )
    assert ctx_strict.metadata["explanation_move"] == "strict_textbook"
    assert ctx_strict.metadata["preserve_scaffolds_in_grounded_review"] is False
    assert "strict_textbook" in ctx_strict.metadata["turn_pedagogy_snapshot"]

    # 3. Problem-solving turn with explanation_move=None under try_first must NOT inject explain directive
    ctx_prob = asyncio.run(
        _run_turn(
            {
                "type": "start_turn",
                "content": "求解定积分 $\\int_0^1 x e^x dx$",
                "capability": "chat",
                "language": "zh",
                "config": {"auto_route": False},
            }
        )
    )
    assert ctx_prob.metadata["effective_pedagogy"] in ("try_first", "worked_example", "coach")
    assert "[讲解路由:" not in ctx_prob.metadata.get("turn_pedagogy_snapshot", "")

    # 4. Zone A system prompt SHA-256 invariance across explanation moves
    pipeline = AgenticChatPipeline(language="zh")
    hashes = set()
    for ctx in (ctx_chip, ctx_strict, ctx_prob):
        msgs = pipeline._build_loop_messages(
            context=ctx,
            enabled_tools=[],
            kb_seed="",
            include_tool_manifest=False,
        )
        hashes.add(hashlib.sha256(msgs[0]["content"].encode("utf-8")).hexdigest())
    assert len(hashes) == 1


# ---------------------------------------------------------------------------
# 5. Grounded answer review prompt exemptions (agentic_chat.yaml & reading.yaml)
# ---------------------------------------------------------------------------


def test_grounded_review_prompt_exemptions_present_in_zh_and_en() -> None:
    chat_zh = yaml.safe_load(
        (DEEPTUTOR_ROOT / "agents/chat/prompts/zh/agentic_chat.yaml").read_text(encoding="utf-8")
    )
    chat_en = yaml.safe_load(
        (DEEPTUTOR_ROOT / "agents/chat/prompts/en/agentic_chat.yaml").read_text(encoding="utf-8")
    )
    read_zh = yaml.safe_load(
        (DEEPTUTOR_ROOT / "capabilities/reading/prompts/zh/reading.yaml").read_text(encoding="utf-8")
    )
    read_en = yaml.safe_load(
        (DEEPTUTOR_ROOT / "capabilities/reading/prompts/en/reading.yaml").read_text(encoding="utf-8")
    )

    for key in ("instruction", "reading_instruction"):
        zh_text = chat_zh["grounded_answer_review"][key]
        assert "大白话直觉" in zh_text
        assert "类比失效边界" in zh_text
        assert "最小差异正反例" in zh_text
        assert "动机桥" in zh_text
        assert "lookup" in zh_text

        en_text = chat_en["grounded_answer_review"][key]
        assert "plain-language intuition" in en_text
        assert "analogy failure boundary" in en_text
        assert "positive/counterexample" in en_text
        assert "motivation bridge" in en_text
        assert "lookup" in en_text

    for key in ("page_lookup_finish", "playbook"):
        zh_r = read_zh[key]
        assert "大白话直觉" in zh_r
        assert "类比失效边界" in zh_r
        assert "lookup" in zh_r

        en_r = read_en[key]
        assert "plain-language intuition" in en_r
        assert "analogy failure boundary" in en_r
        assert "lookup" in en_r


# ---------------------------------------------------------------------------
# 6. Iteration 2 Remediation Regressions (Latency SLA, Intent, Metadata Leak, Guard)
# ---------------------------------------------------------------------------


def test_long_and_pathological_inputs_stay_under_1ms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_llm(**_kwargs):
        raise AssertionError("explanation_router must never invoke an LLM")

    monkeypatch.setattr("deeptutor.services.llm.complete", fail_llm)

    probes = [
        (("how does " * 1100)[:9900], "en"),
        (("why is " * 1400)[:9800], "en"),
        (("为什么" * 3333)[:9999], "zh"),
        ((r"\int_0^1 x^2 e^x dx + \sum_{n=1}^\infty \frac{1}{n^2} = ") * 250, "en"),
        (("how does " * 4500)[:40000], "en"),
    ]
    for text, lang in probes:
        durations: list[float] = []
        for _ in range(50):
            t0 = time.perf_counter()
            d = route_explanation_move(user_text=text, language=lang)
            durations.append((time.perf_counter() - t0) * 1000.0)
            assert 0 < len(d.prompt_block) <= MAX_EXPLANATION_SNAPSHOT_CHARS
        durations.sort()
        assert durations[int(0.95 * len(durations))] < 1.0
        assert durations[-1] < 1.0


@pytest.mark.parametrize(
    ("query", "language", "expected_move"),
    [
        # Page-mentioning conceptual/computation questions must NOT misroute to lookup
        ("Which page explains Lagrange's theorem?", "en", "explain"),
        ("教材第3页讲的积分公式是什么意思？", "zh", "explain"),
        ("第3页的例题怎么算？", "zh", "explain"),
        # Pure lookup queries must remain lookup
        ("第几页讲了拉格朗日中值定理", "zh", "lookup"),
        ("what page defines eigenvalue", "en", "lookup"),
        ("只查定义：特征值", "zh", "lookup"),
        ("exact quote of theorem 2", "en", "lookup"),
        ("where is eigenvalue defined?", "en", "lookup"),
        # why_invent with natural intervening clauses
        ("为什么教材第3页要引入拉格朗日中值定理？", "zh", "why_invent"),
        ("why did the textbook on page 5 define convergence this way?", "en", "why_invent"),
        ("Explain why we need uniform convergence", "en", "why_invent"),
        ("为什么要发明勒贝格积分，难道黎曼积分不对吗？", "zh", "why_invent"),
        # Misconception priority preserved
        ("为什么不能只用连续代替可导？它们有什么区别？", "zh", "misconception"),
    ],
)
def test_lookup_override_and_why_invent_boundaries(
    query: str, language: str, expected_move: str
) -> None:
    decision = route_explanation_move(user_text=query, language=language)
    assert decision.move == expected_move
    assert decision.preserve_scaffolds_in_grounded_review is (expected_move != "lookup")


def test_language_empty_defaults_to_en_consistently_with_pedagogy_policy() -> None:
    d_empty = route_explanation_move(user_text="Explain entropy", language="")
    assert d_empty.prompt_block.startswith("[Move: explain")

    pol_empty = compile_interaction_policy(
        context=ContextOverrideSignal(explanation_move="explain"),
        language="",
    )
    assert "[POLICY]" in pol_empty.prompt_block.snapshot_base
    assert "BAND:" in pol_empty.prompt_block.snapshot_base

    d_zh_cn = route_explanation_move(user_text="解释熵", language="zh-CN")
    assert d_zh_cn.prompt_block.startswith("[讲解路由:")
    d_zh_upper = route_explanation_move(user_text="解释熵", language="ZH")
    assert d_zh_upper.prompt_block.startswith("[讲解路由:")


@pytest.mark.asyncio
async def test_agent_loop_review_excludes_video_study_task_when_flag_omitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reviewed_instructions: list[str] = []

    async def fake_call_llm(self_loop, *, messages, **_kwargs):
        reviewed_instructions.append(messages[-1]["content"])
        return SimpleNamespace(
            text="Reviewed output.",
            visible_text="Reviewed output.",
            tool_calls=[],
            finish_reason="stop",
            reasoning_content="",
            thinking_blocks=[],
            response_output_items=[],
            completion_metadata={},
            deferred_completion_metadata=None,
            deferred_chunk_metadata=None,
        )

    monkeypatch.setattr(AgentLoop, "_call_llm", fake_call_llm)
    draft = SimpleNamespace(
        text="Draft answer.",
        deferred_completion_metadata=None,
        deferred_chunk_metadata=None,
    )
    pipeline = AgenticChatPipeline(language="en")
    ctx_video = UnifiedContext(
        session_id="s_video_direct",
        language="en",
        metadata={
            "video_study_task": "points",
            "turn_pedagogy_snapshot": "[Move: explain | Semantic Wave]",
        },
    )
    loop_video = AgentLoop(
        pipeline=pipeline,
        context=ctx_video,
        stream=StreamBus(),
        client=None,
        enabled_tools=[],
        tool_schemas=None,
    )
    await loop_video._review_answer([], draft, [])  # type: ignore[arg-type]
    assert "Preserve pedagogical scaffolds" not in reviewed_instructions[0]


def test_executor_problem_solving_page_mention_does_not_leak_lookup_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "exec_leak_data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "exec_leak_home"))
    cle.set_pedagogy_mode("auto")

    captured_contexts: list[UnifiedContext] = []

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

    class CapturingOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_contexts.append(context)
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="Direct answer.",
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
        "deeptutor.services.session.context_builder.ContextBuilder",
        FakeContextBuilder,
    )
    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", CapturingOrchestrator)
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )

    async def _run_turn(payload: dict) -> UnifiedContext:
        runtime = TurnRuntimeManager(SQLiteSessionStore(tmp_path / "session_leak.db"))
        monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())
        _, turn = await runtime.start_turn(payload)
        events = [e async for e in runtime.subscribe_turn(turn["id"], after_seq=0)]
        assert not [e for e in events if e["type"] == "error"]
        return captured_contexts[-1]

    # Problem-solving turn mentioning "第3页" with explanation_move=None must NOT leak lookup
    ctx_prob_page = asyncio.run(
        _run_turn(
            {
                "type": "start_turn",
                "content": "求解教材第3页的例题：计算 $\\int_0^1 x e^x dx$",
                "capability": "chat",
                "language": "zh",
                "config": {"auto_route": False},
            }
        )
    )
    assert ctx_prob_page.metadata["effective_pedagogy"] in ("try_first", "worked_example", "coach")
    assert ctx_prob_page.metadata["explanation_move"] is None
    assert ctx_prob_page.metadata["preserve_scaffolds_in_grounded_review"] is True
    assert "[讲解路由:" not in ctx_prob_page.metadata.get("turn_pedagogy_snapshot", "")

    # Pure conceptual lookup turn must still record lookup and preserve_scaffolds=False
    ctx_pure_lookup = asyncio.run(
        _run_turn(
            {
                "type": "start_turn",
                "content": "拉格朗日中值定理在这本书的第几页？",
                "capability": "chat",
                "language": "zh",
                "config": {"auto_route": False},
            }
        )
    )
    assert ctx_pure_lookup.metadata["explanation_move"] == "lookup"
    assert ctx_pure_lookup.metadata["preserve_scaffolds_in_grounded_review"] is False

