from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sqlite3

import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.services.persona import PersonaService
from deeptutor.services.practice.ecosystem_sync import (
    TARN_FENCE_END,
    TARN_FENCE_START,
    import_bibliography_into_reading,
    sync_to_obsidian_vault,
)
from deeptutor.services.practice.study_packs import (
    OFFICIAL_STUDY_PACKS,
    STUDY_PACK_SCHEMA_VERSION,
    export_study_pack,
    import_study_pack,
    list_builtin_study_packs,
    validate_study_pack,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_obsidian_fenced_writeback_preserves_handwritten_notes(tmp_path: Path) -> None:
    db_path = tmp_path / "obs.db"
    store = SQLiteSessionStore(db_path)
    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "calc",
                "question_id": "obs_q1",
                "question": "Evaluate $\\int_0^1 3x^2 dx$",
                "question_type": "short_answer",
                "correct_answer": "1",
                "explanation": "Antiderivative is $x^3$.",
                "is_correct": False,
                "result": "wrong",
                "source": "immersive_reading",
                "material_id": "mat_calc",
                "material_title": "Calculus",
                "locator": 12,
                "knowledge_point_id": "calc.integrals",
            }
        ],
    )

    vault = tmp_path / "MyObsidianVault"
    vault.mkdir()
    first = sync_to_obsidian_vault(db_path, vault_path=str(vault), scope="mistakes")
    existing_note = vault / first["written_files"][0]
    header, _ = existing_note.read_text(encoding="utf-8").split(TARN_FENCE_START)
    existing_note.write_text(
        header + "# My Personal Reflection Header\nDo not lose my custom notes above.\n\n"
        f"{TARN_FENCE_START}\nOLD STALE CONTENT\n{TARN_FENCE_END}\n\n"
        "## My Custom Footer Thoughts\nKeep this paragraph forever!\n",
        encoding="utf-8",
    )

    res = sync_to_obsidian_vault(db_path, vault_path=str(vault), scope="mistakes")
    assert res["mistakes_count"] == 1
    assert first["written_files"] == res["written_files"]
    assert existing_note.name.startswith("calc.integrals-")

    content = existing_note.read_text(encoding="utf-8")
    assert "Do not lose my custom notes above." in content
    assert "Keep this paragraph forever!" in content
    assert "OLD STALE CONTENT" not in content
    assert "[[calc.integrals]]" in content
    assert "$\\int_0^1 3x^2 dx$" in content


def test_bibtex_and_zotero_readonly_snapshot_import(tmp_path: Path) -> None:
    reading_root = tmp_path / "reading"
    catalog = ReadingCatalogStore(reading_root)
    reading_store = ReadingStore(reading_root)

    # 1. .bib import with one local PDF and one abstract-only entry
    local_pdf = tmp_path / "attention.pdf"
    local_pdf.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
        b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj\n"
        b"4 0 obj<< /Length 48 >>stream\nBT /F1 12 Tf 40 760 Td (Attention Is All You Need) Tj ET\nendstream endobj\n"
        b"5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n"
        b"xref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n0000000241 00000 n \n0000000338 00000 n \n"
        b"trailer<< /Size 6 /Root 1 0 R >>\nstartxref\n408\n%%EOF\n"
    )
    bib = f"""
    @inproceedings{{vaswani2017attention,
      title = {{Attention Is All You Need}},
      author = {{Vaswani, Ashish and Shazeer, Noam}},
      year = {{2017}},
      booktitle = {{NeurIPS}},
      file = {{Full Text:{local_pdf}:application/pdf}}
    }}
    @article{{keshav2007read,
      title = {{How to Read a Paper}},
      author = {{Keshav, Srinivasan}},
      year = {{2007}},
      journal = {{ACM SIGCOMM CCR}},
      abstract = {{A practical three-pass approach to reading research papers efficiently.}}
    }}
    """
    bib_res = import_bibliography_into_reading(
        reading_store=reading_store,
        catalog=catalog,
        bib_text=bib,
        collection_title="NeurIPS Reading List",
        allow_local_pdf_ingest=True,
    )
    assert bib_res["imported_count"] == 2
    assert bib_res["pdf_count"] == 1
    assert bib_res["note_count"] == 1
    assert bib_res["collection_title"] == "NeurIPS Reading List"

    # 2. Zotero SQLite read-only snapshot import
    zotero_dir = tmp_path / "Zotero"
    storage_dir = zotero_dir / "storage" / "ATTKEY01"
    storage_dir.mkdir(parents=True, exist_ok=True)
    (storage_dir / "paper.pdf").write_bytes(local_pdf.read_bytes())

    zdb = zotero_dir / "zotero.sqlite"
    with sqlite3.connect(zdb) as conn:
        conn.executescript(
            """
            CREATE TABLE itemTypes (itemTypeID INTEGER PRIMARY KEY, typeName TEXT);
            CREATE TABLE items (itemID INTEGER PRIMARY KEY, itemTypeID INTEGER, key TEXT, dateModified TEXT);
            CREATE TABLE fields (fieldID INTEGER PRIMARY KEY, fieldName TEXT);
            CREATE TABLE itemDataValues (valueID INTEGER PRIMARY KEY, value TEXT);
            CREATE TABLE itemData (itemID INTEGER, fieldID INTEGER, valueID INTEGER);
            CREATE TABLE creators (creatorID INTEGER PRIMARY KEY, firstName TEXT, lastName TEXT);
            CREATE TABLE itemCreators (itemID INTEGER, creatorID INTEGER, orderIndex INTEGER);
            CREATE TABLE itemAttachments (itemID INTEGER PRIMARY KEY, parentItemID INTEGER, path TEXT, contentType TEXT);
            INSERT INTO itemTypes VALUES (1, 'journalArticle'), (2, 'attachment');
            INSERT INTO items VALUES (10, 1, 'ITEMKEY1', '2026-11-20'), (11, 2, 'ATTKEY01', '2026-11-20');
            INSERT INTO fields VALUES (1, 'title'), (2, 'date'), (3, 'abstractNote');
            INSERT INTO itemDataValues VALUES (1, 'Spaced Repetition at Scale'), (2, '2025'), (3, 'FSRS memory modeling.');
            INSERT INTO itemData VALUES (10, 1, 1), (10, 2, 2), (10, 3, 3);
            INSERT INTO creators VALUES (1, 'Jarrett', 'Ye');
            INSERT INTO itemCreators VALUES (10, 1, 0);
            INSERT INTO itemAttachments VALUES (11, 10, 'storage:paper.pdf', 'application/pdf');
            """
        )

    z_res = import_bibliography_into_reading(
        reading_store=reading_store,
        catalog=catalog,
        zotero_sqlite_path=str(zdb),
    )
    assert z_res["imported_count"] == 1
    assert z_res["pdf_count"] == 1
    assert z_res["items"][0]["title"] == "Spaced Repetition at Scale"


@pytest.mark.asyncio
async def test_study_pack_v1_security_and_builtin_install_export(tmp_path: Path) -> None:
    db_path = tmp_path / "packs.db"
    state_dir = tmp_path / "study_packs"
    persona_service = PersonaService(root=tmp_path / "personas")

    # Reject any secret/API key field strictly
    with pytest.raises(ValueError, match="credential/secret"):
        validate_study_pack(
            {
                "schema_version": STUDY_PACK_SCHEMA_VERSION,
                "title": "Bad Pack",
                "nested": {"api_key": "sk-secret-leak"},
            }
        )

    builtins = list_builtin_study_packs(state_dir, language="zh")
    assert len(builtins["builtins"]) == 3

    installed = await import_study_pack(
        OFFICIAL_STUDY_PACKS["stem_math_linalg"],
        db_path=db_path,
        state_dir=state_dir,
        persona_service=persona_service,
    )
    assert installed["pack_id"] == "stem_math_linalg"
    assert installed["seeded_questions"] == 4
    assert installed["target_pool"] == "bank_paced_new"
    assert installed["persona_applied"] == "tarn-stem-coach"

    # Verify questions landed as ungraded paced New Pool (not Day-1 overdue flood)
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT result, source FROM notebook_entries").fetchall()
    assert len(rows) == 4
    assert all(r == ("ungraded", "import") for r in rows)

    exported = export_study_pack(
        db_path=db_path,
        title="Shared Calc Pack",
        persona_name="tarn-stem-coach",
        persona_service=persona_service,
    )
    assert exported["schema_version"] == STUDY_PACK_SCHEMA_VERSION
    assert exported["persona"]["name"] == "tarn-stem-coach"
    assert len(exported["sample_questions"]) == 4
