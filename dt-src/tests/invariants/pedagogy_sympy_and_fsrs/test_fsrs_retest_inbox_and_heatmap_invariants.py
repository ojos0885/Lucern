"""Batch 3 invariants across scheduling, closed-book gates, staging and exam evidence."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from deeptutor.learning import scheduler as learning
from deeptutor.services.exam_heatmap import models, roi_engine
from deeptutor.services.practice import (
    card_inbox,
    closed_book,
    fsrs_optimizer_local as optimizer,
    learner_model,
    retention_engine,
    scheduler,
)
from deeptutor.services.practice.storage import PracticeStore, ReviewConflict, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from tests.cognition_assertions import persisted_kc

DAY = scheduler.DAY
NOW = 20_000 * DAY + 3600
DEFAULT = learning.DEFAULT_FSRS_WEIGHTS


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "student.db"
    SQLiteSessionStore(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        initialize_practice(conn)
        for i in range(1, 10):
            conn.execute(
                """INSERT INTO notebook_entries(id,question,correct_answer,material_id,material_title,
                   knowledge_point_id,origin_ref,question_id,created_at,updated_at)
                   VALUES(?, '2+2?', '4', 'book', 'Book', 'kc', 'source', ?, 1, 1)""",
                (i, f"q{i}"),
            )
            conn.execute(
                """INSERT OR REPLACE INTO practice_review_state(entry_id,first_wrong_at,due_at,stability,
                   difficulty,last_review_at,review_count,version)
                   VALUES(?, ?, ?, ?, 5, ?, 3, 4)""",
                (i, NOW - 15 * DAY, NOW + (3600 if i == 9 else -60), i, NOW - 10 * DAY),
            )
    return path


def _row(db, sql, *params):
    with closing(sqlite3.connect(db)) as conn:
        return conn.execute(sql, params).fetchone()


def _card(db, entry=1):
    return _row(db, "SELECT version,due_at,stability FROM practice_review_state WHERE entry_id=?", entry)


def _history(cards, days):
    return [
        [(day * DAY, 3 if card % 3 else 1, int(card % 3 != 0)) for day in range(days)]
        for card in range(cards)
    ]


def test_four_hundred_real_reviews_from_one_card_never_activate(db):
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.executemany(
            """INSERT INTO practice_review_events(
                request_id,entry_id,rating,answer,reviewed_at,outcome_json,hint_level_used,answer_revealed
            ) VALUES (?, 1, 'good', '4', ?, ?, 0, 0)""",
            [(f"good-{day}", NOW + day * DAY, json.dumps({"correct": True})) for day in range(400)],
        )
        histories, raw_n = optimizer.extract_clean_card_histories(conn)
    assert raw_n == 400 and len(histories) == 1
    profile = optimizer.fit_personalized_fsrs_weights(db, force=True, aggregate_all=False)
    assert not profile["active"] and profile["valid_reviews"] == 21


def test_one_card_and_one_shot_cards_cannot_train_even_with_force(db, monkeypatch):
    def forbidden(*args):
        pytest.fail("optimizer ran without independent delayed outcomes")

    monkeypatch.setattr(optimizer, "_fit_weights_coordinate_descent", forbidden)
    for histories in (
        [[(i * DAY, 3, 1) for i in range(400)]],
        _history(400, 1),
        _history(379, 1) + _history(1, 21),
        [[(i * DAY, 3, 1) for i in range(10)] for _ in range(50)],
        [[(i * 60, 3, 1) for i in range(10)] for _ in range(50)],
    ):
        monkeypatch.setattr(
            optimizer, "extract_clean_card_histories", lambda *a, **kw: (histories, 400)
        )
        result = optimizer.fit_personalized_fsrs_weights(db, force=True, aggregate_all=False)
        assert not result["active"]
        assert optimizer.get_active_fsrs_weights(db, aggregate_all=False) == DEFAULT


def test_temporal_holdout_needs_both_outcomes_across_cards_and_safe_transfer(db, monkeypatch):
    histories = _history(50, 10)
    assert optimizer._holdout_boundary(histories) == 8 * DAY
    only_successes = [seq[:8] + [(8 * DAY, 3, 1), (9 * DAY, 3, 1)] for seq in histories]
    assert optimizer._holdout_boundary(only_successes) is None
    assert optimizer._safe_transfer(DEFAULT)
    extreme = tuple(hi for _, hi in learning.FSRS_WEIGHT_BOUNDS)
    assert not optimizer._safe_transfer(extreme)
    prior = (DEFAULT[0] + 0.01, *DEFAULT[1:])
    with closing(sqlite3.connect(db)) as conn, conn:
        optimizer.ensure_personalized_fsrs_table(conn)
        conn.execute(
            """INSERT INTO practice_personalized_fsrs(singleton_id, active, weights_json, fitted_at)
               VALUES (1,1,?,?)""", (json.dumps(prior), NOW),
        )
    monkeypatch.setattr(optimizer, "extract_clean_card_histories", lambda *a, **kw: (histories, 500))
    monkeypatch.setattr(optimizer, "_fit_weights_coordinate_descent", lambda *a: extreme)
    optimizer.fit_personalized_fsrs_weights(db, force=True, aggregate_all=False)
    assert optimizer.get_active_fsrs_weights(db, aggregate_all=False) == prior


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), -1])
def test_bad_input_cannot_write_or_mix_weight_versions(db, bad):
    before = _card(db)
    with pytest.raises(ValueError):
        PracticeStore(db).review(1, "bad-clock", 4, "good", "4", now=bad)
    with pytest.raises(ValueError):
        scheduler.schedule({}, "good", bad)
    with pytest.raises(ValueError):
        scheduler.schedule({"review_count": bad}, "good", NOW)
    with pytest.raises(ValueError):
        scheduler.schedule({}, "good", NOW, desired_retention=bad)
    with pytest.raises(ValueError):
        learning.FSRSScheduler(desired_retention=bad)
    assert _card(db) == before
    assert not _row(db, "SELECT COUNT(*) FROM practice_review_events")[0]
    poisoned = (DEFAULT[0] + 0.01, *DEFAULT[1:20], bad)
    assert learning.FSRSScheduler(weights=poisoned).weights == DEFAULT
    assert scheduler.schedule({}, "good", NOW, weights=poisoned) == scheduler.schedule({}, "good", NOW)


def test_legacy_and_current_decay_prediction_display_and_review_share_one_snapshot(db, monkeypatch):
    legacy = (DEFAULT[0] + 0.01, *DEFAULT[1:19])
    full = (*legacy, *DEFAULT[19:])
    assert learning.FSRSScheduler(weights=legacy).weights == full
    assert learning.fsrs_decay_for_weights(legacy) == -full[20]
    store = PracticeStore(db)
    state = store.state(1)
    assert scheduler.schedule(state, "good", NOW, weights=legacy) == scheduler.schedule(
        state, "good", NOW, weights=full
    )
    weights = (*full[:20], 0.4)
    expected = scheduler.compute_card_retrievability(state, NOW, weights=weights)
    assert expected != scheduler.compute_card_retrievability(state, NOW)
    assert scheduler.enrich_state_with_fsrs(state, NOW, weights=weights)["retrievability"] == expected
    monkeypatch.setattr(optimizer, "get_active_fsrs_weights", lambda path: weights)
    result = store.review(1, "active-weights", 4, "good", "4", now=NOW)
    assert result["predicted_retrievability"] == round(expected, 4)
    assert _card(db)[2] == pytest.approx(scheduler.schedule(state, "good", NOW, weights=weights)["stability"])


def _register(db, entry=1, **params):
    request = dict(entry_id=entry, material_id="book", kc_id="kc", question="2+2?",
                   expected_answer="4", hints_used=1, now_ts=NOW)
    return closed_book.register_hint_assisted_solve(db, **{**request, **params})


def _submit(db, event, answer="4", day=1):
    return closed_book.submit_closed_book_retest(
        db, retest_id=event["retest_id"], user_answer=answer, now_ts=NOW + day * DAY + 5,
    )


def _blocked(db):
    return _row(db, "SELECT closed_book_pending FROM learner_kc_state WHERE kc_id=?",
                persisted_kc(db, "kc"))[0]


def test_retest_idempotency_truthful_unlock_and_card_versions(db):
    first = _register(db, solve_event_id="solve-1")
    assert first["blocked"] and _card(db)[0] == 5
    assert _register(db, hints_used=0)["blocked"]
    assert _register(db, solve_event_id="solve-1")["retest_id"] == first["retest_id"]
    assert _card(db)[0] == 5
    with pytest.raises(ReviewConflict):
        PracticeStore(db).review(1, "stale-review", 4, "good", "4", now=NOW + 1)
    second = _register(db, 2)
    assert _register(db, 2)["retest_id"] == second["retest_id"]
    zero, other = learner_model.apply_closed_book_mastery_cap(db, [
        {"kc_id": "kc", "material_id": "book", "mastery_prob": 0},
        {"kc_id": "kc", "material_id": "other", "mastery": 1},
    ])
    assert zero["closed_book_blocked"] and zero["mastery_prob"] == 0
    assert not other["closed_book_blocked"]
    for _ in range(2):
        result = _submit(db, first)
        assert result["closed_book_passed"] and result["blocked"] and not result["mastery_unlocked"]
    assert _card(db)[0] == 6 and _blocked(db)
    assert _register(db, solve_event_id="solve-1")["retest_id"] == first["retest_id"]
    assert _submit(db, second, "8")["blocked"] and _card(db, 2)[0] == 6
    passed = _submit(db, second, day=2)
    assert not passed["blocked"] and passed["mastery_unlocked"] and not _blocked(db)
    assert _card(db, 2)[0] == 7
    assert _row(db, "SELECT COUNT(*) FROM practice_closed_book_retests")[0] == 2


@pytest.mark.asyncio
async def test_registration_contract_replays_one_event_and_distinguishes_versions(db, monkeypatch):
    from deeptutor.api.routers import study_retests as routes
    from deeptutor.api.contracts.responses import practice as responses

    monkeypatch.setattr(routes, "_db_path", lambda: db)
    payload = routes.ClosedBookRegisterRequest(
        solve_event_id="same", question="2+2?", expected_answer="4", hints_used=1, kc_id="kc",
    )
    first = await routes.post_register_closed_book(payload)
    again = await routes.post_register_closed_book(payload)
    assert first["retest_id"] == again["retest_id"]
    assert responses.PostRegisterClosedBookResponse.model_validate(again).blocked
    another = await routes.post_register_closed_book(payload.model_copy(update={"solve_event_id": "new"}))
    assert another["retest_id"] != first["retest_id"]
    before_due = await routes.post_submit_closed_book(
        routes.ClosedBookSubmitRequest(retest_id=first["retest_id"], user_answer="4")
    )
    assert responses.PostSubmitClosedBookResponse.model_validate(before_due).blocked
    assert _register(db, question="v1")["retest_id"] != _register(db, question="v2")["retest_id"]


def test_material_caps_differ_while_whole_kc_waits_for_last_material(db):
    a = _register(db)
    b = _register(db, entry=0, material_id="second")
    result = _submit(db, a)
    assert result["blocked"] and not result["mastery_unlocked"] and _blocked(db)
    caps = learner_model.apply_closed_book_mastery_cap(db, [
        {"kc_id": "kc", "material_id": "book"},
        {"kc_id": "kc", "material_id": "second"},
        {"kc_id": "kc"},
    ])
    assert [row["closed_book_blocked"] for row in caps] == [False, True, True]
    assert _submit(db, b, day=2)["mastery_unlocked"] and not _blocked(db)


@pytest.mark.asyncio
async def test_delete_cancels_pending_and_failed_without_manufacturing_a_pass(db):
    store = SQLiteSessionStore(db)
    first = _register(db)
    second = _register(db, 2)
    _submit(db, first, "8")
    standalone = _register(db, 0, kc_id="standalone")
    assert await store.delete_notebook_entry(1)
    assert _blocked(db)
    assert await store.delete_notebook_entry(2)
    with pytest.raises(LookupError):
        _register(db, 2, solve_event_id="late-request")
    assert not _blocked(db)
    for event in (first, second):
        assert _row(db, """SELECT status,last_error_code,closed_book_passed_at
                    FROM practice_closed_book_retests WHERE retest_id=?""", event["retest_id"]) == (
            "cancelled", "source_deleted", None,
        )
        with pytest.raises(LookupError):
            _submit(db, event, day=3)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE practice_closed_book_retests SET status='pending' WHERE entry_id=2")
    due = closed_book.list_due_closed_book_retests(db, now_ts=NOW + 3 * DAY)
    assert [r["retest_id"] for r in due] == [standalone["retest_id"]]


@pytest.mark.asyncio
async def test_delete_rollback_keeps_retest_and_projection_together(db):
    store = SQLiteSessionStore(db)
    event = _register(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TRIGGER veto_delete BEFORE DELETE ON notebook_entries
                        BEGIN SELECT RAISE(ABORT, 'test rollback'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="test rollback"):
        await store.delete_notebook_entry(1)
    assert _blocked(db)
    assert _row(db, "SELECT status FROM practice_closed_book_retests WHERE retest_id=?",
                event["retest_id"]) == ("pending",)


def test_spread_cas_keeps_riskiest_cards_and_never_clobbers_a_concurrent_review(db, monkeypatch):
    original = retention_engine.compute_card_retrievability
    concurrent = []

    def race(*args, **kwargs):
        if not concurrent:
            receipt = PracticeStore(db).review(7, "racing-review", 4, "good", "4", now=NOW)
            concurrent.append(_card(db, 7))
            assert concurrent[0] == (receipt["version"], receipt["due_at"], receipt["stability"])
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("UPDATE practice_review_state SET suspended=1 WHERE entry_id=8")
        return original(*args, **kwargs)

    monkeypatch.setattr(retention_engine, "compute_card_retrievability", race)
    result = retention_engine.smooth_overdue_backlog(db, keep_today=5, timezone_name="UTC", now=NOW)
    assert result["rescheduled_count"] == sum(result["per_day_counts"].values()) == 1
    assert result["kept_today"] == 5
    assert [_card(db, i)[0] for i in range(1, 6)] == [4] * 5
    assert _card(db, 6)[0] == 5 and _card(db, 6)[1] > NOW
    assert _card(db, 7) == concurrent[0] and concurrent[0][0] == 5
    assert _card(db, 8)[0] == 4
    assert _card(db, 9)[:2] == (4, NOW + 3600)
    PracticeStore(db).review(6, "after-spread", 5, "good", "4", now=NOW + 1)
    assert _card(db, 6)[0] == 6


def test_inbox_complete_identity_across_sources_and_concurrent_writers(db):
    def stage(source="chat", question="Identify the formula", answer="CO", **kwargs):
        return card_inbox.stage_card_to_inbox(
            db, question=question, correct_answer=answer, source_kind=source, **kwargs
        )["draft_id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(stage, ["chat", "reading", "reading", "chat"]))
    assert len(set(ids)) == 1
    assert _row(db, "SELECT COUNT(*) FROM practice_staged_card_sources WHERE draft_id=?", ids[0])[0] == 2
    assert len({
        ids[0], stage(answer="Co"), stage(material_id="m"), stage(question_type="short_answer"),
        stage(question="x" * 241 + "A"), stage(question="x" * 241 + "B"),
        stage(answer="x" * 241 + "A"), stage(answer="x" * 241 + "B"),
    }) == 8
    assert _row(db, "SELECT correct_answer FROM practice_staged_cards WHERE draft_id=?", ids[0]) == ("CO",)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE practice_staged_cards SET fingerprint=?", ("a" * 24,))
    assert stage("reading", locator=7) == ids[0]
    assert _row(db, "SELECT COUNT(*) FROM practice_staged_cards")[0] == 8
    assert card_inbox._card_fingerprint("q", "a", "m", "image_occlusion", occlusion={"bbox": [1,2,3,4]}) != (
        card_inbox._card_fingerprint("q", "a", "m", "image_occlusion", occlusion={"bbox": [1,2,4,5]})
    )


@pytest.mark.asyncio
async def test_reading_and_post_turn_draft_share_identity_before_auto_enqueue(db, monkeypatch):
    from unittest.mock import AsyncMock

    from deeptutor.services.practice.closed_loop_engine import staging_ops

    question = "求复合函数 $f(x) = \\sin(3x)$ 的一阶导数 $f'(x)$。"
    answer = "3*cos(3*x)"
    draft = card_inbox.stage_card_to_inbox(
        db, question=question, correct_answer=answer, source_kind="reading", material_id="book",
    )
    model = AsyncMock(return_value=None)
    monkeypatch.setattr(staging_ops, "_call_llm_json", model)
    before = _row(db, "SELECT COUNT(*) FROM notebook_entries")
    created = await staging_ops.auto_draft_staged_cards_from_turn(
        db, user_prompt=question, assistant_answer="观察内层函数，按照链式法则先求外层导数，再乘以内层导数。" * 12,
        material_id="book", turn_id="math-turn", session_id="session",
        reference_solution={
            "canonical_question": question, "final_answer": answer,
            "knowledge_point": "复合函数链式求导", "verified": True, "verification_tier": "sympy",
        },
    )
    assert not created and _row(db, "SELECT COUNT(*) FROM notebook_entries") == before
    assert not await staging_ops.auto_draft_staged_cards_from_turn(
        db, user_prompt=question, assistant_answer="同一轮回复重放" * 50,
        material_id="book", turn_id="math-turn", session_id="session",
    )
    model.assert_awaited_once()
    assert _row(db, "SELECT COUNT(*) FROM practice_staged_cards") == (1,)
    assert _row(db, """SELECT COUNT(DISTINCT source_kind) FROM practice_staged_card_sources
                       WHERE draft_id=?""", draft["draft_id"]) == (2,)


def test_no_exam_evidence_and_track_exclusion_cannot_recommend(tmp_path, monkeypatch):
    from deeptutor.learning.atlas import loader

    registry = SimpleNamespace(
        iter_subject_kcs=lambda _: [SimpleNamespace(
            atlas_kc_id="k", kaoyan_tracks=["M1"], module_id="module", name_zh="K",
        )],
        get_subject_or_none=lambda _: None,
        get_v2_plan=lambda _: None,
    )
    monkeypatch.setattr(loader, "get_atlas_registry", lambda: registry)
    options = dict(scope_id="u_calc", mode="user_set_only", cognition_db_path=tmp_path / "empty.db")
    overlay = roi_engine.compute_exam_overlay(**options)
    k = overlay["kc_heat"]["k"]
    assert k["exam_weight"] == k["roi"] == 0
    assert not k["official_evidence"] and not k["user_evidence"]
    assert not roi_engine.compute_exam_overlay(track="M2", **options)["kc_heat"]


@pytest.mark.parametrize("bbox", [None, [], [0, 0, 0, 1], [0, 0, 1, float("nan")]])
def test_exam_anchor_degrades_to_known_page_without_fabricating_precision(bbox):
    args = dict(evidence_id="ev", material_id="pdf", bbox_norm=bbox, quote="")
    page = models.build_exam_evidence_pdf_anchor(page_1based=3, **args)
    assert page["page_1based"] == 3 and page["bbox_norm"] is page["bbox_grid_1000"] is None
    assert models.build_exam_evidence_pdf_anchor(page_1based=0, **args)["page_1based"] == 0
    valid = models.build_exam_evidence_pdf_anchor(
        page_1based=1, **{**args, "bbox_norm": [0.1, 0.2, 0.6, 1]},
    )
    assert valid["bbox_grid_1000"] == [100, 200, 600, 1000]
