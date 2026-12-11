"""Wave E0-B unit tests for B8 (pure-SymPy step_verifier) & B11 (lecture_workbench/subtitles/service)."""
from __future__ import annotations

import base64
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from deeptutor.reading.video_subtitles import repair_subtitles_with_textbook_hotwords
from deeptutor.services.practice.step_verifier import (
    split_derivation_steps,
    verify_derivation_steps,
)
from deeptutor.video_learning.lecture_workbench import (
    _extract_json_block,
    _resolve_whisper_tier,
    format_clock,
    normalize_segments,
    transcribe_lecture_audio_chunk,
)
from deeptutor.video_learning.service import build_segments


def test_b8_multiline_rightarrow_preserves_exact_step_indices() -> None:
    steps = split_derivation_steps("Step 1: 2x + 5 = 17\nStep 2: 2x = 12 \\Rightarrow x = 6\nStep 3: x + 1 = 7")
    assert len(steps) == 3
    # Single-line chain still splits cleanly
    single = split_derivation_steps("2x + 5 = 17 => 2x = 12 => x = 6")
    assert len(single) == 3


@pytest.mark.asyncio
async def test_b8_chinese_prose_math_chained_eq_unparsed_def_int_limit_ineq_stem() -> None:
    # 1) Mixed Chinese prose + $...$ math is parsed and verified deterministically
    res_zh = await verify_derivation_steps(
        "第一步：原方程 $2x + 5 = 17$\n第二步：移项得到 $2x = 22$\n第三步：解得 $x = 11$",
        question="求解方程 $2x + 5 = 17$",
        expected_answer="6",
        language="zh",
        allow_llm=False,
    )
    assert res_zh["verification_tier"] == "deterministic_sympy"
    assert res_zh["earliest_error_step"] == 2

    # 2) Intra-step \Rightarrow error inside Step 2 preserves index 2 (not shifted to 3!)
    res_arrow = await verify_derivation_steps(
        "Step 1: 2x + 5 = 17\nStep 2: 2x = 12 \\Rightarrow x = 8\nStep 3: x = 8",
        question="Solve 2x + 5 = 17",
        expected_answer="6",
        language="en",
        allow_llm=False,
    )
    assert res_arrow["verification_tier"] == "deterministic_sympy"
    assert res_arrow["earliest_error_step"] == 2

    # 3) Chained equality with an unparsed trailing link MUST NOT be marked valid!
    res_chain = await verify_derivation_steps(
        "1. (x + 1)^2 = x^2 + 2x + 1 = some unparseable gibberish ???",
        allow_llm=False,
    )
    assert res_chain["all_valid"] is False
    assert res_chain["steps"][0]["status"] == "unverified"

    # 4) Definite integral check catches wrong value (previously skipped!)
    res_def_bad = await verify_derivation_steps(
        r"\int_0^1 x^2 dx = 1/2",
        expected_answer="1/3",
        allow_llm=False,
    )
    assert res_def_bad["verification_tier"] == "deterministic_sympy"
    assert res_def_bad["earliest_error_step"] == 1
    res_def_ok = await verify_derivation_steps(
        r"\int_0^1 x^2 dx = 1/3",
        expected_answer="1/3",
        allow_llm=False,
    )
    assert res_def_ok["all_valid"] is True

    # 5) Limit check catches wrong limit
    res_lim_bad = await verify_derivation_steps(
        r"\lim_{x \to 0} \frac{\sin(x)}{x} = 0",
        expected_answer="1",
        allow_llm=False,
    )
    assert res_lim_bad["verification_tier"] == "deterministic_sympy"
    assert res_lim_bad["earliest_error_step"] == 1

    # 6) Inequality sign-flip slip caught deterministically
    res_ineq = await verify_derivation_steps(
        "-2*x > 6\nx > -3",
        question="Solve -2*x > 6",
        allow_llm=False,
    )
    assert res_ineq["verification_tier"] == "deterministic_sympy"
    assert res_ineq["earliest_error_step"] == 2

    # 7) Step 1 stem consistency check catches misread expression
    res_stem = await verify_derivation_steps(
        "(x + 2)^2\nx^2 + 4*x + 4",
        question="Expand $(x + 1)^2$",
        expected_answer="x^2 + 2*x + 1",
        allow_llm=False,
    )
    assert res_stem["verification_tier"] == "deterministic_sympy"
    assert res_stem["earliest_error_step"] == 1

    # 8) Substitution with LaTeX spacing `\,` and `\mathrm{d}x`
    res_sub = await verify_derivation_steps(
        r"u = x^3, du = 2x^2\,\mathrm{d}x",
        allow_llm=False,
    )
    assert res_sub["verification_tier"] == "deterministic_sympy"
    assert res_sub["earliest_error_step"] == 1


def test_b11_floor_clock_rolling_caption_dedup_think_json_and_whisper_tier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Floor rounding matches frontend Math.floor() (no 1-second drift on .8s)
    assert format_clock(59.9) == "00:59"
    segs = normalize_segments(
        [
            {"start": 10.9, "end": 12.9, "text": "今天我们学习"},
            {"start": 12.1, "end": 15.8, "text": "今天我们学习贝叶斯定理"},
        ]
    )
    assert len(segs) == 1
    assert segs[0]["start"] == 10
    assert segs[0]["text"] == "今天我们学习贝叶斯定理"

    # _extract_json_block strips <think> traces
    parsed = _extract_json_block('<think>plan chapters</think>{"executive_summary": "ok"}')
    assert parsed == {"executive_summary": "ok"}

    # Hardware-adaptive whisper tier honors env override and defaults to small on CPU (not base)
    monkeypatch.delenv("LUCERN_WHISPER_MODEL", raising=False)
    monkeypatch.delenv("DEEPTUTOR_WHISPER_MODEL", raising=False)
    model_size, _dev, _comp = _resolve_whisper_tier()
    assert model_size in {"small", "large-v3-turbo"}
    monkeypatch.setenv("LUCERN_WHISPER_MODEL", "medium")
    assert _resolve_whisper_tier()[0] == "medium"

    # Word-bounded English ASR repairs + expanded Chinese STEM dictionary
    rep = repair_subtitles_with_textbook_hotwords(
        [{"start": 1.0, "end": 4.0, "text": "拉普拉斯变化和 for year transform 在此应用"}]
    )
    fixed = rep["repaired_cues"][0]["repaired_text"]
    assert "拉普拉斯变换" in fixed and "Fourier transform" in fixed

    # Slide-change boundary forces segment split in video_learning/service.py
    built = build_segments(
        [
            {"start": 0.0, "end": 5.0, "text": "Slide 1 intro"},
            {"start": 5.5, "end": 10.0, "text": "Slide 2 theorem"},
        ],
        slide_change_timestamps=[5.2],
    )
    assert len(built) == 2


@pytest.mark.asyncio
async def test_b11_local_whisper_passes_vad_filter_and_initial_prompt() -> None:
    captured_kwargs: dict = {}

    class _FakeSeg:
        start = 1.9
        end = 4.9
        text = "贝叶斯公式"

    class _FakeModel:
        def transcribe(self, path: str, **kwargs):
            captured_kwargs.update(kwargs)
            return ([_FakeSeg()], None)

    sample_b64 = base64.b64encode(b"OggS" + b"\x00" * 128).decode("ascii")
    with (
        patch("deeptutor.services.voice.transcribe_audio_cues", new=AsyncMock(side_effect=RuntimeError("off"))),
        patch("importlib.util.find_spec", return_value=MagicMock()),
        patch("deeptutor.video_learning.lecture_workbench._local_whisper", return_value=_FakeModel()),
    ):
        res = await transcribe_lecture_audio_chunk(
            sample_b64,
            start_seconds=100,
            language="zh",
            title="概率论与贝叶斯定理",
        )
    assert res["ok"] is True
    assert res["engine"] == "faster_whisper"
    assert res["segments"][0]["start"] == 101  # floor(1.9) = 1
    assert captured_kwargs.get("vad_filter") is True
    assert "概率论" in str(captured_kwargs.get("initial_prompt") or "")
