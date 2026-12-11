"""Zero-pollution acceptance, red-team, AST boundary, and API tests for Orbit Micro-Quiz."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading as reading_router_mod
from deeptutor.api.routers import reading_general_ext_routes
from deeptutor.reading import ReadingStore
from deeptutor.reading.orbit_quiz import (
    check_orbit_paper_guard,
    ensure_orbit_schema,
    find_offline_page_orbit_prompt,
    get_page_orbit_prompt,
    submit_page_orbit_attempt,
)
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.path_service import PathService
from deeptutor.services.storage.sqlite_conn import open_sqlite


def _setup_reading_env(monkeypatch, tmp_path: Path) -> tuple[ReadingStore, Path]:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    store = ReadingStore(root=tmp_path / "data" / "reading")
    db_path = tmp_path / "data" / "chat_history.db"
    return store, db_path


def _ingest_textbook(
    store: ReadingStore,
    digest: str = "aa11bb22cc33dd44",
    *,
    units: list[str] | None = None,
    material_kind: str = "general",
):
    pages = units or [
        "Page 1: Limit definition states that for every epsilon > 0 there exists delta > 0 such that |f(x) - L| < epsilon.",
        "Page 2: Squeeze theorem says if g(x) <= f(x) <= h(x) and both outer limits equal L, then f(x) -> L.",
        "Page 3: Derivative is the limit of difference quotient (f(x+h)-f(x))/h as h -> 0.",
        "Page 4: Intermediate Value Theorem requires continuity on closed interval [a, b].",
        "Page 5: Fundamental Theorem of Calculus links differentiation and integration.",
    ]
    manifest = store.ingest_units(
        digest,
        filename="calculus_notes.txt",
        units=pages,
        title="Calculus Textbook",
        unit="page",
        material_kind=material_kind,
    )
    return manifest


def _write_kc_links(
    store: ReadingStore,
    material_id: str,
    links: list[dict[str, object]],
) -> None:
    path = store._state_path(material_id, "kc_links")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(links, ensure_ascii=False, indent=2), encoding="utf-8")


def _count_rows(conn, table: str) -> int:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    if row is None:
        return 0
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


# ── 1. Priority 1: Deterministic 0-LLM extraction & page-turn stability ──────


@pytest.mark.asyncio
async def test_priority1_atlas_bank_deterministic_zero_llm_and_zero_db_creation(
    monkeypatch, tmp_path: Path
) -> None:
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        manifest = _ingest_textbook(store)
        _write_kc_links(
            store,
            manifest.material_id,
            [
                {
                    "link_id": "tkc_p1",
                    "material_id": manifest.material_id,
                    "subject_id": "h_math",
                    "atlas_kc_id": "h_math.u01.t01.s1",
                    "kc_name_zh": "集合与元素",
                    "locator_from": 1,
                    "locator_to": 2,
                }
            ],
        )

        # Ensure Priority 1 never touches LLM even if allow_llm_generate=True
        async def fail_llm(**_kwargs):
            pytest.fail("Priority 1 must be 0-LLM")

        res1 = await get_page_orbit_prompt(
            store,
            manifest.material_id,
            1,
            allow_llm_generate=True,
            language="zh",
            db_path=db_path,
            llm_complete=fail_llm,
        )
        res2 = await get_page_orbit_prompt(
            store,
            manifest.material_id,
            1,
            allow_llm_generate=False,
            language="zh",
            db_path=db_path,
            llm_complete=fail_llm,
        )

        assert res1["has_prompt"] is True
        assert res1["prompt_source"] == "atlas_bank"
        assert res1["kc_id"] == "h_math.u01.t01.s1"
        assert res1["question"].strip() != ""
        assert res1["expected_answer"].strip() != ""
        assert res1["fsrs_polluted"] is False
        assert res1["mutates_verified_mastered"] is False
        assert res1["needs_model_config"] is False

        # Page-turn stability: same material + page => identical prompt_key & question
        assert res1["prompt_key"] == res2["prompt_key"]
        assert res1["question"] == res2["question"]
        assert res1["expected_answer"] == res2["expected_answer"]

        # Priority 1 creates 0 SQLite files
        assert not db_path.exists()
        assert not (store.root / "_catalog.sqlite3").exists()
    finally:
        PathService.reset_instance()


def test_priority1_variant_spec_and_feynman_card_fallbacks(
    monkeypatch, tmp_path: Path
) -> None:
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        manifest = _ingest_textbook(store)
        _write_kc_links(
            store,
            manifest.material_id,
            [
                {
                    "link_id": "tkc_var",
                    "material_id": manifest.material_id,
                    "subject_id": "h_math",
                    "atlas_kc_id": "h_math.u01.t01.s1",
                    "locator_from": 1,
                    "locator_to": 1,
                },
                {
                    "link_id": "tkc_feyn",
                    "material_id": manifest.material_id,
                    "subject_id": "j_math",
                    "atlas_kc_id": "j_math.u01.t01.s1",
                    "locator_from": 2,
                    "locator_to": 2,
                },
            ],
        )

        from deeptutor.learning.atlas import offline_tutor_store
        from deeptutor.learning.atlas.loader import get_atlas_registry

        reg = get_atlas_registry()
        monkeypatch.setattr(reg, "get_sub_kc_bank_spec", lambda _kc_id, *, seed=None: None)

        # Page 1: variant_spec hit (first variant has unresolved {unknown_param}, must skip to valid variant)
        monkeypatch.setattr(
            offline_tutor_store,
            "get_variant_specs",
            lambda kc_id: (
                [
                    {
                        "spec": {
                            "stem_zh": "Bad {unresolved_param}",
                            "final_answer": "42",
                        }
                    },
                    {
                        "spec": {
                            "stem_zh": "已知集合 $A=\\{1,2\\}$，元素 $1$ 与 $A$ 的关系是？",
                            "final_answer": "1 \\in A",
                            "explanation": "元素属于集合记作 \\in。",
                        }
                    },
                ]
                if kc_id == "h_math.u01.t01.s1"
                else []
            ),
        )
        p_var = find_offline_page_orbit_prompt(
            store, manifest.material_id, 1, language="zh", db_path=db_path
        )
        assert p_var["has_prompt"] is True
        assert p_var["prompt_source"] == "variant_spec"
        assert "1 \\in A" == p_var["expected_answer"]
        assert "{unresolved_param}" not in p_var["question"]

        # Page 2: no bank, no variants -> Feynman card fallback
        monkeypatch.setattr(
            offline_tutor_store,
            "get_feynman_card",
            lambda kc_id: (
                {
                    "name_zh": "有理数概念",
                    "intuition_30s_zh": "能写成两个整数之比 p/q (q!=0) 的数。",
                    "boundary_counterexample_zh": "π 和 √2 是无理数，不能表示为整数比。",
                }
                if kc_id == "j_math.u01.t01.s1"
                else None
            ),
        )
        p_feyn = find_offline_page_orbit_prompt(
            store, manifest.material_id, 2, language="zh", db_path=db_path
        )
        assert p_feyn["has_prompt"] is True
        assert p_feyn["prompt_source"] == "variant_spec"
        assert p_feyn["kc_name_zh"] in p_feyn["question"]
        assert "无理数" in p_feyn["expected_answer"]
    finally:
        PathService.reset_instance()


# ── 2. Priority 2: Material notebook_entries / OutcomeStore & 0 DB creation ─


def test_priority2_creates_zero_db_files_when_absent_and_hits_notebook_or_outcomes(
    monkeypatch, tmp_path: Path
) -> None:
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        manifest = _ingest_textbook(store)
        # No kc_links, no chat_history.db, no _catalog.sqlite3
        empty_res = find_offline_page_orbit_prompt(
            store, manifest.material_id, 2, language="zh", db_path=db_path
        )
        assert empty_res["has_prompt"] is False
        assert empty_res["fsrs_polluted"] is False
        assert empty_res["mutates_verified_mastered"] is False
        assert not db_path.exists(), "Priority 2 read must not create chat_history.db"
        assert not (store.root / "_catalog.sqlite3").exists(), (
            "Priority 2 read must not create _catalog.sqlite3"
        )

        # Seed notebook_entries matching material_id + locator=2
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(db_path) as conn:
            conn.execute(
                """CREATE TABLE notebook_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    origin_ref TEXT DEFAULT '',
                    material_id TEXT DEFAULT '',
                    question TEXT DEFAULT '',
                    correct_answer TEXT DEFAULT '',
                    explanation TEXT DEFAULT '',
                    section_id TEXT DEFAULT '',
                    section_title TEXT DEFAULT '',
                    knowledge_point_id TEXT DEFAULT '',
                    updated_at REAL DEFAULT 0
                )"""
            )
            conn.execute(
                """INSERT INTO notebook_entries
                   (origin_ref, material_id, question, correct_answer, explanation,
                    section_id, section_title, knowledge_point_id, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"reading:{manifest.material_id}:2",
                    manifest.material_id,
                    "夹逼定理的两个边界条件是什么？",
                    "左右两侧函数在同一趋近点具有相等极限 L。",
                    "若两侧极限不等，则无法确定中间函数极限。",
                    "p.2",
                    "第2页 夹逼定理",
                    "u_calc.squeeze_thm",
                    time.time(),
                ),
            )

        hit_nb = find_offline_page_orbit_prompt(
            store, manifest.material_id, 2, language="zh", db_path=db_path
        )
        assert hit_nb["has_prompt"] is True
        assert hit_nb["prompt_source"] == "material_notebook"
        assert "夹逼定理" in hit_nb["question"]
        assert hit_nb["kc_id"] == "u_calc.squeeze_thm"

        # Page 3 has no notebook_entry matching p.3; test OutcomeStore hit
        from deeptutor.reading.outcomes import OutcomeStore

        OutcomeStore(store).save(
            {
                "kind": "card",
                "title": "导数定义微测",
                "prompt": "导数定义中的极限形式是什么？",
                "body": "\\lim_{h\\to 0} \\frac{f(x+h)-f(x)}{h}",
                "sources": [{"material_id": manifest.material_id, "locator": 3}],
                "metadata": {"kp_id": "u_calc.deriv_def"},
            }
        )
        # Clear notebook_entries so fallback reaches OutcomeStore cleanly
        with open_sqlite(db_path) as conn:
            conn.execute("DELETE FROM notebook_entries")

        hit_outcome = find_offline_page_orbit_prompt(
            store, manifest.material_id, 3, language="zh", db_path=db_path
        )
        assert hit_outcome["has_prompt"] is True
        assert hit_outcome["prompt_source"] == "material_notebook"
        assert "导数定义" in hit_outcome["question"]
        assert hit_outcome["kc_id"] == "u_calc.deriv_def"
    finally:
        PathService.reset_instance()


# ── 3. Priority 3: On-demand LLM + grounding + LLMConfigError ───────────────


@pytest.mark.asyncio
async def test_priority3_llm_grounding_opt_in_and_needs_model_config(
    monkeypatch, tmp_path: Path
) -> None:
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        manifest = _ingest_textbook(store)
        calls: list[dict[str, object]] = []

        async def mock_llm(**kwargs):
            calls.append(kwargs)
            return json.dumps(
                {
                    "question": "According to page 1, what must exist for every epsilon > 0?",
                    "answer": "There exists delta > 0 such that |f(x) - L| < epsilon.",
                    "explanation": "This is the formal epsilon-delta definition of a limit.",
                    "evidence": "for every epsilon > 0 there exists delta > 0 such that |f(x) - L| < epsilon",
                }
            )

        # allow_llm_generate=False MUST NOT call LLM
        off_res = await get_page_orbit_prompt(
            store,
            manifest.material_id,
            1,
            allow_llm_generate=False,
            language="en",
            db_path=db_path,
            llm_complete=mock_llm,
        )
        assert off_res["has_prompt"] is False
        assert off_res["needs_model_config"] is False
        assert len(calls) == 0

        # allow_llm_generate=True calls LLM and verifies verbatim evidence grounding
        on_res = await get_page_orbit_prompt(
            store,
            manifest.material_id,
            1,
            allow_llm_generate=True,
            language="en",
            db_path=db_path,
            llm_complete=mock_llm,
        )
        assert len(calls) == 1
        assert on_res["has_prompt"] is True
        assert on_res["prompt_source"] == "on_demand_llm"
        assert "epsilon > 0" in on_res["source_excerpt"]
        assert on_res["fsrs_polluted"] is False
        assert on_res["mutates_verified_mastered"] is False

        # Grounding failure (hallucinated evidence) retries once and refuses ungrounded card
        bad_calls = 0

        async def ungrounded_llm(**_kwargs):
            nonlocal bad_calls
            bad_calls += 1
            return json.dumps(
                {
                    "question": "Fake question?",
                    "answer": "Fake answer.",
                    "explanation": "Fake explanation.",
                    "evidence": "completely fabricated sentence not present on page one",
                }
            )

        bad_res = await get_page_orbit_prompt(
            store,
            manifest.material_id,
            1,
            allow_llm_generate=True,
            language="en",
            db_path=db_path,
            llm_complete=ungrounded_llm,
        )
        assert bad_calls == 2
        assert bad_res["has_prompt"] is False

        # Unconfigured LLM returns needs_model_config=True gracefully
        from deeptutor.services.llm.exceptions import LLMConfigError

        def raise_no_cfg():
            raise LLMConfigError("No model configured")

        monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", raise_no_cfg)
        no_cfg_res = await get_page_orbit_prompt(
            store,
            manifest.material_id,
            1,
            allow_llm_generate=True,
            language="zh",
            db_path=db_path,
            llm_complete=None,
        )
        assert no_cfg_res["has_prompt"] is False
        assert no_cfg_res["needs_model_config"] is True
        assert no_cfg_res["fsrs_polluted"] is False
    finally:
        PathService.reset_instance()


# ── 4. Skipped / Revealed Firewall & Red-Team 5x Answered Opt-in Test ────────


def test_skipped_and_revealed_never_stage_cards_even_with_opt_in_fsrs_true(
    monkeypatch, tmp_path: Path
) -> None:
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        manifest = _ingest_textbook(store)
        with open_sqlite(db_path) as conn:
            ensure_cognition_schema(conn)

        snap = {
            "prompt_source": "atlas_bank",
            "kc_id": "u_calc.limit_def",
            "question": "What is the limit of sin(x)/x as x -> 0?",
            "expected_answer": "1",
            "explanation": "Standard trigonometric limit.",
            "sympy_expr": "1",
        }
        for action in ("skipped", "revealed"):
            resp = submit_page_orbit_attempt(
                store,
                manifest.material_id,
                1,
                prompt_key=f"orbit:{manifest.material_id}:1:atlas_bank:{action}",
                action=action,  # type: ignore[arg-type]
                user_answer="1",
                opt_in_fsrs=True,
                language="en",
                prompt_snapshot=snap,
                db_path=db_path,
            )
            assert resp["verdict"] == "none"
            assert resp["fsrs_opted_in"] is False
            assert resp["staged_card_id"] == ""
            assert resp["fsrs_polluted"] is False
            assert resp["mutates_verified_mastered"] is False

        with open_sqlite(db_path) as conn:
            assert _count_rows(conn, "practice_staged_cards") == 0
            assert _count_rows(conn, "cognitive_evidence_log") == 0
            assert _count_rows(conn, "reading_orbit_attempts") == 2
    finally:
        PathService.reset_instance()


def test_red_team_five_consecutive_answered_opt_ins_zero_cognition_and_fsrs_pollution(
    monkeypatch, tmp_path: Path
) -> None:
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        manifest = _ingest_textbook(store)
        now = time.time()
        kc_id = "u_calc.limit_def"
        with open_sqlite(db_path) as conn:
            ensure_cognition_schema(conn)
            conn.execute(
                """INSERT INTO cognitive_kcs
                   (kc_id, workspace_id, user_id, canonical_slug, display_name, domain_tag,
                    knowledge_type, status, origin_kind, refinement_tier, initial_prior, created_at, updated_at)
                   VALUES (?, 'default', 'local', ?, 'Limit Definition', 'u_calc',
                           'concept', 'active', 'practice', 'rule', 0.25, ?, ?)""",
                (kc_id, kc_id, now, now),
            )
            conn.execute(
                """INSERT INTO learner_kc_state
                   (workspace_id, user_id, kc_id, bkt_p_known, bkt_p_peak,
                    fsrs_stability_days, fsrs_card_state, fsrs_reps, fsrs_lapses, fsrs_consecutive_lapses,
                    verified_attempts, total_attempts, acquisition_score, epistemic_tier,
                    last_evidence_at, last_verified_at, updated_at)
                   VALUES ('default', 'local', ?, 0.42, 0.42,
                           3.5, 'learning', 1, 0, 0,
                           1, 1, 0.42, 'learning',
                           ?, ?, ?)""",
                (kc_id, now - 100.0, now - 100.0, now - 100.0),
            )

        with open_sqlite(db_path, row_factory=None) as conn:
            before_state = conn.execute(
                """SELECT epistemic_tier, bkt_p_known, acquisition_score, fsrs_stability_days,
                          verified_attempts, total_attempts, last_evidence_at
                   FROM learner_kc_state WHERE kc_id = ?""",
                (kc_id,),
            ).fetchone()
            assert _count_rows(conn, "cognitive_evidence_log") == 0

        for idx in range(1, 6):
            snap = {
                "prompt_source": "atlas_bank",
                "kc_id": kc_id,
                "question": f"Recall key condition #{idx} for limit?",
                "expected_answer": f"{idx + 1}",
                "explanation": f"Explanation {idx}",
                "sympy_expr": f"{idx + 1}",
            }
            resp = submit_page_orbit_attempt(
                store,
                manifest.material_id,
                idx,
                prompt_key=f"orbit:{manifest.material_id}:{idx}:atlas_bank:q{idx}",
                action="answered",
                user_answer=f"{idx + 1}",
                opt_in_fsrs=True,
                language="zh",
                prompt_snapshot=snap,
                db_path=db_path,
            )
            assert resp["verdict"] == "correct"
            assert resp["fsrs_opted_in"] is True
            assert resp["staged_card_id"].startswith("inbox_")
            assert resp["mutates_verified_mastered"] is False
            assert resp["fsrs_polluted"] is False

        with open_sqlite(db_path, row_factory=None) as conn:
            assert _count_rows(conn, "cognitive_evidence_log") == 0
            assert _count_rows(conn, "practice_review_state") == 0
            assert _count_rows(conn, "practice_review_events") == 0
            assert _count_rows(conn, "reading_orbit_attempts") == 5

            staged_rows = conn.execute(
                "SELECT source_kind, material_id, knowledge_point_id FROM practice_staged_cards"
            ).fetchall()
            assert len(staged_rows) == 5
            assert all(r[0] == "reading" for r in staged_rows)
            assert all(r[1] == manifest.material_id for r in staged_rows)

            after_state = conn.execute(
                """SELECT epistemic_tier, bkt_p_known, acquisition_score, fsrs_stability_days,
                          verified_attempts, total_attempts, last_evidence_at
                   FROM learner_kc_state WHERE kc_id = ?""",
                (kc_id,),
            ).fetchone()
            assert after_state == before_state
    finally:
        PathService.reset_instance()


# ── 5. Paper Guard (Blocked without opt-in; allowed with explicit opt-in) ───


def test_paper_guard_blocks_implicit_and_allows_explicit_opt_in_with_paper_source_kind(
    monkeypatch, tmp_path: Path
) -> None:
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        paper = _ingest_textbook(store, digest="ff11ee22dd33cc44", material_kind="paper")

        blocked = check_orbit_paper_guard(store, paper.material_id, explicit_opt_in=False)
        assert blocked.allowed is False
        assert blocked.material_kind == "paper"
        assert "paper_track_fsrs_suppressed" in blocked.suppressed_reason

        allowed = check_orbit_paper_guard(store, paper.material_id, explicit_opt_in=True)
        assert allowed.allowed is True
        assert allowed.material_kind == "paper"

        # Submitting with opt_in_fsrs=True on paper stages card with source_kind="paper"
        resp = submit_page_orbit_attempt(
            store,
            paper.material_id,
            1,
            prompt_key=f"orbit:{paper.material_id}:1:on_demand_llm:abc",
            action="answered",
            user_answer="attention mechanism",
            opt_in_fsrs=True,
            language="en",
            prompt_snapshot={
                "prompt_source": "on_demand_llm",
                "kc_id": "",
                "question": "What replaces recurrence in Transformer?",
                "expected_answer": "attention mechanism",
                "explanation": "Self-attention connects all positions directly.",
            },
            db_path=db_path,
        )
        assert resp["fsrs_opted_in"] is True
        assert resp["staged_card_id"].startswith("inbox_")
        assert resp["fsrs_polluted"] is False
        assert resp["mutates_verified_mastered"] is False

        with open_sqlite(db_path, row_factory=None) as conn:
            row = conn.execute(
                "SELECT source_kind FROM practice_staged_cards WHERE draft_id = ?",
                (resp["staged_card_id"],),
            ).fetchone()
            assert row is not None and row[0] == "paper"
            assert _count_rows(conn, "cognitive_evidence_log") == 0
    finally:
        PathService.reset_instance()


# ── 6. AST Static Check on orbit_quiz.py ─────────────────────────────────────


def test_orbit_quiz_ast_firewall_and_lazy_imports() -> None:
    orbit_path = Path(__file__).resolve().parents[2] / "deeptutor" / "reading" / "orbit_quiz.py"
    source = orbit_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(orbit_path))

    forbidden_tokens = {
        "cognitive_evidence_log",
        "learner_kc_state",
        "practice_review_state",
        "practice_review_events",
        "append_cognitive_evidence",
        "rebuild_kc_projections",
        "LearningStore",
        "PracticeStore",
    }
    for tok in forbidden_tokens:
        assert tok not in source, f"Forbidden token {tok!r} found in orbit_quiz.py"

    # Zero bare sqlite3.connect calls
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "connect":
                if isinstance(func.value, ast.Name) and func.value.id == "sqlite3":
                    pytest.fail("Bare sqlite3.connect() call found in orbit_quiz.py")
            if isinstance(func, ast.Name) and func.id == "connect":
                pytest.fail("Bare connect() call found in orbit_quiz.py")

    # Top-level module statements must NOT eagerly import heavy/store helpers
    top_level_imported_names: set[str] = set()
    top_level_imported_modules: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                top_level_imported_modules.add(alias.name)
                top_level_imported_names.add(alias.asname or alias.name)
        elif isinstance(stmt, ast.ImportFrom):
            mod = stmt.module or ""
            top_level_imported_modules.add(mod)
            for alias in stmt.names:
                top_level_imported_names.add(alias.asname or alias.name)

    for lazy_sym in (
        "grade_short_answer_pure",
        "stage_card_to_inbox",
        "get_atlas_registry",
        "offline_tutor_store",
        "OutcomeStore",
        "task_llm_scope",
    ):
        assert lazy_sym not in top_level_imported_names, (
            f"{lazy_sym} must not be imported at module top level in orbit_quiz.py"
        )
    for mod in top_level_imported_modules:
        assert not mod.startswith("deeptutor.learning.atlas"), f"Eager atlas import: {mod}"
        assert "quick_check_grader" not in mod, f"Eager quick_check_grader import: {mod}"
        assert "card_inbox" not in mod, f"Eager card_inbox import: {mod}"


# ── 7. 3-col legacy lucern_store_versions upgrade idempotency ────────────────


def test_legacy_three_col_lucern_store_versions_upgrade_idempotency(
    monkeypatch, tmp_path: Path
) -> None:
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        manifest = _ingest_textbook(store)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        initial_ts = 1700000000.0
        with open_sqlite(db_path) as conn:
            conn.execute(
                """CREATE TABLE lucern_store_versions (
                       feature TEXT PRIMARY KEY,
                       version INTEGER NOT NULL,
                       updated_at REAL NOT NULL
                   )"""
            )
            conn.execute(
                "INSERT INTO lucern_store_versions (feature, version, updated_at) VALUES (?, ?, ?)",
                ("stem_atlas_cognition", 1, initial_ts),
            )
            # Call ensure_orbit_schema twice — must be idempotent without OperationalError
            ensure_orbit_schema(conn)
            ensure_orbit_schema(conn)

        resp = submit_page_orbit_attempt(
            store,
            manifest.material_id,
            1,
            prompt_key=f"orbit:{manifest.material_id}:1:atlas_bank:x",
            action="skipped",
            opt_in_fsrs=False,
            db_path=db_path,
        )
        assert resp["fsrs_polluted"] is False

        with open_sqlite(db_path, row_factory=None) as conn:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(lucern_store_versions)").fetchall()]
            assert cols == ["feature", "version", "updated_at"]
            rows = {
                r[0]: (r[1], r[2])
                for r in conn.execute(
                    "SELECT feature, version, updated_at FROM lucern_store_versions"
                ).fetchall()
            }
            assert rows["stem_atlas_cognition"] == (1, initial_ts)
            assert rows["reading_orbit"][0] == 1
            assert rows["reading_orbit"][1] > initial_ts
    finally:
        PathService.reset_instance()


# ── 8. API Router: Fail-Closed ACL & locator < 1 rejection ───────────────────


def test_api_orbit_and_overlay_routes_acl_fail_closed_and_locator_validation(
    mu_isolated_root: Path, monkeypatch
) -> None:
    from deeptutor.api.main import app
    from deeptutor.api.routers import auth as auth_router
    from deeptutor.multi_user import grants as mu_grants
    from deeptutor.multi_user import identity as mu_identity
    from deeptutor.services import auth as auth_service

    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", "orbit-acl-test-secret-0123456789ab")

    mu_identity.save_user("admin_orb", auth_service.hash_password("admin-pass-1234"), role="admin")
    learner_rec = mu_identity.save_user(
        "learner_orb",
        auth_service.hash_password("learner-pass-1234"),
        role="user",
        preset="learner",
    )
    learner_uid = learner_rec["id"]
    headers = {
        "Authorization": f"Bearer {auth_service.create_token('learner_orb', 'user', learner_uid)}"
    }

    rstore = ReadingStore(root=mu_isolated_root / "data" / "reading")
    mat_allowed = rstore.ingest_units(
        "aaaa111122229999",
        filename="allowed.txt",
        units=["Allowed reading page text."],
        title="Allowed Book",
        unit="page",
    ).material_id
    mat_denied = rstore.ingest_units(
        "bbbb111122229999",
        filename="denied.txt",
        units=["Denied reading page text."],
        title="Denied Book",
        unit="page",
    ).material_id
    monkeypatch.setattr(reading_router_mod, "_store", lambda: rstore)

    grant_payload = mu_grants.learner_grant(learner_uid)
    grant_payload["learning_policy"]["allowed_surfaces"] = ["reading"]
    grant_payload["learning_policy"]["reading"] = {
        "material_ids": [mat_allowed],
        "allow_upload": False,
    }
    mu_grants.save_grant(learner_uid, grant_payload)

    client = TestClient(app)

    # locator < 1 must be rejected with 422 on all 3 endpoints
    assert client.get(f"/api/reading/materials/{mat_allowed}/pages/0/orbit-prompt", headers=headers).status_code == 422
    assert (
        client.post(
            f"/api/reading/materials/{mat_allowed}/pages/0/orbit-submit",
            headers=headers,
            json={"prompt_key": "k", "action": "skipped"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/reading/materials/{mat_allowed}/pages/0/bilingual-overlay",
            headers=headers,
            json={"target_lang": "zh", "force": False, "cache_only": True},
        ).status_code
        == 422
    )

    # Denied material must fail closed (403)
    assert (
        client.get(
            f"/api/reading/materials/{mat_denied}/pages/1/orbit-prompt",
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/reading/materials/{mat_denied}/pages/1/orbit-submit",
            headers=headers,
            json={"prompt_key": "k", "action": "skipped"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/reading/materials/{mat_denied}/pages/1/bilingual-overlay",
            headers=headers,
            json={"target_lang": "zh", "force": False, "cache_only": True},
        ).status_code
        == 403
    )

    # Allowed material succeeds cleanly
    ok_prompt = client.get(
        f"/api/reading/materials/{mat_allowed}/pages/1/orbit-prompt",
        headers=headers,
    )
    assert ok_prompt.status_code == 200
    assert ok_prompt.json()["fsrs_polluted"] is False
    assert ok_prompt.json()["mutates_verified_mastered"] is False

    ok_submit = client.post(
        f"/api/reading/materials/{mat_allowed}/pages/1/orbit-submit",
        headers=headers,
        json={"prompt_key": "orbit:test:1", "action": "skipped", "opt_in_fsrs": True},
    )
    assert ok_submit.status_code == 200
    assert ok_submit.json()["fsrs_opted_in"] is False
    assert ok_submit.json()["fsrs_polluted"] is False


def test_grade_short_answer_pure_english_prefix_negation_and_empty_rubric_opt_in(
    monkeypatch, tmp_path: Path
) -> None:
    from deeptutor.services.practice.quick_check_grader import grade_short_answer_pure

    # English conversational prefixes should be stripped so single-digit & LaTeX/SymPy equivalences work
    single_digit = grade_short_answer_pure("I think it is 2", expected_answer="2", language="en")
    assert single_digit["verdict"] == "correct", f"Expected 'correct', got {single_digit}"

    latex_equiv = grade_short_answer_pure(
        "I think it is 0.5", expected_answer=r"\frac{1}{2}", language="en"
    )
    assert latex_equiv["verdict"] == "correct", f"Expected 'correct', got {latex_equiv}"

    # English negation must NOT be graded as 'correct'
    negated = grade_short_answer_pure("I think it is not 42", expected_answer="42", language="en")
    assert negated["verdict"] != "correct", f"Negated answer falsely graded correct: {negated}"

    # Rubric-less prompt with opt_in_fsrs=True must not crash or stage a card
    store, db_path = _setup_reading_env(monkeypatch, tmp_path)
    try:
        manifest = _ingest_textbook(store, digest="cc11dd22ee33ff44")
        resp = submit_page_orbit_attempt(
            store,
            manifest.material_id,
            1,
            prompt_key=f"orbit:{manifest.material_id}:1:atlas_bank:no_rubric",
            action="answered",
            user_answer="some response",
            opt_in_fsrs=True,
            language="en",
            prompt_snapshot={
                "prompt_source": "atlas_bank",
                "kc_id": "u_calc.limit_def",
                "question": "Explain continuity intuitively.",
                "expected_answer": "",
                "explanation": "",
            },
            db_path=db_path,
        )
        assert resp["verdict"] == "uncertain"
        assert resp["fsrs_opted_in"] is False
        assert resp["staged_card_id"] == ""
        assert resp["fsrs_polluted"] is False
    finally:
        PathService.reset_instance()
