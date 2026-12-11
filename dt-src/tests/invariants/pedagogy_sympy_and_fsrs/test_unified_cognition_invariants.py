import copy
import sqlite3

import pytest

from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.cognition.store import (
    append_cognitive_evidence,
    list_kc_snapshot,
    resolve_or_mint_kc,
)
from deeptutor.services.cognition.sync import export_cognition_delta, import_cognition_delta


@pytest.fixture
def conn():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    ensure_cognition_schema(db)
    yield db
    db.close()


scope = {"user_id": "one", "workspace_id": "algebra"}


def concept(conn, label="Quadratic equations", **kwargs):
    return resolve_or_mint_kc(conn, **scope, label=label, **kwargs)


def event(conn, kc, n, **overrides):
    return append_cognitive_evidence(
        conn,
        **scope,
        event={
            "event_id": f"ev-{n}",
            "source_brain": "practice",
            "kc_id": kc,
            "event_kind": "quiz_attempt",
            "material_id": "book",
            "is_correct": 1,
            "observed_at": n * 86400,
            **overrides,
        },
    )


def test_lapse_review_survives_transfer_and_undo(conn):
    kc = concept(conn)
    event(conn, kc, 1, is_correct=0)
    event(conn, kc, 2, event_kind="transfer_challenge", is_transfer=1)

    def status():
        return conn.execute(
            "SELECT lapse_review_status FROM learner_kc_state WHERE kc_id=?", (kc,)
        ).fetchone()[0]

    assert status() == "review"
    event(conn, kc, 3, event_kind="fsrs_review")
    assert status() == "graduated"
    event(conn, kc, 4, event_kind="transfer_challenge", is_transfer=1)
    assert status() == "graduated"
    event(conn, kc, 5, event_kind="undo_reversal", reverses="ev-3", is_correct=None)
    assert status() == "review"


def test_hysteresis_decay_reversal_and_nonpunitive_confirmation(conn):
    kc = concept(conn)
    for n in range(1, 6):
        event(conn, kc, n)
    state = list_kc_snapshot(conn, **scope, now=5 * 86400)[0]
    assert state["epistemic_tier"] == "mastered_fresh"
    assert list_kc_snapshot(conn, **scope, now=10**10)[0]["epistemic_tier"] == "mastered_decaying"
    event(conn, kc, 6, is_correct=0)
    assert list_kc_snapshot(conn, **scope, now=6 * 86400)[0]["epistemic_tier"].startswith(
        "mastered"
    )
    event(conn, kc, 7, is_correct=0)
    assert list_kc_snapshot(conn, **scope)[0]["epistemic_tier"] == "misconception_active"
    event(conn, kc, 8, event_kind="undo_reversal", reverses="ev-7", is_correct=None)
    event(conn, kc, 9, event_kind="undo_reversal", reverses="ev-6", is_correct=None)
    assert list_kc_snapshot(conn, **scope, now=5 * 86400)[0] == state
    event(conn, kc, 10, event_kind="qualitative_rubric", grading_tier="rubric_verified")
    provisional = list_kc_snapshot(conn, **scope, now=10 * 86400)[0]
    assert provisional["epistemic_tier"] == "provisional_mastered" and provisional["m_live"] <= 0.78


def test_scope_historical_path_alias_and_incremental_roundtrip(conn):
    kc = concept(conn, path_id="calculus-1", objective_id="kp_1_1")
    assert concept(conn, "Translated", path_id="calculus-1", objective_id="kp_1_1") == kc
    other = concept(conn, "Integration", path_id="calculus-2", objective_id="kp_1_1")
    assert other != kc
    event(conn, kc, 1)
    event(conn, kc, 2, is_correct=0, material_id="private")
    event(conn, kc, 3)
    subset = list_kc_snapshot(conn, **scope, allowed_material_ids={"book"})
    assert subset[0]["total_attempts"] == 2
    assert not list_kc_snapshot(conn, user_id="other", workspace_id="algebra")
    a = export_cognition_delta(conn, **scope, allowed_material_ids={"book"}, limit=1)
    b = export_cognition_delta(
        conn, **scope, allowed_material_ids={"book"}, after_seq=a["next_seq"], limit=1
    )
    assert (
        a["has_more"]
        and not b["has_more"]
        and [a["events"][0]["event_id"], b["events"][0]["event_id"]] == ["ev-1", "ev-3"]
    )
    target = sqlite3.connect(":memory:")
    try:
        assert (
            import_cognition_delta(target, **scope, allowed_material_ids={"book"}, payload=a)[
                "inserted"
            ]
            == 1
        )
        assert (
            import_cognition_delta(target, **scope, allowed_material_ids={"book"}, payload=a)[
                "inserted"
            ]
            == 0
        )
        denied = copy.deepcopy(b)
        denied["events"][0]["material_id"] = "private"
        with pytest.raises(PermissionError):
            import_cognition_delta(target, **scope, allowed_material_ids={"book"}, payload=denied)
        with pytest.raises(ValueError):
            import_cognition_delta(
                target, **scope, allowed_material_ids={"book"}, payload={**b, "outbox": []}
            )
        assert (
            import_cognition_delta(target, **scope, allowed_material_ids={"book"}, payload=b)[
                "inserted"
            ]
            == 1
        )
        assert list_kc_snapshot(target, **scope, now=4 * 86400) == list_kc_snapshot(
            conn, **scope, allowed_material_ids={"book"}, now=4 * 86400
        )
    finally:
        target.close()


def test_postcommit_projection_retries_without_reapplying_and_restores_baseline(tmp_path):
    from deeptutor.learning.models import KnowledgePoint, LearningModule, LearningProgress
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.cognition.objectives import register_objectives
    from deeptutor.services.cognition.outbox import drain_cognitive_outbox
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    chat = tmp_path / "history.db"
    mastery = LearningStore(tmp_path / "mastery")
    modules = [
        LearningModule(
            id="m",
            name="Test",
            order=1,
            knowledge_points=[
                KnowledgePoint(
                    id="objective", name="Quadratic equations", type="concept", module_id="m"
                )
            ],
        )
    ]
    mastery.save(LearningProgress(book_id="p", modules=modules, mastery_levels={"objective": 0.42}))
    with open_sqlite(chat) as db:
        db.execute("BEGIN IMMEDIATE")
        register_objectives(db, **scope, path_id="p", modules=modules)
        kc = concept(db)
        event(db, kc, 1)
        assert mastery.load("p").mastery_levels == {"objective": 0.42}
    assert drain_cognitive_outbox(chat, **scope, store=mastery) == 1
    once = mastery.load("p")
    assert once.repetition_states["objective"].review_count == 1
    # Simulate a lost acknowledgement after Mastery's local commit.
    with open_sqlite(chat) as db:
        db.execute("UPDATE cognitive_projection_outbox SET status='pending'")
    assert drain_cognitive_outbox(chat, **scope, store=mastery) == 1
    assert mastery.load("p").version == once.version
    with open_sqlite(chat) as db:
        event(db, kc, 2, event_kind="undo_reversal", reverses="ev-1", is_correct=None)
    assert drain_cognitive_outbox(chat, **scope, store=mastery) == 1
    restored = mastery.load("p")
    assert restored.mastery_levels == {"objective": 0.42} and not restored.repetition_states


def test_buffered_evidence_projects_the_same_lapse_after_recovery_and_undo(tmp_path):
    from deeptutor.learning.models import KnowledgePoint, LearningModule, LearningProgress
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.cognition.objectives import register_objectives
    from deeptutor.services.cognition.outbox import drain_cognitive_outbox
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    chat = tmp_path / "history.db"
    mastery = LearningStore(tmp_path / "mastery")
    module = LearningModule(
        id="m",
        name="Math",
        order=1,
        knowledge_points=[
            KnowledgePoint(id="objective", name="Area", type="concept", module_id="m"),
        ],
    )
    mastery.save(LearningProgress(book_id="book", name="Geometry", modules=[module]))
    with open_sqlite(chat) as db:
        register_objectives(db, **scope, path_id="book", modules=[module])
        kc = db.execute("SELECT kc_id FROM kc_objective_links").fetchone()[0]
        event(db, kc, 1, is_correct=0, observed_at=1000)
        event(db, kc, 2, is_correct=0, observed_at=2000)
        event(db, kc, 3, event_kind="transfer_challenge", is_transfer=1, observed_at=3000)
    assert drain_cognitive_outbox(chat, **scope, store=mastery) == 3
    (first,) = mastery.load("book").error_records
    assert (first.status, first.question_id, first.created_at) == ("review", "ev-1", 1000)
    with open_sqlite(chat) as db:
        event(db, kc, 4, event_kind="undo_reversal", reverses="ev-1", is_correct=None)
    assert drain_cognitive_outbox(chat, **scope, store=mastery) == 1
    (second,) = mastery.load("book").error_records
    assert (second.status, second.question_id, second.created_at) == ("review", "ev-2", 2000)


def test_existing_graduation_is_restored_after_all_new_lapses_are_undone(tmp_path):
    from deeptutor.learning.models import (
        ErrorRecord,
        ErrorType,
        KnowledgePoint,
        LearningModule,
        LearningProgress,
    )
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.cognition.objectives import register_objectives
    from deeptutor.services.cognition.outbox import drain_cognitive_outbox
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    chat = tmp_path / "history.db"
    mastery = LearningStore(tmp_path / "mastery")
    module = LearningModule(
        id="m",
        name="Math",
        order=1,
        knowledge_points=[
            KnowledgePoint(id="objective", name="Area", type="concept", module_id="m"),
        ],
    )
    original = ErrorRecord(
        id="rev_lapse_objective",
        question_id="original-question",
        knowledge_point_id="objective",
        module_id="m",
        error_type=ErrorType.UNDERSTANDING_DEVIATION,
        status="graduated",
    )
    mastery.save(
        LearningProgress(
            book_id="book", name="Geometry", modules=[module], error_records=[original]
        )
    )
    with open_sqlite(chat) as db:
        register_objectives(db, **scope, path_id="book", modules=[module])
        kc = db.execute("SELECT kc_id FROM kc_objective_links").fetchone()[0]

    def apply(n, kind, correct, **fields):
        with open_sqlite(chat) as db:
            event(db, kc, n, event_kind=kind, is_correct=correct, **fields)
        assert drain_cognitive_outbox(chat, **scope, store=mastery) == 1
        return mastery.load("book").error_records[0]

    assert apply(1, "transfer_challenge", 1, is_transfer=1) == original
    assert apply(2, "quiz_attempt", 0).status == "active"
    assert apply(3, "transfer_challenge", 1, is_transfer=1).status == "review"
    assert apply(4, "undo_reversal", None, reverses="ev-2") == original


def test_fsrs6_native_difficulty_and_short_term_power_match_reference():
    import math

    from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS, fsrs_step_dsr

    weights = list(DEFAULT_FSRS_WEIGHTS)
    weights[17:21] = [0.54, 0.18, 0.2, 0.34]
    s, d, g, dt = 4.3, 8.7, 2, 0.03
    stability, difficulty, retention = fsrs_step_dsr(
        stability_days=s, difficulty_d10=d, grade=g, elapsed_days=dt, weights=weights
    )
    expected_d = weights[7] * max(1, min(10, weights[4] - math.exp(weights[5] * 3) + 1)) + (
        1 - weights[7]
    ) * (d - weights[6] * (g - 3) * (10 - d) / 9)
    assert stability == pytest.approx(
        s * math.exp(weights[17] * (g - 3 + weights[18])) * s ** (-weights[19]), abs=1e-8
    )
    assert difficulty == pytest.approx(expected_d, abs=1e-8)
    assert retention == pytest.approx(
        (1 + (0.9 ** (-1 / weights[20]) - 1) * dt / s) ** (-weights[20]), abs=1e-8
    )


from tests.invariants.cognitive_memory_cases import (  # noqa: E402,F401
    test_memory_arbitration,
    test_review_prefix_stays_stable,
)


def test_visual_and_short_repeat_gates(conn):
    from deeptutor.services.cognition.identity import scope_keys

    kc = concept(conn, path_id="math", objective_id="geometry")
    conn.execute(
        "UPDATE kc_objective_links SET required_visual_tasks_json=?", ('["identification"]',)
    )
    for n in range(1, 6):
        event(conn, kc, n)
    assert list_kc_snapshot(conn, **scope, now=6 * 86400)[0]["epistemic_tier"] == "learning"
    event(conn, kc, 6, event_kind="visual_check", visual_task_verified="identification")
    assert list_kc_snapshot(conn, **scope, now=6 * 86400)[0]["epistemic_tier"] == "mastered_fresh"
    other = concept(conn, "Regular singular points")
    for n in (8, 9):
        event(conn, other, n, event_kind="fsrs_review", entry_id=4, observed_at=900 + n)
    state = next(r for r in list_kc_snapshot(conn, **scope, now=950) if r["kc_id"] == other)
    assert state["total_attempts"] == 2 and state["verified_attempts"] == 1


def test_scoped_catalog_migration_preserves_prior_and_disambiguates_local_ids(tmp_path):
    from deeptutor.learning.models import KnowledgePoint, LearningModule
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.cognition.migration import migrate_workspace_cognition
    from deeptutor.services.practice.learner_model import ensure_kc_registry_table
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    user, workspace = scope_keys(None, None)
    store = SQLiteSessionStore(tmp_path / "chat_history.db")

    def module(label):
        return LearningModule(
            id="m1",
            name="Unit",
            order=1,
            knowledge_points=[
                KnowledgePoint(id="kp_1_1", name=label, type="concept", module_id="m1")
            ],
        )

    catalog = {
        "path-a": ([module("Fractions")], {"book-a"}),
        "path-b": ([module("Circuits")], {"book-b"}),
    }
    with store._connect() as db:
        ensure_kc_registry_table(db)
        db.execute(
            "INSERT INTO kc_registry(kc_id,label,updated_at,initial_prior) VALUES('kc_0123456789','Fractions',0,.6)"
        )
        for _ in range(2):
            migrate_workspace_cognition(
                db, user_id=user, workspace_id=workspace, path_catalog=catalog
            )
        rows = dict(
            (r[0], r[1])
            for r in db.execute(
                "SELECT path_id,kc_id FROM kc_objective_links WHERE objective_id='kp_1_1'"
            )
        )
        assert len(rows) == 2 and rows["path-a"] != rows["path-b"]
        assert (
            db.execute(
                "SELECT initial_prior FROM cognitive_kcs WHERE kc_id=?", (rows["path-a"],)
            ).fetchone()[0]
            == 0.6
        )
        assert (
            db.execute("SELECT kc_id FROM kc_aliases WHERE alias_norm='kc_0123456789'").fetchone()[
                0
            ]
            == rows["path-a"]
        )
        assert not db.execute("SELECT 1 FROM kc_aliases WHERE alias_norm='kp_1_1'").fetchone()
        assert (
            db.execute(
                "SELECT count(*) FROM kc_aliases WHERE alias_kind='legacy_kp_id'"
            ).fetchone()[0]
            == 2
        )


def test_legacy_review_source_recovered_before_scoped_reads(conn):
    from deeptutor.services.cognition.schema import ensure_review_material_sources

    kc = concept(conn, "Gears")
    event(conn, kc, 1, event_kind="fsrs_review", material_id="", entry_id=12)
    event(conn, kc, 2, event_kind="fsrs_review", material_id="", entry_id=12)
    event(conn, kc, 3, event_kind="undo_reversal", reverses="ev-2", material_id="", is_correct=None)
    # A pre-upgrade receipt and its reversal have no source until the older
    # notebook's durable reading reference is consulted on this device.
    conn.execute(
        "CREATE TABLE notebook_entries(id INTEGER PRIMARY KEY, origin_type, origin_ref, material_id)"
    )
    conn.execute("INSERT INTO notebook_entries VALUES(12,'reading','mechanics','')")
    sequence = list(
        conn.execute("SELECT event_id,sync_seq FROM cognitive_evidence_log ORDER BY sync_seq")
    )
    for _ in range(2):
        ensure_review_material_sources(conn)
        assert list_kc_snapshot(conn, **scope, allowed_material_ids=set()) == []
        shown = list_kc_snapshot(conn, **scope, allowed_material_ids={"mechanics"})
        assert len(shown) == 1 and shown[0]["material_id"] == "mechanics"
        assert export_cognition_delta(conn, **scope, allowed_material_ids=set())["events"] == []
        visible = export_cognition_delta(conn, **scope, allowed_material_ids={"mechanics"})[
            "events"
        ]
        assert len(visible) == 3 and all(e["material_id"] == "mechanics" for e in visible)
        assert (
            list(
                conn.execute(
                    "SELECT event_id,sync_seq FROM cognitive_evidence_log ORDER BY sync_seq"
                )
            )
            == sequence
        )
