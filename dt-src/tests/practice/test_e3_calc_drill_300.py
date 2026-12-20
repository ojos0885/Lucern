"""Comprehensive unit & API contract tests for E3 Track T1: Pure SymPy 300-Level Engine (`calc_drill`)."""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from deeptutor.api.contracts.responses.calc_drill import (
    CalcCurriculumResponse,
    CalcDispatchResponse,
    CalcGradeResponse,
    CalcSessionItem,
    CalcSessionResponse,
    CalcWeaknessRadarResponse,
)
from deeptutor.api.routers import calc_drill as calc_drill_router
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.models import KnowledgePoint, KnowledgeType, LearnerProfile, LearningModule, LearningProgress
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.calc_drill import (
    DEFAULT_UGLY_FILTER,
    CalcDrillStore,
    UglyNumberFilter,
    create_session_payload,
    generate_problem,
    get_curriculum_payload,
    get_weakness_radar_payload,
    grade_attempt,
    load_curriculum,
    resolve_dispatch_kc_ids,
)
from deeptutor.services.practice.calc_drill.generators import ALL_GENERATORS, GENERATOR_BY_ID
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry, read_database

SRC_ROOT = Path(__file__).resolve().parents[2]
CALC_DRILL_DIR = SRC_ROOT / "deeptutor" / "services" / "practice" / "calc_drill"


@pytest.fixture
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    SQLiteStoreRegistry.reset_all(runtime_home=True)
    yield tmp_path
    SQLiteStoreRegistry.reset_all(runtime_home=True)


# ---------------------------------------------------------------------------
# 1. Curriculum, Atlas Grounding & AST Boundaries
# ---------------------------------------------------------------------------


def test_curriculum_300_levels_counts_and_atlas_grounding() -> None:
    levels = load_curriculum()
    assert len(levels) == 300
    assert [lv.level_no for lv in levels] == list(range(1, 301))

    for lv in levels:
        assert lv.code == f"{lv.domain_id}-{lv.level_no:03d}"
        assert lv.generator_id in GENERATOR_BY_ID
        assert 1 <= lv.difficulty <= 5

    assert len({lv.generator_id for lv in levels}) == 36
    assert len(ALL_GENERATORS) == 36

    m1 = [lv for lv in levels if "M1" in lv.kaoyan_tracks]
    m2 = [lv for lv in levels if "M2" in lv.kaoyan_tracks]
    m3 = [lv for lv in levels if "M3" in lv.kaoyan_tracks]
    assert len(m1) == 300
    assert len(m2) == 260
    assert len(m3) == 272

    reg = get_atlas_registry()
    for lv in levels:
        kc = reg.get_kc(lv.atlas_kc_id)
        assert set(lv.kaoyan_tracks) <= set(kc.kaoyan_tracks), (
            f"Level {lv.level_no} tracks {lv.kaoyan_tracks} exceed atlas KC {lv.atlas_kc_id} tracks {kc.kaoyan_tracks}"
        )


def test_calc_drill_zero_top_level_sympy_and_headless_boundary() -> None:
    forbidden_headless = {"fastapi", "starlette", "httpx", "aiohttp", "electron"}
    forbidden_top = {"sympy", "mpmath", "pypdfium2", "jsonschema"}

    py_files = sorted(CALC_DRILL_DIR.rglob("*.py"))
    assert len(py_files) >= 14
    for fpath in py_files:
        if "__pycache__" in fpath.parts:
            continue
        src = fpath.read_text(encoding="utf-8")
        assert "sqlite3.connect(" not in src, f"Bare sqlite3.connect in {fpath}"
        assert 'mode="ro"' not in src and "mode='ro'" not in src, f"mode='ro' in {fpath}"
        tree = ast.parse(src, filename=str(fpath))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "deeptutor.api" and not alias.name.startswith("deeptutor.api.")
                    assert alias.name.split(".", 1)[0] not in forbidden_headless
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module != "deeptutor.api" and not node.module.startswith("deeptutor.api.")
                assert node.module.split(".", 1)[0] not in forbidden_headless
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".", 1)[0] not in forbidden_top, f"Top-level {alias.name} in {fpath}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".", 1)[0] not in forbidden_top, f"Top-level {node.module} in {fpath}"


def test_session_models_forbid_extra_fields_preventing_answer_leak() -> None:
    with pytest.raises(ValidationError):
        CalcSessionItem(
            item_index=0,
            seed=1,
            prompt_latex="x",
            prompt_zh="q",
            hint_zh="h",
            input_kind="number",
            expected_format_hint_zh="f",
            expected_answer="SECRET",  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        CalcSessionResponse(
            session_token="cds_1",
            level_no=1,
            track="M1",
            domain_id="D1",
            generator_id="lim_rationalize",
            atlas_kc_id="u_calc.u01.t05.s2",
            items=[],
            canonical_answer_latex="SECRET",  # type: ignore[call-arg]
        )


# ---------------------------------------------------------------------------
# 2. 36 Reverse-Constructed Generators: Uniqueness, UglyFilter & Speed
# ---------------------------------------------------------------------------


def test_all_36_generators_50_seeds_unique_clean_and_fast(isolated_home: Path) -> None:
    levels = load_curriculum()
    rep_level_by_gen: dict[str, int] = {}
    for lv in levels:
        rep_level_by_gen.setdefault(lv.generator_id, lv.level_no)
    assert len(rep_level_by_gen) == 36

    # Warm up SymPy import once so per-generation latency reflects steady-state runtime.
    _ = generate_problem(1, 0)

    for gen_id, lv_no in rep_level_by_gen.items():
        prompts: list[str] = []
        t0 = time.perf_counter()
        for seed in range(50):
            prob = generate_problem(lv_no, seed)
            assert prob.prompt_latex
            assert prob.expected_answer
            assert prob.expected_latex
            assert DEFAULT_UGLY_FILTER.is_clean_latex(prob.prompt_latex), f"{gen_id} prompt too long: {len(prob.prompt_latex)}"
            assert DEFAULT_UGLY_FILTER.is_clean_latex(prob.expected_latex), f"{gen_id} exp too long: {len(prob.expected_latex)}"
            prompts.append(prob.prompt_latex)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        avg_ms = elapsed_ms / 50.0
        assert avg_ms < 80.0, f"{gen_id} average generation {avg_ms:.2f}ms >= 80ms"
        unique_cnt = len(set(prompts))
        assert unique_cnt >= 35, f"{gen_id} yielded only {unique_cnt}/50 unique prompts across seeds 0..49"

        # Deterministic reproducibility + self-grading pass check on canonical seed
        p_a = generate_problem(lv_no, 17)
        p_b = generate_problem(lv_no, 17)
        assert p_a.prompt_latex == p_b.prompt_latex
        assert p_a.expected_answer == p_b.expected_answer

        res = grade_attempt(level_no=lv_no, seed=17, answer=p_a.expected_answer)
        assert res["passed"] is True, f"{gen_id} failed self-grade on seed=17: {p_a.expected_answer} -> {res}"
        assert res["mutates_learner_kc_state"] is False


def test_ugly_filter_rejects_bad_expressions() -> None:
    import sympy as sp

    flt = UglyNumberFilter()
    assert flt.is_clean_expr(sp.Rational(999, 999)) is True
    assert flt.is_clean_expr(sp.Rational(1000, 1)) is False
    assert flt.is_clean_expr(sp.Rational(1, 1000)) is False
    assert flt.is_clean_expr(sp.oo) is False
    assert flt.is_clean_expr(sp.zoo) is False
    assert flt.is_clean_expr(sp.nan) is False
    assert flt.is_clean_expr(sp.I) is False
    x = sp.Symbol("x")
    deep_rad = sp.sqrt(1 + sp.sqrt(2 + sp.sqrt(3 + x)))
    assert flt.is_clean_expr(deep_rad) is False
    too_many_terms = sum(sp.Symbol(f"a{i}") for i in range(15))
    assert flt.is_clean_expr(too_many_terms) is False


# ---------------------------------------------------------------------------
# 3. Misconceptions, Grading & Account-Level SQLite Persistence
# ---------------------------------------------------------------------------


def test_d3_canonical_misconceptions_missing_c_and_abs_ln(isolated_home: Path) -> None:
    # Find a seed for level 106 (indef_u_sub) or 129 (indef_partial_frac) that produces ln|...| + C
    target_lv = None
    target_seed = 0
    for lv_no in (129, 130, 106, 105):
        for s in range(30):
            p = generate_problem(lv_no, s)
            if r"\ln" in p.expected_latex and "|" in p.expected_latex:
                target_lv = lv_no
                target_seed = s
                break
        if target_lv is not None:
            break
    assert target_lv is not None

    prob = generate_problem(target_lv, target_seed)

    # 1. Missing +C -> uc_indef_const_c_missing
    no_c = prob.expected_answer.rsplit("+ C", 1)[0].strip()
    r_no_c = grade_attempt(level_no=target_lv, seed=target_seed, answer=no_c)
    assert r_no_c["passed"] is False
    assert r_no_c["misconception_code"] == "uc_indef_const_c_missing"
    assert r_no_c["zero_spoiler_hint_zh"]
    assert prob.expected_answer not in r_no_c["zero_spoiler_hint_zh"]

    # 2. Missing |...| on ln -> uc_antideriv_abs_ln_miss (never uc_ln_abs_missing)
    no_abs = (
        prob.expected_answer.replace(r"\left|", "(")
        .replace(r"\right|", ")")
        .replace("|", "(")
    )
    # Replace clean pairs of |...| with (...)
    import re

    no_abs = re.sub(r"\\ln\\left\|(.*?)\\right\|", r"\\ln(\1)", prob.expected_answer)
    if no_abs == prob.expected_answer:
        no_abs = re.sub(r"\\ln\|([^|]+)\|", r"\\ln(\1)", prob.expected_answer)
    r_no_abs = grade_attempt(level_no=target_lv, seed=target_seed, answer=no_abs)
    assert r_no_abs["passed"] is False
    assert r_no_abs["misconception_code"] == "uc_antideriv_abs_ln_miss"
    assert "uc_antideriv_abs_ln_miss" in MISCONCEPTION_TAXONOMY

    # 3. Exact valid answer passes
    r_ok = grade_attempt(level_no=target_lv, seed=target_seed, answer=prob.expected_answer)
    assert r_ok["passed"] is True
    assert r_ok["misconception_code"] is None


def test_account_level_sqlite_cross_workspace_and_zero_mastery_writes(isolated_home: Path) -> None:
    prob = generate_problem(1, 5)
    res1 = grade_attempt(
        level_no=1,
        seed=5,
        answer=prob.expected_answer,
        elapsed_sec=12.4,
        track="M1",
        workspace_id="ws_alpha",
    )
    assert res1["passed"] is True
    assert res1["level_progress"]["status"] == "completed"
    assert res1["level_progress"]["streak"] == 1
    assert res1["mutates_learner_kc_state"] is False

    # Switch workspace -> progress persists and reaches sticky 'mastered' on 2nd consecutive pass
    prob2 = generate_problem(1, 6)
    res2 = grade_attempt(
        level_no=1,
        seed=6,
        answer=prob2.expected_answer,
        elapsed_sec=9.1,
        track="M1",
        workspace_id="ws_beta",
    )
    assert res2["passed"] is True
    assert res2["level_progress"]["status"] == "mastered"
    assert res2["level_progress"]["streak"] == 2
    assert res2["level_progress"]["best_elapsed_sec"] == pytest.approx(9.1)

    # Later slip resets streak to 0 without erasing 'mastered'
    res3 = grade_attempt(
        level_no=1,
        seed=7,
        answer="999999",
        elapsed_sec=15.0,
        track="M1",
        workspace_id="ws_beta",
    )
    assert res3["passed"] is False
    assert res3["level_progress"]["streak"] == 0
    assert res3["level_progress"]["status"] == "mastered"

    store = CalcDrillStore()
    assert store.db_path.name == "calc_drill.sqlite3"
    assert store.db_path.parent.name == "learning_profile"
    with read_database(store.db_path) as conn:
        ver = conn.execute("SELECT version FROM lucern_store_versions WHERE feature='calc_drill'").fetchone()
        assert ver is not None and int(ver[0]) == 1
        row = conn.execute("SELECT last_workspace_id, status, attempts_count, pass_count FROM calc_level_progress WHERE level_no=1").fetchone()
        assert row == ("ws_beta", "mastered", 3, 2)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert "learner_kc_state" not in tables

    mastery_db = isolated_home / "data" / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    assert not mastery_db.exists()


# ---------------------------------------------------------------------------
# 4. API Router Contracts, Radar & Director Dispatch
# ---------------------------------------------------------------------------


def test_router_metadata_async_operation_ids_and_surfaces() -> None:
    routes = [r for r in calc_drill_router.router.routes if getattr(r, "methods", None)]
    assert len(routes) == 5
    op_ids = set()
    for r in routes:
        assert inspect.iscoroutinefunction(r.endpoint), f"{r.path} must be async def"
        assert r.operation_id
        op_ids.add(r.operation_id)
        assert (r.openapi_extra or {}).get("x-contract-surface") == "browser"
    assert op_ids == {
        "get_calc_drill_curriculum",
        "create_calc_drill_session",
        "grade_calc_drill_attempt",
        "get_calc_drill_weakness_radar",
        "dispatch_calc_drill_warmup",
    }


def test_api_endpoints_and_director_dispatch(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = FastAPI()
    app.include_router(calc_drill_router.router, prefix="/api/question-notebook/practice/calc-drill")
    client = TestClient(app)

    # 1. GET /curriculum
    r_m1 = client.get("/api/question-notebook/practice/calc-drill/curriculum?track=M1")
    assert r_m1.status_code == 200
    d_m1 = CalcCurriculumResponse.model_validate(r_m1.json())
    assert d_m1.total_levels == 300
    assert len(d_m1.domains) == 7

    r_m2 = client.get("/api/question-notebook/practice/calc-drill/curriculum?track=math2")
    assert r_m2.status_code == 200
    assert r_m2.json()["track"] == "M2"
    assert r_m2.json()["total_levels"] == 260

    r_m3 = client.get("/api/question-notebook/practice/calc-drill/curriculum?track=M3")
    assert r_m3.status_code == 200
    assert r_m3.json()["total_levels"] == 272

    assert client.get("/api/question-notebook/practice/calc-drill/curriculum?track=M9").status_code == 422

    # 2. POST /levels/{level_no}/session (zero answer leakage)
    assert client.post("/api/question-notebook/practice/calc-drill/levels/0/session", json={}).status_code == 422
    assert client.post("/api/question-notebook/practice/calc-drill/levels/301/session", json={}).status_code == 422

    r_sess = client.post(
        "/api/question-notebook/practice/calc-drill/levels/25/session",
        json={"track": "M1", "seed": 10, "count": 2},
    )
    assert r_sess.status_code == 200
    sess_body = r_sess.json()
    CalcSessionResponse.model_validate(sess_body)
    assert len(sess_body["items"]) == 2
    assert sess_body["items"][0]["seed"] == 10
    assert sess_body["items"][1]["seed"] == 10 + 7919
    for item in sess_body["items"]:
        assert "expected_answer" not in item
        assert "expected_latex" not in item

    # 3. POST /levels/{level_no}/grade + GET /weakness-radar
    # First submit a wrong '0' to Taylor cancel (level 25) -> uc_equiv_inf_in_sum
    r_wrong = client.post(
        "/api/question-notebook/practice/calc-drill/levels/25/grade",
        json={"seed": 10, "answer": "0", "elapsed_sec": 4.2, "track": "M1"},
    )
    assert r_wrong.status_code == 200
    g_wrong = CalcGradeResponse.model_validate(r_wrong.json())
    assert g_wrong.passed is False
    assert g_wrong.misconception_code == "uc_equiv_inf_in_sum"
    assert g_wrong.mutates_learner_kc_state is False

    prob25 = generate_problem(25, 10)
    r_ok = client.post(
        "/api/question-notebook/practice/calc-drill/levels/25/grade",
        json={"seed": 10, "answer": prob25.expected_answer, "elapsed_sec": 6.5, "track": "M1"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["passed"] is True

    r_radar = client.get("/api/question-notebook/practice/calc-drill/weakness-radar?track=M1")
    assert r_radar.status_code == 200
    radar = CalcWeaknessRadarResponse.model_validate(r_radar.json())
    assert radar.total_attempts == 2
    assert radar.overall_accuracy_pct == 50.0
    assert len(radar.top_slips) == 1
    assert radar.top_slips[0].misconception_code == "uc_equiv_inf_in_sum"
    assert 25 in radar.top_slips[0].recommended_levels

    # 4. POST /dispatch (traversal 400 before access 403, 404 missing path, 200 valid path)
    called_access = False

    def _spy_access(pid: str) -> None:
        nonlocal called_access
        called_access = True

    monkeypatch.setattr("deeptutor.multi_user.learning_access.assert_learning_path_access", _spy_access)
    for bad_pid in ("../escape", "a/b", "a\\b", "c:bad"):
        r_bad = client.post(
            "/api/question-notebook/practice/calc-drill/dispatch",
            json={"path_id": bad_pid, "levels": ["27"]},
        )
        assert r_bad.status_code == 400
    assert called_access is False

    def _deny_access(pid: str) -> None:
        raise PermissionError("Forbidden path")

    monkeypatch.setattr("deeptutor.multi_user.learning_access.assert_learning_path_access", _deny_access)
    r_403 = client.post(
        "/api/question-notebook/practice/calc-drill/dispatch",
        json={"path_id": "path_denied", "levels": ["27"]},
    )
    assert r_403.status_code == 403

    monkeypatch.setattr("deeptutor.multi_user.learning_access.assert_learning_path_access", lambda pid: None)
    r_404 = client.post(
        "/api/question-notebook/practice/calc-drill/dispatch",
        json={"path_id": "missing_path", "levels": ["27"]},
    )
    assert r_404.status_code == 404

    # Seed a valid learning path and test 200 dispatch
    lstore = LearningStore()
    reg = get_atlas_registry()
    kc = reg.get_kc("u_calc.u01.t05.s2")
    lstore.save(
        LearningProgress(
            book_id="path_calc_test",
            name="Calc Path",
            atlas_subject_id="u_calc",
            modules=[
                LearningModule(
                    id="u_calc.u01",
                    name="Limits",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id=kc.atlas_kc_id,
                            atlas_kc_id=kc.atlas_kc_id,
                            subject_id="u_calc",
                            module_id="u_calc.u01",
                            name=kc.name_zh,
                            type=KnowledgeType.PROCEDURE,
                            tier=kc.tier,
                        )
                    ],
                )
            ],
            learner_profile=LearnerProfile(kaoyan_track="M1"),
        )
    )

    resolved = resolve_dispatch_kc_ids(["27", "L027", "D1-027", "u_calc.u01.t05.s2", "65"])
    assert resolved == ["u_calc.u03.t08.s2", "u_calc.u01.t05.s2", "u_calc.u02.t07.s2"]

    r_disp = client.post(
        "/api/question-notebook/practice/calc-drill/dispatch",
        json={
            "path_id": "path_calc_test",
            "levels": ["27", "L065", "D1-001"],
            "duration_minutes": 12,
            "focus_slip_codes": ["uc_equiv_inf_in_sum"],
        },
    )
    assert r_disp.status_code == 200
    disp = CalcDispatchResponse.model_validate(r_disp.json())
    assert disp.dispatched is True
    assert disp.path_id == "path_calc_test"
    assert disp.injected_count == 3
    assert disp.director_session_id.startswith("dir_")
    assert "/learning/mastery/path_calc_test/sessions" in disp.launch_href


def test_d1_rationalize_and_squeeze_preserve_specific_misconception_codes(
    tmp_path: Path,
) -> None:
    """P1-1: D1-001 (LimRationalizeGenerator) and squeeze limits must not be
    misdiagnosed with check_limit_exact's generic one-sided e^{1/x} code."""
    store = CalcDrillStore(db_path=tmp_path / "d1_miscon.sqlite3")
    r_rat = grade_attempt(level_no=1, seed=1, answer="0", track="M1", store=store)
    assert r_rat["passed"] is False
    assert r_rat["misconception_code"] == "uc_limit_arith_exist_req"
    assert r_rat["misconception_code"] != "uc_one_sided_lim_sign"
    assert "e^{1/x}" not in r_rat["feedback_zh"]

    # Level 49 is LimSqueezeGenerator (uses check_limit_exact with uc_squeeze_mono_bound_miss)
    prob_sq = generate_problem(49, 1)
    assert prob_sq.generator_id == "lim_squeeze"
    r_sq = grade_attempt(level_no=49, seed=1, answer="99999", track="M1", store=store)
    assert r_sq["passed"] is False
    assert r_sq["misconception_code"] == "uc_squeeze_mono_bound_miss"


def test_every_drill_delivers_bilingual_instructions_without_an_answer_label() -> None:
    import re

    for level in load_curriculum():
        problem = generate_problem(level.level_no, level.canonical_seed)
        assert problem.prompt_en.strip() and problem.expected_format_hint_en.strip()
        assert problem.hint_en.strip() and problem.hint_zh.strip()
        assert not re.search(
            r"[\u4e00-\u9fff]",
            " ".join(
                (
                    problem.prompt_latex,
                    problem.prompt_en,
                    problem.hint_en,
                    problem.expected_format_hint_en,
                )
            ),
        ), level.code
        assert not re.search(
            r"答案[为是]|解得|直接.*得 pi/4|therefore the result|the answer is",
            problem.hint_zh + problem.hint_en,
            re.I,
        )


def test_unexplained_numeric_miss_recommends_a_check_without_inventing_steps(
    isolated_home: Path,
) -> None:
    level = load_curriculum()[0]
    problem = generate_problem(level.level_no, level.canonical_seed)
    attempt = grade_attempt(level_no=level.level_no, seed=level.canonical_seed, answer="1234567")
    assert not attempt["passed"]
    assert attempt["misconception_code"]
    assert attempt["expected_latex"] == ""
    assert attempt["zero_spoiler_hint_en"] == problem.hint_en
    assert attempt["zero_spoiler_hint_zh"] == problem.hint_zh
    assert "拆极限" not in attempt["feedback_zh"]
    assert "you split" not in attempt["feedback_en"].lower()
