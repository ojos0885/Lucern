"""Receiving a card is not a failed attempt or a measured review."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3
import time

import pytest

from deeptutor.reading.bilinks import stage_outline_node_to_fsrs_card
from deeptutor.reading.concept_map import build_material_concept_map
from deeptutor.reading.store import ReadingStore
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
