"""Comprehensive tests for M9-B1: PDF Low-Confidence Region VLM Patch Overlay."""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import time
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
import pytest

from deeptutor.api.routers import reading as reading_router
from deeptutor.reading.bilingual_translate import _BilingualPageCache
from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.reading.models import MaterialNotFound, ReadingUpgradeConflict
from deeptutor.reading.page_snapshots import apply_page_text
from deeptutor.reading.region_patches import (
    MAX_PATCHES_PER_PAGE,
    RegionPatchStore,
    _cluster_formula_blocks,
    _same_column_or_overlap,
    compose_page_from_overlay,
    decide_region_patch,
    detect_and_list_page_patches,
    detect_page_low_confidence_regions,
    refine_region_patch,
)
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.vision_ocr import _cache_for_store, render_pdf_page_png
from deeptutor.services.pdf_backend import open_pdf
from deeptutor.services.pdf_backend.types import PdfPage as PdfPageProtocol
from tests._pdf_fixtures import PdfFixture


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_clean_pdf(path: Path) -> Path:
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        p.text(
            (60, 80),
            "Chapter 1: Vector Spaces\n"
            "Every finite-dimensional vector space over a field admits a basis.\n"
            "Linear transformations preserve addition and scalar multiplication.",
            fontsize=12,
        )
        doc.save(path)
    return path


def _make_multi_formula_pdf(path: Path) -> Path:
    """Page with garbled formulas at top AND bottom (>72% page span) so clustering emits >=2 compact boxes."""
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        p.text((60, 70), "Theorem 1.1: The gradient satisfies", fontsize=12)
        # Top bad formula block (Type1 shifted math)
        p.text((60, 105), "f .x/ D 3x and x D 3 and y \u00a4 0", fontsize=12)
        p.text((60, 125), "g .z/ D 5z and z \u00a5 1", fontsize=12)
        # Clean middle prose
        p.text(
            (60, 380),
            "This intermediate paragraph discusses convergence rates and standard bounds in detail.",
            fontsize=11,
        )
        # Bottom bad formula block (far away vertically -> separate cluster)
        p.text((60, 720), "Corollary 1.2: \ufffd\ufffd\ufffd f .t/ D 7t and t \u00a4 0", fontsize=12)
        p.text((60, 740), "u .t/ D 9t and t \u00a5 1", fontsize=12)
        doc.save(path)
    return path


def _make_many_formula_clusters_pdf(path: Path, count: int = 8) -> Path:
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=900)
        for idx in range(count):
            y = 50 + idx * 100
            p.text(
                (60, y),
                f"Eq {idx}: x D {idx} and y \u00a4 0 and z \u00a5 1 and f .t/ D 2",
                fontsize=11,
            )
        doc.save(path)
    return path


def _make_multicolumn_table_pdf(path: Path) -> Path:
    """Page with a clean two-column-spanning ruled table + caption."""
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        p.text((50, 70), "Table 1: Benchmark accuracy across 7B and 14B models.", fontsize=11)
        # Top rule, header rule, bottom rule spanning across two-column gutter (x=50..545)
        p.draw_line((50, 90), (545, 90))
        p.draw_line((50, 118), (545, 118))
        p.draw_line((50, 185), (545, 185))
        # Clean multi-column cells (no overlap/garble -> 0 patches under Hotfix B1)
        p.text((60, 106), "Model", fontsize=10)
        p.text((250, 106), "MMLU", fontsize=10)
        p.text((420, 106), "GSM8K", fontsize=10)
        p.text((60, 140), "Qwen-7B", fontsize=10)
        p.text((250, 140), "74.2", fontsize=10)
        p.text((420, 140), "81.5", fontsize=10)
        p.text((60, 165), "Qwen-14B", fontsize=10)
        p.text((250, 165), "80.1", fontsize=10)
        p.text((420, 165), "88.9", fontsize=10)
        doc.save(path)
    return path


def _make_corrupted_multicolumn_table_pdf(path: Path) -> Path:
    """Page with a two-column-spanning ruled table exhibiting overlapping cell corruption."""
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        p.text((50, 70), "Table 1: Benchmark accuracy across 7B and 14B models.", fontsize=11)
        # Top rule, header rule, bottom rule spanning across two-column gutter (x=50..545)
        p.draw_line((50, 90), (545, 90))
        p.draw_line((50, 118), (545, 118))
        p.draw_line((50, 185), (545, 185))
        # Multi-column cells with overlapping cell text inside the table
        p.text((60, 106), "Model", fontsize=10)
        p.text((250, 106), "MMLU", fontsize=10)
        p.text((420, 106), "GSM8K", fontsize=10)
        p.text((60, 140), "Qwen-7B", fontsize=10)
        p.text((250, 140), "74.2", fontsize=10)
        p.text((251, 140), "74.5", fontsize=10)
        p.text((420, 140), "81.5", fontsize=10)
        p.text((60, 165), "Qwen-14B", fontsize=10)
        p.text((250, 165), "80.1", fontsize=10)
        p.text((420, 165), "88.9", fontsize=10)
        doc.save(path)
    return path


def test_pdf_backend_protocol_and_visible_primitives_facade(tmp_path: Path) -> None:
    pdf_path = _make_multicolumn_table_pdf(tmp_path / "table.pdf")
    with open_pdf(pdf_path) as doc:
        page = doc[0]
        assert hasattr(PdfPageProtocol, "inspect_ocr_signals")
        assert hasattr(PdfPageProtocol, "inspect_visual_primitives")
        assert hasattr(PdfPageProtocol, "ocr_signals")
        assert hasattr(PdfPageProtocol, "visual_primitives")

        sigs = page.inspect_ocr_signals()
        assert sigs == page.ocr_signals()
        assert "horizontal_rule_ratio" in sigs

        vis = page.inspect_visual_primitives(visible_only=True)
        raw = page.visual_primitives()
        assert len(vis["paths"]) <= len(raw["paths"])
        assert all(p.get("filled") or p.get("stroked") for p in vis["paths"])


def test_region_patch_store_initializes_after_catalog_store(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")
    patch_store = RegionPatchStore(store)
    assert patch_store.db_path.is_file()

    # Verify ReadingCatalogStore schema v4 AND lucern_store_versions pdf_region_patches=1 coexist
    cat = ReadingCatalogStore(store.root)
    assert cat.db_path == patch_store.db_path
    with closing(sqlite3.connect(patch_store.db_path)) as conn:
        schema_ver = conn.execute("SELECT version FROM reading_schema LIMIT 1").fetchone()
        assert schema_ver is not None and int(schema_ver[0]) >= 4
        reg = conn.execute(
            "SELECT version FROM lucern_store_versions WHERE feature='pdf_region_patches'"
        ).fetchone()
        assert reg is not None and int(reg[0]) == 1
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"pdf_page_overlay_bases", "pdf_region_patches"}.issubset(tables)


def test_clean_page_short_circuit_zero_db_writes_and_zero_vlm(tmp_path: Path) -> None:
    pdf_path = _make_clean_pdf(tmp_path / "clean.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="clean.pdf")

    # Warm once then measure short-circuit
    _ = detect_page_low_confidence_regions(store, manifest.material_id, 1)
    t0 = time.perf_counter()
    regions = detect_page_low_confidence_regions(store, manifest.material_id, 1)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert regions == []
    assert elapsed_ms < 50.0  # well under fast interactive budget
    listed = detect_and_list_page_patches(store, manifest.material_id, 1)
    assert listed["patches"] == []
    # Clean page must perform 0 DB writes (doesn't even create _catalog.sqlite3)
    assert not (Path(store.root) / "_catalog.sqlite3").exists()


def test_formula_connected_component_clustering_avoids_72pct_drop_and_caps_at_6(
    tmp_path: Path,
) -> None:
    pdf_path = _make_multi_formula_pdf(tmp_path / "multi_formula.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="multi_formula.pdf")

    regions = detect_page_low_confidence_regions(store, manifest.material_id, 1)
    # Top and bottom anomalies span >72% vertically overall, but clustering produces 2 compact boxes!
    assert len(regions) == 2
    for r in regions:
        assert r["region_kind"] == "formula"
        x0, y0, x1, y1 = r["bbox"]
        assert (y1 - y0) < 0.25
        assert x1 > x0

    # Capped at <= 6 compact boxes when >6 clusters exist
    many_pdf = _make_many_formula_clusters_pdf(tmp_path / "many.pdf", count=8)
    many_manifest = store.ingest(many_pdf, filename="many.pdf")
    capped = detect_page_low_confidence_regions(store, many_manifest.material_id, 1)
    assert len(capped) <= MAX_PATCHES_PER_PAGE
    assert len(capped) == MAX_PATCHES_PER_PAGE


def test_two_column_overhang_blocks_stay_separate_clusters() -> None:
    from types import SimpleNamespace

    left_overhang = (0.05, 0.1, 0.505, 0.14)
    right_col = (0.51, 0.1, 0.90, 0.14)
    assert _same_column_or_overlap(left_overhang, right_col) is False
    assert _same_column_or_overlap(right_col, left_overhang) is False

    # Same-column adjacent formula lines still merge cleanly
    assert _same_column_or_overlap((0.06, 0.10, 0.48, 0.14), (0.06, 0.15, 0.49, 0.19)) is True
    # Wide full-width block with real horizontal overlap merges with lower line
    assert _same_column_or_overlap((0.10, 0.10, 0.85, 0.14), (0.55, 0.15, 0.88, 0.19)) is True

    page_w, page_h = 1000.0, 1000.0
    blocks = [
        SimpleNamespace(
            bbox=SimpleNamespace(x0=50.0, y0=100.0, x1=505.0, y1=140.0),
            text="\ufffd\ufffd\ufffd f .x/ D 3x and x D 3 and y \u00a4 0 and z \u00a5 1",
        ),
        SimpleNamespace(
            bbox=SimpleNamespace(x0=510.0, y0=100.0, x1=900.0, y1=140.0),
            text="\ufffd\ufffd\ufffd g .z/ D 5z and z \u00a5 1 and t D 2 and u \u00a4 0",
        ),
    ]
    clusters = _cluster_formula_blocks(blocks, page_w, page_h)
    assert len(clusters) == 2
    assert clusters[0]["bbox"][0] < 0.10 and clusters[0]["bbox"][2] < 0.55
    assert clusters[1]["bbox"][0] > 0.45 and clusters[1]["bbox"][2] > 0.85


def test_multicolumn_table_detection(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")

    # Clean native multi-column table emits 0 patches under Hotfix B1
    clean_pdf = _make_multicolumn_table_pdf(tmp_path / "table_clean.pdf")
    clean_manifest = store.ingest(clean_pdf, filename="table_clean.pdf")
    assert detect_page_low_confidence_regions(store, clean_manifest.material_id, 1) == []

    # Corrupted multi-column table with overlapping cell text is detected
    pdf_path = _make_corrupted_multicolumn_table_pdf(tmp_path / "table_multi.pdf")
    manifest = store.ingest(pdf_path, filename="table_multi.pdf")

    regions = detect_page_low_confidence_regions(store, manifest.material_id, 1)
    assert len(regions) >= 1
    tbl = next(r for r in regions if r["region_kind"] == "table_multicolumn")
    x0, y0, x1, y1 = tbl["bbox"]
    assert x0 < 0.44 and x1 > 0.56
    assert "Table 1" in tbl["original_excerpt"]


def test_vision_ocr_260_dpi_crop_exceeds_216_and_clamps_2400px(tmp_path: Path) -> None:
    pdf_path = _make_clean_pdf(tmp_path / "dpi.pdf")
    png_216 = render_pdf_page_png(pdf_path, 1, bbox=[0.1, 0.1, 0.5, 0.3], dpi=216)
    png_260 = render_pdf_page_png(pdf_path, 1, bbox=[0.1, 0.1, 0.5, 0.3], dpi=260)
    with Image.open(BytesIO(png_216)) as im216, Image.open(BytesIO(png_260)) as im260:
        assert im260.width > im216.width
        assert im260.height > im216.height

    # Giant 1000x1000pt page full-ish crop at 288 DPI must clamp max_side <= 2400px
    giant_pdf = tmp_path / "giant.pdf"
    with PdfFixture() as doc:
        p = doc.add_page(width=1000, height=1000)
        p.text((100, 100), "Large poster formula region")
        doc.save(giant_pdf)
    png_clamped = render_pdf_page_png(giant_pdf, 1, bbox=[0.0, 0.0, 0.95, 0.95], dpi=288)
    with Image.open(BytesIO(png_clamped)) as im_clamp:
        assert max(im_clamp.width, im_clamp.height) <= 2400


def test_quality_gate_rejects_degraded_output_before_class_b_cache(tmp_path: Path) -> None:
    pdf_path = _make_multi_formula_pdf(tmp_path / "gate.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="gate.pdf")
    listed = detect_and_list_page_patches(store, manifest.material_id, 1)
    patch = listed["patches"][0]

    # Degraded output with unbalanced dollars -> rejected before cache.put()
    async def bad_vlm(_png: bytes, _s: str, _u: str) -> tuple[str, str]:
        return ("$$x^2 + \ufffd\ufffd\ufffd", "bad-vlm")

    res = asyncio.run(
        refine_region_patch(
            store,
            manifest.material_id,
            1,
            patch_id=patch["patch_id"],
            vision_caller=bad_vlm,
        )
    )
    assert res["ok"] is False
    assert res["reason"] == "repair_quality_rejected"
    assert store.manifest(manifest.material_id).revision == 1

    # Verify VisionOcrCache was NOT poisoned
    cache = _cache_for_store(store)
    with closing(cache._connect()) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM vision_page_ocr").fetchone()[0]
        assert int(cnt) == 0

    # Table quality gate rejects non-table text
    tbl_pdf = _make_corrupted_multicolumn_table_pdf(tmp_path / "tbl_gate.pdf")
    tbl_manifest = store.ingest(tbl_pdf, filename="tbl_gate.pdf")
    tbl_patch = detect_and_list_page_patches(store, tbl_manifest.material_id, 1)["patches"][0]

    async def bad_table_vlm(_png: bytes, _s: str, _u: str) -> tuple[str, str]:
        return ("Plain text without markdown table separator", "bad-vlm")

    tbl_res = asyncio.run(
        refine_region_patch(
            store,
            tbl_manifest.material_id,
            1,
            patch_id=tbl_patch["patch_id"],
            vision_caller=bad_table_vlm,
        )
    )
    assert tbl_res["ok"] is False
    assert tbl_res["reason"] == "repair_quality_rejected"


def test_full_page_ocr_coexistence_independent_revert_and_immutable_invariance(
    tmp_path: Path,
) -> None:
    pdf_path = _make_multi_formula_pdf(tmp_path / "coexist.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="coexist.pdf")

    # Mock sibling immutable parse_cache / source_pages.json to assert 0 mutations
    parse_cache_file = Path(store.root) / "parse_cache" / "abc123" / "content_list.json"
    parse_cache_file.parent.mkdir(parents=True, exist_ok=True)
    parse_cache_file.write_text('{"immutable": true}', encoding="utf-8")
    source_pages_file = Path(store.root) / "source_pages.json"
    source_pages_file.write_text('[{"page_index": 0}]', encoding="utf-8")
    parse_cache_sha = _sha256_file(parse_cache_file)
    source_pages_sha = _sha256_file(source_pages_file)
    rev1_unit_file = store._dir(manifest.material_id) / "units" / "0001.txt"
    rev1_unit_sha = _sha256_file(rev1_unit_file)

    # Seed formula_review_pages with page 1
    mat_dir = store._dir(manifest.material_id)
    m_dict = manifest.to_dict()
    m_dict["formula_review_pages"] = [1]
    (mat_dir / "manifest.json").write_text(json.dumps(m_dict), encoding="utf-8")
    # Clear cached manifest if any
    manifest = store.manifest(manifest.material_id)
    assert 1 in manifest.formula_review_pages

    # Step 1: Simulate full-page OCR creating rev 2 (keep_formula_review=True for regional work)
    rev2_text = (
        "Full-Page OCR Header (Rev 2)\n\n"
        "f .x/ D 3x and x D 3 and y \u00a4 0\n"
        "g .z/ D 5z and z \u00a5 1\n\n"
        "Middle prose from full-page OCR.\n\n"
        "Corollary 1.2: \ufffd\ufffd\ufffd f .t/ D 7t and t \u00a4 0\n"
        "u .t/ D 9t and t \u00a5 1"
    )
    res2 = apply_page_text(
        store,
        manifest.material_id,
        locator=1,
        text=rev2_text,
        expected_revision=1,
        repair_id="a" * 32,
        keep_formula_review=True,
    )
    assert res2["revision"] == 2
    assert 1 in store.manifest(manifest.material_id).formula_review_pages

    # Step 2: Detect 2 patches on page 1
    listed = detect_and_list_page_patches(store, manifest.material_id, 1)
    assert len(listed["patches"]) == 2
    patch_a, patch_b = listed["patches"][0], listed["patches"][1]

    # Refine both patches (never mutates ReadingStore!)
    async def refine_caller(png_bytes: bytes, _s: str, usr_p: str) -> tuple[str, str]:
        return ("$$f(x) = 3x + g(y)$$", "test-vlm")

    ref_a = asyncio.run(
        refine_region_patch(
            store, manifest.material_id, 1, patch_id=patch_a["patch_id"], vision_caller=refine_caller
        )
    )
    assert ref_a["ok"] is True
    assert ref_a["patch"]["status"] == "pending_review"
    assert store.manifest(manifest.material_id).revision == 2

    async def refine_b_caller(png_bytes: bytes, _s: str, usr_p: str) -> tuple[str, str]:
        return ("$$u(t) = 9t, \\quad t \\ge 1$$", "test-vlm")

    ref_b = asyncio.run(
        refine_region_patch(
            store, manifest.material_id, 1, patch_id=patch_b["patch_id"], vision_caller=refine_b_caller
        )
    )
    assert ref_b["ok"] is True

    # Step 3: Confirm Patch A -> rev 3 (Patch B still pending_review -> keep page 1 in formula_review_pages!)
    dec_a = decide_region_patch(
        store,
        manifest.material_id,
        1,
        patch_a["patch_id"],
        action="confirm",
        expected_revision=2,
    )
    assert dec_a["revision"] == 3
    m3 = store.manifest(manifest.material_id)
    assert 1 in m3.formula_review_pages
    txt3 = store.revision_unit_text(manifest.material_id, 3, 1)
    assert "Full-Page OCR Header (Rev 2)" in txt3
    assert "$$f(x) = 3x + g(y)$$" in txt3

    # Step 4: Confirm Patch B -> rev 4 (no remaining unconfirmed -> page 1 cleared from formula_review_pages!)
    dec_b = decide_region_patch(
        store,
        manifest.material_id,
        1,
        patch_b["patch_id"],
        action="confirm",
        expected_revision=3,
    )
    assert dec_b["revision"] == 4
    m4 = store.manifest(manifest.material_id)
    assert 1 not in m4.formula_review_pages
    txt4 = store.revision_unit_text(manifest.material_id, 4, 1)
    assert "Full-Page OCR Header (Rev 2)" in txt4
    assert "$$f(x) = 3x + g(y)$$" in txt4
    assert "$$u(t) = 9t, \\quad t \\ge 1$$" in txt4

    # Step 5: Revert ONLY Patch A -> rev 5 (keeps rev 2 full-page OCR AND Patch B!)
    rev_a = decide_region_patch(
        store,
        manifest.material_id,
        1,
        patch_a["patch_id"],
        action="revert",
        expected_revision=4,
    )
    assert rev_a["revision"] == 5
    txt5 = store.revision_unit_text(manifest.material_id, 5, 1)
    assert "Full-Page OCR Header (Rev 2)" in txt5
    assert "$$f(x) = 3x + g(y)$$" not in txt5
    assert "$$u(t) = 9t, \\quad t \\ge 1$$" in txt5

    # Step 6: Immutable guarantees
    assert _sha256_file(parse_cache_file) == parse_cache_sha
    assert _sha256_file(source_pages_file) == source_pages_sha
    # rev 1 archived unit is identical to original rev 1
    assert store.revision_unit_text(manifest.material_id, 1, 1) == (
        store._dir(manifest.material_id) / "revisions" / "000001" / "units" / "0001.txt"
    ).read_text(encoding="utf-8")
    assert _sha256_file(
        store._dir(manifest.material_id) / "revisions" / "000001" / "units" / "0001.txt"
    ) == rev1_unit_sha


def test_external_ocr_auto_rebase_and_downstream_sync(tmp_path: Path) -> None:
    pdf_path = _make_corrupted_multicolumn_table_pdf(tmp_path / "sync_tbl.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="sync_tbl.pdf")

    listed = detect_and_list_page_patches(store, manifest.material_id, 1)
    assert len(listed["patches"]) >= 1
    patch = listed["patches"][0]

    # Seed bilingual cache for rev 1 page hash
    rev1_text = store.revision_unit_text(manifest.material_id, 1, 1)
    rev1_hash = hashlib.sha256(rev1_text.encode("utf-8")).hexdigest()[:16]
    wb_cache = _BilingualPageCache(Path(store.root) / "ai_artifact_cache.sqlite3")
    wb_cache.put_bilingual(manifest.material_id, 1, rev1_hash, "zh", {"paragraphs": ["cached"]})
    assert wb_cache.get_bilingual(manifest.material_id, 1, rev1_hash, "zh") is not None

    # External full-page OCR advances revision to 2 -> auto-rebase must mark old unconfirmed patch stale
    apply_page_text(
        store,
        manifest.material_id,
        locator=1,
        text="External Full-Page OCR Content (Rev 2)\n\nUniqueMarker9981",
        expected_revision=1,
        repair_id="b" * 32,
    )
    rebased = detect_and_list_page_patches(store, manifest.material_id, 1)
    assert rebased["base_revision"] == 2
    assert rebased["revision"] == 2
    patch_store = RegionPatchStore(store)
    # Re-detected patch has deterministic patch_id and is now fresh 'detected' on rev 2
    rebased_patch = rebased["patches"][0]

    async def table_vlm(_png: bytes, _s: str, _u: str) -> tuple[str, str]:
        return (
            "| Model | MMLU | GSM8K |\n"
            "| --- | --- | --- |\n"
            "| Qwen-14B-Special | 93.7 | 95.4 |",
            "table-vlm",
        )

    ref = asyncio.run(
        refine_region_patch(
            store,
            manifest.material_id,
            1,
            patch_id=rebased_patch["patch_id"],
            vision_caller=table_vlm,
        )
    )
    assert ref["ok"] is True
    confirmed = decide_region_patch(
        store,
        manifest.material_id,
        1,
        rebased_patch["patch_id"],
        action="confirm",
        expected_revision=2,
    )
    assert confirmed["revision"] == 3
    assert confirmed["fts_reindexed"] is True

    # External OCR content preserved alongside table patch (via bounded marker fallback since rev2 didn't contain original PDF excerpt)
    rev3_text = store.revision_unit_text(manifest.material_id, 3, 1)
    assert "UniqueMarker9981" in rev3_text
    assert "Qwen-14B-Special" in rev3_text
    assert "93.7" in rev3_text

    # FTS5 finds the newly confirmed value
    fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
    search_res = fts.search_reading_material(store, manifest.material_id, "Qwen-14B-Special")
    assert len(search_res.hits) >= 1

    # Bilingual cache misses for new rev 3 page_hash
    rev3_hash = hashlib.sha256(rev3_text.encode("utf-8")).hexdigest()[:16]
    assert rev3_hash != rev1_hash
    assert wb_cache.get_bilingual(manifest.material_id, 1, rev3_hash, "zh") is None

    # Bounded marker does not duplicate on second compose
    patch_store.set_patch_decision(
        manifest.material_id, rebased_patch["patch_id"], status="confirmed"
    )
    composed_again, _ = compose_page_from_overlay(store, patch_store, manifest.material_id, 1)
    assert composed_again.count("Qwen-14B-Special") == 1


def test_router_region_patches_endpoints_acl_and_conflicts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = _make_multi_formula_pdf(tmp_path / "router_patches.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="router_patches.pdf")

    monkeypatch.setattr(reading_router, "_store", lambda: store)
    monkeypatch.setattr(reading_router, "assert_learning_material", lambda _mid: None)
    monkeypatch.setattr(reading_router, "assert_learning_material_mutation", lambda _mid: None)

    async def fake_default_vlm(_png: bytes, _s: str, _u: str) -> tuple[str, str]:
        return ("$$x^2 + y^2 = z^2$$", "router-vlm")

    monkeypatch.setattr(
        "deeptutor.reading.vision_ocr._default_vision_call",
        fake_default_vlm,
    )

    app = FastAPI()
    app.include_router(reading_router.router, prefix="/api/reading")
    client = TestClient(app)

    # 1. GET list
    list_resp = client.get(
        f"/api/reading/materials/{manifest.material_id}/pages/1/region-patches"
    )
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert len(body["patches"]) == 2
    patch_id = body["patches"][0]["patch_id"]

    # 2. POST refine
    ref_resp = client.post(
        f"/api/reading/materials/{manifest.material_id}/pages/1/region-patches/refine",
        json={"patch_id": patch_id, "region_kind": "formula", "dpi": 260, "language": "en"},
    )
    assert ref_resp.status_code == 200
    assert ref_resp.json()["ok"] is True
    assert ref_resp.json()["patch"]["status"] == "pending_review"

    # 3. POST decision with stale expected_revision -> 409 Conflict
    conflict_resp = client.post(
        f"/api/reading/materials/{manifest.material_id}/pages/1/region-patches/{patch_id}/decision",
        json={"action": "confirm", "expected_revision": 99},
    )
    assert conflict_resp.status_code == 409

    # 4. POST decision with unknown patch_id -> 404
    missing_resp = client.post(
        f"/api/reading/materials/{manifest.material_id}/pages/1/region-patches/nonexistent_id/decision",
        json={"action": "confirm", "expected_revision": 1},
    )
    assert missing_resp.status_code == 404

    # 5. POST decision confirm -> 200
    ok_resp = client.post(
        f"/api/reading/materials/{manifest.material_id}/pages/1/region-patches/{patch_id}/decision",
        json={
            "action": "confirm",
            "expected_revision": 1,
            "edited_markdown": "$$x^2 + y^2 = r^2$$",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["revision"] == 2
    assert ok_resp.json()["patch"]["status"] == "confirmed"
    assert "$$x^2 + y^2 = r^2$$" in store.revision_unit_text(manifest.material_id, 2, 1)

    # 6. ACL rejection -> 403
    def _deny(_mid: str) -> None:
        raise PermissionError("forbidden")

    monkeypatch.setattr(reading_router, "assert_learning_material", _deny)
    denied_resp = client.get(
        f"/api/reading/materials/{manifest.material_id}/pages/1/region-patches"
    )
    assert denied_resp.status_code == 403
