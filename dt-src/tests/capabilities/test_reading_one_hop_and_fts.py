"""Tests for M10-Fast One-Hop Reading pre-loop injection, ReadingStore caching, and FTS5 gating."""

from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.capabilities.reading import MATERIAL_ID_KEY, VIEWPORT_KEY, ReadingCapability
from deeptutor.core.context import UnifiedContext
from deeptutor.reading import ReadingStore, fts_index
from deeptutor.reading.store import clear_reading_store_cache
from deeptutor.services.path_service import PathService
from tests._pdf_fixtures import PdfFixture


@pytest.fixture
def isolated_home(monkeypatch, tmp_path: Path):
    clear_reading_store_cache()
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    yield tmp_path
    clear_reading_store_cache()
    PathService.reset_instance()


def _make_pdf(path: Path, pages: list[str], *, bookmarks: list | None = None) -> None:
    doc = PdfFixture()
    for body in pages:
        page = doc.add_page()
        page.textbox((50, 50, 545, 780), body, fontsize=11)
    if bookmarks:
        doc.bookmarks(bookmarks)
    doc.save(path)
    doc.close()


def _reading_context(
    material_id: str,
    user_message: str = "",
    **reading_ext,
) -> UnifiedContext:
    ctx = UnifiedContext(user_message=user_message)
    ctx.metadata[MATERIAL_ID_KEY] = material_id
    if reading_ext:
        ctx.extension("reading").update(reading_ext)
    return ctx


class _StreamSpy:
    def __init__(self) -> None:
        self.tool_results: list[dict] = []

    async def tool_result(self, tool_name: str, content: str = "", **kwargs) -> None:
        self.tool_results.append({"tool_name": tool_name, "content": content, **kwargs})


def test_fts_skips_normalise_udf_for_long_natural_language_queries(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ReadingStore()
    pdf = isolated_home / "thermo.pdf"
    _make_pdf(
        pdf,
        [
            "Carnot cycle consists of two isothermal and two adiabatic reversible processes.",
            "Helmholtz free energy decreases during spontaneous isothermal isochoric evolution.",
        ],
    )
    mat = store.ingest(pdf)
    idx = fts_index.ReadingFtsIndex(store.root / fts_index.FTS_DB_FILENAME)

    udf_registrations: list[str] = []
    orig_connect = idx._connect

    class _ConnProxy:
        def __init__(self, inner):
            self._inner = inner

        def create_function(self, name, narg, func, **kwargs):
            udf_registrations.append(name)
            return self._inner.create_function(name, narg, func, **kwargs)

        def __getattr__(self, item):
            return getattr(self._inner, item)

    monkeypatch.setattr(idx, "_connect", lambda: _ConnProxy(orig_connect()))

    # Long natural-language query (> 48 chars) with a miss must NOT register/scan normalise_reading UDF.
    res_long = idx.search_reading_material(
        store,
        mat.material_id,
        "Explain the differences between irreversible magnetic hysteresis and quantum Hall effect in detail",
        limit=5,
    )
    assert list(res_long.hits) == []
    assert "normalise_reading" not in udf_registrations

    # Short formula / literal query with an FTS miss DOES register bounded normalise_reading fallback.
    udf_registrations.clear()
    _ = idx.search_reading_material(
        store,
        mat.material_id,
        "F = A - TS",
        limit=5,
    )
    assert "normalise_reading" in udf_registrations


def test_reading_store_mtime_cache_hits_and_invalidates_on_write(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.storage import sqlite_conn

    store = ReadingStore()
    pdf = isolated_home / "cached.pdf"
    _make_pdf(
        pdf,
        [
            "Page one content about Lagrangian mechanics.",
            "Page two content about Hamiltonians.",
        ],
    )
    mat = store.ingest(pdf)

    clear_reading_store_cache()
    open_calls = 0
    original_connect = sqlite_conn.connect_sqlite

    def _counting_connect(*args, **kwargs):
        nonlocal open_calls
        open_calls += 1
        return original_connect(*args, **kwargs)

    monkeypatch.setattr(sqlite_conn, "connect_sqlite", _counting_connect)

    # First read populates catalog + manifest cache; second/third reads avoid SQLite open.
    first = store.manifest(mat.material_id)
    assert first is not None
    after_first = open_calls
    assert store.has_manifest(mat.material_id) is True
    third = store.manifest(mat.material_id)
    assert third is not None
    assert open_calls == after_first

    # Deleting material invalidates cache cleanly.
    store.delete(mat.material_id)
    assert store.has_manifest(mat.material_id) is False


@pytest.mark.asyncio
async def test_one_hop_injects_top2_pages_adjacent_continuation_and_synthetic_tool_result(
    isolated_home: Path,
) -> None:
    store = ReadingStore()
    pdf = isolated_home / "continuation.pdf"
    # 12 pages (> 10-page short-book cap) so real One-Hop Top-2 + ±1 continuation triggers.
    pad = "Background mathematical preliminaries and standard definitions in textbook chapter. " * 15
    pages = [
        f"Chapter 1 Introduction to variational calculus. {pad}",
        (
            "Derivation of the Euler-Lagrange equation starts with action integral\n"
            "Proof: consider $$\\delta S = \\int_{t_1}^{t_2}"
        ),
        (
            "\\delta L\\,dt = 0$$ where boundary terms vanish, giving Euler-Lagrange result. "
            "See next page for examples."
        ),
        f"Chapter 2 Noether theorem symmetry and conservation laws. {pad}",
        f"Chapter 3 Canonical transformations and Poisson brackets. {pad}",
    ] + [f"Section {i} supplementary exercises. {pad}" for i in range(6, 13)]
    _make_pdf(pdf, pages, bookmarks=[[1, "Variational", 1], [1, "Noether", 4]])
    mat = store.ingest(pdf)

    cap = ReadingCapability()

    class _LedgerSpy:
        def __init__(self) -> None:
            self.pages: list[tuple[str, int]] = []
            self.searched = False
            self.confidences: list[float] = []

        def record_pages(self, doc_id: str, pages_list: list[int], **kwargs) -> None:
            self.pages.extend((doc_id, p) for p in pages_list)

        def mark_whole_book_searched(self) -> None:
            self.searched = True

        def update_confidence(self, value: float) -> None:
            self.confidences.append(value)

    ledger = _LedgerSpy()
    ctx = _reading_context(
        mat.material_id,
        user_message="Euler-Lagrange equation action integral proof",
    )
    ctx.extension("evidence_ledger")["ledger"] = ledger
    stream = _StreamSpy()

    block = await cap.pre_loop(ctx, stream)

    assert block is not None
    # Top-2 hit on page 2 + adjacent continuation page 3 (because page 2 has unclosed $$ formula).
    assert '<page locator="2">' in block.content
    assert '<page locator="3">' in block.content
    # Synthetic read_material tool_result emitted so downstream UI/telemetry tracks the one-hop pages.
    assert len(stream.tool_results) == 1
    assert stream.tool_results[0]["tool_name"] == "read_material"
    tool_meta = stream.tool_results[0]["metadata"]["tool_metadata"]
    assert tool_meta["material_id"] == mat.material_id
    assert 2 in tool_meta["locators"]
    assert 3 in tool_meta["locators"]
    # Ledger recorded page locators + confidence.
    assert any(p == 2 for _d, p in ledger.pages)
    assert any(p == 3 for _d, p in ledger.pages)
    assert ledger.confidences


@pytest.mark.asyncio
async def test_one_hop_budget_cap_and_viewport_has_render_reuse(
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReadingStore()
    pdf = isolated_home / "dense.pdf"
    long_p1 = "Entropy Boltzmann definition. " + ("detailed derivation step " * 250)
    long_p2 = "Entropy Shannon bridge. " + ("detailed information step " * 250)
    pad = "Supplementary chapter exercises and appendices. " * 20
    _make_pdf(pdf, [long_p1, long_p2, pad, pad, pad])
    mat = store.ingest(pdf)

    cap = ReadingCapability()
    render_probe_calls = 0

    def _forbid_render_probe(*args, **kwargs):
        nonlocal render_probe_calls
        render_probe_calls += 1
        return True

    monkeypatch.setattr(ReadingCapability, "_page_render_attached", staticmethod(_forbid_render_probe))
    ctx = _reading_context(
        mat.material_id,
        viewport_has_render=True,
        ephemeral_viewport=True,
    )
    ctx.metadata[VIEWPORT_KEY] = {
        "locator": 1,
        "selected_text": "Boltzmann definition",
        "kind": "region",
    }

    seed_text = cap.pre_loop_seed(ctx)
    # 2.5C already attached rendered pixels; pre_loop_seed reuses viewport_has_render without re-probing PDF.
    assert render_probe_calls == 0
    assert "rendered image of that page is attached" in seed_text

    # Local small-context budget (4_500) caps injected character length safely.
    ctx_local = _reading_context(
        mat.material_id,
        user_message="Entropy Boltzmann definition detailed derivation",
    )
    ctx_local.metadata["model_context_window"] = 8192
    block = await cap.pre_loop(ctx_local, _StreamSpy())
    assert block is not None
    assert len(block.content) <= 5500


@pytest.mark.asyncio
async def test_skip_kb_seed_is_confidence_gated(isolated_home: Path) -> None:
    store = ReadingStore()
    pdf = isolated_home / "gate.pdf"
    pad = "Additional physics problems and reference constants. " * 20
    # 12 pages (> 10-page short-book threshold) so miss stays low-confidence and does not dump full book.
    _make_pdf(
        pdf,
        [
            "Quantum entanglement Bell inequality experiment details and polarizer angles. " + pad,
            "Appendix notation index. " + pad,
        ]
        + [f"Physics section {i}. {pad}" for i in range(3, 13)],
    )
    mat = store.ingest(pdf)
    cap = ReadingCapability()

    inherited_info = {
        "source": "reading_material",
        "material_id": mat.material_id,
        "name": "kb_mat",
    }

    # Strong lexical hit sets high confidence -> skip_kb_seed returns True.
    ctx_hit = _reading_context(
        mat.material_id,
        user_message="Bell inequality polarizer angles",
    )
    ctx_hit.knowledge_bases = ["kb_mat"]
    ctx_hit.metadata["inherited_knowledge_base"] = inherited_info
    await cap.pre_loop(ctx_hit, _StreamSpy())
    assert cap.skip_kb_seed(ctx_hit) is True

    # Miss or low confidence must NOT suppress KB retrieval.
    ctx_miss = _reading_context(
        mat.material_id,
        user_message="Unrelated French cuisine croissant recipe",
    )
    ctx_miss.knowledge_bases = ["kb_mat"]
    ctx_miss.metadata["inherited_knowledge_base"] = inherited_info
    await cap.pre_loop(ctx_miss, _StreamSpy())
    assert cap.skip_kb_seed(ctx_miss) is False
