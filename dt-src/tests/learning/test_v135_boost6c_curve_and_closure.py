"""Lucern v1.3.5 Boost #6C backend tests:
1. Local Python/SymPy (<2s) numeric curve plotter across 5+ real math/physics curve families
   with exact landmark accuracy (<1e-6 vs independent SymPy ground truth).
2. 100% fail-closed rejection of malicious injection payloads (imports, oversized powers, loops).
3. End-of-lecture closure: Question Notebook persistence + FSRS-6 initial state + zero fake mastery
   + offline deterministic isomorphic variant generation.
4. 10-subject deterministic verification summary adapter across all 4 surfaces.
5. Standalone FastAPI router endpoints (`POST /api/lab/numeric-curve` & `POST /api/whiteboard/lecture-closure`).
"""

from __future__ import annotations

import math
from pathlib import Path
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import sympy as sp

from deeptutor.api.routers.numeric_curve import router as numeric_curve_router
from deeptutor.services.lab.numeric_curve_plotter import (
    NumericCurveError,
    plot_numeric_curves_async,
)
from deeptutor.services.practice.lecture_closure import (
    TEN_SUBJECT_IDS,
    build_ten_subject_verification_summary,
    collect_lecture_wrong_question_and_variant,
)
from deeptutor.services.practice.stem_verifiers.protocol import StemVerifyResult
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _build_test_app() -> FastAPI:
    app = FastAPI()
    app.include_router(numeric_curve_router)
    return app


def _nearest_err(values: list[float], target: float) -> float:
    assert values, f"Expected landmark near {target}, got empty list"
    return min(abs(v - target) for v in values)


@pytest.mark.asyncio
async def test_curve_family_1_singularity_pole_splits_cleanly_under_2s() -> None:
    res = await plot_numeric_curves_async(["1/x"], x_range=[-4.0, 4.0], sample_count=180)
    vm = res["verification_meta"]
    assert res["kind"] == "function_micro_element"
    assert vm["sympy_verified"] is True
    assert vm["elapsed_ms"] < 2000

    # Must split across pole x = 0 into left (x < 0) and right (x > 0) continuous branches
    assert len(res["curves"]) == 2
    left_pts = res["curves"][0]["points"]
    right_pts = res["curves"][1]["points"]
    assert all(px < 0.0 and py < 0.0 for px, py in left_pts)
    assert all(px > 0.0 and py > 0.0 for px, py in right_pts)

    lm = vm["exact_landmarks"]
    assert lm["zeros"] == []
    assert lm["extrema"] == []
    assert any(s["kind"] == "pole" and abs(s["x"] - 0.0) < 1e-6 for s in lm["singularities"])


@pytest.mark.asyncio
async def test_curve_family_2_cubic_extrema_and_derivative_match_sympy_truth() -> None:
    res = await plot_numeric_curves_async(
        ["x**3 - 3*x"],
        x_range=[-3.0, 3.0],
        sample_count=180,
        include_derivatives=True,
    )
    vm = res["verification_meta"]
    assert vm["sympy_verified"] is True
    assert vm["elapsed_ms"] < 2000
    assert len(res["curves"]) == 2  # f(x) + d/dx(f(x))

    # Independent SymPy ground truth
    x = sp.Symbol("x", real=True)
    expr = x**3 - 3 * x
    truth_zeros = sorted(float(r.evalf(15)) for r in sp.solve(expr, x))
    truth_crit = sorted(float(r.evalf(15)) for r in sp.solve(sp.diff(expr, x), x))

    lm = vm["exact_landmarks"]
    got_zeros = [z["x"] for z in lm["zeros"]]
    for tz in truth_zeros:
        assert _nearest_err(got_zeros, tz) < 1e-6

    got_ext = lm["extrema"]
    assert len(got_ext) == 2
    max_pt = next(e for e in got_ext if e["kind"] == "local_max")
    min_pt = next(e for e in got_ext if e["kind"] == "local_min")
    assert abs(max_pt["x"] - truth_crit[0]) < 1e-6
    assert abs(max_pt["y"] - 2.0) < 1e-6
    assert abs(min_pt["x"] - truth_crit[1]) < 1e-6
    assert abs(min_pt["y"] - (-2.0)) < 1e-6


@pytest.mark.asyncio
async def test_curve_family_3_sinc_removable_singularity_and_zeros() -> None:
    res = await plot_numeric_curves_async(["sin(x)/x"], x_range=[-10.0, 10.0], sample_count=200)
    vm = res["verification_meta"]
    assert vm["sympy_verified"] is True
    assert vm["elapsed_ms"] < 2000
    assert len(res["curves"]) == 1  # smooth continuous curve through removable singularity x=0

    lm = vm["exact_landmarks"]
    assert any(
        s["kind"] == "removable" and abs(s["x"] - 0.0) < 1e-6 and abs(s["y"] - 1.0) < 1e-6
        for s in lm["singularities"]
    )
    got_zeros = [z["x"] for z in lm["zeros"]]
    for k in (-3, -2, -1, 1, 2, 3):
        assert _nearest_err(got_zeros, k * math.pi) < 1e-6

    # Local max at (0, 1) and first side-minima near ±4.4934094579
    x = sp.Symbol("x", real=True)
    truth_min = float(sp.nsolve(sp.diff(sp.sin(x) / x, x), x, 4.5))
    ext_xs = [e["x"] for e in lm["extrema"]]
    assert _nearest_err(ext_xs, 0.0) < 1e-6
    assert _nearest_err(ext_xs, truth_min) < 1e-6
    assert _nearest_err(ext_xs, -truth_min) < 1e-6


@pytest.mark.asyncio
async def test_curve_family_4_damped_oscillation_and_integral_shading() -> None:
    res = await plot_numeric_curves_async(
        ["exp(-0.2*x)*cos(2*x)"],
        x_range=[0.0, 8.0],
        shaded_area=[0.0, 3.0],
        sample_count=180,
    )
    vm = res["verification_meta"]
    assert vm["sympy_verified"] is True
    assert vm["elapsed_ms"] < 2000
    assert res["shaded_area"] is not None
    assert res["shaded_area"]["x0"] == 0.0
    assert res["shaded_area"]["x1"] == 3.0

    # Independent SymPy truth for zeros & first local minimum
    x = sp.Symbol("x", real=True)
    expr = sp.exp(-sp.Rational(1, 5) * x) * sp.cos(2 * x)
    truth_zero_1 = float((sp.pi / 4).evalf(15))
    truth_zero_2 = float((3 * sp.pi / 4).evalf(15))
    truth_ext_1 = float(sp.nsolve(sp.diff(expr, x), x, 1.5))

    lm = vm["exact_landmarks"]
    assert _nearest_err([z["x"] for z in lm["zeros"]], truth_zero_1) < 1e-6
    assert _nearest_err([z["x"] for z in lm["zeros"]], truth_zero_2) < 1e-6
    assert _nearest_err([e["x"] for e in lm["extrema"]], truth_ext_1) < 1e-6
    assert lm["integral"] is not None
    truth_area = float(sp.integrate(expr, (x, 0, 3)).evalf(15))
    assert abs(lm["integral"]["value"] - truth_area) < 1e-6


@pytest.mark.asyncio
async def test_curve_family_5_multi_curve_intersections_and_exact_poly_integral() -> None:
    res = await plot_numeric_curves_async(
        ["x**2", "x + 2"],
        x_range=[-3.0, 4.0],
        shaded_area={"curve_id": "c1", "x0": -1.0, "x1": 2.0},
        sample_count=160,
    )
    vm = res["verification_meta"]
    assert vm["sympy_verified"] is True
    assert vm["elapsed_ms"] < 2000
    assert len(res["curves"]) == 2

    lm = vm["exact_landmarks"]
    inter = sorted(lm["intersections"], key=lambda item: item["x"])
    assert len(inter) == 2
    assert abs(inter[0]["x"] - (-1.0)) < 1e-6 and abs(inter[0]["y"] - 1.0) < 1e-6
    assert abs(inter[1]["x"] - 2.0) < 1e-6 and abs(inter[1]["y"] - 4.0) < 1e-6

    # Exact integral of x^2 from -1 to 2 is (8 - (-1))/3 = 3
    assert lm["integral"] is not None
    assert abs(lm["integral"]["value"] - 3.0) < 1e-6
    assert res["annotations"], "Expected annotations for intersections/extrema"


@pytest.mark.asyncio
async def test_curve_family_6_parametric_circle_and_four_curves_together() -> None:
    param_res = await plot_numeric_curves_async(
        [{"id": "circle", "kind": "parametric", "x_expr": "cos(t)", "y_expr": "sin(t)", "t_range": [0.0, 2 * math.pi]}],
        x_range=[-2.0, 2.0],
        sample_count=160,
    )
    assert param_res["verification_meta"]["elapsed_ms"] < 2000
    ext = param_res["verification_meta"]["exact_landmarks"]["extrema"]
    assert _nearest_err([e["y"] for e in ext], 1.0) < 1e-6
    assert _nearest_err([e["y"] for e in ext], -1.0) < 1e-6

    four_res = await plot_numeric_curves_async(
        ["sin(x)/x", "x**3 - 3*x", "exp(-0.2*x)*cos(2*x)", "1/x"],
        x_range=[-4.0, 4.0],
        shaded_area=[-1.0, 1.0],
        sample_count=160,
    )
    assert four_res["verification_meta"]["sympy_verified"] is True
    assert four_res["verification_meta"]["elapsed_ms"] < 2000
    assert len(four_res["curves"]) == 5  # 1/x splits into 2 segments + 3 continuous curves


@pytest.mark.parametrize(
    "malicious_payload",
    [
        "__import__('os').system('echo pwned')",
        "__import__('subprocess').check_output(['whoami'])",
        "open('/etc/passwd').read()",
        "eval('1+1')",
        "exec('import os')",
        "os.listdir('.')",
        "getattr(x, '__class__')",
        "x**100000",
        "10**100000",
        "2**2**100",
        "x^99999",
        "while True: pass",
        "for i in range(10**9): pass",
        "(lambda f: f(f))(lambda f: f(f))",
        "[x for x in range(10**8)]",
        "x; import os",
        "x\nimport subprocess",
    ],
)
@pytest.mark.asyncio
async def test_malicious_payloads_are_100_percent_fail_closed(malicious_payload: str) -> None:
    with pytest.raises(NumericCurveError) as exc_info:
        await plot_numeric_curves_async([malicious_payload], x_range=[-2.0, 2.0])
    assert exc_info.value.status_code == 400


def test_api_numeric_curve_success_and_400_on_malicious_payloads() -> None:
    client = TestClient(_build_test_app())

    ok_resp = client.post(
        "/api/lab/numeric-curve",
        json={
            "expressions": ["x**3 - 3*x"],
            "x_range": [-3.0, 3.0],
            "shaded_area": [0.0, 2.0],
            "sample_count": 150,
            "subject_id": "u_calc",
        },
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["kind"] == "function_micro_element"
    assert body["verification_meta"]["sympy_verified"] is True
    assert body["verification_meta"]["elapsed_ms"] < 2000
    assert body["verification_summary"]["subject_id"] == "u_calc"
    assert body["verification_summary"]["engine_type"] == "sympy_symbolic"

    for payload in ("__import__('os').system('id')", "open('secret.txt')", "10**999999", "while True: pass"):
        bad_resp = client.post(
            "/api/lab/numeric-curve",
            json={"expressions": [payload], "x_range": [-2.0, 2.0]},
        )
        assert bad_resp.status_code == 400, f"Expected 400 for {payload!r}, got {bad_resp.status_code}"


@pytest.mark.asyncio
async def test_lecture_closure_persists_notebook_fsrs6_zero_fake_mastery_and_variant(tmp_path: Path) -> None:
    db_file = tmp_path / "chat_history.db"
    store = SQLiteSessionStore(db_path=db_file)

    res = await collect_lecture_wrong_question_and_variant(
        question="已知函数 f(x) = x**3 - 3*x，求其极小值点的横坐标。",
        correct_answer="x = 1",
        user_answer="x = -1",
        explanation="f'(x) = 3x^2 - 3 = 0 => x = ±1，二阶导 f''(1) = 6 > 0 为极小值点。",
        subject_id="u_calc",
        knowledge_point_id="u_calc.u03.t11.s2",
        mastery_path_id="path_calc_demo",
        deck_id="deck_001",
        frame_id="frame_03",
        store=store,
    )

    assert res["fsrs_scheduled"] is True
    assert res["mutates_verified_mastered"] is False
    item_id = res["notebook_item_id"]
    assert isinstance(item_id, int) and item_id > 0

    # Verify SQLite persistence in both notebook_entries and practice_review_state
    with sqlite3.connect(db_file) as conn:
        conn.row_factory = sqlite3.Row
        nb = conn.execute("SELECT * FROM notebook_entries WHERE id = ?", (item_id,)).fetchone()
        assert nb is not None
        assert nb["is_correct"] == 0
        assert nb["resolved"] == 0
        assert nb["result"] == "incorrect"
        assert nb["suppress_fsrs"] == 0
        assert nb["subject_id"] == "u_calc"

        rs = conn.execute("SELECT * FROM practice_review_state WHERE entry_id = ?", (item_id,)).fetchone()
        assert rs is not None
        assert rs["is_mistake"] == 1
        assert rs["review_count"] == 0
        assert rs["streak"] == 0
        assert rs["lapses"] == 0
        assert rs["card_state"] == "new"
        assert rs["due_at"] > rs["first_wrong_at"]
        assert abs((rs["due_at"] - rs["first_wrong_at"]) - 86400.0) < 5.0

    # Verify FSRS state response contract
    fsrs = res["fsrs_state"]
    assert fsrs["scheduler_version"] == "fsrs-6"
    assert fsrs["card_state"] == "new"
    assert fsrs["review_count"] == 0

    # Verify isomorphic variant was generated deterministically with distinct parameters/answer
    variant = res["isomorphic_variant"]
    assert variant["source_notebook_item_id"] == item_id
    assert variant["subject_id"] == "u_calc"
    assert variant["generator_mode"] == "deterministic_sympy_perturbation"
    assert variant["expected_answer"] != "x = 1"
    assert "x^3 - 3x" not in variant["question"]
    assert variant["hint"] and variant["explanation"]

    # Idempotency: clicking again for the same lecture question does not duplicate rows
    res_repeat = await collect_lecture_wrong_question_and_variant(
        question="已知函数 f(x) = x**3 - 3*x，求其极小值点的横坐标。",
        correct_answer="x = 1",
        user_answer="x = -1",
        subject_id="u_calc",
        knowledge_point_id="u_calc.u03.t11.s2",
        mastery_path_id="path_calc_demo",
        deck_id="deck_001",
        frame_id="frame_03",
        store=store,
    )
    assert res_repeat["notebook_item_id"] == item_id
    with sqlite3.connect(db_file) as conn:
        count = conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0]
        assert count == 1


@pytest.mark.asyncio
async def test_lecture_closure_covers_all_10_subjects_offline(tmp_path: Path) -> None:
    store = SQLiteSessionStore(db_path=tmp_path / "all10.db")
    for sid in TEN_SUBJECT_IDS:
        res = await collect_lecture_wrong_question_and_variant(
            question=f"[{sid}] 课堂核心例题复盘",
            correct_answer="A",
            user_answer="B",
            subject_id=sid,
            deck_id=f"deck_{sid}",
            frame_id="f_end",
            store=store,
        )
        assert res["fsrs_scheduled"] is True
        assert res["mutates_verified_mastered"] is False
        v = res["isomorphic_variant"]
        assert v["subject_id"] == sid
        assert v["question"] and v["expected_answer"] and v["explanation"]
        assert v["verification_summary"]["subject_id"] == sid


def test_ten_subject_verification_summary_covers_all_10_subjects_and_4_surfaces() -> None:
    expected_engines = {
        "j_math": "sympy_symbolic",
        "h_math": "sympy_symbolic",
        "u_calc": "sympy_symbolic",
        "u_linalg": "sympy_symbolic",
        "u_prob": "prob_exact",
        "j_phys": "physics_dimensional",
        "h_phys": "physics_dimensional",
        "j_chem": "chem_stoichiometry",
        "h_chem": "chem_stoichiometry",
        "h_bio": "bio_genetics",
    }
    assert set(TEN_SUBJECT_IDS) == set(expected_engines.keys())

    surfaces = ("chat", "whiteboard", "practice", "reading")
    for idx, sid in enumerate(TEN_SUBJECT_IDS):
        surface = surfaces[idx % len(surfaces)]
        summary = build_ten_subject_verification_summary(
            sid,
            surface=surface,
            elapsed_ms=120 + idx,
            verified_quantities=[{"label": "主量", "value": str(idx + 1), "unit": ""}],
            steps=["解析表达式", "完成确定性验算"],
        )
        assert summary["subject_id"] == sid
        assert summary["engine_type"] == expected_engines[sid]
        assert summary["surface"] == surface
        assert summary["verified"] is True
        assert summary["token_var"].startswith("--dt-subj-")
        assert summary["token_wash_var"].endswith("-wash")
        assert len(summary["verified_quantities"]) == 1
        assert len(summary["steps"]) == 2
        assert summary["subject_label_zh"] and summary["subject_label_en"]

    # StemVerifyResult enrichment
    stem_res = StemVerifyResult(
        passed=True,
        tier="stem_physics",
        details={"expected": "12 N", "actual": "12 N", "unit": "N", "message": "量纲与数值完全一致"},
    )
    phys_summary = build_ten_subject_verification_summary("h_phys", stem_result=stem_res, surface="practice")
    assert phys_summary["verified"] is True
    assert phys_summary["engine_type"] == "physics_dimensional"
    assert any(q["value"] == "12 N" for q in phys_summary["verified_quantities"])
    assert any("量纲" in s["title"] for s in phys_summary["steps"])

    # Unknown subject or invalid surface must fail closed
    with pytest.raises(ValueError):
        build_ten_subject_verification_summary("unknown_subject")
    with pytest.raises(ValueError):
        build_ten_subject_verification_summary("h_math", surface="invalid_surface")  # type: ignore[arg-type]


def test_api_lecture_closure_endpoint_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = SQLiteSessionStore(db_path=tmp_path / "api_closure.db")
    monkeypatch.setattr(
        "deeptutor.services.practice.lecture_closure.get_sqlite_session_store",
        lambda: store,
    )

    client = TestClient(_build_test_app())
    resp = client.post(
        "/api/whiteboard/lecture-closure",
        json={
            "question": "解一元一次方程 2x + 3 = 7",
            "correct_answer": "2",
            "user_answer": "5",
            "subject_id": "j_math",
            "deck_id": "deck_api",
            "frame_id": "frame_end",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["notebook_item_id"] > 0
    assert data["fsrs_scheduled"] is True
    assert data["mutates_verified_mastered"] is False
    assert data["fsrs_state"]["scheduler_version"] == "fsrs-6"
    assert data["isomorphic_variant"]["expected_answer"] != "2"
    assert data["verification_summary"]["subject_id"] == "j_math"

    # Invalid subject_id returns clean 400
    bad = client.post(
        "/api/whiteboard/lecture-closure",
        json={"question": "测试题目", "subject_id": "nonexistent_subj"},
    )
    assert bad.status_code == 400


@pytest.mark.asyncio
async def test_curve_edge_cases_negative_power_touching_zero_empty_domain_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1) Negative power x**(-1) detects pole and splits into 2 continuous branches
    neg_pow = await plot_numeric_curves_async(["x**(-1)"], x_range=[-3.0, 3.0], sample_count=140)
    assert neg_pow["verification_meta"]["elapsed_ms"] < 2000
    assert len(neg_pow["curves"]) == 2
    assert any(
        s["kind"] == "pole" and abs(s["x"]) < 1e-6
        for s in neg_pow["verification_meta"]["exact_landmarks"]["singularities"]
    )

    # 2) Touching zero x**2 finds single deduplicated zero (0, 0) + local_min (0, 0)
    quad = await plot_numeric_curves_async(["x**2"], x_range=[-2.0, 2.0], sample_count=140)
    assert len(quad["verification_meta"]["exact_landmarks"]["zeros"]) == 1
    assert abs(quad["verification_meta"]["exact_landmarks"]["zeros"][0]["x"]) < 1e-6
    assert quad["verification_meta"]["exact_landmarks"]["extrema"][0]["kind"] == "local_min"

    # 3) Empty real domain sqrt(-1 - x**2) degrades gracefully without raising
    empty_dom = await plot_numeric_curves_async(["sqrt(-1 - x**2)"], x_range=[-2.0, 2.0], sample_count=120)
    assert empty_dom["curves"] == []
    assert empty_dom["y_range"] == [-2.0, 2.0]

    # 4) Out-of-range sample_count & non-overlapping shaded_area fail closed with 400
    with pytest.raises(NumericCurveError) as exc_sc:
        await plot_numeric_curves_async(["x"], sample_count=50)
    assert exc_sc.value.status_code == 400
    with pytest.raises(NumericCurveError) as exc_sh:
        await plot_numeric_curves_async(["x"], x_range=[-2.0, 2.0], shaded_area=[5.0, 6.0])
    assert exc_sh.value.status_code == 400

    # 5) Subprocess hard timeout surfaces structured 408 NumericCurveError
    from deeptutor.core.pure_math_sandbox import PureMathExecOutcome

    async def _fake_timeout(*_args, **_kwargs):
        return PureMathExecOutcome(exit_code=124, timed_out=True)

    monkeypatch.setattr(
        "deeptutor.services.lab.numeric_curve_plotter.run_ephemeral_sympy_worker_async",
        _fake_timeout,
    )
    with pytest.raises(NumericCurveError) as exc_to:
        await plot_numeric_curves_async(["x**2"], x_range=[-2.0, 2.0])
    assert exc_to.value.status_code == 408
    assert exc_to.value.code == "timeout"


def test_numeric_curve_plotter_has_zero_host_sympy_or_matplotlib_imports() -> None:
    import ast

    from deeptutor.services.lab import numeric_curve_plotter

    src = Path(numeric_curve_plotter.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "sympy" not in imported
    assert "matplotlib" not in imported
    assert "subprocess" not in imported


@pytest.mark.asyncio
async def test_curve_regression_symmetric_grid_steep_zeros_endpoints_constants_and_nonpoly_poles() -> None:
    # 1) Symmetric grids with default even sample_count=180 must find exact global extrema at x=0
    for expr in ("cos(x)", "exp(-x**2)", "1/(x**2 + 1)"):
        res = await plot_numeric_curves_async([expr], x_range=[-3.0, 3.0], sample_count=180)
        assert res["verification_meta"]["elapsed_ms"] < 2000
        ext = res["verification_meta"]["exact_landmarks"]["extrema"]
        assert any(
            e["kind"] == "local_max" and abs(e["x"]) < 1e-6 and abs(e["y"] - 1.0) < 1e-6
            for e in ext
        ), f"Missed symmetric peak (0, 1) for {expr}: {ext}"

    # 2) Touching zero on symmetric grid: 1 - cos(x) finds BOTH local_min (0,0) and zero (0,0)
    touch = await plot_numeric_curves_async(["1 - cos(x)"], x_range=[-3.0, 3.0], sample_count=180)
    assert _nearest_err([z["x"] for z in touch["verification_meta"]["exact_landmarks"]["zeros"]], 0.0) < 1e-6
    assert any(
        e["kind"] == "local_min" and abs(e["x"]) < 1e-6 and abs(e["y"]) < 1e-6
        for e in touch["verification_meta"]["exact_landmarks"]["extrema"]
    )

    # 3) High-amplitude steep curve 1000*sin(x) must NOT drop zeros
    steep = await plot_numeric_curves_async(["1000*sin(x)"], x_range=[-4.0, 4.0], sample_count=180)
    steep_zs = [z["x"] for z in steep["verification_meta"]["exact_landmarks"]["zeros"]]
    for tz in (-math.pi, 0.0, math.pi):
        assert _nearest_err(steep_zs, tz) < 1e-6

    # 4) Right-endpoint zero sqrt(4-x) and domain-edge zero sqrt(x)
    r_end = await plot_numeric_curves_async(["sqrt(4 - x)"], x_range=[0.0, 4.0], sample_count=180)
    assert _nearest_err([z["x"] for z in r_end["verification_meta"]["exact_landmarks"]["zeros"]], 4.0) < 1e-6
    r_dom = await plot_numeric_curves_async(["sqrt(x)"], x_range=[-2.0, 4.0], sample_count=180)
    assert _nearest_err([z["x"] for z in r_dom["verification_meta"]["exact_landmarks"]["zeros"]], 0.0) < 1e-6

    # 5) Constant expressions ("0", ["x", "2"]) must never crash
    const_zero = await plot_numeric_curves_async(["0"], x_range=[-2.0, 2.0], sample_count=120)
    assert len(const_zero["curves"]) == 1
    x_vs_2 = await plot_numeric_curves_async(["x", "2"], x_range=[-3.0, 3.0], sample_count=140)
    assert any(
        abs(p["x"] - 2.0) < 1e-6 and abs(p["y"] - 2.0) < 1e-6
        for p in x_vs_2["verification_meta"]["exact_landmarks"]["intersections"]
    )

    # 6) Non-polynomial poles: tan(x) at ±pi/2 and 1/sin(x) at {-pi, 0, pi}
    tan_res = await plot_numeric_curves_async(["tan(x)"], x_range=[-4.0, 4.0], sample_count=180)
    tan_poles = [s["x"] for s in tan_res["verification_meta"]["exact_landmarks"]["singularities"] if s["kind"] == "pole"]
    assert _nearest_err(tan_poles, -math.pi / 2) < 1e-6
    assert _nearest_err(tan_poles, math.pi / 2) < 1e-6

    csc_res = await plot_numeric_curves_async(["1/sin(x)"], x_range=[-4.0, 4.0], sample_count=180)
    csc_poles = [s["x"] for s in csc_res["verification_meta"]["exact_landmarks"]["singularities"] if s["kind"] == "pole"]
    for tp in (-math.pi, 0.0, math.pi):
        assert _nearest_err(csc_poles, tp) < 1e-6

    # 7) Tangent intersection exp(x) vs x + 1 at (0, 1)
    tang = await plot_numeric_curves_async(["exp(x)", "x + 1"], x_range=[-2.0, 2.0], sample_count=180)
    assert any(
        abs(p["x"] - 0.0) < 1e-6 and abs(p["y"] - 1.0) < 1e-6
        for p in tang["verification_meta"]["exact_landmarks"]["intersections"]
    )

    # 8) All 1/x rendered points stay strictly within y_range (no SVG box overflow)
    inv_res = await plot_numeric_curves_async(["1/x"], x_range=[-4.0, 4.0], sample_count=180)
    ylo, yhi = inv_res["y_range"]
    assert all(ylo <= pt[1] <= yhi for c in inv_res["curves"] for pt in c["points"])


@pytest.mark.asyncio
async def test_curve_regression_parametric_shaded_dense_4_curves_and_exponent_bomb_bypasses() -> None:
    # 1) Parametric curve #1 + explicit polynomial #2 shaded must NOT crash with IndexError
    mix_shade = await plot_numeric_curves_async(
        [
            {"id": "p1", "kind": "parametric", "x_expr": "cos(t)", "y_expr": "sin(t)", "t_range": [0.0, 2 * math.pi]},
            {"id": "c2", "expr": "x**2"},
        ],
        x_range=[-2.0, 2.0],
        shaded_area={"curve_id": "c2", "x0": 0.0, "x1": 2.0},
        sample_count=160,
    )
    assert mix_shade["verification_meta"]["elapsed_ms"] < 2000
    assert abs(mix_shade["verification_meta"]["exact_landmarks"]["integral"]["value"] - (8.0 / 3.0)) < 1e-6

    # 2) Mixed explicit [-1, 1] + parametric circle centered at (2, 0) keeps parametric extrema at x=2
    mix_off = await plot_numeric_curves_async(
        [
            {"id": "e1", "expr": "x"},
            {"id": "p1", "kind": "parametric", "x_expr": "3*cos(t)+2", "y_expr": "3*sin(t)", "t_range": [0.0, 2 * math.pi]},
        ],
        x_range=[-1.0, 1.0],
        sample_count=160,
    )
    p_ext = [e for e in mix_off["verification_meta"]["exact_landmarks"]["extrema"] if e["curve_id"] == "p1"]
    assert any(abs(e["x"] - 2.0) < 1e-6 and abs(e["y"] - 3.0) < 1e-6 for e in p_ext)
    assert any(abs(e["x"] - 2.0) < 1e-6 and abs(e["y"] + 3.0) < 1e-6 for e in p_ext)

    # 3) Dense 4 transcendental curves + derivatives + shading succeeds <2s without AST cap failure
    dense = await plot_numeric_curves_async(
        [
            "tan(x)+sqrt(abs(x))",
            "asin(x/4)+acos(x/4)",
            "sinh(x/3)+cosh(x/3)+log(abs(x)+1)",
            "exp(-x**2)+floor(x)+ceil(x)+sign(x)",
        ],
        x_range=[-3.0, 3.0],
        shaded_area=[-1.0, 1.0],
        sample_count=160,
        include_derivatives=True,
    )
    assert dense["verification_meta"]["sympy_verified"] is True
    assert dense["verification_meta"]["elapsed_ms"] < 2000
    assert len(dense["curves"]) >= 4

    # 4) Duplicate curve IDs auto-disambiguated
    dup = await plot_numeric_curves_async(
        [{"id": "c1", "expr": "x"}, {"id": "c1", "expr": "x**2"}],
        x_range=[-2.0, 2.0],
        sample_count=140,
    )
    assert [c["id"] for c in dup["curves"]] == ["c1", "c1_2"]

    # 5) Exponent-bomb bypass payloads & division by constant 0 & non-finite timeout fail closed with 400
    for bad in ("10**(sin(0)+100000)", "((x+1)**25)**25", "((10**25)**25)", "1/0"):
        with pytest.raises(NumericCurveError) as exc_b:
            await plot_numeric_curves_async([bad], x_range=[-2.0, 2.0])
        assert exc_b.value.status_code == 400

    with pytest.raises(NumericCurveError) as exc_to:
        await plot_numeric_curves_async(["x"], timeout_s=float("nan"))
    assert exc_to.value.status_code == 400

    # Legitimate low-degree nested power (x**2 + 1)**2 remains allowed
    ok_pow = await plot_numeric_curves_async(["(x**2 + 1)**2"], x_range=[-2.0, 2.0], sample_count=140)
    assert ok_pow["verification_meta"]["sympy_verified"] is True


@pytest.mark.asyncio
async def test_lecture_closure_regression_templates_uniqueness_session_fallback_cubic_max_and_practice_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    from deeptutor.services.practice.lecture_closure import _build_subject_template_variant
    from deeptutor.services.practice.scheduler import schedule
    from deeptutor.services.practice.storage import PracticeStore

    # 1) All 10 subjects have 4 strictly distinct options, 4 question variations, and varied A/B/C/D answer keys
    for sid in TEN_SUBJECT_IDS:
        ans_keys = set()
        q_set = set()
        for seed_i in range(40):
            v = _build_subject_template_variant(sid, seed_key=f"sweep_{seed_i}", language="zh")
            vals = list(v["options"].values())
            assert len(vals) == 4 and len(set(vals)) == 4, f"Duplicate options for {sid}: {v['options']}"
            assert v["expected_answer"] in v["options"]
            ans_keys.add(v["expected_answer"])
            q_set.add(v["question"])
        assert len(q_set) == 4, f"Expected 4 distinct templates for {sid}, got {len(q_set)}"
        assert ans_keys == {"A", "B", "C", "D"}, f"Expected answer distribution across A-D for {sid}, got {ans_keys}"

    # 2) Non-existent whiteboard session_id safely falls back without raising Session not found,
    #    and cubic MAX question builds a local-maximum isomorphic variant
    db_file = tmp_path / "closure_reg.db"
    store = SQLiteSessionStore(db_path=db_file)
    res = await collect_lecture_wrong_question_and_variant(
        question="已知函数 f(x) = x^3 - 3x，求其极大值点的横坐标。",
        correct_answer="x = -1",
        user_answer="x = 1",
        subject_id="u_calc",
        session_id="wb_ephemeral_session_999",
        store=store,
    )
    assert res["fsrs_scheduled"] is True
    assert "极大值点" in res["isomorphic_variant"]["question"]
    assert res["isomorphic_variant"]["expected_answer"].startswith("x = -")

    # 3) PracticeStore reads captured mistake and FSRS-6 schedule advances cleanly
    ps = PracticeStore(db_file)
    ov = ps.overview("UTC")
    assert ov["total"] >= 1 and ov["mistakes"] >= 1
    with sqlite3.connect(db_file) as conn:
        conn.row_factory = sqlite3.Row
        row = dict(conn.execute("SELECT * FROM practice_review_state WHERE entry_id=?", (res["notebook_item_id"],)).fetchone())
    next_state = schedule(row, "good", now=row["due_at"])
    assert next_state["review_count"] == 1
    assert next_state["stability"] > 0

    # 4) allow_llm_variant=True populates answer/explanation from practice_verified_variants
    async def _fake_generate_variant(db_path: Path, entry_id: int, **_kwargs):
        with sqlite3.connect(db_path) as c:
            c.execute(
                """CREATE TABLE IF NOT EXISTS practice_verified_variants (
                    variant_id TEXT PRIMARY KEY, entry_id INTEGER NOT NULL, source_version TEXT NOT NULL, result_json TEXT NOT NULL
                )"""
            )
            rec = {
                "public": {"variant_id": "llm_var_1", "question": "LLM 变式题", "options": {"A": "1", "B": "2", "C": "3", "D": "4"}},
                "answer": "B",
                "explanation": "LLM 精确推导过程",
            }
            c.execute(
                "INSERT OR REPLACE INTO practice_verified_variants VALUES (?, ?, ?, ?)",
                ("llm_var_1", entry_id, "v1", json.dumps(rec, ensure_ascii=False)),
            )
            c.commit()
        return {
            "status": "ready",
            "variant_id": "llm_var_1",
            "question_mode": "choice",
            "question": "LLM 变式题",
            "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
            "hint": "检查系数",
            "verification_badge": "blind_solver_saquet",
        }

    monkeypatch.setattr(
        "deeptutor.services.practice.isomorphic_variant_service.generate_variant",
        _fake_generate_variant,
    )
    res_llm = await collect_lecture_wrong_question_and_variant(
        question="通用概念辨析题",
        subject_id="h_phys",
        allow_llm_variant=True,
        store=store,
    )
    assert res_llm["isomorphic_variant"]["generator_mode"] == "controlled_llm_variant"
    assert res_llm["isomorphic_variant"]["expected_answer"] == "B"
    assert "2" in res_llm["isomorphic_variant"]["accepted_variants"]
    assert res_llm["isomorphic_variant"]["explanation"] == "LLM 精确推导过程"

    # 5) Router exposes singularities in verification_summary and respects custom surface
    client = TestClient(_build_test_app())
    r_api = client.post(
        "/api/lab/numeric-curve",
        json={"expressions": ["1/x"], "x_range": [-3.0, 3.0], "surface": "practice"},
    )
    assert r_api.status_code == 200
    body = r_api.json()
    assert body["verification_summary"]["surface"] == "practice"
    assert any(q["label"] == "极点" for q in body["verification_summary"]["verified_quantities"])


@pytest.mark.asyncio
async def test_curve_worker_has_no_numpy_and_blocks_compound_exponent_bombs() -> None:
    from deeptutor.core.pure_math_sandbox import inspect_pure_math_python
    from deeptutor.services.lab.numeric_curve_plotter import (
        _build_worker_script,
        _parse_curve_inputs,
    )

    # 1) Worker script never imports numpy and always satisfies pure_math_sandbox AST limits
    for exprs, kw in (
        (["sin(x)/x"], {}),
        (["exp(-0.2*x)*cos(2*x)"], {}),
        (["x**3 - 3*x"], {"include_derivatives": True}),
    ):
        parsed = _parse_curve_inputs(exprs, x_range=(-4.0, 4.0), **kw)
        script = _build_worker_script(parsed, x_range=(-4.0, 4.0), sample_count=180, shade=None)
        assert "numpy" not in script
        assert inspect_pure_math_python(script).is_pure_math

    # 2) Compound constant & variable-mixed exponent bombs fail closed with HTTP 400
    compound_bombs = (
        "10**(sin(0) + 25*25*25*25)",
        "2**(cos(0) + 20*20*20)",
        "2**(sin(x) + 25*25)",
        "2**(x + 15 + 15)",
        "2**(10*(10*x))",
        "10**(exp(5))",
        "10**(1/0.01)",
        "((x+1)**(sin(0)+10))**(cos(0)+10)",
        "1/sin(0)",
    )
    client = TestClient(_build_test_app())
    for bomb in compound_bombs:
        with pytest.raises(NumericCurveError) as exc_info:
            await plot_numeric_curves_async([bomb], x_range=[-2.0, 2.0])
        assert exc_info.value.status_code == 400, f"Expected 400 for {bomb!r}"
        resp = client.post(
            "/api/lab/numeric-curve",
            json={"expressions": [bomb], "x_range": [-2.0, 2.0]},
        )
        assert resp.status_code == 400, f"HTTP endpoint failed to block {bomb!r}"

    # 3) Legitimate bounded variable/compound exponents still succeed cleanly
    for valid_expr in ("2**(-x)", "x**(sin(0) + 2)", "2**sin(x)"):
        ok_res = await plot_numeric_curves_async([valid_expr], x_range=[-2.0, 2.0], sample_count=140)
        assert ok_res["verification_meta"]["sympy_verified"] is True
        assert ok_res["verification_meta"]["elapsed_ms"] < 2000


@pytest.mark.asyncio
async def test_curve_even_poles_corner_extrema_and_derivative_pole_propagation() -> None:
    # 1) Even-order poles: 1/sin(x)**2 on [-4, 4] detects -pi, 0, pi (<1e-6) on even & odd grids
    for n_samples in (180, 181):
        res = await plot_numeric_curves_async(["1/sin(x)**2"], x_range=[-4.0, 4.0], sample_count=n_samples)
        assert res["verification_meta"]["elapsed_ms"] < 2000
        lm = res["verification_meta"]["exact_landmarks"]
        poles = [s["x"] for s in lm["singularities"] if s["kind"] == "pole"]
        assert len(poles) == 3, f"Expected 3 even-order poles for n={n_samples}, got {poles}"
        for truth_p in (-math.pi, 0.0, math.pi):
            assert _nearest_err(poles, truth_p) < 1e-6
        ext_xs = [e["x"] for e in lm["extrema"] if e["kind"] == "local_min"]
        assert _nearest_err(ext_xs, -math.pi / 2) < 1e-6
        assert _nearest_err(ext_xs, math.pi / 2) < 1e-6

    # 2) Corner minimum & touching zero: abs(x - 1.2345) on [-2, 4]
    corner = await plot_numeric_curves_async(["abs(x - 1.2345)"], x_range=[-2.0, 4.0], sample_count=180)
    assert corner["verification_meta"]["elapsed_ms"] < 2000
    c_lm = corner["verification_meta"]["exact_landmarks"]
    assert _nearest_err([z["x"] for z in c_lm["zeros"]], 1.2345) < 1e-6
    assert any(
        e["kind"] == "local_min" and abs(e["x"] - 1.2345) < 1e-6 and abs(e["y"]) < 1e-6
        for e in c_lm["extrema"]
    ), f"Missed corner minimum for abs(x - 1.2345): {c_lm}"

    # 3) Asymmetric corner minimum: abs(x - 1.2345) + 0.5*x
    asym = await plot_numeric_curves_async(["abs(x - 1.2345) + 0.5*x"], x_range=[-2.0, 4.0], sample_count=180)
    assert any(
        e["kind"] == "local_min" and abs(e["x"] - 1.2345) < 1e-6 and abs(e["y"] - 0.61725) < 1e-6
        for e in asym["verification_meta"]["exact_landmarks"]["extrema"]
    )

    # 4) Mixed corner minima + smooth maximum: abs(x**2 - 1)
    w_curve = await plot_numeric_curves_async(["abs(x**2 - 1)"], x_range=[-2.0, 2.0], sample_count=180)
    w_lm = w_curve["verification_meta"]["exact_landmarks"]
    assert _nearest_err([z["x"] for z in w_lm["zeros"]], -1.0) < 1e-6
    assert _nearest_err([z["x"] for z in w_lm["zeros"]], 1.0) < 1e-6
    assert any(e["kind"] == "local_max" and abs(e["x"]) < 1e-6 and abs(e["y"] - 1.0) < 1e-6 for e in w_lm["extrema"])

    # 5) Derivative pole propagation: tan(x) alongside 500*x (wide y_range) must still split d/dx(tan(x)) across ±pi/2
    tan_d = await plot_numeric_curves_async(
        ["tan(x)", "500*x"],
        x_range=[-4.0, 4.0],
        sample_count=180,
        include_derivatives=True,
    )
    assert tan_d["verification_meta"]["elapsed_ms"] < 2000
    deriv_segs = [c for c in tan_d["curves"] if c["id"].startswith("c1_deriv")]
    assert len(deriv_segs) >= 3, f"Expected derivative of tan(x) to split across ±pi/2, got {[c['id'] for c in deriv_segs]}"
    for seg in deriv_segs:
        xs_seg = [pt[0] for pt in seg["points"]]
        for pole_x in (-math.pi / 2, math.pi / 2):
            assert not (xs_seg[0] < pole_x < xs_seg[-1]), (
                f"Derivative segment {seg['id']} crossed pole {pole_x}: [{xs_seg[0]}, {xs_seg[-1]}]"
            )


@pytest.mark.asyncio
async def test_curve_blocks_var_denom_tan_log_exponent_bombs_and_handles_high_deg_poly_and_near_120_ast() -> None:
    import ast as _ast

    from deeptutor.core.pure_math_sandbox import inspect_pure_math_python
    from deeptutor.services.lab.numeric_curve_plotter import (
        _build_worker_script,
        _parse_curve_inputs,
    )

    # 1) Variable-cancellation & unbounded-call exponent bombs must fail closed with 400 (never 200 or 408)
    client = TestClient(_build_test_app())
    for bomb in (
        "10**(1 / (x - x + 0.0001))",
        "2**(10 / (x - x + 0.0001))",
        "(x + 1)**(1 / (x - x + 0.0001))",
        "(x + 1)**(10 / (x - x + 0.001))",
        "2**(tan(1.5707963 + x - x))",
        "2**(-5 * log(0.000001 * (x - x + 1)))",
        "10**(1 / abs(x - x + 0.0001))",
    ):
        with pytest.raises(NumericCurveError) as exc_info:
            await plot_numeric_curves_async([bomb], x_range=[-2.0, 2.0])
        assert exc_info.value.status_code == 400, f"Expected 400 for {bomb!r}"
        resp = client.post(
            "/api/lab/numeric-curve",
            json={"expressions": [bomb], "x_range": [-2.0, 2.0]},
        )
        assert resp.status_code == 400, f"HTTP endpoint failed to block {bomb!r}"

    # 2) High-degree polynomials (>16) fall back cleanly to numeric roots/extrema without Poly expansion timeout
    hi_poly = await plot_numeric_curves_async(["x**17 - x"], x_range=[-2.0, 2.0], sample_count=180)
    assert hi_poly["verification_meta"]["elapsed_ms"] < 2000
    hi_lm = hi_poly["verification_meta"]["exact_landmarks"]
    for tz in (-1.0, 0.0, 1.0):
        assert _nearest_err([z["x"] for z in hi_lm["zeros"]], tz) < 1e-6
    truth_c = (1.0 / 17.0) ** (1.0 / 16.0)
    assert _nearest_err([e["x"] for e in hi_lm["extrema"]], -truth_c) < 1e-6
    assert _nearest_err([e["x"] for e in hi_lm["extrema"]], truth_c) < 1e-6

    poly_prod = await plot_numeric_curves_async(
        ["(x + 1)**25 * (x + 2)**25 * (x + 3)**25"],
        x_range=[-4.0, 0.0],
        sample_count=140,
    )
    assert poly_prod["verification_meta"]["elapsed_ms"] < 2000

    # 3) Single valid 115-node expression (near MAX_EXPR_AST_NODES=120) with derivative stays <= 1500 worker AST nodes
    big_expr = (
        "sin(x)+cos(x)+tan(x/4)+exp(-x**2)+sqrt(abs(x)+1)+log(abs(x)+2)+"
        "atan(x)+tanh(x)+sinh(x/3)+cosh(x/3)+abs(x-1)+floor(x/2)"
    )
    assert 110 <= sum(1 for _ in _ast.walk(_ast.parse(big_expr, mode="eval"))) <= 120
    parsed = _parse_curve_inputs([big_expr], x_range=(-3.0, 3.0), include_derivatives=True)
    script = _build_worker_script(parsed, x_range=(-3.0, 3.0), sample_count=180, shade=None)
    assert inspect_pure_math_python(script).is_pure_math
    big_res = await plot_numeric_curves_async(
        [big_expr], x_range=[-3.0, 3.0], sample_count=180, include_derivatives=True
    )
    assert big_res["verification_meta"]["elapsed_ms"] < 2000
    assert len(big_res["curves"]) >= 2


@pytest.mark.asyncio
async def test_curve_boundary_poles_adaptive_simpson_shifted_corner_and_router_object_deriv() -> None:
    # 1) Boundary poles at x_range endpoints
    csc2_edge = await plot_numeric_curves_async(["1/sin(x)**2"], x_range=[0.0, 4.0], sample_count=180)
    csc2_poles = [s["x"] for s in csc2_edge["verification_meta"]["exact_landmarks"]["singularities"] if s["kind"] == "pole"]
    assert _nearest_err(csc2_poles, 0.0) < 1e-6
    assert _nearest_err(csc2_poles, math.pi) < 1e-6

    tan_edge = await plot_numeric_curves_async(["tan(x)"], x_range=[-math.pi / 2, math.pi / 2], sample_count=180)
    tan_poles = [s["x"] for s in tan_edge["verification_meta"]["exact_landmarks"]["singularities"] if s["kind"] == "pole"]
    assert _nearest_err(tan_poles, -math.pi / 2) < 1e-6
    assert _nearest_err(tan_poles, math.pi / 2) < 1e-6

    # 2) Scale/shift-invariant asymmetric corner minimum
    tiny_corner = await plot_numeric_curves_async(
        ["0.001*abs(x - 1.2345) + 0.0009*x + 100"], x_range=[-2.0, 4.0], sample_count=180
    )
    tc_ext = tiny_corner["verification_meta"]["exact_landmarks"]["extrema"]
    assert any(e["kind"] == "local_min" and abs(e["x"] - 1.2345) < 1e-6 for e in tc_ext)

    # 3) Adaptive Simpson quadrature achieves <1e-6 accuracy across corners and fast oscillations
    x = sp.Symbol("x", real=True)
    corner_int = await plot_numeric_curves_async(
        ["abs(x - 1.2345)"], x_range=[-2.0, 4.0], shaded_area=[0.0, 3.0], sample_count=180
    )
    truth_abs = float(sp.integrate(sp.Abs(x - sp.Rational("1.2345")), (x, 0, 3)).evalf(15))
    assert abs(corner_int["verification_meta"]["exact_landmarks"]["integral"]["value"] - truth_abs) < 1e-6

    osc_int = await plot_numeric_curves_async(
        ["sin(10*x)"], x_range=[0.0, 10.0], shaded_area=[0.0, 10.0], sample_count=180
    )
    truth_osc = float(sp.integrate(sp.sin(10 * x), (x, 0, 10)).evalf(15))
    assert abs(osc_int["verification_meta"]["exact_landmarks"]["integral"]["value"] - truth_osc) < 1e-6

    # 4) Mixed explicit + parametric expands x_range & retains parametric annotations; parametric-only omits bowtie shade
    mix_res = await plot_numeric_curves_async(
        [
            {"id": "e1", "expr": "x"},
            {"id": "p1", "kind": "parametric", "x_expr": "3*cos(t)+2", "y_expr": "3*sin(t)", "t_range": [0.0, 2 * math.pi]},
        ],
        x_range=[-1.0, 1.0],
        sample_count=140,
    )
    assert mix_res["x_range"][1] >= 5.0
    assert any(abs(a["x"] - 2.0) < 1e-4 and abs(a["y"] - 3.0) < 1e-4 for a in mix_res["annotations"])

    param_shade = await plot_numeric_curves_async(
        [{"id": "p1", "kind": "parametric", "x_expr": "cos(t)", "y_expr": "sin(t)", "t_range": [0.0, 2 * math.pi]}],
        x_range=[-2.0, 2.0],
        shaded_area=[-0.5, 0.5],
        sample_count=140,
    )
    assert param_shade["shaded_area"] is None

    # 5) Router object-form curve specs inherit top-level include_derivatives=True
    client = TestClient(_build_test_app())
    r_obj = client.post(
        "/api/lab/numeric-curve",
        json={
            "expressions": [{"id": "f", "expr": "x**3 - 3*x"}],
            "x_range": [-3.0, 3.0],
            "include_derivatives": True,
        },
    )
    assert r_obj.status_code == 200
    assert [c["id"] for c in r_obj.json()["curves"]] == ["f", "f_deriv"]


@pytest.mark.asyncio
async def test_lecture_closure_guards_quadratics_english_max_prob_fractions_and_units(tmp_path: Path) -> None:
    from deeptutor.services.practice.lecture_closure import (
        _build_subject_template_variant,
        _try_sympy_linear_perturbation,
    )

    # 1) Quadratic equation must NEVER be misclassified as linear
    store = SQLiteSessionStore(db_path=tmp_path / "quad_guard.db")
    q_res = await collect_lecture_wrong_question_and_variant(
        question="解一元二次方程 x^2 - 5x + 6 = 0",
        correct_answer="x = 2, 3",
        subject_id="j_math",
        store=store,
    )
    assert "一元一次方程" not in q_res["isomorphic_variant"]["question"]
    assert q_res["isomorphic_variant"]["generator_mode"] == "deterministic_subject_template"

    # 2) English "Determine the local maximum" must not match "min" inside "determine"
    en_max = _try_sympy_linear_perturbation(
        "Determine the local maximum of f(x) = x^3 - 3x",
        "x = -1",
        subject_id="u_calc",
        seed_key="en_max_1",
        language="en",
    )
    assert en_max is not None
    assert "local maximum" in en_max["question"]
    assert en_max["expected_answer"].startswith("x = -")

    # 3) Mentioning both max and min asks for stationary points
    both_ext = _try_sympy_linear_perturbation(
        "求函数 f(x) = x^3 - 3x 的极大值点与极小值点",
        "x = ±1",
        subject_id="u_calc",
        seed_key="both_1",
        language="zh",
    )
    assert both_ext is not None
    assert "驻点" in both_ext["question"]

    # 4) u_prob template produces only irreducible fractions (no "4/2", "6/2", "4/4", "6/4")
    for i in range(40):
        v = _build_subject_template_variant("u_prob", seed_key=f"prob_irred_{i}", language="zh")
        for opt_val in v["options"].values():
            if "/" in opt_val:
                num, den = (int(p) for p in opt_val.split("/", 1))
                assert math.gcd(num, den) == 1, f"Unreduced fraction {opt_val!r} in u_prob options"

    # 5) StemVerifyResult with value already ending in unit must not duplicate unit
    sr = StemVerifyResult(passed=True, tier="stem_physics", details={"expected": "12 N", "unit": "N"})
    summary = build_ten_subject_verification_summary("h_phys", stem_result=sr)
    assert summary["verified_quantities"] == [{"label": "expected", "value": "12 N", "unit": "", "exact": "12 N"}]




