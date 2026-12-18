"""Integration & adversarial P0/P1 regression tests for Lucern v1.3.5 Boost #6A/#6B/#6C merge."""

from __future__ import annotations

import time
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.local_origin_guard import build_clipper_aware_cors_middleware
from deeptutor.api.routers import custom_lecture, numeric_curve
from deeptutor.api.routers import voice as voice_router
from deeptutor.capabilities.audio_overview.audio_stitch import make_silence_pcm16
from deeptutor.learning.custom_lecture_compiler import (
    CustomLectureCompiler,
    CustomLectureRequest,
    _has_configured_llm_credentials,
    compute_verified_fact_sheet,
)
from deeptutor.services.config import provider_runtime
from deeptutor.services.lab.numeric_curve_plotter import (
    NumericCurveError,
    plot_numeric_curves_async,
)
from deeptutor.services.practice.lecture_closure import build_ten_subject_verification_summary
from deeptutor.services.practice.stem_verifiers.protocol import StemVerifyResult

# ---------------------------------------------------------------------------
# Boost #6A P0/P1 Regressions
# ---------------------------------------------------------------------------


def test_p0_6a_cors_exposes_cue_duration_headers_and_p1_non_ascii_cue_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cross-origin browser requests must see X-Lucern-Cue-Duration-Ms and non-ASCII cue_id must not 500."""
    from deeptutor.api import main as api_main

    # Verify main.py exposes all 6 cue headers on its real CORS middleware configuration
    cors_mw = next(
        (m for m in api_main.app.user_middleware if "expose_headers" in (m.kwargs or {})),
        None,
    )
    assert cors_mw is not None
    exposed = set(cors_mw.kwargs["expose_headers"])
    required_headers = {
        "X-Lucern-Cue-Duration-Ms",
        "X-Lucern-Cue-Id",
        "X-Lucern-Duration-Source",
        "X-Lucern-Provider",
        "X-Lucern-TTS-Tier",
        "X-Lucern-Pace-Mode",
    }
    assert required_headers.issubset(exposed)

    app = FastAPI()
    app.add_middleware(
        build_clipper_aware_cors_middleware(),
        allow_origins=["http://localhost:3782"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=list(cors_mw.kwargs["expose_headers"]),
    )
    app.include_router(voice_router.router, prefix="/api/voice")

    pcm_24k = make_silence_pcm16(1800)

    async def fake_synth(text: str, *, voice=None, response_format=None, language=None):
        return pcm_24k, "audio/pcm;rate=24000;channels=1"

    monkeypatch.setattr(voice_router, "synthesize_speech", fake_synth)
    monkeypatch.setattr(
        provider_runtime,
        "resolve_tts_runtime_config",
        lambda **_: SimpleNamespace(provider_name="local_onnx", base_url=""),
    )

    client = TestClient(app)
    resp = client.post(
        "/api/voice/tts/cue",
        headers={"Origin": "http://localhost:3782"},
        json={
            "cue_id": "步骤1",
            "text": "观察函数图像的变化趋势。",
            "language": "zh",
            "pace_mode": "standard",
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["X-Lucern-Cue-Duration-Ms"] == "1800"
    assert resp.headers["X-Lucern-Cue-Id"].isascii()
    assert len(resp.headers["X-Lucern-Cue-Id"]) > 0
    expose_hdr = resp.headers.get("access-control-expose-headers", "")
    assert "X-Lucern-Cue-Duration-Ms" in expose_hdr


# ---------------------------------------------------------------------------
# Boost #6B P1 Regressions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_p1_6b_physics_honesty_guards_refuse_misparsed_circuits_and_incline_v0() -> None:
    """Ambiguous circuits and nonzero-v0 inclines must never stamp sympy_verified=True."""
    ambiguous_prompts = [
        "电源 E = 12V，两个电阻 R1 = R2 = 6Ω 串联，求总电流。",
        "两个电阻 R = 6Ω 并联，电源电压 U = 12V，求干路电流。",
        "R1 = 4Ω, R2 = 6Ω 串联，R1 两端电压 U = 4V，求电动势 E。",
        "质量 m = 2kg 的滑块以初速度 v0 = 4 m/s 沿倾角 30° 粗糙斜面下滑，mu = 0.2，斜面长 L = 5m，求到底端速度。",
    ]
    for prompt in ambiguous_prompts:
        facts, _ = await compute_verified_fact_sheet(
            CustomLectureRequest(source_kind="free_question", question_text=prompt, language="zh")
        )
        assert facts.sympy_verified is False, f"Should not falsely verify: {prompt}"


@pytest.mark.asyncio
async def test_p1_6b_non_x_calculus_variable_propagates_to_quick_check_and_board() -> None:
    """f(t) = t^3 - 3t must ask for f'(t) instead of hardcoding f'(x)."""
    compiler = CustomLectureCompiler(llm_client_factory=lambda: None)
    resp = await compiler.compile(
        CustomLectureRequest(
            source_kind="free_question",
            question_text="求函数 f(t) = t^3 - 3t 的导数和极值点",
            pace_mode="socratic",
            language="zh",
        )
    )
    facts = resp.custom_meta.verified_facts
    assert facts.sympy_verified is True
    assert facts.computed_values.get("variable") == "t"

    qcs = [f.quick_check for f in resp.frames if f.quick_check is not None]
    assert qcs, "Expected quick check in socratic mode"
    assert any("f'(t)" in qc.question_zh for qc in qcs)
    assert not any("f'(x)" in qc.question_zh for qc in qcs)


def test_p1_6b_local_llm_credentials_accept_lm_studio_lemonade_and_provider_name() -> None:
    """Keyless local LLM configs must not falsely degrade to no_llm_configured."""
    for cfg in (
        SimpleNamespace(binding="lm_studio", provider_name="lm_studio", api_key=""),
        SimpleNamespace(binding="lemonade", provider_name="lemonade", api_key=""),
        SimpleNamespace(binding="openai", provider_name="ollama", api_key=""),
        SimpleNamespace(binding="openai", provider_name="lm_studio", api_key=""),
    ):
        fake_client = SimpleNamespace(config=cfg)
        assert _has_configured_llm_credentials(fake_client) is True


# ---------------------------------------------------------------------------
# Boost #6C P0/P1 Regressions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_p0_6c_high_frequency_quadrature_dos_stays_under_budget() -> None:
    """Adversarial 4-curve high-frequency oscillation must never freeze host CPU for >2.5s."""
    pad = "+0*sin(x)" * 6
    exprs = [
        f"sin(100000*x){pad}",
        f"cos(100000*x){pad}",
        f"sin(99999*x){pad}",
        f"cos(99999*x){pad}",
    ]
    t0 = time.perf_counter()
    res = await plot_numeric_curves_async(
        exprs,
        x_range=[-4.0, 4.0],
        shaded_area=[-4.0, 4.0],
        sample_count=240,
    )
    elapsed_s = time.perf_counter() - t0
    assert elapsed_s < 2.5, f"Host post-processing exceeded safe budget: {elapsed_s:.2f}s"
    assert res["verification_meta"]["exact_landmarks"]["integral"] is None


@pytest.mark.asyncio
async def test_p1_6c_no_underflow_false_zeros_no_starvation_power_guard_and_empty_domain() -> None:
    """Verify exp(-20*x) 0 zeros, multi-curve zero fairness, tiny-float power bomb block, and empty-domain honesty."""
    exp_res = await plot_numeric_curves_async(["exp(-20*x)"], x_range=[0.0, 10.0], sample_count=180)
    assert exp_res["verification_meta"]["exact_landmarks"]["zeros"] == []

    pair_res = await plot_numeric_curves_async(["sin(50*x)", "x - 1"], x_range=[-4.0, 4.0], sample_count=240)
    c2_zeros = [
        z for z in pair_res["verification_meta"]["exact_landmarks"]["zeros"] if z["curve_id"] == "c2"
    ]
    assert any(abs(z["x"] - 1.0) < 1e-6 for z in c2_zeros)

    with pytest.raises(NumericCurveError) as exc_info:
        await plot_numeric_curves_async(["(1e-308)**(-25) + x"], x_range=[-2.0, 2.0])
    assert exc_info.value.status_code == 400

    empty_res = await plot_numeric_curves_async(["sqrt(-1 - x**2)"], x_range=[-2.0, 2.0])
    assert empty_res["curves"] == []
    assert empty_res["verification_meta"]["sympy_verified"] is False


def test_p1_6c_split_routers_and_chinese_copy_cleanliness() -> None:
    """Split lab_router + closure_router mount cleanly and never leak internal English module names in zh."""
    app = FastAPI()
    app.include_router(numeric_curve.lab_router, prefix="/api/lab")
    app.include_router(numeric_curve.closure_router, prefix="/api/whiteboard")
    app.include_router(custom_lecture.router, prefix="/api/whiteboard")
    client = TestClient(app)

    resp = client.post(
        "/api/lab/numeric-curve",
        json={"expressions": ["x**2 - 1"], "x_range": [-3.0, 3.0], "language": "zh"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    summary = body["verification_summary"]
    steps_blob = " ".join(f"{s['title']} {s['detail']} {s['result']}" for s in summary["steps"])
    assert "pure_math_sandbox" not in steps_blob
    assert "PASS" not in steps_blob
    assert "VERIFIED" not in steps_blob
    assert "pts" not in steps_blob

    stem_summary = build_ten_subject_verification_summary(
        "h_phys",
        stem_result=StemVerifyResult(passed=True, tier="stem_physics", details={"expected": "12", "unit": "N"}),
        language="zh",
    )
    labels = {q["label"] for q in stem_summary["verified_quantities"]}
    assert "期望值" in labels
    assert "expected" not in labels


@pytest.mark.asyncio
async def test_live_probe_regressions_token_budget_katex_power_and_fraction_linear() -> None:
    """Regressions uncovered by real-API v1.3.5 theater probes:
    1) Reasoning models need >=7000 max_tokens for standard/socratic decks and >=4000 for fast_45s.
    2) Algebraic Unicode powers like `2(3a²b+a-b)-3(2a²b-a+b)-5b` stay in one `$...$` span.
    3) Fractional/bracket linear equations get a SymPy-verified linear variant, while quadratics stay guarded.
    """
    from deeptutor.learning.whiteboard_compiler import _normalize_board_katex
    from deeptutor.services.practice.lecture_closure import _try_sympy_linear_perturbation

    captured_caps: list[int] = []

    class _CapClient:
        config = SimpleNamespace(
            api_key="sk-test",
            model="deepseek-ai/DeepSeek-V4.1-Flash",
            binding="openai",
            base_url="http://127.0.0.1:18765/v1",
            reasoning_effort="low",
        )

        async def complete_messages(self, messages, **kwargs):
            captured_caps.append(int(kwargs["max_tokens"]))
            return "{}"

    compiler = CustomLectureCompiler(llm_client_factory=lambda: _CapClient())
    await compiler.compile(CustomLectureRequest(question_text="求函数 f(x)=x^3-3x 的极值", pace_mode="standard"))
    await compiler.compile(CustomLectureRequest(question_text="求函数 f(x)=x^3-3x 的极值", pace_mode="fast_45s"))
    assert captured_caps == [7000, 4000]

    norm = _normalize_board_katex("已知 a-2b=3，求代数式 2(3a²b+a-b)-3(2a²b-a+b)-5b 的值。")
    assert "$2(3a^2b+a-b)-3(2a^2b-a+b)-5b$" in norm
    assert "$2(3a^2b$" not in norm

    frac_var = _try_sympy_linear_perturbation(
        "解方程：(x+4)/2 - (2x-1)/3 = 1",
        "x=8",
        subject_id="j_math",
        seed_key="frac_linear_probe",
        language="zh",
    )
    assert frac_var is not None
    assert frac_var["generator_mode"] == "deterministic_sympy_perturbation"
    assert "(x+4)/2 - (2x-1)/3 =" in frac_var["question"]
    assert frac_var["expected_answer"] != "8"
    assert "-1x" not in frac_var["explanation"] and "1x" not in frac_var["explanation"]

    quad_var = _try_sympy_linear_perturbation(
        "解一元二次方程 x^2 - 5x + 6 = 0",
        "x=2,3",
        subject_id="j_math",
        seed_key="quad_guard_probe",
        language="zh",
    )
    assert quad_var is None
