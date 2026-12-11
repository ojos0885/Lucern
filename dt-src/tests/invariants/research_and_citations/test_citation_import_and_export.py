from __future__ import annotations

from pathlib import Path
import sqlite3
import time

from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

DT_SRC = Path(__file__).resolve().parents[3]


def _seed_practice_db(db_path: Path, material_id: str) -> tuple[int, int]:
    """Create a real SQLite DB using SQLiteSessionStore + PracticeStore schema."""
    SQLiteSessionStore(db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        now = time.time()
        cur = conn.execute(
            """INSERT INTO notebook_entries (
                origin_ref, question_id, question, correct_answer, explanation, question_type,
                material_id, material_title, section_title, knowledge_point_id, created_at, updated_at
            ) VALUES ('test:e1', 'q_e1', ?, ?, ?, 'fill_in_blank', ?, 'Calculus Notes', 'p.1 Chain Rule', 'Chain Rule', ?, ?)""",
            (
                "Compute the derivative d/dx of sin(3x).",
                "3*cos(3*x)",
                "Apply chain rule: outer cos(3x) times inner derivative 3.",
                material_id,
                now - 86400 * 3,
                now - 86400 * 3,
            ),
        )
        e1 = int(cur.lastrowid)
        cur2 = conn.execute(
            """INSERT INTO notebook_entries (
                origin_ref, question_id, question, correct_answer, explanation, question_type,
                material_id, material_title, section_title, knowledge_point_id, created_at, updated_at
            ) VALUES ('test:e2', 'q_e2', ?, ?, ?, 'fill_in_blank', ?, 'Calculus Notes', 'p.2 Power Rule', 'Power Rule', ?, ?)""",
            (
                "Compute the derivative d/dx of x^2.",
                "2*x",
                "Bring down exponent 2.",
                material_id,
                now - 86400 * 3,
                now - 86400 * 3,
            ),
        )
        e2 = int(cur2.lastrowid)
        # e1 has short stability (4 days, reviewed 1 day ago): today R ~ 0.94 (mastered!),
        # but 21 days from now R(t_exam) << 0.78 (critical!).
        # e2 has strong stability (90 days, reviewed 1 day ago): safe both today and on exam day!
        conn.execute(
            """INSERT OR REPLACE INTO practice_review_state (
                entry_id, first_wrong_at, due_at, interval_days, ease, review_count, streak,
                lapses, is_mistake, version, stability, difficulty, last_review_at, suspended
            ) VALUES (?, ?, ?, 4.0, 2.5, 2, 2, 1, 1, 0, 4.0, 5.0, ?, 0)""",
            (e1, now - 86400 * 3, now + 86400 * 3, now - 86400 * 1),
        )
        conn.execute(
            """INSERT OR REPLACE INTO practice_review_state (
                entry_id, first_wrong_at, due_at, interval_days, ease, review_count, streak,
                lapses, is_mistake, version, stability, difficulty, last_review_at, suspended
            ) VALUES (?, ?, ?, 90.0, 2.6, 5, 5, 0, 0, 0, 90.0, 3.5, ?, 0)""",
            (e2, now - 86400 * 3, now + 86400 * 89, now - 86400 * 1),
        )
        conn.commit()
    return e1, e2


def test_r6_med02_low02_low04_low05_and_bug31_to_bug35_invariants(tmp_path: Path) -> None:
    """R6-MED-02, R6-LOW-02..05 & Holdout root-cause invariants BUG-31..BUG-35."""
    import zipfile

    from deeptutor.services.practice.ecosystem_sync import (
        _scan_obsidian_vault_cards,
        parse_bibtex_entries,
        sync_to_obsidian_vault,
    )
    from deeptutor.utils.archive_extractor import safe_extract_zip
    from deeptutor.utils.file_types import FileTypeRouter

    # R6-MED-02: Obsidian write-back uses Lucern/ directory & lucern/* tags, skips Lucern/ & legacy TARN/ on import
    db_path = tmp_path / "obs_practice.sqlite3"
    _seed_practice_db(db_path, "mat_obs")
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "TARN").mkdir()
    (vault / "TARN" / "legacy.md").write_text("Legacy question? :: Old answer", encoding="utf-8")
    (vault / "MyStudyNote.md").write_text(
        "What is a vector space basis? :: Linearly independent spanning set.", encoding="utf-8"
    )
    res = sync_to_obsidian_vault(db_path, vault_path=str(vault), scope="all")
    assert any("Lucern" in f and "TARN" not in f for f in res["written_files"])
    written_md = (vault / res["written_files"][0]).read_text(encoding="utf-8")
    assert "lucern/mistakes" in written_md and "tarn/mistakes" not in written_md
    summary, to_upsert = _scan_obsidian_vault_cards(db_path, str(vault))
    assert summary["files_scanned"] == 1
    assert len(to_upsert) == 1
    assert "basis" in to_upsert[0]["question"]

    # R6-LOW-02/03: Secondary brand & retired gamification asset purge
    assert not (DT_SRC / "web/public/assets/gamification").exists()
    for rel, banned in (
        ("deeptutor/services/practice/study_packs.py", ("My TARN Study Pack", "tarn-pack")),
        ("deeptutor/services/practice/stage3_sandbox.py", ("林屿", "苏禾", "Vesper")),
        ("deeptutor/services/practice/pocket_capture.j2", ("Invalid TARN sync snapshot",)),
    ):
        src = (DT_SRC / rel).read_text(encoding="utf-8")
        for tok in banned:
            assert tok not in src, f"Stale token {tok!r} in {rel}"

    # R6-LOW-04: Global X-Content-Type-Options: nosniff on FastAPI & Next.js
    assert 'setdefault("X-Content-Type-Options", "nosniff")' in (
        DT_SRC / "deeptutor/api/main.py"
    ).read_text(encoding="utf-8")
    next_cfg = (DT_SRC / "web/next.config.js").read_text(encoding="utf-8")
    assert "X-Content-Type-Options" in next_cfg and "nosniff" in next_cfg

    # R6-LOW-05: Zip Slip traversal entries rejected & skipped
    zpath = tmp_path / "slip.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("../../evil.txt", b"bad")
        zf.writestr("..\\..\\win_evil.txt", b"bad")
        zf.writestr("safe/good.txt", b"ok")
    out_dir = tmp_path / "unzipped"
    zres = safe_extract_zip(zpath, out_dir, allowed_extensions={".txt"})
    assert [p.name for p in zres.extracted] == ["good.txt"]
    zskipped = {k.replace("\\", "/"): v for k, v in zres.skipped}
    assert zskipped["../../evil.txt"] == "path traversal rejected"
    assert zskipped["../../win_evil.txt"] == "path traversal rejected"

    # BUG-31: UTF-16LE/BE BOM decoding
    sample_zh = "微积分极限笔记 UTF-16 测试"
    assert FileTypeRouter.decode_bytes(sample_zh.encode("utf-16")) == sample_zh
    assert FileTypeRouter.decode_bytes(b"\xfe\xff" + sample_zh.encode("utf-16-be")) == sample_zh

    # BUG-35: BibTeX `%` comments containing `@phdthesis` do not corrupt next entry_type
    bib = "% Comment mentioning @phdthesis example\n@phdthesis{smith2021,\n  title={Clean Thesis},\n  author={Alice Smith},\n  year={2021}\n}\n"
    parsed_bib = parse_bibtex_entries(bib)
    assert len(parsed_bib) == 1
    assert parsed_bib[0]["entry_type"] == "phdthesis"
    assert parsed_bib[0]["citekey"] == "smith2021"
