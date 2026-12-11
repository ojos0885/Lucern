"""Unit tests for M0 Wave A P0 hotfixes (P0 #2 through P0 #5)."""

from __future__ import annotations

import asyncio
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    TextStringObject,
)
import pytest

from deeptutor.reading.export_audit import audit_cowriter_docx_pre_export
from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard
from deeptutor.reading.store import ReadingStore
from deeptutor.services.pdf_backend import open_pdf
from deeptutor.services.pdf_backend.pypdf_ops import (
    compute_effective_dpi,
    image_effective_dpi,
    scrub_pdf_metadata,
)
from deeptutor.services.pdf_backend.types import ImagePlacement, PdfRect
from deeptutor.services.practice import (
    chapter_checkpoint,
    encoding_ladder,
    question_harvester,
    tutor_guard,
)
from deeptutor.services.practice.modality import classify_assessment_modality
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.settings import starter_settings
from deeptutor.utils.latex.scanner import (
    extract_math_islands,
    plausible_math_body,
    split_display_math_rows,
)
from tests._pdf_fixtures import PdfFixture, solid_png


def _build_ocg_pdf(*, mode: str) -> bytes:
    """Build a 2-page PDF with configurable /OCProperties (/OCGs empty, /OFF empty, or /OFF active)."""
    w = PdfWriter()
    font_ref = w._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    ocg_vis = w._add_object(
        DictionaryObject(
            {NameObject("/Type"): NameObject("/OCG"), NameObject("/Name"): NameObject("/Visible")}
        )
    )
    ocg_hid = w._add_object(
        DictionaryObject(
            {NameObject("/Type"): NameObject("/OCG"), NameObject("/Name"): NameObject("/Hidden")}
        )
    )

    p1 = w.add_blank_page(width=400, height=400)
    p1[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref}),
            NameObject("/Properties"): DictionaryObject(
                {NameObject("/MC0"): ocg_vis, NameObject("/MC1"): ocg_hid}
            ),
        }
    )
    s1 = DecodedStreamObject()
    s1.set_data(
        b"/OC /MC0 BDC\n"
        b"BT /F1 12 Tf 40 320 Td (Visible Theorem 1) Tj ET\n"
        b"EMC\n"
        b"/OC /MC1 BDC\n"
        b"BT /F1 12 Tf 40 220 Td (CANARY_OFF_LAYER_SECRET) Tj ET\n"
        b"EMC\n"
        b"BT /F1 12 Tf 40 120 Td (Normal Page One Body) Tj ET\n"
    )
    p1[NameObject("/Contents")] = w._add_object(s1)

    p2 = w.add_blank_page(width=400, height=400)
    p2[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    s2 = DecodedStreamObject()
    s2.set_data(b"BT /F1 12 Tf 40 300 Td (Normal Page Two Content) Tj ET\n")
    p2[NameObject("/Contents")] = w._add_object(s2)

    if mode == "empty_ocgs":
        w._root_object[NameObject("/OCProperties")] = DictionaryObject(
            {
                NameObject("/OCGs"): ArrayObject([]),
                NameObject("/D"): DictionaryObject({NameObject("/OFF"): ArrayObject([])}),
            }
        )
    elif mode == "empty_off":
        w._root_object[NameObject("/OCProperties")] = DictionaryObject(
            {
                NameObject("/OCGs"): ArrayObject([ocg_vis, ocg_hid]),
                NameObject("/D"): DictionaryObject(
                    {
                        NameObject("/BaseState"): NameObject("/ON"),
                        NameObject("/OFF"): ArrayObject([]),
                    }
                ),
            }
        )
    else:
        w._root_object[NameObject("/OCProperties")] = DictionaryObject(
            {
                NameObject("/OCGs"): ArrayObject([ocg_vis, ocg_hid]),
                NameObject("/D"): DictionaryObject(
                    {
                        NameObject("/BaseState"): NameObject("/ON"),
                        NameObject("/OFF"): ArrayObject([ocg_hid]),
                    }
                ),
            }
        )

    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


# ── P0 #2: /OCProperties pass-through & selective /OFF stripping ─────────────


def test_p0_2_ocproperties_empty_passes_through_and_off_selectively_strips(tmp_path: Path) -> None:
    for mode in ("empty_ocgs", "empty_off"):
        pdf_path = tmp_path / f"{mode}.pdf"
        pdf_path.write_bytes(_build_ocg_pdf(mode=mode))
        with open_pdf(pdf_path) as doc:
            t1 = doc[0].extract_text()
            t2 = doc[1].extract_text()
        assert "Visible Theorem 1" in t1
        assert "Normal Page One Body" in t1
        assert "CANARY_OFF_LAYER_SECRET" in t1  # not in /OFF -> passes through
        assert "Normal Page Two Content" in t2

    off_pdf = tmp_path / "with_off.pdf"
    off_pdf.write_bytes(_build_ocg_pdf(mode="with_off"))
    with open_pdf(off_pdf) as doc:
        t1 = doc[0].extract_text()
        t2 = doc[1].extract_text()
    assert "Visible Theorem 1" in t1
    assert "Normal Page One Body" in t1
    assert "CANARY_OFF_LAYER_SECRET" not in t1
    assert "Normal Page Two Content" in t2


# ── P0 #3: Visual primitives, metadata scrub, DPI, LaTeX scanner & audit ─────


def test_p0_3_pdf_visual_primitives_scrub_metadata_and_effective_dpi(tmp_path: Path) -> None:
    from deeptutor.services.pdf_backend.safe_text import inspect_visual_primitives

    pdf_path = tmp_path / "primitives.pdf"
    with PdfFixture() as doc:
        p = doc.add_page(width=400, height=500)
        p.draw_rect((40, 60, 240, 180), color=(0.1, 0.1, 0.1), fill=(0.9, 0.9, 0.9))
        p.image((50, 220, 194, 364), stream=solid_png((600, 600), 180))
        doc.save(pdf_path)

    with open_pdf(pdf_path) as doc:
        geom = doc.inspect_geometry(0)
        with doc[0]._page() as raw_page:
            prims = inspect_visual_primitives(raw_page, geom)
    assert len(prims["paths"]) >= 1
    assert prims["paths"][0]["bounds"][2] > prims["paths"][0]["bounds"][0]
    assert len(prims["images"]) == 1
    assert prims["images"][0]["width_px"] == 600
    assert prims["images"][0]["height_px"] == 600

    assert compute_effective_dpi(600, 300, 72.0, 72.0) == 300.0
    assert image_effective_dpi(ImagePlacement(PdfRect(0, 0, 144.0, 144.0), 600, 600)) == 300.0

    # Metadata scrub
    w = PdfWriter()
    pg = w.add_blank_page(300, 300)
    pg[NameObject("/PieceInfo")] = DictionaryObject({NameObject("/Tool"): TextStringObject("LaTeX")})
    annot = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Text"),
            NameObject("/Rect"): ArrayObject([]),
            NameObject("/T"): TextStringObject("Dr. Author Name"),
            NameObject("/Contents"): TextStringObject("Review note"),
        }
    )
    pg[NameObject("/Annots")] = ArrayObject([w._add_object(annot)])
    w._root_object[NameObject("/PieceInfo")] = DictionaryObject(
        {NameObject("/App"): TextStringObject("InDesign")}
    )
    xmp = DecodedStreamObject()
    xmp.set_data(b"<x:xmpmeta>Author Leak</x:xmpmeta>")
    w._root_object[NameObject("/Metadata")] = w._add_object(xmp)
    w.add_metadata({"/Author": "Jane Doe", "/Title": "Anonymous Submission", "/Creator": "Word"})
    dirty = io.BytesIO()
    w.write(dirty)

    cleaned_bytes = scrub_pdf_metadata(dirty.getvalue())
    reader = PdfReader(io.BytesIO(cleaned_bytes))
    assert reader.metadata is None
    root = reader.trailer["/Root"].get_object()
    assert "/Metadata" not in root
    assert "/PieceInfo" not in root
    clean_pg = reader.pages[0]
    assert "/PieceInfo" not in clean_pg
    clean_annots = clean_pg["/Annots"].get_object()
    assert "/T" not in clean_annots[0].get_object()


def test_p0_3_latex_scanner_8_envs_rows_currency_and_export_audit() -> None:
    envs = [
        "align",
        "alignedat",
        "alignat",
        "equation",
        "gather",
        "multline",
        "flalign",
        "eqnarray",
    ]
    for env in envs:
        extra = "{2}" if env in {"alignat", "alignedat"} else ""
        src = f"Before\n\\begin{{{env}}}{extra}\nx &= 1 \\label{{eq:{env}}}\\\\\ny &= 2 \\nonumber\n\\end{{{env}}}\nAfter"
        islands = extract_math_islands(src)
        assert len(islands) == 1, env
        assert islands[0].display is True

        rows = split_display_math_rows(islands[0].body)
        assert len(rows) == 2
        assert rows[0]["labels"] == [f"eq:{env}"]
        assert rows[0]["nonumber"] is False
        assert rows[1]["nonumber"] is True

    # Nested matrix \\ must NOT split outer align row
    nested = r"\begin{align} A &= \begin{pmatrix}1 & 2\\ 3 & 4\end{pmatrix} \tag{1a} \\ B &= 5 \label{eq:b} \end{align}"
    nested_rows = split_display_math_rows(nested)
    assert len(nested_rows) == 2
    assert nested_rows[0]["tags"] == ["1a"]
    assert nested_rows[1]["labels"] == ["eq:b"]

    # Currency & Windows path guards
    assert plausible_math_body("5 to 10", tight=True) is False
    assert plausible_math_body(r"C:\Users\alice\notes.txt", tight=True) is False
    assert plausible_math_body(r"\frac{1}{2}", tight=True) is True
    assert extract_math_islands("Items cost $5 to $10 or $C:\\Users\\alice\\x$.") == []

    # export_audit uses extract_math_islands -> $5 to $10 does NOT trigger false OMML fallback!
    audit = audit_cowriter_docx_pre_export("The widget costs $5 to $10 today. Formula: $x^2 + 1$.")
    assert audit["formula_check"]["total_formulas"] == 1
    assert audit["formula_check"]["fallback_count"] == 0
    assert audit["export_ready"] is True


# ── P0 #5: enforce_paper_fsrs_guard + study_retests + modality ───────────────


def test_p0_5_enforce_paper_fsrs_guard_and_all_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ReadingStore(root=tmp_path / "reading")
    p_paper = tmp_path / "paper.pdf"
    p_book = tmp_path / "book.pdf"
    with PdfFixture() as doc:
        doc.add_page().textbox((50, 70, 500, 700), "arXiv:2401.00001\nAbstract\nPaper body", fontsize=10)
        doc.save(p_paper)
    with PdfFixture() as doc:
        doc.add_page().textbox((50, 70, 500, 700), "Chapter 1\nTextbook body", fontsize=10)
        doc.save(p_book)

    mf_paper = store.ingest(p_paper, filename="paper.pdf", material_kind="paper", classification_source="user")
    mf_book = store.ingest(p_book, filename="book.pdf", material_kind="general", classification_source="user")
    monkeypatch.setattr("deeptutor.reading.store.ReadingStore", lambda *a, **k: store)

    # 1. Core guard behavior
    assert enforce_paper_fsrs_guard(mf_paper.material_id, source="unit").allowed is False
    assert enforce_paper_fsrs_guard(mf_paper.material_id, explicit_opt_in=True, source="unit").allowed is True
    assert enforce_paper_fsrs_guard(mf_book.material_id, source="unit").allowed is True

    # 2. chapter_checkpoint suppresses FSRS & sets fsrs_suppressed_reason
    sess_store = SQLiteSessionStore(tmp_path / "sess.db")
    with closing(sqlite3.connect(sess_store.db_path)) as conn, conn:
        initialize_practice(conn)
        chapter_checkpoint.ensure_chapter_checkpoint_tables(conn)
        conn.execute(
            """INSERT INTO practice_chapter_checkpoints(
                checkpoint_id, path_id, module_id, module_name, questions_json, started_at
            ) VALUES ('cp1', 'path1', 'mod1', 'Mod 1', '[]', 1.0)"""
        )
    monkeypatch.setattr(chapter_checkpoint, "_assert_checkpoint_path_access", lambda *_a, **_k: None)
    receipt = chapter_checkpoint._save_checkpoint_result(
        sess_store,
        "cp1",
        [{"item_id": "i1", "correct": False}],
        [
            {
                "question_id": "boss_miss_cp1_i1",
                "question": "Q",
                "question_type": "short_answer",
                "correct_answer": "A",
                "material_id": mf_paper.material_id,
            }
        ],
        10.0,
        5,
        0,
        False,
        True,
        True,
    )
    assert receipt["queued_phase1_count"] == 0
    assert "paper_track_fsrs_suppressed" in receipt["fsrs_suppressed_reason"]
    with closing(sqlite3.connect(sess_store.db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] == 0

    # 3. encoding_ladder suppresses FSRS
    with closing(sqlite3.connect(sess_store.db_path)) as conn:
        assert (
            encoding_ladder._record_ladder_evidence(
                sess_store,
                conn,
                {
                    "ladder_id": "lad1",
                    "kc_id": "kc1",
                    "kc_label": "KC",
                    "independent_prompt": "Q",
                    "independent_expected": "A",
                    "independent_hint": "H",
                    "material_id": mf_paper.material_id,
                },
                "A",
                True,
                "exact",
                10.0,
            )
            == 0
        )

    # 4. tutor_guard followup suppresses auto_enqueue for paper
    async def _run_followup_and_harvester() -> None:
        monkeypatch.setattr(starter_settings, "_settings_file", lambda: tmp_path / "starters.json")
        starter_settings.save_starter_settings({"chat_followup_auto_enqueue_fsrs": True})
        await sess_store.create_session(session_id="s_paper")
        u1 = await sess_store.add_message("s_paper", "user", "1+1=?")
        a1 = await sess_store.add_message("s_paper", "assistant", "Try it.", parent_message_id=u1)
        await tutor_guard.finalize_turn_tutor_guard(
            sess_store.db_path,
            turn_id="t_paper",
            session_id="s_paper",
            assistant_message_id=a1,
            user_prompt="1+1=?",
            assistant_answer="Try it.",
            pedagogy_mode="coach",
            is_first_turn=True,
            ref_sol={"canonical_question": "1+1=?", "final_answer": "2"},
            allow_llm_judge=False,
            material_id=mf_paper.material_id,
        )
        u2 = await sess_store.add_message("s_paper", "user", "2", parent_message_id=a1)
        res_f = await tutor_guard.evaluate_student_followup_attempt(
            sess_store,
            session_id="s_paper",
            user_message_id=u2,
            student_text="2",
            turn_id="t_paper_f",
        )
        assert res_f is not None and res_f["entry_id"] == 0

        # 5. question_harvester suppresses implicit commit for paper
        with closing(sqlite3.connect(sess_store.db_path)) as conn, conn:
            question_harvester.ensure_harvester_tables(conn)
            conn.execute(
                """INSERT INTO practice_smart_import_batches(token, target, source_label, items_json, created_at)
                   VALUES ('tok_paper', 'mistakes', 'paper-src', ?, ?)""",
                (
                    json.dumps(
                        [
                            {
                                "item_id": "it1",
                                "question": "What is X?",
                                "correct_answer": "Y",
                                "material_id": mf_paper.material_id,
                            }
                        ]
                    ),
                    time.time(),
                ),
            )
        harv = await question_harvester.commit_harvested_questions(sess_store, token="tok_paper")
        assert harv["imported_count"] == 0
        assert harv["suppressed_paper_count"] == 1

    asyncio.run(_run_followup_and_harvester())

    # 6. reading_outcomes._sync_outcome_to_fsrs suppresses implicit sync for paper
    from deeptutor.api.routers.reading_outcomes import _sync_outcome_to_fsrs

    outcome_payload = {
        "id": "out_1",
        "kind": "card",
        "prompt": "Paper Q",
        "body": "Paper A",
        "sources": [{"material_id": mf_paper.material_id}],
    }
    assert asyncio.run(_sync_outcome_to_fsrs(outcome_payload)) is False

    # 7. study_retests rejects non-L0 targets on paper with 422
    from deeptutor.api.routers import study_retests

    monkeypatch.setattr(study_retests, "_assert_material_access", lambda *_a, **_k: None)
    monkeypatch.setattr(
        study_retests,
        "save_study_target",
        lambda **kw: {"active_goal_tier": kw["active_goal_tier"], "exam_date": kw["exam_date"]},
    )
    app = FastAPI()
    app.include_router(study_retests.router)
    client = TestClient(app)
    assert (
        client.put(
            f"/materials/{mf_paper.material_id}/study-target",
            json={"tier": "L2_solid80"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/materials/{mf_paper.material_id}/study-target",
            json={"tier": "L0_overview"},
        ).status_code
        == 200
    )


def test_p0_5_modality_and_paper_ingest_edge_hardening() -> None:
    # Programming questions must NOT route to stem_symbolic (allow_sympy=True)
    code_q = classify_assessment_modality(
        question="What does this Python snippet print?\n```python\nfor i in range(n):\n    x = 5\n    print(log(n))\n```",
        question_type="short_answer",
    )
    assert code_q.allow_sympy is False
    assert code_q.modality != "stem_symbolic"

    bigo_q = classify_assessment_modality(
        question="Explain why merge sort runs in O(n log n) time complexity in Python.",
        question_type="short_answer",
    )
    assert bigo_q.allow_sympy is False
    assert bigo_q.modality != "stem_symbolic"

    # Non-choice English cloze / reading questions containing STEM homographs must NOT fire SymPy
    for prose in (
        "Fill in the blank: The city lowered the speed ____ (limit) near schools.",
        "Evaluate the author's main argument in paragraph 3.",
        "Explain why community trust is an integral part of governance.",
        "Describe how a decision matrix helps simplify and expand team workflows.",
        "Contrast a derivative work with an original creative manuscript.",
    ):
        prof = classify_assessment_modality(question=prose, question_type="short_answer")
        assert prof.allow_sympy is False, prose
        assert prof.modality == "concept_written", prose

    # Real symbolic math still gets stem_symbolic + allow_sympy=True
    real_math = classify_assessment_modality(
        question=r"Evaluate $\int_0^1 x^2\,dx$.",
        correct_answer="1/3",
        question_type="short_answer",
    )
    assert real_math.modality == "stem_symbolic"
    assert real_math.allow_sympy is True


def test_p0_5_quiz_results_and_notebook_source_suppress_paper_fsrs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import sessions as sessions_router
    from deeptutor.services.practice.storage import PracticeStore
    from deeptutor.services.session.notebook_source import bind_notebook_source

    rstore = ReadingStore(root=tmp_path / "reading")
    p_paper = tmp_path / "paper.pdf"
    p_book = tmp_path / "book.pdf"
    with PdfFixture() as doc:
        doc.add_page().textbox((50, 70, 500, 700), "arXiv:2401.00001\nAbstract\nPaper body", fontsize=10)
        doc.save(p_paper)
    with PdfFixture() as doc:
        doc.add_page().textbox((50, 70, 500, 700), "Chapter 1\nTextbook body", fontsize=10)
        doc.save(p_book)

    mf_paper = rstore.ingest(p_paper, filename="paper.pdf", material_kind="paper", classification_source="user")
    mf_book = rstore.ingest(p_book, filename="book.pdf", material_kind="general", classification_source="user")
    monkeypatch.setattr("deeptutor.reading.store.ReadingStore", lambda *a, **k: rstore)

    sess_store = SQLiteSessionStore(tmp_path / "sess.db")
    PracticeStore(sess_store.db_path)
    monkeypatch.setattr(sessions_router, "get_sqlite_session_store", lambda: sess_store)

    async def _seed_session_turns() -> tuple[str, str, str]:
        s = await sess_store.create_session(title="Quiz FSRS Guard")
        sid = s["id"]
        t_paper = await sess_store.begin_turn(sid, "deep_question", turn_id="t_paper")
        await sess_store.add_message(
            sid,
            "user",
            "Quiz me on this paper",
            metadata={
                "turn_id": t_paper["id"],
                "request_snapshot": {
                    "readingMaterialId": mf_paper.material_id,
                    "readingMaterialRevision": 1,
                    "readingViewport": {"locator": 1},
                },
            },
        )
        await sess_store.update_turn_status(t_paper["id"], "completed")

        t_book = await sess_store.begin_turn(sid, "deep_question", turn_id="t_book")
        await sess_store.add_message(
            sid,
            "user",
            "Quiz me on this textbook",
            metadata={
                "turn_id": t_book["id"],
                "request_snapshot": {
                    "readingMaterialId": mf_book.material_id,
                    "readingMaterialRevision": 1,
                    "readingViewport": {"locator": 1},
                },
            },
        )
        await sess_store.update_turn_status(t_book["id"], "completed")
        return sid, t_paper["id"], t_book["id"]

    sid, tid_paper, tid_book = asyncio.run(_seed_session_turns())

    # Direct bind_notebook_source behavior: skip_paper_fsrs=True drops paper items; default flags them
    paper_answer = {
        "question_id": "pq1",
        "question": "What is the main claim?",
        "correct_answer": "A",
        "user_answer": "B",
        "is_correct": False,
        "source": "deep_question",
        "turn_id": tid_paper,
    }
    flagged = asyncio.run(bind_notebook_source(sess_store, sid, tid_paper, [paper_answer]))
    assert len(flagged) == 1
    assert flagged[0]["_paper_fsrs_suppressed"] is True
    skipped = asyncio.run(
        bind_notebook_source(sess_store, sid, tid_paper, [paper_answer], skip_paper_fsrs=True)
    )
    assert skipped == []

    # HTTP /api/sessions/{sid}/quiz-results skips FSRS writes for paper while recording chat message
    app = FastAPI()
    app.include_router(sessions_router.router, prefix="/api/sessions")
    client = TestClient(app)

    resp_paper = client.post(
        f"/api/sessions/{sid}/quiz-results",
        json={"turn_id": tid_paper, "answers": [paper_answer]},
    )
    assert resp_paper.status_code == 200
    body_paper = resp_paper.json()
    assert body_paper["recorded"] is True
    assert body_paper["notebook_count"] == 0
    assert body_paper["fsrs_suppressed"] is True
    with closing(sqlite3.connect(sess_store.db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] == 0

    # Textbook quiz results still record normally into notebook_entries and practice_review_state
    book_answer = {
        "question_id": "bq1",
        "question": "What is the derivative of x^2?",
        "correct_answer": "2x",
        "user_answer": "x",
        "is_correct": False,
        "source": "deep_question",
        "turn_id": tid_book,
    }
    resp_book = client.post(
        f"/api/sessions/{sid}/quiz-results",
        json={"turn_id": tid_book, "answers": [book_answer]},
    )
    assert resp_book.status_code == 200
    body_book = resp_book.json()
    assert body_book["recorded"] is True
    assert body_book["notebook_count"] == 1
    assert "fsrs_suppressed" not in body_book
    with closing(sqlite3.connect(sess_store.db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] == 1


@pytest.mark.asyncio
async def test_p0_5_course_bootstrap_suppresses_paper_fsrs_seeding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64

    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.practice.closed_loop_engine import course_bootstrap

    rstore = ReadingStore(root=tmp_path / "reading")
    lstore_paper = LearningStore(root=tmp_path / "learning_paper")
    monkeypatch.setattr("deeptutor.reading.store.ReadingStore", lambda *a, **k: rstore)
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda *a, **k: lstore_paper)

    async def _no_llm(*_a, **_k):
        return None

    monkeypatch.setattr(course_bootstrap, "_call_llm_json", _no_llm)

    p_paper = tmp_path / "paper_boot.pdf"
    with PdfFixture() as doc:
        doc.add_page().textbox(
            (50, 70, 500, 700),
            "arXiv:2402.12345\nFlashAttention Study\nAbstract\nWe propose a fast kernel.\n1. Introduction",
            fontsize=10,
        )
        doc.save(p_paper)
    paper_b64 = base64.b64encode(p_paper.read_bytes()).decode("ascii")

    sess_store = SQLiteSessionStore(tmp_path / "sess_boot.db")
    res_paper = await course_bootstrap.bootstrap_course_closed_loop(
        sess_store,
        course_title="FlashAttention Study",
        file_base64=paper_b64,
        filename="paper_boot.pdf",
        mime_type="application/pdf",
        language="en",
    )
    assert res_paper["path_id"].startswith("course_")
    assert res_paper["seeded_questions_count"] == 0
    assert res_paper["fsrs_suppressed"] is True
    with closing(sqlite3.connect(sess_store.db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] == 0
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='practice_review_state'").fetchone():
            assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] == 0

    # Textbook / general PDF still seeds FSRS diagnostic questions normally
    lstore_book = LearningStore(root=tmp_path / "learning_book")
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda *a, **k: lstore_book)
    p_book = tmp_path / "book_boot.pdf"
    with PdfFixture() as doc:
        doc.add_page().textbox(
            (50, 70, 500, 700),
            "Linear Algebra Textbook\nISBN 978-0-123456-78-9\nChapter 1 Vector Spaces\n1.1 Definitions",
            fontsize=10,
        )
        doc.save(p_book)
    book_b64 = base64.b64encode(p_book.read_bytes()).decode("ascii")

    res_book = await course_bootstrap.bootstrap_course_closed_loop(
        sess_store,
        course_title="Linear Algebra Textbook",
        file_base64=book_b64,
        filename="book_boot.pdf",
        mime_type="application/pdf",
        language="en",
    )
    assert res_book["path_id"].startswith("course_")
    assert res_book["seeded_questions_count"] > 0
    assert "fsrs_suppressed" not in res_book
    with closing(sqlite3.connect(sess_store.db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] > 0
        assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] > 0
