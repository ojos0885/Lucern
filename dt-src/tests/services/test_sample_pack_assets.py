import asyncio
import json
import re
import sqlite3

import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.services.practice import sample_packs as samples
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
@pytest.mark.parametrize("pack_id", sorted(samples.SAMPLE_PACK_SPECS))
async def test_sample_languages_are_anchored_and_reopen_without_reseeding(
    tmp_path, pack_id, monkeypatch
):
    db = tmp_path / "session.db"
    SQLiteSessionStore(db)
    store = ReadingStore(tmp_path / "reading")
    catalog = ReadingCatalogStore(store.root)
    kwargs = {"db_path": db, "reading_store": store, "catalog": catalog}
    en, zh = await asyncio.gather(
        *(samples.install_sample_pack(pack_id, language=lang, **kwargs) for lang in ("en", "zh"))
    )
    assert en["material_id"] != zh["material_id"]
    for result in (en, zh):
        lang = result["language"]
        mat = result["material_id"]
        (ann,) = store.annotations(mat)
        assert ann.locator == 1 and ann.quote == ann.selectors[0].exact
        assert ann.quote in store.unit_text(mat, 1)
        assert store.manifest(mat).unit_count == 3
        with sqlite3.connect(db) as conn:
            items = conn.execute(
                "SELECT question, options_json, correct_answer, explanation, section_title FROM notebook_entries WHERE material_id=? ORDER BY section_title",
                (mat,),
            ).fetchall()
        assert [row[-1] for row in items] == ["p.1", "p.2", "p.3"]
        assert all(
            bool(re.search(r"[\u3400-\u9fff]", " ".join(row[:4]))) == (lang == "zh")
            for row in items
        )
        assert all(row[2] in json.loads(row[1]) for row in items[:2])
        status = samples.get_sample_packs_status(
            db, reading_store=store, catalog=catalog, language=lang
        )
        assert status["installed"][0]["language"] == lang
    monkeypatch.setattr(
        store, "ingest", lambda *a, **kw: pytest.fail("Repeat open ingested a PDF.")
    )
    repeat = await samples.install_sample_pack(pack_id, language="en", **kwargs)
    assert repeat == en
    with sqlite3.connect(db) as conn:
        conn.execute(
            "UPDATE notebook_entries SET attempt_count=4,user_answer='saved answer' WHERE material_id=?",
            (en["material_id"],),
        )
    manifest = samples._read_manifest(store.root)
    for entry in manifest.values():
        entry.pop("language")
        entry["content_version"] = 6
    samples._write_manifest(store.root, manifest)
    assert await samples.install_sample_pack(pack_id, language="en", **kwargs) == en
    with sqlite3.connect(db) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM notebook_entries WHERE material_id=? AND attempt_count=4 AND user_answer='saved answer'",
                (en["material_id"],),
            ).fetchone()[0]
            == 3
        )
    cleaned = samples.remove_sample_packs(pack_id=pack_id, **kwargs)
    assert cleaned["removed_questions"] == 6 and cleaned["removed_materials"] == 2
