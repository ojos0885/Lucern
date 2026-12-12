from __future__ import annotations

import asyncio
import base64
from contextlib import closing
from dataclasses import replace
import sqlite3

import pytest

from deeptutor.reading.extract import Extraction
from deeptutor.reading.formula_repair import classify_page_visual_need
from deeptutor.reading.headings import extract_textbook_chapters
from deeptutor.reading.models import MaterialManifest
from deeptutor.reading.vision_ocr import get_vlm_page_semaphore
from deeptutor.services.llm import vision_bridge
from deeptutor.services.practice import math_verifier
from deeptutor.services.practice import question_harvester as harvest
from deeptutor.services.practice.closed_loop_engine import llm_helpers


@pytest.mark.asyncio
@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("caption", ["", "Check problem 2"])
async def test_unreadable_image_never_creates_a_card_or_token(
    tmp_path, monkeypatch, strict, caption
):
    monkeypatch.setattr(vision_bridge, "primary_llm_supports_vision", lambda: False)
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (None, "none"))
    db = tmp_path / "import.sqlite"
    result = await harvest.harvest_questions_preview(
        db,
        file_base64="data:image/png;base64," + base64.b64encode(b"PNG").decode(),
        strict_vision=strict,
        raw_text=caption,
    )
    assert result["vision_required"] and result["vision_message"]
    assert result["items"] == [] and result["total"] == 0 and not result["token"]
    assert not db.exists()


def test_printed_keys_only_come_from_answer_lines():
    questions = harvest._parse_deterministic_questions_from_text(
        "1. A student reads which book?\nA. Analects\nB. Hamlet\n"
        "2. A reader chooses a different book.\nA. Analects\nB. Hamlet\n"
        "Answer key:\n2. B"
    )
    assert len(questions) == 2
    assert not questions[0]["correct_answer"] and not questions[0]["has_printed_answer"]
    assert questions[1]["correct_answer"] == "B" and questions[1]["has_printed_answer"]
    assert not any(q["explanation"] for q in questions)


@pytest.mark.asyncio
async def test_verification_budget_printed_and_unkeyed(monkeypatch):
    pending = peak = calls = deterministic = 0

    def local_check(*_args, **_kwargs):
        nonlocal deterministic
        deterministic += 1
        return "", False, ""

    async def blind_call(*_args, **_kwargs):
        nonlocal pending, peak, calls
        calls += 1
        pending += 1
        peak = max(peak, pending)
        await asyncio.sleep(0)
        pending -= 1
        return {"confident": True, "solved_index": 2}

    monkeypatch.setattr(math_verifier, "verify_question_answer_deterministically", local_check)
    monkeypatch.setattr(llm_helpers, "_call_blind_solver_json", blind_call)
    q = {"question": "Find $x$.", "options": dict(zip("ABCD", "1234")), "correct_answer": "B"}
    items = [dict(q, has_printed_answer=True)] + [dict(q) for _ in range(11)]
    checked = await harvest._verify_harvested_items(items, language="en")
    assert checked[0]["correct_answer"] == "B"
    assert checked[0]["verification_note"] == "Answer printed in the source"
    assert not checked[0].get("verified_by_solver")
    assert all(it["verified_by_solver"] and it["correct_answer"] == "C" for it in checked[1:])
    assert calls == deterministic == 11 and peak == 4


@pytest.mark.asyncio
async def test_expired_question_and_annotation_tokens_cannot_commit(tmp_path, monkeypatch):
    db = tmp_path / "preview.sqlite"
    store = type("Store", (), {"db_path": db})()
    monkeypatch.setattr(harvest.time, "time", lambda: 1_000_000)
    with closing(sqlite3.connect(db)) as conn:
        harvest.ensure_harvester_tables(conn)
        for token, age in (("new", 5), ("at_expiry", 86400), ("older", 86401)):
            conn.execute(
                "INSERT INTO practice_smart_import_batches(token, items_json, created_at) VALUES (?, '[]', ?)",
                (token, 1_000_000 - age),
            )
        conn.commit()
    with pytest.raises(LookupError):
        await harvest.commit_harvested_questions(store, token="at_expiry")
    with pytest.raises(ValueError, match="expired"):
        await harvest.commit_annotations_batch_cards(store, db, token="older")
    with closing(sqlite3.connect(db)) as conn:
        assert [
            row[0] for row in conn.execute("SELECT token FROM practice_smart_import_batches")
        ] == ["new"]


@pytest.mark.parametrize("calibrated", [False, True], ids=["heuristic", "calibrated"])
@pytest.mark.parametrize(
    ("text", "has_images", "heuristic_bucket", "calibrated_bucket"),
    [
        ("[图片 1]", True, "scan_empty", "scan_empty"),
        ("f .t/ D 3 - 2t for t ¤ 2 and f .t/ D 1 for t ¥ 2", False, "clean", "formula_review"),
        (
            "Readable textbook prose about eigenvalues and the dimensions of a matrix. " * 3
            + "\x03\x03"
            + "\nx\n2\n+\ny\n2\n=\n1",
            False,
            "clean",
            "garbled_text",
        ),
        ("\x04\x05\x06 x = \x02\x01", False, "garbled_text", "garbled_text"),
        ("Text " + "\ufffd" * 15, False, "garbled_text", "garbled_text"),
        ("x\ny\nz\n+\n1", False, "clean", "formula_review"),
        ("x\ny\nz\n+\n1\n2", False, "formula_review", "formula_review"),
        ("Given $x + y = 12", False, "formula_review", "formula_review"),  # OCR v7: unclosed math
    ],
)
def test_pdf_classification_is_shared(
    text, has_images, heuristic_bucket, calibrated_bucket, calibrated, monkeypatch
):
    from deeptutor.reading.vision_ocr import page_needs_vision_ocr

    monkeypatch.setenv("DEEPTUTOR_OCR_BUCKET_CALIBRATOR", "1" if calibrated else "0")
    bucket = calibrated_bucket if calibrated else heuristic_bucket
    assert classify_page_visual_need(text, has_images=has_images) == bucket
    assert page_needs_vision_ocr(text, has_images=has_images) == (bucket != "clean")
    if not has_images:
        assert math_verifier.detect_pdf_formula_corruption(text) == (bucket != "clean")
        if len(text.strip()) >= 8:
            assert vision_bridge._is_garbled_formula_text(text) == (bucket != "clean")


@pytest.mark.parametrize("extractor", ["pymupdf", "pdfbackend"])
def test_page_bucket_union_roundtrip_and_exact_planner_threshold(extractor):
    class Store:
        def manifest(self, _material_id):
            return manifest

        def unit_text(self, _material_id, page):
            return f"Page {page} discusses this entire chapter's learning material."

        def outline(self, _material_id):
            return ()

    manifest = MaterialManifest.from_dict(
        {"unit_count": 20, "material_id": "test", "render_mode": "pdf"}
    )
    for unreadable, expected in [(10, False), (11, True)]:
        buckets = {
            "scan_empty_pages": tuple(range(1, 6)),
            "garbled_text_pages": tuple(range(6, unreadable + 1)),
            "formula_review_pages": tuple(range(unreadable + 1, 21)),
        }
        extraction = Extraction(units=("",) * 20, unit="page", extractor=extractor, **buckets)
        manifest = replace(manifest, visual_page_buckets_known=True, **buckets)
        assert (
            extraction.needs_vision_ocr_pages
            == manifest.needs_vision_ocr_pages
            == tuple(range(1, 21))
        )
        assert MaterialManifest.from_dict(manifest.to_dict()) == manifest
        plan = extract_textbook_chapters(Store(), "test")
        assert plan["ocr_needed_warning"] is expected
        assert plan["scanned_ratio"] == unreadable / 20

    legacy = MaterialManifest.from_dict({"unit_count": 2, "needs_vision_ocr_pages": [1, 2]})
    assert legacy.formula_review_pages == (1, 2) and not legacy.scan_empty_pages
    assert MaterialManifest.from_dict(legacy.to_dict()) == legacy


def test_vlm_limit_is_shared_within_each_loop_and_independent_across_loops():
    async def saturate():
        sem = get_vlm_page_semaphore()
        hold = asyncio.Event()

        async def waiter():
            async with get_vlm_page_semaphore():
                hold.set()

        async with sem, sem:
            task = asyncio.create_task(waiter())
            await asyncio.sleep(0)
            assert not hold.is_set()
        await task
        return sem

    assert asyncio.run(saturate()) is not asyncio.run(saturate())


@pytest.mark.parametrize("answer_line", ["Answer B", "参考答案 B"])
@pytest.mark.asyncio
async def test_printed_answer_line_without_colon_survives_import(monkeypatch, answer_line):
    paper = f"1. A class is solving for $x$. Which value is correct?\nA. first\nB. second\n{answer_line}"
    rows = harvest._parse_deterministic_questions_from_text(paper)
    assert len(rows) == 1
    assert rows[0]["options"]["B"] == "second"
    assert rows[0]["has_printed_answer"] and rows[0]["correct_answer"] == "B"

    def no_solver(*args, **kwargs):
        pytest.fail("A printed answer must not invoke a solver")

    monkeypatch.setattr(math_verifier, "verify_question_answer_deterministically", no_solver)
    monkeypatch.setattr(llm_helpers, "_call_blind_solver_json", no_solver)
    checked = await harvest._verify_harvested_items(rows, language="en")
    assert checked[0]["correct_answer"] == "B"
