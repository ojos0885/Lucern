"""Unit and FSM tests for SocraticDrill (M2-02)."""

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

from deeptutor.reading.models import MaterialNotFound, ReadingError
from deeptutor.reading.socratic_drill import SocraticDrillService
from deeptutor.reading.store import ReadingStore
from deeptutor.services.practice.card_inbox import DAILY_SOFT_CAP
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.storage.sqlite_conn import connect_sqlite


def _seed_material(
    reading_store: ReadingStore,
    *,
    seed_key: str,
    title: str,
    pages_text: list[str],
    material_kind: str,
) -> str:
    content_id = hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:16]
    mat_dir = reading_store.root / content_id
    (mat_dir / "units").mkdir(parents=True, exist_ok=True)
    for idx, txt in enumerate(pages_text, start=1):
        (mat_dir / "units" / f"{idx:04d}.txt").write_text(txt, encoding="utf-8")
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
        "unit_count": len(pages_text),
        "revision": 1,
        "material_kind": material_kind,
        "classification_source": "user",
        "paper_meta": {"title": title} if material_kind == "paper" else {},
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    (mat_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return content_id


def _make_service(tmp_path: Path) -> tuple[SocraticDrillService, ReadingStore, Path, None]:
    rstore = ReadingStore(tmp_path / "reading")
    db_path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path)
    svc = SocraticDrillService(reading_store=rstore, db_path=db_path, workbench_cache=None)
    return svc, rstore, db_path, None


def _stub_llm_complete(monkeypatch: pytest.MonkeyPatch, responder: Any) -> None:
    async def _fake_complete(prompt: str, system_prompt: str = "", **_kwargs: Any) -> str:
        payload = responder(f"{system_prompt}\n{prompt}")
        return payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)

    monkeypatch.setattr("deeptutor.services.llm.complete", _fake_complete)


def _stub_llm_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _offline(*_args: Any, **_kwargs: Any) -> str:
        raise RuntimeError("offline")

    monkeypatch.setattr("deeptutor.services.llm.complete", _offline)


def test_offline_fallback_starts_sequential_drill_and_validates_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_llm_offline(monkeypatch)
    svc, rstore, _db_path, _wb = _make_service(tmp_path)
    mid = _seed_material(
        rstore,
        seed_key="rm_fsm_01",
        title="Thermodynamics",
        pages_text=[
            "The first law of thermodynamics expresses conservation of internal energy dU = dQ - dW.",
            "Entropy S is a state function that never decreases in an isolated adiabatic process.",
        ],
        material_kind="general",
    )

    with pytest.raises(ReadingError):
        asyncio.run(svc.start_drill(mid, page_from=2, page_to=1, language="en"))
    with pytest.raises(ReadingError):
        asyncio.run(svc.start_drill(mid, page_from=1, page_to=5, language="en"))
    with pytest.raises(MaterialNotFound):
        asyncio.run(svc.start_drill("0123456789abcdef", page_from=1, page_to=1, language="en"))

    view = asyncio.run(svc.start_drill(mid, page_from=1, page_to=2, language="en"))
    assert view.track == "textbook"
    assert view.status == "active"
    assert view.total_items == 3
    assert view.current_index == 0
    assert len(view.items) == 1
    dumped = view.model_dump()
    assert "expected_key_points" not in dumped["items"][0]
    assert "common_misconception" not in dumped["items"][0]
    assert dumped["items"][0]["evidence_quote"] == ""

    # Answering locked future item is rejected
    session_server = svc._load_session(view.drill_id)
    locked_id = session_server.items[1].item_id
    with pytest.raises(ReadingError):
        asyncio.run(
            svc.submit_answer(view.drill_id, item_id=locked_id, answer_text="attempt")
        )


def test_followup_cap_enforced_even_if_llm_keeps_returning_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc, rstore, db_path, _wb = _make_service(tmp_path)
    mid = _seed_material(
        rstore,
        seed_key="rm_fsm_cap",
        title="Probability",
        pages_text=["Bayes theorem computes P(A|B) = P(B|A)P(A)/P(B) for P(B) > 0."],
        material_kind="general",
    )

    def _responder(prompt: str) -> dict[str, Any]:
        if "Generate 3 open questions" in prompt:
            return {
                "items": [
                    {
                        "question": "State Bayes theorem and its denominator condition.",
                        "locator": 1,
                        "expected_key_points": ["P(A|B) = P(B|A)P(A)/P(B)", "P(B) > 0"],
                        "evidence_quote": "Bayes theorem computes P(A|B) = P(B|A)P(A)/P(B) for P(B) > 0.",
                        "common_misconception": "Forgetting P(B) > 0.",
                    }
                ]
                * 3
            }
        # Stub tries to force followup on every round
        return {
            "verdict": "partial",
            "what_is_solid": "Mentions conditional probability.",
            "misalignment": "",
            "missing_link": "P(B) > 0",
            "needs_followup": True,
            "followup_prompt": "What about P(B)?",
            "blindspot_summary": "",
        }

    _stub_llm_complete(monkeypatch, _responder)

    drill = asyncio.run(svc.start_drill(mid, page_from=1, page_to=1, language="en"))
    item0 = drill.items[0]

    r1 = asyncio.run(
        svc.submit_answer(drill.drill_id, item_id=item0.item_id, answer_text="P(A|B) relates to P(B|A)")
    )
    assert r1.needs_followup is True
    assert r1.unlocked_next is False
    assert r1.session.items[0].followup_count == 1
    assert r1.session.items[0].evidence_quote == ""

    # Round 2 MUST NOT trigger a second followup; resolves as slip (0 FSRS)
    r2 = asyncio.run(
        svc.submit_answer(
            drill.drill_id,
            item_id=item0.item_id,
            answer_text="P(A|B) = P(B|A)P(A)/P(B) and denominator P(B) > 0",
        )
    )
    assert r2.needs_followup is False
    assert r2.verdict == "slip"
    assert r2.routed_destination == "none"
    assert r2.unlocked_next is True
    assert r2.session.items[0].resolved is True
    assert r2.session.items[0].evidence_quote != ""
    assert len(r2.session.items) == 2

    with closing(connect_sqlite(db_path)) as conn:
        initialize_practice(conn)
        assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] == 0


def test_textbook_misconception_stages_and_respects_daily_soft_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc, rstore, db_path, _wb = _make_service(tmp_path)
    mid = _seed_material(
        rstore,
        seed_key="rm_fsm_cap15",
        title="Linear Algebra",
        pages_text=["A matrix is invertible iff its determinant is nonzero."],
        material_kind="general",
    )

    def _responder(prompt: str) -> dict[str, Any]:
        if "Generate 3 open questions" in prompt:
            return {
                "items": [
                    {
                        "question": "When is a square matrix invertible?",
                        "locator": 1,
                        "expected_key_points": ["Determinant is nonzero"],
                        "evidence_quote": "A matrix is invertible iff its determinant is nonzero.",
                        "common_misconception": "Thinking zero trace implies non-invertible.",
                    }
                ]
                * 3
            }
        return {
            "verdict": "misconception",
            "what_is_solid": "",
            "misalignment": "Confuses determinant with matrix trace.",
            "missing_link": "Determinant must be nonzero for invertibility.",
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": "Invertibility requires nonzero determinant.",
        }

    _stub_llm_complete(monkeypatch, _responder)

    drill = asyncio.run(svc.start_drill(mid, page_from=1, page_to=1, language="en"))
    item0 = drill.items[0]
    r0 = asyncio.run(
        svc.submit_answer(drill.drill_id, item_id=item0.item_id, answer_text="When its trace is zero.")
    )
    assert r0.routed_destination == "fsrs_staged"

    with closing(connect_sqlite(db_path, row_factory=sqlite3.Row)) as conn:
        staged = conn.execute(
            "SELECT status, quality_score, committed_entry_id FROM practice_staged_cards WHERE draft_id = ?",
            (r0.routed_ref_id,),
        ).fetchone()
        assert staged is not None
        assert staged["status"] == "auto_enqueued"
        assert int(staged["quality_score"]) >= 80
        assert staged["committed_entry_id"] is not None
        fsrs_count = conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0]
        assert fsrs_count == 1

        # Fill staged cards up to DAILY_SOFT_CAP (15) for today -> next item stays 'pending' in inbox
        now = time.time()
        for i in range(DAILY_SOFT_CAP):
            conn.execute(
                """INSERT INTO practice_staged_cards(
                    draft_id, session_id, turn_id, material_id, material_title, locator,
                    knowledge_point_id, question, question_type, correct_answer,
                    explanation, source_excerpt, status, committed_entry_id, created_at, decided_at
                ) VALUES (?, '', '', ?, '', 1, '', ?, 'short_answer', 'ans', '', '', 'auto_enqueued', NULL, ?, ?)""",
                (f"cap_{i}", mid, f"Q{i}", now, now),
            )
        conn.commit()

    item1 = r0.session.items[1]
    r1 = asyncio.run(
        svc.submit_answer(drill.drill_id, item_id=item1.item_id, answer_text="Trace equals zero.")
    )
    assert r1.routed_destination == "fsrs_staged"
    with closing(connect_sqlite(db_path, row_factory=sqlite3.Row)) as conn:
        staged1 = conn.execute(
            "SELECT status, committed_entry_id FROM practice_staged_cards WHERE draft_id = ?",
            (r1.routed_ref_id,),
        ).fetchone()
        assert staged1 is not None
        assert staged1["status"] == "pending"
        assert staged1["committed_entry_id"] is None
