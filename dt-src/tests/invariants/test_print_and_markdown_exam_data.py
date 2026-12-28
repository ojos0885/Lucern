"""The printable exam brief must distinguish no trials from zero correct."""

from pathlib import Path

import pytest

from deeptutor.services.practice.closed_loop_engine import rubric_and_staging as staging
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.parametrize(("language", "empty"), [("zh", "尚未练习"), ("en", "Not yet tried")])
@pytest.mark.parametrize(("tested", "rate"), [(0, 0), (3, 0), (4, 75)])
@pytest.mark.asyncio
async def test_transfer_metrics_match_the_export(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    language: str,
    empty: str,
    tested: int,
    rate: int,
) -> None:
    db = tmp_path / "sheet.db"
    SQLiteSessionStore(db_path=db)
    monkeypatch.setattr(
        staging,
        "get_cognitive_habit_ledger",
        lambda *a, **k: {"first_pass_transfer_rate": rate, "total_transfer_tested": tested},
    )
    result = await staging.generate_exam_cheatsheet(db, language=language)
    metric = next(m for m in result["metrics"] if m["key"] == "first_pass_transfer_rate")
    label = f"{rate}%" if tested else empty
    assert metric["value"] == label
    assert metric["detail"] == f"n={tested}"
    assert f"**{label}** (n={tested})" in result["markdown"]
