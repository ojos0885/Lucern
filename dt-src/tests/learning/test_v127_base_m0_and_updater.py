"""Regression tests for v1.2.7 base fixes:
- P0-C: Act 1 M0 cross-subject isolation (even with active subject attempts and stale persisted
  daily plans) + uninstalled atlas pack knowledge-map M0 exclusion (preserving order=0 custom modules).
- Desktop updater hardening: expired downloads pruning + ENOSPC/EACCES wire error mapping.
"""

from __future__ import annotations

from datetime import date
import errno
import json
from pathlib import Path
import sqlite3

import pytest

from deeptutor.api.routers.mastery_path import build_knowledge_map_for_path
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.models import (
    DetourFrame,
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    QuizAttempt,
)
from deeptutor.learning.pacing import derive_kst_frontier_from_progress
from deeptutor.learning.session_director import get_or_create_today_plan
from deeptutor.learning.storage import LearningStore
from deeptutor.services.app_update import (
    DesktopInstallerUpdater,
    _prune_expired_update_downloads,
)


def _make_u_calc_progress_with_attempts(book_id: str = "stem_u_calc_v127") -> LearningProgress:
    return LearningProgress(
        book_id=book_id,
        name="大学微积分/高等数学",
        atlas_subject_id="u_calc",
        placement_completed=True,
        modules=[
            LearningModule(
                id="u_calc.m0",
                name="M0：地基快补（前置补齐）",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="h_math.u01.t06.s2",
                        atlas_kc_id="h_math.u01.t06.s2",
                        subject_id="h_math",
                        name="作差法配方/因式分解比较两代数式大小标准流程",
                        type=KnowledgeType.PROCEDURE,
                        module_id="u_calc.m0",
                    ),
                ],
            ),
            LearningModule(
                id="u_calc.u01",
                name="第 1 章 函数、极限与连续",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="u_calc.u01.t01.s1",
                        atlas_kc_id="u_calc.u01.t01.s1",
                        subject_id="u_calc",
                        name="函数定义域与复合函数分解",
                        type=KnowledgeType.CONCEPT,
                        module_id="u_calc.u01",
                    ),
                    KnowledgePoint(
                        id="u_calc.u01.t02.s1",
                        atlas_kc_id="u_calc.u01.t02.s1",
                        subject_id="u_calc",
                        name="数列极限与函数极限",
                        type=KnowledgeType.CONCEPT,
                        module_id="u_calc.u01",
                    ),
                ],
            ),
        ],
        quiz_attempts=[
            QuizAttempt(
                question_id="q-u-calc-1",
                knowledge_point_id="u_calc.u01.t01.s1",
                module_id="u_calc.u01",
                is_correct=True,
                mastery_estimate=0.82,
            ),
        ],
    )


def test_u_calc_with_attempts_excludes_untouched_h_math_m0_from_act1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    prog = _make_u_calc_progress_with_attempts()

    kst = derive_kst_frontier_from_progress(prog, registry=AtlasRegistry())
    assert kst.m0_foundation_gaps == []

    store = LearningStore(root=tmp_path / "learning")
    store.save(prog)
    plan = get_or_create_today_plan(
        prog.book_id,
        learning_store=store,
        today=date(2026, 12, 15),
        now=1_800_100_000.0,
    )
    assert plan is not None
    assert plan["items"]
    assert all(not item["kc_id"].startswith("h_math.") for item in plan["items"])
    assert all("作差法" not in str(item.get("title_zh") or "") for item in plan["items"])


def test_stale_persisted_planned_session_with_cross_subject_m0_regenerates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    prog = _make_u_calc_progress_with_attempts(book_id="stem_u_calc_stale")
    store = LearningStore(root=tmp_path / "learning")
    store.save(prog)

    today = date(2026, 12, 15)
    # First create a clean plan so the SQLite table exists, then poison its Act 1 with a
    # legacy v1.2.5/v1.2.6 cross-subject h_math m0_warmup item.
    initial = get_or_create_today_plan(
        prog.book_id,
        learning_store=store,
        today=today,
        now=1_800_100_000.0,
    )
    assert initial is not None
    db_path = store.db_path
    assert db_path.is_file()

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT director_session_id, plan_json FROM director_daily_sessions WHERE path_id = ?",
            (prog.book_id,),
        ).fetchone()
        assert row is not None
        dsid, raw_plan = row[0], json.loads(row[1])
        raw_plan["status"] = "planned"
        raw_plan["items"] = [
            {
                "item_id": "item_stale_m0",
                "item_kind": "m0_warmup",
                "kc_id": "h_math.u01.t06.s2",
                "title_zh": "作差法配方/因式分解比较两代数式大小标准流程",
                "est_minutes": 6,
                "status": "pending",
            },
            *list(raw_plan.get("items") or []),
        ]
        conn.execute(
            "UPDATE director_daily_sessions SET plan_json = ?, status = 'planned' WHERE director_session_id = ?",
            (json.dumps(raw_plan, ensure_ascii=False), dsid),
        )
        conn.commit()

    refreshed = get_or_create_today_plan(
        prog.book_id,
        learning_store=store,
        today=today,
        now=1_800_100_060.0,
    )
    assert refreshed is not None
    assert refreshed["items"]
    assert all(not item["kc_id"].startswith("h_math.") for item in refreshed["items"])
    assert all("作差法" not in str(item.get("title_zh") or "") for item in refreshed["items"])


def test_explicit_detour_stack_cross_subject_m0_is_honored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    prog = _make_u_calc_progress_with_attempts(book_id="stem_u_calc_detour")
    prog.detour_stack.append(
        DetourFrame(
            detour_id="det-1",
            target_atlas_kc_id="h_math.u01.t06.s2",
            target_name_zh="作差法比较大小",
            parent_kp_id="u_calc.u01.t01.s1",
            depth=1,
        )
    )
    kst = derive_kst_frontier_from_progress(prog, registry=AtlasRegistry())
    assert "h_math.u01.t06.s2" in kst.m0_foundation_gaps


def test_uninstalled_h_chem_knowledge_map_excludes_m0_and_keeps_custom_order0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learning")

    # Simulate uninstalled h_chem by returning None from registry lookup.
    class _UninstalledRegistryStub:
        def get_v2_plan(self, _subject_id: str):
            return None

        def get_subject_or_none(self, _subject_id: str):
            return None

    monkeypatch.setattr(
        "deeptutor.learning.atlas.loader.get_atlas_registry",
        lambda: _UninstalledRegistryStub(),
    )

    h_chem_prog = LearningProgress(
        book_id="stem_h_chem_uninstalled",
        name="高中化学",
        atlas_subject_id="h_chem",
        modules=[
            LearningModule(
                id="h_chem.m0",
                name="M0：地基快补（前置补齐）",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="h_math.u01.t06.s2",
                        atlas_kc_id="h_math.u01.t06.s2",
                        subject_id="h_math",
                        name="作差法比较大小",
                        type=KnowledgeType.PROCEDURE,
                        module_id="h_chem.m0",
                    ),
                ],
            ),
            LearningModule(
                id="h_chem.u01",
                name="第 1 单元 物质的量与化学计量",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="h_chem.u01.t01.s1",
                        atlas_kc_id="h_chem.u01.t01.s1",
                        subject_id="h_chem",
                        name="物质的量与摩尔质量",
                        type=KnowledgeType.CONCEPT,
                        module_id="h_chem.u01",
                    ),
                ],
            ),
        ],
    )
    store.save(h_chem_prog)
    kmap = build_knowledge_map_for_path(h_chem_prog.book_id, learning_store=store)
    units = kmap["units"]
    assert isinstance(units, list) and len(units) == 1
    assert units[0]["unit_id"] == "h_chem.u01"
    assert "M0" not in str(units[0]["name_zh"])

    # Custom PDF path whose first legitimate chapter happens to have order=0 MUST NOT be dropped.
    custom_prog = LearningProgress(
        book_id="custom_pdf_order0",
        name="自传讲义",
        modules=[
            LearningModule(
                id="mod_ch1",
                name="第 1 章 向量空间",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_ch1_1",
                        name="线性相关性",
                        type=KnowledgeType.CONCEPT,
                        module_id="mod_ch1",
                    )
                ],
            ),
            LearningModule(
                id="mod_ch2",
                name="第 2 章 特征值",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_ch2_1",
                        name="特征多项式",
                        type=KnowledgeType.CONCEPT,
                        module_id="mod_ch2",
                    )
                ],
            ),
        ],
    )
    store.save(custom_prog)
    custom_map = build_knowledge_map_for_path(custom_prog.book_id, learning_store=store)
    custom_units = custom_map["units"]
    assert isinstance(custom_units, list) and len(custom_units) == 2
    assert custom_units[0]["unit_id"] == "mod_ch1"


def test_prune_expired_update_downloads_and_enospc_error_mapping(tmp_path: Path) -> None:
    # Seed expired v1.0.1 / v1.2.5 artifacts plus active v1.2.7, in-flight .part, handoff, and unrelated file.
    expired = [
        "Lucern-Windows-v1.0.1-Setup.exe",
        "open-deeptutor-core-1.2.5-win32-x64.tar.gz",
        "Lucern-Runtime-v1.2.5-win32-x64.manifest.json",
    ]
    preserved = [
        "open-deeptutor-core-1.2.7-win32-x64.tar.gz",
        "Lucern-Runtime-v1.2.7-win32-x64.manifest.json",
        "open-deeptutor-core-1.2.7-win32-x64.tar.gz.part",
        "installer-handoff.json",
        "notes.txt",
    ]
    for name in expired + preserved:
        (tmp_path / name).write_bytes(b"payload")

    removed = _prune_expired_update_downloads(
        tmp_path,
        keep_names={
            "open-deeptutor-core-1.2.7-win32-x64.tar.gz",
            "Lucern-Runtime-v1.2.7-win32-x64.manifest.json",
        },
    )
    assert set(removed) == set(expired)
    for name in expired:
        assert not (tmp_path / name).exists()
    for name in preserved:
        assert (tmp_path / name).is_file()

    updater = DesktopInstallerUpdater(download_dir=tmp_path)
    failed_enospc = updater._fail(OSError(errno.ENOSPC, "No space left on device"))
    assert failed_enospc.status == "failed"
    assert failed_enospc.error == "privateUpdates.diskOrPermission"

    failed_perm = updater._fail(PermissionError(errno.EACCES, "Permission denied"))
    assert failed_perm.error == "privateUpdates.diskOrPermission"
