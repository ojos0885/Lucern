"""Receiving a card is not a failed attempt or a measured review."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3
import time

import pytest

from deeptutor.reading.bilinks import stage_outline_node_to_fsrs_card
from deeptutor.reading.concept_map import build_material_concept_map
from deeptutor.reading.store import ReadingStore
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.fixture
def book(tmp_path):
    source = tmp_path / "practice.md"
    source.write_text(
        "# Practice\n\nRetrieve one idea before checking your notes.", encoding="utf-8"
    )
    store = ReadingStore(tmp_path / "reading")
    material = store.ingest(source)
    db = tmp_path / "study.db"
    return store, material.material_id, db, SQLiteSessionStore(db_path=db)


async def _accept(book, heading):
    _, mid, db, sessions = book
    draft = stage_outline_node_to_fsrs_card(
        db, heading=heading, material_title="Notes", material_id=mid, locator=1
    )
    accepted = await sessions.decide_staged_card(draft["draft_id"], "accept")
    return accepted["committed_entry_id"]


def _map(book, exam):
    store, mid, db, _ = book
    day = (datetime.now(timezone.utc) + timedelta(days=5)).date().isoformat() if exam else None
    return build_material_concept_map(store, mid, db_path=db, exam_date=day)


@pytest.mark.asyncio
@pytest.mark.parametrize("exam", [False, True])
async def test_accepting_an_unseen_card_does_not_fabricate_a_mistake_or_probability(book, exam):
    await _accept(book, "Practice")
    data = _map(book, exam)
    node = data["nodes"][0]
    assert node["mistake_count"] == 0
    assert node["avg_retrievability"] is None
    assert node["exam_retrievability"] is None
    assert node["heat_tier"] == "unreviewed"
    assert data["heatmap_summary"]["unreviewed_nodes"] == 1
    if exam:
        assert data["exam_risk_summary"]["at_risk_entry_ids"] == []


@pytest.mark.asyncio
async def test_new_cards_do_not_dilute_an_existing_projection_on_the_same_page(book):
    _, _, db, _ = book
    eid = await _accept(book, "Already studied")
    now = time.time()
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            """UPDATE practice_review_state
            SET review_count=1, last_review_at=?, stability=1.0, due_at=?, is_mistake=0
            WHERE entry_id=?""",
            (now - 86400, now + 86400, eid),
        )
    first = _map(book, True)
    assert first["exam_risk_summary"]["at_risk_entry_ids"] == [eid]
    await _accept(book, "New section")
    both = _map(book, True)
    assert both["exam_risk_summary"]["at_risk_entry_ids"] == [eid]
    node = both["nodes"][0]
    assert node["exam_retrievability"] == first["nodes"][0]["exam_retrievability"]
    assert node["mistake_count"] == 0


@pytest.mark.asyncio
async def test_a_recorded_mistake_needs_attention_but_is_not_an_fsrs_measurement(book):
    _, _, db, _ = book
    eid = await _accept(book, "Practice")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE practice_review_state SET is_mistake=1 WHERE entry_id=?", (eid,))
    node = _map(book, True)["nodes"][0]
    assert node["mistake_count"] == 1
    assert node["heat_tier"] == "warning"
    assert node["exam_retrievability"] is None


def _plan(book):
    from deeptutor.services.practice.exam_triage import analyze_exam_triage

    day = (datetime.now(timezone.utc) + timedelta(days=7)).date().isoformat()
    return analyze_exam_triage(book[2], exam_date=day, material_id=book[1])


@pytest.mark.asyncio
async def test_the_exam_plan_can_prioritize_a_card_without_claiming_to_predict_it(book):
    await _accept(book, "Practice")
    plan = _plan(book)
    assert plan["workload"]["focus_cram_limit"] == 1
    assert plan["reviewed_card_count"] == 0
    assert plan["reviewed_exam_recall_pct"] is None
    assert all("提分" not in action["detail"] for action in plan["actions"])


@pytest.mark.asyncio
async def test_a_plan_reports_only_observed_cards_and_avoids_empty_cram_actions(book):
    _, _, db, _ = book
    eid = await _accept(book, "Reviewed first")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            """UPDATE practice_review_state
            SET review_count=1, last_review_at=?, stability=60.0, is_mistake=0
            WHERE entry_id=?""",
            (time.time(), eid),
        )

    before = _plan(book)
    assert before["workload"]["focus_cram_limit"] == 0
    assert not any(x["id"] == "launch_cram_deck" for x in before["actions"])
    assert before["reviewed_exam_recall_pct"] > 90
    await _accept(book, "Still new")
    after = _plan(book)
    assert after["total_active_cards"] == 2
    assert after["reviewed_card_count"] == 1
    assert after["reviewed_exam_recall_pct"] == before["reviewed_exam_recall_pct"]


def test_the_plan_honors_the_cram_queue_limit_and_counts_beyond_the_preview(book, monkeypatch):
    from deeptutor.services.practice import exam_triage

    def load_cards(*args, **kwargs):
        return [{"entry_id": number, "review_count": 0} for number in range(128)]

    monkeypatch.setattr(exam_triage, "_load_active_cards_for_triage", load_cards)
    plan = _plan(book)
    assert len(plan["top_risk_cards"]) == 40
    assert plan["counts"]["high_risk_total"] == 128
    limit = plan["workload"]["focus_cram_limit"]
    assert limit == 100
    queue = exam_triage.build_exam_cram_queue(book[2], exam_date=plan["exam_date"], limit=limit)
    assert len(queue["entry_ids"]) == limit
    assert plan["reviewed_exam_recall_pct"] is None

    monkeypatch.setattr(exam_triage, "_load_active_cards_for_triage", lambda *a, **kw: [])
    empty = _plan(book)
    assert empty["reviewed_card_count"] == 0
    assert empty["reviewed_exam_recall_pct"] is None
    assert empty["actions"] == []


@pytest.mark.asyncio
async def test_due_recall_never_reports_a_queue_prior_as_an_observation(book):
    _, _, db, _ = book
    store = PracticeStore(db)
    eid = await _accept(book, "New section")
    fresh = store.overview("UTC")
    assert fresh["due"] == 1
    assert fresh["reviewed_due_count"] == 0
    assert fresh["reviewed_due_retrievability"] is None
    now = time.time()
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            """UPDATE practice_review_state SET review_count=2,
            last_review_at=?, effective_anchor_at=?, stability=1.0, due_at=? WHERE entry_id=?""",
            (now - 86400, now - 86400, now - 5, eid),
        )
    first = store.overview("UTC", now=now)
    assert first["reviewed_due_count"] == 1
    assert first["reviewed_due_retrievability"] == pytest.approx(0.90, abs=0.001)
    second_id = await _accept(book, "No history")
    timestamp = time.time() + 1
    mixed = store.overview("UTC", now=timestamp)
    assert mixed["due"] == 2
    assert mixed["reviewed_due_count"] == 1
    assert mixed["reviewed_due_retrievability"] == pytest.approx(
        first["reviewed_due_retrievability"], abs=0.001
    )
    assert mixed["avg_retrievability"] > mixed["reviewed_due_retrievability"]
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE practice_review_state SET suspended=1 WHERE entry_id=?", (eid,))
        conn.execute(
            "UPDATE practice_review_state SET review_count=3, last_review_at=NULL WHERE entry_id=?",
            (second_id,),
        )
    incomplete = store.overview("UTC", now=timestamp)
    assert incomplete["reviewed_due_count"] == 0
    assert incomplete["reviewed_due_retrievability"] is None


@pytest.mark.asyncio
async def test_outline_card_preserves_distinct_topics_from_one_book_and_dedupes(book):
    _, mid, db, sessions = book
    title = "A teacher's handbook of strategies for reading and retention"
    headings = [
        "The role of spacing in long-term retention",
        "Interleave short worked examples with novel problems that students have to solve",
        "从观察到结论的证据",
    ]
    for page, heading in enumerate(headings, 1):
        draft = stage_outline_node_to_fsrs_card(
            db, heading=heading, material_title=title, material_id=mid, locator=page
        )
        await sessions.decide_staged_card(draft["draft_id"], "accept")
        duplicate = stage_outline_node_to_fsrs_card(
            db, heading=heading, material_title=title, material_id=mid, locator=page
        )
        assert duplicate["deduplicated"] and duplicate["draft_id"] == draft["draft_id"]
    with closing(sqlite3.connect(db)) as conn:
        rows = conn.execute(
            """SELECT n.section_title, k.kc_id, k.display_name, r.review_count
                 FROM notebook_entries n JOIN cognitive_kcs k ON n.knowledge_point_id=k.kc_id
                 JOIN practice_review_state r ON n.id=r.entry_id ORDER BY n.id"""
        ).fetchall()
    assert len(rows) == len(headings)
    assert len({r[1] for r in rows}) == len(headings)
    assert [r[2] for r in rows] == headings
    assert [(r[0], r[3]) for r in rows] == [("p.1", 0), ("p.2", 0), ("p.3", 0)]


@pytest.mark.parametrize("heading", ["Section 6", "p.34", "kc_012345678901", "paper:ref:result"])
def test_non_topic_outline_headings_are_not_trusted_as_canonical_ids(book, heading):
    _, mid, db, _ = book
    draft = stage_outline_node_to_fsrs_card(
        db, heading=heading, material_title="Signals and systems", material_id=mid, locator=1
    )
    with closing(sqlite3.connect(db)) as conn:
        assert not conn.execute(
            "SELECT knowledge_point_id FROM practice_staged_cards WHERE draft_id=?",
            (draft["draft_id"],),
        ).fetchone()[0]
