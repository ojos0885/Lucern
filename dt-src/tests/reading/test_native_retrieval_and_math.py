from types import SimpleNamespace

import pytest

from deeptutor.reading.fts_index import ReadingFtsIndex, build_safe_fts_query
from deeptutor.reading.headings import _compress_outline_entries
from deeptutor.services.practice import scheduler
from deeptutor.services.practice.step_verifier import verify_derivation_steps


def test_ranked_lookup_uses_bilingual_terms_and_five_pages_per_allowed_book(tmp_path):
    index = ReadingFtsIndex(tmp_path / "reading.sqlite3")
    for book in ("assigned", "other"):
        index.index_material_units(
            material_id=book,
            title=book,
            revision="a",
            units=[
                (
                    i,
                    f"Polynomial coefficients and logistic 核函数 on page {i}."
                    + (" Curvature." if i == 1 else ""),
                )
                for i in range(1, 9)
            ],
        )
    query = "polynomial coefficients logistic curvature 核函数"
    terms = build_safe_fts_query(
        query, max_terms=3, expand_bilingual=False, document_frequency=index._document_frequency
    )
    assert "curvature" in terms and any("\u4e00" <= c <= "\u9fff" for c in terms)
    hits = index.search_units_fts(
        query=query, allowed_material_ids={"assigned"}, limit=12, diversity_mode="lookup"
    )
    assert len(hits) == 5 and {r["material_id"] for r in hits} == {"assigned"}
    assert len({r["locator"] for r in hits}) == 5


def test_real_chapter_ranges_and_tight_printed_references():
    rows = [{"locator": i, "level": 1, "title": f"Chapter {i}"} for i in range(1, 161)]
    rows += [
        {"locator": 19, "level": 1, "title": "| item | value |"},
        {"locator": 19, "level": 1, "title": "Unknown ........ 19"},
    ]
    chapters = _compress_outline_entries(rows, 160)
    assert len(chapters) <= 36
    assert chapters[0]["locator"] == 1 and "Chapter 160" in chapters[-1]["title"]
    assert all("|" not in ch["title"] and ".." not in ch["title"] for ch in chapters)


def test_material_target_does_not_change_another_books_tier_or_exam(tmp_path, monkeypatch):
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    iso_store = SQLiteSessionStore(db_path=tmp_path / "chat_history.db")
    monkeypatch.setattr("deeptutor.services.cognition.preferences.get_sqlite_session_store", lambda: iso_store)
    monkeypatch.setattr(scheduler, "_study_target_path", lambda: tmp_path / "target.json")
    monkeypatch.setattr(scheduler, "_discover_nearest_exam_date", lambda _: (None, "none"))
    scheduler.save_study_target(
        material_id="algebra",
        exam_date="2030-04-01",
        active_goal_tier="L3_high90",
        desired_retention=0.93,
    )
    assert scheduler.load_study_target(material_id="algebra")["exam_date"] == "2030-04-01"
    assert scheduler.load_study_target(material_id="geometry")["active_goal_tier"] is None
    assert scheduler.load_study_target(material_id="geometry")["exam_date"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("steps", "answer", "error"),
    [
        (r"\begin{aligned} 2x+2 &= 8 \label{a} \\ x &= 3 \tag{b} \end{aligned}", "3", None),
        ("2x+2=8\nx=5", "3", 2),
        ("(x+1)^2\nx^2+2*x+1", "", None),
        ("(x+1)^2\nx^2+1", "", 2),
        ("y=x^3\ndy/dx=3*x^2", "", None),
        ("y=x^3\ndy/dx=x^2", "", 2),
        (r"A=\begin{pmatrix}1&2\\3&4\end{pmatrix}" + "\ndet(A)=-2", "", None),
        (r"A=\begin{pmatrix}1&2\\3&4\end{pmatrix}" + "\ndet(A)=2", "", 2),
    ],
)
async def test_deterministic_three_track_step_checks(steps, answer, error):
    result = await verify_derivation_steps(
        steps, expected_answer=answer, language="en", allow_llm=False
    )
    assert (
        result["verification_tier"] == "deterministic_sympy"
        or result["verification_tier"].startswith("stem_")
    )
    assert result["earliest_error_step"] == error
    assert result["all_valid"] is (error is None)
