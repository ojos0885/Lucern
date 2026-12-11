"""WP-04 Regression Suite: Real OMML XML, Overleaf Tables/ctexart, Obsidian YAML/Slug, Zotero WAL Backup."""

from __future__ import annotations

import sqlite3
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest
import yaml

from deeptutor.reading.export_helpers import latex_to_omml_xml_checked
from deeptutor.services.practice.ecosystem_sync import (
    _safe_slug,
    read_zotero_sqlite_snapshot,
    sync_to_obsidian_vault,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice


def test_omml_real_structural_xml_and_explicit_fallback_counter() -> None:
    """Assert real `<m:oMath><m:f>` structural XML (0 fallback)."""
    xml_ok, fell_back = latex_to_omml_xml_checked(r"\frac{a+b}{c^2} + \sqrt{x}", display=True)
    assert fell_back is False
    root = ET.fromstring(xml_ok)
    tags = {el.tag.rsplit("}", 1)[-1] for el in root.iter()}
    assert {"oMathPara", "oMath", "f", "num", "den", "rad"}.issubset(tags)


def test_latex2mathml_is_declared_in_manifests_and_pyproject() -> None:
    dt_root = Path(__file__).resolve().parents[2]
    assert "latex2mathml" in (dt_root / "pyproject.toml").read_text(encoding="utf-8")
    assert "latex2mathml" in (dt_root / "requirements" / "core.txt").read_text(encoding="utf-8")


def test_obsidian_yaml_safe_frontmatter_and_collision_free_long_slugs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two long labels sharing the exact same first 80 chars MUST yield distinct slugs!
    prefix = "A" * 80
    s1 = _safe_slug(prefix + " Variant One")
    s2 = _safe_slug(prefix + " Variant Two")
    assert s1 != s2
    assert len(s1) <= 72 and len(s2) <= 72

    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setattr("deeptutor.services.rag.linked_kb.assert_path_allowed", lambda p: Path(p).resolve())

    import asyncio
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "practice.db"
    session_store = SQLiteSessionStore(db_path)
    evil_kc = 'Topic: [inject] "quote" #hash\nnewline: true'
    asyncio.run(
        session_store.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "test:r1",
                    "question_id": "q1",
                    "question": "What is YAML?",
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": "Safe",
                    "explanation": "Use yaml.safe_dump",
                    "is_correct": False,
                    "result": "incorrect",
                    "source": "practice",
                    "knowledge_point_id": evil_kc,
                }
            ],
        )
    )
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        initialize_practice(conn)
        conn.execute("UPDATE notebook_entries SET knowledge_point_id = ? WHERE question_id = 'q1'", (evil_kc,))
        conn.commit()

    res = sync_to_obsidian_vault(db_path, vault_path=str(vault), scope="mistakes", include_materials=False)
    assert len(res["written_files"]) == 1
    written = vault / res["written_files"][0]
    raw_md = written.read_text(encoding="utf-8")
    assert raw_md.startswith("---\n")
    fm_block = raw_md.split("\n---\n", 1)[0][4:]
    parsed_fm = yaml.safe_load(fm_block)
    assert isinstance(parsed_fm, dict)
    assert parsed_fm["source"] == "Lucern"
    assert "inject" in parsed_fm["topic"]


def test_zotero_online_backup_captures_uncheckpointed_wal_transactions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Live Zotero running in WAL mode with uncommitted WAL frames must still yield all recent items."""
    zdb = tmp_path / "zotero.sqlite"
    monkeypatch.setattr("deeptutor.services.rag.linked_kb.assert_file_path_allowed", lambda p: Path(p).resolve())

    # Open Zotero DB in WAL mode and disable auto-checkpoint so new rows stay in `-wal`!
    live_conn = sqlite3.connect(str(zdb))
    try:
        live_conn.execute("PRAGMA journal_mode=WAL")
        live_conn.execute("PRAGMA wal_autocheckpoint=0")
        live_conn.executescript(
            """
            CREATE TABLE itemTypes (itemTypeID INTEGER PRIMARY KEY, typeName TEXT);
            CREATE TABLE items (itemID INTEGER PRIMARY KEY, itemTypeID INTEGER, key TEXT, dateModified TEXT);
            CREATE TABLE fields (fieldID INTEGER PRIMARY KEY, fieldName TEXT);
            CREATE TABLE itemDataValues (valueID INTEGER PRIMARY KEY, value TEXT);
            CREATE TABLE itemData (itemID INTEGER, fieldID INTEGER, valueID INTEGER);
            INSERT INTO itemTypes VALUES (1, 'journalArticle');
            INSERT INTO fields VALUES (1, 'title');
            """
        )
        live_conn.commit()
        # Checkpoint schema first, then add a brand-new paper strictly inside the WAL file!
        live_conn.execute("PRAGMA wal_checkpoint(FULL)")
        live_conn.execute("INSERT INTO items VALUES (10, 1, 'WALKEY99', '2026-11-23')")
        live_conn.execute("INSERT INTO itemDataValues VALUES (10, 'Fresh Uncheckpointed WAL Paper')")
        live_conn.execute("INSERT INTO itemData VALUES (10, 1, 10)")
        live_conn.commit()

        rows = read_zotero_sqlite_snapshot(str(zdb))
        assert len(rows) == 1
        assert rows[0]["title"] == "Fresh Uncheckpointed WAL Paper"
        assert rows[0]["citekey"] == "WALKEY99"
    finally:
        live_conn.close()
