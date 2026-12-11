from __future__ import annotations

import base64
from pathlib import Path

import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore, extract
from deeptutor.services.llm import vision_bridge
from deeptutor.services.practice import question_harvester as qh
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from tests._pdf_fixtures import PdfFixture


def test_scanned_image_only_pdf_ingests_without_rejection(tmp_path: Path) -> None:
    """R72-1.1: Scanned PDF with zero native text must open immediately as scan_pending."""
    pdf_path = tmp_path / "scanned_calculus.pdf"
    with PdfFixture() as doc:
        doc.add_page(width=595, height=842)
        doc.add_page(width=595, height=842)
        doc.save(pdf_path)

    extraction = extract.extract_material(pdf_path)
    assert extraction.render_mode == "pdf"
    assert extraction.has_raw_view is True
    assert extraction.extractor == "pdfbackend+scan_pending"
    assert len(extraction.units) == 2

    reading_root = tmp_path / "reading"
    store = ReadingStore(reading_root)
    catalog = ReadingCatalogStore(reading_root)
    manifest = store.ingest(pdf_path, filename="scanned_calculus.pdf")
    catalog.register_manifest(manifest)
    assert manifest.extractor == "pdfbackend+scan_pending"
    assert manifest.unit_count == 2
    assert store.raw_path(manifest.material_id).is_file()


@pytest.mark.asyncio
async def test_vision_bridge_three_tiers_for_deepseek_text_only_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R72-1.2: Tier 0 (PDF vector bbox) -> Tier 1 (VLM eye) -> Tier 2 (explicit vision_required, zero fake card)."""
    db_path = tmp_path / "vision_bridge.db"
    SQLiteSessionStore(db_path)

    # Create a real text-layer PDF ingested in ReadingStore
    pdf_path = tmp_path / "prob.pdf"
    with PdfFixture() as doc:
        page = doc.add_page(width=595, height=842)
        page.text(
            (60, 120),
            "1. Compute the derivative of x^3 at x = 2.\nAnswer: 12\nExplanation: d/dx(x^3) = 3x^2 = 12.",
            fontsize=12,
        )
        doc.save(pdf_path)

    reading_root = tmp_path / "reading"
    rstore = ReadingStore(reading_root)
    manifest = rstore.ingest(pdf_path, filename="prob.pdf")

    # Simulate text-only primary LLM (like deepseek-chat) with NO vision support
    monkeypatch.setattr(vision_bridge, "primary_llm_supports_vision", lambda: False)
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (None, "none"))

    # Intercept ReadingStore inside extract_pdf_bbox_text so it points to our tmp reading_root
    orig_extract = vision_bridge.extract_pdf_bbox_text
    monkeypatch.setattr(
        vision_bridge,
        "extract_pdf_bbox_text",
        lambda mid, loc, bbox, reading_store=None: orig_extract(mid, loc, bbox, reading_store=rstore),
    )

    # Make _extract_via_llm fail/return empty so deterministic text parser proves Tier 0 text arrived cleanly
    async def _no_llm(**kwargs):
        return []

    monkeypatch.setattr(qh, "_extract_via_llm", _no_llm)
    tiny_png = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode("ascii")

    # 1. Tier 0: PDF vector bbox extraction works at 0 VLM cost even when primary LLM is text-only!
    tier0 = await qh.harvest_questions_preview(
        db_path,
        target="mistakes",
        file_base64=f"data:image/png;base64,{tiny_png}",
        filename="snip.png",
        mime_type="image/png",
        language="en",
        material_id=manifest.material_id,
        locator=1,
        bbox=[50, 50, 950, 350],
        strict_vision=True,
    )
    assert tier0["vision_mode"] == "pdf_vector_text"
    assert tier0["vision_required"] is False
    assert tier0["total"] == 1
    assert "derivative" in tier0["items"][0]["question"].lower()
    assert tier0["items"][0]["correct_answer"] == "12"

    # 2. Tier 2: Pure image screenshot with text-only LLM and NO VLM must NOT forge fake card when strict_vision=True
    tier2 = await qh.harvest_questions_preview(
        db_path,
        target="mistakes",
        file_base64=f"data:image/png;base64,{tiny_png}",
        filename="scan_snip.png",
        mime_type="image/png",
        language="zh",
        strict_vision=True,
    )
    assert tier2["vision_required"] is True
    assert tier2["total"] == 0
    assert tier2["items"] == []
    assert "视觉" in tier2["vision_message"]

    # 3. Tier 1: Configure dedicated VLM eye (`image_description_model`) -> bridges cleanly to text pipeline!
    class _FakeVlmClient:
        def supports_multimodal_images(self) -> bool:
            return True

        async def complete(self, prompt: str, **kwargs) -> str:
            return "1. Evaluate $\\int_0^1 2x dx$.\nAnswer: 1\nExplanation: Antiderivative is $x^2$."

    monkeypatch.setattr(
        vision_bridge,
        "resolve_vision_client",
        lambda: (_FakeVlmClient(), "image_description_model"),
    )
    tier1 = await qh.harvest_questions_preview(
        db_path,
        target="mistakes",
        file_base64=f"data:image/png;base64,{tiny_png}",
        filename="scan_snip.png",
        mime_type="image/png",
        language="en",
        strict_vision=True,
    )
    assert tier1["vision_mode"] == "vlm_bridge"
    assert tier1["vision_required"] is False
    assert tier1["total"] == 1
    assert tier1["items"][0]["correct_answer"] == "1"


@pytest.mark.asyncio
async def test_describe_image_with_vlm_export_and_ink_lasso_sympy_promotion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import base64

    from deeptutor.reading.ink_lasso_ai import _parse_json_lenient, analyze_ink_lasso
    from deeptutor.services.practice.step_verifier import diagnose_ink_lasso_handwriting

    class _FakeBoxVlm:
        async def complete(self, prompt: str, **kwargs) -> str:
            return '{"boxes": [{"label": "Controller", "x0": 0.1, "y0": 0.2, "x1": 0.4, "y1": 0.35}]}'

    monkeypatch.setattr(
        vision_bridge,
        "resolve_vision_client",
        lambda: (_FakeBoxVlm(), "image_description_model"),
    )
    raw = await vision_bridge.describe_image_with_vlm("data:image/png;base64,iVBORw0KGgo=", prompt="find boxes")
    assert '"Controller"' in raw

    # <think> stripping before JSON extraction
    parsed = _parse_json_lenient('<think>checking 2x+5=17 -> x=6</think>{"status": "error_found", "first_error_step": "Step 2"}')
    assert parsed["status"] == "error_found"
    assert parsed["first_error_step"] == "Step 2"

    # SymPy decisive recovery must promote status from "incomplete" -> "error_found"
    png_1x1 = base64.b64encode(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    ).decode("ascii")

    async def _fake_incomplete_vlm(_png: bytes, _sys: str, _usr: str) -> tuple[str, str]:
        import json as _json

        return (
            _json.dumps(
                {
                    "transcription_latex": "Step 1: 2x + 5 = 17\nStep 2: 2x = 22",
                    "status": "incomplete",
                    "first_error_step": "",
                    "hint": "",
                }
            ),
            "fake-vlm",
        )

    res = await analyze_ink_lasso(
        image_base64=png_1x1,
        mode="diagnose",
        language="en",
        vision_caller=_fake_incomplete_vlm,
    )
    assert res["status"] == "error_found"
    assert "2" in res["first_error_step"]

    # Non-SymPy prose derivation in offline heuristic mode must NOT falsely flag Step 1 algebraic error
    prose_diag = diagnose_ink_lasso_handwriting(
        "Assume f is continuous on [a,b]. By compactness, f attains its maximum.",
        language="en",
    )
    assert prose_diag["first_error_step"] is None
    assert prose_diag["misconception"] == {}
    assert "No algebraic step break detected" in prose_diag["zero_spoiler_hint"]
