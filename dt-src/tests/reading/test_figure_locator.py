"""Tests for Dual-Track Figure Locator (Tier-0, Track A <25ms/p, Track A.5 scan <35ms/p, Track B VLM, /figure-crop)."""

from __future__ import annotations

import asyncio
from hashlib import sha256
import io
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from PIL import Image, ImageDraw
import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from deeptutor.api.routers import reading
from deeptutor.api.routers import reading_knowledge_sheet as ks_router
from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.figure_locator import (
    _extract_track_a_and_a5,
    _normalize_tier0_bbox,
    attach_figures_to_deck,
    locate_figures_for_page,
    trim_figure_crop_png,
)
from deeptutor.reading.knowledge_sheet import _deck_dir
from deeptutor.reading.knowledge_sheet_extractor import extract_knowledge_sheet_deck
from deeptutor.services.path_service import PathService
from deeptutor.services.rag.visual_assets import VisualAssetCandidate, VisualAssetStore
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"


def _make_bitmap_png(width: int = 160, height: int = 120, *, solid: bool = False) -> bytes:
    img = Image.new("RGB", (width, height), (255, 255, 255))
    if not solid:
        draw = ImageDraw.Draw(img)
        draw.rectangle([12, 12, width - 12, height - 12], outline=(20, 40, 80), width=3)
        draw.line([(20, height - 25), (width - 20, 25)], fill=(180, 40, 20), width=4)
        draw.ellipse([50, 35, 110, 95], outline=(30, 120, 60), width=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_digital_stem_pdf(pdf_path: Path) -> None:
    """Create a 5-page STEM PDF with vector diagram + caption, bitmap diagram, watermarks, table, and fraction bar."""
    c = Canvas(str(pdf_path), pagesize=(595, 842))
    watermark_png = ImageReader(io.BytesIO(_make_bitmap_png(90, 60, solid=False)))
    fig_png = ImageReader(io.BytesIO(_make_bitmap_png(180, 130, solid=False)))
    tiny_png = ImageReader(io.BytesIO(_make_bitmap_png(24, 24, solid=False)))

    for p_idx in range(5):
        # Repeated header watermark on every page (Rule 3)
        c.drawImage(watermark_png, 480, 775, width=60, height=40)

        if p_idx == 0:
            # Tiny decorative icon (Rule 1: <48px)
            c.drawImage(tiny_png, 60, 780, width=18, height=18)

            # Vector inclined-plane diagram (8+ paths) + short labels inside
            c.setLineWidth(1.5)
            c.line(100, 520, 280, 520)
            c.line(100, 520, 280, 640)
            c.line(280, 520, 280, 640)
            c.rect(175, 575, 36, 24, stroke=1, fill=0)
            c.line(193, 587, 193, 535)
            c.line(193, 535, 188, 543)
            c.line(193, 535, 198, 543)
            c.line(193, 587, 235, 615)
            c.line(235, 615, 227, 615)
            c.line(235, 615, 231, 607)
            c.setFont("Helvetica", 9)
            c.drawString(182, 548, "mg")
            c.drawString(220, 618, "v0")
            c.drawString(130, 528, "a")

            # Bilingual caption directly below vector diagram
            c.setFont("Helvetica", 10)
            c.drawString(120, 495, "Fig 1.1 Inclined plane force diagram")

            # Prose text + underline (Rule A2-4)
            c.setFont("Helvetica", 10)
            c.drawString(70, 420, "Newton second law describes acceleration along the inclined surface.")
            c.line(70, 417, 260, 417)

        elif p_idx == 1:
            # Embedded bitmap figure + caption
            c.drawImage(fig_png, 120, 480, width=220, height=160)
            c.setFont("Helvetica", 10)
            c.drawString(135, 455, "Fig 1.2 Velocity-time curve")

        elif p_idx == 2:
            # Captionless vector diagram with internal labels for Jaccard matching
            c.setLineWidth(1.5)
            c.line(110, 500, 290, 500)
            c.line(110, 500, 110, 650)
            c.line(110, 500, 260, 620)
            c.line(110, 620, 260, 620)
            c.line(260, 500, 260, 620)
            c.line(150, 540, 210, 585)
            c.setFont("Helvetica", 9)
            c.drawString(215, 590, "v0")
            c.drawString(175, 515, "t")
            c.drawString(100, 655, "a")

        elif p_idx == 3:
            c.setFont("Helvetica", 10)
            c.drawString(70, 600, f"Summary notes on page {p_idx + 1} with repeated header mark.")

        else:
            # Page 5: Complex STEM page with vector diagram + bordered table + booktabs table + eq fraction bar + bitmap
            # 1) Vector diagram (top-left)
            c.setLineWidth(1.5)
            c.line(70, 620, 230, 620)
            c.line(70, 620, 70, 730)
            c.line(70, 620, 210, 710)
            c.line(120, 620, 120, 690)
            c.line(120, 690, 180, 690)
            c.line(180, 620, 180, 690)
            c.setFont("Helvetica", 10)
            c.drawString(80, 598, "Fig 5.1 Harmonic oscillator")

            # 2) Embedded bitmap (top-right)
            c.drawImage(fig_png, 320, 610, width=180, height=120)
            c.drawString(335, 592, "Fig 5.2 Phase portrait")

            # 3) Bordered grid table (middle-left) -> must be excluded by table_zones
            tx0, ty0, tw, th = 70, 420, 210, 100
            for r_i in range(4):
                yy = ty0 + r_i * (th / 3.0)
                c.line(tx0, yy, tx0 + tw, yy)
            for c_i in range(4):
                xx = tx0 + c_i * (tw / 3.0)
                c.line(xx, ty0, xx, ty0 + th)
            c.setFont("Helvetica", 9)
            c.drawString(82, 495, "Mode")
            c.drawString(152, 495, "Freq")
            c.drawString(82, 460, "n=1")
            c.drawString(152, 460, "f0")

            # 4) 3-line booktabs table (middle-right) -> must be excluded by table_zones
            c.line(320, 520, 520, 520)
            c.drawString(330, 502, "Quantity")
            c.drawString(440, 502, "Unit")
            c.line(320, 494, 520, 494)
            c.drawString(330, 472, "Mass")
            c.drawString(440, 472, "kg")
            c.drawString(330, 448, "Force")
            c.drawString(440, 448, "N")
            c.line(320, 434, 520, 434)

            # 5) Equation with fraction bar -> fraction bar must be excluded by eq_zones
            c.setFont("Helvetica", 10)
            c.drawString(180, 320, "v =")
            c.drawString(215, 330, "dx")
            c.line(210, 324, 240, 324)
            c.drawString(215, 310, "dt")
            c.drawString(248, 320, "(1)")

        c.showPage()
    c.save()


def _make_fullpage_scan_pdf(pdf_path: Path, *, with_diagram: bool = True, dense_prose: bool = False) -> None:
    """Create a real full-page scanned bitmap PDF (image covering >80% of page)."""
    w_px, h_px = 800, 1100
    img = Image.new("RGB", (w_px, h_px), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    if dense_prose:
        # Horizontal text-like stripes across y=[200..520]
        for y in range(210, 510, 18):
            draw.rectangle([100, y, 700, y + 8], fill=(30, 30, 30))
        # Caption bar at y=550
        draw.rectangle([240, 550, 560, 562], fill=(20, 20, 20))
    elif with_diagram:
        # Geometric diagram band at y=[220..480], x=[180..620]
        draw.rectangle([180, 220, 620, 480], outline=(10, 10, 10), width=5)
        draw.ellipse([260, 260, 460, 440], outline=(10, 10, 10), width=5)
        draw.line([(200, 460), (600, 240)], fill=(10, 10, 10), width=5)
        draw.line([(400, 230), (400, 470)], fill=(10, 10, 10), width=4)
        # Caption stripe below whitespace gap at y=[525..540]
        draw.rectangle([250, 525, 550, 538], fill=(20, 20, 20))

    img_reader = ImageReader(img)
    c = Canvas(str(pdf_path), pagesize=(595, 842))
    c.drawImage(img_reader, 0, 0, width=595, height=842)
    c.showPage()
    c.save()


def test_figure_locator_has_zero_top_level_heavy_imports() -> None:
    import ast

    heavy = {"PIL", "pypdfium2", "pdf_backend", "vision_bridge", "smart_toc"}
    checked_files = [
        ROOT / "deeptutor" / "reading" / "figure_locator.py",
        ROOT / "deeptutor" / "reading" / "knowledge_sheet.py",
        ROOT / "deeptutor" / "reading" / "knowledge_sheet_extractor.py",
        ROOT / "deeptutor" / "reading" / "bilinks.py",
        ROOT / "deeptutor" / "api" / "routers" / "reading_knowledge_sheet.py",
    ]
    for path in checked_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(h in alias.name.split(".") for h in heavy), (
                        f"Top-level heavy import {alias.name} in {path.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not any(h in node.module.split(".") for h in heavy), (
                    f"Top-level heavy import {node.module} in {path.name}"
                )


def test_tier0_bbox_three_state_normalization_and_visual_asset_passthrough(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        # 3-state bbox normalization unit checks
        assert _normalize_tier0_bbox([0.1, 0.2, 0.5, 0.6], 595, 842) == (0.1, 0.2, 0.5, 0.6)
        assert _normalize_tier0_bbox([100, 200, 500, 600], 595, 842) == (0.1, 0.2, 0.5, 0.6)
        rect_norm = _normalize_tier0_bbox([200, 400, 600, 1200], 1000, 1600)
        assert rect_norm is not None and abs(rect_norm[0] - 0.2) < 1e-4 and abs(rect_norm[3] - 0.75) < 1e-4
        assert _normalize_tier0_bbox([0.6, 0.2, 0.4, 0.5], 595, 842) is None

        # Seed material + matching KB VisualAssetStore
        catalog = ReadingCatalogStore()
        store = ReadingStore(catalog.root)
        pdf_path = tmp_path / "tier0_src.pdf"
        _make_digital_stem_pdf(pdf_path)
        manifest = store.ingest(pdf_path)
        mid = manifest.material_id
        catalog.upsert_material(
            content_id=store._content_id(mid),
            material_id=mid,
            filename=pdf_path.name,
            title="Mechanics",
            source_kind=SourceKind.FILE,
            render_mode=manifest.render_mode,
            status="ready",
        )

        kb_dir = PathService.get_instance().get_knowledge_bases_root() / "phys_kb"
        raw_dir = kb_dir / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        kb_pdf = raw_dir / pdf_path.name
        kb_pdf.write_bytes(pdf_path.read_bytes())
        file_sha = sha256(kb_pdf.read_bytes()).hexdigest()
        (kb_dir / "metadata.json").write_text(
            json.dumps({"file_hashes": {pdf_path.name: file_sha}}), encoding="utf-8"
        )

        asset_png = tmp_path / "fig_asset.png"
        png_bytes = _make_bitmap_png(180, 120)
        asset_png.write_bytes(png_bytes)
        asset_id = sha256(b"tier0_test_asset").hexdigest()
        rec = {
            "asset_id": asset_id,
            "source_document_id": file_sha,
            "source_path": pdf_path.name,
            "managed_source": True,
            "parser_engine": "mineru",
            "parser_signature": "mineru-v1",
            "source_hash": manifest.source_hash,
            "source_locator": "blocks.json#/0",
            "page_index": 0,
            "page_number": 1,
            "bbox": [150, 220, 650, 540],  # MinerU 0..1000 coords
            "caption": "Fig 1.1 Inclined plane force diagram",
            "context": "Inclined plane",
            "image_sha256": sha256(png_bytes).hexdigest(),
            "mime_type": "image/png",
            "size": len(png_bytes),
            "figure_labels": ["1.1"],
        }
        VisualAssetStore(kb_dir).publish([VisualAssetCandidate(path=asset_png, record=rec)])

        nodes = [
            {
                "id": "ks_p1_c_tier0",
                "tier": "concept",
                "title": "Inclined plane Fig 1.1",
                "sourceAnchors": [{"materialId": mid, "locator": 1, "groundingType": "verbatim_source"}],
            }
        ]
        atts = asyncio.run(locate_figures_for_page(store, mid, 1, nodes, enable_vlm=False))
        assert len(atts) == 1
        fig = atts[0]["figureCrop"]
        assert fig["track"] == "visual_asset"
        assert fig["assetId"] == asset_id
        assert fig["confidence"] >= 0.88
        assert fig["bboxNorm"] == [0.15, 0.22, 0.65, 0.54]

        # Authenticated /figure-crop endpoint serving asset_id
        app = FastAPI()
        app.include_router(reading.router, prefix="/api/reading")
        with TestClient(app) as client:
            resp = client.get(f"/api/reading/materials/{mid}/knowledge-sheets/figure-crop?asset_id={asset_id}")
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("image/png")
            assert resp.headers.get("x-content-type-options") == "nosniff"
            assert resp.content == png_bytes
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


@pytest.mark.asyncio
async def test_track_a_vector_bitmap_watermark_and_speed_budget(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        reading_root = tmp_path / "data" / "reading"
        store = ReadingStore(reading_root)
        pdf_path = tmp_path / "stem_digital.pdf"
        _make_digital_stem_pdf(pdf_path)
        manifest = store.ingest(pdf_path)
        mid = manifest.material_id

        # Page 1: Vector diagram + Fig 1.1 caption + repeated watermark + tiny icon
        p1_nodes = [
            {
                "id": "ks_p1_c_inclined",
                "tier": "concept",
                "title": "Inclined plane force diagram Fig 1.1",
                "formulas": [{"id": "f1", "latex": r"mg \sin\theta = ma"}],
                "sourceAnchors": [{"materialId": mid, "locator": 1, "groundingType": "verbatim_source"}],
            }
        ]
        # Warm-up call once, then time Track A across pages 1..4
        atts1 = await locate_figures_for_page(store, mid, 1, p1_nodes, enable_vlm=False)
        assert len(atts1) == 1
        fig1 = atts1[0]["figureCrop"]
        assert fig1["track"] == "zero_vlm"
        assert fig1["confidence"] >= 0.78
        assert "1.1" in fig1.get("figureLabel", "")
        # Watermark at top-right (y ~ 0.92 in PDF coords -> top of page) must NOT be picked
        assert fig1["bboxNorm"][0] < 0.55

        # Page 2: Embedded bitmap Fig 1.2
        p2_nodes = [
            {
                "id": "ks_p2_c_vt",
                "tier": "concept",
                "title": "Velocity-time curve Fig 1.2",
                "sourceAnchors": [{"materialId": mid, "locator": 2, "groundingType": "verbatim_source"}],
            }
        ]
        atts2 = await locate_figures_for_page(store, mid, 2, p2_nodes, enable_vlm=False)
        assert len(atts2) == 1
        assert atts2[0]["figureCrop"]["track"] == "zero_vlm"
        assert atts2[0]["figureCrop"]["confidence"] >= 0.78

        # Page 3: Captionless vector diagram matched by internal symbol Jaccard (v0, a, t)
        p3_nodes = [
            {
                "id": "ks_p3_c_kin",
                "tier": "concept",
                "title": "Kinematics velocity acceleration",
                "formulas": [{"id": "f2", "latex": "v_0 + a t"}],
                "sourceAnchors": [{"materialId": mid, "locator": 3, "groundingType": "verbatim_source"}],
            }
        ]
        atts3 = await locate_figures_for_page(store, mid, 3, p3_nodes, enable_vlm=False)
        assert len(atts3) == 1
        assert 0.40 <= atts3[0]["figureCrop"]["confidence"] <= 0.82

        # Page 4: Only watermark + text -> zero fake figures
        p4_nodes = [
            {
                "id": "ks_p4_c_none",
                "tier": "concept",
                "title": "Summary notes",
                "sourceAnchors": [{"materialId": mid, "locator": 4, "groundingType": "verbatim_source"}],
            }
        ]
        atts4 = await locate_figures_for_page(store, mid, 4, p4_nodes, enable_vlm=False)
        assert atts4 == []

        # Speed check across pages 1..4 (< 25 ms/page warm median)
        avg_samples: list[float] = []
        for _ in range(3):
            t0 = time.perf_counter()
            for pno, nds in ((1, p1_nodes), (2, p2_nodes), (3, p3_nodes), (4, p4_nodes)):
                await locate_figures_for_page(store, mid, pno, nds, enable_vlm=False)
            avg_samples.append(((time.perf_counter() - t0) * 1000.0) / 4.0)
        avg_ms = statistics.median(avg_samples)
        assert avg_ms < 25.0, f"Track A exceeded 25 ms/page budget: {avg_ms:.2f} ms/page"

        # Page 5: Vector diagram + bordered table + 3-line booktabs table + eq fraction bar + bitmap + watermark
        p5_nodes = [
            {
                "id": "ks_p5_c_osc",
                "tier": "concept",
                "title": "Harmonic oscillator Fig 5.1",
                "sourceAnchors": [{"materialId": mid, "locator": 5, "groundingType": "verbatim_source"}],
            },
            {
                "id": "ks_p5_c_phase",
                "tier": "concept",
                "title": "Phase portrait Fig 5.2",
                "sourceAnchors": [{"materialId": mid, "locator": 5, "groundingType": "verbatim_source"}],
            },
        ]
        raw_pdf_path = store.raw_path(mid)
        raw_p5 = _extract_track_a_and_a5(raw_pdf_path, 5)
        assert len(raw_p5["candidates"]) == 2, (
            f"Expected only the 2 real figures (tables and fraction bar excluded), got {raw_p5['candidates']}"
        )
        atts5 = await locate_figures_for_page(store, mid, 5, p5_nodes, enable_vlm=False)
        assert len(atts5) == 2

        # Warm median speed check on complex Page 5 (< 25 ms/page for both Track A helper & locate_figures_for_page)
        p5_raw_samples: list[float] = []
        p5_loc_samples: list[float] = []
        for _ in range(5):
            t_raw = time.perf_counter()
            _extract_track_a_and_a5(raw_pdf_path, 5)
            p5_raw_samples.append((time.perf_counter() - t_raw) * 1000.0)

            t_loc = time.perf_counter()
            await locate_figures_for_page(store, mid, 5, p5_nodes, enable_vlm=False)
            p5_loc_samples.append((time.perf_counter() - t_loc) * 1000.0)
        assert statistics.median(p5_raw_samples) < 25.0, (
            f"Track A complex page exceeded 25 ms/page: {statistics.median(p5_raw_samples):.2f} ms"
        )
        assert statistics.median(p5_loc_samples) < 25.0, (
            f"locate_figures_for_page complex page exceeded 25 ms/page: {statistics.median(p5_loc_samples):.2f} ms"
        )

        # Optical trim helper smoke check
        raw_png = _make_bitmap_png(140, 100)
        trimmed = trim_figure_crop_png(raw_png, margin_px=4)
        assert len(trimmed) > 0
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


@pytest.mark.asyncio
async def test_track_a_vt_coordinate_plot_not_misclassified_as_table(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Captionless v-t plot with axes + projection lines + slope triangle must NOT be rejected as a table_zone."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        reading_root = tmp_path / "data" / "reading"
        store = ReadingStore(reading_root)
        pdf_path = tmp_path / "vt_and_table.pdf"
        c = Canvas(str(pdf_path), pagesize=(595, 842))

        # 1) Captionless v-t coordinate plot (2 axes + 2 projection lines + diagonal v(t) + slope triangle)
        c.setLineWidth(1.5)
        # Axes: t-axis (horizontal) and v-axis (vertical)
        c.line(100, 500, 320, 500)
        c.line(100, 500, 100, 670)
        # Diagonal v(t) line
        c.line(100, 520, 290, 650)
        # 2 dashed/solid projection lines to (245, 619)
        c.line(100, 619, 245, 619)
        c.line(245, 500, 245, 619)
        # Slope triangle: (165, 544)-(245, 586) hypotenuse + H/V legs
        c.line(165, 544, 245, 586)
        c.line(165, 544, 245, 544)
        c.line(245, 544, 245, 586)
        c.setFont("Helvetica", 9)
        c.drawString(82, 518, "v0")
        c.drawString(242, 488, "t")
        c.drawString(250, 562, "a")

        # 2) Real bordered grid table below -> MUST still be excluded!
        tx0, ty0, tw, th = 100, 260, 240, 120
        for r_i in range(4):
            yy = ty0 + r_i * (th / 3.0)
            c.line(tx0, yy, tx0 + tw, yy)
        for c_i in range(4):
            xx = tx0 + c_i * (tw / 3.0)
            c.line(xx, ty0, xx, ty0 + th)
        c.drawString(112, 355, "Param")
        c.drawString(192, 355, "Value")
        c.drawString(112, 315, "v0")
        c.drawString(192, 315, "5 m/s")
        c.drawString(112, 275, "a")
        c.drawString(192, 275, "2 m/s^2")

        c.showPage()
        c.save()

        manifest = store.ingest(pdf_path)
        mid = manifest.material_id
        raw_res = _extract_track_a_and_a5(store.raw_path(mid), 1)
        assert len(raw_res["candidates"]) == 1, (
            f"Expected ONLY the v-t coordinate plot (table excluded), got {raw_res['candidates']}"
        )
        cand = raw_res["candidates"][0]
        # v-t plot sits in upper half of page (y0 ~ 0.19..0.44 in top-down norm coords)
        assert cand.bbox_norm[1] < 0.45

        nodes = [
            {
                "id": "ks_vt_plot",
                "tier": "concept",
                "title": "Uniformly accelerated v-t graph",
                "formulas": [{"id": "f1", "latex": "v = v_0 + a t"}],
                "sourceAnchors": [{"materialId": mid, "locator": 1, "groundingType": "verbatim_source"}],
            }
        ]
        atts = await locate_figures_for_page(store, mid, 1, nodes, enable_vlm=False)
        assert len(atts) == 1
        assert atts[0]["node_id"] == "ks_vt_plot"
        assert atts[0]["figureCrop"]["bboxNorm"][1] < 0.45
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


@pytest.mark.asyncio
async def test_track_a5_scan_only_fallback_and_clean_degradation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        reading_root = tmp_path / "data" / "reading"
        store = ReadingStore(reading_root)

        # 1. Scan PDF with geometric diagram + OCR caption -> medium confidence 0.60, < 35 ms
        scan_pdf = tmp_path / "scan_with_fig.pdf"
        _make_fullpage_scan_pdf(scan_pdf, with_diagram=True)
        m_scan = store.ingest(scan_pdf)
        mid = m_scan.material_id
        # Inject OCR caption text into unit 1
        unit_file = store._dir(mid) / "units" / "0001.txt"
        unit_file.parent.mkdir(parents=True, exist_ok=True)
        unit_file.write_text("图 2-1 实验装置示意图\n实验原理说明。", encoding="utf-8")

        nodes = [
            {
                "id": "ks_s1_c_exp",
                "tier": "concept",
                "title": "实验装置图 2-1",
                "sourceAnchors": [{"materialId": mid, "locator": 1, "groundingType": "verbatim_source"}],
            }
        ]
        # Warm once, then time Track A.5
        atts = await locate_figures_for_page(store, mid, 1, nodes, enable_vlm=False)
        assert len(atts) == 1
        fig = atts[0]["figureCrop"]
        assert fig["track"] == "zero_vlm"
        assert fig["confidence"] == 0.60
        assert 0.15 <= fig["bboxNorm"][1] <= 0.35

        a5_samples: list[float] = []
        for _ in range(3):
            t0 = time.perf_counter()
            await locate_figures_for_page(store, mid, 1, nodes, enable_vlm=False)
            a5_samples.append((time.perf_counter() - t0) * 1000.0)
        elapsed_ms = statistics.median(a5_samples)
        assert elapsed_ms < 35.0, f"Track A.5 exceeded 35 ms/page budget: {elapsed_ms:.2f} ms"

        # 2. Scan PDF WITHOUT OCR caption -> clean degradation (zero fake crops, valid schema)
        unit_file.write_text("纯扫描件无题注文本内容", encoding="utf-8")
        atts_none = await locate_figures_for_page(store, mid, 1, nodes, enable_vlm=False)
        assert atts_none == []

        # 3. Scan PDF with dense horizontal prose stripes + fake caption -> rejected by periodicity gate
        prose_pdf = tmp_path / "scan_dense_prose.pdf"
        _make_fullpage_scan_pdf(prose_pdf, with_diagram=False, dense_prose=True)
        m_prose = store.ingest(prose_pdf)
        pmid = m_prose.material_id
        (store._dir(pmid) / "units" / "0001.txt").write_text("图 3-1 干扰文本", encoding="utf-8")
        atts_prose = await locate_figures_for_page(
            store,
            pmid,
            1,
            [{"id": "ks_p_prose", "tier": "concept", "title": "图 3-1"}],
            enable_vlm=False,
        )
        assert atts_prose == []
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


@pytest.mark.asyncio
async def test_track_b_vlm_anti_hallucination_and_sse_cache_integration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        catalog = ReadingCatalogStore()
        store = ReadingStore(catalog.root)
        scan_pdf = tmp_path / "scan_vlm.pdf"
        _make_fullpage_scan_pdf(scan_pdf, with_diagram=True)
        manifest = store.ingest(scan_pdf)
        mid = manifest.material_id
        catalog.upsert_material(
            content_id=store._content_id(mid),
            material_id=mid,
            filename=scan_pdf.name,
            title="Scan Physics",
            source_kind=SourceKind.FILE,
            render_mode=manifest.render_mode,
            status="ready",
        )
        db_path = Path(get_sqlite_session_store().db_path)

        class FakeVisionClient:
            async def complete(self, *args, **kwargs) -> str:
                return json.dumps(
                    {
                        "crops": [
                            {
                                "node_id": "ks_n_valid",
                                "bbox_1000": [200, 190, 780, 450],
                                "caption": "Real diagram",
                                "found": True,
                            },
                            {
                                "node_id": "ks_n_blank",
                                "bbox_1000": [100, 650, 450, 850],  # Pure white region -> sigma_gray < 8.0!
                                "caption": "Hallucinated blank",
                                "found": True,
                            },
                        ]
                    }
                )

        nodes = [
            {"id": "ks_n_valid", "tier": "concept", "title": "Diagram Node"},
            {"id": "ks_n_blank", "tier": "concept", "title": "Blank Hallucination Node"},
        ]
        atts = await locate_figures_for_page(
            store,
            mid,
            1,
            nodes,
            enable_vlm=True,
            vision_client=FakeVisionClient(),
        )
        by_nid = {a["node_id"]: a["figureCrop"] for a in atts}
        assert "ks_n_valid" in by_nid
        assert by_nid["ks_n_valid"]["track"] == "vlm"
        assert "ks_n_blank" not in by_nid

        # Test figure_cache.json + SSE figure_candidates with post-Gate-4 pageIds + /figure-crop endpoint
        stem_pdf = tmp_path / "sse_stem.pdf"
        _make_digital_stem_pdf(stem_pdf)
        m2 = store.ingest(stem_pdf)
        mid2 = m2.material_id
        catalog.upsert_material(
            content_id=store._content_id(mid2),
            material_id=mid2,
            filename=stem_pdf.name,
            title="STEM Digital",
            source_kind=SourceKind.FILE,
            render_mode=m2.render_mode,
            status="ready",
        )

        events: list[tuple[str, dict[str, Any]]] = []

        async def fake_arch(prompt: str, **kwargs) -> str:
            return json.dumps(
                {
                    "atlasSplit": False,
                    "pages": [
                        {
                            "pageId": "pg_stem",
                            "title": "力学图解",
                            "primaryArchetype": "brace_taxonomy",
                            "pageSpan": [1, 2],
                            "branches": [
                                {"branchId": "b1", "title": "斜面受力", "pageSpan": [1, 1], "subConcepts": ["Fig 1.1"]}
                            ],
                        }
                    ],
                }
            )

        async def fake_stream(prompt: str, **kwargs):
            yield json.dumps(
                {
                    "nodes": [
                        {
                            "id": "n_inclined",
                            "tier": "concept",
                            "title": "Inclined plane force diagram Fig 1.1",
                            "formulas": [{"id": "f1", "latex": r"mg\sin\theta = ma", "isCoreLaw": True}],
                            "sourceAnchors": [
                                {
                                    "materialId": mid2,
                                    "locator": 1,
                                    "quote": "Fig 1.1 Inclined plane force diagram",
                                    "groundingType": "verbatim_source",
                                }
                            ],
                        }
                    ],
                    "edges": [],
                }
            )

        async def collect(ev: str, data: dict[str, Any]) -> None:
            events.append((ev, data))

        deck_id = "ksd_fig_sse_01"
        deck, _rep, _usage, status = await extract_knowledge_sheet_deck(
            store,
            mid2,
            deck_id=deck_id,
            db_path=db_path,
            llm_complete=fake_arch,
            llm_stream=fake_stream,
            on_event=collect,
            use_node_katex=False,
        )
        assert status == "ready"
        assert deck is not None

        # Verify figure_cache.json written
        cache_path = _deck_dir(store, mid2, deck_id) / "figure_cache.json"
        assert cache_path.is_file()

        # Verify SSE figure_candidates emitted with post-Gate-4 pageId
        fig_events = [p for name, p in events if name == "figure_candidates"]
        assert fig_events
        final_page_ids = {p["pageId"] for p in deck["pages"]}
        assert all(fe["page_id"] in final_page_ids for fe in fig_events)
        assert any(fe["attachments"] for fe in fig_events)

        # Verify Draft 2020-12 schema compliance
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        errors = list(Draft202012Validator(schema).iter_errors(deck))
        assert not errors, f"Deck with FigureCropRef failed schema check: {errors}"

        # Verify /figure-crop route renders PNG and enforces ACL
        app = FastAPI()
        app.include_router(reading.router, prefix="/api/reading")
        with TestClient(app) as client:
            r_ok = client.get(
                f"/api/reading/materials/{mid2}/knowledge-sheets/figure-crop?locator=1&bbox=0.1,0.2,0.5,0.5&dpi=150"
            )
            assert r_ok.status_code == 200
            assert r_ok.headers["content-type"].startswith("image/png")
            assert r_ok.content.startswith(b"\x89PNG")

            # Bad bbox -> 422
            r_bad = client.get(
                f"/api/reading/materials/{mid2}/knowledge-sheets/figure-crop?locator=1&bbox=0.8,0.2,0.2,0.5"
            )
            assert r_bad.status_code == 422

            # ACL denial -> 403
            monkeypatch.setattr(ks_router, "assert_learning_surface", lambda s: (_ for _ in ()).throw(PermissionError("denied")))
            r_acl = client.get(
                f"/api/reading/materials/{mid2}/knowledge-sheets/figure-crop?locator=1&bbox=0.1,0.2,0.5,0.5"
            )
            assert r_acl.status_code == 403
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()
