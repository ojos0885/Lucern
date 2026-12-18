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
)
from deeptutor.api.routers.custom_lecture import (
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
    app.include_router(custom_lecture_router, prefix="/api/whiteboard")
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


@pytest.mark.asyncio
async def test_adversarial_physics_honesty_units_radicals_and_mixed_circuits() -> None:
    """Prevent false SymPy-verified hallucinations on radical mu, SI units, unknown friction, and mixed circuits."""
    # 1) Radical & LaTeX friction coefficient μ = √3/6 on 30° incline -> f = 5 N, a = 5/2 m/s² (NEVER a = 5!)
    for stem in (
        "质量 m = 2 kg 的物块置于倾角 30° 的粗糙斜面上，动摩擦因数 μ = √3/6，取 g = 10 m/s²，求加速度。",
        r"质量 m = 2 kg 的物块置于倾角 30° 的粗糙斜面上，动摩擦因数 $\mu = \frac{\sqrt{3}}{6}$，取 g = 10 m/s^2，求加速度。",
    ):
        facts, _ = await compute_verified_fact_sheet(CustomLectureRequest(question_text=stem, subject_hint="h_phys"))
        assert facts.sympy_verified is True
        assert facts.computed_values["friction_force_N"]["exact"] == "5"
        assert facts.computed_values["acceleration_m_s2"]["exact"] == "5/2"

    # 2) Uniform sliding down 30° rough incline -> μ = tan(30°) = sqrt(3)/3, a = 0
    uni_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="质量 m = 2 kg 的物块在倾角 30° 的粗糙斜面上匀速下滑，求动摩擦因数 μ。", subject_hint="h_phys")
    )
    assert uni_facts.sympy_verified is True
    assert uni_facts.computed_values["uniform_sliding"] is True
    assert uni_facts.computed_values["mu_exact"]["exact"] == "sqrt(3)/3"
    assert uni_facts.computed_values["acceleration_m_s2"]["exact"] == "0"

    # 3) Rough incline with missing μ OR external pulling force F -> MUST stay honestly unverified (NEVER fabricate μ=0!)
    for dishonest_trap in (
        "质量 m = 2 kg 的物块在倾角 30° 的粗糙斜面上加速下滑，加速度为 2 m/s^2，求动摩擦因数。",
        "质量 m = 2 kg 的物块置于倾角 30° 光滑斜面上，用平行斜面向上的拉力 F = 15 N 拉动，求加速度。",
    ):
        trap_facts, _ = await compute_verified_fact_sheet(CustomLectureRequest(question_text=dishonest_trap, subject_hint="h_phys"))
        assert trap_facts.sympy_verified is False
        assert trap_facts.verification_mode == "conceptual"

    # 4) Grams (500 g -> 0.5 kg) and g = 9.8 m/s^2 + kinematics no ASCII BEL (\x07) in English markdown
    gram_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="质量 m = 500 g 的小滑块沿倾角 30° 光滑斜面下滑，g = 10 m/s^2，求重力分力。")
    )
    assert gram_facts.sympy_verified is True
    assert math.isclose(gram_facts.computed_values["mass_kg"], 0.5, rel_tol=1e-6)
    assert gram_facts.computed_values["parallel_component_N"]["exact"] == "5/2"

    g98_resp = await CustomLectureCompiler(llm_client_factory=lambda: None).compile(
        CustomLectureRequest(
            question_text="A 2 kg block slides down a smooth 30° incline of length L = 5 m (use 9.8 m/s^2). Find acceleration.",
            language="en",
        )
    )
    assert g98_resp.custom_meta.verified_facts.sympy_verified is True
    assert g98_resp.custom_meta.verified_facts.computed_values["acceleration_m_s2"]["exact"] == "49/10"
    all_en_md = "\n".join(b.markdown for f in g98_resp.frames for b in f.blocks if b.kind == "board_markdown")
    assert "\x07" not in all_en_md
    assert r"\approx" in all_en_md

    # 5) kΩ SI unit scaling: R1 = 2 kΩ, R2 = 4 kΩ in series -> R_ext = 6000 Ω, I = 1/500 A
    kohm_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="电源 E = 12 V，内阻 r = 0 Ω，电阻 R1 = 2 kΩ 与 R2 = 4 kΩ 串联，求电流。")
    )
    assert kohm_facts.sympy_verified is True
    assert kohm_facts.computed_values["R_ext_ohm"]["exact"] == "6000"
    assert kohm_facts.computed_values["I_total_A"]["exact"] == "1/500"

    # 6) Series-then-parallel ((R1+R2)||R3) AND R1 + (R2||R3) AND ambiguous 4-resistor honesty
    sp_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="电源 E = 12 V，内阻 r = 0 Ω，R1 = 2 Ω 与 R2 = 4 Ω 串联后再与 R3 = 3 Ω 并联，求总电流。")
    )
    assert sp_facts.sympy_verified is True
    assert sp_facts.computed_values["R_ext_ohm"]["exact"] == "2"
    assert sp_facts.computed_values["I_total_A"]["exact"] == "6"

    r1s_r23p_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="电源 E = 14 V，内阻 r = 1 Ω，R1 = 4 Ω 与并联的 R2 = 6 Ω、R3 = 3 Ω 串联，求总电流。")
    )
    assert r1s_r23p_facts.sympy_verified is True
    assert r1s_r23p_facts.computed_values["R_ext_ohm"]["exact"] == "6"
    assert r1s_r23p_facts.computed_values["I_total_A"]["exact"] == "2"

    amb_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="电源 E = 12 V，R1 = 2 Ω，R2 = 3 Ω，R3 = 4 Ω，R4 = 6 Ω 混联（含串联和并联），求总电流。")
    )
    assert amb_facts.sympy_verified is False
    assert amb_facts.verification_mode == "conceptual"


@pytest.mark.asyncio
async def test_adversarial_calculus_integrals_unicode_systems_and_zero_500_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cover parenthesized integrands, Unicode superscripts/H⁺, y=... systems, fractions in matrices, and router zero-500."""
    # 1) Parenthesized integrands: \sin(x) and (x+1)(x-1) must NOT lose parentheses
    sin_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"计算定积分 $\int_{0}^{\pi} \sin(x)\,dx$")
    )
    assert sin_facts.sympy_verified is True
    assert sin_facts.computed_values["definite_value"] == "2"

    prod_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"计算定积分 $\int_{0}^{2} (x+1)(x-1)\,dx$")
    )
    assert prod_facts.sympy_verified is True
    assert prod_facts.computed_values["definite_value"] == "2/3"

    # 2) Divergent integral honestly unverified (no inf ast.literal_eval crash)
    div_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"计算 $\int_{0}^{1} \frac{1}{x}\,dx$")
    )
    assert div_facts.sympy_verified is False
    assert div_facts.verification_mode == "unverified_error"

    # 3) 2-variable system containing `y = 2x + 1` MUST solve system, NOT get hijacked by calculus!
    sys_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="解方程组：y = 2x + 1，3x - y = 4")
    )
    assert sys_facts.sympy_verified is True
    assert sys_facts.solver_domain == "algebra"
    assert sys_facts.computed_values["solutions"][0]["x"] == "5"
    assert sys_facts.computed_values["solutions"][0]["y"] == "11"

    # 4) Unicode H⁺ / negative superscripts 10⁻³ and x⁻² + \(...\) delimiters + fractional LaTeX matrix
    ph_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="已知某稀盐酸溶液中 c(H⁺) = 10⁻³ mol/L，求溶液的 pH。", subject_hint="h_chem")
    )
    assert ph_facts.sympy_verified is True
    assert ph_facts.computed_values["pH"] == "3"

    neg_eq_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="求解 x⁻² = 4")
    )
    assert neg_eq_facts.sympy_verified is True
    assert {r["exact"] for r in neg_eq_facts.computed_values["roots"]} == {"-1/2", "1/2"}

    paren_calc, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"求函数 \(f(x) = \sin(x)\) 在闭区间 $[0, \pi]$ 上的最大值")
    )
    assert paren_calc.sympy_verified is True
    assert paren_calc.computed_values["global_max"]["y"] == "1"
    assert paren_calc.computed_values["global_min"]["y"] == "0"

    mat_frac, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"求矩阵 $\begin{pmatrix} 1/2 & 1 \\ 0 & 2 \end{pmatrix}$ 的特征值")
    )
    assert mat_frac.sympy_verified is True
    assert mat_frac.computed_values["determinant"] == "1"
    assert {e["value"] for e in mat_frac.computed_values["eigenvalues"]} == {"1/2", "2"}

    # 5) Multi-part calculus question preserves tangent slope eval_point in summary
    mp_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="(1) 已知 f(x) = x^3 - 3x，求 f(x) 的极值；(2) 求曲线在 x = 2 处的切线斜率。")
    )
    assert mp_facts.sympy_verified is True
    assert mp_facts.computed_values["eval_point"]["slope"] == "9"
    assert "9" in mp_facts.verification_summary

    # 6) Sandbox OSError + unexpected router exception -> zero 500 & unbroken SSE fallback
    import deeptutor.learning.custom_lecture_compiler as compiler_mod

    async def _boom_sandbox(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("subprocess spawn failed")

    monkeypatch.setattr(compiler_mod, "run_ephemeral_sympy_worker_async", _boom_sandbox)
    err_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="解方程 x^2 - 9 = 0")
    )
    assert err_facts.sympy_verified is False
    assert err_facts.verification_mode == "unverified_error"

    class _ExplodingCompiler(CustomLectureCompiler):
        async def compile(self, req: CustomLectureRequest) -> CustomLectureResponse:
            raise RuntimeError("unexpected sync boom")

        async def stream(self, req: CustomLectureRequest) -> Any:
            yield {"event": "verified_facts", "data": err_facts.model_dump()}
            raise RuntimeError("unexpected mid-stream boom")

    client = _build_test_app(_ExplodingCompiler(llm_client_factory=lambda: None))
    sync_res = client.post(
        "/api/whiteboard/custom-lecture",
        json={"source_kind": "free_question", "question_text": "什么是牛顿第一定律？"},
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["custom_meta"]["degraded"] is True
    assert sync_res.json()["custom_meta"]["degraded_reason"] == "compiler_error"

    sse_res = client.post(
        "/api/whiteboard/custom-lecture/stream",
        json={"source_kind": "free_question", "question_text": "什么是牛顿第一定律？", "pace_mode": "fast_45s"},
    )
    assert sse_res.status_code == 200
    ev_list = _parse_sse_stream(sse_res.text)
    ev_names = [name for name, _ in ev_list]
    assert ev_names[0] == "verified_facts"
    assert ev_names[1] == "degraded"
    assert ev_names[-1] == "done"
    assert ev_names.count("frame_ready") == 3


@pytest.mark.asyncio
async def test_real_llm_client_reasoning_effort_floor_and_keypool_no_typeerror(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real LLMClient MUST NOT crash factory.complete_with_config with TypeError on reasoning_effort."""
    from deeptutor.services.llm import factory as llm_factory
    from deeptutor.services.llm.client import LLMClient
    from deeptutor.services.llm.config import LLMConfig

    captured_configs: list[LLMConfig] = []
    valid_json = json.dumps(
        {
            "title": "一元二次方程精讲",
            "feynman_intuition": "先化标准式再因式分解求根。",
            "frames": [
                {
                    "frame_index": 1,
                    "lesson_phase": "p1_hook",
                    "keypoint": "识别方程",
                    "board_markdown": "原方程 $x^2 - 4 = 0$。",
                    "spoken_narration": "先观察这是一个平方差结构。",
                },
                {
                    "frame_index": 2,
                    "lesson_phase": "p2_build",
                    "keypoint": "因式分解",
                    "board_markdown": "$(x - 2)(x + 2) = 0$，得 $x = -2$ 或 $x = 2$。",
                    "spoken_narration": "分解因式即可读出两个精确根。",
                },
                {
                    "frame_index": 3,
                    "lesson_phase": "p3_l0_demo",
                    "keypoint": "检验结论",
                    "board_markdown": "代回检验 $x = \\pm 2$ 均成立。",
                    "spoken_narration": "记住平方差公式的对称解。",
                },
            ],
        },
        ensure_ascii=False,
    )

    async def _fake_complete_resolved(
        config: LLMConfig,
        _provider_spec: Any,
        **_kwargs: Any,
    ) -> str:
        captured_configs.append(config)
        return valid_json

    monkeypatch.setattr(llm_factory, "_complete_with_resolved_config", _fake_complete_resolved)

    # 1) Real LLMClient configured with reasoning_effort="low" -> MUST succeed (cloud_llm_stream) with floored "medium"
    low_cfg = LLMConfig(
        model="gpt-4o-mini",
        api_key="sk-test-real-client",
        binding="openai",
        provider_name="openai",
        reasoning_effort="low",
    )
    compiler = CustomLectureCompiler(llm_client_factory=lambda: LLMClient(config=low_cfg))
    resp = await compiler.compile(
        CustomLectureRequest(
            question_text="解方程 x^2 - 4 = 0",
            pace_mode="fast_45s",
            language="zh",
        )
    )
    assert resp.source_mode == "cloud_llm_stream"
    assert resp.custom_meta.degraded is False
    assert resp.custom_meta.reasoning_effort_applied == "medium"
    assert len(captured_configs) == 1
    assert captured_configs[0].reasoning_effort == "medium"
    # Original config MUST remain unmutated
    assert low_cfg.reasoning_effort == "low"

    # 2) Blank keypool list api_key=["", "  "] MUST fail-fast as no_llm_configured
    empty_pool_cfg = LLMConfig(
        model="gpt-4o-mini",
        api_key=["", "  "],
        binding="openai",
        provider_name="openai",
    )
    empty_resp = await CustomLectureCompiler(
        llm_client_factory=lambda: LLMClient(config=empty_pool_cfg)
    ).compile(
        CustomLectureRequest(
            question_text="解方程 x^2 - 4 = 0",
            pace_mode="fast_45s",
            language="zh",
        )
    )
    assert empty_resp.custom_meta.degraded is True
    assert empty_resp.custom_meta.degraded_reason == "no_llm_configured"


@pytest.mark.asyncio
async def test_stage1_honesty_and_latex_extraction_regressions() -> None:
    """Verify no hallucinated physics/algebra/circuit facts and full LaTeX integral/tangent/x*e^x/pH support."""
    # 1) Massless incline: computes exact a = 5 m/s^2 WITHOUT fabricating m=1 kg Newton forces!
    massless_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(
            question_text="一物块沿倾角 30° 的光滑斜面自由下滑，取 g = 10 m/s^2，求加速度。",
            subject_hint="h_phys",
        )
    )
    assert massless_facts.sympy_verified is True
    assert massless_facts.computed_values["mass_explicit"] is False
    assert massless_facts.computed_values["parallel_component_N"] is None
    assert massless_facts.computed_values["acceleration_m_s2"]["exact"] == "5"
    assert "5 N" not in massless_facts.verification_summary
    # Compile full deck to ensure massless quick-checks & charts never crash or ask for Newtons
    massless_deck = await CustomLectureCompiler(llm_client_factory=lambda: None).compile(
        CustomLectureRequest(
            question_text="一物块沿倾角 30° 的光滑斜面自由下滑，取 g = 10 m/s^2，求加速度。",
            pace_mode="socratic",
            subject_hint="h_phys",
        )
    )
    assert massless_deck.total_frames == 5
    assert all("多少牛" not in (f.quick_check.question_zh if f.quick_check else "") for f in massless_deck.frames)

    # 2) Uphill rough incline: MUST NOT stamp downhill formula as sympy_verified!
    uphill_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(
            question_text="质量 m = 2 kg 的物块以初速度 v0 = 10 m/s 沿倾角 30° 的粗糙斜面向上滑行，动摩擦因数 μ = 0.2，取 g = 10 m/s^2，求上滑加速度。",
            subject_hint="h_phys",
        )
    )
    assert uphill_facts.sympy_verified is False
    assert uphill_facts.verification_mode == "conceptual"

    # 3) Conceptual prompt mentioning `x = 3` MUST NOT falsely verify as algebra equation
    concept_x_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="当 x = 3 时，为什么牛顿第一定律依然成立？")
    )
    assert concept_x_facts.sympy_verified is False
    assert concept_x_facts.verification_mode == "conceptual"

    # 4) 2-resistor circuit with unspecified topology MUST NOT fabricate series connection
    ambig_circuit, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="闭合电路电动势 E = 12 V，已知 R1 = 6 Ω，R2 = 3 Ω，求流过电路的电流。")
    )
    assert ambig_circuit.sympy_verified is False
    assert ambig_circuit.verification_mode == "conceptual"

    # 5) Dependent linear system `x + y = 1, 2x + 2y = 2` MUST NOT crash SymPy worker with KeyError
    dep_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text="解方程组：x + y = 1，2x + 2y = 2")
    )
    assert dep_facts.sympy_verified is True
    assert dep_facts.computed_values["solutions"][0]["x"] == "1 - y"

    # 6) LaTeX integrals with \cdot and nested braces \frac{\pi}{2}
    cdot_int, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"计算定积分 $\int_{0}^{2} 3\cdot x^2\,dx$")
    )
    assert cdot_int.sympy_verified is True
    assert cdot_int.computed_values["definite_value"] == "8"

    frac_bound_int, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"计算定积分 $\int_{0}^{\frac{\pi}{2}} \sin(x)\,dx$")
    )
    assert frac_bound_int.sympy_verified is True
    assert frac_bound_int.computed_values["definite_value"] == "1"

    # 7) LaTeX-delimited tangent evaluation point `在 $x = 2$ 处` and `f(x) = x e^x`
    tan_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"求函数 $f(x) = x^3 - 3x$ 在 $x = 2$ 处的切线斜率")
    )
    assert tan_facts.sympy_verified is True
    assert tan_facts.computed_values["eval_point"]["slope"] == "9"

    xex_facts, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"求函数 $f(x) = x e^x$ 的极值点")
    )
    assert xex_facts.sympy_verified is True
    assert xex_facts.computed_values["critical_points"][0]["x"] == "-1"
    assert xex_facts.computed_values["critical_points"][0]["nature"] == "local_min"

    # 8) LaTeX chemistry pH: $c(\text{H}^+) = 10^{-3}\text{ mol/L}$
    tex_ph, _ = await compute_verified_fact_sheet(
        CustomLectureRequest(question_text=r"已知溶液中 $c(\text{H}^+) = 10^{-3}\text{ mol/L}$，求 pH。", subject_hint="h_chem")
    )
    assert tex_ph.sympy_verified is True
    assert tex_ph.computed_values["pH"] == "3"
