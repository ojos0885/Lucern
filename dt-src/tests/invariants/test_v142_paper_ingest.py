"""PDF paper recognition controls implicit scheduling, never explicit overrides."""

from pathlib import Path

import pytest

from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard, paper_front_matter
from deeptutor.reading.store import ReadingStore
from tests._pdf_fixtures import PdfFixture


@pytest.mark.parametrize(
    "text",
    [
        "arXiv:2402.12345\nCourse notes",
        "Abstract algebra\nRead arXiv:2402.12345 in chapter 3.",
        "Abstract\nStudy notes\nReferences\narXiv:2402.12345",
        "arXiv:2413.00123\nAbstract\nAn invalid month.",
        "arXiv:2402.12345\narXiv:2401.11534\nAbstract\nMultiple papers",
        "Abstract\nA reference.\nDOI: 10.1016/j.abc.2024.123",
        "Chapter 4\n[1] arXiv:2402.12345. Abstract.",
    ],
)
def test_ambiguous_references_do_not_change_practice_mode(text):
    assert not paper_front_matter(text)


def test_journal_front_matter():
    assert paper_front_matter("DOI: 10.1038/abc-123\r\n摘要：介绍了……") == {
        "doi": "10.1038/abc-123"
    }


def test_paper_stamp_and_user_override_survive_reimport(tmp_path: Path):
    path = tmp_path / "lecture.pdf"
    with PdfFixture() as pdf:
        pdf.add_page().textbox(
            (50, 50, 525, 700),
            "A study\nAbstract\nWe describe our results.\n1. Introduction\narXiv:2402.12345v2 [cs.AI]",
            fontsize=10,
        )
        pdf.save(path)
    store = ReadingStore(root=tmp_path / "reading")
    first = store.ingest(path)
    assert first.material_kind == "paper"
    assert first.paper_meta["arxiv_id"] == "2402.12345"
    assert not enforce_paper_fsrs_guard(first.material_id, reading_store=store).allowed
    assert enforce_paper_fsrs_guard(
        first.material_id, reading_store=store, explicit_opt_in=True
    ).allowed
    store.update_paper_meta(
        first.material_id, material_kind="general", classification_source="user"
    )
    restored = store.ingest(path)
    assert restored.material_kind == "general" and restored.classification_source == "user"
    assert enforce_paper_fsrs_guard(first.material_id, reading_store=store).allowed
