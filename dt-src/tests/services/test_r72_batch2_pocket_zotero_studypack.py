"""R72 Batch 2 Tests: Pocket HTTP Audio Capture, Zotero Auto-Detect & Study Pack Real Mastery Path."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest


def test_paired_pocket_capture_uses_the_session_language():
    from deeptutor.services.practice.pocket_server import _mobile_companion_html

    for zh, lang in ((False, "en"), (True, "zh")):
        page = _mobile_companion_html(zh=zh)
        assert f'<html lang="{lang}">' in page
        assert 'data-en="Send to desktop"' in page
        assert 'data-zh="传到电脑"' in page


def test_detect_local_zotero_databases_finds_standard_sqlite(tmp_path: Path):
    from deeptutor.services.practice.ecosystem_sync import detect_local_zotero_databases

    zdir = tmp_path / "Zotero"
    zdir.mkdir(parents=True)
    db_file = zdir / "zotero.sqlite"
    db_file.write_bytes(b"SQLite format 3\x00")

    res = detect_local_zotero_databases(home_dir=tmp_path)
    assert res["found"] is True
    assert Path(res["path"]).resolve() == db_file.resolve()
    assert len(res["candidates"]) >= 1

    empty = detect_local_zotero_databases(home_dir=tmp_path / "empty_home")
    assert empty["found"] is False
    assert empty["path"] == ""


def test_study_pack_import_wires_kc_registry_mastery_path_and_optional_quota(tmp_path: Path):
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.practice.study_packs import OFFICIAL_STUDY_PACKS, import_study_pack

    db_path = tmp_path / "sessions.db"
    state_dir = tmp_path / "study_packs"
    learning_dir = tmp_path / "learning"
    lstore = LearningStore(root=learning_dir)

    pack = OFFICIAL_STUDY_PACKS["stem_math_linalg"]

    # 1. Default (apply_daily_quota=False): must NOT call save_study_target
    with patch("deeptutor.services.practice.scheduler.save_study_target") as mock_save_target:
        res1 = asyncio.run(
            import_study_pack(
                pack,
                db_path=db_path,
                state_dir=state_dir,
                apply_daily_quota=False,
                learning_store=lstore,
            )
        )
        mock_save_target.assert_not_called()

    assert res1["kc_registered_count"] == 5
    assert res1["mastery_path_id"] == "pack_stem_math_linalg"
    assert res1["mastery_href"] == "/learning/mastery/pack_stem_math_linalg"
    assert res1["daily_quota_applied"] is None
    assert res1["recommended_new_cards_per_day"] == 15

    # Verify SQLite kc_registry rows actually exist
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT kc_id, label, source_path_id FROM kc_registry").fetchall()
    kc_ids = {r[0] for r in rows}
    assert {"math.limits.epsilon", "math.calc.ftc", "math.linalg.eigen"}.issubset(kc_ids)

    # Verify real Mastery Path exists in LearningStore with prerequisites
    prog = lstore.load("pack_stem_math_linalg")
    assert prog is not None
    assert prog.name == pack["title"]
    kps = {kp.id: kp for mod in prog.modules for kp in mod.knowledge_points}
    assert "math.linalg.eigen" in kps
    assert kps["math.linalg.eigen"].prerequisite_ids == ["math.linalg.rank"]

    # 2. Opt-in (apply_daily_quota=True): applies sprint_template.new_cards_per_day
    with patch("deeptutor.services.practice.scheduler.save_study_target") as mock_save_target:
        res2 = asyncio.run(
            import_study_pack(
                pack,
                db_path=db_path,
                state_dir=state_dir,
                apply_daily_quota=True,
                learning_store=lstore,
            )
        )
        mock_save_target.assert_called_once_with(new_cards_per_day=15)
    assert res2["daily_quota_applied"] == 15
