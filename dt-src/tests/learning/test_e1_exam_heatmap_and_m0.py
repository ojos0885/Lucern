"""Unit & contract tests for E1 Milestone T1: Exam Heatmap, 15/15 Cleanroom Pack, M0 6-Pack & 45 Dev-Text Cleanup."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

SRC_ROOT = Path(__file__).resolve().parents[2]
ATLAS_ROOT = SRC_ROOT / "deeptutor" / "learning" / "atlas"


# ---------------------------------------------------------------------------
# 1. Cold-Start, Headless & PDF Boundary AST Gates
# ---------------------------------------------------------------------------


def test_exam_heatmap_and_stem_placement_avoid_heavy_top_level_imports() -> None:
    targets = [
        *(SRC_ROOT / "deeptutor" / "services" / "exam_heatmap").glob("*.py"),
        SRC_ROOT / "deeptutor" / "learning" / "stem_placement.py",
    ]
    forbidden = {"sympy", "pypdfium2", "pdfplumber", "fitz", "jsonschema", "fastapi"}
    for path in targets:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in forbidden, f"{path.name} top-level imports {top!r}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                assert top not in forbidden, f"{path.name} top-level imports {top!r}"


def test_exam_heatmap_zero_bare_sqlite_connect_and_zero_direct_pdf_libs() -> None:
    for path in (SRC_ROOT / "deeptutor" / "services" / "exam_heatmap").glob("*.py"):
        src = path.read_text(encoding="utf-8")
        assert "sqlite3.connect(" not in src, f"Bare sqlite3.connect found in {path.name}"
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".", 1)[0] not in {"fitz", "pypdfium2", "pdfplumber"}
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".", 1)[0] not in {"fitz", "pypdfium2", "pdfplumber"}


def test_kaoyan_pack_loader_zero_io_on_import() -> None:
    code = (
        "import sys; "
        "import deeptutor.services.exam_heatmap as eh; "
        "import deeptutor.services.exam_heatmap.kaoyan_pack_loader as kl; "
        "assert kl._CACHED_PACK is None"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(SRC_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------------------
# 2. Cleanroom 15/15 Exam Pack & Hard Gates
# ---------------------------------------------------------------------------


def test_cleanroom_15_of_15_pack_counts_weights_and_atlas_validity() -> None:
    from deeptutor.learning.atlas.loader import get_atlas_registry
    from deeptutor.services.exam_heatmap.kaoyan_pack_loader import (
        clear_kaoyan_pack_cache,
        load_kaoyan_exam_pack,
    )

    clear_kaoyan_pack_cache()
    pack = load_kaoyan_exam_pack(validate=True)
    assert pack["pack_id"] == "kaoyan_exam_freq_5yr_2021_2025"
    assert pack["year_window"] == [2021, 2025]
    assert pack["cleanroom_attestation"]["papers_counted"] == {"M1": 5, "M2": 5, "M3": 5}

    reg = get_atlas_registry()
    total_entries = 0
    for track in ("M1", "M2", "M3"):
        tdata = pack["tracks"][track]
        assert tdata["paper_count"] == 5
        assert tdata["total_score_pool"] == 750
        entries = tdata["entries"]
        assert len(entries) == 110
        assert sum(e["points"] for e in entries) == pytest.approx(750.0)
        total_entries += len(entries)
        for entry in entries:
            assert entry["question_type"] in {"choice", "fill", "essay"}
            assert 2021 <= entry["exam_year"] <= 2025
            assert reg.get_kc(entry["mapped_kc_id"]) is not None
            for sec in entry["secondary_kc_ids"]:
                assert reg.get_kc(sec) is not None
            assert len(entry["kc_weights"]) == 1 + len(entry["secondary_kc_ids"])
            assert sum(entry["kc_weights"]) == pytest.approx(1.0, abs=1e-4)
        # Verify rollup weighted aggregation on a sample KC
        sample_kc = entries[0]["mapped_kc_id"]
        assert sample_kc in tdata["kc_rollups"]
        rollup = tdata["kc_rollups"][sample_kc]
        assert rollup["avg_score_per_year"] == pytest.approx(rollup["total_score_5yr"] / 5.0, abs=1e-3)
        assert rollup["share_of_total"] == pytest.approx(rollup["total_score_5yr"] / 750.0, abs=1e-4)
    assert total_entries == 330


def test_cleanroom_loader_rejects_pre_2021_and_blacklist_and_stems() -> None:
    from deeptutor.services.exam_heatmap.kaoyan_pack_loader import (
        CleanroomComplianceError,
        CleanroomYearViolationError,
        load_kaoyan_exam_pack,
        validate_cleanroom_pack,
    )

    base = load_kaoyan_exam_pack(validate=True)

    bad_year = copy.deepcopy(base)
    bad_year["tracks"]["M1"]["entries"][0]["exam_year"] = 2020
    with pytest.raises(CleanroomYearViolationError):
        validate_cleanroom_pack(bad_year)

    bad_stem = copy.deepcopy(base)
    bad_stem["tracks"]["M1"]["entries"][0]["stem"] = "leaked stem"
    with pytest.raises(CleanroomComplianceError):
        validate_cleanroom_pack(bad_stem)

    bad_teacher = copy.deepcopy(base)
    bad_teacher["tracks"]["M1"]["entries"][0]["cross_track_shared_group"] = "张宇押题"
    with pytest.raises(CleanroomComplianceError):
        validate_cleanroom_pack(bad_teacher)

    bad_kc = copy.deepcopy(base)
    bad_kc["tracks"]["M1"]["entries"][0]["mapped_kc_id"] = "u_calc.nonexistent.kc"
    with pytest.raises(CleanroomComplianceError):
        validate_cleanroom_pack(bad_kc)


# ---------------------------------------------------------------------------
# 3. SQLite Store, CHECK Constraints, Preflight & User-Verified Lock
# ---------------------------------------------------------------------------


def test_sqlite_store_preflight_checks_and_verified_never_overwritten(tmp_path: Path) -> None:
    from deeptutor.services.diagnostics.sqlite_preflight import SUPPORTED_STORE_VERSIONS
    from deeptutor.services.exam_heatmap.store import ExamHeatmapStore
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    assert SUPPORTED_STORE_VERSIONS.get("exam_heatmap") == 1

    db_path = tmp_path / "learning" / "exam_heatmap" / "exam_heatmap.sqlite3"
    store = ExamHeatmapStore(db_path)

    # All 6 tables present
    with open_sqlite(db_path) as conn:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert {
            "exam_paper_sets",
            "exam_paper_set_members",
            "exam_parse_jobs",
            "exam_parse_page_checkpoints",
            "exam_freq_evidence",
            "exam_roi_snapshots",
        } <= tables

        # Dirty CHECK values rejected
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO exam_paper_sets (
                    set_id, name, target_scope_kind, target_scope_id, kaoyan_track, created_at, updated_at
                ) VALUES ('bad_1', 'Bad', 'invalid_scope', 'u_calc', 'M1', 1.0, 1.0)
                """
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO exam_paper_sets (
                    set_id, name, target_scope_kind, target_scope_id, kaoyan_track, created_at, updated_at
                ) VALUES ('bad_2', 'Bad', 'atlas_subject', 'u_calc', 'M9', 1.0, 1.0)
                """
            )

    s = store.create_set(
        name="校内高数真题",
        target_scope_kind="atlas_subject",
        target_scope_id="u_calc",
        kaoyan_track="M1",
        members=[{"material_id": "rm_a1b2c3d4e5f6", "exam_year": 2024, "paper_label": "2024A"}],
    )
    set_id = s["set_id"]

    # Insert initial evidence
    store.upsert_parsed_evidence(
        set_id,
        [
            {
                "source_doc_id": "rm_a1b2c3d4e5f6",
                "filename": "2024A.pdf",
                "exam_year": 2024,
                "question_no": "1",
                "question_type": "choice",
                "page_1based": 1,
                "bbox_norm": [0.1, 0.2, 0.8, 0.3],
                "quote_snippet": "求极限",
                "points": 5.0,
                "points_source": "inferred_default",
                "mapped_kc_id": "u_calc.u01.t05.s2",
                "mapping_confidence": 0.60,
                "confidence_tier": "medium",
                "mapping_source": "deterministic_bm25",
            }
        ],
    )
    inbox = store.get_inbox(set_id)
    assert inbox["total_pending"] == 1
    ev_id = inbox["items"][0]["evidence_id"]

    # Manual rebind sets verified_by_user=1
    patched = store.patch_evidence(ev_id, mapped_kc_id="u_calc.u03.t08.s2", points=10.0)
    assert patched is not None
    assert patched["verified_by_user"] is True
    assert patched["confidence_tier"] == "high"
    assert patched["mapping_source"] == "user_verified"

    # Re-parse NEVER overwrites verified_by_user=1
    store.upsert_parsed_evidence(
        set_id,
        [
            {
                "source_doc_id": "rm_a1b2c3d4e5f6",
                "filename": "2024A.pdf",
                "exam_year": 2024,
                "question_no": "1",
                "question_type": "choice",
                "page_1based": 1,
                "bbox_norm": [0.1, 0.2, 0.8, 0.3],
                "quote_snippet": "求极限",
                "points": 5.0,
                "points_source": "inferred_default",
                "mapped_kc_id": "u_calc.u01.t01.s1",
                "mapping_confidence": 0.90,
                "confidence_tier": "high",
                "mapping_source": "deterministic_bm25",
            }
        ],
    )
    after = store.get_evidence(ev_id)
    assert after is not None
    assert after["mapped_kc_id"] == "u_calc.u03.t08.s2"
    assert after["points"] == 10.0
    assert after["verified_by_user"] is True


def test_store_explicit_user_and_workspace_scope_forwarding(tmp_path: Path) -> None:
    from deeptutor.services.exam_heatmap.store import ExamHeatmapStore

    store = ExamHeatmapStore(tmp_path / "scoped_heatmap.sqlite3")
    alice_set = store.create_set(
        name="Alice 高数真题",
        target_scope_kind="atlas_subject",
        target_scope_id="u_calc",
        kaoyan_track="M1",
        members=[{"material_id": "rm_alice_001", "exam_year": 2024, "paper_label": "2024"}],
        user_id="u_alice",
        workspace_id="ws_1",
    )
    assert alice_set["user_id"] == "u_alice"
    assert alice_set["workspace_id"] == "ws_1"
    assert alice_set["member_material_ids"] == ["rm_alice_001"]

    alice_listed = store.list_sets(
        scope_kind="atlas_subject",
        scope_id="u_calc",
        user_id="u_alice",
        workspace_id="ws_1",
    )
    assert len(alice_listed) == 1
    assert alice_listed[0]["set_id"] == alice_set["set_id"]
    assert alice_listed[0]["user_id"] == "u_alice"
    assert alice_listed[0]["workspace_id"] == "ws_1"

    # Cross-user / cross-workspace isolation
    assert store.list_sets(user_id="u_bob", workspace_id="ws_1") == []
    assert store.list_sets(user_id="u_alice", workspace_id="ws_2") == []
    with pytest.raises(PermissionError):
        store.get_set_summary(alice_set["set_id"], user_id="u_bob", workspace_id="ws_1")


# ---------------------------------------------------------------------------
# 4. PDF Segmenter: 2-Column XY-Cut, Cross-Page Buffer, Points, OCR Reuse
# ---------------------------------------------------------------------------


def test_pdf_segmenter_two_col_cross_page_points_and_ocr_cache(tmp_path: Path, monkeypatch) -> None:
    from deeptutor.reading import vision_ocr
    from deeptutor.services.exam_heatmap.ocr_port import (
        get_offline_ocr_port,
        register_offline_ocr_port,
    )
    from deeptutor.services.exam_heatmap.pdf_segmenter import (
        PdfExamSegmenter,
        flush_open_question_state,
        reorder_two_column_blocks,
    )
    from deeptutor.services.pdf_backend.types import PdfRect, TextBlock

    page_rect = PdfRect(0.0, 0.0, 1000.0, 1000.0)
    # Interleaved vertical y positions in left & right columns + header/footer margins
    blocks = [
        TextBlock("绝密★启用前 第1页", PdfRect(100, 10, 900, 40)),  # top margin y1 <= 0.06
        TextBlock("一、选择题：每小题 5 分", PdfRect(60, 100, 440, 140)),
        TextBlock("1. 设函数 f(x) 求极限 lim_{x->0} (tan x - sin x)/x^3", PdfRect(60, 160, 440, 260)),
        TextBlock("3. 计算不定积分 \\int x e^x dx 的原函数", PdfRect(560, 120, 940, 220)),
        TextBlock("2. 已知函数导数定义 (1) 求左导数 (2) 求右导数", PdfRect(60, 300, 440, 420)),
        TextBlock("4. 证明罗尔定理在本题中的应用 (本题满分 12 分)", PdfRect(560, 320, 940, 620)),
        TextBlock("① 辅助函数构造思路", PdfRect(60, 500, 440, 860)),
        TextBlock("5. 求幂级数的收敛域与和函数", PdfRect(560, 660, 940, 860)),
        TextBlock("第 1 页 共 2 页", PdfRect(300, 960, 700, 990)),  # bottom margin y0 >= 0.94
    ]
    reordered = reorder_two_column_blocks(blocks, page_rect)
    texts = [b.text for b in reordered]
    assert all("绝密" not in t and "共 2 页" not in t for t in texts)
    # Left column items (1, 2, ①) must precede right column items (3, 4, 5)
    idx_1 = next(i for i, t in enumerate(texts) if t.startswith("1."))
    idx_2 = next(i for i, t in enumerate(texts) if t.startswith("2."))
    idx_3 = next(i for i, t in enumerate(texts) if t.startswith("3."))
    idx_4 = next(i for i, t in enumerate(texts) if t.startswith("4."))
    idx_5 = next(i for i, t in enumerate(texts) if t.startswith("5."))
    assert idx_1 < idx_2 < idx_3 < idx_4 < idx_5

    # Cross-page OpenQuestionBuffer + OCR cache reuse + 7-key ocr_signals (no text_char_count!)
    reading_root = tmp_path / "reading"
    reading_root.mkdir(parents=True)
    source_hash = "abcdef1234567890"
    cache = vision_ocr.VisionOcrCache(reading_root / "ai_artifact_cache.sqlite3")
    cache.put(
        content_id=source_hash,
        page_no=2,
        bbox_key="full",
        page_hash=source_hash,
        ocr_markdown="（接第1页）(2) 证明中值存在\n5. 求级数 \\sum x^n/n 的收敛域。",
        model_used="test_vlm",
    )

    fake_manifest = SimpleNamespace(
        material_id="rm_abcdef123456",
        source_hash=source_hash,
        revision=1,
        extractor="pdfium",
    )
    fake_store = SimpleNamespace(
        root=reading_root,
        revision_unit_text=lambda *args, **kwargs: "",
    )

    page1 = SimpleNamespace(
        rect=page_rect,
        extract_text=lambda: "一、解答题\n4. 设 f(x) 在 [0,1] 上连续，(1) 求极限 \\lim_{x->0} f(x)",
        ocr_signals=lambda: {
            "image_area_ratio": 0.0,
            "full_page_image_flag": 0.0,
            "drawings_count": 0.0,
            "horizontal_rule_ratio": 0.0,
            "bbox_overlap_ratio": 0.0,
            "math_font_ratio": 0.1,
            "missing_tounicode_font_ratio": 0.0,
        },
        text_blocks=lambda: [
            TextBlock("一、解答题", PdfRect(80, 100, 900, 140)),
            TextBlock("4. 设 f(x) 在 [0,1] 上连续，(1) 求极限 \\lim_{x->0} f(x)", PdfRect(80, 160, 900, 400)),
        ],
    )
    page2 = SimpleNamespace(
        rect=page_rect,
        extract_text=lambda: "",  # Would need OCR if cache didn't hit
        ocr_signals=lambda: {
            "image_area_ratio": 0.95,
            "full_page_image_flag": 1.0,
            "drawings_count": 0.0,
            "horizontal_rule_ratio": 0.0,
            "bbox_overlap_ratio": 0.0,
            "math_font_ratio": 0.0,
            "missing_tounicode_font_ratio": 0.0,
        },
        text_blocks=lambda: [],
    )
    # Page 3: scanned page with NO cache and NO OfflineOcrPort -> needs_ocr
    page3 = SimpleNamespace(
        rect=page_rect,
        extract_text=lambda: "",
        ocr_signals=lambda: {
            "image_area_ratio": 0.98,
            "full_page_image_flag": 1.0,
            "drawings_count": 0.0,
            "horizontal_rule_ratio": 0.0,
            "bbox_overlap_ratio": 0.0,
            "math_font_ratio": 0.0,
            "missing_tounicode_font_ratio": 0.0,
        },
        text_blocks=lambda: [],
        render_png=lambda dpi=144: b"fakepng",
    )

    seg = PdfExamSegmenter(reading_store=fake_store, use_offline_ocr_if_available=True)
    state: dict = {}
    out1, flushed1 = seg.process_page(page1, page_1based=1, material_id="rm_abcdef123456", manifest=fake_manifest, state=state)
    assert out1.page_status == "done"
    assert flushed1 == []  # Question 4 stays open in buffer

    out2, flushed2 = seg.process_page(page2, page_1based=2, material_id="rm_abcdef123456", manifest=fake_manifest, state=state)
    assert out2.page_status == "done"
    assert out2.reused_ocr_cache is True
    assert len(flushed2) == 1
    q4 = flushed2[0]
    assert q4.question_no == "4"
    assert q4.page_1based == 1
    assert q4.continuation_pages == [2]
    assert "(2)" in q4.text
    assert q4.points == 10.0
    assert q4.points_source == "inferred_default"
    assert q4.bbox_norm is not None

    q5 = flush_open_question_state(state)
    assert q5 is not None and q5.question_no == "5"

    # Page 3 without OfflineOcrPort -> needs_ocr
    prev_port = get_offline_ocr_port()
    register_offline_ocr_port(None)
    try:
        out3, _ = seg.process_page(page3, page_1based=3, material_id="rm_abcdef123456", manifest=fake_manifest, state={})
        assert out3.page_status == "needs_ocr"
        assert out3.ocr_reason == "full_page_image_flag"
    finally:
        register_offline_ocr_port(prev_port)


def test_section_header_without_per_item_points_resets_previous_section_points() -> None:
    from deeptutor.services.exam_heatmap.pdf_segmenter import (
        PdfExamSegmenter,
        flush_open_question_state,
    )
    from deeptutor.services.pdf_backend.types import PdfRect, TextBlock

    page_rect = PdfRect(0.0, 0.0, 1000.0, 1000.0)
    page = SimpleNamespace(
        rect=page_rect,
        extract_text=lambda: (
            "一、选择题：每小题 5 分\n"
            "1. 已知极限存在求值\n"
            "三、解答题（共 70 分）\n"
            "17. 设函数 f(x) 在闭区间上连续，计算定积分"
        ),
        ocr_signals=lambda: {
            "image_area_ratio": 0.0,
            "full_page_image_flag": 0.0,
            "drawings_count": 0.0,
            "horizontal_rule_ratio": 0.0,
            "bbox_overlap_ratio": 0.0,
            "math_font_ratio": 0.1,
            "missing_tounicode_font_ratio": 0.0,
        },
        text_blocks=lambda: [
            TextBlock("一、选择题：每小题 5 分", PdfRect(80, 100, 900, 140)),
            TextBlock("1. 已知极限存在求值（题目内容足够长避免触发扫描页）", PdfRect(80, 160, 900, 240)),
            TextBlock("三、解答题（共 70 分）", PdfRect(80, 280, 900, 320)),
            TextBlock("17. 设函数 f(x) 在闭区间上连续，计算定积分", PdfRect(80, 350, 900, 480)),
        ],
    )
    seg = PdfExamSegmenter(reading_store=None, use_offline_ocr_if_available=False)
    state: dict = {}
    out, flushed = seg.process_page(page, page_1based=1, material_id=None, manifest=None, state=state)
    assert out.page_status == "done"
    q17 = flush_open_question_state(state)
    all_qs = [*flushed, *([q17] if q17 is not None else [])]
    by_no = {q.question_no: q for q in all_qs}
    assert by_no["1"].points == 5.0
    assert by_no["1"].points_source == "section_header"
    assert by_no["17"].question_type == "essay"
    assert by_no["17"].points == 10.0
    assert by_no["17"].points_source == "inferred_default"


# ---------------------------------------------------------------------------
# 5. Worker Concurrency (409), ResourceGuard Pause/Resume & Cancel
# ---------------------------------------------------------------------------


def test_worker_concurrency_resource_guard_pause_resume_and_cancel(tmp_path: Path) -> None:
    # Create a real 3-page PDF using pypdf inside test fixture setup
    from pypdf import PdfWriter

    from deeptutor.services.exam_heatmap.store import ExamHeatmapStore, ParseJobConflictError
    from deeptutor.services.exam_heatmap.worker import ExamParseWorker

    pdf_path = tmp_path / "sample_exam.pdf"
    doc = PdfWriter()
    for _ in range(3):
        doc.add_blank_page(595, 842)
    doc.write(str(pdf_path))
    doc.close()

    store = ExamHeatmapStore(tmp_path / "exam_heatmap.sqlite3")
    s = store.create_set(
        name="Test Set",
        target_scope_kind="atlas_subject",
        target_scope_id="u_calc",
        kaoyan_track="M1",
        members=[{"material_id": "rm_112233445566", "exam_year": 2024, "paper_label": "S1"}],
    )
    job = store.create_parse_job(s["set_id"], total_pages=3)

    # max_concurrent_jobs = 1 -> conflict error
    with pytest.raises(ParseJobConflictError) as exc_info:
        store.create_parse_job(s["set_id"], total_pages=3)
    assert exc_info.value.active_job_id == job["job_id"]

    # ResourceGuard CRITICAL pauses cleanly with checkpoints
    worker = ExamParseWorker()
    critical_guard = SimpleNamespace(level="CRITICAL")
    res_paused = worker.run_job_sync(
        job["job_id"],
        store=store,
        allow_llm_disambig=False,
        pdf_path_override={"rm_112233445566": pdf_path},
        guard=critical_guard,
    )
    assert res_paused["status"] == "paused_memory"
    assert res_paused["can_resume"] is True

    # Resume with NORMAL guard finishes all 3 pages
    normal_guard = SimpleNamespace(level="NORMAL")
    res_done = worker.resume_job(
        job["job_id"],
        store=store,
        run_async=False,
        allow_llm_disambig=False,
        pdf_path_override={"rm_112233445566": pdf_path},
        guard=normal_guard,
    )
    assert res_done["status"] == "completed"
    assert res_done["processed_pages"] == 3

    # Cooperative cancel on a queued job takes effect immediately (<1s)
    job2 = store.create_parse_job(s["set_id"], total_pages=3)
    t0 = time.monotonic()
    cancelled = worker.cancel_job(job2["job_id"], store=store)
    assert time.monotonic() - t0 < 1.0
    assert cancelled is not None and cancelled["status"] == "cancelled"


def test_worker_page_timeout_does_not_hang_and_records_failed_checkpoint(
    tmp_path: Path, monkeypatch
) -> None:
    import threading

    from pypdf import PdfWriter

    from deeptutor.services.exam_heatmap.pdf_segmenter import PdfExamSegmenter
    from deeptutor.services.exam_heatmap.store import ExamHeatmapStore
    from deeptutor.services.exam_heatmap.worker import ExamParseWorker

    pdf_path = tmp_path / "slow_exam.pdf"
    doc = PdfWriter()
    doc.add_blank_page(595, 842)
    doc.write(str(pdf_path))
    doc.close()

    store = ExamHeatmapStore(tmp_path / "exam_heatmap_timeout.sqlite3")
    s = store.create_set(
        name="Timeout Set",
        target_scope_kind="atlas_subject",
        target_scope_id="u_calc",
        kaoyan_track="M1",
        members=[{"material_id": "rm_998877665544", "exam_year": 2024, "paper_label": "Slow"}],
    )
    job = store.create_parse_job(s["set_id"], total_pages=1)

    release_ev = threading.Event()

    def _hung_process_page(*args, **kwargs):
        release_ev.wait(timeout=3.0)
        raise RuntimeError("should have timed out")

    monkeypatch.setattr(PdfExamSegmenter, "process_page", _hung_process_page)
    worker = ExamParseWorker(per_page_timeout_s=0.1)
    t0 = time.monotonic()
    try:
        res = worker.run_job_sync(
            job["job_id"],
            store=store,
            allow_llm_disambig=False,
            pdf_path_override={"rm_998877665544": pdf_path},
            guard=SimpleNamespace(level="NORMAL"),
        )
        elapsed = time.monotonic() - t0
    finally:
        release_ev.set()

    assert elapsed < 1.0, f"ThreadPoolExecutor hung on exit: elapsed={elapsed:.2f}s"
    assert res["processed_pages"] == 1
    assert "timed out" in str(res.get("last_error") or "")
    cps = store.get_page_checkpoints(job["job_id"])
    assert len(cps) == 1
    assert cps[0]["page_status"] == "failed"


# ---------------------------------------------------------------------------
# 6. KC Mapper, ROI Engine, Dual-Enum M_honest, MECE 4-Quadrant & API Router
# ---------------------------------------------------------------------------


def test_kc_mapper_stage1_and_stage2_constraints() -> None:
    from pydantic import ValidationError
    from deeptutor.services.exam_heatmap.kc_mapper import (
        LlmKcDisambigOutput,
        map_question_to_kc,
    )

    # Stage 2 schema physically rejects points / exam_year / freq
    with pytest.raises(ValidationError):
        LlmKcDisambigOutput.model_validate({"selected_kc_id": "u_calc.u03.t08.s2", "points": 10.0})
    with pytest.raises(ValidationError):
        LlmKcDisambigOutput.model_validate({"selected_kc_id": "u_calc.u03.t08.s2", "freq": 5})

    res = map_question_to_kc(
        "求极限 \\lim_{x\\to 0} \\frac{\\tan x - \\sin x}{x^3}，使用泰勒展开",
        scope_kind="atlas_subject",
        scope_id="u_calc",
        allow_llm_disambig=False,
    )
    assert len(res["top_candidates"]) == 8
    assert res["mapped_kc_id"] is not None
    assert 0.0 <= res["mapping_confidence"] <= 1.0


def test_roi_engine_mece_quadrants_dual_enum_and_p95_guard(tmp_path: Path) -> None:
    from deeptutor.services.exam_heatmap.roi_engine import (
        classify_mece_quadrant,
        compute_exam_overlay,
        compute_honest_mastery,
    )
    from deeptutor.services.exam_heatmap.store import ExamHeatmapStore

    # Dual-enum M_honest checks
    assert compute_honest_mastery("self_claimed", 0.95) == pytest.approx(0.45)
    assert compute_honest_mastery("misconception_active", 0.90) == pytest.approx(0.35)
    assert compute_honest_mastery("learning", 0.85) == pytest.approx(0.55)
    assert compute_honest_mastery("provisional_mastered", 0.92) == pytest.approx(0.78)
    assert compute_honest_mastery("placement_provisional", 0.90) == pytest.approx(0.65)
    assert compute_honest_mastery("practiced_assisted", 0.90) == pytest.approx(0.55)
    assert compute_honest_mastery("mastered_fresh", 0.92) == pytest.approx(0.92)
    assert compute_honest_mastery("verified_mastered", 0.92) == pytest.approx(0.92)
    assert compute_honest_mastery("unseen", 0.80) == 0.0

    # Strict MECE 4-quadrant exhaustive check including W < W_high & M >= 0.75
    assert classify_mece_quadrant(exam_weight=0.60, honest_mastery=0.50, fsrs_retrievability=0.90) == "Q1_goldmine"
    assert classify_mece_quadrant(exam_weight=0.60, honest_mastery=0.85, fsrs_retrievability=0.70) == "Q2_guard"
    assert classify_mece_quadrant(exam_weight=0.60, honest_mastery=0.85, fsrs_retrievability=0.95, is_overconfident_cbm=True) == "Q2_guard"
    assert classify_mece_quadrant(exam_weight=0.60, honest_mastery=0.85, fsrs_retrievability=0.90, is_overconfident_cbm=False) == "Q4_ballast"
    assert classify_mece_quadrant(exam_weight=0.20, honest_mastery=0.40, fsrs_retrievability=0.90) == "Q3_defer"
    assert classify_mece_quadrant(exam_weight=0.20, honest_mastery=0.85, fsrs_retrievability=0.60) == "Q4_ballast"

    # P95 <= 0 guard on empty user set in user_set_only mode
    store = ExamHeatmapStore(tmp_path / "eh.sqlite3")
    empty_set = store.create_set(
        name="Empty Set",
        target_scope_kind="atlas_subject",
        target_scope_id="u_calc",
    )
    overlay_empty = compute_exam_overlay(
        scope_kind="atlas_subject",
        scope_id="u_calc",
        track="M1",
        set_id=empty_set["set_id"],
        mode="user_set_only",
        store=store,
        cognition_db_path=tmp_path / "missing_chat.db",
    )
    assert all(v["exam_weight"] == 0.0 and v["heat_level"] == 0 for v in overlay_empty["kc_heat"].values())

    # Official M1 overlay produces non-zero heat & MECE sum == total u_calc KCs
    overlay_off = compute_exam_overlay(
        scope_kind="atlas_subject",
        scope_id="u_calc",
        track="M1",
        mode="official_only",
        store=store,
        cognition_db_path=tmp_path / "missing_chat.db",
    )
    qs = overlay_off["quadrant_summary"]
    total_q = qs["Q1_goldmine"] + qs["Q2_guard"] + qs["Q3_defer"] + qs["Q4_ballast"]
    assert total_q == len(overlay_off["kc_heat"])
    assert any(v["heat_level"] == 4 for v in overlay_off["kc_heat"].values())
    assert "u_calc.u01" in overlay_off["unit_heat"]
    assert "函数、极限与连续" in overlay_off["unit_heat"]["u_calc.u01"]["unit_name_zh"]
    assert overlay_off["kc_heat"]["u_calc.u01.t01.s1"]["unit_id"] == "u_calc.u01"
    assert all(bool(u.get("unit_name_zh")) for u in overlay_off["unit_heat"].values())
    assert all(bool(k.get("unit_id")) for k in overlay_off["kc_heat"].values())


def test_exam_heatmap_router_contracts_and_anchor(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers.learning.exam_heatmap import router
    from deeptutor.services.exam_heatmap.store import ExamHeatmapStore

    db_path = tmp_path / "exam_heatmap.sqlite3"
    monkeypatch.setattr(
        "deeptutor.services.exam_heatmap.store.default_exam_heatmap_db_path",
        lambda: db_path,
    )
    monkeypatch.setattr("deeptutor.multi_user.learning_access.assert_learning_material", lambda *a, **kw: None)

    app = FastAPI()
    app.include_router(router, prefix="/api/mastery-paths/exam-heatmap")
    client = TestClient(app)

    r_set = client.post(
        "/api/mastery-paths/exam-heatmap/sets",
        json={
            "name": "高数期末",
            "target_scope_kind": "atlas_subject",
            "target_scope_id": "u_calc",
            "kaoyan_track": "M1",
            "members": [{"material_id": "rm_aabbccddeeff", "exam_year": 2024, "paper_label": "2024A"}],
        },
    )
    assert r_set.status_code == 201
    set_json = r_set.json()
    assert set_json["member_material_ids"] == ["rm_aabbccddeeff"]
    set_id = set_json["set_id"]

    # Seed one high-confidence item and verify PdfPreciseAnchor on /overlay
    st = ExamHeatmapStore(db_path)
    st.upsert_parsed_evidence(
        set_id,
        [
            {
                "evidence_id": "ev_anchor_test_1",
                "source_doc_id": "rm_aabbccddeeff",
                "filename": "2024A.pdf",
                "exam_year": 2024,
                "question_no": "1",
                "question_type": "choice",
                "page_1based": 2,
                "bbox_norm": [0.09, 0.31, 0.88, 0.42],
                "quote_snippet": "求极限 " + ("x" * 250),
                "points": 5.0,
                "points_source": "explicit",
                "mapped_kc_id": "u_calc.u03.t08.s2",
                "mapping_confidence": 0.92,
                "confidence_tier": "high",
                "mapping_source": "deterministic_bm25",
            }
        ],
    )

    r_ov = client.get(
        f"/api/mastery-paths/exam-heatmap/overlay?scope_kind=atlas_subject&scope_id=u_calc&track=M1&set_id={set_id}&mode=blended"
    )
    assert r_ov.status_code == 200
    ov = r_ov.json()
    kc_item = ov["kc_heat"]["u_calc.u03.t08.s2"]
    assert kc_item["kc_name"] != ""
    assert len(kc_item["user_evidence"]) == 1
    anchor = kc_item["user_evidence"][0]["pdf_anchor"]
    assert anchor["anchor_version"] == "1.0"
    assert anchor["bbox_norm"] == [0.09, 0.31, 0.88, 0.42]
    assert anchor["bbox_grid_1000"] == [90, 310, 880, 420]
    assert anchor["bbox_space"] == "normalised"
    assert len(anchor["quote"]) <= 200
    assert anchor["source_kind"] == "exam_evidence"
    assert anchor["source_ref_id"] == "ev_anchor_test_1"

    # Scope ownership check: another user/workspace receives 403
    monkeypatch.setattr(
        "deeptutor.services.exam_heatmap.store.resolve_scope_keys",
        lambda *a, **kw: ("other_user", "default"),
    )
    assert client.get(f"/api/mastery-paths/exam-heatmap/sets/{set_id}/inbox").status_code == 403
    assert client.get(
        f"/api/mastery-paths/exam-heatmap/overlay?scope_kind=atlas_subject&scope_id=u_calc&track=M1&set_id={set_id}&mode=blended"
    ).status_code == 403
    assert (
        client.patch(
            "/api/mastery-paths/exam-heatmap/evidence/ev_anchor_test_1",
            json={"points": 6.0},
        ).status_code
        == 403
    )

    # Restore scope, test material ACL on PATCH /evidence/{id}
    monkeypatch.setattr(
        "deeptutor.services.exam_heatmap.store.resolve_scope_keys",
        lambda *a, **kw: ("local", "default"),
    )
    def _deny_mat(*a, **kw):
        raise PermissionError("material denied")
    monkeypatch.setattr("deeptutor.multi_user.learning_access.assert_learning_material", _deny_mat)
    assert (
        client.patch(
            "/api/mastery-paths/exam-heatmap/evidence/ev_anchor_test_1",
            json={"points": 6.0},
        ).status_code
        == 403
    )

    r_m0 = client.get("/api/mastery-paths/exam-heatmap/m0-pack?subject_id=u_calc")
    assert r_m0.status_code == 200
    assert r_m0.json()["max_items"] == 6
    assert len(r_m0.json()["items"]) == 6


# ---------------------------------------------------------------------------
# 7. M0 6-Pack Validity, Stem Placement / Review Workbench & 45 Dev-Text Gate
# ---------------------------------------------------------------------------


def test_m0_6pack_validity_and_integration() -> None:
    from deeptutor.learning.atlas.loader import get_atlas_registry
    from deeptutor.learning.stem_placement import get_m0_legal_anchor_kc_ids, load_m0_micro_pack
    from deeptutor.services.practice.review_workbench import _load_m0_micro_pack_summary

    pack = load_m0_micro_pack("u_calc")
    assert pack is not None
    assert pack["max_items"] == 6
    assert len(pack["items"]) == 6

    reg = get_atlas_registry()
    for item in pack["items"]:
        anchor = item["anchor_atlas_kc_id"]
        if anchor is not None:
            assert reg.get_kc(anchor) is not None
        for kid in item["related_atlas_kc_ids"]:
            assert reg.get_kc(kid) is not None
        for kid in item["consumer_u_calc_kc_ids"]:
            assert reg.get_kc(kid) is not None

    legal_anchors = get_m0_legal_anchor_kc_ids("u_calc", registry=reg)
    assert legal_anchors == [
        "h_math.u04.t07.s2",
        "h_math.u01.t07.s2",
        "h_math.u12.t08.s2",
        "h_math.u10.t05.s2",
    ]
    summary = _load_m0_micro_pack_summary("u_calc")
    assert summary is not None
    assert summary["item_count"] == 6


def test_atlas_zero_dev_text_leaks_and_preserve_jacobian() -> None:
    leak_re = re.compile(
        r"【缺口[①-⑩\d]+】|\[补缺\]|【补缺】|（补缺）|\[整章补齐\]|\[修正[^\]]*\]|（修正[^）]*）|pep_2012|\bM0[:：]|现仓"
    )
    for subj in ("u_calc", "u_linalg", "u_prob"):
        plan_path = ATLAS_ROOT / "subjects" / subj / "curriculum_plan.json"
        text = plan_path.read_text(encoding="utf-8")
        json.loads(text)
        assert not leak_re.search(text), f"Dev text leak found in {subj}/curriculum_plan.json"

    u_calc_text = (ATLAS_ROOT / "subjects" / "u_calc" / "curriculum_plan.json").read_text(encoding="utf-8")
    # The current calculus unit states the actual substitution conditions.
    assert "雅可比绝对值" in u_calc_text
    assert "雅可比因子 $r$" in u_calc_text
