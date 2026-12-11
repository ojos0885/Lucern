from __future__ import annotations

from pathlib import Path
import sqlite3

from deeptutor.reading.export_audit import audit_cowriter_docx_pre_export
from deeptutor.reading.refresh import diff_live_document_and_flag_stale_cards
from deeptutor.reading.video_subtitles import repair_subtitles_with_textbook_hotwords


def test_academic_export_subtitle_repair_and_stale_cards(tmp_path: Path) -> None:
    db = tmp_path / "wave3.db"
    # SYN-19: Co-Writer OMML .docx pre-export dual healthcheck
    cw = audit_cowriter_docx_pre_export(
        "By Bayes theorem $$P(A|B) = \\frac{P(B|A)P(A)}{P(B)}$$ [p.42] and inline $E[X] = \\mu$.",
    )
    assert cw["formula_check"]["total_formulas"] == 2
    assert cw["formula_check"]["native_omml_ok"] == 2
    assert 42 in cw["citation_check"]["cited_pages"]

    # SYN-28: Textbook hotwords -> deterministic subtitle ASR repair
    sub_res = repair_subtitles_with_textbook_hotwords(
        [
            {"start_sec": 62, "end_sec": 66, "text": "这里用贝叶思公式计算马尔科夫链"},
            {"start_sec": 120, "end_sec": 125, "text": "Compute gradient decent on the Hessian"},
        ],
        textbook_headings=["贝叶斯公式", "马尔可夫链", "Gradient Descent"],
    )
    assert sub_res["correction_count"] >= 3
    assert "贝叶斯" in sub_res["repaired_cues"][0]["repaired_text"]
    assert "gradient descent" in sub_res["repaired_cues"][1]["repaired_text"].lower()
    # SYN-23: Live legal-statute Diff -> auto-flag stale FSRS cards
    with sqlite3.connect(db) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS notebook_entries(
                id INTEGER PRIMARY KEY, question TEXT, correct_answer TEXT, explanation TEXT,
                material_id TEXT, material_title TEXT, knowledge_point_id TEXT
            )"""
        )
        conn.execute(
            "INSERT INTO notebook_entries VALUES (901, '增值税小规模纳税人征收率是多少？', '3%', '依据现行暂行条例征收率3%', 'law_vat_2025', '税法', 'kc_vat')"
        )
    diff_res = diff_live_document_and_flag_stale_cards(
        db,
        material_id="law_vat_2025",
        old_text="增值税小规模纳税人征收率为 3%。",
        new_text="增值税小规模纳税人减按 1% 征收率征收。",
    )
    assert diff_res["has_changes"] is True
    assert 901 in diff_res["flagged_entry_ids"]
