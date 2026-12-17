"""Dedicated unit & integration tests for Lucern v1.3.5 Boost #6B:
Universal CustomLectureCompiler (SymPy-first grounded fact sheet + 3-6 frame compilation
+ zero-crash degradation + FastAPI sync & SSE router).
"""

from __future__ import annotations

import asyncio
import json
import math
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers.custom_lecture import (
    get_custom_lecture_compiler,
    router as custom_lecture_router,
)
from deeptutor.learning.custom_lecture_compiler import (
    MIN_CUSTOM_LECTURE_REASONING_EFFORT,
    CustomLectureCompiler,
    CustomLectureRequest,
    CustomLectureResponse,
    PdfContextInput,
    compute_verified_fact_sheet,
)
from deeptutor.learning.whiteboard_compiler import WhiteboardLessonDeck


class _RateLimitError(RuntimeError):
    status_code = 429


class _MockDirectorLLM:
    """Configurable mock LLM that records prompts and reasoning_effort."""

    def __init__(
        self,
        response: str | Exception,
        *,
        reasoning_effort: str | None = None,
        api_key: str = "sk-test-key",
        binding: str = "openai",
    ) -> None:
        self._response = response
        self.config = SimpleNamespace(
            api_key=api_key,
            binding=binding,
            reasoning_effort=reasoning_effort,
        )
        self.calls: list[dict[str, Any]] = []

    async def complete_messages(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> str:
        self.calls.append({"messages": messages, "kwargs": dict(kwargs)})
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


def _build_test_app(compiler: CustomLectureCompiler) -> TestClient:
    app = FastAPI()
    app.include_router(custom_lecture_router)
    app.dependency_overrides[get_custom_lecture_compiler] = lambda: compiler
    return TestClient(app)


def _parse_sse_stream(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            events.append((ev_name, json.loads("\n".join(data_lines))))
    return events


# ---------------------------------------------------------------------------
# 1. Stage 1: REAL SymPy Grounded Fact Sheet across Cross-Discipline STEM
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sympy_stage1_calculus_extrema_exact() -> None:
    """Real SymPy subprocess computes exact derivative and extrema for f(x) = x^3 - 3x^2 + 2."""
    req = CustomLectureRequest(
        source_kind="photo_problem",
        question_text="求函数 f(x) = x^3 - 3x^2 + 2 的导数与所有极值点，并判断极大值与极小值。",
        subject_hint="h_math",
        pace_mode="standard",
        language="zh",
    )
    facts, _ = await compute_verified_fact_sheet(req)

    assert facts.sympy_verified is True
    assert facts.verification_mode == "sympy_verified"
    assert facts.solver_domain == "calculus"
    assert facts.sandbox_mode in {"builtin_pure_math_subprocess", "builtin_pure_math_inprocess"}

    crits = facts.computed_values["critical_points"]
    assert len(crits) == 2
    by_x = {round(pt["x_float"], 4): pt for pt in crits}
    assert 0.0 in by_x and 2.0 in by_x
    assert by_x[0.0]["y"] == "2" and by_x[0.0]["nature"] == "local_max"
    assert by_x[2.0]["y"] == "-2" and by_x[2.0]["nature"] == "local_min"
    assert len(facts.key_coordinates) == 2
    assert "3*x**2 - 6*x" in facts.computed_values["derivative"]


@pytest.mark.asyncio
async def test_sympy_stage1_algebra_quadratic_roots_exact() -> None:
    """Real SymPy subprocess solves 2x^2 - 5x - 3 = 0 with exact rational roots and discriminant."""
    req = CustomLectureRequest(
        source_kind="wrong_question",
        question_text="解一元二次方程：2x^2 - 5x - 3 = 0",
        wrong_question_id="wq_math_42",
        subject_hint="j_math",
        pace_mode="standard",
        language="zh",
    )
    facts, _ = await compute_verified_fact_sheet(req)

    assert facts.sympy_verified is True
    assert facts.solver_domain == "algebra"
    assert facts.computed_values["discriminant"] == "49"
    exact_roots = {r["exact"] for r in facts.computed_values["roots"]}
    assert exact_roots == {"-1/2", "3"}


@pytest.mark.asyncio
async def test_sympy_stage1_physics_inclined_plane_exact() -> None:
    """Real SymPy subprocess computes exact inclined-plane forces and acceleration."""
    req = CustomLectureRequest(
        source_kind="photo_problem",
        question_text="质量 m = 2 kg 的物块置于倾角为 30° 的斜面上，动摩擦因数 μ = 0.2，取 g = 10 m/s^2，求物块沿斜面下滑的加速度与各分力。",
        subject_hint="h_phys",
        pace_mode="standard",
        language="zh",
    )
    facts, _ = await compute_verified_fact_sheet(req)

    assert facts.sympy_verified is True
    assert facts.solver_domain == "physics_mechanics"
    cv = facts.computed_values
    assert math.isclose(cv["parallel_component_N"]["float"], 10.0, rel_tol=1e-4)
    assert math.isclose(cv["normal_force_N"]["float"], 10.0 * math.sqrt(3), rel_tol=1e-3)
    assert math.isclose(cv["friction_force_N"]["float"], 2.0 * math.sqrt(3), rel_tol=1e-3)
    assert math.isclose(cv["acceleration_m_s2"]["float"], 5.0 - math.sqrt(3), rel_tol=1e-3)
    assert cv["slides"] is True


@pytest.mark.asyncio
async def test_sympy_stage1_physics_parallel_circuit_exact() -> None:
    """Real SymPy subprocess solves closed-circuit Ohm's law with parallel resistors and internal resistance."""
    req = CustomLectureRequest(
        source_kind="free_question",
        question_text="闭合电路中电源电动势 E = 12 V，内阻 r = 1 Ω，外电路中电阻 R1 = 6 Ω 与 R2 = 3 Ω 并联，求等效外电阻、干路电流、路端电压与输出功率。",
        subject_hint="h_phys",
        pace_mode="standard",
        language="zh",
    )
    facts, _ = await compute_verified_fact_sheet(req)

    assert facts.sympy_verified is True
    assert facts.solver_domain == "physics_circuit"
    cv = facts.computed_values
    assert cv["R_ext_ohm"]["exact"] == "2"
    assert cv["R_total_ohm"]["exact"] == "3"
    assert cv["I_total_A"]["exact"] == "4"
    assert cv["U_ext_V"]["exact"] == "8"
    assert cv["P_out_W"]["exact"] == "32"


@pytest.mark.asyncio
async def test_sympy_stage1_matrix_eigenvalues_and_definite_integral() -> None:
    """Real SymPy subprocess also handles 2x2 matrix eigenvalues and LaTeX definite integrals."""
    mat_req = CustomLectureRequest(
        source_kind="free_question",
        question_text="求矩阵 A = [[4, 1], [2, 3]] 的行列式与特征值。",
        subject_hint="u_linalg",
    )
    mat_facts, _ = await compute_verified_fact_sheet(mat_req)
    assert mat_facts.sympy_verified is True
    assert mat_facts.solver_domain == "linear_algebra"
    assert mat_facts.computed_values["determinant"] == "10"
    assert {e["value"] for e in mat_facts.computed_values["eigenvalues"]} == {"2", "5"}

    int_req = CustomLectureRequest(
        source_kind="free_question",
        question_text=r"计算定积分 $\int_{0}^{2} (3x^2 + 2x)\,dx$",
        subject_hint="u_calc",
    )
    int_facts, _ = await compute_verified_fact_sheet(int_req)
    assert int_facts.sympy_verified is True
    assert int_facts.solver_domain == "calculus"
    assert int_facts.computed_values["definite_value"] == "12"


@pytest.mark.asyncio
async def test_sympy_stage1_conceptual_honesty_never_fakes_badge() -> None:
    """Pure conceptual questions MUST be flagged sympy_verified=False (conceptual)."""
    req = CustomLectureRequest(
        source_kind="free_question",
        question_text="什么是牛顿第一定律？为什么惯性只与质量有关而与速度无关？",
        subject_hint="h_phys",
        language="zh",
    )
    facts, _ = await compute_verified_fact_sheet(req)

    assert facts.sympy_verified is False
    assert facts.verification_mode == "conceptual"
    assert facts.solver_domain == "conceptual"
    assert facts.expressions == []
    assert facts.computed_values == {}


@pytest.mark.asyncio
async def test_sympy_stage1_blocks_adversarial_code_injection() -> None:
    """Adversarial code inside question text is rejected safely by the AST math compiler."""
    req = CustomLectureRequest(
        source_kind="free_question",
        question_text="求 f(x) = __import__('os').system('echo pwned') 的导数",
        language="zh",
    )
    facts, _ = await compute_verified_fact_sheet(req)
    assert facts.sympy_verified is False
    assert facts.verification_mode == "conceptual"


# ---------------------------------------------------------------------------
# 2. All 4 Input Sources + 3 Pace Modes + Deck Compatibility
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source_kind,kwargs",
    [
        (
            "photo_problem",
            {
                "question_text": "求 f(x) = x^3 - 3x^2 + 2 的极值点",
                "image_description": "手写拍题：标注了闭区间与导数符号草稿",
            },
        ),
        (
            "wrong_question",
            {
                "question_text": "解方程 2x^2 - 5x - 3 = 0",
                "wrong_question_id": "wq_2026_001",
            },
        ),
        (
            "pdf_excerpt",
            {
                "question_text": "帮我讲透这一页的斜面加速度推导",
                "pdf_context": PdfContextInput(
                    material_id="mat_phys_book_01",
                    page_number=42,
                    excerpt_text="质量 m = 2 kg 的滑块沿倾角 30° 光滑斜面下滑，取 g = 10 m/s^2。",
                    quote_locator="ch3.p42.para2",
                    title="高中物理必修一 · 牛顿运动定律",
                    page_anchors=[42, 42, 43, 43],
                ),
            },
        ),
        (
            "free_question",
            {
                "question_text": "什么是拉格朗日中值定理的几何直觉？",
            },
        ),
    ],
)
async def test_all_four_source_kinds_compile_valid_whiteboard_deck(
    source_kind: str,
    kwargs: dict[str, Any],
) -> None:
    compiler = CustomLectureCompiler(llm_client_factory=lambda: None)
    req = CustomLectureRequest(source_kind=source_kind, **kwargs)
    resp = await compiler.compile(req)

    assert isinstance(resp, CustomLectureResponse)
    # 100% compatible with existing WhiteboardLessonDeck strict schema
    pure_deck = WhiteboardLessonDeck.model_validate(resp.model_dump(exclude={"custom_meta"}))
    assert pure_deck.total_frames == len(pure_deck.frames)
    assert 3 <= pure_deck.total_frames <= 6
    assert resp.custom_meta.source_kind == source_kind
    assert resp.custom_meta.closure_seed.wrong_question_capture_ready is True
    assert resp.custom_meta.closure_seed.isomorphic_variant_seed

    if source_kind == "wrong_question":
        assert resp.custom_meta.closure_seed.wrong_question_id == "wq_2026_001"
    if source_kind == "pdf_excerpt":
        assert resp.custom_meta.pdf_anchor is not None
        assert resp.custom_meta.pdf_anchor.material_id == "mat_phys_book_01"
        assert resp.custom_meta.pdf_anchor.page_number == 42
        assert len(resp.custom_meta.pdf_anchor.frame_page_map) == resp.total_frames
        assert resp.custom_meta.verified_facts.sympy_verified is True


@pytest.mark.asyncio
async def test_three_pace_modes_produce_distinct_frame_densities_and_socratic_checks() -> None:
    compiler = CustomLectureCompiler(llm_client_factory=lambda: None)
    stem = "求函数 f(x) = x^3 - 3x^2 + 2 的极值点。"

    fast = await compiler.compile(CustomLectureRequest(question_text=stem, pace_mode="fast_45s"))
    std = await compiler.compile(CustomLectureRequest(question_text=stem, pace_mode="standard"))
    soc = await compiler.compile(CustomLectureRequest(question_text=stem, pace_mode="socratic"))

    assert fast.total_frames == 3
    assert std.total_frames == 4
    assert soc.total_frames == 5
    assert fast.total_frames < std.total_frames < soc.total_frames
    assert fast.estimated_minutes <= 1.0

    # fast_45s has no blocking quick checks; socratic has inflection micro-pause + >=2 quick checks
    assert sum(1 for f in fast.frames if f.quick_check is not None) == 0
    socratic_checks = [f.quick_check for f in soc.frames if f.quick_check is not None]
    assert len(socratic_checks) >= 2
    assert any("微停顿" in f.keypoint_zh or "拐点" in f.keypoint_zh for f in soc.frames)
    # Verify quick check answer is grounded in exact SymPy derivative
    assert any("3*x**2 - 6*x" in qc.expected_answer_canonical for qc in socratic_checks)


# ---------------------------------------------------------------------------
# 3. Director LLM Grounding, reasoning_effort >= medium & Iron Law #6
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_director_llm_receives_sympy_facts_and_enforces_reasoning_effort_floor() -> None:
    llm_json = json.dumps(
        {
            "title": "三次函数极值精讲",
            "feynman_intuition": "导数为零处是切线水平点，再用二阶导数定凹凸。",
            "suggested_questions": ["如果改成闭区间 [-1, 3] 怎么找最值？"],
            "frames": [
                {
                    "frame_index": 1,
                    "lesson_phase": "p1_hook",
                    "keypoint": "审题与函数观察",
                    "board_markdown": "<think>internal hidden reasoning</think>研究 $f(x)=x^3-3x^2+2$ 的极值点。",
                    "spoken_narration": "先看原函数，它是三次多项式，处处可导。",
                    "quick_check": None,
                },
                {
                    "frame_index": 2,
                    "lesson_phase": "p2_build",
                    "keypoint": "求导锁定驻点",
                    "board_markdown": "一阶导数 $f'(x)=3x^2-6x=3x(x-2)$，令导数为 0 得 $x=0$ 与 $x=2$。",
                    "spoken_narration": "求导后因式分解，驻点立刻浮现。",
                    "quick_check": None,
                },
                {
                    "frame_index": 3,
                    "lesson_phase": "p2_build",
                    "keypoint": "二阶导判别极大极小",
                    "board_markdown": "$f''(x)=6x-6$，$x=0$ 处极大值为 $2$，$x=2$ 处极小值为 $-2$。",
                    "spoken_narration": "代入二阶导数看正负即可确定极值性质。",
                    "quick_check": {
                        "question": "驻点 x=2 处的极小值 f(2) 是多少？",
                        "expected_answer": "-2",
                        "praise": "完全正确！",
                        "nudge": "把 x=2 代回原函数 f(x)。",
                    },
                },
                {
                    "frame_index": 4,
                    "lesson_phase": "p3_l0_demo",
                    "keypoint": "结论与口诀收尾",
                    "board_markdown": "极大值点 $(0,2)$，极小值点 $(2,-2)$。path_id=custom:free_question",
                    "spoken_narration": "记住求导、求根、代回原函数三步闭环。",
                    "quick_check": None,
                },
            ],
        },
        ensure_ascii=False,
    )
    # Client misconfigured with reasoning_effort="low" -> MUST be floored to "medium"
    low_llm = _MockDirectorLLM(llm_json, reasoning_effort="low")
    compiler = CustomLectureCompiler(llm_client_factory=lambda: low_llm)

    resp = await compiler.compile(
        CustomLectureRequest(
            source_kind="free_question",
            question_text="求函数 f(x) = x^3 - 3x^2 + 2 的极值点",
            pace_mode="standard",
            language="zh",
        )
    )

    assert resp.source_mode == "cloud_llm_stream"
    assert resp.custom_meta.degraded is False
    assert resp.custom_meta.reasoning_effort_applied == MIN_CUSTOM_LECTURE_REASONING_EFFORT
    assert low_llm.calls[0]["kwargs"]["reasoning_effort"] == "medium"

    # Prompt passed to LLM MUST include the Stage 1 SymPy grounded facts
    user_msg = low_llm.calls[0]["messages"][1]["content"]
    assert '"sympy_verified":true' in user_msg
    assert "3*x**2 - 6*x" in user_msg

    # Iron Law #6: <think> CoT and internal path_id stripped from student-facing blocks
    all_md = "\n".join(
        b.markdown for f in resp.frames for b in f.blocks if b.kind == "board_markdown"
    )
    assert "<think>" not in all_md
    assert "internal hidden reasoning" not in all_md
    assert "path_id=" not in all_md

    # High reasoning effort should be preserved, never downgraded
    high_llm = _MockDirectorLLM(llm_json, reasoning_effort="high")
    high_resp = await CustomLectureCompiler(llm_client_factory=lambda: high_llm).compile(
        CustomLectureRequest(
            question_text="求函数 f(x) = x^3 - 3x^2 + 2 的极值点",
            pace_mode="standard",
            language="zh",
        )
    )
    assert high_resp.custom_meta.reasoning_effort_applied == "high"
    assert high_llm.calls[0]["kwargs"]["reasoning_effort"] == "high"


@pytest.mark.asyncio
async def test_iron_law_6_rejects_english_degradation_on_chinese_query() -> None:
    """When language='zh' and LLM degrades into English prose, compiler falls back to Chinese grounded board."""
    en_degraded_json = json.dumps(
        {
            "title": "Finding Extrema of Cubic Polynomial",
            "feynman_intuition": "Take the derivative and locate where slope vanishes.",
            "frames": [
                {
                    "frame_index": i,
                    "lesson_phase": "p1_hook" if i == 1 else ("p3_l0_demo" if i == 3 else "p2_build"),
                    "keypoint": f"Step {i} English Heading",
                    "board_markdown": (
                        "In this step we compute the derivative of the polynomial function carefully "
                        "and determine the critical points by solving the algebraic equation for x."
                    ),
                    "spoken_narration": "Let us inspect the derivative and evaluate the function values step by step.",
                    "quick_check": None,
                }
                for i in range(1, 4)
            ],
        }
    )
    mock_llm = _MockDirectorLLM(en_degraded_json, reasoning_effort="medium")
    compiler = CustomLectureCompiler(llm_client_factory=lambda: mock_llm)

    resp = await compiler.compile(
        CustomLectureRequest(
            question_text="求函数 f(x) = x^3 - 3x^2 + 2 的极值点",
            pace_mode="fast_45s",
            language="zh",
        )
    )

    assert resp.custom_meta.degraded is True
    assert resp.custom_meta.degraded_reason == "invalid_llm_output"
    assert resp.custom_meta.verified_facts.sympy_verified is True
    # Resulting board MUST be in Chinese, not degraded English
    assert any("导数" in b.markdown for f in resp.frames for b in f.blocks if b.kind == "board_markdown")


# ---------------------------------------------------------------------------
# 4. Zero-Crash Degradation (No Key / 429 / Timeout) & FastAPI Sync + SSE
# ---------------------------------------------------------------------------

def test_sync_router_zero_crash_degradation_on_no_key_429_and_timeout() -> None:
    payload = {
        "source_kind": "free_question",
        "question_text": "电源电动势 E = 12 V，内阻 r = 1 Ω，R1 = 6 Ω 与 R2 = 3 Ω 并联，求干路电流。",
        "pace_mode": "standard",
        "language": "zh",
    }

    # Case A: Missing API key
    no_key_llm = _MockDirectorLLM("{}", api_key="")
    client_a = _build_test_app(CustomLectureCompiler(llm_client_factory=lambda: no_key_llm))
    r_a = client_a.post("/api/whiteboard/custom-lecture", json=payload)
    assert r_a.status_code == 200
    body_a = r_a.json()
    assert body_a["custom_meta"]["degraded"] is True
    assert body_a["custom_meta"]["degraded_reason"] == "no_llm_configured"
    assert body_a["custom_meta"]["verified_facts"]["sympy_verified"] is True
    assert body_a["custom_meta"]["verified_facts"]["computed_values"]["I_total_A"]["exact"] == "4"

    # Case B: HTTP 429 Rate Limit -> NEVER 500, preserves verified facts
    llm_429 = _MockDirectorLLM(_RateLimitError("429 Too Many Requests"))
    client_b = _build_test_app(CustomLectureCompiler(llm_client_factory=lambda: llm_429))
    r_b = client_b.post("/api/whiteboard/custom-lecture", json=payload)
    assert r_b.status_code == 200
    body_b = r_b.json()
    assert body_b["custom_meta"]["degraded"] is True
    assert body_b["custom_meta"]["degraded_reason"] == "rate_limited_429"
    assert body_b["custom_meta"]["verified_facts"]["sympy_verified"] is True
    assert body_b["custom_meta"]["verified_facts"]["computed_values"]["U_ext_V"]["exact"] == "8"

    # Case C: LLM Timeout -> NEVER 500, preserves verified facts
    llm_timeout = _MockDirectorLLM(asyncio.TimeoutError("upstream timed out"))
    client_c = _build_test_app(CustomLectureCompiler(llm_client_factory=lambda: llm_timeout))
    r_c = client_c.post("/api/whiteboard/custom-lecture", json=payload)
    assert r_c.status_code == 200
    body_c = r_c.json()
    assert body_c["custom_meta"]["degraded"] is True
    assert body_c["custom_meta"]["degraded_reason"] == "llm_timeout"
    assert body_c["custom_meta"]["verified_facts"]["sympy_verified"] is True


def test_sync_router_rejects_completely_empty_request_with_422() -> None:
    client = _build_test_app(CustomLectureCompiler(llm_client_factory=lambda: None))
    resp = client.post(
        "/api/whiteboard/custom-lecture",
        json={"source_kind": "free_question", "question_text": "   "},
    )
    assert resp.status_code == 422


def test_sse_stream_event_ordering_and_429_non_breaking_degradation() -> None:
    # 1) Normal LLM success stream: verified_facts -> frame_ready (1..3) -> done
    good_json = json.dumps(
        {
            "title": "一元二次方程速通",
            "feynman_intuition": "十字相乘直接锁定两个实根。",
            "frames": [
                {
                    "frame_index": 1,
                    "lesson_phase": "p1_hook",
                    "keypoint": "识别标准式",
                    "board_markdown": "原方程 $2x^2 - 5x - 3 = 0$，判别式 $\\Delta = 49 > 0$。",
                    "spoken_narration": "先看判别式大于零，确定有两个不等实根。",
                },
                {
                    "frame_index": 2,
                    "lesson_phase": "p2_build",
                    "keypoint": "因式分解求解",
                    "board_markdown": "分解为 $(2x + 1)(x - 3) = 0$，解得 $x = -\\frac{1}{2}$ 或 $x = 3$。",
                    "spoken_narration": "因式分解后直接读出两个精确解。",
                },
                {
                    "frame_index": 3,
                    "lesson_phase": "p3_l0_demo",
                    "keypoint": "验根与收尾",
                    "board_markdown": "代回检验两个根均满足原方程。",
                    "spoken_narration": "代回检验无误，这道题就彻底拿下。",
                },
            ],
        },
        ensure_ascii=False,
    )
    ok_client = _build_test_app(
        CustomLectureCompiler(llm_client_factory=lambda: _MockDirectorLLM(good_json))
    )
    res_ok = ok_client.post(
        "/api/whiteboard/custom-lecture/stream",
        json={
            "source_kind": "wrong_question",
            "question_text": "解方程 2x^2 - 5x - 3 = 0",
            "pace_mode": "fast_45s",
            "language": "zh",
        },
    )
    assert res_ok.status_code == 200
    assert "text/event-stream" in res_ok.headers["content-type"]
    events_ok = _parse_sse_stream(res_ok.text)
    names_ok = [name for name, _ in events_ok]
    assert names_ok == ["verified_facts", "frame_ready", "frame_ready", "frame_ready", "done"]
    assert events_ok[0][1]["sympy_verified"] is True
    assert events_ok[1][1]["is_first_frame"] is True
    assert events_ok[1][1]["frame_index"] == 1
    assert events_ok[2][1]["is_first_frame"] is False
    assert events_ok[-1][1]["total_frames"] == 3
    assert events_ok[-1][1]["custom_meta"]["degraded"] is False

    # 2) HTTP 429 during SSE stream: emits verified_facts -> degraded -> frame_ready (1..4) -> done without breaking stream
    deg_client = _build_test_app(
        CustomLectureCompiler(
            llm_client_factory=lambda: _MockDirectorLLM(_RateLimitError("429 quota exceeded"))
        )
    )
    res_deg = deg_client.post(
        "/api/whiteboard/custom-lecture/stream",
        json={
            "source_kind": "photo_problem",
            "question_text": "求函数 f(x) = x^3 - 3x^2 + 2 的极值点",
            "pace_mode": "standard",
            "language": "zh",
        },
    )
    assert res_deg.status_code == 200
    events_deg = _parse_sse_stream(res_deg.text)
    names_deg = [name for name, _ in events_deg]
    assert names_deg[0] == "verified_facts"
    assert names_deg[1] == "degraded"
    assert names_deg[2:-1] == ["frame_ready"] * 4
    assert names_deg[-1] == "done"
    assert events_deg[1][1]["reason"] == "rate_limited_429"
    assert events_deg[1][1]["preserved_verified_facts"] is True
    assert events_deg[-1][1]["custom_meta"]["verified_facts"]["sympy_verified"] is True


@pytest.mark.asyncio
async def test_data_saver_mode_omits_heavy_visuals_while_preserving_facts() -> None:
    compiler = CustomLectureCompiler(llm_client_factory=lambda: None)
    resp = await compiler.compile(
        CustomLectureRequest(
            source_kind="free_question",
            question_text="求函数 f(x) = x^3 - 3x^2 + 2 的极值点",
            pace_mode="standard",
            data_saver_mode=True,
        )
    )
    assert resp.custom_meta.data_saver_mode is True
    assert resp.custom_meta.verified_facts.sympy_verified is True
    assert resp.persistent_visual is None
    assert all(b.kind != "micro_chart" for f in resp.frames for b in f.blocks)


@pytest.mark.asyncio
async def test_edge_cases_static_friction_closed_interval_linear_system_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1) Static equilibrium on rough inclined plane: mu=0.8 > tan(30°)=0.577 => a=0, slides=False
    static_req = CustomLectureRequest(
        source_kind="free_question",
        question_text="质量 m = 2 kg 的物块静止在倾角 30° 的粗糙斜面上，动摩擦因数 μ = 0.8，取 g = 10 m/s^2，求加速度。",
        subject_hint="h_phys",
    )
    static_facts, _ = await compute_verified_fact_sheet(static_req)
    assert static_facts.sympy_verified is True
    assert static_facts.computed_values["slides"] is False
    assert static_facts.computed_values["acceleration_m_s2"]["exact"] == "0"

    # 2) Closed interval global extrema: f(x) = x^3 - 3x^2 + 2 on [-1, 4] -> global max = 18 at x=4
    iv_req = CustomLectureRequest(
        source_kind="free_question",
        question_text="求函数 f(x) = x^3 - 3x^2 + 2 在闭区间 [-1, 4] 上的最大值与最小值。",
    )
    iv_facts, _ = await compute_verified_fact_sheet(iv_req)
    assert iv_facts.sympy_verified is True
    assert iv_facts.computed_values["global_max"]["y"] == "18"
    assert iv_facts.computed_values["global_min"]["y"] == "-2"

    # 3) 2-variable linear system: 2x + y = 7, x - y = 2 -> x=3, y=1
    sys_req = CustomLectureRequest(
        source_kind="free_question",
        question_text="解二元一次方程组：2x + y = 7，x - y = 2",
    )
    sys_facts, _ = await compute_verified_fact_sheet(sys_req)
    assert sys_facts.sympy_verified is True
    assert sys_facts.computed_values["solutions"][0]["x"] == "3"
    assert sys_facts.computed_values["solutions"][0]["y"] == "1"

    # 4) Chemistry pH verification: c(H+) = 10^-3 mol/L -> pH = 3
    chem_req = CustomLectureRequest(
        source_kind="free_question",
        question_text="已知某稀盐酸溶液中 c(H+) = 10^-3 mol/L，求溶液的 pH。",
        subject_hint="h_chem",
    )
    chem_facts, _ = await compute_verified_fact_sheet(chem_req)
    assert chem_facts.sympy_verified is True
    assert chem_facts.solver_domain == "chemistry_stoichiometry"
    assert chem_facts.computed_values["pH"] == "3"

    # 5) Sandbox timeout honesty: NEVER fakes sympy_verified=True
    from deeptutor.core.pure_math_sandbox import PureMathExecOutcome
    import deeptutor.learning.custom_lecture_compiler as compiler_mod

    async def _fake_timeout(*_args: Any, **_kwargs: Any) -> PureMathExecOutcome:
        return PureMathExecOutcome(exit_code=124, timed_out=True, mode="builtin_pure_math_subprocess")

    monkeypatch.setattr(compiler_mod, "run_ephemeral_sympy_worker_async", _fake_timeout)
    to_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="解方程 x^2 - 4 = 0")
    )
    assert to_facts.sympy_verified is False
    assert to_facts.verification_mode == "unverified_timeout"


@pytest.mark.asyncio
async def test_additional_stem_edge_cases_latex_fraction_complex_roots_english_physics_and_wrong_id_only() -> None:
    # 1) LaTeX rational cubic: f(x) = \frac{1}{3}x^3 - x^2 - 3x + 4 -> crit points x=-1 (max 17/3), x=3 (min -5)
    frac_req = CustomLectureRequest(
        question_text=r"求函数 $f(x) = \frac{1}{3}x^3 - x^2 - 3x + 4$ 的极大值和极小值。",
        language="zh",
    )
    frac_facts, _ = await compute_verified_fact_sheet(frac_req)
    assert frac_facts.sympy_verified is True
    by_x = {round(p["x_float"], 4): p for p in frac_facts.computed_values["critical_points"]}
    assert by_x[-1.0]["y"] == "17/3" and by_x[-1.0]["nature"] == "local_max"
    assert by_x[3.0]["y"] == "-5" and by_x[3.0]["nature"] == "local_min"

    # 2) Quadratic with complex roots (discriminant < 0): x^2 + 2x + 5 = 0 -> must not crash float()
    cplx_req = CustomLectureRequest(question_text="解方程 x^2 + 2x + 5 = 0")
    cplx_facts, _ = await compute_verified_fact_sheet(cplx_req)
    assert cplx_facts.sympy_verified is True
    assert cplx_facts.computed_values["discriminant"] == "-16"
    assert all(r["is_real"] is False for r in cplx_facts.computed_values["roots"])

    # 3) English inclined plane without explicit "m =" prefix: 5 kg on 30 deg smooth incline
    en_phys_req = CustomLectureRequest(
        question_text="A 5 kg block slides down a 30 deg smooth inclined plane with g = 10 m/s^2. Find acceleration.",
        language="en",
    )
    en_phys_facts, _ = await compute_verified_fact_sheet(en_phys_req)
    assert en_phys_facts.sympy_verified is True
    assert en_phys_facts.computed_values["mass_kg"] == 5.0
    assert en_phys_facts.computed_values["acceleration_m_s2"]["exact"] == "5"

    # 4) Mixed parallel-then-series circuit: R1=6, R2=3 parallel, then R3=4 series, E=14V, r=1 -> I=2A
    mix_req = CustomLectureRequest(
        question_text="电源 E = 14 V，内阻 r = 1 Ω，R1 = 6 Ω 与 R2 = 3 Ω 并联后再与 R3 = 4 Ω 串联，求总电流。",
    )
    mix_facts, _ = await compute_verified_fact_sheet(mix_req)
    assert mix_facts.sympy_verified is True
    assert mix_facts.computed_values["R_ext_ohm"]["exact"] == "6"
    assert mix_facts.computed_values["I_total_A"]["exact"] == "2"

    # 5) Wrong question with ONLY wrong_question_id (minimal payload boundary)
    compiler = CustomLectureCompiler(llm_client_factory=lambda: None)
    wq_resp = await compiler.compile(
        CustomLectureRequest(source_kind="wrong_question", wrong_question_id="wq_only_99")
    )
    assert wq_resp.total_frames == 4
    assert wq_resp.custom_meta.closure_seed.wrong_question_id == "wq_only_99"
    assert wq_resp.custom_meta.verified_facts.sympy_verified is False
