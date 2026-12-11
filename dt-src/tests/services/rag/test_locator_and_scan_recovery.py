"""Document identity, table links, TOC confidence and per-page scan recovery."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from deeptutor.reading import scanned_page_bridge as bridge
from deeptutor.reading import smart_toc
from deeptutor.reading.extract import Extraction
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.doc_hub.ingest import _cached_extraction_from_dir
from deeptutor.services.parsing import cache
from deeptutor.services.rag import document_tools
from deeptutor.services.rag.document_primitives import RetrievalScope, doc_read


def mount(tmp_path, units):
    pdf = tmp_path / "math" / "raw" / "demo.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF-1.4\n%scan")
    hub = DocumentHub(tmp_path / "hub")
    doc = hub.register(pdf, extraction=Extraction(
        units=units, unit="page", render_mode="pdf", extractor="fixture",
        page_labels=tuple(str(i + 10) for i in range(len(units))),
    ))
    hub.attach(doc, "kb", "math")
    scope = RetrievalScope(frozenset({"math"}), frozenset({doc}))
    return hub, scope, doc


def test_unlocated_markdown_never_claims_a_physical_pdf_page(tmp_path, monkeypatch):
    path = tmp_path / "example.pdf"
    path.write_bytes(b"%PDF-1.4\n%fixture")
    md = "\n".join(f"# Chapter {i}\nParagraph {i}" for i in range(1, 6))
    monkeypatch.setattr(cache, "load_ir", lambda *a, **kw: (md, [], {}))
    ext = _cached_extraction_from_dir(path, path, tmp_path)
    assert ext.locator_kind == "section"
    hub = DocumentHub(tmp_path / "hub")
    doc = hub.register(path, extraction=ext)
    hub.attach(doc, "kb", "math")
    scope = RetrievalScope(frozenset({"math"}), frozenset({doc}))
    row = doc_read(hub, scope, doc, 4)[0]
    assert row["locator_kind"] == "section" and row["locator"] == 4
    assert row["physical_page"] is None and "page_label" not in row
    assert row["evidence_text"]
    limited = RetrievalScope(scope.kb_ids, scope.allowed_doc_ids, page_window=(1, 4))
    assert not doc_read(hub, limited, doc, 4)


def test_table_continuation_preserves_identities_and_page_grant(tmp_path):
    hub, scope, doc = mount(tmp_path, ("Title\n| type | value |", "| A | 7 |\nEnd"))
    rows = doc_read(hub, scope, doc, 1, 2)
    assert [r["physical_page"] for r in rows] == [1, 2]
    assert [r["page_label"] for r in rows] == ["10", "11"]
    assert rows[0]["table_neighbors"] == {"next": 2}
    assert rows[1]["table_neighbors"] == {"previous": 1}
    assert rows[0]["window_sha256"] != rows[1]["window_sha256"]
    limited = RetrievalScope(scope.kb_ids, scope.allowed_doc_ids, page_window=(1, 1))
    only = doc_read(hub, limited, doc, 1, 2)
    assert len(only) == 1 and "table_neighbors" not in only[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("off", [0, 10, None])
async def test_offset_needs_two_body_anchors_and_preserves_real_zero(tmp_path, off):
    entries = [{"title": title, "level": 1, "printed_page": n}
               for title, n in [("Probability", 5), ("Statistics", 9)]]
    units = [""] * 24
    units[2] = "Probability\nStatistics"
    if off is not None:
        units[4 + off], units[8 + off] = "Probability", "Statistics"
    else:
        units[14], units[19] = "Probability", "Statistics"  # disagree
    result = await smart_toc.calibrate_printed_page_offset(
        tmp_path / "book.pdf", entries, SimpleNamespace(units=units), max_toc_page=3,
    )
    assert result == off


@pytest.mark.asyncio
async def test_only_confirmed_toc_page_sets_visual_boundary(tmp_path, monkeypatch):
    pdf = tmp_path / "book.pdf"
    pdf.touch()
    monkeypatch.setattr(smart_toc, "_select_scored_toc_candidates",
                        lambda *a, **kw: [(3, b"x", 15), (17, b"y", 12)])
    monkeypatch.setattr(smart_toc, "_invoke_vlm", AsyncMock(
        return_value='{"entries":[[1,"Probability",1]],"toc_pages":[3,999]}'
    ))
    seen = []

    def probe(_path, _anchor, candidates):
        seen.extend(candidates)
        return 11

    result = await smart_toc.extract_smart_toc(
        pdf, SimpleNamespace(units=[""] * 30), vision_client=object(), offset_probe_fn=probe,
    )
    assert seen[0] == 4 and result.printed_page_offset == 10


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["blank", "undecodable", "temporary_failure"])
async def test_page_failure_is_revision_local_and_does_not_stop_siblings(tmp_path, monkeypatch, reason):
    pdf = tmp_path / "book.pdf"
    pdf.touch()
    state = {}
    probe = AsyncMock(side_effect=[("", reason), ("page two", "local"), ("new text", "local")])
    monkeypatch.setattr(bridge, "_recognize_single_page", probe)

    async def read(pages, rev):
        return await bridge.bridge_scanned_kb_pages(
            pdf, "digest", None, pages, revision=rev, stop_loss_state=state,
        )

    result = await read([1, 2], 1)
    assert result.recovered_pages == {2: "page two"}
    assert result.page_failures == {1: reason} and not result.no_further_page_reads
    assert (await read([1], 1)).page_failures == {1: reason}
    assert (await read([1], 2)).recovered_pages == {1: "new text"}
    assert probe.await_count == 3


@pytest.mark.asyncio
async def test_expired_budget_and_global_stop_preserve_cached_pages(tmp_path, monkeypatch):
    from deeptutor.reading import vision_ocr

    pdf = tmp_path / "book.pdf"
    pdf.touch()
    state = {}
    probe = AsyncMock(return_value=("", "engine_unavailable"))
    monkeypatch.setattr(bridge, "_recognize_single_page", probe)
    result = await bridge.bridge_scanned_kb_pages(pdf, "digest", None, [1], max_total_seconds=0)
    assert result.page_failures == {1: "budget_exhausted"} and not result.no_further_page_reads
    await bridge.bridge_scanned_kb_pages(pdf, "digest", None, [1], stop_loss_state=state)
    monkeypatch.setattr(vision_ocr, "lookup_cached_page_ocr", lambda *a: {"ocr_markdown": "cached"})
    result = await bridge.bridge_scanned_kb_pages(pdf, "digest", tmp_path, [2], stop_loss_state=state)
    assert result.recovered_pages == {2: "cached"} and probe.await_count == 1


@pytest.mark.asyncio
async def test_partial_image_attachment_only_probes_missing_siblings_locally(tmp_path, monkeypatch):
    from deeptutor.tools import builtin

    hub, scope, doc = mount(tmp_path, ("", ""))
    monkeypatch.setattr(document_tools, "registered_scope", lambda *a: (hub, scope, None))
    monkeypatch.setattr(cache, "lookup_best_ready", lambda *a: None)
    monkeypatch.setattr(document_tools, "_write_recovered_pages_to_parse_cache", lambda *a, **kw: None)
    monkeypatch.setattr(builtin, "_kb_read_pages", lambda *a, **kw: (
        {"attached_page_images": [1]}, {"role": "user", "content": []},
    ))
    probe = AsyncMock(return_value=bridge.ScannedBridgeResult(recovered_pages={2: "row 2"}))
    monkeypatch.setattr(bridge, "bridge_scanned_kb_pages", probe)
    response = await document_tools.native_kb_files(
        SimpleNamespace(base_dir=tmp_path, name="math"), "read_pages",
        dict(source_path="demo.pdf", start_page=1, end_page=2, include_page_images=True,
             _vision_supported=True, _turn_tool_state={}),
    )
    assert probe.await_args.args[3] == [2]
    assert probe.await_args.kwargs["allow_vlm"] is False
    assert probe.await_args.kwargs["revision"] == hub.active_revision(doc)
    assert [(p["has_text"], p["has_image"]) for p in response.metadata["page_evidence"]] == [
        (False, True), (True, False),
    ]
