"""Comprehensive unit & integration tests for Lucern v1.4.0 Boost #7B backend deliverables.

Covers:
1. Rolling 7-snapshot SQLite Time Machine (hot backup, 8th-snapshot eviction, integrity guard,
   pre-restore emergency snapshot, and disaster recovery from corrupted live DB).
2. Apache-2.0 clean-room Document Layout AST (headings/TOC tree, formulas, tables, captions,
   page provenance & heading breadcrumbs, ParsedDocument blocks interop).
3. Two-stage TOC-Tree Retriever for 300+ page textbooks & strict Single-Subject Professor isolation.
4. Scholar URL Importer (arXiv, OpenReview, DOI, PubMed + 100% SSRF blocking) & standalone FastAPI router.
5. Read-only EduGraph health check, National Curriculum Standards radar, and `j_bio` / `u_discrete` skeletons.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import random
import shutil
import socket
import sqlite3
import time
from typing import Any
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api.routers.scholar_import import get_scholar_importer
from deeptutor.api.routers.scholar_import import router as scholar_router
from deeptutor.learning.atlas.curriculum_standards_radar import (
    build_curriculum_standards_radar,
    run_edugraph_health_check,
    run_full_curriculum_audit,
)
from deeptutor.learning.atlas.html_templates import TEMPLATE_BUILDERS, render_visualizer_template
from deeptutor.learning.atlas.kc_templates import j_bio as j_bio_templates
from deeptutor.learning.atlas.kc_templates import render_checkpoint_mcq
from deeptutor.learning.atlas.kc_templates import u_discrete as u_discrete_templates
from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict
from deeptutor.learning.atlas.validator import validate_misconception_metadata, validate_v2_atlas
from deeptutor.learning.models import AtlasSubKcV2, CurriculumPlanV2
from deeptutor.services.backup.rolling_time_machine import (
    RollingTimeMachine,
    SnapshotIntegrityError,
    TimeMachineError,
)
from deeptutor.services.parsing.doc_layout_ast import (
    DocumentAst,
    parse_content_blocks_to_ast,
    parse_markdown_to_ast,
    parse_pages_to_ast,
)
from deeptutor.services.rag.toc_tree_retriever import TocTreeRetriever
from deeptutor.services.web_source.scholar_url_importer import (
    MAX_RESPONSE_BYTES,
    ScholarImportError,
    ScholarSSRFBlockedError,
    ScholarUnsupportedUrlError,
    ScholarUrlImporter,
    normalize_scholar_input,
)

# ---------------------------------------------------------------------------
# 1. Rolling 7-Snapshot SQLite Time Machine
# ---------------------------------------------------------------------------


def _seed_learning_db(db_path: Path, count: int) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY, kc_id TEXT NOT NULL)")
        conn.execute("DELETE FROM notes")
        conn.execute("DELETE FROM reviews")
        for i in range(1, count + 1):
            conn.execute("INSERT INTO notes (id, body) VALUES (?, ?)", (i, f"note-{i}"))
            conn.execute("INSERT INTO reviews (id, kc_id) VALUES (?, ?)", (i, f"j_bio.u01.t01.s{i}"))
        conn.commit()
    finally:
        conn.close()


def _read_note_count(db_path: Path) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        return int(conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0])
    finally:
        conn.close()


def test_rolling_time_machine_7_slot_eviction_and_hot_backup(tmp_path: Path) -> None:
    db_path = tmp_path / "learning.sqlite3"
    vault_dir = tmp_path / "time_machine_vault"
    _seed_learning_db(db_path, 1)

    tm = RollingTimeMachine(db_path, vault_dir, max_snapshots=7)

    # Keep an active reader/writer open in WAL mode to prove hot backup does not deadlock.
    live_conn = sqlite3.connect(str(db_path))
    created_ids: list[str] = []
    try:
        for step in range(1, 9):
            live_conn.execute("INSERT INTO notes (body) VALUES (?)", (f"live-step-{step}",))
            live_conn.commit()
            snap = tm.create_snapshot(trigger="auto", note=f"step-{step}")
            created_ids.append(snap.snapshot_id)
    finally:
        live_conn.close()

    snaps = tm.list_snapshots()
    assert len(snaps) == 7
    # Oldest (#1) must be evicted on creation of #8, while #2..#8 remain newest-first.
    remaining_ids = [s.snapshot_id for s in snaps]
    assert created_ids[0] not in remaining_ids
    assert remaining_ids == list(reversed(created_ids[1:]))
    assert snaps[0].record_counts["notes"] == 9  # 1 seeded + 8 live inserts
    assert snaps[-1].record_counts["notes"] == 3  # step-2

    status_payload = tm.get_status()
    assert status_payload["max_snapshots"] == 7
    assert status_payload["snapshot_count"] == 7
    assert status_payload["last_protected_at"] is not None


def test_rolling_time_machine_pre_restore_emergency_snapshot_and_corrupt_recovery(tmp_path: Path) -> None:
    db_path = tmp_path / "learning.sqlite3"
    vault_dir = tmp_path / "vault"
    _seed_learning_db(db_path, 5)

    tm = RollingTimeMachine(db_path, vault_dir, max_snapshots=7)
    snap_v5 = tm.create_snapshot(trigger="manual", note="clean-5")

    # Advance live DB to 12 notes, then roll back to snap_v5
    _seed_learning_db(db_path, 12)
    assert _read_note_count(db_path) == 12

    # Dry-run drill leaves live DB completely untouched
    drill = tm.restore_snapshot(snap_v5.snapshot_id, dry_run=True)
    assert drill.ok is True
    assert drill.dry_run is True
    assert _read_note_count(db_path) == 12

    # Real restore creates a pre-restore emergency snapshot of the 12-note state first!
    report = tm.restore_snapshot(snap_v5.snapshot_id)
    assert report.ok is True
    assert report.integrity_ok is True
    assert report.pre_restore_snapshot is not None
    assert report.pre_restore_snapshot.is_emergency is True
    assert report.pre_restore_snapshot.record_counts["notes"] == 12
    assert _read_note_count(db_path) == 5

    # Verify we can even roll forward again from the pre-restore emergency snapshot!
    undo_report = tm.restore_snapshot(report.pre_restore_snapshot.snapshot_id)
    assert undo_report.ok is True
    assert _read_note_count(db_path) == 12

    # Tampered snapshot MUST fail verification & be blocked from restoring
    tampered_snap = tm.create_snapshot(trigger="manual", note="will-tamper")
    with tampered_snap.path.open("r+b") as fh:
        fh.seek(0)
        fh.write(b"CORRUPTED_HEADER_BYTES")
    verify_res = tm.verify_snapshot(tampered_snap.snapshot_id)
    assert verify_res.ok is False
    assert verify_res.sha256_ok is False
    with pytest.raises(SnapshotIntegrityError):
        tm.restore_snapshot(tampered_snap.snapshot_id)
    assert _read_note_count(db_path) == 12  # Live DB untouched!

    # Path traversal IDs rejected
    with pytest.raises(SnapshotIntegrityError):
        tm.verify_snapshot("../learning")

    # Disaster recovery: corrupt live DB completely with junk bytes (with WAL sidecar), then restore snap_v5
    wal_sidecar = Path(f"{db_path}-wal")
    wal_sidecar.write_bytes(b"FORENSIC_WAL_BYTES_12345")
    db_path.write_bytes(b"NOT_A_SQLITE_DATABASE_AT_ALL_000000")
    recovery = tm.restore_snapshot(snap_v5.snapshot_id)
    assert recovery.ok is True
    assert recovery.recovered_from_corrupt_live_db is True
    assert recovery.pre_restore_snapshot is not None
    assert recovery.pre_restore_snapshot.path.is_file()
    assert Path(f"{recovery.pre_restore_snapshot.path}-wal").is_file()
    assert _read_note_count(db_path) == 5

    # Regression: restoring oldest emergency snapshot while live DB is corrupt and emergency vault is full
    # MUST protect the target emergency snapshot from forensic-backup pruning (never overwrite with empty DB).
    tm_small = RollingTimeMachine(db_path, tmp_path / "vault_small", max_snapshots=7, max_emergency_snapshots=2)
    _seed_learning_db(db_path, 7)
    emerg_oldest = tm_small.create_snapshot(trigger="pre-restore", note="oldest-emergency-7")
    _seed_learning_db(db_path, 9)
    tm_small.create_snapshot(trigger="pre-restore", note="newer-emergency-9")
    db_path.write_bytes(b"TOTALLY_CORRUPTED_LIVE_DB_BYTES")
    emerg_recovery = tm_small.restore_snapshot(emerg_oldest.snapshot_id)
    assert emerg_recovery.ok is True
    assert emerg_recovery.recovered_from_corrupt_live_db is True
    assert emerg_recovery.record_counts["notes"] == 7
    assert _read_note_count(db_path) == 7


def test_rolling_time_machine_bounded_lock_timeout_no_deadlock(tmp_path: Path) -> None:
    db_path = tmp_path / "locked.sqlite3"
    vault_dir = tmp_path / "vault"
    _seed_learning_db(db_path, 3)

    tm = RollingTimeMachine(db_path, vault_dir, lock_timeout=0.35)
    snap = tm.create_snapshot(trigger="manual", note="before-lock")

    # Another connection holds an exclusive BEGIN IMMEDIATE write lock on the live DB
    locker = sqlite3.connect(str(db_path))
    try:
        locker.execute("BEGIN IMMEDIATE")
        locker.execute("INSERT INTO notes (body) VALUES ('held-lock')")
        t0 = time.monotonic()
        with pytest.raises(TimeMachineError, match="timed out"):
            tm.restore_snapshot(snap.snapshot_id, lock_timeout=0.35)
        elapsed = time.monotonic() - t0
        # Must fail fast within bounded timeout instead of hanging indefinitely
        assert elapsed < 3.0
    finally:
        locker.rollback()
        locker.close()

    # Regression: DELETE-mode DB with BEGIN EXCLUSIVE lock must fail fast within lock_timeout
    # and MUST NOT misclassify a healthy locked DB as corrupt or create a bogus forensic backup!
    del_db = tmp_path / "locked_delete.sqlite3"
    del_vault = tmp_path / "vault_delete"
    c = sqlite3.connect(str(del_db))
    try:
        c.execute("PRAGMA journal_mode=DELETE")
        c.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        c.execute("INSERT INTO notes (id, body) VALUES (1, 'healthy')")
        c.commit()
    finally:
        c.close()

    tm_del = RollingTimeMachine(del_db, del_vault, lock_timeout=0.25)
    del_snap = tm_del.create_snapshot(trigger="manual")
    del_locker = sqlite3.connect(str(del_db))
    try:
        del_locker.execute("BEGIN EXCLUSIVE")
        del_locker.execute("INSERT INTO notes (id, body) VALUES (2, 'in-flight')")
        t0 = time.monotonic()
        with pytest.raises(TimeMachineError, match="timed out"):
            tm_del.restore_snapshot(del_snap.snapshot_id, lock_timeout=0.25)
        assert (time.monotonic() - t0) < 2.0
        assert tm_del.list_emergency_snapshots() == []
    finally:
        del_locker.rollback()
        del_locker.close()
    assert _read_note_count(del_db) == 1


# ---------------------------------------------------------------------------
# 2. Apache-2.0 Clean-Room Document Layout AST
# ---------------------------------------------------------------------------


def test_doc_layout_ast_extracts_toc_tree_blocks_provenance_and_roundtrips() -> None:
    pages = [
        (
            1,
            "# 第1章 细胞与能量代谢\n\n"
            "## 1.1 细胞器分工\n\n"
            "叶绿体是植物细胞进行光合作用的主要场所。\n\n"
            "图 1-1 叶绿体双层膜与类囊体结构示意图\n",
        ),
        (
            2,
            "## 1.2 光合作用反应方程\n\n"
            "$$6\\text{CO}_2 + 6\\text{H}_2\\text{O} \\xrightarrow{\\text{光}} \\text{C}_6\\text{H}_{12}\\text{O}_6 + 6\\text{O}_2$$\n\n"
            "| 阶段 | 场所 | 主要产物 |\n"
            "| --- | --- | --- |\n"
            "| 光反应 | 类囊体薄膜 | ATP, NADPH, O2 |\n"
            "| 暗反应 | 叶绿体基质 | 有机物 |\n\n"
            "表 1-1 光反应与暗反应对照表\n",
        ),
        (
            3,
            "# 第2章 遗传规律\n\n"
            "## 2.1 分离定律\n\n"
            "杂合子自交后代出现 3:1 的性状分离比。\n",
        ),
    ]

    ast = parse_pages_to_ast(pages, title="初中生物核心教材", subject_id="j_bio", material_id="bio_book_1")
    assert ast.title == "初中生物核心教材"
    assert ast.page_count == 3
    assert len(ast.toc_tree) == 2
    assert ast.toc_tree[0].title == "第1章 细胞与能量代谢"
    assert ast.toc_tree[0].page_start == 1
    assert ast.toc_tree[0].page_end == 2
    assert [c.title for c in ast.toc_tree[0].children] == ["1.1 细胞器分工", "1.2 光合作用反应方程"]

    block_types = {b.block_type for b in ast.blocks}
    assert {"heading", "paragraph", "formula", "table", "caption"}.issubset(block_types)

    formulas = [b for b in ast.blocks if b.block_type == "formula"]
    assert len(formulas) == 1
    assert formulas[0].page_no == 2
    assert formulas[0].heading_path == ("第1章 细胞与能量代谢", "1.2 光合作用反应方程")
    assert "CO" in (formulas[0].latex or "")

    tables = [b for b in ast.blocks if b.block_type == "table"]
    assert len(tables) == 1
    assert tables[0].table_rows is not None and len(tables[0].table_rows) == 3

    captions = [b for b in ast.blocks if b.block_type == "caption"]
    assert {c.caption_target for c in captions} == {"figure", "table"}

    # Serialization roundtrip
    restored = DocumentAst.from_dict(ast.to_dict())
    assert restored.title == ast.title
    assert len(restored.blocks) == len(ast.blocks)
    assert restored.toc_tree[0].children[1].title == "1.2 光合作用反应方程"

    # Markdown page markers & ParsedDocument.blocks interop
    md_ast = parse_markdown_to_ast("<!-- page: 1 -->\n# Ch1\nHello\n<!-- page: 4 -->\n## Sec1.1\nWorld")
    assert md_ast.page_count == 4
    assert md_ast.blocks[-1].page_no == 4

    blocks_ast = parse_content_blocks_to_ast(
        [
            {"type": "text", "text_level": 1, "text": "Chapter 1 Logic", "page_idx": 0},
            {"type": "interline_equation", "text": "$$p \\to q \\equiv \\neg p \\lor q$$", "page_idx": 1},
            {"type": "table", "text": "| A | B |\n| --- | --- |\n| $|x|$ | 1 |", "page_idx": 1},
            {"type": "image_caption", "text": "Figure 1: Truth table", "page_idx": 1},
        ],
        title="Discrete Notes",
    )
    assert blocks_ast.toc_tree[0].title == "Chapter 1 Logic"
    assert [b.block_type for b in blocks_ast.blocks] == ["heading", "formula", "table", "caption"]
    assert blocks_ast.blocks[1].page_no == 2
    assert blocks_ast.blocks[2].table_rows == (("A", "B"), ("$|x|$", "1"))


def test_doc_layout_ast_adversarial_markdown_edge_cases() -> None:
    page = (
        "$$E = mc^2$$ is Einstein's equation.\n\n"
        "# Chapter 2 Real Heading\n\n"
        "9.8 m/s^2 is gravitational acceleration.\n\n"
        "Figure 1 shows that light intensity boosts yield.\n\n"
        "$$a = 1$$ and $$b = 2$$\n\n"
        "| Expr | Meaning |\n"
        "| --- | --- |\n"
        "| $|x|$ | absolute value |\n"
    )
    ast = parse_pages_to_ast([(1, page)], title="Edge Cases")
    # Chapter 2 MUST NOT be swallowed by the inline $$E = mc^2$$ paragraph!
    assert [n.title for n in ast.toc_tree] == ["Chapter 2 Real Heading"]
    types_by_prefix = [(b.block_type, b.text[:16]) for b in ast.blocks]
    assert ("paragraph", "$$E = mc^2$$ is ") in types_by_prefix
    assert ("heading", "Chapter 2 Real H") in types_by_prefix
    assert ("paragraph", "9.8 m/s^2 is gra") in types_by_prefix
    assert ("paragraph", "Figure 1 shows t") in types_by_prefix
    assert ("paragraph", "$$a = 1$$ and $$") in types_by_prefix
    table_blk = next(b for b in ast.blocks if b.block_type == "table")
    assert table_blk.table_rows == (("Expr", "Meaning"), ("$|x|$", "absolute value"))

    # Empty documents (pages & content_blocks) roundtrip with page_count == 0 intact
    empty_ast = parse_pages_to_ast([])
    assert empty_ast.page_count == 0
    assert DocumentAst.from_dict(empty_ast.to_dict()).page_count == 0

    empty_blocks_ast = parse_content_blocks_to_ast([])
    assert empty_blocks_ast.page_count == 0
    assert empty_blocks_ast.blocks == []
    assert DocumentAst.from_dict(empty_blocks_ast.to_dict()).page_count == 0

    blank_blocks_ast = parse_content_blocks_to_ast([{"type": "text", "text": "   ", "page_idx": 2}])
    assert blank_blocks_ast.page_count == 0
    assert blank_blocks_ast.blocks == []
    assert DocumentAst.from_dict(blank_blocks_ast.to_dict()).page_count == 0

    null_page_idx_ast = parse_content_blocks_to_ast([{"type": "text", "text": "Null page idx", "page_idx": None}])
    assert null_page_idx_ast.page_count == 1
    assert null_page_idx_ast.blocks[0].page_no == 1

    # Malformed numeric fields, level=0 body text, trailing blank items, and string captions
    malformed_ast = parse_content_blocks_to_ast(
        [
            {"type": "text", "text": "Empty page idx", "page_idx": ""},
            {"type": "text", "text": "Bad page no", "page_no": "abc", "bbox": [None, 0, 1, 2]},
            {"type": "text", "level": 0, "text": "Normal level-zero body paragraph", "page_idx": 0},
            {"type": "image", "image_caption": "Fig 2: String caption", "page_idx": 0},
            {"type": "text", "text": "   ", "page_idx": 99},
        ]
    )
    assert malformed_ast.page_count == 1
    assert malformed_ast.blocks[2].block_type == "paragraph"
    assert malformed_ast.blocks[3].block_type == "caption"
    assert DocumentAst.from_dict({"title": "NoPageCount", "blocks": [], "toc_tree": [], "sections": []}).page_count == 0

    # Empty markdown & CR-only line endings with page markers
    assert parse_markdown_to_ast("").page_count == 0
    assert parse_markdown_to_ast("   \n\n  ").page_count == 0
    cr_ast = parse_markdown_to_ast("<!-- page: 1 -->\r# Ch1\r<!-- page: 4 -->\rBody")
    assert cr_ast.page_count == 4

    # Unclosed multi-line $$ / \begin{equation} must NOT swallow subsequent headings;
    # Chinese/English prose starting with 第N章/Chapter N must NOT shatter the TOC tree.
    prose_and_unclosed = (
        "$$x + y = z\n\n"
        "# Chapter 2 Real Heading\n\n"
        "$$a = b$$\n\n"
        "\\begin{equation}\nE = hf\n\n"
        "# Chapter 3 After Unclosed Env\n\n"
        "第1章通用解析内容与细胞背景\n\n"
        "Chapter 3 discusses photosynthesis in detail\n"
    )
    pu_ast = parse_pages_to_ast([(1, prose_and_unclosed)], title="Unclosed Guard")
    assert [n.title for n in pu_ast.toc_tree] == [
        "Chapter 2 Real Heading",
        "Chapter 3 After Unclosed Env",
    ]


# ---------------------------------------------------------------------------
# 3. Two-Stage TOC-Tree Retriever + Single-Subject Professor Hard Isolation
# ---------------------------------------------------------------------------


def test_toc_tree_retriever_long_textbook_pruning_and_zero_cross_subject_leakage() -> None:
    retriever = TocTreeRetriever()

    # Build a synthetic 320-page textbook (16 chapters × 20 pages each) for j_bio
    bio_pages: list[tuple[int, str]] = []
    chapter_topics = [
        ("显微镜与细胞基础", "光学显微镜总放大倍数等于目镜乘物镜"),
        ("细胞膜与细胞器", "叶绿体与线粒体是细胞内的双能量转换器"),
        ("细胞分裂与分化", "细胞分裂时染色体先复制再均分"),
        ("叶片结构与蒸腾", "气孔由一对保卫细胞围成控制蒸腾散水"),
        ("绿色植物光合作用", "绿叶在光下通过叶绿体吸收二氧化碳和水合成淀粉并释放氧气，暗处理耗尽原有淀粉"),
        ("植物呼吸作用代谢", "线粒体昼夜进行呼吸作用消耗氧气分解有机物释放能量"),
        ("人体消化与吸收", "小肠绒毛壁仅由一层上皮细胞构成利于葡萄糖吸收"),
        ("人体血液循环系统", "左心室心肌壁最厚负责体循环将动脉血泵入主动脉"),
        ("神经系统与反射弧", "反射弧由感受器传入神经神经中枢传出神经效应器组成"),
        ("激素调节与稳态", "胰岛素调节血糖浓度维持人体内环境稳定"),
        ("染色体DNA与基因", "基因是有遗传效应的DNA片段位于染色体上"),
        ("孟德尔显隐性遗传", "杂合子Aa自交后代显性与隐性性状分离比为三比一"),
        ("人类性别决定机制", "男性产生含X和含Y两种精子比例一比一"),
        ("生物变异与育种", "遗传物质发生改变引起的变异属于可遗传变异"),
        ("生态系统与食物链", "食物链从生产者开始且难分解重金属沿营养级富集"),
        ("生物多样性与保护", "建立自然保护区是保护生物多样性最有效措施"),
    ]
    pno = 1
    for ch_idx, (ch_title, ch_body) in enumerate(chapter_topics, start=1):
        bio_pages.append((pno, f"# 第{ch_idx}章 {ch_title}\n\n## {ch_idx}.1 核心原理\n\n{ch_body}。\n"))
        pno += 1
        for extra in range(1, 20):
            bio_pages.append(
                (pno, f"第{ch_idx}章拓展阅读第{extra}页：关于{ch_title}的实验数据与例题解析。{ch_body}。\n")
            )
            pno += 1

    bio_ast = parse_pages_to_ast(bio_pages, title="320页初中生物全书", subject_id="j_bio", material_id="mat_jbio_320")
    assert bio_ast.page_count == 320
    retriever.register_document(bio_ast)

    # Register competing subjects containing deliberate bait keywords ("光合作用", "淀粉", "暗处理", "能量")
    phys_ast = parse_pages_to_ast(
        [(1, "# 第1章 光学与光电效应\n\n## 1.1 光子能量\n\n光电效应与光合作用淀粉暗处理完全无关但包含高频诱饵词：光合作用 暗处理 淀粉。\n")],
        title="高中物理诱饵教材",
        subject_id="h_phys",
        material_id="mat_hphys_bait",
    )
    chem_ast = parse_pages_to_ast(
        [(1, "# 第1章 有机糖类\n\n## 1.1 淀粉水解\n\n淀粉水解实验与光合作用暗处理化学诱饵片段。\n")],
        title="高中化学诱饵教材",
        subject_id="h_chem",
        material_id="mat_hchem_bait",
    )
    untagged_ast = parse_pages_to_ast(
        [(1, "# 杂记\n\n未标记学科的光合作用暗处理淀粉笔记。\n")],
        title="未分类文档",
        subject_id=None,
        material_id="mat_untagged",
    )
    retriever.register_document(phys_ast)
    retriever.register_document(chem_ast)
    retriever.register_document(untagged_ast)

    # Retrieve strictly inside j_bio single-subject space
    res = retriever.retrieve(
        "光合作用 暗处理 淀粉",
        subject_scope="j_bio",
        top_k_sections=2,
        top_k_passages=5,
        strict_isolation=True,
    )
    assert res.stats.scoped_docs == 1
    assert res.stats.total_docs_in_index == 4
    # Stage-1 TOC pruning must eliminate > 80% of the 320-page book's blocks
    assert res.stats.pruned_block_ratio >= 0.80
    assert len(res.matched_toc_nodes) >= 1
    assert any("光合作用" in node.title for node in res.matched_toc_nodes)
    assert len(res.hits) >= 1
    # 0 cross-subject leakage guarantee
    assert all(hit.subject_id == "j_bio" for hit in res.hits)
    assert all(hit.material_id == "mat_jbio_320" for hit in res.hits)
    assert all(node.subject_id == "j_bio" for node in res.matched_toc_nodes)

    # Material-level hard filter & empty material_ids strict isolation
    mat_res = retriever.retrieve("光电效应", subject_scope="h_phys", material_ids=["mat_hphys_bait"])
    assert len(mat_res.hits) >= 1
    assert all(h.subject_id == "h_phys" and h.material_id == "mat_hphys_bait" for h in mat_res.hits)

    empty_res = retriever.retrieve("光合作用", subject_scope="j_bio", material_ids=[], strict_isolation=True)
    assert len(empty_res.hits) == 0

    # Blank/whitespace subject_scope MUST fail closed (0 leakage across subjects)
    blank_scope_res = retriever.retrieve("光合作用", subject_scope="   ", strict_isolation=True)
    assert len(blank_scope_res.hits) == 0
    assert blank_scope_res.stats.scoped_docs == 0

    # Rare deep-body term rescue inside scope (never leaking outside subject_scope)
    linalg_ast = parse_pages_to_ast(
        [
            (1, "# Chapter 1 Matrix Basics\n\n## 1.1 Matrix Addition\n\nAdding matrices elementwise.\n"),
            (
                2,
                "# Chapter 2 Eigenvalues\n\n## 2.1 Spectral Decomposition\n\n"
                + ("General linear operator background context. " * 20)
                + "\n\nThe Sylvester matrix equation AX + XB = C has a unique solution.\n",
            ),
        ],
        title="Linear Algebra",
        subject_id="u_linalg",
        material_id="mat_la_1",
    )
    retriever.register_document(linalg_ast)
    deep_res = retriever.retrieve("Sylvester matrix equation", subject_scope="u_linalg", top_k_sections=1, top_k_passages=3)
    assert any("Sylvester" in hit.text for hit in deep_res.hits)
    assert all(hit.subject_id == "u_linalg" for hit in deep_res.hits)

    # Ubiquitous unmatched token in query must NOT collapse Stage-1 TOC pruning on 320-page book
    ubiquitous_res = retriever.retrieve("光合作用 拓展阅读", subject_scope="j_bio", top_k_sections=1, top_k_passages=5)
    assert ubiquitous_res.stats.pruned_block_ratio >= 0.80
    assert all(hit.subject_id == "j_bio" for hit in ubiquitous_res.hits)

    # remove_material with blank subject_id MUST fail closed (delete 0 docs across subjects)
    retriever.register_document(
        parse_pages_to_ast([(1, "# H\nPhysics doc")], title="P", subject_id="h_phys", material_id="shared_mat")
    )
    retriever.register_document(
        parse_pages_to_ast([(1, "# H\nBio doc")], title="B", subject_id="j_bio", material_id="shared_mat")
    )
    assert retriever.remove_material("shared_mat", subject_id="   ") == 0
    assert retriever.remove_material("shared_mat", subject_id="h_phys") == 1
    assert retriever.remove_material("shared_mat", subject_id="j_bio") == 1


# ---------------------------------------------------------------------------
# 4. Scholar URL Importer + SSRF Guard + Standalone FastAPI Router
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected_provider", "expected_id"),
    [
        ("https://arxiv.org/abs/2401.12345", "arxiv", "2401.12345"),
        ("https://arxiv.org/pdf/2401.12345v2.pdf", "arxiv", "2401.12345v2"),
        ("arXiv:hep-th/9901001", "arxiv", "hep-th/9901001"),
        ("2305.10601", "arxiv", "2305.10601"),
        ("https://openreview.net/forum?id=AbCdEf1234", "openreview", "AbCdEf1234"),
        ("https://openreview.net/pdf?id=XyZ_9876", "openreview", "XyZ_9876"),
        ("https://doi.org/10.1038/s41586-021-03819-2", "doi", "10.1038/s41586-021-03819-2"),
        ("https://doi.org/10.1000%2F182", "doi", "10.1000/182"),
        ("10.1016/S0140-6736(20)30183-5", "doi", "10.1016/S0140-6736(20)30183-5"),
        ("10.1000/foo(bar)", "doi", "10.1000/foo(bar)"),
        ("doi:10.48550/arXiv.1706.03762", "doi", "10.48550/arXiv.1706.03762"),
        ("https://pubmed.ncbi.nlm.nih.gov/31452104/", "pubmed", "31452104"),
        ("PMID:31452104", "pubmed", "31452104"),
    ],
)
def test_scholar_url_normalization_four_providers(raw: str, expected_provider: str, expected_id: str) -> None:
    ref = normalize_scholar_input(raw, resolve_dns=False)
    assert ref.provider == expected_provider
    assert ref.identifier == expected_id
    assert ref.canonical_url.startswith("https://")


@pytest.mark.parametrize(
    "attack_url",
    [
        "http://127.0.0.1/abs/2401.12345",
        "http://localhost:8000/forum?id=abc123",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.100.100.200/latest/meta-data/",
        "http://10.0.0.12/abs/2401.12345",
        "http://192.168.1.5/10.1000/xyz",
        "http://172.16.0.9/pubmed/31452104",
        "http://[::1]/abs/2401.12345",
        "http://[::ffff:169.254.169.254]/latest",
        "https://metadata.google.internal/computeMetadata/v1/",
        "https://127.0.0.1.nip.io/abs/2401.12345",
        "https://0x7f000001/abs/2401.12345",
        "https://2130706433/abs/2401.12345",
        "file:///etc/passwd",
        "ftp://arxiv.org/abs/2401.12345",
        "https://user:pass@arxiv.org/abs/2401.12345",
        "https://arxiv.org.internal/abs/2401.12345",
        "127.0.0.1/abs/2401.12345",
        "[::1]:8000/abs/2401.12345",
        "::1/abs/2401.12345",
        "0x7f000001/abs/2401.12345",
    ],
)
def test_scholar_ssrf_attacks_100_percent_blocked(attack_url: str) -> None:
    with pytest.raises(ScholarSSRFBlockedError):
        normalize_scholar_input(attack_url, resolve_dns=False)


def _build_mock_scholar_transport() -> httpx.MockTransport:
    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "export.arxiv.org/api/query" in url:
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
              <entry>
                <title>Attention Is All You Need</title>
                <summary>We propose the Transformer architecture.</summary>
                <published>2017-06-12T17:57:34Z</published>
                <author><name>Ashish Vaswani</name></author>
                <author><name>Noam Shazeer</name></author>
                <link title="pdf" type="application/pdf" href="https://arxiv.org/pdf/1706.03762v7" />
              </entry>
            </feed>"""
            return httpx.Response(200, text=xml, headers={"content-type": "application/atom+xml"})
        if "api2.openreview.net/notes" in url:
            if "REDIR_EVIL" in url:
                return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
            return httpx.Response(
                200,
                json={
                    "notes": [
                        {
                            "cdate": 1704067200000,
                            "content": {
                                "title": {"value": "Structured Learning Graphs"},
                                "authors": {"value": ["Alice Lin", "Bob Chen"]},
                                "abstract": {"value": "A clean benchmark for structured tutoring."},
                                "venue": {"value": "ICLR 2024"},
                                "pdf": {"value": "/pdf?id=AbCdEf1234"},
                            },
                        }
                    ]
                },
            )
        if "api.crossref.org/works/" in url:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "title": ["Highly accurate protein structure prediction with AlphaFold"],
                        "author": [{"given": "John", "family": "Jumper"}],
                        "published-print": {"date-parts": [[2021, 8, 26]]},
                        "abstract": "<jats:p>Proteins are essential to life.</jats:p>",
                        "container-title": ["Nature"],
                        "link": [
                            {"URL": "http://127.0.0.1/ssrf.pdf", "content-type": "application/pdf"},
                            {"URL": "https://www.nature.com/articles/s41586-021-03819-2.pdf", "content-type": "application/pdf"},
                        ],
                    }
                },
            )
        if "esummary.fcgi" in url:
            return httpx.Response(
                200,
                json={
                    "result": {
                        "31452104": {
                            "title": "CRISPR gene editing advances.",
                            "authors": [{"name": "Doudna JA"}],
                            "pubdate": "2019 Aug 27",
                            "fulljournalname": "Science",
                            "articleids": [
                                {"idtype": "doi", "value": "10.1126/science.example"},
                                {"idtype": "pmc", "value": "PMC6789012"},
                            ],
                        }
                    }
                },
            )
        if "efetch.fcgi" in url:
            xml = (
                '<?xml version="1.0" ?>\n'
                '<!DOCTYPE PubmedArticleSet PUBLIC "-//NLM//DTD PubMedArticle, 1st January 2024//EN" '
                '"https://dtd.nlm.nih.gov/ncbi/pubmed/out/pubmed_240101.dtd">\n'
                "<PubmedArticleSet><Abstract><AbstractText>Gene editing summary text.</AbstractText></Abstract></PubmedArticleSet>"
            )
            return httpx.Response(200, text=xml, headers={"content-type": "application/xml"})
        return httpx.Response(404)

    return httpx.MockTransport(_handler)


@pytest.mark.asyncio
async def test_scholar_importer_extracts_metadata_and_blocks_ssrf_redirects() -> None:
    importer = ScholarUrlImporter(transport=_build_mock_scholar_transport(), resolve_dns=False)

    ref_ax, meta_ax = await importer.resolve("https://arxiv.org/abs/1706.03762")
    assert ref_ax.provider == "arxiv"
    assert meta_ax.title == "Attention Is All You Need"
    assert meta_ax.year == 2017
    assert meta_ax.authors == ("Ashish Vaswani", "Noam Shazeer")
    assert meta_ax.pdf_url == "https://arxiv.org/pdf/1706.03762v7"

    _ref_or, meta_or = await importer.resolve("https://openreview.net/forum?id=AbCdEf1234")
    assert meta_or.title == "Structured Learning Graphs"
    assert meta_or.year == 2024
    assert meta_or.pdf_url == "https://openreview.net/pdf?id=AbCdEf1234"

    _ref_doi, meta_doi = await importer.resolve("https://doi.org/10.1038/s41586-021-03819-2")
    assert meta_doi.title.startswith("Highly accurate protein")
    assert meta_doi.abstract == "Proteins are essential to life."
    # Internal 127.0.0.1 PDF link was skipped; safe public PDF link selected
    assert meta_doi.pdf_url == "https://www.nature.com/articles/s41586-021-03819-2.pdf"

    _ref_pm, meta_pm = await importer.resolve("PMID:31452104")
    assert meta_pm.title == "CRISPR gene editing advances"
    assert meta_pm.year == 2019
    assert meta_pm.abstract == "Gene editing summary text."
    assert meta_pm.pdf_url == "https://pmc.ncbi.nlm.nih.gov/articles/PMC6789012/pdf/"

    # SSRF redirect from upstream server to IMDS 169.254.169.254 MUST be blocked!
    with pytest.raises(ScholarSSRFBlockedError):
        await importer.resolve("https://openreview.net/forum?id=REDIR_EVIL")

    with pytest.raises(ScholarUnsupportedUrlError):
        await importer.resolve("https://example.com/not-a-paper")

    # Regression: percent-encoded null byte & traversal in DOI URLs rejected
    with pytest.raises(ScholarSSRFBlockedError):
        normalize_scholar_input("https://doi.org/10.1000/foo%00bar", resolve_dns=False)
    with pytest.raises(ScholarUnsupportedUrlError):
        normalize_scholar_input("https://doi.org/10.1000/%2e%2e/secret", resolve_dns=False)

    # Regression: gzip-compressed upstream responses (Content-Encoding: gzip) decode cleanly without double-gunzip error,
    # redirect without Location maps to upstream_http_error, overflow cdate & protocol-relative pdf/bad PMC are sanitized.
    def _gzip_and_edge_handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if "api.crossref.org/works/" in u:
            if "NOLOC" in u:
                return httpx.Response(302)
            payload = json.dumps(
                {
                    "message": {
                        "title": ["Gzipped Crossref Paper"],
                        "author": [{"given": "Ada", "family": "Lovelace"}],
                        "published-print": {"date-parts": [[2025, 1, 1]]},
                    }
                }
            ).encode("utf-8")
            return httpx.Response(
                200,
                content=gzip.compress(payload),
                headers={"content-encoding": "gzip", "content-type": "application/json"},
            )
        if "api2.openreview.net/notes" in u:
            payload = json.dumps(
                {
                    "notes": [
                        {
                            "cdate": 1e20,
                            "content": {
                                "title": {"value": "Extreme Timestamp Paper"},
                                "venue": {"value": "ICLR 2025"},
                                "pdf": {"value": "//169.254.169.254/latest"},
                            },
                        }
                    ]
                }
            ).encode("utf-8")
            return httpx.Response(
                200,
                content=gzip.compress(payload),
                headers={"content-encoding": "gzip", "content-type": "application/json"},
            )
        if "esummary.fcgi" in u:
            return httpx.Response(
                200,
                json={
                    "result": {
                        "31452104": {
                            "title": "Bad PMC Test.",
                            "articleids": [{"idtype": "pmc", "value": "../evil"}],
                        }
                    }
                },
            )
        if "efetch.fcgi" in u:
            return httpx.Response(404)
        return httpx.Response(404)

    gz_imp = ScholarUrlImporter(transport=httpx.MockTransport(_gzip_and_edge_handler), resolve_dns=False)
    _, gz_meta = await gz_imp.resolve("10.1038/gzip-paper")
    assert gz_meta.title == "Gzipped Crossref Paper"
    assert gz_meta.year == 2025

    with pytest.raises(ScholarImportError) as exc_noloc:
        await gz_imp.resolve("10.1000/NOLOC")
    assert exc_noloc.value.code == "upstream_http_error"

    _, or_edge = await gz_imp.resolve("https://openreview.net/forum?id=EdgeCase123")
    assert or_edge.year == 2025
    assert or_edge.pdf_url == "https://openreview.net/pdf?id=EdgeCase123"

    _, pm_edge = await gz_imp.resolve("PMID:31452104")
    assert pm_edge.pdf_url is None


@pytest.mark.asyncio
async def test_scholar_openreview_v1_fallback_dns_rebind_pdf_and_malformed_upstream() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if "api2.openreview.net/notes" in u:
            return httpx.Response(200, json={"notes": []})
        if "api.openreview.net/notes" in u:
            if "MISSING_BOTH" in u:
                return httpx.Response(200, json={"notes": []})
            return httpx.Response(
                200,
                json={
                    "notes": [
                        {
                            "cdate": 1609459200000,
                            "content": {
                                "title": "Legacy ICLR V1 Paper",
                                "authors": ["Grace Hopper"],
                                "abstract": "Recovered cleanly from OpenReview API v1.",
                                "venue": "ICLR 2021",
                            },
                        }
                    ]
                },
            )
        if "api.crossref.org/works/" in u:
            if "BADJSON" in u:
                return httpx.Response(200, text="<html><body>Gateway Error</body></html>")
            if "TOOBIG" in u:
                return httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1024))
            return httpx.Response(
                200,
                json={
                    "message": {
                        "title": ["DNS Rebinding PDF Probe"],
                        "link": [
                            {"URL": "https://rebind-pdf.example/secret.pdf", "content-type": "application/pdf"}
                        ],
                    }
                },
            )
        if "export.arxiv.org/api/query" in u:
            return httpx.Response(
                200,
                text='<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/api/errors#incorrect_id</id><title>Error</title><summary>incorrect id format</summary></entry></feed>',
            )
        return httpx.Response(404)

    imp = ScholarUrlImporter(transport=httpx.MockTransport(_handler), resolve_dns=False)
    # 1. OpenReview v2 empty -> falls back to API v1
    _, meta_v1 = await imp.resolve("https://openreview.net/forum?id=LEGACY_V1_ID")
    assert meta_v1.title == "Legacy ICLR V1 Paper"
    assert meta_v1.year == 2021
    assert "API v1" in meta_v1.abstract

    # 2. Both OpenReview v2 and v1 empty -> metadata_not_found (no fake stub)
    with pytest.raises(ScholarImportError) as exc_missing:
        await imp.resolve("https://openreview.net/forum?id=MISSING_BOTH")
    assert exc_missing.value.code == "metadata_not_found"

    # 3. arXiv API error entry -> metadata_not_found
    with pytest.raises(ScholarImportError) as exc_ax:
        await imp.resolve("2401.99999")
    assert exc_ax.value.code == "metadata_not_found"

    # 4. Oversized streaming response rejected at MAX_RESPONSE_BYTES
    with pytest.raises(ScholarImportError) as exc_big:
        await imp.resolve("10.1000/TOOBIG")
    assert exc_big.value.code == "response_too_large"

    # 5. DNS-rebinding discovered pdf_url resolving to IMDS 169.254.169.254 is stripped when resolve_dns=True
    def _fake_getaddrinfo(host: str, *args: Any, **kwargs: Any):
        if host == "rebind-pdf.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    imp_dns = ScholarUrlImporter(transport=httpx.MockTransport(_handler), resolve_dns=True)
    with patch("deeptutor.utils.net_guard.socket.getaddrinfo", side_effect=_fake_getaddrinfo):
        _, meta_rebind = await imp_dns.resolve("10.1038/rebind")
        assert meta_rebind.pdf_url is None

    # 6. Malformed HTML-200 JSON response maps cleanly to HTTP 502 and SSE event: error (no 500 crash)
    app = FastAPI()
    app.include_router(scholar_router)
    app.dependency_overrides[get_scholar_importer] = lambda: imp
    tc = TestClient(app, raise_server_exceptions=False)
    r_bad = tc.post("/api/scholar/resolve", json={"url": "10.1000/BADJSON"})
    assert r_bad.status_code == 502
    assert r_bad.json()["detail"]["error_code"] == "metadata_parse_error"
    r_sse = tc.post("/api/scholar/import", json={"url": "10.1000/BADJSON", "stream": True})
    assert r_sse.status_code == 200
    assert "event: error" in r_sse.text
    assert "metadata_parse_error" in r_sse.text


def test_scholar_import_standalone_fastapi_router() -> None:
    app = FastAPI()
    app.include_router(scholar_router)
    mock_importer = ScholarUrlImporter(transport=_build_mock_scholar_transport(), resolve_dns=False)
    app.dependency_overrides[get_scholar_importer] = lambda: mock_importer
    client = TestClient(app)

    # 1. /api/scholar/resolve happy path
    resp = client.post("/api/scholar/resolve", json={"url": "https://arxiv.org/abs/1706.03762"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["metadata"]["title"] == "Attention Is All You Need"
    assert [s["stage"] for s in data["stages"]] == ["validating_url", "ssrf_checked", "resolved"]

    # 2. /api/scholar/resolve SSRF blocked -> HTTP 400
    ssrf_resp = client.post("/api/scholar/resolve", json={"url": "http://169.254.169.254/latest/meta-data/"})
    assert ssrf_resp.status_code == 400
    assert ssrf_resp.json()["detail"]["error_code"] == "ssrf_blocked"

    # 3. /api/scholar/resolve unsupported host -> HTTP 422
    bad_resp = client.post("/api/scholar/resolve", json={"url": "https://example.org/blog/post"})
    assert bad_resp.status_code == 422

    # 4. /api/scholar/import phased JSON response
    imp = client.post(
        "/api/scholar/import",
        json={"url": "https://doi.org/10.1038/s41586-021-03819-2", "subject_id": "j_bio", "stream": False},
    )
    assert imp.status_code == 200
    imp_body = imp.json()
    assert imp_body["ok"] is True
    assert imp_body["current_stage"] == "completed"
    assert imp_body["progress_pct"] == 100
    assert imp_body["subject_id"] == "j_bio"
    assert len(imp_body["stages"]) == 5

    # 5. /api/scholar/import SSE streaming response emits clear live stage events
    sse = client.post(
        "/api/scholar/import",
        json={"url": "PMID:31452104", "subject_id": "j_bio", "stream": True},
    )
    assert sse.status_code == 200
    assert "text/event-stream" in sse.headers["content-type"]
    assert "event: stage" in sse.text
    assert "event: complete" in sse.text
    assert "CRISPR gene editing advances" in sse.text


# ---------------------------------------------------------------------------
# 5. EduGraph Health Check + Standards Radar + j_bio & u_discrete Skeletons
# ---------------------------------------------------------------------------


def test_curriculum_standards_radar_scans_all_subjects_and_detects_synthetic_defects(tmp_path: Path) -> None:
    # A. Read-only full audit across real atlas subjects (10 existing + j_bio + u_discrete = 12)
    audit = run_full_curriculum_audit()
    health = audit["health"]
    radar = audit["standards_radar"]

    assert len(health["subjects_scanned"]) >= 12
    assert "j_bio" in health["subjects"]
    assert "u_discrete" in health["subjects"]
    assert "h_phys" in health["subjects"]
    assert health["has_cycles"] is False

    # Regression: single-subject filtered audit must resolve cross-subject bridges against all subjects on disk
    single_hphys = run_edugraph_health_check(include_subjects=["h_phys"])
    assert single_hphys.subjects_scanned == ("h_phys",)
    assert single_hphys.total_kcs == health["subjects"]["h_phys"]["kc_count"]
    assert single_hphys.total_broken_cross_prereqs == 0
    assert single_hphys.subjects["h_phys"].broken_cross_prereqs == ()

    # Both new subjects achieve 100% standard_items coverage, 0 cycles, 0 broken prereqs, 0 empty anchors
    for sid in ("j_bio", "u_discrete"):
        sh = health["subjects"][sid]
        assert sh["kc_count"] == 36
        assert sh["unit_count"] == 4
        assert sh["isolated_kc_count"] == 0
        assert sh["intra_cycles"] == []
        assert sh["broken_intra_prereqs"] == []
        assert sh["plan_unit_mismatches"] == []
        assert sh["empty_question_bank_anchors"] == []

        sr = radar["subjects"][sid]
        assert sr["coverage_ratio"] == 1.0
        assert sr["explicit_tagged_ratio"] == 1.0
        assert sr["uncovered_standard_ids"] == []
        assert sr["radar_axes"]["acyclic_health"] == 1.0
        assert sr["radar_axes"]["prereq_integrity"] == 1.0
        assert sr["radar_axes"]["anchor_bank_coverage"] == 1.0

    # B. Synthetic broken fixture verifies cycle, broken-link, isolated-KC, and empty-anchor probes
    fake_subj = tmp_path / "fake_sub"
    (fake_subj / "units").mkdir(parents=True)
    (fake_subj / "curriculum_plan.json").write_text(
        json.dumps(
            {
                "schema_version": "curriculum_plan_v1",
                "subject_id": "fake_sub",
                "discipline_family": "math",
                "grade_band": "university",
                "units": [
                    {
                        "unit_id": "fake_sub.u01",
                        "name_zh": "测试单元",
                        "topics": [
                            {
                                "topic_id": "fake_sub.u01.t01",
                                "unit_id": "fake_sub.u01",
                                "title_zh": "测试主题",
                                "sub_kc_ids": [
                                    "fake_sub.u01.t01.s1",
                                    "fake_sub.u01.t01.s2",
                                    "fake_sub.u01.t01.s3",
                                ],
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (fake_subj / "units" / "u01.json").write_text(
        json.dumps(
            {
                "unit_id": "fake_sub.u01",
                "sub_kcs": [
                    {
                        "sub_kc_id": "fake_sub.u01.t01.s1",
                        "subject_id": "fake_sub",
                        "unit_id": "fake_sub.u01",
                        "topic_id": "fake_sub.u01.t01",
                        "name_zh": "环节点1",
                        "kp_type": "concept",
                        "is_placement_anchor": True,
                        "prerequisite_ids": ["fake_sub.u01.t01.s2"],
                    },
                    {
                        "sub_kc_id": "fake_sub.u01.t01.s2",
                        "subject_id": "fake_sub",
                        "unit_id": "fake_sub.u01",
                        "topic_id": "fake_sub.u01.t01",
                        "name_zh": "环节点2+断链",
                        "kp_type": "concept",
                        "prerequisite_ids": ["fake_sub.u01.t01.s1", "fake_sub.u01.t99.s9"],
                    },
                    {
                        "sub_kc_id": "fake_sub.u01.t01.s3",
                        "subject_id": "fake_sub",
                        "unit_id": "fake_sub.u01",
                        "topic_id": "fake_sub.u01.t01",
                        "name_zh": "孤立节点",
                        "kp_type": "concept",
                        "prerequisite_ids": [],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    fake_health = run_edugraph_health_check(tmp_path)
    fh = fake_health.subjects["fake_sub"]
    assert len(fh.intra_cycles) == 1
    assert len(fh.broken_intra_prereqs) == 1
    assert fh.isolated_kcs == ("fake_sub.u01.t01.s3",)
    assert fh.empty_question_bank_anchors == ("fake_sub.u01.t01.s1",)

    fake_radar = build_curriculum_standards_radar(tmp_path, health_report=fake_health)
    assert fake_radar.subjects["fake_sub"].radar_axes["acyclic_health"] == 0.0


@pytest.mark.parametrize(
    ("subject_id", "template_module"),
    [
        ("j_bio", j_bio_templates),
        ("u_discrete", u_discrete_templates),
    ],
)
def test_new_subject_skeletons_strict_schema_and_templates(subject_id: str, template_module: Any) -> None:
    atlas_root = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "subjects" / subject_id
    plan_raw = json.loads((atlas_root / "curriculum_plan.json").read_text(encoding="utf-8"))
    plan = CurriculumPlanV2.model_validate(plan_raw)
    assert plan.subject_id == subject_id
    assert len(plan.units) == 4

    all_kcs: dict[str, AtlasSubKcV2] = {}
    for unit_file in sorted((atlas_root / "units").glob("*.json")):
        unit_raw = json.loads(unit_file.read_text(encoding="utf-8"))
        for raw_kc in unit_raw["sub_kcs"]:
            kc = AtlasSubKcV2.model_validate(raw_kc)
            all_kcs[kc.sub_kc_id] = kc
            # Verify every misconception code is valid in MISCONCEPTION_TAXONOMY
            assert len(kc.misconception_codes) >= 2
            for mc in kc.misconception_codes:
                validate_misconception_metadata(mc, context_id=kc.sub_kc_id)
            # Verify visualizer binding exists, params satisfy strict schema, and template renders cleanly
            tid = kc.visualizer_binding.get("template_id")
            assert tid in TEMPLATE_BUILDERS, f"Unknown visualizer template {tid!r} on {kc.sub_kc_id}"
            dp = kc.visualizer_binding.get("default_params") or {}
            param_errors = validate_params_strict(tid, dp)
            assert not param_errors, f"Invalid default_params on {kc.sub_kc_id}: {param_errors}"
            rendered = render_visualizer_template(tid, dp, kc_id=kc.sub_kc_id)
            assert "$" not in rendered and "\\text{" not in rendered

    # Verify zero A/B -> C tier-folding deadlock
    for kc in all_kcs.values():
        for pid in kc.prerequisite_ids:
            prereq = all_kcs[pid]
            if kc.tier in {"A", "B"}:
                assert prereq.tier != "C", f"Tier-folding deadlock: {kc.sub_kc_id} -> {pid}"

    # Verify every deterministic template generates valid bilingual 4-option MCQs across 25 seeds,
    # with valid non-exploded steps_zh and zero Chinese text leaking into English renders.
    assert len(template_module.TEMPLATES) >= 16
    for kc_id, fn in template_module.TEMPLATES.items():
        assert kc_id in all_kcs
        for seed in range(25):
            for unseen in (False, True):
                spec = fn(random.Random(seed), unseen=unseen)
                assert all(len(step) > 2 for step in spec.steps_zh), f"Exploded steps_zh on {kc_id}: {spec.steps_zh}"
                en_fields = [spec.stem_en, spec.correct_en, spec.explanation_en, *(d[1] for d in spec.distractors)]
                for en_text in en_fields:
                    assert not any("\u4e00" <= ch <= "\u9fff" or ch in "；，。？！" for ch in en_text), (
                        f"Chinese text leaked into English render on {kc_id}: {en_text!r}"
                    )
                for zh in (True, False):
                    mcq = render_checkpoint_mcq(
                        random.Random(seed),
                        kc_id=kc_id,
                        kc_name=all_kcs[kc_id].name_zh,
                        spec=spec,
                        unseen_transfer=unseen,
                        zh=zh,
                    )
                    assert set(mcq["options"].keys()) == {"A", "B", "C", "D"}
                    assert mcq["expected_answer"] in {"A", "B", "C", "D"}
                    assert len(set(mcq["options"].values())) == 4


def test_new_subject_skeletons_pass_real_validate_v2_atlas(tmp_path: Path) -> None:
    """Validate j_bio and u_discrete directly with Lucern's real validate_v2_atlas() (including 5% misconception ceiling)."""
    src_subjects = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "subjects"
    dst_subjects = tmp_path / "subjects"
    dst_subjects.mkdir()
    for sid in ("j_bio", "u_discrete"):
        shutil.copytree(src_subjects / sid, dst_subjects / sid)

    summary = validate_v2_atlas(tmp_path, check_bridges=False)
    assert summary["subjects"] == 2
    assert summary["kcs"] == 72
    assert summary["per_subject_ceilings"]["j_bio"] == 2
    assert summary["per_subject_ceilings"]["u_discrete"] == 2
