"""Regression tests ensuring reading-drill mistakes are reviewable the same day."""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from typing import Any

import pytest

from deeptutor.reading.socratic_drill import SocraticDrillService
from deeptutor.reading.store import ReadingStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.storage.sqlite_conn import connect_sqlite


def _seed_material(
    reading_store: ReadingStore,
    *,
    seed_key: str,
    title: str,
    page_text: str,
    material_kind: str = "general",
) -> str:
    content_id = hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:16]
    mat_dir = reading_store.root / content_id
    (mat_dir / "units").mkdir(parents=True, exist_ok=True)
    (mat_dir / "units" / "0001.txt").write_text(page_text, encoding="utf-8")
    (mat_dir / "outline.json").write_text("[]", encoding="utf-8")
    manifest = {
        "material_id": content_id,
        "title": title,
        "filename": f"{content_id}.txt",
        "source_type": "upload",
        "source_kind": "file",
        "render_mode": "text",
        "extractor": "plain_text",
        "unit": "page",
        "unit_count": 1,
        "revision": 1,
        "material_kind": material_kind,
        "classification_source": "user",
        "paper_meta": {"title": title} if material_kind == "paper" else {},
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    (mat_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return content_id


def _stub_llm(monkeypatch: pytest.MonkeyPatch, responder: Any) -> None:
    async def _fake_complete(prompt: str, system_prompt: str = "", **_kwargs: Any) -> str:
        payload = responder(f"{system_prompt}\n{prompt}")
        return payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)

    monkeypatch.setattr("deeptutor.services.llm.complete", _fake_complete)


def test_auto_enqueued_and_opt_in_drill_mistakes_are_due_today(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rstore = ReadingStore(tmp_path / "reading")
    db_path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path)
    svc = SocraticDrillService(reading_store=rstore, db_path=db_path, workbench_cache=None)

    mid = _seed_material(
        rstore,
        seed_key="rm_same_day_due_01",
        title="Linear Algebra Notes",
        page_text="A square matrix A is invertible if and only if det(A) != 0.",
    )

    def _responder(text: str) -> dict[str, Any]:
        if "items" in text:
            return {
                "items": [
                    {
                        "concept_title": "Invertibility criterion",
                        "question": "When is a square matrix invertible?",
                        "locator": 1,
                        "expected_key_points": ["Determinant is nonzero"],
                        "evidence_quote": "A square matrix A is invertible if and only if det(A) != 0.",
                        "common_misconception": "Confusing determinant with trace.",
                    },
                    {
                        "concept_title": "Zero determinant",
                        "question": "What does det(A)=0 imply about invertibility?",
                        "locator": 1,
                        "expected_key_points": ["Matrix is singular / not invertible"],
                        "evidence_quote": "A square matrix A is invertible if and only if det(A) != 0.",
                        "common_misconception": "Assuming it can still be inverted.",
                    },
                ]
            }
        return {
            "verdict": "misconception",
            "what_is_solid": "",
            "misalignment": "Confuses determinant with trace.",
            "missing_link": "Invertibility requires det(A) != 0.",
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": "Invertibility requires nonzero determinant.",
        }

    _stub_llm(monkeypatch, _responder)

    drill = asyncio.run(svc.start_drill(mid, page_from=1, page_to=1, language="en"))
    r0 = asyncio.run(
        svc.submit_answer(drill.drill_id, item_id=drill.items[0].item_id, answer_text="Trace is nonzero.")
    )
    after_auto = time.time()
    assert r0.routed_destination == "fsrs_staged"

    with closing(connect_sqlite(db_path, row_factory=sqlite3.Row)) as conn:
        staged = conn.execute(
            "SELECT status, committed_entry_id FROM practice_staged_cards WHERE draft_id = ?",
            (r0.routed_ref_id,),
        ).fetchone()
        assert staged is not None
        assert staged["status"] == "auto_enqueued"
        eid0 = int(staged["committed_entry_id"])
        row0 = conn.execute(
            "SELECT due_at, is_mistake FROM practice_review_state WHERE entry_id = ?",
            (eid0,),
        ).fetchone()
        assert row0 is not None
        assert int(row0["is_mistake"]) == 1
        assert float(row0["due_at"]) <= after_auto + 1.0

    # Explicit opt-in on a resolved paper drill item must also be immediately due today
    paper_mid = _seed_material(
        rstore,
        seed_key="rm_same_day_due_paper_01",
        title="Matrix Theory Paper",
        page_text="A square matrix A is invertible if and only if det(A) != 0.",
        material_kind="paper",
    )
    paper_drill = asyncio.run(svc.start_drill(paper_mid, page_from=1, page_to=1, language="en"))
    p0 = asyncio.run(
        svc.submit_answer(
            paper_drill.drill_id,
            item_id=paper_drill.items[0].item_id,
            answer_text="Trace is nonzero.",
        )
    )
    assert p0.routed_destination == "paper_note"
    opt_res = svc.opt_in_memory(paper_drill.drill_id, item_ids=[paper_drill.items[0].item_id])
    after_opt_in = time.time()
    assert opt_res.committed_count == 1
    eid1 = opt_res.entry_ids[0]
    with closing(connect_sqlite(db_path, row_factory=sqlite3.Row)) as conn:
        row1 = conn.execute(
            "SELECT due_at, is_mistake FROM practice_review_state WHERE entry_id = ?",
            (eid1,),
        ).fetchone()
        assert row1 is not None
        assert int(row1["is_mistake"]) == 1
        assert float(row1["due_at"]) <= after_opt_in + 1.0
