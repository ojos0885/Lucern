from __future__ import annotations

import asyncio
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import time

from deeptutor.api.routers.practice.closed_loop_routes import _grade_and_commit_worksheet_return
from deeptutor.reading.concept_map import build_material_concept_map
from deeptutor.reading.store import ReadingStore
from deeptutor.services.practice.audio_overview import build_daily_mistakes_pimsleur_script
from deeptutor.services.practice.exporter import build_blank_self_test_html
from deeptutor.services.practice.misconceptions import (
    clear_entry_misconception,
    record_step_k_misconception,
)
from deeptutor.services.practice.step_verifier import verify_derivation_steps
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from tests._pdf_fixtures import PdfFixture


def _seed_practice_db(db_path: Path, material_id: str) -> tuple[int, int]:
    """Create a real SQLite DB using SQLiteSessionStore + PracticeStore schema."""
    SQLiteSessionStore(db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        now = time.time()
        cur = conn.execute(
            """INSERT INTO notebook_entries (
                origin_ref, question_id, question, correct_answer, explanation, question_type,
                material_id, material_title, section_title, knowledge_point_id, created_at, updated_at
            ) VALUES ('test:e1', 'q_e1', ?, ?, ?, 'fill_in_blank', ?, 'Calculus Notes', 'p.1 Chain Rule', 'Chain Rule', ?, ?)""",
            (
                "Compute the derivative d/dx of sin(3x).",
                "3*cos(3*x)",
                "Apply chain rule: outer cos(3x) times inner derivative 3.",
                material_id,
                now - 86400 * 3,
                now - 86400 * 3,
            ),
        )
        e1 = int(cur.lastrowid)
        cur2 = conn.execute(
            """INSERT INTO notebook_entries (
                origin_ref, question_id, question, correct_answer, explanation, question_type,
                material_id, material_title, section_title, knowledge_point_id, created_at, updated_at
            ) VALUES ('test:e2', 'q_e2', ?, ?, ?, 'fill_in_blank', ?, 'Calculus Notes', 'p.2 Power Rule', 'Power Rule', ?, ?)""",
            (
                "Compute the derivative d/dx of x^2.",
                "2*x",
                "Bring down exponent 2.",
                material_id,
                now - 86400 * 3,
                now - 86400 * 3,
            ),
        )
        e2 = int(cur2.lastrowid)
        # e1 has short stability (4 days, reviewed 1 day ago): today R ~ 0.94 (mastered!),
        # but 21 days from now R(t_exam) << 0.78 (critical!).
        # e2 has strong stability (90 days, reviewed 1 day ago): safe both today and on exam day!
        conn.execute(
            """INSERT OR REPLACE INTO practice_review_state (
                entry_id, first_wrong_at, due_at, interval_days, ease, review_count, streak,
                lapses, is_mistake, version, stability, difficulty, last_review_at, suspended
            ) VALUES (?, ?, ?, 4.0, 2.5, 2, 2, 1, 1, 0, 4.0, 5.0, ?, 0)""",
            (e1, now - 86400 * 3, now + 86400 * 3, now - 86400 * 1),
        )
        conn.execute(
            """INSERT OR REPLACE INTO practice_review_state (
                entry_id, first_wrong_at, due_at, interval_days, ease, review_count, streak,
                lapses, is_mistake, version, stability, difficulty, last_review_at, suspended
            ) VALUES (?, ?, ?, 90.0, 2.6, 5, 5, 0, 0, 0, 90.0, 3.5, ?, 0)""",
            (e2, now - 86400 * 3, now + 86400 * 89, now - 86400 * 1),
        )
        conn.commit()
    return e1, e2


def _create_sample_pdf_material(store: ReadingStore, tmp_path: Path, page_texts: list[str]) -> str:
    pdf_path = tmp_path / "calculus_sample.pdf"
    doc = PdfFixture()
    for text in page_texts:
        page = doc.add_page()
        page.text((72, 72), text, fontsize=12)
    doc.save(str(pdf_path))
    doc.close()
    manifest = store.ingest(pdf_path, filename="calculus_sample.pdf")
    return manifest.material_id


def test_syn01_exam_day_risk_lens_and_cram_audio_zero_fsrs_mutation(tmp_path: Path) -> None:
    """SYN-01: Exam-Day Risk Lens projects R(t_exam) on Concept Map & builds Cram Audio with 0 FSRS mutation."""
    store = ReadingStore(tmp_path / "reading")
    mid = _create_sample_pdf_material(
        store,
        tmp_path,
        [
            "Chapter 1: Chain Rule and composite derivatives.",
            "Chapter 2: Power Rule and polynomial derivatives.",
        ],
    )
    db_path = tmp_path / "practice.sqlite3"
    e1, e2 = _seed_practice_db(db_path, mid)

    # Without exam_date: e1 (S=4d, 1d elapsed) has today R > 0.85 -> mastered!
    today_map = build_material_concept_map(store, mid, db_path=db_path, language="zh")
    assert today_map["exam_date"] is None
    assert today_map["exam_risk_summary"] is None
    n1_today = next(n for n in today_map["nodes"] if n["locator"] == 1)
    assert n1_today["avg_retrievability"] is not None and n1_today["avg_retrievability"] >= 0.85
    assert n1_today["heat_tier"] == "mastered"

    # With exam_date 21 days out: e1 decays far below 0.78 -> flips to critical! e2 stays safe!
    future_exam = (date.today() + timedelta(days=21)).isoformat()
    exam_map = build_material_concept_map(
        store, mid, db_path=db_path, language="zh", exam_date=future_exam
    )
    assert exam_map["exam_date"] == future_exam
    assert exam_map["exam_days_left"] >= 20
    summary = exam_map["exam_risk_summary"]
    assert summary is not None
    assert summary["high_risk_nodes"] >= 1
    assert e1 in summary["at_risk_entry_ids"]
    assert e2 not in summary["at_risk_entry_ids"]

    n1_exam = next(n for n in exam_map["nodes"] if n["locator"] == 1)
    assert n1_exam["exam_retrievability"] is not None
    assert n1_exam["exam_retrievability"] < 0.78
    assert n1_exam["heat_tier"] == "critical"

    # Snapshot FSRS state before Cram Audio
    with sqlite3.connect(db_path) as conn:
        before_rows = conn.execute(
            "SELECT entry_id, stability, due_at, review_count FROM practice_review_state ORDER BY entry_id"
        ).fetchall()

    script = build_daily_mistakes_pimsleur_script(
        db_path,
        language="zh",
        material_id=mid,
        entry_ids=summary["at_risk_entry_ids"],
        exam_date=future_exam,
        cram_only=True,
    )
    assert script["cram_only"] is True
    assert script["exam_date"] == future_exam
    assert script["item_count"] == 1
    assert script["targeted_entry_ids"] == [e1]

    # Verify ZERO FSRS-6 stability mutation!
    with sqlite3.connect(db_path) as conn:
        after_rows = conn.execute(
            "SELECT entry_id, stability, due_at, review_count FROM practice_review_state ORDER BY entry_id"
        ).fetchall()
    assert before_rows == after_rows


def test_syn02_step_k_misconception_to_concept_map_to_sympy_clearance(tmp_path: Path) -> None:
    """SYN-02: Step-k error persists misconception -> turns Concept Map red -> SymPy pass clears -> turns green."""
    store = ReadingStore(tmp_path / "reading")
    mid = _create_sample_pdf_material(
        store, tmp_path, ["Page 1: Solving linear equations & chain rule."]
    )
    db_path = tmp_path / "practice.sqlite3"
    e1, _ = _seed_practice_db(db_path, mid)

    # 1. Run Step-k verifier on a broken algebraic derivation
    res = asyncio.run(
        verify_derivation_steps(
            "2x + 5 = 17\n2x = 22\nx = 11",
            expected_answer="6",
            question="Solve 2x + 5 = 17",
            language="zh",
            allow_llm=False,
        )
    )
    assert res["earliest_error_step"] == 2
    assert res["all_valid"] is False
    misc = res["detected_misconception"]
    assert isinstance(misc, dict) and misc["code"]
    # Checking a step must not start a paid generation job or reveal a variant answer.
    assert res["recommended_isomorphic_variant"] is None

    # 2. Persist Step-k misconception onto e1 -> Concept Map p.1 must turn CRITICAL!
    assert record_step_k_misconception(db_path, e1, misc) is True
    cmap_red = build_material_concept_map(store, mid, db_path=db_path, language="zh")
    n1_red = next(n for n in cmap_red["nodes"] if n["locator"] == 1)
    assert n1_red["heat_tier"] == "critical"
    assert misc["tag"] in n1_red["misconception_tags"]

    # Independent grading clears the record; the map must immediately reflect the persisted change.
    cleared = clear_entry_misconception(db_path, e1, misc["code"])
    assert cleared >= 1

    cmap_green = build_material_concept_map(store, mid, db_path=db_path, language="zh")
    n1_green = next(n for n in cmap_green["nodes"] if n["locator"] == 1)
    assert n1_green["misconception_tags"] == []
    assert n1_green["heat_tier"] == "mastered"


def test_syn09_a4_worksheet_qr_anchors_and_idempotent_sympy_return_grading(tmp_path: Path) -> None:
    """SYN-09: A4 blank sheet embeds QR + [#Q1] anchors; return-grading grades via SymPy & writes FSRS idempotently."""
    db_path = tmp_path / "practice.sqlite3"
    e1, e2 = _seed_practice_db(db_path, "mat_ws")

    rows = [
        {
            "id": e1,
            "question": "d/dx sin(3x)",
            "correct_answer": "3*cos(3*x)",
            "explanation": "chain rule",
            "citation": "p.1",
        },
        {
            "id": e2,
            "question": "d/dx x^2",
            "correct_answer": "2*x",
            "explanation": "power rule",
            "citation": "p.2",
        },
    ]
    sheet_html = build_blank_self_test_html(rows, language="zh", worksheet_id="lws_demo01")
    assert "TARN" not in sheet_html
    assert "Lucern A4 空白自测卷" in sheet_html
    assert "<svg" in sheet_html
    assert 'data-worksheet-id="lws_demo01"' in sheet_html
    assert "[#Q1]" in sheet_html and f"data-entry-id='{e1}'" in sheet_html
    assert "[#Q2]" in sheet_html and f"data-entry-id='{e2}'" in sheet_html

    # First return submission: e2 answered in algebraically equivalent form `x + x` (SymPy=True),
    # e1 answered wrong `cos(3*x)` (SymPy=False)
    first = _grade_and_commit_worksheet_return(
        db_path,
        worksheet_id="lws_demo01",
        items=[
            {"entry_id": e1, "transcribed_answer": "cos(3*x)"},
            {"entry_id": e2, "transcribed_answer": "x + x"},
        ],
        timezone="UTC",
        language="zh",
        owner_id="local",
        workspace_id="ws_default",
    )
    assert first["graded_count"] == 2
    assert first["replayed_count"] == 0
    assert first["correct_count"] == 1
    by_id = {it["entry_id"]: it for it in first["items"]}
    assert (
        by_id[e1]["correct"] is False
        and by_id[e1]["rating"] == "again"
        and by_id[e1]["grading_tier"] == "sympy"
    )
    assert (
        by_id[e2]["correct"] is True
        and by_id[e2]["rating"] == "good"
        and by_id[e2]["grading_tier"] == "sympy"
    )

    with sqlite3.connect(db_path) as conn:
        snap_after_first = conn.execute(
            "SELECT entry_id, review_count, stability, version FROM practice_review_state ORDER BY entry_id"
        ).fetchall()

    # Duplicate scan/submission of the SAME worksheet MUST be idempotent (0 double-mutation!)
    replay = _grade_and_commit_worksheet_return(
        db_path,
        worksheet_id="lws_demo01",
        items=[
            {"entry_id": e1, "transcribed_answer": "cos(3*x)"},
            {"entry_id": e2, "transcribed_answer": "x + x"},
        ],
        timezone="UTC",
        language="zh",
        owner_id="local",
        workspace_id="ws_default",
    )
    assert replay["graded_count"] == 0
    assert replay["replayed_count"] == 2
    assert all(it["idempotent_replay"] is True for it in replay["items"])

    with sqlite3.connect(db_path) as conn:
        snap_after_replay = conn.execute(
            "SELECT entry_id, review_count, stability, version FROM practice_review_state ORDER BY entry_id"
        ).fetchall()
    assert snap_after_first == snap_after_replay
