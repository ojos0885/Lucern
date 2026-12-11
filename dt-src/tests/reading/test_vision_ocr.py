"""Unit & API tests for R81 Batch 4 lazy PDF VLM OCR + SQLite caching."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading as reading_router
from deeptutor.reading.models import ReadingError
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.vision_ocr import (
    MAX_BATCH_OCR_PAGES,
    ocr_pdf_batch,
    ocr_pdf_page,
    page_needs_vision_ocr,
)
from tests._pdf_fixtures import PdfFixture, solid_png


def _make_png_bytes() -> bytes:
    return solid_png((32, 32), 240)


def _make_mixed_pdf(path: Path) -> Path:
    """Page 1: clean prose; Page 2: scanned image page with no text."""
    doc = PdfFixture()
    p1 = doc.add_page(width=400, height=500)
    p1.text(
        (40, 80),
        "Chapter 1: Linear Algebra Fundamentals. Every vector space admits a basis and linear maps preserve combinations.",
        fontsize=12,
    )
    p2 = doc.add_page(width=400, height=500)
    p2.image((30, 30, 360, 420), stream=_make_png_bytes())
    doc.save(str(path))
    doc.close()
    return path


def _make_multipage_image_pdf(path: Path, page_count: int) -> Path:
    img = _make_png_bytes()
    doc = PdfFixture()
    for _ in range(page_count):
        p = doc.add_page(width=300, height=400)
        p.image((20, 20, 260, 340), stream=img)
    doc.save(str(path))
    doc.close()
    return path


def test_page_needs_vision_ocr_detection() -> None:
    assert page_needs_vision_ocr("", has_images=True) is True
    assert page_needs_vision_ocr("[图片 1]", has_images=True) is True
    assert page_needs_vision_ocr("", has_images=False) is False
    assert (
        page_needs_vision_ocr(
            "This is a clean textbook paragraph with plenty of readable text.",
            has_images=True,
        )
        is False
    )
    # Garbled formula glyph artifacts should trigger Vision OCR flag
    garbled = "定理 2.1: \ufffd\ufffd\ufffd f(x) = \uf0e5 \uf0b6 \uf0d1 \uf0f2 dx " * 4
    assert page_needs_vision_ocr(garbled, has_images=False) is True


def test_pdf_ingest_flags_needs_vision_ocr_pages_with_zero_vlm_calls(tmp_path: Path) -> None:
    pdf_path = _make_mixed_pdf(tmp_path / "mixed.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="mixed.pdf")

    assert manifest.render_mode == "pdf"
    assert manifest.unit_count == 2
    assert manifest.needs_vision_ocr_pages == (2,)
    assert manifest.to_dict()["needs_vision_ocr_pages"] == [2]


def test_ocr_pdf_page_caches_commits_and_supports_bbox_crops(tmp_path: Path) -> None:
    pdf_path = _make_mixed_pdf(tmp_path / "mixed.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="mixed.pdf")

    calls: list[dict[str, Any]] = []

    async def fake_vlm(png_bytes: bytes, sys_p: str, usr_p: str) -> tuple[str, str]:
        assert png_bytes.startswith(b"\x89PNG")
        calls.append({"size": len(png_bytes), "sys": sys_p, "usr": usr_p})
        return ("$$\\int_0^1 x^2 dx = \\frac{1}{3}$$", "test-vlm-1")

    first = asyncio.run(
        ocr_pdf_page(
            store,
            manifest.material_id,
            2,
            vision_caller=fake_vlm,
        )
    )
    assert first["ok"] is True
    assert first["cached"] is False
    assert first["applied"] is True
    assert first["model_used"] == "test-vlm-1"
    assert len(calls) == 1

    # Store text updated and page 2 cleared from needs_vision_ocr_pages
    updated = store.manifest(manifest.material_id)
    assert 2 not in updated.needs_vision_ocr_pages
    assert "\\frac{1}{3}" in store.unit_text(manifest.material_id, 2)

    # Second call hits SQLite cache -> ZERO VLM invocations
    second = asyncio.run(
        ocr_pdf_page(
            store,
            manifest.material_id,
            2,
            vision_caller=fake_vlm,
        )
    )
    assert second["ok"] is True
    assert second["cached"] is True
    assert len(calls) == 1

    # BBox crop call caches separately and does not overwrite full page text
    async def crop_vlm(png_bytes: bytes, sys_p: str, usr_p: str) -> tuple[str, str]:
        assert png_bytes.startswith(b"\x89PNG")
        calls.append({"crop": True})
        return ("Crop formula: $E = mc^2$", "test-vlm-1")

    crop_res = asyncio.run(
        ocr_pdf_page(
            store,
            manifest.material_id,
            2,
            bbox=[0.1, 0.1, 0.8, 0.5],
            vision_caller=crop_vlm,
        )
    )
    assert crop_res["ok"] is True
    assert crop_res["cached"] is False
    assert crop_res["applied"] is False
    assert crop_res["bbox_key"] == "0.1000,0.1000,0.8000,0.5000"
    assert "\\frac{1}{3}" in store.unit_text(manifest.material_id, 2)
    assert len(calls) == 2

    # Same bbox crop hits cache with 0 additional calls
    crop_cached = asyncio.run(
        ocr_pdf_page(
            store,
            manifest.material_id,
            2,
            bbox=[100, 100, 800, 500],
            vision_caller=crop_vlm,
        )
    )
    assert crop_cached["ok"] is True
    assert crop_cached["cached"] is True
    assert len(calls) == 2


def test_ocr_pdf_page_graceful_when_no_vlm_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = _make_mixed_pdf(tmp_path / "mixed.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="mixed.pdf")

    monkeypatch.setattr(
        "deeptutor.services.llm.vision_bridge.resolve_vision_client",
        lambda: (None, "none"),
    )

    res = asyncio.run(ocr_pdf_page(store, manifest.material_id, 2, language="en"))
    assert res["ok"] is False
    assert res["vision_required"] is True
    assert res["applied"] is False
    assert "Settings" in res["message"]


def test_ocr_pdf_batch_rejects_pdf_over_30_pages(tmp_path: Path) -> None:
    pdf_path = _make_multipage_image_pdf(tmp_path / "long.pdf", MAX_BATCH_OCR_PAGES + 1)
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="long.pdf")

    with pytest.raises(ReadingError, match=str(MAX_BATCH_OCR_PAGES)):
        asyncio.run(ocr_pdf_batch(store, manifest.material_id))


def test_ocr_pdf_batch_enforces_concurrency_cap_2_and_sequential_commit(tmp_path: Path) -> None:
    pdf_path = _make_multipage_image_pdf(tmp_path / "short5.pdf", 5)
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="short5.pdf")
    assert manifest.needs_vision_ocr_pages == (1, 2, 3, 4, 5)

    in_flight = 0
    peak_in_flight = 0
    counter = 0

    async def slow_vlm(png_bytes: bytes, _sys_p: str, _usr_p: str) -> tuple[str, str]:
        nonlocal in_flight, peak_in_flight, counter
        in_flight += 1
        peak_in_flight = max(peak_in_flight, in_flight)
        await asyncio.sleep(0.03)
        counter += 1
        idx = counter
        in_flight -= 1
        return (f"Recognized page body #{idx}", "test-vlm-batch")

    res = asyncio.run(
        ocr_pdf_batch(
            store,
            manifest.material_id,
            vision_caller=slow_vlm,
            semaphore=asyncio.Semaphore(2),
        )
    )
    assert res["ok"] is True
    assert res["total"] == 5
    assert res["succeeded"] == 5
    assert res["cache_hits"] == 0
    assert peak_in_flight <= 2
    assert store.manifest(manifest.material_id).needs_vision_ocr_pages == ()
    for page_no in range(1, 6):
        assert "Recognized page body #" in store.unit_text(manifest.material_id, page_no)


def test_reading_router_vision_ocr_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = _make_mixed_pdf(tmp_path / "router.pdf")
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path, filename="router.pdf")

    monkeypatch.setattr(reading_router, "_store", lambda: store)
    monkeypatch.setattr(reading_router, "assert_learning_material_mutation", lambda _mid: None)

    async def fake_default_call(png_bytes: bytes, _sys_p: str, _usr_p: str) -> tuple[str, str]:
        return ("Router OCR $a^2 + b^2 = c^2$", "router-vlm")

    monkeypatch.setattr(
        "deeptutor.reading.vision_ocr._default_vision_call",
        fake_default_call,
    )

    app = FastAPI()
    app.include_router(reading_router.router, prefix="/api/reading")
    client = TestClient(app)

    resp = client.post(
        f"/api/reading/materials/{manifest.material_id}/pages/2/vision-ocr",
        json={"language": "zh"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["applied"] is True
    assert "a^2 + b^2 = c^2" in body["markdown"]

    batch_resp = client.post(
        f"/api/reading/materials/{manifest.material_id}/vision-ocr-batch",
        json={"locators": [2], "language": "zh"},
    )
    assert batch_resp.status_code == 200
    batch_body = batch_resp.json()
    assert batch_body["ok"] is True
    assert batch_body["cache_hits"] == 1
