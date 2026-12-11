"""R72 Batch 3 Tests: Obsidian -> TARN Reverse Flashcard Import & Traceable Concept Map."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sqlite3
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def test_obsidian_reverse_import_parses_3_syntaxes_skips_tarn_and_deduplicates(tmp_path: Path):
    from deeptutor.services.practice.ecosystem_sync import import_from_obsidian_vault

    vault = tmp_path / "MyVault"
    (vault / "Courses" / "Math").mkdir(parents=True)
    (vault / "TARN" / "Mistakes").mkdir(parents=True)

    # User note containing all 3 syntaxes + a TARN fence block + fenced code block
    (vault / "Courses" / "Math" / "LinearAlgebra.md").write_text(
        """---
tags: [math]
---
# Notes

What is the determinant of $I_n$? :: 1

### Spectral Theorem #card
Every real symmetric matrix is orthogonally diagonalizable with real eigenvalues.

In optimization, a ==convex function== guarantees that every local minimum is global.

```python
a == b
x :: y
```

<!-- tarn:start -->
Echo loop question :: Should never be re-imported
<!-- tarn:end -->
""",
        encoding="utf-8",
    )

    # TARN write-back directory must be skipped completely
    (vault / "TARN" / "Mistakes" / "calc.md").write_text(
        "Loop trap :: Must never be imported back\n",
        encoding="utf-8",
    )

    db_path = tmp_path / "sessions.db"

    # First import
    res1 = asyncio.run(
        import_from_obsidian_vault(
            db_path,
            str(vault),
            include_highlights=True,
        )
    )
    assert res1["files_scanned"] == 1
    assert res1["imported_count"] == 3
    assert res1["skipped_duplicates"] == 0
    assert res1["syntax_counts"] == {"qa": 1, "card_block": 1, "cloze": 1}
    assert res1["target_pool"] == "bank_paced_new"

    # Verify DB rows land strictly in Anki V3 paced New Pool and zero TARN loop cards exist
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT question, correct_answer, origin_type, source, result, knowledge_point_id FROM notebook_entries"
        ).fetchall()
    assert len(rows) == 3
    all_questions = " ".join(r[0] for r in rows)
    assert "Echo loop question" not in all_questions
    assert "Loop trap" not in all_questions
    for _q, _a, origin_type, source, result, kc in rows:
        assert origin_type == "external_import"
        assert source == "import"
        assert result == "ungraded"
        assert kc.startswith("kc_")
        with sqlite3.connect(db_path) as db:
            assert db.execute(
                "SELECT display_name FROM cognitive_kcs WHERE kc_id=?", (kc,)
            ).fetchone()[0]
            assert db.execute(
                "SELECT DISTINCT origin_ref FROM notebook_entries WHERE knowledge_point_id=?", (kc,)
            ).fetchall() == [("obsidian:Courses/Math/LinearAlgebra.md",)]

    # Second run is 100% idempotent
    res2 = asyncio.run(
        import_from_obsidian_vault(
            db_path,
            str(vault),
            include_highlights=True,
        )
    )
    assert res2["imported_count"] == 0
    assert res2["skipped_duplicates"] == 3

    # Path traversal subfolder is rejected
    with pytest.raises(ValueError, match="inside the selected Obsidian vault"):
        asyncio.run(import_from_obsidian_vault(db_path, str(vault), subfolder="../outside"))


def test_reading_concept_map_zero_token_and_ai_cache(tmp_path: Path):
    from deeptutor.reading.concept_map import build_material_concept_map, synthesize_ai_concept_map
    from deeptutor.reading.models import Annotation, OutlineEntry
    from deeptutor.reading.store import ReadingStore

    store = ReadingStore(root=tmp_path / "reading")
    mat_id = "a1b2c3d4e5f60708"
    units = [f"Page {i} content about vector spaces and eigenvalues." for i in range(1, 21)]
    outline = [
        OutlineEntry(locator=1, title="Chapter 1 · Vector Spaces", level=1),
        OutlineEntry(locator=4, title="1.2 Subspaces & Span", level=2),
        OutlineEntry(locator=10, title="Chapter 2 · Eigenvalues", level=1),
    ]
    store.ingest_units(
        mat_id,
        filename="linalg.pdf",
        title="Linear Algebra Done Right",
        unit="page",
        units=units,
        mime="application/pdf",
        extractor="pdfbackend",
        render_mode="pdf",
        raw_data=b"%PDF-1.4\n%%EOF\n",
        outline=outline,
    )
    store.save_annotation(
        mat_id,
        Annotation(
            annotation_id="ann_1",
            locator=4,
            kind="highlight",
            color="yellow",
            quote="A subspace must contain the zero vector.",
            note="Key subspace test",
        ),
    )

    # Create a linked mistake on page 10 in SQLite
    db_path = tmp_path / "sessions.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE notebook_entries (
                id INTEGER PRIMARY KEY,
                material_id TEXT,
                page_locator INTEGER,
                knowledge_point_id TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO notebook_entries (material_id, page_locator, knowledge_point_id) VALUES (?, ?, ?)",
            (mat_id, 10, "math.linalg.eigen"),
        )
        conn.commit()

    # 1. Zero-token instant build (no LLM call)
    cmap = build_material_concept_map(store, mat_id, db_path=db_path, language="zh")
    assert cmap["mode"] == "outline"
    assert cmap["has_ai_cache"] is False
    assert len(cmap["nodes"]) == 3
    subspace_node = next(n for n in cmap["nodes"] if "Subspaces" in n["label"])
    assert subspace_node["locator"] == 4
    assert subspace_node["parent_id"] == "n_1"
    assert subspace_node["annotation_count"] == 1
    eigen_node = next(n for n in cmap["nodes"] if "Eigenvalues" in n["label"])
    assert eigen_node["locator"] == 10
    assert eigen_node["mistake_count"] == 1
    assert "math.linalg.eigen" in eigen_node["kc_tags"]

    # 2. Optional 1-click AI synthesis + per-revision caching
    fake_llm = MagicMock()
    fake_llm.complete = AsyncMock(
        return_value=json.dumps(
            {
                "nodes": [
                    {
                        "id": "c1",
                        "label": "向量空间与子空间",
                        "locator": 4,
                        "level": 1,
                        "parent_id": "root",
                        "summary": "满足封闭性与零向量的线性结构",
                    },
                    {
                        "id": "c2",
                        "label": "特征值分解",
                        "locator": 10,
                        "level": 2,
                        "parent_id": "c1",
                        "summary": "不变子空间的核心刻画",
                    },
                ],
                "edges": [{"source": "c1", "target": "c2", "relation": "prereq"}],
            }
        )
    )
    with patch("deeptutor.services.llm.get_llm_client", return_value=fake_llm):
        ai_map = asyncio.run(synthesize_ai_concept_map(store, mat_id, db_path=db_path, language="zh"))

    assert ai_map["mode"] == "ai"
    assert ai_map["has_ai_cache"] is True
    assert len(ai_map["nodes"]) == 2
    assert ai_map["nodes"][1]["mistake_count"] == 1

    # Subsequent default load reads the per-revision AI cache with zero LLM call
    cached_map = build_material_concept_map(store, mat_id, db_path=db_path, language="zh")
    assert cached_map["mode"] == "ai"
    assert len(cached_map["nodes"]) == 2
