"""Tests for SQL 3 union/dedup, weak_candidates, overconfident_top5, Boundaries 5/6, cross-DB FSRS & PRAGMA guard."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import random
import sqlite3
import time

import pytest

from deeptutor.learning import storage as learning_storage
from deeptutor.learning.models import (
    DetourFrame,
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.learning.scheduler import fsrs_power_forgetting_curve, fsrs_step_specimen_memory
from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.cognition.schema import ensure_cognition_schema, project_stem_atlas_to_cognition
from deeptutor.services.cognition.store import append_cognitive_evidence
from deeptutor.services.practice import fsrs_optimizer_local as fsrs_opt
from deeptutor.services.practice.review_workbench import (
    get_subject_diagnosis,
    launch_prereq_detour,
)
from deeptutor.services.practice.scheduler import DAY
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_sql3_cognition_union_dedup_weak_candidates_and_overconfident_top5(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    lstore = learning_storage.LearningStore(root=tmp_path / "learn")
    monkeypatch.setattr(learning_storage, "LearningStore", lambda *a, **k: lstore)

    db_path = tmp_path / "diag_union.db"
    store = SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        ensure_cognition_schema(conn)
        project_stem_atlas_to_cognition(conn)
        conn.commit()

    async def _seed_card() -> int:
        await store.ensure_notebook_session("sess_u", "Calc")
        await store.upsert_notebook_entries(
            "sess_u",
            [
                {
                    "question_id": "q_u1",
                    "question": "d/dx sin(2x)",
                    "question_type": "choice",
                    "options": {"A": "2cos(2x)", "B": "cos(2x)"},
                    "correct_answer": "A",
                    "is_correct": False,
                    "knowledge_point_id": "u_calc.u03.t01.s1",
                    "subject_id": "u_calc",
                    "module_id": "u_calc.u03",
                }
            ],
        )
        row = await store.find_notebook_entry("sess_u", "q_u1")
        assert row is not None
        return int(row["id"])

    eid = asyncio.run(_seed_card())
    now = 1_785_200_000.0
    pstore = PracticeStore(db_path)

    # 1. Practice review with CBM hypercorrection trap (mirrored into both tables)
    pstore.review(
        eid,
        "req_u_trap_1",
        0,
        "again",
        "B",
        now=now - 300,
        confidence="certain",
    )

    # 2. Cognition-only placement/mastery_path attempts (no notebook_entries card!)
    user, workspace = scope_keys(None, None)
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        # Placement failure on u_calc.u02.t01.s1 (which has prereqs in u_calc.u01!)
        append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "event_id": "plc_fail_m2k1",
                "kc_id": "u_calc.u02.t01.s1",
                "source_brain": "mastery_path",
                "source_ref_id": "placement:sess_1:1",
                "event_kind": "quiz_attempt",
                "is_correct": 0,
                "grading_tier": "deterministic",
                "confidence": "certain",
                "observed_at": now - 200,
            },
        )
        # Placement pass on u_calc.u01.t02.s1 (independent)
        append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "event_id": "plc_pass_m1k1",
                "kc_id": "u_calc.u01.t02.s1",
                "source_brain": "mastery_path",
                "source_ref_id": "placement:sess_1:2",
                "event_kind": "quiz_attempt",
                "is_correct": 1,
                "grading_tier": "deterministic",
                "confidence": "certain",
                "observed_at": now - 100,
            },
        )
        conn.commit()

    diag = get_subject_diagnosis(db_path, subject_id="u_calc", days=30, now=now)
    # 1 practice review (wrong) + 2 cognition-only attempts (1 wrong, 1 right) = 3 (no double count!)
    assert diag["kpis"]["independent_graded"] == 3
    assert diag["kpis"]["independent_accuracy_pct"] == 33.3
    assert "confidence" in diag["kpis"] and "confidence_tier" in diag["kpis"]

    mods_by_id = {m["module_id"]: m for m in diag["modules"]}
    assert mods_by_id["u_calc.u01"]["evidence_counts"]["independent"] >= 1
    assert mods_by_id["u_calc.u02"]["evidence_counts"]["unmastered"] >= 1
    assert mods_by_id["u_calc.u03"]["evidence_counts"]["unmastered"] >= 1

    # Cognition-only weak KC u_calc.u02.t01.s1 populates prereq_root_causes
    assert any(rc["weak_kc_id"] == "u_calc.u02.t01.s1" for rc in diag["prereq_root_causes"])

    # overconfident_top5 ranks KCs with CBM hypercorrection traps
    trap_kcs = [item["kc_id"] for item in diag["overconfident_top5"]]
    assert "u_calc.u03.t01.s1" in trap_kcs
    assert "u_calc.u02.t01.s1" in trap_kcs
    assert "u_calc.u01.t02.s1" not in trap_kcs


def test_detour_boundaries_5_and_6_zero_side_effects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    lstore = learning_storage.LearningStore(root=tmp_path / "learn")
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda *a, **k: lstore)

    # Find an atlas subject & KCs from real registry
    from deeptutor.learning.atlas.loader import get_atlas_registry

    reg = get_atlas_registry()
    # Pick a KC with a prerequisite in u_calc (e.g. u_calc.u02.t01.s1 -> prereq in u01) and a downstream KC
    parent_kc = reg.get_kc("u_calc.u02.t01.s1")
    assert parent_kc.prerequisite_ids
    valid_prereq_id = parent_kc.prerequisite_ids[0]
    dependents = reg.get_dependents("u_calc.u02.t01.s1")
    forward_kc_id = dependents[0] if dependents else "u_calc.u05.t01.s1"

    prog = LearningProgress(
        book_id="calc_b56",
        name="Calc B56",
        atlas_subject_id="u_calc",
        active_kp_id="u_calc.u02.t01.s1",
        active_unfolded_tiers=["A"],
        folded_kc_ids=[valid_prereq_id],
        completed_detour_kc_ids=[forward_kc_id, valid_prereq_id],
        detour_deferred_atlas_ids={forward_kc_id: time.time() + 3600},
        modules=[
            LearningModule(
                id="u_calc.u01",
                name="M1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id=valid_prereq_id,
                        name="Prereq",
                        type=KnowledgeType.CONCEPT,
                        module_id="u_calc.u01",
                        atlas_kc_id=valid_prereq_id,
                        tier="A",
                    )
                ],
            ),
            LearningModule(
                id="u_calc.u02",
                name="M2",
                order=2,
                knowledge_points=[
                    KnowledgePoint(
                        id="u_calc.u02.t01.s1",
                        name="Parent",
                        type=KnowledgeType.CONCEPT,
                        module_id="u_calc.u02",
                        atlas_kc_id="u_calc.u02.t01.s1",
                        prerequisite_ids=[valid_prereq_id],
                        tier="A",
                    )
                ],
            ),
        ],
        detour_stack=[
            DetourFrame(
                detour_id="dt_existing_folded",
                target_atlas_kc_id=valid_prereq_id,
                target_name_zh="Already In Stack Folded",
                parent_kp_id="u_calc.u02.t01.s1",
                depth=1,
            )
        ],
    )
    lstore.save(prog)

    # Boundary 5 BEFORE Boundary 1: folded target returns folded_tier_blocked even if in detour_stack!
    res_b5 = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id=valid_prereq_id,
        path_id="calc_b56",
        parent_kp_id="u_calc.u02.t01.s1",
    )
    assert res_b5["launched"] is False
    assert res_b5["status"] == "folded_tier_blocked"
    reloaded_b5 = lstore.load("calc_b56")
    assert reloaded_b5 is not None
    assert valid_prereq_id in reloaded_b5.completed_detour_kc_ids  # zero mutation!

    # Boundary 6: forward / non-ancestor target returns forward_target_blocked with zero side effects
    res_b6_fwd = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id=forward_kc_id,
        path_id="calc_b56",
        parent_kp_id="u_calc.u02.t01.s1",
        enforce_backward_only=True,
    )
    assert res_b6_fwd["launched"] is False
    assert res_b6_fwd["status"] == "forward_target_blocked"
    reloaded_b6 = lstore.load("calc_b56")
    assert reloaded_b6 is not None
    assert forward_kc_id in reloaded_b6.completed_detour_kc_ids
    assert forward_kc_id in reloaded_b6.detour_deferred_atlas_ids

    # Wrong-track target (e.g. h_bio KC on u_calc path) also blocked when enforce_backward_only=True
    res_b6_track = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id="h_bio.u01.t01.s1",
        path_id="calc_b56",
        parent_kp_id="u_calc.u02.t01.s1",
        enforce_backward_only=True,
    )
    assert res_b6_track["launched"] is False
    assert res_b6_track["status"] == "forward_target_blocked"

    # Unfold valid_prereq_id -> valid backward prereq pushes cleanly & prunes stale folded frames
    reloaded_b6.folded_kc_ids = []
    reloaded_b6.detour_stack = []
    lstore.save(reloaded_b6)
    res_ok = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id=valid_prereq_id,
        path_id="calc_b56",
        parent_kp_id="u_calc.u02.t01.s1",
    )
    assert res_ok["launched"] is True
    assert res_ok["status"] == "pushed"


def test_cross_workspace_fsrs_aggregation_and_legacy_pragma_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.multi_user import paths as multi_paths
    from deeptutor.services.path_service import PathService
    from deeptutor.services.workspace import service as ws_service_mod
    from deeptutor.services.workspace.context import workspace_context

    data_root = tmp_path / "data"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_root))
    monkeypatch.setattr(PathService, "_instance", None)
    monkeypatch.setattr(multi_paths, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(multi_paths, "ADMIN_WORKSPACE_ROOT", data_root)
    monkeypatch.setattr(multi_paths, "USERS_ROOT", data_root / "users")
    monkeypatch.setattr(multi_paths, "SYSTEM_ROOT", data_root / "system")
    monkeypatch.setattr(multi_paths, "_path_services", {})
    monkeypatch.setattr("deeptutor.services.session.sqlite_store._instances", {})
    fresh_svc = ws_service_mod.ContentWorkspaceService()
    monkeypatch.setattr(ws_service_mod, "_service", fresh_svc)
    monkeypatch.setattr("deeptutor.services.workspace.get_content_workspace_service", lambda: fresh_svc)
    monkeypatch.setattr("deeptutor.services.workspace.navigation.get_content_workspace_service", lambda: fresh_svc)
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )

    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    ws_a = fresh_svc.ensure_subject_workspace("u_calc", "Calc WS")["workspace_id"]
    ws_b = fresh_svc.ensure_subject_workspace("u_linalg", "LinAlg WS")["workspace_id"]

    true_w = (
        0.15, 0.35, 0.70, 2.20,
        6.50, 0.70, 2.20, 0.05,
        0.78, 0.25, 0.60,
        0.95, 0.20, 0.30, 1.20,
        0.35, 1.60, 0.25, 0.15,
        0.08, 0.45,
    )
    rng = random.Random(20261201)
    base_t = 1_785_300_000.0

    def _seed_ws(ws_id: str, n_cards: int) -> Path:
        with workspace_context(ws_id):
            s = SQLiteSessionStore()
            asyncio.run(s.ensure_notebook_session("sess_fsrs", "FSRS"))
            asyncio.run(
                s.upsert_notebook_entries(
                    "sess_fsrs",
                    [
                        {
                            "question_id": f"q_{i}",
                            "question": f"Q {i}",
                            "question_type": "fill_blank",
                            "options": {},
                            "correct_answer": str(i),
                            "is_correct": False,
                            "knowledge_point_id": "shared_kc_id",
                        }
                        for i in range(n_cards)
                    ],
                )
            )
            with sqlite3.connect(s.db_path) as conn:
                conn.row_factory = sqlite3.Row
                initialize_practice(conn)
                eids = [int(r["id"]) for r in conn.execute("SELECT id FROM notebook_entries ORDER BY id").fetchall()]
                seq = 0
                for cid in eids:
                    ts = base_t + rng.uniform(0, 2.0) * DAY
                    st = true_w[2]
                    dn = 0.45
                    seq += 1
                    conn.execute(
                        """INSERT INTO practice_review_events(
                            request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
                        ) VALUES (?, ?, 'good', 'ok', ?, ?, 0, 0)""",
                        (f"{ws_id}_{seq}", cid, ts, json.dumps({"correct": True, "self_report": False})),
                    )
                    for _ in range(5):
                        gap = rng.choice([2.0, 3.0, 5.0, 8.0])
                        ts += gap * DAY
                        rec = rng.random() < fsrs_power_forgetting_curve(gap, st, decay=-true_w[20])
                        g = 3 if rec else 1
                        st, dn, _ = fsrs_step_specimen_memory(
                            stability_days=st,
                            difficulty_norm=dn,
                            elapsed_days=gap,
                            grade=g,
                            weights=true_w,
                        )
                        seq += 1
                        conn.execute(
                            """INSERT INTO practice_review_events(
                                request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
                            ) VALUES (?, ?, ?, 'ok', ?, ?, 0, 0)""",
                            (
                                f"{ws_id}_{seq}",
                                cid,
                                "good" if rec else "again",
                                ts,
                                json.dumps({"correct": rec, "self_report": False}),
                            ),
                        )
                conn.commit()
            return Path(s.db_path)

    # 38 cards * 6 reviews = 228 per workspace (< 400 individually, 456 >= 400 combined!)
    # Both DBs intentionally share integer entry_ids 1..38
    db_a = _seed_ws(ws_a, 38)
    db_b = _seed_ws(ws_b, 38)

    # Single DB alone is below 400 threshold
    prof_single = fsrs_opt.get_personalized_fsrs_profile(db_a, aggregate_all=False)
    assert prof_single["valid_reviews"] == 228

    # Cross-DB aggregation reaches 456 >= 400 and fits unified weights!
    histories, total_valid = fsrs_opt.extract_cross_workspace_card_histories()
    assert total_valid == 456
    assert len(histories) == 76  # 38 + 38 distinct (ws_id, kc_id, entry_id) sequences

    prof_agg = fsrs_opt.fit_personalized_fsrs_weights(db_a, now=base_t + 60 * DAY)
    assert prof_agg["valid_reviews"] == 456
    assert prof_agg["active"] is True
    assert prof_agg["personalized_holdout_log_loss"] < prof_agg["default_holdout_log_loss"]

    # Unified cache returns fitted weights for db_b AND db_path=None
    w_none = fsrs_opt.get_cached_personalized_weights(None, aggregate_all=True)
    w_b = fsrs_opt.get_cached_personalized_weights(db_b, aggregate_all=True)
    assert w_none is not None and w_b is not None and w_none == w_b

    # Legacy notebook_entries schema without `subject_id` column: grade_recall_draft PRAGMA guard succeeds
    legacy_db = tmp_path / "legacy_nb.db"
    with sqlite3.connect(legacy_db) as lconn:
        lconn.executescript(
            """
            CREATE TABLE sessions (id TEXT PRIMARY KEY, deleted_at REAL);
            CREATE TABLE notebook_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                question_id TEXT,
                question TEXT,
                options_json TEXT,
                correct_answer TEXT,
                explanation TEXT,
                question_type TEXT,
                material_title TEXT,
                section_title TEXT,
                knowledge_point_id TEXT,
                is_correct INTEGER,
                resolved INTEGER DEFAULT 0,
                result TEXT DEFAULT 'ungraded',
                origin_type TEXT DEFAULT 'manual',
                source TEXT DEFAULT 'manual',
                created_at REAL DEFAULT 0,
                updated_at REAL DEFAULT 0
            );
            """
        )
        initialize_practice(lconn)
        lconn.execute(
            """INSERT INTO notebook_entries(
                id, question_id, question, options_json, correct_answer, explanation,
                question_type, material_title, section_title, knowledge_point_id
            ) VALUES (1, 'lq1', 'd/dx sin(3x)', ?, 'A', '', 'choice', 'Calc', 'Chain Rule', 'u_calc.m3.k3')""",
            (json.dumps({"A": "3cos(3x)", "B": "cos(3x)"}),),
        )
        lconn.commit()
    res_draft = PracticeStore(legacy_db).grade_recall_draft(1, "cos(3x)", now=base_t)
    assert res_draft["verdict"] == "distractor"
    assert res_draft["matched_key"] == "B"


def test_get_cached_personalized_weights_cross_db_fitted_at_and_reset_priority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Finding 1: get_cached_personalized_weights compares fitted_at/reset across local + active workspace DBs."""
    from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS, normalize_fsrs_weights

    fsrs_opt._WEIGHT_CACHE.clear()
    fsrs_opt._PROFILE_META_CACHE.clear()

    db_local = tmp_path / "ws_local.db"
    db_remote = tmp_path / "ws_remote.db"
    db_isolated = tmp_path / "ws_isolated.db"

    # Exercise recency with valid profiles. Out-of-range vectors are rejected as a unit.
    w_stale = [*DEFAULT_FSRS_WEIGHTS[:20], 0.25]
    w_fresh = [*DEFAULT_FSRS_WEIGHTS[:20], 0.35]
    w_after_reset = [*DEFAULT_FSRS_WEIGHTS[:20], 0.55]
    exp_fresh = normalize_fsrs_weights(fsrs_opt._clamp_weights(w_fresh))
    exp_after_reset = normalize_fsrs_weights(fsrs_opt._clamp_weights(w_after_reset))

    for dbp, w, ts in ((db_local, w_stale, 1000.0), (db_remote, w_fresh, 2000.0)):
        with sqlite3.connect(dbp) as conn:
            fsrs_opt.ensure_personalized_fsrs_table(conn)
            conn.execute(
                """INSERT INTO practice_personalized_fsrs(
                    singleton_id, active, weights_json, valid_reviews_at_fit,
                    default_holdout_log_loss, personalized_holdout_log_loss, fitted_at, reset_at
                ) VALUES (1, 1, ?, 500, 0.50, 0.40, ?, NULL)""",
                (json.dumps(w), ts),
            )
            conn.commit()

    monkeypatch.setattr(
        fsrs_opt,
        "_discover_active_workspace_dbs",
        lambda: [("ws_local", db_local), ("ws_remote", db_remote)],
    )

    # 1. Stale local weights (fitted_at=1000) must NOT shadow newer remote weights (fitted_at=2000)
    assert fsrs_opt.get_cached_personalized_weights(db_local) == exp_fresh
    assert fsrs_opt.get_cached_personalized_weights(None) == exp_fresh

    # 2. A newer reset in another DB (reset_at=2500) must NOT fall back to older stale weights (fitted_at=1000/2000)
    fsrs_opt.reset_personalized_fsrs_weights(db_remote, now=2500.0)
    assert fsrs_opt.get_cached_personalized_weights(db_local) is None
    assert fsrs_opt.get_cached_personalized_weights(None) is None
    assert fsrs_opt.get_active_fsrs_weights(db_local) == tuple(DEFAULT_FSRS_WEIGHTS)

    # 3. An empty/cleared weights marker with newest fitted_at also returns None rather than stale weights
    with sqlite3.connect(db_remote) as conn:
        conn.execute(
            "UPDATE practice_personalized_fsrs SET active = 1, weights_json = '[]', fitted_at = 2600.0, reset_at = NULL WHERE singleton_id = 1"
        )
        conn.commit()
    fsrs_opt._WEIGHT_CACHE.clear()
    fsrs_opt._PROFILE_META_CACHE.clear()
    assert fsrs_opt.get_cached_personalized_weights(db_local) is None

    # 4. A newer fit after reset (fitted_at=3000) supersedes the reset
    with sqlite3.connect(db_remote) as conn:
        conn.execute(
            "UPDATE practice_personalized_fsrs SET active = 1, weights_json = ?, fitted_at = 3000.0, reset_at = NULL WHERE singleton_id = 1",
            (json.dumps(w_after_reset),),
        )
        conn.commit()
    fsrs_opt._WEIGHT_CACHE.clear()
    fsrs_opt._PROFILE_META_CACHE.clear()
    assert fsrs_opt.get_cached_personalized_weights(db_local) == exp_after_reset

    # 5. Single-DB fallback when _discover_active_workspace_dbs() returns [] and fitted_at is absent/0
    monkeypatch.setattr(fsrs_opt, "_discover_active_workspace_dbs", lambda: [])
    with sqlite3.connect(db_isolated) as conn:
        conn.execute(
            """CREATE TABLE practice_personalized_fsrs (
                singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
                active INTEGER NOT NULL DEFAULT 1,
                weights_json TEXT NOT NULL
            )"""
        )
        conn.execute(
            "INSERT INTO practice_personalized_fsrs(singleton_id, active, weights_json) VALUES (1, 1, ?)",
            (json.dumps(w_stale),),
        )
        conn.commit()
    fsrs_opt._WEIGHT_CACHE.clear()
    fsrs_opt._PROFILE_META_CACHE.clear()
    assert fsrs_opt.get_cached_personalized_weights(db_isolated) == normalize_fsrs_weights(
        fsrs_opt._clamp_weights(w_stale)
    )


def test_get_subject_diagnosis_resolves_minted_kc_hash_for_confidence_and_overconfident_top5(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug #2: Minted kc_* hashes in notebook_entries resolve to Atlas KC IDs & names for CBM confidence and overconfident_top5."""
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    lstore = learning_storage.LearningStore(root=tmp_path / "learn")
    monkeypatch.setattr(learning_storage, "LearningStore", lambda *a, **k: lstore)

    from deeptutor.learning.atlas.loader import get_atlas_registry

    reg = get_atlas_registry()
    kc_trap_spec = reg.get_kc_or_alias("h_math.m1.k1")
    kc_clean_spec = reg.get_kc_or_alias("h_math.m1.k2")

    def _run_case(db_file: Path, with_trap: bool) -> dict:
        store = SQLiteSessionStore(db_path=db_file)

        async def _seed() -> int:
            # Upsert BEFORE project_stem_atlas_to_cognition: F1 (U-21) reuses canonical Atlas KC IDs directly without minting kc_*
            await store.ensure_notebook_session("sess_mint", "High Math")
            await store.upsert_notebook_entries(
                "sess_mint",
                [
                    {
                        "question_id": "q_mint_1",
                        "question": "Set union basics",
                        "question_type": "choice",
                        "options": {"A": "Correct", "B": "Trap"},
                        "correct_answer": "A",
                        "is_correct": False,
                        "knowledge_point_id": kc_trap_spec.atlas_kc_id,
                    },
                    {
                        "question_id": "q_mint_2",
                        "question": "Subsets basics",
                        "question_type": "choice",
                        "options": {"A": "Correct", "B": "Wrong"},
                        "correct_answer": "A",
                        "is_correct": True,
                        "knowledge_point_id": kc_clean_spec.atlas_kc_id,
                    },
                ],
            )
            row = await store.find_notebook_entry("sess_mint", "q_mint_1")
            assert row is not None
            return int(row["id"])

        eid = asyncio.run(_seed())
        with sqlite3.connect(db_file) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            ensure_cognition_schema(conn)
            project_stem_atlas_to_cognition(conn)
            minted_row = conn.execute(
                "SELECT knowledge_point_id FROM notebook_entries WHERE id = ?",
                (eid,),
            ).fetchone()
            assert minted_row is not None
            assert str(minted_row[0]) == kc_trap_spec.atlas_kc_id
            conn.commit()

        now = 1_785_400_000.0
        pstore = PracticeStore(db_file)
        if with_trap:
            pstore.review(
                eid,
                "req_mint_trap",
                0,
                "again",
                "B",
                now=now - 120,
                confidence="certain",
            )
        else:
            pstore.review(
                eid,
                "req_mint_ok",
                0,
                "good",
                "A",
                now=now - 120,
                confidence="certain",
            )
        return get_subject_diagnosis(db_file, subject_id="h_math", days=30, now=now)

    diag_trap = _run_case(tmp_path / "mint_trap.db", with_trap=True)
    diag_clean = _run_case(tmp_path / "mint_clean.db", with_trap=False)

    # 1. overconfident_top5 reports canonical Atlas KC ID and human-readable name (NO kc_* leak!)
    assert diag_trap["overconfident_top5"], "Expected hypercorrection trap in overconfident_top5"
    top_entry = diag_trap["overconfident_top5"][0]
    assert top_entry["kc_id"] == kc_trap_spec.atlas_kc_id
    assert top_entry["kc_name"] == kc_trap_spec.name_zh
    assert not str(top_entry["kc_name"]).startswith("kc_")

    # 2. Atlas KC in modules aggregates the minted card and receives CBM confidence penalty
    trap_kcs = {
        k["kc_id"]: k
        for m in diag_trap["modules"]
        for k in m["kcs"]
    }
    clean_kcs = {
        k["kc_id"]: k
        for m in diag_clean["modules"]
        for k in m["kcs"]
    }
    assert not any(kid.startswith("kc_") for kid in trap_kcs), "No phantom kc_* item should appear in modules"
    assert trap_kcs[kc_trap_spec.atlas_kc_id]["card_count"] == 1
    assert trap_kcs[kc_trap_spec.atlas_kc_id]["confidence"] < clean_kcs[kc_trap_spec.atlas_kc_id]["confidence"]
