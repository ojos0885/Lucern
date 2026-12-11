"""R83 Batch B backend tests: single-material full search + source-page X-Page-Count & stat SHA-256 cache."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.reading import router as reading_router
from deeptutor.services.rag import source_visuals
from tests._pdf_fixtures import PdfFixture


def _make_sample_pdf(path: Path, pages: list[str]) -> None:
    doc = PdfFixture()
    for text in pages:
        page = doc.add_page()
        if text:
            page.text((72, 72), text)
    doc.save(path)
    doc.close()


def test_source_visuals_page_image_returns_page_count_and_caches_sha256(
    tmp_path: Path, monkeypatch
):
    kb_dir = tmp_path / "kb"
    raw = kb_dir / "raw"
    raw.mkdir(parents=True)
    pdf_path = raw / "calc.pdf"
    _make_sample_pdf(pdf_path, ["Page 1 intro", "Page 2 theorem", "Page 3 proof"])

    calls = 0
    real_sha = source_visuals._sha256_file

    def _counting_sha(p: Path) -> str:
        nonlocal calls
        calls += 1
        return real_sha(p)

    source_visuals._STAT_SHA256_CACHE.clear()
    monkeypatch.setattr(source_visuals, "_sha256_file", _counting_sha)

    rec1, img1 = source_visuals.page_image(kb_dir, "calc.pdf", 1, allow_hash_cache=True)
    assert rec1["page_count"] == 3
    assert len(img1) > 100
    assert calls == 1  # Computed once and reused on post-open verification

    rec2, img2 = source_visuals.page_image(
        kb_dir,
        "calc.pdf",
        2,
        expected_hash=rec1["source_document_id"],
        allow_hash_cache=True,
    )
    assert rec2["page_count"] == 3
    assert len(img2) > 100
    assert calls == 1  # Adjacent page flip reused stat-keyed SHA-256 cache!


def test_reading_single_material_search_scans_beyond_120_pages_and_counts_scans(monkeypatch):
    app = FastAPI()
    app.include_router(reading_router, prefix="/reading")
    client = TestClient(app)

    pages = [
        (i, "" if i in (2, 3) else (f"Theorem {i}: Fourier transform convergence" if i in (1, 150) else f"Ordinary lecture page {i} content with enough text."))
        for i in range(1, 161)
    ]

    fake_store = SimpleNamespace(
        manifest=lambda mid: SimpleNamespace(material_id=mid, unit_count=160),
        iter_units=lambda mid: iter(pages),
    )

    monkeypatch.setattr("deeptutor.api.routers.reading._store", lambda: fake_store)
    monkeypatch.setattr("deeptutor.api.routers.reading.assert_learning_material", lambda mid: None)

    resp = client.get("/reading/materials/mat-160/search", params={"q": "Fourier"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_hits"] == 2
    assert [h["locator"] for h in data["hits"]] == [1, 150]
    assert [(h["match_index"], h["match_text"]) for h in data["hits"]] == [
        (0, "Fourier"),
        (0, "Fourier"),
    ]
    assert all("Fourier transform" in h["snippet"] for h in data["hits"])
    assert data["empty_text_pages_count"] == 2
    assert data["unit_count"] == 160

    # Zero hits still honestly reports scan pages lacking a text layer
    miss = client.get("/reading/materials/mat-160/search", params={"q": "NoSuchTermXYZ"})
    assert miss.status_code == 200
    miss_data = miss.json()
    assert miss_data["total_hits"] == 0
    assert miss_data["hits"] == []
    assert miss_data["empty_text_pages_count"] == 2
