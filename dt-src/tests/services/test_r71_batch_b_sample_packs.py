from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.services.practice.sample_packs import (
    get_sample_packs_status,
    install_sample_pack,
    remove_sample_packs,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_sample_packs_dual_install_and_trace_free_cleanup(tmp_path: Path) -> None:
    db_path = tmp_path / "sample_packs.db"
    reading_root = tmp_path / "reading"
    catalog = ReadingCatalogStore(reading_root)
    reading_store = ReadingStore(reading_root)
    session_store = SQLiteSessionStore(db_path)

    # Seed one real user material + one real user question that MUST survive cleanup
    real_md = tmp_path / "real_notes.md"
    real_md.write_text("# My Real Textbook\n\nReal content stays safe.", encoding="utf-8")
    real_manifest = reading_store.ingest(real_md, filename="real_notes.md")
    catalog.register_manifest(real_manifest)
    await session_store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "user_real_import",
                "question_id": "real_q_1",
                "question": "My genuine exam mistake",
                "question_type": "short_answer",
                "correct_answer": "42",
                "explanation": "Keep me!",
                "is_correct": False,
                "result": "wrong",
                "source": "import",
            }
        ],
    )

    initial = get_sample_packs_status(db_path, reading_store=reading_store, catalog=catalog, language="zh")
    assert len(initial["packs"]) >= 2
    assert initial["installed"] == []

    # 1. Install STEM pack
    stem = await install_sample_pack(
        "stem_math",
        db_path=db_path,
        reading_store=reading_store,
        catalog=catalog,
        language="zh",
    )
    assert stem["pack_id"] == "stem_math"
    assert stem["question_count"] == 3
    assert stem["material_id"]
    assert stem["workspace_id"]
    mat_manifest = reading_store.manifest(stem["material_id"])
    assert mat_manifest.unit_count == 3
    unit1 = reading_store.unit_text(stem["material_id"], 1)
    assert "贝叶斯推断" in unit1
    assert "化验单" in unit1

    # 2. Install Humanities pack
    hum = await install_sample_pack(
        "humanities_reading",
        db_path=db_path,
        reading_store=reading_store,
        catalog=catalog,
        language="en",
    )
    assert hum["pack_id"] == "humanities_reading"
    assert hum["question_count"] == 3

    status = get_sample_packs_status(db_path, reading_store=reading_store, catalog=catalog, language="zh")
    assert {item["pack_id"] for item in status["installed"]} == {"stem_math", "humanities_reading"}

    # 3. 1-click trace-free removal of ALL sample packs
    cleaned = remove_sample_packs(db_path=db_path, reading_store=reading_store, catalog=catalog)
    assert cleaned["removed_questions"] == 6
    assert cleaned["removed_materials"] == 2
    assert set(cleaned["removed_packs"]) == {"stem_math", "humanities_reading"}

    after = get_sample_packs_status(db_path, reading_store=reading_store, catalog=catalog, language="zh")
    assert after["installed"] == []

    # Real user data is 100% untouched
    assert catalog.get_material(real_manifest.material_id) is not None
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT question_id FROM notebook_entries").fetchall()
    assert [r[0] for r in rows] == ["real_q_1"]
