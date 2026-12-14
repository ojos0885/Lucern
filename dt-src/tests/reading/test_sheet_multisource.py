"""Tests for multi-source authority fusion (textbook > slides > mistakes > notes) & ACL."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time

from jsonschema import Draft202012Validator
import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.knowledge_sheet_extractor import apply_gate2_provenance, run_stage0_precheck
from deeptutor.reading.models import Annotation, OutlineEntry, TextQuoteSelector
from deeptutor.reading.sheet_multisource import AUTHORITY_WEIGHTS, fuse_multisource_deck
from deeptutor.services.path_service import PathService
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"


def _setup_multisource_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)

    catalog = ReadingCatalogStore()
    store = ReadingStore(catalog.root)

    # Primary textbook: 2 units
    tb_mid = "rm_a1b2c3d4e501"
    catalog.upsert_material(
        content_id="a1b2c3d4e5010001",
        material_id=tb_mid,
        filename="textbook.txt",
        title="高中物理力学教材",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store.ingest_units(
        tb_mid,
        filename="textbook.txt",
        units=[
            "匀速直线运动：物体沿直线运动且任意相等时间内位移相等，公式 s = v0 t。",
            "匀变速直线运动：加速度 a 恒定，速度公式 v = v0 + a t。",
        ],
        unit="page",
        title="高中物理力学教材",
        outline=[OutlineEntry(locator=1, title="直线运动", level=1)],
    )

    # Extra slides: 5 units (> textbook's 2 units, tests Gate 2 source_unit_count fix!)
    slides_mid = "rm_a1b2c3d4e502"
    catalog.upsert_material(
        content_id="a1b2c3d4e5020002",
        material_id=slides_mid,
        filename="lecture_slides.txt",
        title="课堂讲义PPT",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store.ingest_units(
        slides_mid,
        filename="lecture_slides.txt",
        units=[
            "第1页 课程导言",
            "第2页 课堂目录",
            "第3页 匀变速直线运动\n高频必考推论：中间时刻瞬时速度等于平均速度",
            "第4页 匀速直线运动\n重点提示：x-t 图像斜率代表速度",
            "第5页 总结与作业",
        ],
        unit="slide",
        title="课堂讲义PPT",
    )

    # Extra notes material + user annotation on textbook
    notes_mid = "rm_a1b2c3d4e503"
    catalog.upsert_material(
        content_id="a1b2c3d4e5030003",
        material_id=notes_mid,
        filename="my_notes.txt",
        title="个人复习笔记",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store.ingest_units(
        notes_mid,
        filename="my_notes.txt",
        units=["匀变速直线运动刹车陷阱：务必先求停下时间 t_stop = v0 / |a|。"],
        unit="section",
        title="个人复习笔记",
    )
    store.save_annotation(
        tb_mid,
        Annotation(
            annotation_id="ann_001",
            locator=1,
            quote="任意相等时间内位移相等",
            note="匀速直线运动必须强调任意相等时间",
            selectors=(TextQuoteSelector(exact="任意相等时间内位移相等"),),
        ),
    )

    # Seed SQLite mistake entry for tb_mid on locator=2 ("匀变速直线运动")
    db_path = Path(get_sqlite_session_store().db_path)
    now = time.time()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO notebook_entries (
                id, origin_type, origin_ref, question_id, material_id, section_id,
                section_title, knowledge_point_id, question, correct_answer, explanation,
                is_correct, question_type, created_at, updated_at
            ) VALUES (
                42, 'reading', 'ref42', 'q42', ?, 'p.2',
                '匀变速直线运动', '匀变速直线运动',
                '初速 10 m/s 刹车加速度 -2 m/s^2，求 6 s 内位移：s = 10*5 - 0.5*2*25 = 25 m',
                '25 m',
                '先算 t_stop = 10/2 = 5 s，再用前 5 s 位移',
                0, 'short_answer', ?, ?
            )
            """,
            (tb_mid, now, now),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state (
                entry_id, stability, last_review_at, first_wrong_at, due_at, lapses, is_mistake, suspended
            ) VALUES (42, 1.5, ?, ?, ?, 2, 1, 0)
            """,
            (now - 3600, now - 3600, now - 60),
        )
        conn.commit()

    return store, db_path, tb_mid, slides_mid, notes_mid


def test_authority_weights_and_multisource_fusion_with_gate2_unit_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (
        AUTHORITY_WEIGHTS["textbook"]
        > AUTHORITY_WEIGHTS["slides"]
        > AUTHORITY_WEIGHTS["mistakes"]
        > AUTHORITY_WEIGHTS["notes"]
    )
    store, db_path, tb_mid, slides_mid, notes_mid = _setup_multisource_env(tmp_path, monkeypatch)

    try:
        deck = {
            "schemaVersion": "1.0.0",
            "deckId": "ksd_multi_01",
            "title": "高中物理力学教材",
            "subjectId": "h_phys",
            "language": "zh",
            "aiBaseRev": 1,
            "materialRevision": 1,
            "sources": [{"materialId": tb_mid, "role": "textbook", "unitCount": 2}],
            "atlasOverviewPageId": None,
            "pages": [
                {
                    "pageId": "pg_multi",
                    "pageOrder": 0,
                    "title": "直线运动",
                    "primaryArchetype": "brace_taxonomy",
                    "aspectTarget": "a4_landscape",
                    "pageSpan": [1, 2],
                    "nodes": [
                        {
                            "id": "ks_m_r_0",
                            "parentId": None,
                            "orderIndex": 0,
                            "tier": "root",
                            "zoomLevel": "L1",
                            "title": "直线运动",
                        },
                        {
                            "id": "ks_m_c_unif",
                            "parentId": "ks_m_r_0",
                            "orderIndex": 0,
                            "tier": "concept",
                            "zoomLevel": "L1",
                            "title": "匀速直线运动",
                            "formulas": [{"id": "f1", "latex": "s = v_0 t", "isCoreLaw": True}],
                            "sourceAnchors": [
                                {
                                    "materialId": tb_mid,
                                    "locator": 1,
                                    "quote": "任意相等时间内位移相等",
                                    "groundingType": "verbatim_source",
                                }
                            ],
                        },
                        {
                            "id": "ks_m_c_accel",
                            "parentId": "ks_m_r_0",
                            "orderIndex": 1,
                            "tier": "concept",
                            "zoomLevel": "L1",
                            "title": "匀变速直线运动",
                            "formulas": [{"id": "f2", "latex": "v = v_0 + a t", "isCoreLaw": True}],
                            "microExample": {
                                "title": "通用例题",
                                "stem": "通用 AI 例题将被错题优先替换",
                                "solutionSteps": ["步骤一"],
                                "fromMistakeEntryId": None,
                            },
                            "sourceAnchors": [
                                {
                                    "materialId": tb_mid,
                                    "locator": 2,
                                    "quote": "加速度 a 恒定",
                                    "groundingType": "verbatim_source",
                                }
                            ],
                        },
                    ],
                    "edges": [
                        {"id": "e1", "source": "ks_m_r_0", "target": "ks_m_c_unif", "kind": "brace_child"},
                        {"id": "e2", "source": "ks_m_r_0", "target": "ks_m_c_accel", "kind": "brace_child"},
                    ],
                }
            ],
            "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
        }

        fuse_multisource_deck(
            store,
            tb_mid,
            deck,
            db_path=db_path,
            extra_sources=[
                {"material_id": slides_mid, "role": "slides"},
                {"material_id": notes_mid, "role": "notes"},
            ],
            language="zh",
        )

        # Verify deck.sources authority records
        roles = {s["role"]: s for s in deck["sources"]}
        assert roles["textbook"]["authorityWeight"] == 1.0
        assert roles["slides"]["authorityWeight"] == 0.8
        assert roles["slides"]["unitCount"] == 5
        assert roles["mistakes"]["authorityWeight"] == 0.75
        assert roles["notes"]["authorityWeight"] == 0.6

        nodes = {n["id"]: n for n in deck["pages"][0]["nodes"]}
        unif = nodes["ks_m_c_unif"]
        accel = nodes["ks_m_c_accel"]

        # Slides injected classroom_emphasis / high_freq + corollaries without overwriting textbook title/formulas
        assert unif["title"] == "匀速直线运动"
        assert unif["formulas"][0]["latex"] == "s = v_0 t"
        assert "classroom_emphasis" in (accel.get("examTags") or [])
        assert "high_freq" in (accel.get("examTags") or [])
        assert any("中间时刻瞬时速度" in c for c in (accel.get("slots") or {}).get("corollaries") or [])

        # Mistakes replaced generic microExample and populated pinnedMistakeIds + mistake_record anchor
        assert 42 in (accel.get("pinnedMistakeIds") or [])
        assert accel["microExample"]["fromMistakeEntryId"] == 42
        assert "刹车" in accel["microExample"]["stem"]
        assert any(a["groundingType"] == "mistake_record" for a in accel["sourceAnchors"])

        # Notes attached user_note anchors
        assert any(a["groundingType"] == "user_note" for a in accel["sourceAnchors"])
        assert any(a["groundingType"] == "user_note" for a in unif["sourceAnchors"])

        # Gate 2 provenance MUST NOT falsely downgrade slides anchors at locator=3,4 (> textbook unitCount=2)
        stage0 = run_stage0_precheck(store, tb_mid)
        prov = apply_gate2_provenance(deck, stage0, store)
        slides_anchors = [
            a
            for n in (unif, accel)
            for a in n["sourceAnchors"]
            if a.get("materialId") == slides_mid
        ]
        assert slides_anchors
        assert all(a["groundingType"] == "verbatim_source" for a in slides_anchors)
        assert prov["downgradedToSynthesisCount"] == 0

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        errors = list(Draft202012Validator(schema).iter_errors(deck))
        assert not errors, f"Multi-source deck failed schema validation: {errors}"
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


def test_multisource_enforces_acl_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, db_path, tb_mid, slides_mid, _ = _setup_multisource_env(tmp_path, monkeypatch)
    try:
        from deeptutor.reading import sheet_multisource as sm

        def deny_extra(mid: str, *, upload: bool = False) -> None:
            if mid == slides_mid:
                raise PermissionError("slides material is not assigned")

        monkeypatch.setattr(sm, "assert_learning_material", deny_extra)
        with pytest.raises(PermissionError, match="not assigned"):
            fuse_multisource_deck(
                store,
                tb_mid,
                {"pages": [], "sources": []},
                db_path=db_path,
                extra_sources=[{"material_id": slides_mid, "role": "slides"}],
            )
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


def test_multisource_preserves_existing_mistake_link_and_caps_16_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, db_path, tb_mid, slides_mid, _ = _setup_multisource_env(tmp_path, monkeypatch)
    try:
        from deeptutor.reading import ReadingCatalogStore

        catalog = ReadingCatalogStore()
        extras = [{"material_id": slides_mid, "role": "slides"}]
        for i in range(18):
            emid = f"rm_e000000000{i:02d}"
            catalog.upsert_material(
                content_id=f"e{i:02d}" + "0" * 13,
                material_id=emid,
                filename=f"ex{i}.txt",
                title=f"补充{i}",
                source_kind=SourceKind.FILE,
                status="ready",
            )
            store.ingest_units(emid, filename=f"ex{i}.txt", units=[f"匀变速直线运动提示 {i}"], unit="slide", title=f"补充{i}")
            extras.append({"material_id": emid, "role": "notes"})

        deck = {
            "schemaVersion": "1.0.0",
            "deckId": "ksd_multi_cap_01",
            "title": "高中物理力学教材",
            "subjectId": "h_phys",
            "language": "zh",
            "sources": [{"materialId": tb_mid, "role": "textbook", "unitCount": 2}],
            "atlasOverviewPageId": None,
            "pages": [
                {
                    "pageId": "pg_cap",
                    "pageOrder": 0,
                    "title": "直线运动",
                    "primaryArchetype": "brace_taxonomy",
                    "aspectTarget": "a4_landscape",
                    "nodes": [
                        {"id": "r0", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "直线运动"},
                        {
                            "id": "n_linked",
                            "parentId": "r0",
                            "orderIndex": 0,
                            "tier": "concept",
                            "zoomLevel": "L1",
                            "title": "匀变速直线运动",
                            "microExample": {
                                "title": "已绑定错题",
                                "stem": "已有错题微例题不应被覆盖",
                                "solutionSteps": ["步骤一"],
                                "fromMistakeEntryId": 777,
                            },
                            "sourceAnchors": [
                                {"materialId": tb_mid, "locator": 2, "quote": "加速度 a 恒定", "groundingType": "verbatim_source"}
                            ],
                        },
                    ],
                    "edges": [],
                }
            ],
            "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
        }

        fuse_multisource_deck(store, tb_mid, deck, db_path=db_path, extra_sources=extras, language="zh")
        assert len(deck["sources"]) == 16
        n_linked = next(n for n in deck["pages"][0]["nodes"] if n["id"] == "n_linked")
        assert n_linked["microExample"]["fromMistakeEntryId"] == 777
        assert 42 in (n_linked.get("pinnedMistakeIds") or [])

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        errors = list(Draft202012Validator(schema).iter_errors(deck))
        assert not errors, f"Capped multi-source deck failed schema check: {errors}"
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()
