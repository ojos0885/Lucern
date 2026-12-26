"""Self-assessment cards must have something a learner can actually check."""

from contextlib import closing
import sqlite3

import pytest

from deeptutor.api.routers import reading_outline as route
from deeptutor.reading.bilinks import stage_outline_node_to_fsrs_card
from deeptutor.reading.store import ReadingStore
from deeptutor.services.path_service import get_path_service
from deeptutor.services.practice.answers import check_answer
from deeptutor.services.practice.card_inbox import stage_card_to_inbox


def _only_card(path):
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM practice_staged_cards").fetchall()
        assert len(rows) == 1
        return dict(rows[0])


@pytest.mark.parametrize(
    ("language", "heading", "sentence"),
    [
        ("zh", "第一章 分散练习", "把复习分到不同的日子，能让你在忘记一点之后练习回想。"),
        (
            "en",
            "Spacing practice",
            "Retrieving an idea on different days gives you several chances to recall it.",
        ),
    ],
)
@pytest.mark.asyncio
async def test_inbox_uses_the_actual_section_not_a_repeated_book_title(
    tmp_path, monkeypatch, language, heading, sentence
):
    root = tmp_path / "reading"
    source = tmp_path / "notes.md"
    source.write_text(
        f"# {heading}\n\n{sentence}\n\n# Another section\n\nUnrelated words must stay out.",
        encoding="utf-8",
    )
    store = ReadingStore(root)
    book = store.ingest(source)
    row = next(item for item in store.outline(book.material_id) if item.title == heading)
    db = tmp_path / "cards.db"
    monkeypatch.setattr(route, "_db_path", lambda: db)
    monkeypatch.setattr(get_path_service(), "get_reading_dir", lambda: root)
    payload = route.OutlineNodeToCardRequest(
        heading=heading,
        material_id=book.material_id,
        material_title=book.title,
        locator=row.locator,
        language=language,
    )
    result = await route.post_outline_node_to_card(payload)
    assert result["zero_llm_tokens"] and result["draft_id"]
    card = _only_card(db)
    assert card["source_excerpt"] == sentence
    assert sentence in card["explanation"]
    assert sentence not in card["question"]
    assert "Unrelated" not in card["explanation"]
    assert card["locator"] == row.locator and card["material_id"] == book.material_id
    assert card["question_type"] == "free_response"
    assert check_answer(card, "My own paraphrase") is None
    again = await route.post_outline_node_to_card(payload)
    assert again["deduplicated"] and again["draft_id"] == result["draft_id"]


@pytest.mark.parametrize("language", ["zh", "en"])
def test_when_no_verified_quote_is_available_use_concrete_self_checks(tmp_path, language):
    db = tmp_path / "cards.db"
    stage_outline_node_to_fsrs_card(
        db, heading="Practice", material_title="Notes", locator=17, language=language
    )
    card = _only_card(db)
    assert card["source_excerpt"] == ""
    assert card["question_type"] == "free_response"
    assert "17" in card["question"]
    assert "17" in card["correct_answer"]
    assert ("细节" if language == "zh" else "detail") in card["correct_answer"].lower()


def test_previously_staged_heading_is_not_duplicated_or_rewritten(tmp_path):
    db = tmp_path / "cards.db"
    old = stage_card_to_inbox(
        db,
        question="【大纲主干 · 教材 p.16】请用自己的话复述「例题」的核心定义与关键结论：",
        correct_answer="参见原文 教材 p.16（例题）",
        source_kind="outline_bilink",
        material_id="book",
        material_title="教材",
        locator=16,
    )
    before = _only_card(db)
    result = stage_outline_node_to_fsrs_card(
        db, heading="例题", material_id="book", material_title="教材", locator=16
    )
    assert result["deduplicated"] and result["draft_id"] == old["draft_id"]
    assert _only_card(db) == before


def test_explicit_summary_wins(tmp_path):
    db = tmp_path / "cards.db"
    stage_outline_node_to_fsrs_card(
        db, heading="Practice", summary="Record the time between trials."
    )
    assert _only_card(db)["correct_answer"] == "Record the time between trials."


@pytest.mark.parametrize(
    "text",
    [
        "Practice\n\nThis sentence belongs nowhere.\nPractice\n\nThis is ambiguous.",
        "# Practice\n\n## Spacing\n\nThese details belong to another section.",
        "Practice\n\nSpacing\nThis sentence belongs to another section.",
        "Practice\n\nWhich of the two principles works here?",
        "Practice\n\nA paragraph that ends halfway through its first sentence",
    ],
)
def test_ambiguous_or_incomplete_evidence_is_never_quoted(text):
    assert not route._section_evidence(text, "Practice", frozenset({"Practice", "Spacing"}))


def test_a_heading_on_the_wrong_page_cannot_supply_evidence(tmp_path, monkeypatch):
    root = tmp_path / "reading"
    source = tmp_path / "book.md"
    source.write_text("# Spacing\n\nSchedule short reviews on separate days.", encoding="utf-8")
    store = ReadingStore(root)
    book = store.ingest(source)
    monkeypatch.setattr(get_path_service(), "get_reading_dir", lambda: root)

    def forbidden_read(*args):
        pytest.fail("Do not read an unmatched page")

    monkeypatch.setattr(ReadingStore, "unit_text", forbidden_read)
    for heading, locator in [("Spacing", 2), ("Different heading", 1)]:
        payload = route.OutlineNodeToCardRequest(
            material_id=book.material_id, heading=heading, locator=locator
        )
        assert route._verified_outline_quote(payload) == ""


@pytest.mark.asyncio
async def test_grant_precedes_quote_lookup_and_card_creation(monkeypatch):
    def deny(material_id):
        raise PermissionError(material_id)

    def unexpected(*args, **kwargs):
        pytest.fail("An ungranted book must not be opened or staged")

    monkeypatch.setattr(route, "_assert_material_access", deny)
    monkeypatch.setattr(route, "_verified_outline_quote", unexpected)
    monkeypatch.setattr(route, "stage_outline_node_to_fsrs_card", unexpected)
    payload = route.OutlineNodeToCardRequest(material_id="restricted", heading="Practice")
    with pytest.raises(PermissionError, match="restricted"):
        await route.post_outline_node_to_card(payload)
