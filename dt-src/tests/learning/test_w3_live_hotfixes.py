"""Regression tests for Batch W3 Live P0 Hotfixes (Track T4A):
1. u_prob.u02.t03.s2 all 60 variant_pool entries + unseen_transfer + 0 F(...-0) strings in u02.json
2. whiteboard_compiler: board_markdown_zh priority, research paren stripping, thin frame enrichment
3. title_service: reasoning_effort="none", max_tokens >= 200, heuristic filler prefix stripping
4. step_scaffold_runtime: worked example formats numeric step_ans cleanly in inline math $...$
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

from deeptutor.learning import whiteboard_compiler
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    ProblemStepSpec,
    StepHintLevel,
    StepScaffoldProblemSpec,
    StepScaffoldSessionState,
)
from deeptutor.learning.whiteboard_compiler import _compile_source_a
from deeptutor.services.practice.step_scaffold_runtime import StepScaffoldRuntime
from deeptutor.services.session.turns.title_service import (
    SessionTitleService,
    _heuristic_session_title,
)

_U02_PATH = (
    Path(__file__).resolve().parents[2]
    / "deeptutor"
    / "learning"
    / "atlas"
    / "banks"
    / "u_prob"
    / "u02.json"
)


def _eval_derived(c: float, expr: str, env: dict[str, float]) -> float:
    return float(eval(expr, {"__builtins__": {}}, {"c": c, **env}))


def test_u_prob_u02_t03_s2_all_60_variants_unseen_transfer_and_left_limit_notation() -> None:
    raw_text = _U02_PATH.read_text(encoding="utf-8")
    # 0 remaining F(...-0) left-limit strings across all of u02.json
    left_limit_hits = re.findall(r"F\([^)]*-0\)", raw_text)
    assert left_limit_hits == [], f"Found legacy F(...-0) notation: {left_limit_hits}"

    bank = json.loads(raw_text)
    spec = next(s for s in bank["specs"] if s.get("atlas_kc_id") == "u_prob.u02.t03.s2")
    pool = spec["variant_pool"]
    assert len(pool) == 60

    for idx, item in enumerate(pool):
        c = float(item["c"])
        d = item["derived"]
        env: dict[str, float] = {}
        for key in ("F_a_minus_0", "F_a", "F_b_minus_0", "F_b"):
            env[key] = _eval_derived(c, str(d[key]), env)
        for key in ("P_a", "P_ab", "w1", "w2", "w3"):
            env[key] = _eval_derived(c, str(d[key]), env)

        assert 0.0 < env["F_a_minus_0"] < env["F_a"] < env["F_b_minus_0"] < env["F_b"] < 1.0, (
            f"Variant {idx} (c={c}) violated CDF strict monotonicity: {env}"
        )
        assert env["P_a"] > 0.0
        assert env["P_ab"] > 0.0
        assert env["P_ab"] == pytest.approx(env["F_b_minus_0"] - env["F_a_minus_0"], abs=1e-9)

        # All 4 options (P_ab, w1, w2, w3) strictly distinct
        rounded_opts = [
            round(env["P_ab"], 6),
            round(env["w1"], 6),
            round(env["w2"], 6),
            round(env["w3"], 6),
        ]
        assert len(set(rounded_opts)) == 4, (
            f"Variant {idx} (c={c}) produced duplicate distractor values: {rounded_opts}"
        )

    # eedi_choices: 1 correct + 3 strictly distinct distractors
    choices = spec["eedi_choices"]
    assert len(choices) == 4
    assert sum(1 for ch in choices if ch.get("is_correct")) == 1
    answer_vals = [str(ch.get("answer_value") or "").strip() for ch in choices]
    assert len(set(answer_vals)) == 4
    assert "{P_a} 和 {P_ab}" in answer_vals

    # unseen_transfer math & notation check
    unseen = spec["unseen_transfer"]
    assert "^-" in unseen["stem_zh"]
    assert "-0)" not in json.dumps(unseen, ensure_ascii=False)
    assert unseen["expected_answer"] == "A"
    assert "0.15" in unseen["action_zh"] and "0.75" in unseen["action_zh"]


def test_whiteboard_compiler_board_markdown_zh_paren_strip_and_enrichment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        whiteboard_compiler.offline_tutor_store,
        "get_diagram_v2",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        whiteboard_compiler.offline_tutor_store,
        "get_feynman_card",
        lambda _kp: {
            "boundary_counterexample_zh": "当区间端点不满足闭区间连续条件时结论不成立。",
            "top3_pitfalls_zh": [
                {"tip_zh": "切勿把左极限 $F(a^-)$ 与右极限 $F(a)$ 混淆。"},
                {"tip_zh": "离散跳跃点的单点概率不为零。"},
            ],
            "why_invent_zh": "统一刻画离散型与连续型随机变量的概率分布。",
        },
    )

    record = {
        "topic_id": "u_prob.u02.t03",
        "subject_id": "u_prob",
        "topic_name_zh": "分布函数与跳跃点（0 依赖选必三排列组合）",
        "frames": [
            {
                "frame_id": "f1",
                "heading_zh": "直觉引入（必做 M1）",
                "keypoint_zh": "核心直觉",  # 4 chars! Must NOT shadow board_markdown_zh
                "board_markdown_zh": "通过右连续阶梯曲线直观观察分布函数在跳跃点处的概率质量积累过程。",
            },
            {
                "frame_id": "f2",
                "heading_zh": "公式结构（必修三 Ch.2）",
                "keypoint_zh": "公式结构",
                "board_markdown_zh": "对于任意区间 $[a, b)$，概率等于左极限之差 $F(b^-) - F(a^-)$。",
            },
            {
                "frame_id": "f3",
                "heading_zh": "避坑自检",
                "keypoint_zh": "避坑自检",
                "board_markdown_zh": "注意端点是否取等号。",  # < 45 chars on frame >= 3 -> enriched
            },
            {
                "frame_id": "f4",
                "heading_zh": "迁移收束",
                "keypoint_zh": "迁移收束",
                "board_markdown_zh": "再核对一次条件。",  # < 45 chars on frame >= 3 -> enriched
            },
        ],
    }

    deck = _compile_source_a(
        record,
        kp_id="u_prob.u02.t03.s2",
        path_id="path_u_prob",
        topic_id="u_prob.u02.t03",
        subject_id="u_prob",
    )
    assert len(deck.frames) == 4

    # Frame 1 uses rich board_markdown_zh, not 4-char keypoint_zh, and strips research parens
    f1_head = next(b for b in deck.frames[0].blocks if b.kind == "concept_heading")
    assert "必做" not in f1_head.title
    assert "0 依赖" not in f1_head.title
    f1_md = next(b for b in deck.frames[0].blocks if b.kind == "board_markdown")
    assert "右连续阶梯曲线" in f1_md.markdown

    f2_head = next(b for b in deck.frames[1].blocks if b.kind == "concept_heading")
    assert "必修三" not in f2_head.title

    # Thin frames >= 3 preserve their own cleaned board_markdown_zh without blind cross-frame bleed (E1 T4)
    f3_md = next(b for b in deck.frames[2].blocks if b.kind == "board_markdown")
    f4_md = next(b for b in deck.frames[3].blocks if b.kind == "board_markdown")
    assert f3_md.markdown.strip() == "注意端点是否取等号。"
    assert f4_md.markdown.strip() == "再核对一次条件。"
    for md_blk in (f3_md, f4_md):
        assert "切勿把左极限" not in md_blk.markdown
        assert "统一刻画离散型" not in md_blk.markdown


@pytest.mark.asyncio
async def test_title_service_disables_thinking_and_strips_filler_prefixes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Heuristic filler stripping
    assert _heuristic_session_title("请问什么是分布函数的右连续性？") == "什么是分布函数的右连续性"
    assert _heuristic_session_title("帮我解释一下贝叶斯公式") == "解释一下贝叶斯公式"
    assert _heuristic_session_title("怎么理解特征值分解") == "特征值分解"
    assert _heuristic_session_title("Please explain Bayes theorem") == "Bayes theorem"
    assert _heuristic_session_title("Help me to derive Taylor series") == "derive Taylor series"

    # 2. LLM stream kwargs verification: reasoning_effort="none", max_tokens >= 200
    captured_kwargs: list[dict[str, object]] = []

    async def fake_llm_stream(*_args, **kwargs):
        captured_kwargs.append(dict(kwargs))
        yield "分布函数右连续性质"

    monkeypatch.setattr("deeptutor.services.llm.stream", fake_llm_stream)

    class _FakeStore:
        async def get_session(self, _sid: str):
            return {"session_id": "s_title", "title": "New conversation", "is_deleted": False}

        async def get_messages(self, _sid: str):
            return [
                {"role": "user", "content": "请问怎么理解分布函数右连续？"},
                {"role": "assistant", "content": "分布函数满足右极限等于函数值。"},
            ]

        async def update_session_title(self, _sid: str, title: str, **_kwargs):
            self.saved_title = title
            return True

    class _DummyTitleService(SessionTitleService):
        def __init__(self) -> None:
            self.store = _FakeStore()
            self.events = []

        async def _publish_live_event(self, _execution, event):
            self.events.append(event)
            return {}

    svc = _DummyTitleService()
    exec_stub = SimpleNamespace(turn_id="t_1")
    await svc._maybe_generate_session_title(
        execution=exec_stub,
        session_id="s_title",
        ui_language="zh",
    )

    assert len(captured_kwargs) == 1
    assert captured_kwargs[0].get("reasoning_effort") == "none"
    assert int(captured_kwargs[0].get("max_tokens", 0)) >= 200
    assert svc.store.saved_title == "分布函数右连续性质"

    # 3. Fallback when llm_stream raises -> clean stripped heuristic title
    async def failing_llm_stream(*_args, **_kwargs):
        if False:
            yield ""
        raise RuntimeError("LLM timeout")

    monkeypatch.setattr("deeptutor.services.llm.stream", failing_llm_stream)
    svc_fallback = _DummyTitleService()
    await svc_fallback._maybe_generate_session_title(
        execution=exec_stub,
        session_id="s_title",
        ui_language="zh",
    )
    assert not svc_fallback.store.saved_title.startswith("请问")
    assert "分布函数右连续" in svc_fallback.store.saved_title


def test_step_scaffold_runtime_worked_example_formats_numeric_step_ans(
    tmp_path: Path,
) -> None:
    from deeptutor.learning.storage import LearningStore

    lstore = LearningStore(root=tmp_path / "learning")

    progress = LearningProgress(
        book_id="path_w3_fmt",
        name="W3 Format Path",
        modules=[
            LearningModule(
                id="m1",
                name="M1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="u_prob.u02.t03.s2",
                        atlas_kc_id="u_prob.u02.t03.s2",
                        name="分布函数跳跃点",
                        type=KnowledgeType.PROCEDURE,
                        module_id="m1",
                    )
                ],
            )
        ],
    )
    lstore.save(progress)

    spec = StepScaffoldProblemSpec(
        problem_id="prob_fmt_1",
        atlas_kc_id="u_prob.u02.t03.s2",
        subject_id="u_prob",
        stem_zh="计算概率 $P(X=a)$ 与 $P(a \\le X < b)$。",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="u_prob.u02.t03.s2",
                prompt_zh="求 $P(X = a)$",
                action_zh="计算 $F(a) - F(a^-)$",
                why_zh="跳跃高度即单点概率。",
                answer_type="numeric",
                expected_answer="0.18",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="用右连续减左极限")],
            ),
            ProblemStepSpec(
                step_id="s2",
                step_index=2,
                kc_id="u_prob.u02.t03.s2",
                prompt_zh="求 $P(a \\le X < b)$",
                action_zh="计算 $F(b^-) - F(a^-)$",
                why_zh="左闭右开取两处左极限之差。",
                answer_type="numeric",
                expected_answer="3/4",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="注意左闭右开")],
            ),
            ProblemStepSpec(
                step_id="s3",
                step_index=3,
                kc_id="u_prob.u02.t03.s2",
                prompt_zh="已有美元符的表达式不重复包裹",
                action_zh="直接标准化",
                why_zh="避免双重美元符。",
                answer_type="numeric",
                expected_answer="$0.60$",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="检查")],
            ),
        ],
        final_answer="0.18, 3/4",
    )

    runtime = StepScaffoldRuntime(learning_store=lstore)
    session_id = "sess_fmt_1"
    runtime._sessions[session_id] = (
        StepScaffoldSessionState(
            session_id=session_id,
            path_id="path_w3_fmt",
            problem_id="prob_fmt_1",
            subject_id="u_prob",
            atlas_kc_id="u_prob.u02.t03.s2",
            seed=1,
            independent_pass=True,
            worked_example_revealed=False,
            updated_at=0.0,
        ),
        spec,
        {"kc": None},
    )

    res = runtime.reveal_worked_example(
        session_id=session_id,
        path_id="path_w3_fmt",
        progress=progress,
        now=1000.0,
    )
    steps = res["worked_example_steps"]
    assert "参考结果：$0.18$" in steps[0]["derivation_markdown"]
    assert "参考结果：$3/4$" in steps[1]["derivation_markdown"]
    assert "参考结果：$0.60$" in steps[2]["derivation_markdown"]
    assert "$$0.60$$" not in steps[2]["derivation_markdown"]
