"""Clean-room zero-AGPL tests for MinerU & PDFium bilingual overlay layout and caching."""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from PIL import Image
import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from deeptutor.reading import ReadingStore
from deeptutor.reading.bilingual_overlay import (
    _BilingualOverlayCache,
    clip_translatable_blocks_against_protected,
    extract_mineru_layout_blocks,
    translate_page_bilingual_overlay,
)
from deeptutor.reading.bilingual_translate import _BilingualPageCache
from deeptutor.services.path_service import PathService
from deeptutor.services.pdf_backend import extract_pdfium_layout_blocks
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry


def _assert_plain_python_tree(obj: Any) -> None:
    """Recursively verify zero leaked pypdfium2/C/PDF-library objects."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        assert type(obj).__module__ == "builtins"
        return
    if isinstance(obj, list):
        for item in obj:
            _assert_plain_python_tree(item)
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert isinstance(k, str)
            _assert_plain_python_tree(v)
        return
    pytest.fail(f"Leaked non-primitive object: {type(obj)!r} from {type(obj).__module__}")


def _build_fixture_pdf(pdf_path: Path, img_path: Path) -> None:
    """Create a 3-page PDF:
    Page 1: vector prose + centered equation + embedded image + grid table
    Page 2: rotated 90-degree page with vector text
    Page 3: scan-only / image-only page (0 text)
    """
    Image.new("RGB", (120, 80), color=(220, 210, 195)).save(img_path)
    c = Canvas(str(pdf_path), pagesize=(600, 800))

    # Page 1: header furniture + prose + centered equation + image + table grid
    c.setFont("Helvetica", 9)
    c.drawString(50, 785, "Chapter 1 Header")  # top furniture (y_norm < 0.06)
    c.setFont("Helvetica", 11)
    c.drawString(50, 700, "The fundamental limit theorem connects derivatives and integrals.")
    c.drawString(50, 682, "Let us examine the continuity assumption on closed intervals.")

    # Centered equation (0.12 <= x_center <= 0.88, width <= 0.72, contains '=')
    c.setFont("Helvetica", 12)
    c.drawString(220, 610, "E = m * c^2   (1.1)")

    # Embedded image
    c.drawImage(ImageReader(str(img_path)), 60, 420, width=160, height=100)

    # Grid table (horizontal + vertical lines with cell text)
    tx, ty, tw, th = 60, 240, 260, 90
    c.rect(tx, ty, tw, th)
    c.line(tx, ty + 45, tx + tw, ty + 45)
    c.line(tx + 130, ty, tx + 130, ty + th)
    c.setFont("Helvetica", 10)
    c.drawString(tx + 10, ty + 62, "Variable")
    c.drawString(tx + 140, ty + 62, "Value")
    c.drawString(tx + 10, ty + 18, "Alpha")
    c.drawString(tx + 140, ty + 18, "0.05")

    c.showPage()

    # Page 2: rotated 90 degrees with vector text
    c.setPageSize((600, 800))
    c.setPageRotation(90)
    c.setFont("Helvetica", 12)
    c.drawString(80, 500, "Rotated page prose explaining eigenvalue decomposition cleanly.")
    c.showPage()

    # Page 3: pure scan-only page (image only, no text)
    c.setPageSize((600, 800))
    c.setPageRotation(0)
    c.drawImage(ImageReader(str(img_path)), 50, 100, width=500, height=600)
    c.showPage()
    c.save()


# ── 1. Path A: MinerU *_middle.json extraction & clipping ────────────────────


def test_path_a_mineru_protected_zones_furniture_inline_math_and_clipping(
    monkeypatch, tmp_path: Path
) -> None:
    digest = "ab" * 32
    workdir = tmp_path / "parse_cache" / "ab" / digest / "sig1"
    content_dir = workdir / "auto"
    content_dir.mkdir(parents=True, exist_ok=True)
    (workdir / "manifest.json").write_text(
        json.dumps({"engine": "mineru", "created_at": "2026-01-01T00:00:00Z"}),
        encoding="utf-8",
    )

    middle_payload = {
        "pdf_info": [
            {
                "page_idx": 0,
                "page_size": [1000, 1000],
                "discarded_blocks": [
                    {
                        "type": "text",
                        "bbox": [50, 10, 400, 40],
                        "lines": [{"spans": [{"type": "text", "content": "DISCARDED_RUNNING_HEADER"}]}],
                    }
                ],
                "para_blocks": [
                    {
                        "type": "header",
                        "bbox": [50, 20, 300, 45],
                        "lines": [{"spans": [{"type": "text", "content": "PAGE_FURNITURE_HEADER"}]}],
                    },
                    {
                        "type": "page_number",
                        "bbox": [480, 960, 520, 985],
                        "lines": [{"spans": [{"type": "text", "content": "1"}]}],
                    },
                    {
                        "type": "text",
                        "bbox": [80, 100, 900, 250],
                        "lines": [
                            {"bbox": [80, 100, 900, 130], "spans": [
                                {"type": "text", "content": "Consider the ratio"},
                                {"type": "inline_equation", "content": r"\frac{a}{b}"},
                                {"type": "text", "content": "for positive integers."},
                            ]}
                        ],
                    },
                    {
                        "type": "interline_equation",
                        "bbox": [120, 220, 880, 320],
                        "lines": [{"spans": [{"type": "interline_equation", "content": "E = mc^2"}]}],
                    },
                    {
                        "type": "image",
                        "bbox": [100, 360, 500, 560],
                        "blocks": [
                            {
                                "type": "image_caption",
                                "bbox": [110, 530, 490, 558],
                                "lines": [{"spans": [{"type": "text", "content": "Nested caption inside image container"}]}],
                            }
                        ],
                    },
                    {
                        "type": "table",
                        "bbox": [100, 600, 900, 760],
                        "blocks": [
                            {
                                "type": "table_body",
                                "bbox": [105, 610, 895, 755],
                                "lines": [{"spans": [{"type": "text", "content": "Nested table cell"}]}],
                            }
                        ],
                    },
                    {
                        "type": "figure",
                        "bbox": [100, 780, 400, 860],
                    },
                    {
                        "type": "equation",
                        "bbox": [450, 780, 900, 860],
                    },
                    # Tiny text block completely inside protected equation -> height after clip < 0.008 -> marked protected
                    {
                        "type": "text",
                        "bbox": [200, 240, 600, 260],
                        "lines": [{"spans": [{"type": "text", "content": "Tiny overlap inside equation"}]}],
                    },
                ],
            }
        ]
    }
    (content_dir / "book_middle.json").write_text(
        json.dumps(middle_payload, ensure_ascii=False), encoding="utf-8"
    )

    monkeypatch.setattr(
        "deeptutor.reading.bilingual_overlay.lookup_best_ready",
        lambda d: workdir if d == digest else None,
    )

    extracted = extract_mineru_layout_blocks(digest, 1)
    assert extracted is not None
    assert extracted["scan_only"] is False
    blocks = extracted["blocks"]

    joined_texts = " ".join(b.get("text", "") for b in blocks)
    assert "DISCARDED_RUNNING_HEADER" not in joined_texts
    assert "PAGE_FURNITURE_HEADER" not in joined_texts
    assert "Nested caption inside image container" not in joined_texts
    assert "Nested table cell" not in joined_texts

    by_type = {b["block_type"]: b for b in blocks if b["protected_zone"]}
    for ptype in ("interline_equation", "image", "table", "figure", "equation"):
        assert ptype in by_type
        assert by_type[ptype]["protected_zone"] is True
        assert by_type[ptype]["text"] == ""

    # Inline equation lacking $...$ must be wrapped cleanly in $...$
    main_text_blk = next(
        b for b in blocks if not b["protected_zone"] and "Consider the ratio" in b["text"]
    )
    assert r"$\frac{a}{b}$" in main_text_blk["text"]

    # Clipping: text block [0.08, 0.10, 0.90, 0.25] overlaps interline_equation [0.12, 0.22, 0.88, 0.32]
    # overlap_h = 0.03, area ratio > 2% -> clipped vertically so y1 <= 0.22
    clipped = clip_translatable_blocks_against_protected(blocks)
    clipped_main = next(
        b for b in clipped if "Consider the ratio" in b.get("text", "")
    )
    assert clipped_main["protected_zone"] is False
    assert clipped_main["bbox_norm_01"][3] <= 0.220001
    # Next block below clipped_main is interline_equation at y0=0.22 -> safe_gap_below_norm == 0.0
    assert clipped_main["safe_gap_below_norm"] == pytest.approx(0.0, abs=1e-5)

    # Tiny overlapping text block inside equation must become protected_zone=True
    tiny_blk = next(
        b for b in clipped if "Tiny overlap inside equation" in b.get("text", "")
    )
    assert tiny_blk["protected_zone"] is True


def test_safe_gap_below_norm_calculation() -> None:
    blocks = [
        {
            "block_id": "b1",
            "block_type": "text",
            "bbox_norm_01": [0.1, 0.1, 0.8, 0.2],
            "protected_zone": False,
            "text": "Top paragraph",
        },
        {
            "block_id": "b2",
            "block_type": "text",
            "bbox_norm_01": [0.1, 0.28, 0.8, 0.4],
            "protected_zone": False,
            "text": "Lower paragraph",
        },
    ]
    clipped = clip_translatable_blocks_against_protected(blocks)
    assert clipped[0]["safe_gap_below_norm"] == pytest.approx(0.08, abs=1e-6)
    assert clipped[1]["safe_gap_below_norm"] == pytest.approx(0.6, abs=1e-6)


# ── 2. Path B: Real PDFium layout extraction, rotation & scan-only ───────────


def test_path_b_pdfium_real_pdf_no_leaked_objects_rotation_and_scan_only(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "cleanroom_fixture.pdf"
    img_path = tmp_path / "fig.png"
    _build_fixture_pdf(pdf_path, img_path)

    # Page 1: prose + equation + image + table
    p1 = extract_pdfium_layout_blocks(pdf_path, 1)
    _assert_plain_python_tree(p1)
    assert p1["scan_only"] is False
    blocks1 = p1["blocks"]
    assert len(blocks1) >= 4

    types1 = {b["block_type"] for b in blocks1}
    assert "image" in types1
    assert "table" in types1
    assert "interline_equation" in types1
    assert any(not b["protected_zone"] and "fundamental limit" in b["text"].lower() for b in blocks1)

    for blk in blocks1:
        x0, y0, x1, y1 = blk["bbox_norm_01"]
        assert 0.0 <= x0 < x1 <= 1.0
        assert 0.0 <= y0 < y1 <= 1.0
        if blk["block_type"] in {"image", "table", "interline_equation"}:
            assert blk["protected_zone"] is True
        if blk["block_type"] == "text":
            assert "Chapter 1 Header" not in blk["text"]

    # Page 2: rotated 90 degrees — coordinates strictly normalized in [0, 1]
    p2 = extract_pdfium_layout_blocks(pdf_path, 2)
    _assert_plain_python_tree(p2)
    assert p2["scan_only"] is False
    assert any("eigenvalue" in b.get("text", "").lower() for b in p2["blocks"])
    for blk in p2["blocks"]:
        x0, y0, x1, y1 = blk["bbox_norm_01"]
        assert 0.0 <= x0 < x1 <= 1.0
        assert 0.0 <= y0 < y1 <= 1.0

    # Page 3: scan-only (image only, 0 text)
    p3 = extract_pdfium_layout_blocks(pdf_path, 3)
    _assert_plain_python_tree(p3)
    assert p3["scan_only"] is True
    assert p3["blocks"] == []


# ── 3. Cache sharing across material_ids & coexistence with page_bilingual_cache ─


@pytest.mark.asyncio
async def test_cache_hits_by_pdf_sha256_across_materials_and_coexists_with_page_bilingual_cache(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        pdf_path = tmp_path / "shared.pdf"
        img_path = tmp_path / "fig.png"
        _build_fixture_pdf(pdf_path, img_path)
        pdf_bytes = pdf_path.read_bytes()
        expected_sha = hashlib.sha256(pdf_bytes).hexdigest()

        store = ReadingStore(root=tmp_path / "data" / "reading")
        # Ingest identical PDF bytes under two distinct material_ids
        m1 = store.ingest_units(
            "1111222233334444",
            filename="shared_one.pdf",
            units=["The fundamental limit theorem connects derivatives and integrals."],
            title="Copy One",
            unit="page",
            render_mode="pdf",
            raw_data=pdf_bytes,
        )
        m2 = store.ingest_units(
            "5555666677778888",
            filename="shared_two.pdf",
            units=["The fundamental limit theorem connects derivatives and integrals."],
            title="Copy Two",
            unit="page",
            render_mode="pdf",
            raw_data=pdf_bytes,
        )
        assert m1.material_id != m2.material_id

        # Force distinct material_id check by using an alias-style material_id if needed
        cache_db = tmp_path / "data" / "workspace" / "reading" / "ai_artifact_cache.sqlite3"
        legacy_cache = _BilingualPageCache(db_path=cache_db)
        legacy_cache.put_bilingual(m1.material_id, 1, "hash1", "zh", {"pairs": []})
        ov_cache = _BilingualOverlayCache(db_path=cache_db)

        llm_calls = 0

        async def mock_llm(*, prompt: str, system_prompt: str):
            nonlocal llm_calls
            llm_calls += 1
            del system_prompt
            # Count [i] lines in prompt
            lines = [ln for ln in prompt.splitlines() if ln.strip().startswith("[")]
            return json.dumps({"translations": [f"译文{i}" for i in range(len(lines))]}, ensure_ascii=False)

        r1 = await translate_page_bilingual_overlay(
            store,
            m1.material_id,
            1,
            target_lang="zh",
            cache=ov_cache,
            llm_complete=mock_llm,
        )
        assert r1["cached"] is False
        assert r1["pdf_sha256"] == expected_sha
        assert r1["layout_source"] == "pdf_backend_fallback"
        assert llm_calls == 1

        # Second call with m2 (or explicit second material_id) hits by pdf_sha256 -> 0 LLM calls
        r2 = await translate_page_bilingual_overlay(
            store,
            m2.material_id,
            1,
            target_lang="zh",
            cache=ov_cache,
            llm_complete=mock_llm,
        )
        assert r2["cached"] is True
        assert r2["pdf_sha256"] == expected_sha
        assert llm_calls == 1

        # Both tables coexist peacefully in ai_artifact_cache.sqlite3
        with closing(sqlite3.connect(cache_db)) as conn:
            tables = {
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            assert "page_bilingual_cache" in tables
            assert "page_bilingual_overlay_cache" in tables
            assert conn.execute("SELECT COUNT(*) FROM page_bilingual_cache").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM page_bilingual_overlay_cache").fetchone()[0] == 1
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


# ── 4. cache_only=True miss, LLMConfigError, & inline math / currency preservation ─


@pytest.mark.asyncio
async def test_cache_only_miss_llm_config_error_and_math_currency_lossless_restore(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        pdf_path = tmp_path / "math_currency.pdf"
        c = Canvas(str(pdf_path), pagesize=(600, 800))
        c.setFont("Helvetica", 12)
        c.drawString(
            50,
            680,
            "In modern physics, the introductory textbook costs $45 at the campus bookstore and",
        )
        c.drawString(
            50,
            662,
            "carefully proves that $E = mc^2$ holds across inertial reference frames in special relativity.",
        )
        c.showPage()
        c.save()

        store = ReadingStore(root=tmp_path / "data" / "reading")
        manifest = store.ingest(pdf_path)
        ov_cache = _BilingualOverlayCache(
            db_path=tmp_path / "data" / "reading" / "ai_artifact_cache.sqlite3"
        )

        # 1. cache_only=True miss calls 0 LLM
        miss_calls = 0

        async def fail_if_called(**_kwargs):
            nonlocal miss_calls
            miss_calls += 1
            return "{}"

        miss_res = await translate_page_bilingual_overlay(
            store,
            manifest.material_id,
            1,
            target_lang="zh",
            cache_only=True,
            cache=ov_cache,
            llm_complete=fail_if_called,
        )
        assert miss_calls == 0
        assert miss_res["cache_miss"] is True
        assert miss_res["cached"] is False
        assert miss_res["blocks"] == []

        # 2. LLMConfigError returns needs_model_config=True cleanly
        from deeptutor.services.llm.exceptions import LLMConfigError

        def raise_no_cfg():
            raise LLMConfigError("No translation model configured")

        monkeypatch.setattr("deeptutor.services.llm.get_llm_config", raise_no_cfg)
        no_cfg = await translate_page_bilingual_overlay(
            store,
            manifest.material_id,
            1,
            target_lang="zh",
            cache=ov_cache,
            llm_complete=None,
        )
        assert no_cfg["needs_model_config"] is True
        assert no_cfg["blocks"] == []

        # 3. Inline math $E = mc^2$ and isolated currency $45 preserved losslessly
        async def echo_math_llm(*, prompt: str, system_prompt: str):
            del system_prompt
            # Confirm $45 was escaped before math protection and [[MATH_0]] represents $E = mc^2$
            assert "[[MATH_0]]" in prompt
            assert "$45" in prompt or r"\$45" in prompt
            return json.dumps(
                {"translations": ["这本教材售价 $45，并证明相对论中 [[MATH_0]] 成立。"]},
                ensure_ascii=False,
            )

        ok_res = await translate_page_bilingual_overlay(
            store,
            manifest.material_id,
            1,
            target_lang="zh",
            cache=ov_cache,
            llm_complete=echo_math_llm,
        )
        assert ok_res["needs_model_config"] is False
        assert ok_res["formula_integrity"] == "exact"
        text_blocks = [b for b in ok_res["blocks"] if not b["protected_zone"]]
        assert len(text_blocks) == 1
        blk = text_blocks[0]
        assert "$E = mc^2$" in blk["translated_text"]
        assert "$45" in blk["translated_text"]
        assert blk["protected_math_count"] == 1
        assert blk["formula_integrity"] == "exact"
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


# ── 5. Regressions: CropBox+Rotation table alignment & inline-math prose ─────


def test_path_b_pdfium_cropbox_offset_rotation_table_and_inline_eq_prose_preservation(
    tmp_path: Path,
) -> None:
    from pypdf import PdfReader, PdfWriter

    raw_pdf = tmp_path / "raw_crop_rot.pdf"
    c = Canvas(str(raw_pdf), pagesize=(800, 1000))

    # Page 1: will get CropBox (100, 100, 700, 900) and Rotate 90
    c.setFont("Helvetica", 12)
    c.drawString(160, 750, "CropBox and rotated page prose paragraph explaining Stokes theorem.")
    tx, ty, tw, th = 160, 400, 260, 100
    c.rect(tx, ty, tw, th)
    c.line(tx, ty + 50, tx + tw, ty + 50)
    c.line(tx + 130, ty, tx + 130, ty + th)
    c.setFont("Helvetica", 10)
    c.drawString(tx + 10, ty + 68, "ColA")
    c.drawString(tx + 140, ty + 68, "ColB")
    c.drawString(tx + 10, ty + 20, "10")
    c.drawString(tx + 140, ty + 20, "20")
    c.showPage()

    # Page 2: left-aligned prose containing inline '=', centered fraction-bar equation + (2.14), unruled 2-col prose
    c.setPageSize((600, 800))
    c.setFont("Helvetica", 11)
    c.drawString(50, 700, "In the text we use a + b = c inline for clarity across the whole paragraph line.")
    c.drawString(240, 620, "a + b")
    c.line(235, 615, 295, 615)
    c.drawString(250, 602, "c + d")
    c.drawString(500, 612, "(2.14)")
    c.drawString(50, 480, "Left column prose line one")
    c.drawString(320, 480, "Right column prose line one")
    c.drawString(50, 464, "Left column prose line two")
    c.drawString(320, 464, "Right column prose line two")
    c.showPage()
    c.save()

    cropped_pdf = tmp_path / "cropped_rot.pdf"
    reader = PdfReader(str(raw_pdf))
    writer = PdfWriter()
    p1 = reader.pages[0]
    p1.cropbox.lower_left = (100, 100)
    p1.cropbox.upper_right = (700, 900)
    p1.rotate(90)
    writer.add_page(p1)
    writer.add_page(reader.pages[1])
    with cropped_pdf.open("wb") as f:
        writer.write(f)

    # Page 1: table protected_zone must align with visual CropBox+rotated cells so no cell leaks as translatable
    out1 = extract_pdfium_layout_blocks(cropped_pdf, 1)
    _assert_plain_python_tree(out1)
    clipped1 = clip_translatable_blocks_against_protected(out1["blocks"])
    table_blocks = [b for b in clipped1 if b["block_type"] == "table" and b["protected_zone"]]
    assert len(table_blocks) == 1
    tx0, ty0, tx1, ty1 = table_blocks[0]["bbox_norm_01"]
    for cell_txt in ("ColA", "ColB", "10", "20"):
        leaked = [
            b
            for b in clipped1
            if not b["protected_zone"] and cell_txt in b.get("text", "")
        ]
        assert not leaked, (
            f"Table cell {cell_txt!r} leaked outside protected table bbox {[tx0, ty0, tx1, ty1]}: {leaked}"
        )

    # Page 2: left-aligned inline-math prose must remain translatable, centered fraction+tag protected, unruled prose not table
    out2 = extract_pdfium_layout_blocks(cropped_pdf, 2)
    _assert_plain_python_tree(out2)
    blocks2 = out2["blocks"]
    assert not any(b["block_type"] == "table" for b in blocks2)
    assert any(
        b["block_type"] == "interline_equation" and b["protected_zone"] for b in blocks2
    )
    assert any(
        not b["protected_zone"] and "a + b = c inline" in b.get("text", "")
        for b in blocks2
    ), f"Prose line with inline equation was falsely suppressed as protected: {blocks2}"


# ── 6. Batch W3: Attention p.4/p.5 Geometry, Side-by-Side, ID-Keyed Retry & v2| Cache Salt ─


def _build_attention_like_pdf(pdf_path: Path) -> None:
    """Construct a single-column academic PDF mimicking Attention Is All You Need p.4/p.5:
    - Left-aligned short headings (3.2.3, 3.3, 3.4)
    - Single-column prose with LaTeX-style super/subscript fragments W_i^Q in R^{d_model x d_k}
    - Centered MultiHead(Q, K, V) = Concat(head_1, ..., head_h)W^O equation
    - Short radical bar (< 0.06 page width) crossing full-width prose + hyphenated words
    - Centered bottom page number '5'
    """
    c = Canvas(str(pdf_path), pagesize=(612, 792))

    # Heading 3.2.3
    c.setFont("Helvetica-Bold", 11)
    c.drawString(72, 700, "3.2.3 Applications of Attention in our Model")

    # Single-column prose with super/subscript fragments on same visual baseline
    c.setFont("Helvetica", 10)
    c.drawString(72, 680, "The Transformer uses multi-head attention with projections")
    c.drawString(332, 680, "W")
    c.setFont("Helvetica", 7)
    c.drawString(341, 677, "i")
    c.drawString(341, 684, "Q")
    c.setFont("Helvetica", 10)
    c.drawString(350, 680, "in R")
    c.setFont("Helvetica", 7)
    c.drawString(370, 684, "d_model x d_k")
    c.setFont("Helvetica", 10)
    c.drawString(418, 680, "and keys.")

    # Centered MultiHead(...) = Concat(...) equation (protected interline_equation)
    c.setFont("Helvetica", 10)
    c.drawString(150, 635, "MultiHead(Q, K, V) = Concat(head_1, ..., head_h)W^O")

    # Heading 3.3
    c.setFont("Helvetica-Bold", 11)
    c.drawString(72, 585, "3.3 Position-wise Feed-Forward Networks")

    # Full-width prose with short radical bar (< 0.06 width = < 36.7pt) crossing it + hyphens
    c.setFont("Helvetica", 10)
    c.drawString(
        72,
        560,
        "We scale dot products by 1/sqrt(d_model) and compute next-token probabilities via pre-softmax logits.",
    )
    c.line(205, 569, 228, 569)  # width = 23pt -> 23/612 = 0.0375 < 0.06

    # Heading 3.4 & paragraph
    c.setFont("Helvetica-Bold", 11)
    c.drawString(72, 505, "3.4 Embeddings and Softmax")
    c.setFont("Helvetica", 10)
    c.drawString(
        72,
        485,
        "Similarly to other sequence transduction models, we use learned embeddings to convert input tokens.",
    )

    # Centered bottom page number '5' (y_pt=38 -> top-down y0 = (792-48)/792 = 0.939 >= 0.91)
    c.setFont("Helvetica", 10)
    c.drawString(303, 38, "5")

    c.showPage()
    c.save()


def test_w3_attention_like_single_col_baseline_merge_equation_and_page_number_filter(
    tmp_path: Path,
) -> None:
    from deeptutor.reading.bilingual_translate import _extract_reading_order_paragraphs

    pdf_path = tmp_path / "attention_p5.pdf"
    _build_attention_like_pdf(pdf_path)

    out = extract_pdfium_layout_blocks(pdf_path, 1)
    _assert_plain_python_tree(out)
    assert out["scan_only"] is False
    blocks = out["blocks"]

    # 1. Centered bottom page number '5' filtered out & not duplicated
    all_texts = [str(b.get("text") or "").strip() for b in blocks]
    assert "5" not in all_texts

    # 2. Horizontal baseline merge fuses W_i^Q ... into the prose line without overlapping micro-fragments
    prose_blocks = [b for b in blocks if not b["protected_zone"]]
    assert any("Transformer uses multi-head attention" in b["text"] for b in prose_blocks)
    # Must not emit standalone tiny micro-fragments "Q", "i", "d_model x d_k"
    for frag in ("Q", "i", "d_model x d_k"):
        assert not any(b["text"].strip() == frag for b in prose_blocks)

    # Ensure no two non-protected blocks overlap heavily (no duplicate column split or micro-overlap)
    for i, b1 in enumerate(prose_blocks):
        x0a, y0a, x1a, y1a = b1["bbox_norm_01"]
        for b2 in prose_blocks[i + 1 :]:
            x0b, y0b, x1b, y1b = b2["bbox_norm_01"]
            ix = max(0.0, min(x1a, x1b) - max(x0a, x0b))
            iy = max(0.0, min(y1a, y1b) - max(y0a, y0b))
            inter = ix * iy
            area_min = min((x1a - x0a) * (y1a - y0a), (x1b - x0b) * (y1b - y0b))
            if area_min > 0:
                assert (inter / area_min) < 0.25, f"Overlapping blocks found: {b1} vs {b2}"

    # 3. Centered MultiHead(...) = Concat(...) protected as interline_equation (text cleared on protected_zone)
    assert any(
        b["block_type"] == "interline_equation"
        and b["protected_zone"]
        and b["text"] == ""
        and 0.16 <= b["bbox_norm_01"][1] <= 0.23
        for b in blocks
    ), f"MultiHead = Concat was not protected as interline_equation: {blocks}"
    assert not any("MultiHead" in b.get("text", "") for b in prose_blocks)

    # 4. Full-width prose with short radical bar + next-token / pre-softmax NOT misclassified as equation
    assert any(
        not b["protected_zone"]
        and "next-token" in b["text"]
        and "pre-softmax" in b["text"]
        for b in prose_blocks
    ), f"Prose with short radical bar & hyphens was misclassified: {blocks}"

    # 5. Not misclassified as 2-column: headings 3.2.3, 3.3, 3.4 appear in strict top-to-bottom order
    y_by_heading = {}
    for h in ("3.2.3", "3.3", "3.4"):
        idx = next(i for i, b in enumerate(blocks) if h in b.get("text", ""))
        y_by_heading[h] = idx
    assert y_by_heading["3.2.3"] < y_by_heading["3.3"] < y_by_heading["3.4"]

    # 6. Side-by-side _extract_reading_order_paragraphs also preserves single-col order & drops '5'
    store = ReadingStore(root=tmp_path / "reading_store")
    mf = store.ingest(pdf_path)
    paras = _extract_reading_order_paragraphs(store, mf.material_id, 1)
    assert paras
    assert all(p.strip() != "5" for p in paras)
    idx_323 = next(i for i, p in enumerate(paras) if "3.2.3" in p)
    idx_33 = next(i for i, p in enumerate(paras) if "3.3" in p)
    idx_34 = next(i for i, p in enumerate(paras) if "3.4" in p)
    assert idx_323 < idx_33 < idx_34


@pytest.mark.asyncio
async def test_w3_id_keyed_missing_id_single_retry_and_v2_cache_salt_eviction(
    monkeypatch, tmp_path: Path
) -> None:
    from deeptutor.reading.bilingual_translate import translate_reading_page_bilingual

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        pdf_path = tmp_path / "id_keyed.pdf"
        c = Canvas(str(pdf_path), pagesize=(600, 800))
        c.setFont("Helvetica", 12)
        c.drawString(50, 700, "First paragraph introducing self-attention over input tokens.")
        c.drawString(50, 620, "Second paragraph describing scaled dot-product projections.")
        c.drawString(50, 540, "Third paragraph summarizing residual layer normalization.")
        c.showPage()
        c.save()

        store = ReadingStore(root=tmp_path / "data" / "reading")
        mf = store.ingest(pdf_path)
        cache_db = tmp_path / "data" / "reading" / "ai_artifact_cache.sqlite3"
        ov_cache = _BilingualOverlayCache(db_path=cache_db)
        pg_cache = _BilingualPageCache(db_path=cache_db)

        # 1. Pre-seed legacy (non-v2|) cache entries to prove v2| salt evicts them cleanly
        pdf_sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        ov_cache.put_overlay(
            pdf_sha,
            1,
            "zh",
            "pdf_backend_fallback",
            "legacy_unversioned_hash",
            [{"block_id": "stale", "translated_text": "STALE_OVERLAY"}],
        )
        pg_cache.put_bilingual(
            mf.material_id,
            1,
            "legacy_unversioned_page_hash",
            "zh",
            {"pairs": [{"index": 0, "source": "s", "translation": "STALE_SBS"}]},
        )

        # 2. Overlay ID-keyed JSON batch omits key "1" -> triggers single-item retry for "1" with 0 shift
        ov_prompts: list[str] = []

        async def mock_overlay_llm(*, prompt: str, system_prompt: str):
            del system_prompt
            ov_prompts.append(prompt)
            if len(ov_prompts) == 1:
                return json.dumps(
                    {"translations": {"0": "第一段译文", "2": "第三段译文"}},
                    ensure_ascii=False,
                )
            assert "Second paragraph" in prompt
            return json.dumps({"translations": {"0": "第二段补译"}}, ensure_ascii=False)

        ov_res = await translate_page_bilingual_overlay(
            store,
            mf.material_id,
            1,
            target_lang="zh",
            cache=ov_cache,
            llm_complete=mock_overlay_llm,
        )
        assert ov_res["cached"] is False
        assert len(ov_prompts) == 2
        texts = [b["translated_text"] for b in ov_res["blocks"] if not b["protected_zone"]]
        assert texts == ["第一段译文", "第二段补译", "第三段译文"]
        assert "STALE_OVERLAY" not in json.dumps(ov_res, ensure_ascii=False)

        # 3. Side-by-side ID-keyed JSON omits key "1" -> triggers single-item retry with 0 shift
        sbs_prompts: list[str] = []

        async def mock_sbs_llm(*, prompt: str, system_prompt: str):
            del system_prompt
            sbs_prompts.append(prompt)
            if len(sbs_prompts) == 1:
                return json.dumps(
                    {"translations": {"0": "并排第一段", "2": "并排第三段"}},
                    ensure_ascii=False,
                )
            assert "Second paragraph" in prompt
            return json.dumps({"translations": {"0": "并排第二段补译"}}, ensure_ascii=False)

        sbs_res = await translate_reading_page_bilingual(
            store,
            mf.material_id,
            1,
            target_lang="zh",
            cache=pg_cache,
            llm_complete=mock_sbs_llm,
        )
        assert sbs_res["cached"] is False
        assert len(sbs_prompts) == 2
        assert [p["translation"] for p in sbs_res["pairs"]] == [
            "并排第一段",
            "并排第二段补译",
            "并排第三段",
        ]
        assert "STALE_SBS" not in json.dumps(sbs_res, ensure_ascii=False)
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()

