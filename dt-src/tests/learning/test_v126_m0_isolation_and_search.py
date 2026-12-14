"""Regression tests for v1.2.6 P0-4 (cross-subject M0 isolation) & P1-7b (bilingual PDF search)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.learning.pacing import derive_kst_frontier_from_progress
from deeptutor.learning.policy import next_objective
from deeptutor.learning.session_director import get_or_create_today_plan
from deeptutor.learning.stem_placement import (
    get_m0_legal_anchor_kc_ids,
    materialize_placement_progress,
    start_placement_session,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.reading.store import MaterialManifest
from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import (
    generate_exam_cheatsheet,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_u_calc_fast_start_never_recommends_h_math_m0_as_next_or_act1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    reg = AtlasRegistry()
    session, _ = start_placement_session(
        "u_calc",
        registry=reg,
        zero_base_fast_start=True,
        store_dir=tmp_path / "plc",
    )
    prog = materialize_placement_progress(
        session,
        book_id="stem_u_calc_v126",
        registry=reg,
        zero_base_fast_start=True,
    )

    # 1. Mastery detail "下一个" MUST be a u_calc KP, never cross-subject h_math M0
    nxt = next_objective(prog)
    assert nxt.knowledge_point_id is not None
    assert nxt.knowledge_point_id.startswith("u_calc."), (
        f"Expected u_calc objective, got {nxt.knowledge_point_id!r} ({nxt.knowledge_point_name!r})"
    )
    assert "作差法" not in (nxt.knowledge_point_name or "")

    # 2. Curated u_calc M0 6-pack anchors MUST be prioritized ahead of h_math.u01.t01.s1
    m0_mod = next((m for m in prog.modules if m.id.endswith(".m0")), None)
    assert m0_mod is not None
    m0_ids = [kp.atlas_kc_id or kp.id for kp in m0_mod.knowledge_points]
    curated = get_m0_legal_anchor_kc_ids("u_calc", registry=reg)
    curated_hits = [aid for aid in curated if aid in m0_ids]
    assert len(curated_hits) >= 3
    assert set(m0_ids[: len(curated_hits)]) == set(curated_hits)
    assert "h_math.u01.t01.s1" not in m0_ids

    # 3. Untouched zero-base fast-start path MUST NOT emit un-diagnosed h_math M0 gaps in Act 1
    kst = derive_kst_frontier_from_progress(prog, registry=reg)
    assert kst.m0_foundation_gaps == []

    store = LearningStore(root=tmp_path / "learning")
    store.save(prog)
    plan = get_or_create_today_plan(
        prog.book_id,
        learning_store=store,
        today=date(2026, 12, 14),
        now=1_800_000_000.0,
    )
    assert plan is not None
    assert plan["items"]
    assert all(not item["kc_id"].startswith("h_math.") for item in plan["items"])
    assert all("作差法" not in str(item.get("title_zh") or "") for item in plan["items"])


@pytest.mark.asyncio
async def test_exam_cheatsheet_excludes_m0_and_cross_subject_kps_for_u_calc_and_h_chem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learning")
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda: store)

    # Seed u_calc path with polluted h_math M0 module (matching real v1.2.5 paths on disk)
    u_calc_prog = LearningProgress(
        book_id="stem_u_calc_cs",
        name="大学微积分/高等数学",
        atlas_subject_id="u_calc",
        modules=[
            LearningModule(
                id="u_calc.m0",
                name="M0：地基快补（前置补齐）",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="h_math.u01.t01.s1",
                        atlas_kc_id="h_math.u01.t01.s1",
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
                        name="函数概念、定义域与复合/反函数性质",
                        type=KnowledgeType.CONCEPT,
                        module_id="u_calc.u01",
                    ),
                ],
            ),
        ],
    )
    h_chem_prog = LearningProgress(
        book_id="stem_h_chem_cs",
        name="高中化学",
        atlas_subject_id="h_chem",
        modules=[
            LearningModule(
                id="h_chem.m0",
                name="M0：地基快补（前置补齐）",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="h_math.u01.t04.s1",
                        atlas_kc_id="h_math.u01.t04.s1",
                        subject_id="h_math",
                        name="“三个二次”关系与含参一元二次不等式",
                        type=KnowledgeType.CONCEPT,
                        module_id="h_chem.m0",
                    ),
                    KnowledgePoint(
                        id="h_math.u03.t03.s1",
                        atlas_kc_id="h_math.u03.t03.s1",
                        subject_id="h_math",
                        name="对数定义、指对互化与运算性质",
                        type=KnowledgeType.CONCEPT,
                        module_id="h_chem.m0",
                    ),
                ],
            ),
            LearningModule(
                id="h_chem.u02",
                name="物质的量与化学计量",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="h_chem.u02.t06.s1",
                        atlas_kc_id="h_chem.u02.t06.s1",
                        subject_id="h_chem",
                        name="物质的量 n、摩尔质量 M 与阿伏伽德罗常数换算",
                        type=KnowledgeType.PROCEDURE,
                        module_id="h_chem.u02",
                    ),
                ],
            ),
        ],
    )
    store.save(u_calc_prog)
    store.save(h_chem_prog)

    db_path = tmp_path / "cs.db"
    SQLiteSessionStore(db_path=db_path)

    calc_sheet = await generate_exam_cheatsheet(
        db_path, course_filter="u_calc", path_id="stem_u_calc_cs", language="zh"
    )
    assert "作差法" not in calc_sheet["markdown"]
    assert all(
        not item["kp_id"].startswith("h_math.")
        for item in calc_sheet["priority_kps"]
    )
    assert all(
        item["source_label"] == ""
        for item in calc_sheet["formulas_and_mistakes"]
    )

    chem_sheet = await generate_exam_cheatsheet(
        db_path, course_filter="h_chem", path_id="stem_h_chem_cs", language="zh"
    )
    assert "三个二次" not in chem_sheet["markdown"]
    assert "对数定义" not in chem_sheet["markdown"]
    assert all(
        not item["kp_id"].startswith("h_math.")
        for item in chem_sheet["priority_kps"]
    )


def test_bilingual_stem_pdf_search_finds_lagrange_for_chinese_query(tmp_path: Path) -> None:
    mat_id = "mat_calc_303"
    manifest = MaterialManifest(
        material_id=mat_id,
        title="高等数学复习讲义",
        filename="calc.pdf",
        unit="page",
        unit_count=3,
        revision="rev1",
    )
    pages = [
        (1, "定理 1.1 极限的唯一性\n这是第一章关于函数极限唯一性的普通定理。"),
        (2, "第 2 章 一元微分学概念与导数定义"),
        (
            3,
            "定理 2.7 Fermat、Rolle 与 Lagrange\n若 f 在闭区间连续且开区间可导。",
        ),
    ]

    class _StubReadingStore:
        def manifest(self, mid: str) -> MaterialManifest:
            assert mid == mat_id
            return manifest

        def iter_units(self, mid: str):
            assert mid == mat_id
            return iter(pages)

    index = ReadingFtsIndex(tmp_path / "reading_fts.sqlite3")
    # Even though page 1 contains the generic word "定理", searching "拉格朗日中值定理"
    # must prefer the bilingual "Lagrange" match on page 3 over unrelated "定理" pages.
    res_full = index.search_reading_material(_StubReadingStore(), mat_id, "拉格朗日中值定理", limit=10)
    assert res_full.hits, "Expected bilingual STEM fallback to locate English 'Lagrange' heading"
    assert res_full.hits[0].locator == 3
    assert "Lagrange" in res_full.hits[0].snippet
    assert res_full.mode == "terms"

    res_name = index.search_reading_material(_StubReadingStore(), mat_id, "拉格朗日", limit=10)
    assert res_name.hits
    assert res_name.hits[0].locator == 3
    assert res_name.mode == "terms"


@pytest.mark.asyncio
async def test_in_reader_ctrl_f_search_uses_bilingual_stem_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.api.routers import reading as reading_router

    mat_id = "mat_calc_ctrlf"
    manifest = MaterialManifest(
        material_id=mat_id,
        title="高等数学复习讲义",
        filename="calc.pdf",
        unit="page",
        unit_count=2,
        revision="rev1",
    )
    pages = [
        (1, "定理 1.1 极限的唯一性，这一页只有普通定理字样没有拉氏。"),
        (2, "定理 2.7 Fermat、Rolle 与 Lagrange 中值结构说明。"),
    ]

    class _StubStore:
        def manifest(self, mid: str) -> MaterialManifest:
            assert mid == mat_id
            return manifest

        def iter_units(self, mid: str):
            assert mid == mat_id
            return iter(pages)

    monkeypatch.setattr(reading_router, "assert_learning_material", lambda _mid: None)
    monkeypatch.setattr(reading_router, "_store", lambda: _StubStore())

    payload = await reading_router.search_single_material(mat_id, q="拉格朗日中值定理", limit=50)
    assert payload["total_hits"] == 1
    assert payload["hits"][0]["locator"] == 2
    assert payload["hits"][0]["match_text"] == "Lagrange"
