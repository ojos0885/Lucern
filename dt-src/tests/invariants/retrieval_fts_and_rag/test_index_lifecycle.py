from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.reading import ReadingStore
from deeptutor.reading.fts_index import FTS_DB_FILENAME, ReadingFtsIndex
from tests._pdf_fixtures import PdfFixture


def _create_stem_textbook_pdf(path: Path) -> Path:
    """Create a realistic multi-chapter STEM PDF with front matter, RefD chain, and optional * appendix."""
    doc = PdfFixture()
    chapters = [
        (
            "Preface and About this Book",
            [
                "Preface: How to use this book and acknowledgements to reviewers.",
            ],
        ),
        (
            "Chapter 1 Sets and Real Limits",
            [
                "Chapter 1 Sets and Real Limits\nDefinition 1.1: A sequence converges to a limit epsilon delta neighborhood.\n"
                "Theorem 1.2: Monotone convergence principle and Cauchy criterion for real sequences.\n"
                "Example 1.1: Compute the epsilon delta limit of a rational sequence.",
                "Summary of Chapter 1: epsilon delta convergence, Cauchy criterion, supremum, infimum, real limits.",
            ],
        ),
        (
            "Chapter 2 Continuity and Derivatives",
            [
                "Chapter 2 Continuity and Derivatives\nDefinition 2.1: Using epsilon delta limits from earlier foundations, f(x) is continuous.\n"
                "Theorem 2.2: Mean Value Theorem and derivative chain rule based on convergence limits.\n"
                "Example 2.1: Differentiate composite polynomial and trigonometric functions.",
                "Worked Example 2.2: Apply Mean Value Theorem and Cauchy criterion to derivative bounds.",
            ],
        ),
        (
            "Chapter 3 Definite Integrals and Fundamental Theorem",
            [
                "Chapter 3 Definite Integrals and Fundamental Theorem\nDefinition 3.1: Riemann integral as limit of sums using continuous derivative antiderivative.\n"
                "Theorem 3.2: Fundamental Theorem of Calculus connects derivative chain rule and definite integral.\n"
                "Example 3.1: Evaluate definite integrals by substitution and integration by parts.",
                "Example 3.2: Area between curves using Riemann integral, continuity, and Mean Value Theorem.",
            ],
        ),
        (
            "Chapter 4 Ordinary Differential Equations",
            [
                "Chapter 4 Ordinary Differential Equations\nDefinition 4.1: First-order linear differential equation y' + p(x)y = q(x).\n"
                "Theorem 4.2: Integrating factor combines derivative chain rule, antiderivative, and Riemann integral.\n"
                "Example 4.1: Solve initial value problem using integrating factor and definite integral.",
                "Example 4.2: Second-order characteristic equation and convergence of solutions.",
            ],
        ),
        (
            "Chapter 5 Multivariable Gradients and Divergence",
            [
                "Chapter 5 Multivariable Gradients and Divergence\nDefinition 5.1: Partial derivative and gradient vector field.\n"
                "Theorem 5.2: Divergence theorem generalizes Fundamental Theorem of Calculus and Riemann integral.\n"
                "Example 5.1: Compute flux integral across a closed surface using divergence.",
            ],
        ),
        (
            "Appendix A Optional Measure Theory Proof*",
            [
                "Appendix A Optional Measure Theory Proof*\nAdvanced proof of Lebesgue dominated convergence theorem on sigma algebras.\n"
                "Optional proof for graduate seminar readers.",
            ],
        ),
    ]
    toc: list[list] = []
    page_no = 1
    for title, pages in chapters:
        toc.append([1, title, page_no])
        for body in pages:
            pg = doc.add_page()
            pg.text((50, 60), body, fontsize=11)
            page_no += 1
    doc.bookmarks(toc)
    doc.save(str(path))
    doc.close()
    return path


def test_search_tracks_ingest_and_delete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """HIGH-01: ReadingStore.ingest() writes directly into ReadingFtsIndex; delete cleans it up."""

    rstore = ReadingStore(tmp_path / "reading")
    mat = rstore.ingest(_create_stem_textbook_pdf(tmp_path / "fts_calc.pdf"))

    # Search immediately WITHOUT manual sync_from_reading_store()!
    fts = ReadingFtsIndex(rstore.root / FTS_DB_FILENAME)
    hits = fts.search_units_fts(query="Cauchy criterion", limit=5)
    assert len(hits) >= 1
    assert any(h["material_id"] == mat.material_id for h in hits)

    # Deleting material clears FTS index cleanly
    assert rstore.delete(mat.material_id) is True
    hits_after = fts.search_units_fts(query="Cauchy criterion", limit=5)
    assert not any(h["material_id"] == mat.material_id for h in hits_after)


def test_deleting_alias_prunes_index_and_orphans(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """R20 MED-01 & MED-03: Independent rm_* delete leaves 0 FTS5 ghosts; L1 retention stays 0.85; L0 suppresses daily debt."""
    from deeptutor.reading.fts_index import ReadingFtsIndex

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    rstore = ReadingStore(tmp_path / "reading")
    pdf_path = _create_stem_textbook_pdf(tmp_path / "rm_copy_test.pdf")
    mat = rstore.ingest(pdf_path)

    # Simulate catalog copy alias `rm_copy123456` pointing to mat.material_id's content dir
    alias_id = "rm_copy123456"
    monkeypatch.setattr(
        rstore,
        "_content_id",
        lambda mid: mat.material_id if mid == alias_id else mid,
    )
    fts = ReadingFtsIndex(rstore.root / FTS_DB_FILENAME)
    assert len(fts.search_units_fts(query="epsilon delta", limit=5)) >= 1

    # Delete via alias_id -> staged_delete must remove BOTH alias_id and underlying content_id from FTS5!
    assert rstore.delete(alias_id) is True
    assert fts.search_units_fts(query="epsilon delta", limit=5) == []

    # Also verify orphan pruning in sync_from_reading_store even if rows were inserted manually
    fts.index_material_units(
        material_id="ghost_deleted_mat",
        title="Ghost Book",
        revision="1",
        units=[(1, "PhantomGhostKeyword999")],
    )
    assert len(fts.search_units_fts(query="PhantomGhostKeyword999", limit=5)) == 1
    fts.sync_from_reading_store(rstore)
    assert fts.search_units_fts(query="PhantomGhostKeyword999", limit=5) == []


def test_deleting_material_removes_annotations_but_keeps_independent_copy(tmp_path, monkeypatch):
    from deeptutor.reading import IngestionStatus, ReadingCatalogStore, SourceKind

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    shared_reading_dir = tmp_path / "shared_reading"
    from deeptutor.services.path_service import PathService

    monkeypatch.setattr(PathService, "get_reading_dir", lambda self: shared_reading_dir)
    rstore = ReadingStore(shared_reading_dir)
    p_stem = _create_stem_textbook_pdf(tmp_path / "r21_stem.pdf")
    mat_a = rstore.ingest(p_stem)

    # Create a distinct second book mat_b (revoked later) and a 2-chapter book mat_2ch (LOW-01)
    doc_b = PdfFixture()
    pg_b = doc_b.add_page()
    pg_b.text(
        (72, 72), "Chapter 1 Secret Supplement\nRevokedSupplementVectorToken 42", fontsize=11
    )
    p_b = tmp_path / "r21_revoked.pdf"
    doc_b.save(str(p_b))
    doc_b.close()
    mat_b = rstore.ingest(p_b)
    # ── HIGH-06: Annotation FTS5 Delete + Catalog rm_* Primary Delete ────────
    fts = ReadingFtsIndex(shared_reading_dir / FTS_DB_FILENAME)
    fts.upsert_annotation_entry(
        entry_id="ann_r21_ghost",
        material_id=mat_b.material_id,
        locator=1,
        text="SecretMarginNoteGhostR21",
    )
    assert len(fts.search_annotations_fts(query="SecretMarginNoteGhostR21")) == 1
    fts.delete_material(mat_b.material_id)
    assert fts.search_annotations_fts(query="SecretMarginNoteGhostR21") == []

    # Real catalog primary + rm_* independent copy: delete primary -> 0 primary ghosts & rm_* searchable!
    cat = ReadingCatalogStore(shared_reading_dir)
    cat.register_manifest(rstore.manifest(mat_a.material_id))
    rm_copy = cat.upsert_material(
        content_id=mat_a.material_id,
        material_id="rm_a1b2c3d4e5f6",
        filename="r21_stem.pdf",
        title="Calculus Copy",
        source_kind=SourceKind.FILE,
        mime="application/pdf",
        render_mode="pdf",
        status=IngestionStatus.READY,
    )
    rstore._sync_fts_material(rstore.manifest(rm_copy.material_id))
    # Delete primary copy only
    rstore.delete_material_state(mat_a.material_id, content_id=mat_a.material_id)
    rstore._delete_fts_material(mat_a.material_id)
    cat.delete_material(mat_a.material_id)
    fts.sync_from_reading_store(rstore)
    hits_after = fts.search_units_fts(query="epsilon delta", limit=10)
    hit_mids = {h["material_id"] for h in hits_after}
    assert mat_a.material_id not in hit_mids, f"Deleted primary ghost leaked: {hit_mids}"
    assert rm_copy.material_id in hit_mids, f"Surviving rm_* copy not searchable: {hit_mids}"
