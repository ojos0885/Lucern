"""Black-box acceptance & regression tests for 3-dim mistake triage,
multi-tenant errors/index, taste feedback PII-free export, pre-review pitfall card,
3-col legacy lucern_store_versions compatibility, and question-notebook HTTP ACLs.
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.practice.mistake_triage import (
    MISTAKE_TRIAGE_FEATURE,
    ensure_mistake_triage_schema,
    list_mistakes_index,
    upsert_mistake_triage_tag,
)
from deeptutor.services.practice.review_workbench import load_pre_review_pitfall_card
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.practice.taste_feedback import (
    EXPORT_ALLOWLIST_FIELDS,
    ensure_taste_feedback_schema,
    export_anonymized_taste_jsonl,
    upsert_taste_feedback,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.wiki.compiler import get_wiki_page_detail
from deeptutor.services.wiki.schema import ensure_wiki_schema


def _seed_minimal_notebook_db(db_path: Path) -> None:
    """Create a minimal notebook_entries table WITHOUT subject_id column to test derivation."""
    with open_sqlite(db_path, row_factory=sqlite3.Row) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notebook_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL DEFAULT '',
                question_id TEXT NOT NULL DEFAULT '',
                question TEXT NOT NULL DEFAULT '',
                correct_answer TEXT NOT NULL DEFAULT '',
                user_answer TEXT NOT NULL DEFAULT '',
                explanation TEXT NOT NULL DEFAULT '',
                knowledge_point_id TEXT NOT NULL DEFAULT '',
                material_id TEXT NOT NULL DEFAULT '',
                material_title TEXT NOT NULL DEFAULT '',
                section_id TEXT NOT NULL DEFAULT '',
                section_title TEXT NOT NULL DEFAULT '',
                origin_type TEXT NOT NULL DEFAULT 'practice',
                origin_ref TEXT NOT NULL DEFAULT '',
                confidence REAL,
                is_correct INTEGER NOT NULL DEFAULT 0,
                result TEXT NOT NULL DEFAULT 'incorrect',
                updated_at REAL NOT NULL DEFAULT 0.0
            )
            """
        )
        conn.commit()


def _insert_notebook_entry(
    conn: sqlite3.Connection,
    *,
    entry_id: int,
    question: str,
    kc_id: str = "u_calc.limit_def",
    material_id: str = "",
    material_title: str = "",
    section_id: str = "",
    section_title: str = "",
    confidence: float | None = None,
    is_correct: int = 0,
    updated_at: float = 1000.0,
) -> None:
    conn.execute(
        """
        INSERT INTO notebook_entries (
            id, session_id, question_id, question, correct_answer, user_answer,
            explanation, knowledge_point_id, material_id, material_title,
            section_id, section_title, origin_type, origin_ref, confidence,
            is_correct, result, updated_at
        ) VALUES (?, 's1', ?, ?, '1', '0', 'expl', ?, ?, ?, ?, ?, 'reading', ?, ?, ?, ?, ?)
        """,
        (
            entry_id,
            f"q_{entry_id}",
            question,
            kc_id,
            material_id,
            material_title,
            section_id,
            section_title,
            material_id or "s1",
            confidence,
            is_correct,
            "correct" if is_correct else "incorrect",
            updated_at,
        ),
    )


def test_three_col_legacy_store_versions_idempotent_init(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_3col.db"
    with open_sqlite(db_path, row_factory=sqlite3.Row) as conn:
        conn.execute(
            """
            CREATE TABLE lucern_store_versions (
                feature TEXT PRIMARY KEY,
                version INTEGER NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO lucern_store_versions (feature, version, updated_at) VALUES (?, ?, ?)",
            ("legacy_other", 2, 1234.5),
        )
        ensure_mistake_triage_schema(conn)
        ensure_taste_feedback_schema(conn)
        # Idempotent second pass
        ensure_mistake_triage_schema(conn)
        ensure_taste_feedback_schema(conn)
        conn.commit()

        rows = conn.execute(
            "SELECT feature, version, updated_at FROM lucern_store_versions ORDER BY feature"
        ).fetchall()
        features = {r["feature"]: int(r["version"]) for r in rows}
        assert features == {"legacy_other": 2, MISTAKE_TRIAGE_FEATURE: 1}
        assert "taste_feedback" not in features
        assert "web_ai_relay" not in features

        tables = {
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"mistake_triage_tags", "question_taste_feedback"}.issubset(tables)


def test_triage_compiles_wiki_and_isolates_tenants(tmp_path: Path) -> None:
    db_path = tmp_path / "chat_history.db"
    wiki_a = tmp_path / "wiki_a"
    wiki_b = tmp_path / "wiki_b"
    _seed_minimal_notebook_db(db_path)

    with open_sqlite(db_path, row_factory=sqlite3.Row) as conn:
        ensure_wiki_schema(conn)
        _insert_notebook_entry(
            conn,
            entry_id=101,
            question="Compute $\\lim_{x\\to 0} \\frac{\\sin x}{x}$",
            kc_id="u_calc.limit_def",
            material_id="mat_calc",
            section_id="12",
            section_title="Chapter 1 Limits",
            confidence=0.9,
        )
        _insert_notebook_entry(
            conn,
            entry_id=102,
            question="Determine convergence of $\\sum 1/n^2$",
            kc_id="u_calc.series_test",
            material_id="mat_calc",
            section_id="45",
            section_title="Chapter 3 Series",
            confidence=0.4,
        )
        _insert_notebook_entry(
            conn,
            entry_id=103,
            question="Compute derivative of $x^3$",
            kc_id="u_calc.deriv_power",
            material_id="mat_calc",
            section_id="22",
            section_title="Chapter 2 Derivatives",
            confidence=0.85,
        )

        # User A in default workspace tags all 3 dimensions
        r1 = upsert_mistake_triage_tag(
            conn,
            entry_id=101,
            reason_dim="formula_theorem_gap",
            note_short="Forgot squeeze theorem setup",
            user_id="user_a",
            workspace_id="ws_a",
            wiki_root=wiki_a,
        )
        assert r1["reason_dim"] == "formula_theorem_gap"
        assert r1["wiki_synced_at"] > 0
        assert "subjects/u_calc/u_calc.limit_def" in r1["compiled_pages"]
        assert "errors/index" in r1["compiled_pages"]
        assert r1["mutates_verified_mastered"] is False
        assert r1["mutates_fsrs"] is False

        r2 = upsert_mistake_triage_tag(
            conn,
            entry_id=102,
            reason_dim="reasoning_derail_step_k",
            derail_step_k=3,
            note_short="Used divergence test backwards at step 3",
            user_id="user_a",
            workspace_id="ws_a",
            wiki_root=wiki_a,
        )
        assert r2["derail_step_k"] == 3

        r3 = upsert_mistake_triage_tag(
            conn,
            entry_id=103,
            reason_dim="calculation_slip",
            user_id="user_a",
            workspace_id="ws_a",
            wiki_root=wiki_a,
        )
        assert r3["reason_dim"] == "calculation_slip"

        # User B in ws_b tags only entry 101 with calculation_slip (shared SQLite DB)
        upsert_mistake_triage_tag(
            conn,
            entry_id=101,
            reason_dim="calculation_slip",
            user_id="user_b",
            workspace_id="ws_b",
            wiki_root=wiki_b,
        )
        conn.commit()

        # Verify wiki_compile_outbox trigger_kind='mistake_tagged'
        outbox_rows = conn.execute(
            """SELECT page_key, trigger_kind, mode, status
               FROM wiki_compile_outbox
               WHERE user_id = 'user_a' AND workspace_id = 'ws_a'"""
        ).fetchall()
        assert len(outbox_rows) >= 6
        assert all(row["trigger_kind"] == "mistake_tagged" for row in outbox_rows)
        assert all(row["mode"] == "deterministic" for row in outbox_rows)
        assert all(row["status"] == "done" for row in outbox_rows)

        # Verify wiki_synced_at populated on mistake_triage_tags
        synced_vals = conn.execute(
            "SELECT wiki_synced_at FROM mistake_triage_tags WHERE user_id = 'user_a'"
        ).fetchall()
        assert all(r["wiki_synced_at"] is not None and r["wiki_synced_at"] > 0 for r in synced_vals)

        # Verify multi-tenant isolation in compiled errors/index for user_a vs user_b
        err_a = get_wiki_page_detail(
            conn, "errors/index", user_id="user_a", workspace_id="ws_a", wiki_root=wiki_a
        )
        assert "公式定理漏洞 (`formula_theorem_gap`)：1" in err_a["compiled_md"]
        assert "第 k 步思路想偏 (`reasoning_derail_step_k`)：1" in err_a["compiled_md"]
        assert "纯粹计算失误 (`calculation_slip`)：1" in err_a["compiled_md"]

        err_b = get_wiki_page_detail(
            conn, "errors/index", user_id="user_b", workspace_id="ws_b", wiki_root=wiki_b
        )
        assert "公式定理漏洞 (`formula_theorem_gap`)：0" in err_b["compiled_md"]
        assert "第 k 步思路想偏 (`reasoning_derail_step_k`)：0" in err_b["compiled_md"]
        assert "纯粹计算失误 (`calculation_slip`)：1" in err_b["compiled_md"]

        # Validation guards
        with pytest.raises(ValueError):
            upsert_mistake_triage_tag(conn, entry_id=101, reason_dim="bogus_dim")
        with pytest.raises(ValueError):
            upsert_mistake_triage_tag(
                conn, entry_id=101, reason_dim="reasoning_derail_step_k", derail_step_k=0
            )
        with pytest.raises(ValueError):
            upsert_mistake_triage_tag(
                conn, entry_id=101, reason_dim="calculation_slip", note_short="x" * 241
            )
        with pytest.raises(KeyError):
            upsert_mistake_triage_tag(conn, entry_id=999999, reason_dim="calculation_slip")


def test_list_mistakes_index_aggregation_anchor_and_fail_closed_acl(tmp_path: Path) -> None:
    db_path = tmp_path / "chat_history.db"
    wiki_root = tmp_path / "wiki"
    _seed_minimal_notebook_db(db_path)

    with open_sqlite(db_path, row_factory=sqlite3.Row) as conn:
        ensure_wiki_schema(conn)
        _insert_notebook_entry(
            conn,
            entry_id=201,
            question="Allowed calc mistake",
            kc_id="u_calc.limit_def",
            material_id="mat_allowed",
            material_title="Calculus Allowed",
            section_id="15",
            section_title="Ch1 Limits",
            confidence=0.88,
        )
        _insert_notebook_entry(
            conn,
            entry_id=202,
            question="Allowed linalg untagged",
            kc_id="u_linalg.eigen",
            material_id="mat_allowed",
            material_title="Calculus Allowed",
            section_id="22",
            section_title="Ch2 Eigen",
            confidence=0.35,
        )
        _insert_notebook_entry(
            conn,
            entry_id=203,
            question="Secret denied material mistake",
            kc_id="u_prob.bayes",
            material_id="mat_denied",
            material_title="Secret Exam",
            section_id="5",
            section_title="Ch1 Secret",
            confidence=0.95,
        )
        _insert_notebook_entry(
            conn,
            entry_id=204,
            question="Correct answer should never appear",
            kc_id="u_calc.limit_def",
            material_id="mat_allowed",
            is_correct=1,
        )

        upsert_mistake_triage_tag(
            conn,
            entry_id=201,
            reason_dim="formula_theorem_gap",
            user_id="local",
            workspace_id="default",
            wiki_root=wiki_root,
        )
        conn.commit()

        # Fail-closed explicit denied material filter
        with pytest.raises(PermissionError):
            list_mistakes_index(
                conn,
                material_id="mat_denied",
                allowed_material_ids={"mat_allowed"},
            )

        # Unfiltered listing with ACL excludes mat_denied and correct entry 204
        res = list_mistakes_index(
            conn,
            allowed_material_ids={"mat_allowed"},
        )
        assert res["total"] == 2
        assert res["untagged_count"] == 1
        assert res["dim_counts"]["formula_theorem_gap"] == 1
        assert {it["entry_id"] for it in res["items"]} == {201, 202}
        assert all(it["material_id"] != "mat_denied" for it in res["items"])
        assert {s["subject_id"] for s in res["subjects"]} == {"u_calc", "u_linalg"}

        # Anchor payload preserved on entry 201
        item_201 = next(it for it in res["items"] if it["entry_id"] == 201)
        assert item_201["anchor_id"].startswith("pa_")
        assert item_201["anchor"]["material_id"] == "mat_allowed"
        assert item_201["anchor"]["page_1based"] == 15
        assert item_201["high_confidence_blindspot"] is True
        assert item_201["wiki_page_key"] == "subjects/u_calc/u_calc.limit_def"

        # High confidence + chapter + dim filters keep sidebar buckets intact
        filtered = list_mistakes_index(
            conn,
            subject_id="u_calc",
            chapter_key="Ch1 Limits",
            reason_dim="formula_theorem_gap",
            high_confidence_only=True,
            allowed_material_ids={"mat_allowed"},
        )
        assert filtered["total"] == 1
        assert [it["entry_id"] for it in filtered["items"]] == [201]
        assert {s["subject_id"] for s in filtered["subjects"]} == {"u_calc", "u_linalg"}


def test_taste_feedback_local_only_and_strict_pii_free_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket
    import urllib.request

    def _forbid_network(*_args, **_kwargs):
        raise AssertionError("Outbound network call is strictly forbidden in taste_feedback!")

    monkeypatch.setattr(socket, "create_connection", _forbid_network)
    monkeypatch.setattr(urllib.request, "urlopen", _forbid_network)

    db_path = tmp_path / "chat_history.db"
    sensitive_stem = "SECRET_STEM_USER_ALICE_C:\\Users\\alice\\secret_exam.pdf"
    sensitive_note = "PRIVATE_LEARNER_NOTE_DO_NOT_EXPORT"

    with open_sqlite(db_path, row_factory=sqlite3.Row) as conn:
        up1 = upsert_taste_feedback(
            conn,
            verdict="gem",
            reason_code="clean_trap",
            question_id="q_gem_1",
            question_text=sensitive_stem,
            subject_id="u_calc",
            kc_id="u_calc.limit_def",
            user_id="alice_secret_uid",
            workspace_id="ws_private_home",
        )
        assert up1["verdict"] == "gem"
        assert len(up1["problem_hash"]) == 16

        upsert_taste_feedback(
            conn,
            verdict="awkward",
            reason_code="ambiguous_stem",
            question_text=sensitive_note,
            subject_id="u_prob",
            kc_id="u_prob.bayes",
            user_id="alice_secret_uid",
            workspace_id="ws_private_home",
        )
        conn.commit()

        # Verify raw stem is never stored in DB either
        raw_db_text = " ".join(
            str(dict(r))
            for r in conn.execute("SELECT * FROM question_taste_feedback").fetchall()
        )
        assert sensitive_stem not in raw_db_text
        assert sensitive_note not in raw_db_text

        exported = export_anonymized_taste_jsonl(
            conn, user_id="alice_secret_uid", workspace_id="ws_private_home"
        )
        assert exported["total_count"] == 2
        assert exported["gem_count"] == 1
        assert exported["awkward_count"] == 1
        assert exported["pii_stripped"] is True
        assert exported["schema_fields"] == list(EXPORT_ALLOWLIST_FIELDS)

        allowed_keys = set(EXPORT_ALLOWLIST_FIELDS)
        lines = [ln for ln in exported["jsonl"].splitlines() if ln.strip()]
        assert len(lines) == 2
        for line in lines:
            rec = json.loads(line)
            assert set(rec.keys()) == allowed_keys
            for forbidden in (
                "user_id",
                "workspace_id",
                "alice_secret_uid",
                "ws_private_home",
                "C:\\",
                "/Users/",
                sensitive_stem,
                sensitive_note,
                "note_short",
                "question",
            ):
                assert forbidden not in line


def test_load_pre_review_pitfall_card_readonly_and_graceful(tmp_path: Path) -> None:
    # 1. Missing DB -> None
    assert load_pre_review_pitfall_card(tmp_path / "does_not_exist.db") is None

    # 2. DB without wiki_lint_findings -> None
    empty_db = tmp_path / "empty.db"
    with open_sqlite(empty_db, row_factory=sqlite3.Row) as conn:
        conn.execute("CREATE TABLE dummy (id INTEGER PRIMARY KEY)")
        conn.commit()
    assert load_pre_review_pitfall_card(empty_db) is None

    # 3. DB with open fsrs_decay_pitfall + workspace_id="*" + 0 FSRS/mastery writes
    db_path = tmp_path / "pitfall.db"
    SQLiteSessionStore(db_path=db_path)
    with open_sqlite(db_path, row_factory=sqlite3.Row) as conn:
        ensure_cognition_schema(conn)
        ensure_wiki_schema(conn)
        ensure_mistake_triage_schema(conn)
        initialize_practice(conn)

        now = time.time()
        conn.execute(
            """INSERT INTO wiki_lint_findings
               (finding_id, user_id, workspace_id, page_key, atlas_kc_id, rule_code,
                severity, status, summary, payload_json, dedup_key, created_at, updated_at)
               VALUES ('lint_w1', 'local', 'ws_custom', 'subjects/u_calc/u_calc.limit_def',
                       'u_calc.limit_def', 'fsrs_decay_pitfall', 'warning', 'open',
                       'Warn summary', '{"pitfall_card_preview":"Warn preview","retrievability":0.42}',
                       'dk_1', ?, ?)""",
            (now - 10, now - 10),
        )
        conn.execute(
            """INSERT INTO wiki_lint_findings
               (finding_id, user_id, workspace_id, page_key, atlas_kc_id, rule_code,
                severity, status, summary, payload_json, dedup_key, created_at, updated_at)
               VALUES ('lint_crit', 'local', 'ws_custom', 'subjects/u_linalg/u_linalg.eigen',
                       'u_linalg.eigen', 'fsrs_decay_pitfall', 'critical', 'open',
                       'Critical decay summary', '{"pitfall_card_preview":"Critical preview","retrievability":0.18}',
                       'dk_2', ?, ?)""",
            (now - 20, now - 20),
        )
        conn.commit()

        before_ev = conn.execute("SELECT COUNT(*) FROM cognitive_evidence_log").fetchone()[0]
        before_kc = conn.execute("SELECT COUNT(*) FROM learner_kc_state").fetchone()[0]
        before_prs = conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0]

    # workspace_id="*" / all_workspaces=True must NEVER raise ValueError
    card = load_pre_review_pitfall_card(
        db_path, user_id="local", workspace_id="*", all_workspaces=True
    )
    assert card is not None
    assert card["finding_id"] == "lint_crit"
    assert card["severity"] == "critical"
    assert card["retrievability"] == pytest.approx(0.18)

    with open_sqlite(db_path, row_factory=sqlite3.Row) as conn:
        assert conn.execute("SELECT COUNT(*) FROM cognitive_evidence_log").fetchone()[0] == before_ev
        assert conn.execute("SELECT COUNT(*) FROM learner_kc_state").fetchone()[0] == before_kc
        assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] == before_prs


@pytest.mark.asyncio
async def test_question_notebook_triage_and_taste_http_routes_acl(
    mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.main import app
    from deeptutor.api.routers import auth as auth_router
    from deeptutor.api.routers import question_notebook as qn_router
    from deeptutor.multi_user import grants as mu_grants
    from deeptutor.multi_user import identity as mu_identity
    from deeptutor.multi_user.models import UserScope
    from deeptutor.multi_user.paths import get_path_service_for_scope
    from deeptutor.services import auth as auth_service

    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", "triage-http-acl-test-secret-0123456789")

    mu_identity.save_user(
        "admin_triage",
        auth_service.hash_password("admin-pass-1234"),
        role="admin",
    )
    learner_rec = mu_identity.save_user(
        "learner_triage",
        auth_service.hash_password("learner-pass-1234"),
        role="user",
        preset="learner",
    )
    learner_uid = learner_rec["id"]
    token = auth_service.create_token("learner_triage", "user", learner_uid)
    headers = {"Authorization": f"Bearer {token}"}

    grant = mu_grants.learner_grant(learner_uid)
    grant["learning_policy"]["allowed_surfaces"] = ["chat", "reading"]
    grant["learning_policy"]["reading"] = {
        "material_ids": ["mat_ok"],
        "allow_upload": False,
    }
    mu_grants.save_grant(learner_uid, grant)

    scope = UserScope("user", learner_uid, mu_isolated_root / "data" / "users" / learner_uid)
    db_path = get_path_service_for_scope(scope).get_chat_history_db()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    store = SQLiteSessionStore(db_path=db_path)
    await store.ensure_notebook_session("sess_triage", "Triage Session")
    await store.upsert_notebook_entries(
        "sess_triage",
        [
            {
                "question_id": "q_ok",
                "question": "Allowed mistake $x^2=1$",
                "correct_answer": "1, -1",
                "is_correct": False,
                "material_id": "mat_ok",
                "section_id": "3",
                "section_title": "Sec 1",
                "knowledge_point_id": "u_calc.limit_def",
                "confidence": 0.85,
            },
            {
                "question_id": "q_denied",
                "question": "Denied material mistake",
                "correct_answer": "42",
                "is_correct": False,
                "material_id": "mat_denied",
                "section_id": "1",
                "knowledge_point_id": "u_prob.bayes",
            },
        ],
    )
    ok_entry = await store.find_notebook_entry("sess_triage", "q_ok")
    denied_entry = await store.find_notebook_entry("sess_triage", "q_denied")
    assert ok_entry is not None and denied_entry is not None

    monkeypatch.setattr(qn_router, "get_sqlite_session_store", lambda: store)
    client = TestClient(app)

    # 1. Denied entry -> 403 on triage
    resp_denied_triage = client.post(
        f"/api/question-notebook/entries/{int(denied_entry['id'])}/triage",
        headers=headers,
        json={"reason_dim": "calculation_slip"},
    )
    assert resp_denied_triage.status_code == 403

    # 2. Missing entry -> 404 on triage
    resp_missing = client.post(
        "/api/question-notebook/entries/999999/triage",
        headers=headers,
        json={"reason_dim": "calculation_slip"},
    )
    assert resp_missing.status_code == 404

    # 3. Allowed entry -> 200 on triage
    resp_ok_triage = client.post(
        f"/api/question-notebook/entries/{int(ok_entry['id'])}/triage",
        headers=headers,
        json={
            "reason_dim": "reasoning_derail_step_k",
            "derail_step_k": 2,
            "note_short": "Missed sign flip at step 2",
        },
    )
    assert resp_ok_triage.status_code == 200, resp_ok_triage.text
    body_triage = resp_ok_triage.json()
    assert body_triage["reason_dim"] == "reasoning_derail_step_k"
    assert body_triage["derail_step_k"] == 2
    assert body_triage["mutates_verified_mastered"] is False
    assert body_triage["mutates_fsrs"] is False

    # 4. Denied material query -> 403 on /mistakes/index
    resp_denied_idx = client.get(
        "/api/question-notebook/mistakes/index",
        headers=headers,
        params={"material_id": "mat_denied"},
    )
    assert resp_denied_idx.status_code == 403

    # 5. Allowed /mistakes/index excludes mat_denied
    resp_ok_idx = client.get("/api/question-notebook/mistakes/index", headers=headers)
    assert resp_ok_idx.status_code == 200
    idx_data = resp_ok_idx.json()
    assert idx_data["total"] == 1
    assert [it["entry_id"] for it in idx_data["items"]] == [int(ok_entry["id"])]

    # 6. Taste feedback upsert + export (0 PII)
    resp_taste_denied = client.put(
        "/api/question-notebook/taste-feedback",
        headers=headers,
        json={"entry_id": int(denied_entry["id"]), "verdict": "gem"},
    )
    assert resp_taste_denied.status_code == 403

    resp_taste_ok = client.put(
        "/api/question-notebook/taste-feedback",
        headers=headers,
        json={
            "entry_id": int(ok_entry["id"]),
            "verdict": "gem",
            "reason_code": "classic_model",
        },
    )
    assert resp_taste_ok.status_code == 200
    assert resp_taste_ok.json()["verdict"] == "gem"

    resp_export = client.get("/api/question-notebook/taste-feedback/export", headers=headers)
    assert resp_export.status_code == 200
    exp_data = resp_export.json()
    assert exp_data["total_count"] == 1
    assert exp_data["pii_stripped"] is True
    assert set(exp_data["records"][0].keys()) == set(EXPORT_ALLOWLIST_FIELDS)
    assert "Allowed mistake" not in exp_data["jsonl"]
