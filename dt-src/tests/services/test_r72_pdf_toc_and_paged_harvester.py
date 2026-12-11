"""Round 72 Batch 4 (D5) tests: full-PDF TOC spine parsing and transparent 20-page harvester windowing."""

from __future__ import annotations

import base64
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from deeptutor.services.practice.closed_loop_engine import (
    _extract_pdf_toc_spine,
    bootstrap_course_closed_loop,
)
from deeptutor.services.practice.question_harvester import (
    _extract_pdf_text_range,
    harvest_questions_preview,
)
from tests._pdf_fixtures import PdfFixture


def _build_multichapter_textbook_pdf(total_pages: int = 28) -> bytes:
    """Create a real multi-chapter PDF with native outline bookmarks & exam questions across p.1..28."""
    doc = PdfFixture()
    for page_num in range(1, total_pages + 1):
        page = doc.add_page()
        if page_num <= 20:
            body = (
                f"Chapter material on page {page_num}\n"
                f"{page_num}. What is {page_num} + 1?\n"
                f"A. {page_num}\nB. {page_num + 1}\nC. {page_num + 2}\nD. {page_num + 3}\n"
                f"Answer: B\n"
            )
        else:
            body = (
                f"Advanced Eigenvalues & SVD page {page_num}\n"
                f"{page_num}. For a symmetric matrix A on page {page_num}, eigenvalues are always:\n"
                "A. Complex\nB. Real\nC. Zero\nD. Negative\n"
                "Answer: B\n"
            )
        page.text((72, 72), body, fontsize=11)

    toc = [
        [1, "Chapter 1 Vector Spaces", 1],
        [2, "1.1 Basis and Dimension", 2],
        [2, "1.2 Linear Independence", 5],
        [1, "Chapter 2 Linear Maps", 8],
        [2, "2.1 Rank-Nullity Theorem", 9],
        [2, "2.2 Matrix Representation", 12],
        [1, "Chapter 3 Orthogonality", 15],
        [2, "3.1 Gram-Schmidt Process", 16],
        [2, "3.2 Least Squares Projection", 19],
        [1, "Chapter 4 Eigenvalues and SVD", 21],
        [2, "4.1 Spectral Theorem", 22],
        [2, "4.2 Singular Value Decomposition", 25],
    ]
    doc.bookmarks(toc)
    pdf_bytes = doc.to_bytes()
    doc.close()
    return pdf_bytes


def test_extract_pdf_toc_spine_parses_full_book_bookmarks_beyond_page_12():
    pdf_bytes = _build_multichapter_textbook_pdf(28)
    spine = _extract_pdf_toc_spine(pdf_bytes)
    assert spine is not None
    assert spine["total_pages"] == 28
    assert spine["toc_source"] == "pdf_bookmarks"

    modules = spine["modules"]
    assert len(modules) == 4
    assert modules[0]["name"] == "Chapter 1 Vector Spaces"
    assert modules[0]["page_start"] == 1
    assert modules[0]["page_end"] == 7
    assert len(modules[0]["kps"]) == 2

    # Chapter 4 starts at page 21 — previously truncated silently at page 12!
    assert modules[3]["name"] == "Chapter 4 Eigenvalues and SVD"
    assert modules[3]["page_start"] == 21
    assert modules[3]["page_end"] == 28
    assert [kp["name"] for kp in modules[3]["kps"]] == [
        "4.1 Spectral Theorem",
        "4.2 Singular Value Decomposition",
    ]
    assert modules[3]["kps"][1]["page_start"] == 25


def test_extract_pdf_text_range_defaults_to_20_pages_and_supports_next_window():
    pdf_bytes = _build_multichapter_textbook_pdf(28)

    text_first, meta_first = _extract_pdf_text_range(pdf_bytes, page_start=1, window_size=20)
    assert meta_first == {
        "total_pages": 28,
        "scanned_page_start": 1,
        "scanned_page_end": 20,
        "has_more_pages": True,
        "next_page_start": 21,
    }
    assert "[p.1]" in text_first
    assert "[p.20]" in text_first
    assert "[p.21]" not in text_first

    text_second, meta_second = _extract_pdf_text_range(
        pdf_bytes,
        page_start=21,
        page_end=28,
        window_size=20,
    )
    assert meta_second == {
        "total_pages": 28,
        "scanned_page_start": 21,
        "scanned_page_end": 28,
        "has_more_pages": False,
        "next_page_start": None,
    }
    assert "[p.21]" in text_second
    assert "[p.28]" in text_second
    assert "Singular" not in text_second or "Eigenvalues" in text_second


@pytest.mark.asyncio
async def test_harvest_questions_preview_returns_transparent_page_window_and_scans_next_batch(
    tmp_path: Path,
):
    pdf_bytes = _build_multichapter_textbook_pdf(28)
    b64 = "data:application/pdf;base64," + base64.b64encode(pdf_bytes).decode("ascii")
    db_path = tmp_path / "harvester.db"

    with (
        patch(
            "deeptutor.services.practice.question_harvester._extract_via_llm",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "deeptutor.services.practice.question_harvester._verify_harvested_items",
            new=AsyncMock(side_effect=lambda items, **_: items),
        ),
    ):
        batch1 = await harvest_questions_preview(
            db_path,
            target="bank",
            file_base64=b64,
            filename="linear-algebra-exam.pdf",
            mime_type="application/pdf",
            language="en",
        )
        assert batch1["total_pages"] == 28
        assert batch1["scanned_page_start"] == 1
        assert batch1["scanned_page_end"] == 20
        assert batch1["has_more_pages"] is True
        assert batch1["next_page_start"] == 21
        assert batch1["total"] >= 1
        assert all((it.get("page_locator") or 0) <= 20 for it in batch1["items"])

        batch2 = await harvest_questions_preview(
            db_path,
            target="bank",
            file_base64=b64,
            filename="linear-algebra-exam.pdf",
            mime_type="application/pdf",
            language="en",
            page_start=21,
            page_end=28,
        )
        assert batch2["total_pages"] == 28
        assert batch2["scanned_page_start"] == 21
        assert batch2["scanned_page_end"] == 28
        assert batch2["has_more_pages"] is False
        assert batch2["next_page_start"] is None
        assert batch2["total"] >= 1
        assert any("symmetric matrix" in it["question"].lower() for it in batch2["items"])


@pytest.mark.asyncio
async def test_bootstrap_course_closed_loop_builds_full_book_mastery_map_from_pdf_toc(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    import deeptutor.learning.storage as learning_storage
    from deeptutor.learning.storage import LearningStore
    import deeptutor.reading.store as reading_store
    import deeptutor.services.path_service as path_service
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    settings_dir = tmp_path / "settings"
    workspace_dir = tmp_path / "workspace"
    settings_dir.mkdir(parents=True, exist_ok=True)
    workspace_dir.mkdir(parents=True, exist_ok=True)

    class DummyPathService:
        def get_settings_dir(self):
            return settings_dir

        def get_workspace_dir(self):
            return workspace_dir

        def get_workspace_feature_dir(self, feature: str):
            d = workspace_dir / feature
            d.mkdir(parents=True, exist_ok=True)
            return d

    monkeypatch.setattr(path_service, "get_path_service", lambda: DummyPathService())
    monkeypatch.setattr(learning_storage, "get_path_service", lambda: DummyPathService())
    monkeypatch.setattr(reading_store, "get_path_service", lambda: DummyPathService())

    pdf_bytes = _build_multichapter_textbook_pdf(28)
    b64 = "data:application/pdf;base64," + base64.b64encode(pdf_bytes).decode("ascii")
    sstore = SQLiteSessionStore(tmp_path / "sessions.db")

    with (
        patch(
            "deeptutor.services.practice.question_harvester._extract_via_llm",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "deeptutor.services.practice.question_harvester._verify_harvested_items",
            new=AsyncMock(side_effect=lambda items, **_: items),
        ),
        patch(
            "deeptutor.services.llm.complete",
            new=AsyncMock(side_effect=RuntimeError("offline-no-llm-needed-for-toc")),
        ),
    ):
        res = await bootstrap_course_closed_loop(
            sstore,
            course_title="Linear Algebra Done Right",
            file_base64=b64,
            filename="linear-algebra.pdf",
            mime_type="application/pdf",
            language="en",
        )

    assert res["total_pages"] == 28
    assert res["toc_source"] == "pdf_bookmarks"
    assert res["modules_count"] == 4
    assert res["objectives_count"] == 8
    assert len(res["chapter_spine"]) == 4
    assert res["chapter_spine"][3]["name"] == "Chapter 4 Eigenvalues and SVD"
    assert res["chapter_spine"][3]["page_start"] == 21
    assert res["chapter_spine"][3]["page_end"] == 28
    if res.get("material_id"):
        assert res["chapter_spine"][3]["reading_href"] == f"/learning/reading/{res['material_id']}?unit=21"

    saved_path = LearningStore().load(res["path_id"])
    assert saved_path is not None
    assert len(saved_path.modules) == 4
    assert any("Singular Value Decomposition" in kp.name for kp in saved_path.modules[3].knowledge_points)
