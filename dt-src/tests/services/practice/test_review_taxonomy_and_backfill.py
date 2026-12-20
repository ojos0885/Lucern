"""Tests for M8-Review hierarchical 4-level taxonomy, 0-Token backfill & manual LWW protection."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time

import pytest

from deeptutor.services.diagnostics.sqlite_preflight import SUPPORTED_STORE_VERSIONS
from deeptutor.services.practice.learner_model import retag_entry_kc
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.practice.taxonomy import (
    CROSS_SUBJECT_GENERIC_MISCONCEPTIONS,
    PracticeScopeFilter,
    backfill_review_taxonomy_batch,
    build_taxonomy_scope_sql,
    resolve_entry_taxonomy_in_conn,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _make_store(tmp_path: Path) -> SQLiteSessionStore:
    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        conn.commit()
    return store


def test_preflight_versions_and_schema_migration(tmp_path: Path) -> None:
    # Wave 2 + Wave 2.5 store keys must all stay registered in sqlite_preflight.
    for key in (
        "stem_atlas_cognition",
        "practice_fire_fusion",
        "encoding_ladder",
        "review_taxonomy",
        "practice_attempt_archive",
    ):
        assert key in SUPPORTED_STORE_VERSIONS

    store = _make_store(tmp_path)
    with sqlite3.connect(store.db_path) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
        assert {
            "grade_band",
            "subject_id",
            "module_id",
            "taxonomy_source",
            "taxonomy_updated_at",
        } <= cols
        versions = dict(
            conn.execute("SELECT feature, version FROM lucern_store_versions").fetchall()
        )
        assert versions.get("review_taxonomy") == 1
        assert versions.get("practice_attempt_archive") == 1


def test_five_tier_taxonomy_resolution_and_l8_generic_misconception_guard(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row

        # P1: atlas_exact (match 513 STEM Atlas KCs case-insensitively)
        gb1, s1, m1, src1, _ = resolve_entry_taxonomy_in_conn(
            conn,
            {"knowledge_point_id": "H_MATH.M1.K1", "question": "集合与函数"},
        )
        assert (gb1, s1, m1, src1) == ("high_school", "h_math", "h_math.u01", "atlas_exact")

        # P4 L8 guard: cross-subject generic misconception code `sign_inversion` MUST NOT map to j_math!
        assert "sign_inversion" in CROSS_SUBJECT_GENERIC_MISCONCEPTIONS
        gb_gen, s_gen, m_gen, src_gen, _ = resolve_entry_taxonomy_in_conn(
            conn,
            {
                "id": 999,
                "knowledge_point_id": "custom_topic",
                "material_id": "mat_quantum_1",
                "misconception_code": "sign_inversion",
                "question": "Calculate commutator",
            },
        )
        assert s_gen != "j_math"
        assert (gb_gen, s_gen, src_gen) == ("custom", "material:mat_quantum_1", "custom_fallback")

        # P4 subject-prefixed misconception code maps deterministically
        gb_pref, s_pref, _, src_pref, _ = resolve_entry_taxonomy_in_conn(
            conn,
            {
                "knowledge_point_id": "unknown_kp",
                "misconception_code": "hp_newton_action_pair",
                "question": "作用力与反作用力",
            },
        )
        assert (gb_pref, s_pref, src_pref) == ("high_school", "h_phys", "rule_map")

        # P5 fallback: uncategorized falls cleanly into ('custom', '', '')
        gb_u, s_u, m_u, src_u, _ = resolve_entry_taxonomy_in_conn(
            conn,
            {"knowledge_point_id": "", "question": "random note without tags"},
        )
        assert (gb_u, s_u, m_u, src_u) == ("custom", "", "", "custom_fallback")


@pytest.mark.asyncio
async def test_realtime_upsert_bounded_backfill_and_manual_protection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    store = _make_store(tmp_path)
    await store.ensure_notebook_session("sess_tax", "Physics Session")

    # 1. Real-time taxonomy fill during upsert
    await store.upsert_notebook_entries(
        "sess_tax",
        [
            {
                "question_id": "q_tax_1",
                "question": "Newton second law F = ma",
                "correct_answer": "F=ma",
                "is_correct": False,
                "knowledge_point_id": "h_phys.m2.k1",
            },
            {
                "question_id": "q_tax_2",
                "question": "Thermodynamics custom card",
                "correct_answer": "dU = Q - W",
                "is_correct": False,
                "material_id": "mat_thermo",
                "knowledge_point_id": "first_law",
            },
        ],
    )
    e1 = await store.find_notebook_entry("sess_tax", "q_tax_1")
    assert e1 is not None
    assert (e1["grade_band"], e1["subject_id"], e1["module_id"]) == (
        "high_school",
        "h_phys",
        "h_phys.u02",
    )

    # 2. Manual retag (with lazy Atlas projection on fresh workspace!) sets taxonomy_source='manual'
    # The legacy topic maps to two different leaves. Without a saved
    # workspace alias a manual retag must not silently pick one of them.
    with pytest.raises(LookupError, match="Unknown knowledge component"):
        retag_entry_kc(store.db_path, entry_id=int(e1["id"]), kc_id="u_calc.m3.k1", kc_label="")
    retagged = retag_entry_kc(
        store.db_path,
        entry_id=int(e1["id"]),
        kc_id="u_calc.u02.t01.s2",
        kc_label="",
    )
    assert retagged["taxonomy_source"] == "manual"
    assert (retagged["grade_band"], retagged["subject_id"], retagged["module_id"]) == (
        "university",
        "u_calc",
        "u_calc.u02",
    )

    # 3. Re-upsert + backfill NEVER overwrite `taxonomy_source='manual'`
    await store.upsert_notebook_entries(
        "sess_tax",
        [
            {
                "question_id": "q_tax_1",
                "question": "Newton second law F = ma updated",
                "correct_answer": "F=ma",
                "is_correct": False,
                "knowledge_point_id": "h_phys.m2.k1",
            }
        ],
    )
    with sqlite3.connect(store.db_path) as conn:
        # Simulate legacy unclassified rows for bounded backfill check
        conn.execute("UPDATE notebook_entries SET taxonomy_source='', subject_id='', grade_band='' WHERE question_id='q_tax_2'")
        conn.commit()
    bf = backfill_review_taxonomy_batch(store.db_path, limit=1)
    assert bf["processed"] >= 1

    e1_after = await store.find_notebook_entry("sess_tax", "q_tax_1")
    e2_after = await store.find_notebook_entry("sess_tax", "q_tax_2")
    assert e1_after["taxonomy_source"] == "manual"
    assert e1_after["subject_id"] == "u_calc"
    assert e2_after["subject_id"] == "material:mat_thermo"

    # 4. Scope SQL builder honors subject_id and module_id
    with sqlite3.connect(store.db_path) as conn:
        sql, params = build_taxonomy_scope_sql(
            conn, PracticeScopeFilter(subject_id="u_calc", module_id="u_calc.u02"), alias="n"
        )
        count = conn.execute(
            f"SELECT COUNT(*) FROM notebook_entries n WHERE 1=1{sql}",
            params,
        ).fetchone()[0]
        assert count == 1
