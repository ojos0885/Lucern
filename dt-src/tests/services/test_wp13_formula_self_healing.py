"""WP-13 regression tests:
1. Zero-cost PDF Formula Anomaly Sniffer (clean vs garbled Unicode, broken LaTeX, vertical math rivers).
2. Targeted 220-DPI VLM formula self-healing with versioned ReadingStore revision commit & rollback safety.
3. Visual chunk `bbox_space` preservation/inference in LlamaIndexPipeline._nodes_to_result.
4. Scoped nonexistent problem-number over-answering guard in exercise_lookup + pipeline.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from deeptutor.reading.formula_repair import (
    heal_page_formulas,
    scan_material_formula_anomalies,
    sniff_formula_anomalies,
)
from deeptutor.reading.store import ReadingStore
from deeptutor.services.rag.pipelines.native.exercise_lookup import lookup_exercises
from deeptutor.services.rag.pipelines.native.pipeline import LlamaIndexPipeline
from tests._pdf_fixtures import PdfFixture

# ---------------------------------------------------------------------------
# 1. Zero-Cost Formula Anomaly Sniffer
# ---------------------------------------------------------------------------


def test_formula_anomaly_sniffer_distinguishes_clean_and_corrupted_pages() -> None:
    clean = (
        "定理 3.2（拉格朗日中值定理）若函数 $f(x)$ 在闭区间 $[a, b]$ 上连续，"
        "在开区间 $(a, b)$ 内可导，则至少存在一点 $\\xi \\in (a, b)$ 使得\n"
        "$$f(b) - f(a) = f'(\\xi)(b - a)$$"
    )
    assert sniff_formula_anomalies(clean).corrupted is False

    # Garbled Unicode / PUA Type1 font loss
    garbled = "定理 3.2: 设函数 f(x) 满足 \ufffd\ue001\ue002 \ufffd dx = 1"
    rep_g = sniff_formula_anomalies(garbled)
    assert rep_g.corrupted is True
    assert "garbled_unicode_glyphs" in rep_g.reasons

    # Unbalanced LaTeX delimiters
    unbalanced = "根据公式 $f(x) = \\frac{1}{x} + x^2 可得极限为 0。"
    rep_u = sniff_formula_anomalies(unbalanced)
    assert rep_u.corrupted is True
    assert "unbalanced_latex_delimiters" in rep_u.reasons

    # Unclosed LaTeX environment
    unclosed = "推导如下：\\begin{align} x + y &= 1 \\\\ x - y &= 0"
    rep_e = sniff_formula_anomalies(unclosed)
    assert rep_e.corrupted is True
    assert "unclosed_latex_environment" in rep_e.reasons

    # Vertically fragmented math in extracted page text
    river = "方程展开：\nx\n2\n+\ny\n2\n=\n1\n因此有界。"
    rep_r = sniff_formula_anomalies(river)
    assert rep_r.corrupted is True
    assert "fragmented_math_lines" in rep_r.reasons


# ---------------------------------------------------------------------------
# 2. Targeted High-DPI Self-Healing & Versioned Revision Commit
# ---------------------------------------------------------------------------


def _make_two_page_pdf(path: Path) -> None:
    doc = PdfFixture()
    p1 = doc.add_page()
    p1.text((72, 72), "Page 1: Clean prose without math errors. Lagrange theorem holds.")
    p2 = doc.add_page()
    p2.text((72, 72), "Page 2: Broken math extract \ufffd\ufffd\ufffd integral x dx")
    doc.save(path)
    doc.close()


@pytest.mark.asyncio
async def test_heal_page_formulas_skips_clean_and_commits_versioned_revision(tmp_path: Path) -> None:
    pdf_path = tmp_path / "textbook.pdf"
    _make_two_page_pdf(pdf_path)

    store = ReadingStore(root=tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="textbook.pdf")
    mid = manifest.material_id
    rev1 = manifest.revision

    # Inject a known corrupted text layer on page 2 while keeping page 1 clean
    from deeptutor.reading.page_snapshots import apply_page_text

    res_corrupt = apply_page_text(
        store,
        mid,
        locator=2,
        text="第 2 页公式乱码：\ufffd\ue001\ufffd $f(x) = \\begin{align} x^2",
        expected_revision=rev1,
        repair_id="a" * 32,
    )
    corrupt_rev = int(res_corrupt["revision"])

    flagged = scan_material_formula_anomalies(store, mid)
    assert [item["locator"] for item in flagged] == [2]

    # Page 1 is clean -> MUST skip VLM at 0 calls
    async def fail_vlm(*_args, **_kwargs):
        raise AssertionError("VLM must not be called for clean pages!")

    clean_res = await heal_page_formulas(store, mid, 1, vision_caller=fail_vlm)
    assert clean_res["ok"] is True
    assert clean_res["skipped"] is True
    assert clean_res["reason"] == "page_clean"

    # Page 2 degraded VLM output -> MUST be rejected without mutating revision
    async def bad_vlm(_png, _sys, _usr):
        return ("\ufffd\ufffd\ufffd\ue001\ue002\ue003 $broken \\begin{align}", "bad-vlm")

    rejected = await heal_page_formulas(store, mid, 2, vision_caller=bad_vlm, force=False)
    assert rejected["ok"] is False
    assert rejected["reason"] == "repair_quality_rejected"
    assert store.manifest(mid).revision == corrupt_rev

    # Page 2 clean VLM output -> commits new versioned revision & preserves old revision!
    vlm_calls = 0

    async def good_vlm(png_bytes: bytes, _sys: str, _usr: str):
        nonlocal vlm_calls
        vlm_calls += 1
        assert png_bytes.startswith(b"\x89PNG")
        return ("第 2 页公式已修复：$$\\int_0^1 x^2 \\, dx = \\frac{1}{3}$$", "qwen-vl-max")

    healed = await heal_page_formulas(store, mid, 2, vision_caller=good_vlm, force=True)
    assert healed["ok"] is True
    assert healed["healed"] is True
    assert healed["applied"] is True
    assert healed["revision"] > corrupt_rev
    assert vlm_calls == 1
    assert "\\frac{1}{3}" in store.revision_unit_text(mid, healed["revision"], 2)
    # Prior revision remains intact for rollback!
    assert "\ufffd" in store.revision_unit_text(mid, corrupt_rev, 2)


# ---------------------------------------------------------------------------
# 3. Visual Chunk bbox_space Preservation in _nodes_to_result
# ---------------------------------------------------------------------------


def test_nodes_to_result_preserves_and_infers_bbox_space(tmp_path: Path) -> None:
    pipeline = LlamaIndexPipeline(kb_base_dir=str(tmp_path))
    n1 = SimpleNamespace(
        score=0.9,
        node=SimpleNamespace(
            node_id="v1",
            text="Figure 1: Eigenvalue plot",
            metadata={
                "content_type": "source_visual",
                "visual_asset_id": "asset-1",
                "source_document_id": "sha1",
                "source_locator": "blocks.json#/4",
                "bbox": [120, 240, 880, 620],
            },
        ),
    )
    n2 = SimpleNamespace(
        score=0.8,
        node=SimpleNamespace(
            node_id="v2",
            text="Figure 2: Normalized crop",
            metadata={
                "content_type": "source_visual",
                "visual_asset_id": "asset-2",
                "source_document_id": "sha2",
                "bbox": [0.1, 0.2, 0.9, 0.8],
            },
        ),
    )
    n3 = SimpleNamespace(
        score=0.7,
        node=SimpleNamespace(
            node_id="v3",
            text="Figure 3: Explicit space",
            metadata={
                "content_type": "source_visual",
                "visual_asset_id": "asset-3",
                "source_document_id": "sha3",
                "bbox": [10, 20, 300, 400],
                "bbox_space": "custom_canvas_px",
            },
        ),
    )
    res = pipeline._nodes_to_result("figure", [n1, n2, n3])
    assert res["sources"][0]["bbox_space"] == "normalized_0_1000"
    assert res["sources"][1]["bbox_space"] == "normalized_0_1"
    assert res["sources"][2]["bbox_space"] == "custom_canvas_px"


# ---------------------------------------------------------------------------
# 4. Scoped Nonexistent Problem-Number Over-Answering Guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scoped_nonexistent_exercise_returns_not_found_instead_of_semantic_fallback(
    tmp_path: Path,
) -> None:
    kb_dir = tmp_path / "kb_math"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    pdf_path = raw_dir / "book.pdf"
    doc = PdfFixture()
    page = doc.add_page()
    page.text((50, 60), "4.1 EXERCISES\n1 First real exercise\n2 Second real exercise")
    doc.save(pdf_path)
    doc.close()

    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    short_hash = digest[:16]
    parse_cache = tmp_path / "parse_cache"
    entry_dir = parse_cache / short_hash[:2] / short_hash / "mineru-v1"
    entry_dir.mkdir(parents=True)
    (entry_dir / "manifest.json").write_text(
        json.dumps(
            {
                "source_hash": short_hash,
                "signature": "mineru-v1",
                "created_at": "2026-11-23T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    (entry_dir / "full_content_list.json").write_text(
        json.dumps(
            [
                {"type": "text", "text": "4.1 EXERCISES", "page_idx": 0},
                {"type": "text", "text": "1 First real exercise", "page_idx": 0},
                {"type": "text", "text": "2 Second real exercise", "page_idx": 0},
            ]
        ),
        encoding="utf-8",
    )

    from deeptutor.services.rag.source_pages import SOURCE_SCHEMA_VERSION

    storage_dir = kb_dir / "storage"
    storage_dir.mkdir(parents=True)
    (storage_dir / "source_pages.json").write_text(
        json.dumps(
            {
                "schema_version": SOURCE_SCHEMA_VERSION,
                "pages": [
                    {
                        "document_key": "book.pdf",
                        "source_digest": digest,
                        "source_schema_version": SOURCE_SCHEMA_VERSION,
                        "parser_signature": "mineru-v1",
                        "page_index": 0,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    # Scoped lookup for nonexistent §4.1 第99题 MUST return explicit `not_found` (NOT None!)
    exact = lookup_exercises(
        "§4.1 第99题怎么做",
        kb_dir,
        parse_cache,
        document_keys=("book.pdf",),
        storage_dir=storage_dir,
    )
    assert exact is not None
    assert exact["sources"] == []
    assert exact["exercise_status"][0]["status"] == "not_found"
    assert "不得猜测题干" in exact["content"]
