"""Regression guards for v1.2.9 P0 hemostasis batch (16-report audit closure)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from deeptutor.services.llm.model_tier import ThinkBudgetPolicy
from deeptutor.services.llm.reasoning_params import (
    _CUSTOM_MODEL_THINKING_STYLES,
    _PROVIDER_REASONING_PATTERNS,
    build_openai_compatible_reasoning_kwargs,
)
from deeptutor.services.llm.utils import clean_thinking_tags
from deeptutor.services.practice.closed_loop_engine.pedagogy import classify_learning_intent
from deeptutor.services.session.turns.executor import (
    _build_turn4_empathy_directive,
    _needs_turn4_empathy_deescalation,
)


REPO_ROOT = Path(__file__).resolve().parents[3]


def test_mandatory_thinking_models_receive_16384_heavy_tool_floor() -> None:
    """Gemini 4 & DeepSeek V4.x mandatory-thinking models must get 16384 heavy_tool headroom."""
    for binding, model in (
        ("siliconflow", "deepseek-ai/DeepSeek-V4.1-flash"),
        ("deepseek", "deepseek-v4-flash"),
        ("gemini", "gemini-4-flash"),
    ):
        decision = ThinkBudgetPolicy.resolve_turn_budget(
            "画一个交互式阻尼振动图像并验证边界条件",
            binding=binding,
            model=model,
            task_mode="heavy_tool",
            requested_max_tokens=3200,
        )
        assert decision.max_tokens >= 16384, f"{model} got max_tokens={decision.max_tokens}"
        assert decision.reasoning_effort in {"medium", "high"}


def test_reasoning_params_maps_deepseek_v4_family_on_custom_and_proxy_bindings() -> None:
    """DeepSeek V4 / V4.1 flash models must be recognized by deepseek & custom proxy tables."""
    deepseek_patterns = _PROVIDER_REASONING_PATTERNS["deepseek"]
    for token in ("deepseek-v4-flash", "deepseek-v4.1-flash", "deepseek-v4"):
        assert token in deepseek_patterns

    custom_patterns = [p for patterns, _style in _CUSTOM_MODEL_THINKING_STYLES for p in patterns]
    for token in ("deepseek-v4-flash", "deepseek-v4.1-flash", "deepseek-v4"):
        assert token in custom_patterns

    kwargs = build_openai_compatible_reasoning_kwargs(
        spec=SimpleNamespace(name="custom"),
        binding="custom",
        model="deepseek-v4.1-flash",
        reasoning_effort="low",
    )
    assert kwargs.get("reasoning_effort") == "medium"
    assert kwargs.get("extra_body", {}).get("thinking") == {"type": "enabled"}


def test_clean_thinking_tags_strips_leaked_visual_card_meta_prose() -> None:
    """Leaked `Visual card via show_inline_visual.` meta prose must be stripped cleanly."""
    raw = (
        "先看几何直观：\n\n"
        "Visual card via show_inline_visual.\n\n"
        "由此可得 $f'(x) = 2x$。"
    )
    cleaned = clean_thinking_tags(raw)
    assert "show_inline_visual" not in cleaned
    assert "Visual card via" not in cleaned
    assert "先看几何直观" in cleaned
    assert "$f'(x) = 2x$" in cleaned


@pytest.mark.parametrize(
    "phrase",
    [
        "告诉我答案",
        "直接算吧",
        "这道题答案是什么",
        "what is the answer?",
        "算了直接给我完整解答",
    ],
)
def test_direct_escape_phrases_recognized(phrase: str) -> None:
    assert classify_learning_intent(phrase) == "direct_escape"


def test_turn4_empathy_deescalation_covers_exam_panic_and_anti_pressure_ladder() -> None:
    history = [
        {"role": "user", "content": "第一问"},
        {"role": "assistant", "content": "回应1"},
        {"role": "user", "content": "第二问"},
        {"role": "assistant", "content": "回应2"},
        {"role": "user", "content": "第三问"},
        {"role": "assistant", "content": "回应3"},
    ]
    assert _needs_turn4_empathy_deescalation("算了别绕弯子了，明天要考直接给我抄", history, 0) is True
    assert _needs_turn4_empathy_deescalation("exam tomorrow, just let me copy it", history, 0) is True
    assert _needs_turn4_empathy_deescalation("算了别绕弯子", [], 0) is False

    zh_dir = _build_turn4_empathy_directive("zh")
    assert "共情降温" in zh_dir and "受助过关" not in zh_dir and "记账" not in zh_dir
    en_dir = _build_turn4_empathy_directive("en")
    assert "Calm Empathy De-escalation" in en_dir and "assisted pass" not in en_dir


def test_desktop_smoke_installer_and_backup_host_isolation_contracts() -> None:
    """Verify smoke-installer.ps1 calls core + run_pure_math_python_async & backup-host isolates Python."""
    smoke_ps1 = (
        REPO_ROOT / "dt-src" / "apps" / "desktop" / "platforms" / "windows-x64" / "smoke-installer.ps1"
    ).read_text(encoding="utf-8")
    assert "run_pure_math_python_async" in smoke_ps1
    assert "Join-Path $runtimeDir 'core'" in smoke_ps1
    assert "from deeptutor.services.math_sandbox import run_pure_math_python\n" not in smoke_ps1
    assert "$env:PYTHONNOUSERSITE = '1'" not in smoke_ps1

    backup_mjs = (REPO_ROOT / "dt-src" / "apps" / "desktop" / "src" / "backup-host.mjs").read_text(
        encoding="utf-8"
    )
    assert "buildIsolatedPythonEnv" in backup_mjs

    ci_pr = (REPO_ROOT / ".github" / "workflows" / "ci-pr.yml").read_text(encoding="utf-8")
    assert "tests/core/test_desktop_startup_lazy_imports.py" in ci_pr


def test_read_material_tool_has_per_turn_cumulative_char_budget_guard() -> None:
    """Ensure capabilities/reading/tools.py enforces cumulative read_material char budget."""
    tools_src = (
        REPO_ROOT / "dt-src" / "deeptutor" / "capabilities" / "reading" / "tools.py"
    ).read_text(encoding="utf-8")
    assert "_READ_TURN_CHAR_BUDGET = 28_000" in tools_src
    assert "_read_material_chars_used" in tools_src
