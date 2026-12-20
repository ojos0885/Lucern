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

    # Strict schema validation: empty latex, delimiter-only latex & extra unknown fields rejected with 422
    assert client.post("/api/formula-anatomy/analyze", json={"latex": ""}).status_code == 422
    assert client.post("/api/formula-anatomy/analyze", json={"latex": "$$   $$"}).status_code == 422
    assert (
        client.post(
            "/api/formula-anatomy/analyze",
            json={"latex": "x=1", "unexpected_field": True},
        ).status_code
        == 422
    )


def test_sympy_rejects_conditional_equations_half_side_bypass_and_geometry_false_flags():
    # 1. Conditional equations that happen to agree at x=2 MUST NOT claim identity_verified
    for cond in (r"x^2 = 2x", r"x + 2 = 2x"):
        ver, _ = verify_formula_with_sympy(cond, locale="en")
        assert ver.sympy_verified is False, f"Conditional equation falsely verified: {cond}"
        assert ver.status == "flagged"

    # 2. Half-side unparseable equations MUST degrade to partial (NEVER sympy_verified=True)
    for half in (
        r"\det(\mathbf{A} - \lambda \mathbf{I}) = 0",
        r"\text{totally false} = 0",
        r"X(\omega) = \int_{-\infty}^{\infty} x(t) e^{-j\omega t}\,dt",
    ):
        ver, _ = verify_formula_with_sympy(half, locale="en")
        assert ver.sympy_verified is False, f"Half-side bypass falsely verified: {half}"
        assert ver.status == "partial"

    # 3. Definite integrals without space after upper bound actually evaluate & detect wrong RHS
    ver_int_ok, _ = verify_formula_with_sympy(r"\int_0^{\pi/2}\cos(x)\,dx = 1", locale="en")
    assert ver_int_ok.sympy_verified is True
    assert any(c.kind == "identity" and c.passed for c in ver_int_ok.checks)

    ver_int_bad, _ = verify_formula_with_sympy(r"\int_0^{\pi/2}\cos(x)\,dx = 999", locale="en")
    assert ver_int_bad.sympy_verified is False
    assert ver_int_bad.status == "flagged"

    # 4. Standard geometry formulas MUST NOT be falsely flagged as Farads / Volts mismatch
    for geom in (r"C = 2\pi r", r"V = \frac{4}{3}\pi r^3"):
        ver_g, _ = verify_formula_with_sympy(geom, locale="en")
        assert ver_g.sympy_verified is True, f"Geometry formula falsely flagged: {geom}"
        assert ver_g.status == "verified"

    # 5. Pretty LaTeX in derivation steps: no ugly internal `lam` or `P_{B given A}`
    _, steps_eig = verify_formula_with_sympy(r"\mathbf{A}\mathbf{v} = \lambda \mathbf{v}", locale="en")
    assert all("lam" not in s.latex.replace(r"\lambda", "") for s in steps_eig)
    _, steps_bayes = verify_formula_with_sympy(r"P(A|B) = \frac{P(B|A)P(A)}{P(B)}", locale="en")
    assert all("given" not in s.latex for s in steps_bayes)

    # 6. Gaussian PDF with adjacent `\sigma\sqrt{2\pi}` MUST parse the full RHS (not drop RHS!)
    ver_gauss, _ = verify_formula_with_sympy(
        r"f(x) = \frac{1}{\sigma\sqrt{2\pi}} e^{-\frac{(x-\mu)^2}{2\sigma^2}}",
        locale="en",
    )
    assert ver_gauss.sympy_verified is True
    assert ver_gauss.status == "verified"
    assert {"σ", "μ", "x"}.issubset(set(ver_gauss.parsed_symbols))
    assert any(c.kind == "numerical_probe" and "f(x)" in c.detail and "σ=" in c.detail for c in ver_gauss.checks)


def test_tokenizer_styled_greek_and_matrix_entries():
    styled_tex = r"\hat{\theta} + \boldsymbol{\sigma} + \vec{\omega}"
    styled_tokens = extract_formula_tokens(styled_tex, locale="zh")
    tok_names = [t.token_latex for t in styled_tokens]
    assert r"\hat{\theta}" in tok_names
    assert r"\boldsymbol{\sigma}" in tok_names
    assert r"\vec{\omega}" in tok_names
    for item in styled_tokens:
        for span in item.match_spans:
            assert styled_tex[span.start : span.end] == item.token_latex

    matrix_tex = r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}"
    matrix_tokens = extract_formula_tokens(matrix_tex, locale="en")
    matrix_names = [t.token_latex for t in matrix_tokens]
    assert matrix_names == ["a", "b", "c", "d"]
    assert "$" in next(t for t in matrix_tokens if t.token_latex == "d").display_name


def test_cross_page_locator_prose_guard_bad_glossary_and_presort_ranking():
    units = [
        (1, "In sum, we study int values and general prose without math."),
        (2, "Introductory discussion."),
        (3, r"Formally define $\sum_{i=1}^n x_i$ and $\int_0^1 t\,dt$."),
    ]
    tokens = extract_formula_tokens(r"\sum_{i=1}^n x_i + \int_0^1 t\,dt", locale="en")
    origins = locate_formula_origins_in_units(units, tokens, current_page=3)
    by_tok = {o.symbol_latex: o for o in origins}
    assert by_tok[r"\sum_{i=1}^n"].first_page == 3
    assert by_tok[r"\int_0^1"].first_page == 3

    # Non-int string locator in cached glossary must parse safely without crashing
    gl_origins = locate_formula_origins_in_units(
        units,
        tokens,
        current_page=3,
        cached_glossary=[
            {
                "kind": "symbol",
                "plain_symbol": "∑",
                "first_locator": "p.2",
                "occurrences": ["p.2", "p.3"],
                "definition": "Discrete sum",
            }
        ],
    )
    assert any(o.symbol_latex == r"\sum_{i=1}^n" and o.first_page == 2 and o.source == "glossary" for o in gl_origins)

    # Ranking must happen BEFORE truncating to MAX_ORIGINS_RETURNED (6)
    many_tokens = extract_formula_tokens(
        r"a + b + c + e + f + g + h + \sigma",
        locale="en",
    )
    many_units = [
        (1, r"Where $\sigma$ denotes standard deviation."),
        (10, r"Later formula uses $a$, $b$, $c$, $e$, $f$, $g$, $h$, $\sigma$."),
    ]
    ranked = locate_formula_origins_in_units(many_units, many_tokens, current_page=10)
    assert any(o.plain_symbol == "σ" and o.first_page == 1 for o in ranked)


@pytest.mark.asyncio
async def test_llm_json_latex_escape_repair_and_429_does_not_poison_cache(tmp_path: Path):
    from deeptutor.services.formula_anatomy.service import _extract_json_object

    sloppy = r'{"title": "Test", "essence": "Value $\frac{1}{2} + \nabla f + \beta + \theta + \rho + \sigma$\nNext line"}'
    parsed = _extract_json_object(sloppy)
    assert parsed is not None
    assert r"\frac{1}{2}" in parsed["essence"]
    assert r"\nabla f" in parsed["essence"]
    assert r"\beta" in parsed["essence"]
    assert r"\theta" in parsed["essence"]
    assert r"\rho" in parsed["essence"]
    assert r"\sigma" in parsed["essence"]
    assert "\x0c" not in parsed["essence"]
    assert "\x08" not in parsed["essence"]
    assert "\nNext line" in parsed["essence"]

    # Transient 429 must NOT poison the backend cache for the next call
    good_json = json.dumps(
        {
            "title": "牛顿第二定律",
            "essence": "合力决定加速度。",
            "quadrant2": {
                "mode": "geometric_intuition",
                "content": "力矢量与加速度矢量共线。",
                "breakdown_boundary": "仅限宏观低速惯性系。",
            },
            "preconditions_and_counterexample": "需恒定质量；变质量火箭需用动量导数。",
            "symbols": [],
            "derivation_steps": [
                {
                    "title": "动量定义",
                    "latex": r"p = m v",
                    "explanation": "经典动量。",
                    "is_key_transform": True,
                    "hint": "写出动量。",
                }
            ],
        },
        ensure_ascii=False,
    )
    with (
        patch("deeptutor.services.formula_anatomy.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(side_effect=RuntimeError("HTTP 429"))),
    ):
        r_429 = await analyze_formula_anatomy(FormulaAnatomyRequest(latex="F = m a", locale="zh"), settings_dir=tmp_path)
        assert r_429.source_mode == "sympy_offline"
        assert r_429.degraded_reason == "rate_limited_fallback"

    with (
        patch("deeptutor.services.formula_anatomy.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=good_json)),
    ):
        r_recovered = await analyze_formula_anatomy(FormulaAnatomyRequest(latex="F = m a", locale="zh"), settings_dir=tmp_path)
        assert r_recovered.source_mode == "llm_enriched"
        assert r_recovered.cache_hit is False
        assert r_recovered.title == "牛顿第二定律"


def test_sympy_derivative_with_nested_parens_and_greek_subscripts():
    # Derivative of trig function with nested parentheses MUST verify as true identity (not flagged!)
    ver_ok, _ = verify_formula_with_sympy(r"\frac{d}{dx}(\sin x) = \cos x", locale="zh")
    assert ver_ok.sympy_verified is True
    assert ver_ok.status == "verified"
    assert any(c.kind == "identity" and c.passed for c in ver_ok.checks)

    # Wrong derivative sign MUST be flagged as contradiction
    ver_bad, _ = verify_formula_with_sympy(r"\frac{d}{dx}(\sin x) = -\cos x", locale="zh")
    assert ver_bad.sympy_verified is False
    assert ver_bad.status == "flagged"

    # Greek subscript on RHS (\varepsilon_0) MUST parse cleanly on partial-side equations
    ver_maxwell, _ = verify_formula_with_sympy(r"\nabla \cdot \mathbf{E} = \frac{\rho}{\varepsilon_0}", locale="zh")
    assert ver_maxwell.status == "partial"
    assert ver_maxwell.sympy_verified is False
    assert "ρ" in ver_maxwell.parsed_symbols
    assert "ε_0" in ver_maxwell.parsed_symbols


def test_extract_json_handles_trailing_commas_literal_newlines_and_plain_title():
    from deeptutor.services.formula_anatomy.service import _clean_plain_title, _extract_json_object

    messy = '{\n  "title": "$E = mc^2$ 质能方程",\n  "essence": "line1\nline2",\n}'
    parsed = _extract_json_object(messy)
    assert parsed is not None
    assert _clean_plain_title(parsed["title"]) == "E = mc^2 质能方程"
    assert "$" not in _clean_plain_title(parsed["title"])
    assert "line2" in parsed["essence"]

    # Real-world LLM defect: premature outer `}` before `,"symbols":`
    premature_close = (
        '{"title":"贝叶斯定理","essence":"更新后验概率","quadrant2_content":"面积比例",'
        '"quadrant2_boundary":"需分母非零","preconditions_and_counterexample":"P(B)>0"},'
        '"symbols":[{"token_latex":"P(A|B)","display_name":"后验","intuition":"信念","dimension_or_scope":"[0,1]","common_misconception":"颠倒"}],'
        '"derivation_steps":[{"title":"定义","latex":"P(A|B)=\\\\frac{P(B|A)P(A)}{P(B)}","explanation":"条件概率","is_key_transform":true,"hint":"移项"}]}'
    )
    repaired = _extract_json_object(premature_close)
    assert repaired is not None
    assert repaired["title"] == "贝叶斯定理"
    assert repaired["quadrant2_content"] == "面积比例"
    assert len(repaired["symbols"]) == 1
    assert len(repaired["derivation_steps"]) == 1


def test_sympy_flags_false_calculus_impossible_equations_and_broken_transfer_dims():
    # 1. False / impossible equations with single variable or real-domain impossibility MUST be flagged
    for bad in (
        r"x^2 = -1",
        r"\sin(x) = 2",
        r"\frac{d}{dx}(x^2) = 0",
        r"\frac{d}{dx}(\sin x) = 1",
        r"\int_0^1 x^2 \, dx = x",
        r"x^2 + y^2 = -1",
        r"\frac{d^2}{dx^2}(\sin x) = \sin x",
    ):
        ver, _ = verify_formula_with_sympy(bad, locale="zh")
        assert ver.sympy_verified is False, f"False equation was not flagged: {bad}"
        assert ver.status == "flagged", f"Expected flagged for {bad}, got {ver.status}"

    # 2. Higher-order derivative & unbraced negative exponent verify cleanly; definition with RHS derivative stays valid
    ver_d2, _ = verify_formula_with_sympy(r"\frac{d^2}{dx^2}(\sin x) = -\sin x", locale="en")
    assert ver_d2.sympy_verified is True
    assert ver_d2.status == "verified"
    assert "d" not in ver_d2.parsed_symbols

    ver_negexp, _ = verify_formula_with_sympy(r"e^-x = \frac{1}{e^x}", locale="en")
    assert ver_negexp.sympy_verified is True
    assert ver_negexp.status == "verified"

    ver_def_deriv, _ = verify_formula_with_sympy(r"y = \frac{d}{dx}(\sin x)", locale="en")
    assert ver_def_deriv.sympy_verified is True
    assert ver_def_deriv.status == "verified"

    # 3. Non-RC transfer functions MUST report accurate dimensions (never hardcoded ω·R·C)
    ver_rl, _ = verify_formula_with_sympy(r"H(j\omega) = \frac{1}{1 + j\omega L / R}", locale="zh")
    assert ver_rl.sympy_verified is True
    dim_rl = next(c for c in ver_rl.checks if c.kind == "dimensional")
    assert dim_rl.passed is True
    assert "ω·R·C" not in dim_rl.detail
    assert "L/R" in dim_rl.detail

    ver_tau, _ = verify_formula_with_sympy(r"H(j\omega) = \frac{1}{1 + j\omega \tau}", locale="zh")
    assert ver_tau.sympy_verified is True
    assert "τ" in ver_tau.parsed_symbols
    dim_tau = next(c for c in ver_tau.checks if c.kind == "dimensional")
    assert dim_tau.passed is True
    assert "ω·R·C" not in dim_tau.detail
    assert "ω·τ" in dim_tau.detail

    # 4. Dimensionally broken sums (1 + jωR or mc^2 + mc) MUST be flagged!
    for broken_dim in (
        r"H(j\omega) = \frac{1}{1 + j\omega R}",
        r"E = m c^2 + m c",
    ):
        ver_bd, _ = verify_formula_with_sympy(broken_dim, locale="zh")
        assert ver_bd.sympy_verified is False, f"Broken dimension was not flagged: {broken_dim}"
        assert ver_bd.status == "flagged"
        assert any(c.kind == "dimensional" and not c.passed for c in ver_bd.checks)


def test_json_escape_set_ops_plain_title_prose_sanitizer_and_fast_reasoning_effort():
    from deeptutor.services.formula_anatomy.service import (
        _clean_plain_title,
        _extract_json_object,
        _resolve_fast_reasoning_effort,
        _sanitize_prose_math,
    )
    from deeptutor.services.llm.config import LLMConfig, reset_scoped_llm_config, set_scoped_llm_config

    for cmd in (r"\bigcup", r"\bigcap", r"\backslash", r"\because", r"\bmod", r"\natural", r"\nexists", r"\nearrow", r"\therefore"):
        raw = '{"title": "Test", "essence": "Set $A ' + cmd + ' B$"}'
        parsed = _extract_json_object(raw)
        assert parsed is not None and cmd in parsed["essence"], f"Corrupted LaTeX escape for {cmd}"

    assert _clean_plain_title(r"高斯散度定理 \nabla \cdot \mathbf{E}") == "高斯散度定理 ∇ · E"
    assert "\\" not in _clean_plain_title(r"高斯散度定理 \nabla \cdot \mathbf{E}")

    sanitized = _sanitize_prose_math(
        r"复指数 e^{-jωt} 与负载 R_{L} 且 $x^2$ 保留，snake_case 不变，alters H(j\omega) and j\omega C，孤立 $ 清理"
    )
    assert "$e^{-jωt}$" in sanitized
    assert "$R_{L}$" in sanitized
    assert "$x^2$" in sanitized
    assert "$H(j\\omega)$" in sanitized
    assert "$j\\omega C$" in sanitized
    assert "snake_case" in sanitized
    assert sanitized.count("$") % 2 == 0

    for binding, model, expected in (
        ("openai", "deepseek-ai/DeepSeek-V4.1-Flash", "minimal"),
        ("siliconflow", "deepseek-ai/DeepSeek-V4.1-Flash", "minimal"),
        ("gemini", "gemini-2.5-flash", "none"),
        ("openai", "gpt-4o", None),
    ):
        tok = set_scoped_llm_config(LLMConfig(binding=binding, model=model, api_key="test-key", base_url="http://127.0.0.1:9999/v1"))
        try:
            assert _resolve_fast_reasoning_effort() == expected
        finally:
            reset_scoped_llm_config(tok)


@pytest.mark.parametrize(
    "latex",
    [
        "f(g(x))",
        r"f\left(g\left(x\right)\right)",
        "f(2x + 1) = 2",
        "f(x) + g(x)",
        "h(x)=f(g(x))",
        "2f(x)",
        "a f(x)",
        r"\frac{f(x)}{g(x)}",
        "f(g(x)) = f g x",
    ],
)
def test_opaque_function_calls_are_not_verified_as_products(latex):
    result, steps = verify_formula_with_sympy(latex, locale="zh")
    assert result.status == "partial"
    assert not result.sympy_verified
    assert result.checks and "函数" in result.checks[0].detail
    assert all(item.kind != "numerical_probe" for item in result.checks)
    assert steps and steps[0].latex == result.simplified_form
    assert "24" not in str(steps)


def test_entire_equality_must_be_checked():
    result, steps = verify_formula_with_sympy("2+2=4=7", locale="en")
    assert result.status == "partial" and not result.sympy_verified
    assert len(steps) == 1 and steps[0].latex == "2+2=4=7"


@pytest.mark.asyncio
async def test_retry_after_local_formula_timeout(tmp_path):
    req = FormulaAnatomyRequest(latex="3+3=6", locale="en")
    with patch(
        "deeptutor.services.formula_anatomy.service._has_configured_llm", return_value=False
    ):
        with patch(
            "deeptutor.services.formula_anatomy.sympy_sandbox._run_isolated_sympy",
            return_value=None,
        ):
            first = await analyze_formula_anatomy(req, settings_dir=tmp_path)
        assert first.verification.status == "degraded"
        assert not first.sympy_verified
        next_try = await analyze_formula_anatomy(req, settings_dir=tmp_path)
    assert not next_try.cache_hit
    assert next_try.sympy_verified
