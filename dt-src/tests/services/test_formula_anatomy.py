"""Comprehensive tests for Boost #1: SymPy Interactive Formula Anatomy Card."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers.formula_anatomy import router as formula_anatomy_router
from deeptutor.services.formula_anatomy.cross_page_locator import (
    locate_formula_origins_in_material,
    locate_formula_origins_in_units,
)
from deeptutor.services.formula_anatomy.schemas import FormulaAnatomyRequest
from deeptutor.services.formula_anatomy.service import (
    analyze_formula_anatomy,
    clear_formula_anatomy_cache,
)
from deeptutor.services.formula_anatomy.sympy_sandbox import (
    validate_formula_ast,
    verify_formula_with_sympy,
)
from deeptutor.services.formula_anatomy.tokenizer import (
    extract_formula_tokens,
    normalize_formula_latex,
)
from deeptutor.services.settings.cognitive_profile import (
    LearningWorldviewPrefs,
    UnifiedLearningProfile,
    save_account_learning_profile,
)


@pytest.fixture(autouse=True)
def _reset_formula_cache():
    clear_formula_anatomy_cache()
    yield
    clear_formula_anatomy_cache()


def test_no_top_level_sympy_import_in_formula_anatomy_package():
    """Cold-start invariant: SymPy must ONLY load inside the isolated subprocess."""
    pkg_dir = Path(__file__).resolve().parents[2] / "deeptutor" / "services" / "formula_anatomy"
    for py_file in sorted(pkg_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] != "sympy", f"Forbidden import sympy in {py_file.name}"
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").split(".")[0]
                assert mod != "sympy", f"Forbidden from sympy import in {py_file.name}"


def test_tokenizer_extracts_compound_tokens_with_exact_spans():
    latex = normalize_formula_latex(r"$$\nabla f + \lambda \sigma = \int_a^b f(x)\,dx$$")
    tokens = extract_formula_tokens(latex, locale="zh")
    tok_map = {t.token_latex: t for t in tokens}

    assert r"\nabla f" in tok_map
    assert r"\lambda" in tok_map
    assert r"\sigma" in tok_map
    assert r"\int_a^b" in tok_map

    # Verify every reported span slices back to the exact token in normalized_latex
    for item in tokens:
        assert item.match_spans, f"Missing spans for {item.token_latex}"
        for span in item.match_spans:
            assert latex[span.start : span.end].strip() == item.token_latex
        assert item.intuition
        assert item.dimension_or_scope
        assert item.common_misconception


def test_sympy_ast_whitelist_rejects_malicious_payloads():
    for evil in [
        "__import__('os').system('echo pwn')",
        "eval('1+1')",
        "open('/etc/passwd')",
        "lambda x: x",
        "2**(2**(2**10))",
        "x**999",
    ]:
        ok, _reason = validate_formula_ast(evil)
        assert not ok, f"AST whitelist failed to reject: {evil}"


def test_sympy_verifies_identities_calculus_and_flags_contradictions():
    # 1. Trig identity
    ver_trig, steps_trig = verify_formula_with_sympy(r"\sin^2 x + \cos^2 x = 1", locale="zh")
    assert ver_trig.sympy_verified is True
    assert ver_trig.status == "verified"
    assert any(c.kind == "identity" and c.passed for c in ver_trig.checks)
    assert len(steps_trig) >= 2

    # 2. Euler's identity
    ver_euler, _ = verify_formula_with_sympy(r"e^{i\pi} + 1 = 0", locale="en")
    assert ver_euler.sympy_verified is True
    assert ver_euler.status == "verified"

    # 3. Concrete definite integral
    ver_int, _ = verify_formula_with_sympy(r"\int_0^1 x^2 \, dx = \frac{1}{3}", locale="zh")
    assert ver_int.sympy_verified is True
    assert ver_int.status == "verified"

    # 4. Contradictory equation flagged!
    ver_bad, _ = verify_formula_with_sympy(r"\sin^2 x + \cos^2 x = 2", locale="zh")
    assert ver_bad.sympy_verified is False
    assert ver_bad.status == "flagged"
    assert any(c.kind == "identity" and not c.passed for c in ver_bad.checks)


def test_sympy_checks_si_dimensions_for_physics_laws():
    ver_ok, _ = verify_formula_with_sympy(r"F = m a", locale="zh")
    assert ver_ok.sympy_verified is True
    assert any(c.kind == "dimensional" and c.passed for c in ver_ok.checks)

    # Dimensionally wrong law: F = m * c (momentum, not force!)
    ver_wrong_dim, _ = verify_formula_with_sympy(r"F = m c", locale="zh")
    assert ver_wrong_dim.sympy_verified is False
    assert ver_wrong_dim.status == "flagged"
    assert any(c.kind == "dimensional" and not c.passed for c in ver_wrong_dim.checks)


def test_sympy_degrades_gracefully_on_subprocess_failure_or_unparseable_input():
    # Abstract operator equation degrades cleanly without raising
    ver_abs, steps_abs = verify_formula_with_sympy(r"\nabla \cdot \mathbf{E} = \frac{\rho}{\varepsilon_0}", locale="zh")
    assert ver_abs.status in ("verified", "partial")
    assert len(steps_abs) >= 1

    # Simulated subprocess timeout/crash degrades cleanly
    with patch(
        "deeptutor.services.formula_anatomy.sympy_sandbox._run_isolated_sympy",
        return_value=None,
    ):
        ver_timeout, steps_timeout = verify_formula_with_sympy(r"E = m c^2", locale="en")
        assert ver_timeout.sympy_verified is False
        assert ver_timeout.status == "degraded"
        assert len(steps_timeout) >= 1


def test_zero_llm_cross_page_symbol_origin_locator(tmp_path: Path):
    units = [
        (2, "In Chapter 1, we introduce the spread parameter $\\sigma$ representing standard deviation."),
        (5, "Recall where $\\lambda$ denotes the Lagrange multiplier for the constraint."),
        (12, "Combining $\\nabla f = \\lambda \\nabla g$ with noise variance $\\sigma^2$ gives the optimum."),
    ]
    tokens = extract_formula_tokens(r"\nabla f = \lambda \nabla g + \sigma^2", locale="zh")
    origins = locate_formula_origins_in_units(units, tokens, current_page=12)

    by_plain = {o.plain_symbol: o for o in origins}
    assert "σ" in by_plain
    assert by_plain["σ"].first_page == 2
    assert "λ" in by_plain
    assert by_plain["λ"].first_page == 5
    assert by_plain["λ"].source == "glossary"
    assert by_plain["λ"].snippet

    # Test full ReadingStore on-disk read-only scan + invalid/traversal ID guard
    mat_id = "0123456789abcdef"
    mat_dir = tmp_path / mat_id
    (mat_dir / "units").mkdir(parents=True)
    (mat_dir / "manifest.json").write_text(
        json.dumps(
            {
                "material_id": mat_id,
                "content_id": mat_id,
                "title": "Calc Notes",
                "filename": "calc.pdf",
                "media_type": "application/pdf",
                "unit": "page",
                "unit_count": 3,
                "revision": 1,
                "size_bytes": 100,
                "created_at": 1.0,
            }
        ),
        encoding="utf-8",
    )
    (mat_dir / "units" / "0001.txt").write_text("Intro text.", encoding="utf-8")
    (mat_dir / "units" / "0002.txt").write_text(
        "其中 $\\lambda$ 表示特征值缩放倍数，决定了主轴拉伸比例。",
        encoding="utf-8",
    )
    (mat_dir / "units" / "0003.txt").write_text(
        "Equation on page 3: $\\mathbf{A}\\mathbf{v} = \\lambda \\mathbf{v}$.",
        encoding="utf-8",
    )

    disk_tokens = extract_formula_tokens(r"\mathbf{A}\mathbf{v} = \lambda \mathbf{v}", locale="zh")
    disk_origins = locate_formula_origins_in_material(
        mat_id,
        disk_tokens,
        current_page=3,
        reading_root=tmp_path,
    )
    assert any(o.plain_symbol == "λ" and o.first_page == 2 for o in disk_origins)

    # Path traversal or unknown material_id must safely return [] without raising
    assert locate_formula_origins_in_material("../etc/passwd", disk_tokens, reading_root=tmp_path) == []
    assert locate_formula_origins_in_material("ffffffffffffffff", disk_tokens, reading_root=tmp_path) == []


@pytest.mark.asyncio
async def test_no_key_offline_degradation_and_cache_hit(tmp_path: Path):
    # Configure no-LLM environment & default profile
    with patch(
        "deeptutor.services.formula_anatomy.service._has_configured_llm",
        return_value=False,
    ):
        req = FormulaAnatomyRequest(latex=r"$$E = m c^2$$", locale="zh")
        resp1 = await analyze_formula_anatomy(req, settings_dir=tmp_path)
        assert resp1.source_mode == "sympy_offline"
        assert resp1.degraded_reason == "no_llm_configured"
        assert resp1.sympy_verified is True
        assert resp1.cache_hit is False
        assert resp1.normalized_latex == r"E = m c^2"
        assert len(resp1.symbols) >= 3
        assert len(resp1.derivation_steps) >= 2
        assert resp1.quadrants.essence
        assert resp1.quadrants.preconditions_and_counterexample

        # Second call hits backend LRU cache instantaneously
        resp2 = await analyze_formula_anatomy(req, settings_dir=tmp_path)
        assert resp2.cache_hit is True
        assert resp2.latency_ms < 50.0
        assert resp2.normalized_latex == resp1.normalized_latex


@pytest.mark.asyncio
async def test_analogy_gate_respects_worldview_and_pure_math_switch(tmp_path: Path):
    # User configured familiar domain "game_systems" with analogy_strength="auto"
    save_account_learning_profile(
        UnifiedLearningProfile(
            initialized=True,
            cognitive_band="undergrad_exam",
            learning_worldview=LearningWorldviewPrefs(
                presets=["game_systems"],
                analogy_strength="auto",
            ),
        ),
        settings_dir=tmp_path,
    )

    with patch(
        "deeptutor.services.formula_anatomy.service._has_configured_llm",
        return_value=False,
    ):
        # 1. With domain configured -> analogy quadrant active with breakdown boundary
        resp_analogy = await analyze_formula_anatomy(
            FormulaAnatomyRequest(latex=r"F = m a", locale="zh"),
            settings_dir=tmp_path,
        )
        assert resp_analogy.quadrants.analogy_or_intuition.mode == "analogy"
        assert resp_analogy.quadrants.analogy_or_intuition.domain_label != ""
        assert resp_analogy.quadrants.analogy_or_intuition.breakdown_boundary != ""

        # 2. Explicit pure_math=True -> MUST hide analogy and switch to geometric_intuition
        resp_pure = await analyze_formula_anatomy(
            FormulaAnatomyRequest(latex=r"F = m a", locale="zh", explicit_pure_math=True),
            settings_dir=tmp_path,
        )
        assert resp_pure.quadrants.analogy_or_intuition.mode == "geometric_intuition"
        assert resp_pure.quadrants.analogy_or_intuition.domain_label == ""
        assert resp_pure.quadrants.analogy_or_intuition.analogy_gate_reason == "explicit_pure_math"
        assert resp_pure.domain_signature != resp_analogy.domain_signature

        # 3. Research paper track -> strict scene silence (no analogy)
        resp_paper = await analyze_formula_anatomy(
            FormulaAnatomyRequest(latex=r"F = m a", locale="zh", material_kind="paper"),
            settings_dir=tmp_path,
        )
        assert resp_paper.quadrants.analogy_or_intuition.mode == "geometric_intuition"
        assert resp_paper.quadrants.analogy_or_intuition.domain_label == ""

    # 4. User turned analogy_strength="off" -> MUST hide analogy
    save_account_learning_profile(
        UnifiedLearningProfile(
            initialized=True,
            cognitive_band="undergrad_exam",
            learning_worldview=LearningWorldviewPrefs(
                presets=["game_systems"],
                analogy_strength="off",
            ),
        ),
        settings_dir=tmp_path,
    )
    clear_formula_anatomy_cache()
    with patch(
        "deeptutor.services.formula_anatomy.service._has_configured_llm",
        return_value=False,
    ):
        resp_off = await analyze_formula_anatomy(
            FormulaAnatomyRequest(latex=r"F = m a", locale="zh"),
            settings_dir=tmp_path,
        )
        assert resp_off.quadrants.analogy_or_intuition.mode == "geometric_intuition"
        assert resp_off.quadrants.analogy_or_intuition.domain_label == ""
        assert resp_off.quadrants.analogy_or_intuition.analogy_gate_reason == "strength_off"


@pytest.mark.asyncio
async def test_llm_enrichment_and_429_fallback(tmp_path: Path):
    mock_llm_json = json.dumps(
        {
            "title": "勾股三角恒等式",
            "essence": "单位圆上任意角度的正弦平方与余弦平方之和恒等于 $1$。",
            "quadrant2": {
                "mode": "analogy",
                "content": "单位圆上坐标点 $(x,y)$ 到原点距离恒为半径 $1$。",
                "breakdown_boundary": "仅适用于欧氏平面圆；双曲函数满足 $\\cosh^2 x - \\sinh^2 x = 1$。",
            },
            "preconditions_and_counterexample": "对任意实数乃至复数 $x$ 成立；若误写成 $\\sin x + \\cos x = 1$，在 $x=\\pi/4$ 处左端为 $\\sqrt{2} \\neq 1$。",
            "symbols": [
                {
                    "token_latex": r"\sin",
                    "display_name": "正弦函数 sin",
                    "intuition": "单位圆上的纵坐标投影。",
                    "dimension_or_scope": "无量纲，实数域取值 $[-1, 1]$。",
                    "common_misconception": "把角度直接当弧度代入。",
                }
            ],
            "derivation_steps": [
                {
                    "title": "单位圆定义",
                    "latex": r"x = \cos\theta,\; y = \sin\theta",
                    "explanation": "由单位圆参数方程给出横纵坐标。",
                    "is_key_transform": False,
                    "hint": "写出单位圆上点的坐标。",
                },
                {
                    "title": "代入勾股定理",
                    "latex": r"\cos^2\theta + \sin^2\theta = 1",
                    "explanation": "由 $x^2 + y^2 = 1$ 直接得到恒等式。",
                    "is_key_transform": True,
                    "hint": "将横纵坐标代入 $x^2+y^2=1$。",
                },
            ],
        },
        ensure_ascii=False,
    )

    # 1. LLM succeeds, but pure_math=True STILL enforces mode="geometric_intuition"
    with (
        patch("deeptutor.services.formula_anatomy.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=mock_llm_json)),
    ):
        resp = await analyze_formula_anatomy(
            FormulaAnatomyRequest(latex=r"\sin^2 x + \cos^2 x = 1", locale="zh", explicit_pure_math=True),
            settings_dir=tmp_path,
        )
        assert resp.source_mode == "llm_enriched"
        assert resp.sympy_verified is True
        assert resp.title == "勾股三角恒等式"
        assert resp.quadrants.analogy_or_intuition.mode == "geometric_intuition"
        assert resp.quadrants.analogy_or_intuition.domain_label == ""
        assert any(s.is_key_transform for s in resp.derivation_steps)

    # 2. LLM raises HTTP 429 -> cleanly falls back to SymPy offline card (no exception!)
    clear_formula_anatomy_cache()
    with (
        patch("deeptutor.services.formula_anatomy.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(side_effect=RuntimeError("HTTP 429 rate limit exceeded"))),
    ):
        resp_429 = await analyze_formula_anatomy(
            FormulaAnatomyRequest(latex=r"\sin^2 x + \cos^2 x = 1", locale="zh"),
            settings_dir=tmp_path,
        )
        assert resp_429.source_mode == "sympy_offline"
        assert resp_429.degraded_reason == "rate_limited_fallback"
        assert resp_429.sympy_verified is True


def test_formula_anatomy_router_http_contract():
    app = FastAPI()
    app.include_router(formula_anatomy_router, prefix="/api/formula-anatomy")
    client = TestClient(app)

    with patch("deeptutor.services.formula_anatomy.service._has_configured_llm", return_value=False):
        r_ok = client.post(
            "/api/formula-anatomy/analyze",
            json={"latex": r"\sin^2 x + \cos^2 x = 1", "locale": "zh"},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["sympy_verified"] is True
        assert body["source_mode"] == "sympy_offline"
        assert isinstance(body["symbols"], list) and len(body["symbols"]) >= 1

    # Strict schema validation: empty latex & extra unknown fields rejected with 422
    assert client.post("/api/formula-anatomy/analyze", json={"latex": ""}).status_code == 422
    assert (
        client.post(
            "/api/formula-anatomy/analyze",
            json={"latex": "x=1", "unexpected_field": True},
        ).status_code
        == 422
    )
