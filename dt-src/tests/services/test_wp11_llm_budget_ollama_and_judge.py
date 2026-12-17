"""WP-11 regression tests:
1. LLM call budget gate (direct mode skips reference solver; implicit per-turn auto-draft disabled by default).
2. SymPy-first zero-LLM reference solver & removal of hardcoded calculus toy answers.
3. Local Ollama first-class citizen: native tool calling for modern local families,
   options.num_ctx passthrough, and foreground-priority single-slot local concurrency gate.
4. Deterministic quiz_judge pre-grading (SymPy / choice / constant_offset) & 100% <<judge-meta>> language parity.
5. Removal of dead fast_local_accel stub.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import auth, quiz_judge
from deeptutor.runtime.agentic.client import build_completion_kwargs, can_use_native_tool_calling
from deeptutor.services.llm.capabilities import is_local_tool_capable_model, supports_tools
from deeptutor.services.llm.local_concurrency import (
    DEFAULT_OLLAMA_NUM_CTX,
    local_background_slot,
    local_foreground_scope,
    resolve_ollama_num_ctx,
)
from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
from deeptutor.services.practice.tutor_guard import (
    _offline_sympy_reference_solution,
    solve_reference_solution,
)
from deeptutor.services.provider_registry import find_by_name


# ---------------------------------------------------------------------------
# 1. SymPy-first reference solver (zero hardcoded toy branches)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sympy_first_solves_general_calculus_without_llm() -> None:
    """General indefinite integral, symbolic limit, and 1st-order ODE solve via SymPy at 0 LLM calls."""
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(side_effect=AssertionError("LLM must not be called when SymPy verifies!")),
    ):
        # Indefinite integral NOT in the old 3 hardcoded toys: \int x^2 dx
        int_res = await solve_reference_solution(r"求不定积分 $\int x^2 dx$", language="zh")
        assert int_res["verified"] is True
        assert int_res["verification_tier"] == "sympy"
        assert "x^{3}" in int_res["final_answer"] or "x**3" in int_res["final_answer"]
        assert "+ C" in int_res["final_answer"]

        # General symbolic limit NOT in the old toy: \lim_{x \to 0} \frac{1 - \cos x}{x^2} = 1/2
        lim_res = await solve_reference_solution(
            r"求极限 $\lim_{x \to 0} \frac{1 - \cos(x)}{x^2}$", language="zh"
        )
        assert lim_res["verified"] is True
        assert lim_res["final_answer"] == "1/2"

        # A complete general ODE can be verified symbolically. Point conditions require full review.
        ode_res = await solve_reference_solution("求解微分方程 dy/dx = 3y", language="zh")
        assert ode_res["verified"] is True
        assert "C" in ode_res["final_answer"] and "3" in ode_res["final_answer"]

        # Classic examples still work genuinely via SymPy
        ln_res = _offline_sympy_reference_solution(r"\int \ln(x) dx", language="zh")
        assert ln_res["verified"] is True
        assert "x" in ln_res["final_answer"]


# ---------------------------------------------------------------------------
# 2. Ollama First-Class Citizen: Native Tools + num_ctx + Local Concurrency
# ---------------------------------------------------------------------------


def test_modern_local_models_enable_native_tool_calling() -> None:
    for model in (
        "qwen2.5:14b-instruct",
        "qwen3:8b",
        "llama3.1:8b",
        "llama3.3:70b",
        "mistral:7b-instruct",
        "deepseek-r1:14b",
        "gemma3:12b",
        "phi4:latest",
        "hf.co/Qwen/Qwen2.5-7B-Instruct-GGUF",
    ):
        assert is_local_tool_capable_model(model) is True, model
        assert supports_tools("ollama", model) is True, model
        assert can_use_native_tool_calling(binding="ollama", model=model) is True, model
        assert can_use_native_tool_calling(binding="lm_studio", model=model) is True, model

    # Unknown / unspecified / legacy local models stay safely opted out
    assert can_use_native_tool_calling(binding="ollama", model=None) is False
    assert can_use_native_tool_calling(binding="ollama", model="tinyllama:1.1b") is False
    assert can_use_native_tool_calling(binding="github_copilot", model="qwen3:8b") is False


def test_ollama_num_ctx_passthrough_in_provider_and_agentic_kwargs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPTUTOR_OLLAMA_NUM_CTX", raising=False)
    assert resolve_ollama_num_ctx(None) == DEFAULT_OLLAMA_NUM_CTX
    assert resolve_ollama_num_ctx(8192) == 8192
    # Safely clamped for consumer GPUs when model advertises 128k
    assert resolve_ollama_num_ctx(131072) == 32768

    spec = find_by_name("ollama")
    provider = OpenAICompatProvider(
        api_key="ollama",
        api_base="http://127.0.0.1:11434/v1",
        default_model="qwen3:8b",
        spec=spec,
        provider_name="ollama",
        configure_env=False,
        context_window=24576,
    )
    kwargs = provider._build_kwargs(
        messages=[{"role": "user", "content": "hi"}],
        tools=None,
        model="qwen3:8b",
        max_tokens=1024,
        temperature=0.3,
        reasoning_effort=None,
        tool_choice=None,
    )
    assert kwargs["extra_body"]["options"]["num_ctx"] == 24576

    # Agentic kwargs also inject num_ctx for Ollama
    agentic_kwargs = build_completion_kwargs(
        temperature=0.3,
        model="qwen3:8b",
        max_tokens=1024,
        binding="ollama",
    )
    assert agentic_kwargs["extra_body"]["options"]["num_ctx"] == DEFAULT_OLLAMA_NUM_CTX

    # Cloud OpenAI calls must NOT receive Ollama options.num_ctx
    cloud_kwargs = build_completion_kwargs(
        temperature=0.3,
        model="gpt-4o",
        max_tokens=1024,
        binding="openai",
    )
    assert "extra_body" not in cloud_kwargs


@pytest.mark.asyncio
async def test_local_concurrency_gate_defers_background_behind_foreground() -> None:
    events: list[str] = []
    fg_started = asyncio.Event()
    fg_release = asyncio.Event()

    async def foreground() -> None:
        async with local_foreground_scope(binding="ollama"):
            events.append("fg_start")
            fg_started.set()
            await fg_release.wait()
            events.append("fg_end")

    async def background(label: str) -> None:
        await fg_started.wait()
        async with local_background_slot(binding="ollama"):
            events.append(f"bg_{label}_start")
            await asyncio.sleep(0.01)
            events.append(f"bg_{label}_end")

    fg_task = asyncio.create_task(foreground())
    bg1 = asyncio.create_task(background("1"))
    bg2 = asyncio.create_task(background("2"))
    await fg_started.wait()
    await asyncio.sleep(0.02)
    # Neither background job may start while foreground is active
    assert events == ["fg_start"]
    fg_release.set()
    await asyncio.gather(fg_task, bg1, bg2)
    assert events[:2] == ["fg_start", "fg_end"]
    # Background jobs must run strictly serially (no interleaving)
    assert events[2:] in (
        ["bg_1_start", "bg_1_end", "bg_2_start", "bg_2_end"],
        ["bg_2_start", "bg_2_end", "bg_1_start", "bg_1_end"],
    )


# ---------------------------------------------------------------------------
# 3. Deterministic quiz_judge & 100% <<judge-meta>> language parity
# ---------------------------------------------------------------------------


def test_all_judge_languages_include_machine_readable_meta_block() -> None:
    for lang, prompt in quiz_judge._JUDGE_SYSTEM_PROMPTS.items():
        assert "<<judge-meta" in prompt, f"Missing <<judge-meta>> in language={lang}"
        assert "verdict: correct|partial|incorrect|unclear" in prompt, lang
        assert "category: condition_missing|calculation_error|proof_gap|none|unclear" in prompt, lang


def test_deterministic_quiz_grade_covers_math_choice_and_constant_offset() -> None:
    # Algebraic equivalence: (x+1)^2 - 2x == x^2 + 1
    res_eq = quiz_judge.evaluate_deterministic_quiz_grade(
        question_type="short_answer",
        options=None,
        correct_answer="x^2 + 1",
        user_answer="(x + 1)^2 - 2x",
    )
    assert res_eq is not None and res_eq["verdict"] == "correct"
    assert res_eq["method"] == "deterministic_sympy"

    # Numeric equivalence: 0.5 == \frac{1}{2}
    res_num = quiz_judge.evaluate_deterministic_quiz_grade(
        question_type="short_answer",
        options=None,
        correct_answer=r"\frac{1}{2}",
        user_answer="0.5",
    )
    assert res_num is not None and res_num["verdict"] == "correct"

    # Antiderivative missing +C -> partial / condition_missing
    res_c = quiz_judge.evaluate_deterministic_quiz_grade(
        question_type="short_answer",
        options=None,
        correct_answer="x^2 + C",
        user_answer="x^2",
    )
    assert res_c is not None
    assert res_c["verdict"] == "partial"
    assert res_c["category"] == "condition_missing"

    # Multi-choice partial credit when subset selected
    res_mc = quiz_judge.evaluate_deterministic_quiz_grade(
        question_type="multi_choice",
        options={"A": "2", "B": "4", "C": "5"},
        correct_answer="A, C",
        user_answer="A",
    )
    assert res_mc is not None
    assert res_mc["verdict"] == "partial"
    assert res_mc["method"] == "deterministic_choice"

    # Prose answer falls back to LLM (returns None)
    res_prose = quiz_judge.evaluate_deterministic_quiz_grade(
        question_type="essay",
        options=None,
        correct_answer="利用拉格朗日中值定理构造辅助函数证明",
        user_answer="因为函数连续可导所以成立",
    )
    assert res_prose is None


def test_quiz_judge_deterministic_fast_path_uses_zero_llm_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _allow(_ws):
        return object()

    from deeptutor.multi_user import context as mu_ctx

    monkeypatch.setattr(auth, "ws_require_auth", _allow)
    monkeypatch.setattr(mu_ctx, "reset_current_user", lambda _tok: None)

    async def _fail_llm(**_kwargs):
        raise AssertionError("LLM must not be called when deterministic_fast_path=True")
        yield  # pragma: no cover

    monkeypatch.setattr(quiz_judge, "llm_stream", _fail_llm)
    app = FastAPI()
    app.include_router(quiz_judge.router, prefix="/ws")
    client = TestClient(app)

    with client.websocket_connect("/ws/questions/judge") as ws:
        ws.send_json(
            {
                "question": "计算 1/2",
                "question_type": "short_answer",
                "correct_answer": r"\frac{1}{2}",
                "explanation": "1 除以 2 等于 0.5。",
                "user_answer": "0.5",
                "language": "zh",
                "deterministic_fast_path": True,
            }
        )
        assert ws.receive_json() == {"type": "started"}
        text_frame = ws.receive_json()
        assert text_frame["type"] == "text"
        assert "verdict: correct" in text_frame["content"]
        done_frame = ws.receive_json()
        assert done_frame["type"] == "done"


# ---------------------------------------------------------------------------
# 4. Turn Executor Call Budget Gate (direct mode & disabled per-turn auto-draft)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_turn_executor_direct_mode_skips_reference_solver_and_auto_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.practice import closed_loop_engine as cle
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager
    from deeptutor.services.skill.service import SkillService

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "wp11_data"))
    monkeypatch.delenv("DEEPTUTOR_AUTO_DRAFT_PER_TURN", raising=False)
    cle.set_pedagogy_mode("direct")

    ref_called = 0
    draft_called = 0

    async def fake_ref(*_args, **_kwargs):
        nonlocal ref_called
        ref_called += 1
        return {"final_answer": "1", "key_steps": []}

    async def fake_draft(*_args, **_kwargs):
        nonlocal draft_called
        draft_called += 1
        return []

    monkeypatch.setattr("deeptutor.services.practice.tutor_guard.solve_reference_solution", fake_ref)
    monkeypatch.setattr(
        "deeptutor.services.practice.closed_loop_engine.auto_draft_staged_cards_from_turn",
        fake_draft,
    )

    class FakeContextBuilder:
        def __init__(self, *_a, **_kw) -> None:
            pass

        async def build(self, **_kw):
            return SimpleNamespace(
                conversation_history=[],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    class LongReplyOrchestrator:
        async def handle(self, context):
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="分部积分法核心公式为 $\\int u dv = uv - \\int v du$，这里直接给出完整推导过程与最终答案 $1$。" * 4,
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
        "deeptutor.services.session.context_builder.ContextBuilder", FakeContextBuilder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", LongReplyOrchestrator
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

    runtime = TurnRuntimeManager(SQLiteSessionStore(tmp_path / "budget.db"))
    _, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": r"求解定积分 $\int_0^1 x e^x dx$",
            "session_id": None,
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "zh",
        }
    )
    # Wait for turn completion and any scheduled post-turn tasks
    async for ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        if ev.get("type") == "done":
            break
    await asyncio.sleep(0.05)

    assert ref_called == 0, "direct mode must not spawn redundant reference_solver call"
    assert draft_called == 0, "implicit per-turn flashcard auto-draft must stay disabled by default"


def test_dead_fast_local_accel_module_removed() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    assert not (repo_root / "deeptutor" / "services" / "rag" / "fast_local_accel.py").exists()


@pytest.mark.asyncio
async def test_local_background_slot_never_deadlocks_under_memory_pressure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: post-turn title/background jobs must never hang holding a turn lease under RAM pressure."""
    from deeptutor.runtime.resource_guard import MemoryCriticalError
    from deeptutor.services.llm.local_concurrency import local_background_slot

    class _PausedGuard:
        def is_background_paused(self) -> bool:
            return True

        async def wait_background_slot(self, *, timeout: float | None = None, poll_interval: float = 0.01) -> bool:
            await asyncio.sleep(min(timeout or 0.01, 0.02))
            return False

    monkeypatch.setattr("deeptutor.runtime.resource_guard.get_resource_guard", lambda: _PausedGuard())

    with pytest.raises(MemoryCriticalError):
        async with local_background_slot(
            base_url="http://127.0.0.1:11434/v1",
            skip_on_pressure=True,
            wait_timeout_s=0.05,
        ):
            pass

    with pytest.raises(TimeoutError):
        async with local_background_slot(
            base_url="http://127.0.0.1:11434/v1",
            skip_on_pressure=False,
            wait_timeout_s=0.05,
        ):
            pass
