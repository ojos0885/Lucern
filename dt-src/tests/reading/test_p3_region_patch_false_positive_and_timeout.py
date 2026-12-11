"""Track T4 regression tests: PDF region patch false positives, stale prune, and fast timeout."""

from __future__ import annotations

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
from typing import Any

import pytest

from deeptutor.reading.region_patches import (
    DEFAULT_REGION_REFINE_TIMEOUT_SEC,
    RegionPatchStore,
    _detect_multicolumn_tables,
    detect_and_list_page_patches,
    detect_page_low_confidence_regions,
    refine_region_patch,
)
from deeptutor.reading.store import ReadingStore
from deeptutor.services.ocr import formula_onnx, umi_ocr
from tests._pdf_fixtures import PdfFixture


def _blk(x0: float, y0: float, x1: float, y1: float, text: str) -> Any:
    return SimpleNamespace(bbox=SimpleNamespace(x0=x0, y0=y0, x1=x1, y1=y1), text=text)


def _rule(x0: float, y0: float, x1: float, y1: float) -> dict[str, Any]:
    return {
        "stroked": True,
        "filled": False,
        "bbox": SimpleNamespace(x0=x0, y0=y0, x1=x1, y1=y1, width=x1 - x0, height=y1 - y0),
    }


def _make_flash_attention_algorithm_pdf(path: Path) -> Path:
    """Simulate a clean native 2-column math + Algorithm 2 PDF page (C1_FlashAttention p.7 pattern)."""
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        # Algorithm 2 top rule + header rule (2-line bar height < 0.08) + bottom rule > 0.10 below
        p.draw_line((55, 70), (540, 70))
        p.text((60, 86), "Algorithm 2: FlashAttention-2 Forward Pass", fontsize=11)
        p.draw_line((55, 96), (540, 96))
        p.text((60, 118), "Require: Matrices Q, K, V in HBM, block sizes B_c, B_r.", fontsize=10)
        p.text((60, 138), "1: Divide Q into T_r blocks and K, V into T_c blocks.", fontsize=10)
        p.text((60, 158), "2: For j = 1 to T_c do load K_j, V_j from HBM to SRAM.", fontsize=10)
        p.text((60, 178), "3: On chip compute S_ij = Q_i K_j^T and rescale output O_i.", fontsize=10)
        p.draw_line((55, 220), (540, 220))

        # Two-column dense prose + clean inline math below
        p.text((55, 270), "Theorem 1: IO Complexity Bound", fontsize=11)
        p.text((55, 290), "For sequence length N and SRAM size M, total HBM accesses scale cleanly.", fontsize=10)
        p.text((310, 270), "Section 3.2 Memory Hierarchy", fontsize=11)
        p.text((310, 290), "Each tile fits inside on-chip SRAM without intermediate materialization.", fontsize=10)
        doc.save(path)
    return path


def test_algorithm_theorem_header_bars_and_c1_flashattention_p7_zero_fp(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")
    pdf_path = _make_flash_attention_algorithm_pdf(tmp_path / "flash_p7.pdf")
    manifest = store.ingest(pdf_path, filename="flash_p7.pdf")

    regions = detect_page_low_confidence_regions(store, manifest.material_id, 1)
    assert regions == []
    listed = detect_and_list_page_patches(store, manifest.material_id, 1)
    assert listed["patches"] == []

    # Direct _detect_multicolumn_tables checks for Algorithm/Theorem/Abstract/Listing bars,
    # thin 2-line non-numeric bars, <20 char inline math micro-blocks, and <=0.12 native vector overlap.
    clean_signals = {
        "image_area_ratio": 0.0,
        "full_page_image_flag": 0.0,
        "missing_tounicode_font_ratio": 0.0,
        "bbox_overlap_ratio": 0.09,
    }

    # 1) Algorithm 2 two-line header bar (height < 0.08) + even elevated page overlap (0.15) -> 0 patches
    algo_rules = [_rule(55, 70, 540, 71), _rule(55, 96, 540, 97)]
    algo_blocks = [_blk(60, 76, 360, 92, "Algorithm 2: FlashAttention-2 Forward Pass")]
    assert (
        _detect_multicolumn_tables(
            algo_blocks,
            {"paths": algo_rules},
            {**clean_signals, "bbox_overlap_ratio": 0.15},
            595.0,
            842.0,
        )
        == []
    )

    # 2) Theorem / Abstract / Listing / Appendix enclosed boxes -> 0 patches
    for header in ("Abstract", "Theorem 1", "Lemma 2", "Proof", "Listing 3", "Appendix A"):
        hdr_rules = [_rule(55, 100, 540, 101), _rule(55, 145, 540, 146), _rule(55, 200, 540, 201)]
        hdr_blocks = [
            _blk(60, 112, 420, 128, f"{header}: Clean academic section block"),
            _blk(60, 160, 480, 180, "Body lines stay left-aligned without multi-column numeric grids."),
        ]
        assert (
            _detect_multicolumn_tables(
                hdr_blocks,
                {"paths": hdr_rules},
                {**clean_signals, "bbox_overlap_ratio": 0.15},
                595.0,
                842.0,
            )
            == []
        )

    # 3) Thin 2-line bar (<0.08 height) without table caption or numeric multi-column traits -> 0 patches
    thin_bar_rules = [_rule(55, 100, 540, 101), _rule(55, 140, 540, 141)]
    thin_bar_blocks = [_blk(60, 112, 400, 128, "Section 4 Experimental Setup Overview")]
    assert (
        _detect_multicolumn_tables(
            thin_bar_blocks,
            {"paths": thin_bar_rules},
            {**clean_signals, "bbox_overlap_ratio": 0.15},
            595.0,
            842.0,
        )
        == []
    )

    # 4) Short (<20 char) inline math micro-blocks contained inside/overlapping prose inside ruled box
    #    plus clean native vector overlap_ratio=0.09 (<= 0.12) -> 0 patches
    micro_rules = [
        _rule(55, 100, 540, 101),
        _rule(55, 130, 540, 131),
        _rule(55, 210, 540, 211),
    ]
    micro_blocks = [
        _blk(60, 108, 300, 122, "Table 3: Memory Access Summary"),
        _blk(60, 142, 420, 158, "Standard attention materializes the full matrix in HBM"),
        _blk(240, 144, 265, 156, "Q_i"),  # < 20 chars contained inside line above
        _blk(300, 144, 330, 156, "K_j^T"),  # < 20 chars contained inside line above
        _blk(315, 144, 345, 156, "O_i"),  # < 20 chars overlapping K_j^T
    ]
    assert (
        _detect_multicolumn_tables(
            micro_blocks,
            {"paths": micro_rules},
            clean_signals,
            595.0,
            842.0,
        )
        == []
    )


def test_real_corrupted_table_low_tounicode_and_high_overlap_still_detected() -> None:
    rules = [
        _rule(55, 90, 540, 91),
        _rule(55, 118, 540, 119),
        _rule(55, 195, 540, 196),
    ]
    blocks = [
        _blk(60, 68, 320, 82, "Table 2: Benchmark Latency (ms)"),
        _blk(70, 100, 180, 112, "Kernel Variant"),
        _blk(290, 100, 390, 112, "Seq 4k"),
        _blk(430, 100, 520, 112, "Seq 16k"),
        _blk(70, 136, 200, 150, "FlashAttention-2"),
        _blk(290, 136, 350, 150, "12.4"),
        _blk(430, 136, 490, 150, "48.9"),
    ]

    # Case A: Clean native vector page with overlap_ratio <= 0.12 -> 0 patches
    assert (
        _detect_multicolumn_tables(
            blocks,
            {"paths": rules},
            {
                "image_area_ratio": 0.0,
                "full_page_image_flag": 0.0,
                "missing_tounicode_font_ratio": 0.0,
                "bbox_overlap_ratio": 0.09,
            },
            595.0,
            842.0,
        )
        == []
    )

    # Case B: Missing ToUnicode (> 0.01) with moderate overlap_ratio (0.08 > 0.05) -> detected!
    low_tounicode = _detect_multicolumn_tables(
        blocks,
        {"paths": rules},
        {
            "image_area_ratio": 0.0,
            "full_page_image_flag": 0.0,
            "missing_tounicode_font_ratio": 0.15,
            "bbox_overlap_ratio": 0.08,
        },
        595.0,
        842.0,
    )
    assert len(low_tounicode) == 1
    assert low_tounicode[0]["region_kind"] == "table_multicolumn"

    # Case C: Clean native vector page with severe overlap_ratio > 0.12 -> detected!
    severe_overlap = _detect_multicolumn_tables(
        blocks,
        {"paths": rules},
        {
            "image_area_ratio": 0.0,
            "full_page_image_flag": 0.0,
            "missing_tounicode_font_ratio": 0.0,
            "bbox_overlap_ratio": 0.15,
        },
        595.0,
        842.0,
    )
    assert len(severe_overlap) == 1

    # Case D: Genuine >=20 char block overlap -> detected!
    long_overlap_blocks = [
        _blk(60, 68, 320, 82, "Table 2: Benchmark Latency (ms)"),
        _blk(70, 136, 360, 154, "FlashAttention-2 baseline column entry one"),
        _blk(90, 138, 380, 156, "Overlapping garbled second column text line"),
    ]
    long_overlap = _detect_multicolumn_tables(
        long_overlap_blocks,
        {"paths": rules},
        {
            "image_area_ratio": 0.0,
            "full_page_image_flag": 0.0,
            "missing_tounicode_font_ratio": 0.0,
            "bbox_overlap_ratio": 0.0,
        },
        595.0,
        842.0,
    )
    assert len(long_overlap) == 1


def test_prune_obsolete_detected_patches_on_reload_preserves_reviewed_rows(
    tmp_path: Path,
) -> None:
    store = ReadingStore(tmp_path / "reading")
    pdf_path = _make_flash_attention_algorithm_pdf(tmp_path / "clean_reload.pdf")
    manifest = store.ingest(pdf_path, filename="clean_reload.pdf")

    patch_store = RegionPatchStore(store)
    sha = str(manifest.source_hash or manifest.material_id)
    seed_rows = [
        {
            "patch_id": "stale_fp_detected",
            "region_kind": "table_multicolumn",
            "bbox": [0.1, 0.1, 0.9, 0.2],
            "anchor_block_hashes": ["h_fp"],
            "original_excerpt": "Algorithm 2 false positive",
            "anomaly_score_before": 0.5,
            "source_sha256": sha,
        },
        {
            "patch_id": "kept_pending_review",
            "region_kind": "formula",
            "bbox": [0.1, 0.3, 0.5, 0.4],
            "anchor_block_hashes": ["h_pr"],
            "original_excerpt": "pending row",
            "anomaly_score_before": 0.6,
            "source_sha256": sha,
        },
        {
            "patch_id": "kept_confirmed",
            "region_kind": "formula",
            "bbox": [0.1, 0.5, 0.5, 0.6],
            "anchor_block_hashes": ["h_cf"],
            "original_excerpt": "confirmed row",
            "anomaly_score_before": 0.6,
            "source_sha256": sha,
        },
        {
            "patch_id": "kept_dismissed",
            "region_kind": "formula",
            "bbox": [0.1, 0.65, 0.5, 0.72],
            "anchor_block_hashes": ["h_dm"],
            "original_excerpt": "dismissed row",
            "anomaly_score_before": 0.6,
            "source_sha256": sha,
        },
        {
            "patch_id": "kept_reverted",
            "region_kind": "formula",
            "bbox": [0.1, 0.75, 0.5, 0.82],
            "anchor_block_hashes": ["h_rv"],
            "original_excerpt": "reverted row",
            "anomaly_score_before": 0.6,
            "source_sha256": sha,
        },
    ]
    patch_store.upsert_detected_patches(manifest.material_id, 1, seed_rows)
    patch_store.set_patch_pending_review(
        manifest.material_id,
        "kept_pending_review",
        repaired_markdown="$$x=1$$",
        anomaly_score_after=0.0,
        model_used="test-vlm",
    )
    patch_store.set_patch_decision(
        manifest.material_id,
        "kept_confirmed",
        status="confirmed",
        repaired_markdown="$$y=2$$",
        applied_revision=1,
    )
    patch_store.set_patch_decision(manifest.material_id, "kept_dismissed", status="dismissed")
    patch_store.set_patch_decision(manifest.material_id, "kept_reverted", status="reverted")

    # Reload clean page -> candidates == [] -> obsolete 'detected' row MUST be pruned,
    # while pending_review, confirmed, dismissed, and reverted rows remain intact.
    listed = detect_and_list_page_patches(store, manifest.material_id, 1)
    by_id = {p["patch_id"]: p for p in listed["patches"]}
    assert "stale_fp_detected" not in by_id
    assert by_id["kept_pending_review"]["status"] == "pending_review"
    assert by_id["kept_confirmed"]["status"] == "confirmed"
    assert by_id["kept_dismissed"]["status"] == "dismissed"
    assert by_id["kept_reverted"]["status"] == "reverted"

    with closing(sqlite3.connect(patch_store.db_path)) as conn:
        row = conn.execute(
            "SELECT 1 FROM pdf_region_patches WHERE patch_id = 'stale_fp_detected'"
        ).fetchone()
        assert row is None

    # Direct prune_obsolete_detected_patches with partial keep_patch_ids
    patch_store.upsert_detected_patches(
        manifest.material_id,
        1,
        [
            {
                "patch_id": "det_keep",
                "region_kind": "formula",
                "bbox": [0.1, 0.84, 0.4, 0.88],
                "anchor_block_hashes": ["hk"],
                "original_excerpt": "keep",
                "anomaly_score_before": 0.5,
                "source_sha256": sha,
            },
            {
                "patch_id": "det_drop",
                "region_kind": "formula",
                "bbox": [0.1, 0.90, 0.4, 0.94],
                "anchor_block_hashes": ["hd"],
                "original_excerpt": "drop",
                "anomaly_score_before": 0.5,
                "source_sha256": sha,
            },
        ],
    )
    deleted = patch_store.prune_obsolete_detected_patches(
        manifest.material_id, 1, ["det_keep"]
    )
    assert deleted == 1
    assert patch_store.get_patch(manifest.material_id, "det_keep") is not None
    assert patch_store.get_patch(manifest.material_id, "det_drop") is None


def test_refine_region_patch_timeout_wraps_semaphore_and_vlm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert DEFAULT_REGION_REFINE_TIMEOUT_SEC == 25.0

    store = ReadingStore(tmp_path / "reading")
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        p.text((60, 100), "Formula: (cid:42) \ufffd\ufffd\ufffd f .x/ D 3x and x D 3 and y \u00a4 0", fontsize=12)
        p.text((60, 122), "g .z/ D 5z and z \u00a5 1 (cid:43)", fontsize=12)
        pdf_path = tmp_path / "timeout_formula.pdf"
        doc.save(pdf_path)
    manifest = store.ingest(pdf_path, filename="timeout_formula.pdf")
    listed = detect_and_list_page_patches(store, manifest.material_id, 1)
    assert len(listed["patches"]) >= 1
    patch = listed["patches"][0]

    monkeypatch.setattr(formula_onnx, "is_local_formula_ocr_available", lambda: False)

    async def no_umi() -> dict[str, Any]:
        return {"available": False}

    monkeypatch.setattr(umi_ocr, "probe_umi_ocr", no_umi)

    # 1) Slow semaphore acquisition must time out cleanly within timeout_sec
    async def _run_sem_timeout() -> dict[str, Any]:
        sem = asyncio.Semaphore(1)
        await sem.acquire()
        try:
            async def fast_vlm(_png: bytes, _s: str, _u: str) -> tuple[str, str]:
                return ("$$f(x)=3x$$", "fast-vlm")

            return await refine_region_patch(
                store,
                manifest.material_id,
                1,
                patch_id=patch["patch_id"],
                vision_caller=fast_vlm,
                semaphore=sem,
                timeout_sec=0.08,
            )
        finally:
            sem.release()

    t0 = time.perf_counter()
    sem_res = asyncio.run(_run_sem_timeout())
    assert (time.perf_counter() - t0) < 1.5
    assert sem_res["ok"] is False
    assert sem_res["reason"] == "timeout"
    assert sem_res["patch"] is None

    # 2) Slow VLM call must time out cleanly within timeout_sec
    async def hanging_vlm(_png: bytes, _s: str, _u: str) -> tuple[str, str]:
        await asyncio.sleep(5.0)
        return ("$$never$$", "slow-vlm")

    t1 = time.perf_counter()
    vlm_res = asyncio.run(
        refine_region_patch(
            store,
            manifest.material_id,
            1,
            patch_id=patch["patch_id"],
            vision_caller=hanging_vlm,
            timeout_sec=0.08,
        )
    )
    assert (time.perf_counter() - t1) < 1.5
    assert vlm_res["ok"] is False
    assert vlm_res["reason"] == "timeout"

    # 3) On VLM timeout, quality-gated local formula_onnx fallback recovers cleanly
    monkeypatch.setattr(formula_onnx, "is_local_formula_ocr_available", lambda: True)

    async def fake_local_recog(_png: bytes, **_kw: Any) -> dict[str, Any]:
        return {
            "ok": True,
            "markdown": "$$f(x) = 3x$$",
            "latex": "f(x) = 3x",
            "engine": "rapid_latex_onnx",
        }

    monkeypatch.setattr(formula_onnx, "recognize_formula_png", fake_local_recog)
    fallback_res = asyncio.run(
        refine_region_patch(
            store,
            manifest.material_id,
            1,
            patch_id=patch["patch_id"],
            vision_caller=hanging_vlm,
            timeout_sec=0.08,
        )
    )
    assert fallback_res["ok"] is True
    assert fallback_res["patch"]["status"] == "pending_review"
    assert fallback_res["patch"]["model_used"] == "rapid_latex_onnx"
