"""Offline regressions for mandatory image evidence and revision-bound reading results."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from deeptutor.capabilities.reading.tools import ReadMaterialTool, SearchMaterialTool
from deeptutor.capabilities.reading.viewport_evidence import viewport_evidence
from deeptutor.reading import ReadingStore, smart_toc
from deeptutor.reading import bilingual_overlay as overlay
from deeptutor.reading import bilingual_translate as bilingual
from deeptutor.reading import scanned_page_bridge as bridge
from deeptutor.reading import vision_ocr as ocr
from deeptutor.reading.extract import Extraction
from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.reading.models import OutlineEntry
from deeptutor.reading.page_snapshots import apply_page_text
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.llm import adaptive_vision, factory, vision_bridge
from deeptutor.services.llm.config import LLMConfig
from deeptutor.services.llm.exceptions import LLMError
from deeptutor.services.llm.multimodal import has_image_payload
from deeptutor.services.llm.provider_core.base import LLMProvider, LLMResponse
from deeptutor.services.ocr import formula_onnx, umi_ocr
from tests._pdf_fixtures import PdfFixture, solid_png

pytestmark = pytest.mark.asyncio
PROSE = "Photosynthesis converts light energy into chemical energy. The relation is $E=mc^2$."
CANDIDATE = "Recovered complete textbook paragraph from a verified page image."


def _book(tmp_path, units=("", "Other page"), *, scans=(1,), garbled=()):
    path = tmp_path / "book.pdf"
    with PdfFixture() as pdf:
        for _ in units:
            pdf.add_page().image((10, 10, 100, 100), stream=solid_png((16, 16), 230))
        pdf.save(path)
    ext = Extraction(
        units=tuple(units),
        unit="page",
        render_mode="pdf",
        extractor="pdfbackend",
        has_raw_view=True,
        scan_empty_pages=scans,
        garbled_text_pages=garbled,
    )
    store = ReadingStore(tmp_path / "reading")
    return store, store.ingest(path, extraction=ext).material_id


def _edit(store, mid, page, text):
    return apply_page_text(
        store,
        mid,
        locator=page,
        text=text,
        repair_id=uuid4().hex,
        expected_revision=store.manifest(mid).revision,
    )


class _RejectImages(LLMProvider):
    def __init__(self):
        super().__init__()
        self.images = []

    def get_default_model(self):
        return "catalog-alias"

    async def chat(self, messages, **kwargs):
        assert "require_image" not in kwargs
        self.images.append(has_image_payload(messages))
        if self.images[-1]:
            return LLMResponse(content="400 bad request: images unsupported", finish_reason="error")
        return LLMResponse(content="Invented page with no image", finish_reason="stop")


@pytest.mark.parametrize("entry", ["complete", "complete_messages"])
async def test_required_catalog_vision_never_retries_without_image(tmp_path, monkeypatch, entry):
    from deeptutor.services.config import model_catalog, runtime_settings
    from deeptutor.services.llm import client, config
    from deeptutor.services.model_selection import llm, runtime

    cfg = LLMConfig(
        model="catalog-alias",
        binding="openai",
        provider_name="openai",
        base_url="https://example.invalid/v1",
        api_key="offline-test",
    )
    option = dict(
        profile_id="p", model_id="m", provider="openai", model=cfg.model, declared_vision=True
    )
    monkeypatch.setattr(runtime_settings, "load_document_parsing_settings", lambda: {})
    monkeypatch.setattr(
        model_catalog, "get_model_catalog_service", lambda: SimpleNamespace(load=dict)
    )
    monkeypatch.setattr(llm, "list_llm_options", lambda _: {"options": [option]})
    monkeypatch.setattr(runtime, "resolve_llm_config_for_selection", lambda _: cfg)
    monkeypatch.setattr(client, "get_llm_client", lambda: None)
    monkeypatch.setattr(config, "get_scoped_llm_config", lambda: None)
    monkeypatch.setattr(factory, "supports_vision", lambda *_: False)
    provider = _RejectImages()
    monkeypatch.setattr(factory, "build_isolated_provider", lambda _: provider)
    dedicated, tag, _ = adaptive_vision.resolve_adaptive_vision_client()
    assert tag == "catalog_vision_fallback" and dedicated.supports_multimodal_images()
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Transcribe"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}},
            ],
        }
    ]
    original = deepcopy(messages)
    kwargs = dict(max_retries=0, allow_image_fallback=True, require_image=False)
    with pytest.raises(LLMError):
        if entry == "complete":
            await dedicated.complete("", history=messages, **kwargs)
        else:
            await dedicated.complete_messages(messages, **kwargs)
    assert messages == original and provider.images == [True]
    with pytest.raises(ValueError, match="requires an image"):
        await dedicated.complete_messages([*messages, {"role": "user", "content": "text only"}])
    assert provider.images == [True]

    store, mid = _book(tmp_path)
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (dedicated, tag))
    result = await ocr.ocr_pdf_page(store, mid, 1, mode="vlm")
    assert result["vision_required"] and not result["applied"]
    assert not (await bridge._try_adaptive_vlm_page(solid_png((16, 16), 220)))[0]
    assert provider.images == [True, True, True]
    assert store.manifest(mid).revision == 1
    assert ocr.lookup_cached_page_ocr(store.root, store.manifest(mid).source_hash, 1) is None
    assert "Invented" in await factory.complete_with_config(
        cfg, prompt="", messages=deepcopy(messages), allow_image_fallback=True, max_retries=0
    )
    assert provider.images[-2:] == [True, False]
    option["is_active_default"] = True
    primary = client.LLMClient(cfg, configure_env=False)
    monkeypatch.setattr(client, "get_llm_client", lambda: primary)
    resolved, tag, _ = adaptive_vision.resolve_adaptive_vision_client()
    assert tag == "primary_llm" and resolved is not primary
    with pytest.raises(LLMError):
        await resolved.complete("Transcribe", image_data="QUJD", max_retries=0)
    assert provider.images[-2:] == [False, True]


@pytest.mark.parametrize("bad", ["", "[image]", "17", "(cid:21)" * 20, "I cannot see the image."])
async def test_unusable_transcription_never_enters_cache(tmp_path, monkeypatch, bad):
    store, mid = _book(tmp_path)
    monkeypatch.setattr(ocr, "render_pdf_page_png", lambda *_a, **_k: b"image")
    res = await ocr.ocr_pdf_page(store, mid, 1, vision_caller=AsyncMock(return_value=(bad, "vlm")))
    assert res["vision_required"] and not res["applied"]
    assert not ocr._cache_for_store(store).get(
        content_id=store.manifest(mid).source_hash,
        page_no=1,
        bbox_key="full",
        page_hash=res["page_hash"],
    )
    assert not store.unit_text(mid, 1).strip()


async def test_on_demand_read_respects_buckets_reviews_and_budget(tmp_path, monkeypatch):
    pages = ("", "17", "[image]", "(cid:32)" * 18, "定义", "", "[图片 7]", "21")
    store, mid = _book(tmp_path, pages, scans=(1, 2, 3, 5, 6, 7, 8), garbled=(4,))
    _edit(store, mid, 6, "17")  # Intentionally reviewed to a bare folio, with an empty view.
    seen = []

    async def recognize(_path, locator, **kwargs):
        seen.append((locator, kwargs.get("allow_vlm", True)))
        if locator == 3:
            return "", "temporary_failure"
        return f"Complete verified passage on scanned page {locator}", "local"

    monkeypatch.setattr(bridge, "_recognize_single_page", recognize)
    read = ReadMaterialTool()
    monkeypatch.setattr(read, "_store", lambda: store)
    res = await read.execute(
        _material_id=mid, _reading_binding={"material_id": mid}, locators="1-8"
    )
    assert seen == [(i, True) for i in (1, 2, 3, 4)]
    assert store.unit_text(mid, 5) == "定义" and store.unit_text(mid, 6) == "17"
    assert "Complete verified passage" in res.content and "[image]" not in res.content
    assert res.metadata["page_failures"] == {
        3: "temporary_failure",
        7: "budget_exhausted",
        8: "budget_exhausted",
    }
    assert "3" in res.content and 3 not in {s["page"] for s in res.sources}
    seen.clear()
    search = SearchMaterialTool()
    monkeypatch.setattr(search, "_store", lambda: store)
    await search.execute(
        _material_id=mid, _reading_binding={"material_id": mid}, query="unmatchedneedle"
    )
    assert len(seen) == 1 and not seen[0][1]


async def test_single_formula_is_never_a_full_page_or_fts_replacement(tmp_path, monkeypatch):
    store, mid = _book(tmp_path, (PROSE,), scans=())
    index = ReadingFtsIndex(db_path=store.root / "reading_fts.sqlite3")
    index.sync_from_reading_store(store)
    assert not index.search_reading_material(store, mid, "Photosynthesis").is_empty
    monkeypatch.setattr(ocr, "render_pdf_page_png", lambda *_a, **_k: b"mixed")
    monkeypatch.setattr(umi_ocr, "probe_umi_ocr", AsyncMock(return_value={"available": False}))
    monkeypatch.setattr(ocr, "_default_vision_call", AsyncMock(return_value=None))
    formula = AsyncMock(
        return_value={"ok": True, "markdown": "$$x^2$$", "engine": "rapid_latex_onnx"}
    )
    monkeypatch.setattr(formula_onnx, "is_local_formula_ocr_available", lambda: True)
    monkeypatch.setattr(formula_onnx, "recognize_formula_png", formula)
    cache = ocr._cache_for_store(store)
    key = dict(
        content_id=store.manifest(mid).source_hash,
        page_no=1,
        page_hash=hashlib.sha256(b"mixed").hexdigest(),
    )
    for cached in (False, True):
        if cached:
            for name in ("formula_onnx:full", "full", "umi_ocr:full"):
                cache.put(
                    **key, bbox_key=name, ocr_markdown="$$x^2$$", model_used="rapid_latex_onnx"
                )
        for mode in ("formula", "auto", "text"):
            result = await ocr.ocr_pdf_page(store, mid, 1, mode=mode)
            assert not result["applied"] and not result["fts_reindexed"]
            if mode == "formula":
                assert result["region_required"]
        batch = await ocr.ocr_pdf_batch(store, mid, [1])
        assert not batch["succeeded"] and not batch["fts_reindexed"]
    cache.put(**key, bbox_key="full", ocr_markdown="$$x^2$$", model_used="legacy")
    legacy = await ocr.ocr_pdf_page(store, mid, 1, mode="vlm")
    assert legacy["cached"] and not legacy["applied"]
    formula.assert_not_awaited()
    crop = await ocr.ocr_pdf_page(store, mid, 1, mode="formula", bbox=(0, 0, 0.5, 0.5))
    assert crop["ok"] and not crop["applied"] and crop["markdown"] == "$$x^2$$"
    formula.assert_awaited_once()
    assert store.unit_text(mid, 1) == PROSE and store.manifest(mid).revision == 1
    assert not index.search_reading_material(store, mid, "Photosynthesis").is_empty


async def test_missing_formula_runtime_remains_explicit(monkeypatch):
    monkeypatch.setattr(formula_onnx, "is_onnxruntime_available", lambda: False)
    result = await formula_onnx.recognize_formula_png(solid_png((64, 64), 230))
    assert not result["ok"] and result["reason"] == "onnxruntime_not_installed"


@pytest.mark.parametrize("kind", ["single", "batch", "bridge", "local"])
@pytest.mark.parametrize("cached", [False, True], ids=["slow-ocr", "slow-cache-hit"])
@pytest.mark.parametrize("change", ["same", "other", "source"])
async def test_ocr_publish_compares_the_original_page(tmp_path, monkeypatch, kind, cached, change):
    store, mid = _book(tmp_path)
    original = store.manifest(mid)
    entered, resume = Event(), Event()
    png = b"fixed-render"
    monkeypatch.setattr(ocr, "render_pdf_page_png", lambda *_a, **_k: png)

    def pause():
        entered.set()
        assert resume.wait(10)
        return CANDIDATE

    async def caller(*_a, **_k):
        assert not cached, "expected a real cache hit"
        return await asyncio.to_thread(pause), "vlm"

    monkeypatch.setattr(bridge, "_recognize_single_page", caller)
    if cached:
        cache = ocr._cache_for_store(store)
        cache.put(
            content_id=mid if kind == "bridge" else original.source_hash,
            page_no=1,
            bbox_key="local_ocr:150:full" if kind == "local" else "full",
            page_hash=original.source_hash if kind == "bridge" else hashlib.sha256(png).hexdigest(),
            ocr_markdown=CANDIDATE,
            model_used="vlm",
        )
        real_get = ocr.VisionOcrCache.get

        def slow_get(self, **kwargs):
            hit = real_get(self, **kwargs)
            assert hit is not None
            pause()
            return hit

        monkeypatch.setattr(ocr.VisionOcrCache, "get", slow_get)

    if kind == "bridge":
        operation = bridge.bridge_scanned_reading_pages(store, mid, [1])
    elif kind == "batch":
        operation = ocr.ocr_pdf_batch(store, mid, [1], vision_caller=caller)
    elif kind == "local":
        operation = ocr.local_ocr_pdf_batch(store, mid, [1], local_ocr_caller=lambda _: pause())
    else:
        operation = ocr.ocr_pdf_page(store, mid, 1, vision_caller=caller, force=not cached)
    task = asyncio.create_task(operation)
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        if change == "source":
            with store._locked(mid):
                changed = replace(original, source_hash="b" * 64)
                atomic_write_json(store._dir(mid) / "manifest.json", changed.to_dict())
            assert store.manifest(mid).source_hash != original.source_hash
        else:
            _edit(store, mid, 1 if change == "same" else 2, "User reviewed body")
    finally:
        resume.set()
    result = await asyncio.wait_for(task, timeout=10)
    if change == "other":
        assert store.manifest(mid).revision == 3
        assert store.unit_text(mid, 1) == CANDIDATE
        assert store.unit_text(mid, 2) == "User reviewed body"
        if kind == "bridge":
            assert result.recovered_pages == {1: CANDIDATE}
        else:
            item = result if kind == "single" else result["pages"][0]
            assert item["applied"] and item["cached"] is cached
        return
    assert store.unit_text(mid, 1) == ("User reviewed body" if change == "same" else "")
    assert store.manifest(mid).revision == (2 if change == "same" else 1)
    if kind == "bridge":
        assert not result.recovered_pages and result.candidates == {1: CANDIDATE}
        assert result.page_failures == {1: "revision_conflict"}
    else:
        item = result if kind == "single" else result["pages"][0]
        assert item["conflict"] and not item["applied"] and item["markdown"] == CANDIDATE
        assert item["cached"] is cached and not result.get("fts_reindexed")
        assert not result.get("succeeded")


@pytest.mark.parametrize("change", ["in-place", "same-text-review"])
async def test_capture_precedes_render_even_if_one_of_revision_or_digest_is_unchanged(
    tmp_path, monkeypatch, change
):
    store, mid = _book(tmp_path)

    def render(*_a, **_k):
        if change == "in-place":
            store._unit_file(store._dir(mid), 1).write_text("Externally changed", encoding="utf-8")
        else:
            _edit(store, mid, 1, "")
        return b"render"

    monkeypatch.setattr(ocr, "render_pdf_page_png", render)
    result = await ocr.ocr_pdf_page(
        store, mid, 1, vision_caller=AsyncMock(return_value=(CANDIDATE, "vlm"))
    )
    assert result["conflict"] and not result["applied"] and result["markdown"] == CANDIDATE
    assert store.unit_text(mid, 1) == ("Externally changed" if change == "in-place" else "")


@pytest.mark.parametrize("offset", [None, 4])
async def test_visual_toc_hints_never_become_physical_evidence(tmp_path, monkeypatch, offset):
    from deeptutor.services.doc_hub import DocumentHub, unified_book
    from deeptutor.services.rag.document_primitives import RetrievalScope, doc_outline

    units = tuple(f"Physical page body {i}" for i in range(1, 33))
    store, mid = _book(tmp_path, units, scans=())
    source = store.raw_path(mid)
    extraction = Extraction(
        units=("",) * 32,
        unit="page",
        extractor="pdfbackend+scan_pending",
        render_mode="pdf",
        scan_empty_pages=tuple(range(1, 33)),
    )
    assert not extraction.outline
    monkeypatch.setattr(
        smart_toc,
        "_select_scored_toc_candidates",
        lambda *_a, **_k: [(2, solid_png((16, 16), 220), 100.0)],
    )
    rows = [
        [1, "Preface", "iv"],
        [1, "Body", 1],
        [2, "§2 Valid", 3],
        [2, "§3 Unknown", "A-4", 1],
        [2, "§4 Outside", 60],
        [1, "Restart", 1],
        [2, "§5 After restart", 2],
    ]
    client = SimpleNamespace(
        complete_messages=AsyncMock(return_value=json.dumps({"entries": rows}))
    )
    result = await smart_toc.extract_smart_toc(
        source,
        extraction,
        vision_client=client,
        offset_probe_fn=lambda *_: None if offset is None else 1 + offset,
    )
    assert result.printed_page_offset == offset
    assert result.entries[0].printed_label == "iv"
    expected = [] if offset is None else [5, 7]
    assert [e.start_page for e in result.entries if e.calibrated] == expected
    for e in result.entries:
        if not e.calibrated:
            assert e.start_page is e.end_page is e.to_outline_entry() is None
            assert e.to_dict()["navigation_only"]
    outline, payloads, hints = unified_book._project_smart_toc(result, 32)
    assert [e.locator for e in outline] == [p.start_page for p in payloads] == expected
    assert {e["printed_label"] for e in hints} >= {"iv", "60", "A-4"}

    hub = DocumentHub(tmp_path / "account")
    doc = hub.register(source, extraction=extraction)
    hub.attach(doc, "kb", "book")
    unified_book._persist_smart_toc_to_hub(
        hub,
        doc,
        payloads,
        outline,
        toc_source=result.toc_source,
        printed_page_offset=offset,
        readiness_state="smart_toc_ready" if expected else "scan_unindexed",
        navigation_hints=hints,
    )
    _, _, _, meta, ir = unified_book._hub_doc_state(hub, doc)
    assert meta["smart_toc_hints"] == hints
    assert [node["start_page"] for node in ir] == expected
    assert [e.locator for e in hub.extraction(doc).outline] == expected
    scope = RetrievalScope(frozenset({"book"}), allowed_doc_ids=None)
    assert [n["start_page"] for n in doc_outline(hub, scope)] == expected
    with hub.connect() as con:
        con.execute(
            "INSERT INTO ir_outline VALUES (?, ?, ?, ?, ?, ?, ?)",
            (doc, hub.active_revision(doc), "legacy", None, 32, 32, "§4 Outside"),
        )
    assert [n["start_page"] for n in doc_outline(hub, scope)] == expected

    # Simulate old cached outlines with a clamped final page and a guessed first page.
    legacy = (
        OutlineEntry(1, "Guessed", printed_page=1),
        *outline,
        OutlineEntry(32, "§4 Outside", level=2, printed_page=60),
    )
    store.update_outline(mid, legacy, toc_source=result.toc_source, printed_page_offset=offset)
    monkeypatch.setattr("deeptutor.reading.ReadingStore", lambda: store)
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.learning_material_allowed", lambda _: True
    )
    assert [entry.locator for entry in store.outline(mid)] == expected
    content, evidence = viewport_evidence(mid, 6, "§4 定义", None)
    assert evidence["locators"] == [6] and "Outside" not in content
    _, evidence = viewport_evidence(mid, 6, "§2 定义", None)
    assert evidence["locators"] == ([6, 7] if expected else [6])


async def test_bilingual_cache_only_is_domain_and_revision_bound(tmp_path, monkeypatch):
    store, mid = _book(tmp_path, (PROSE,), scans=())
    cache = bilingual._BilingualPageCache(db_path=tmp_path / "translations.sqlite3")
    caller = AsyncMock(
        side_effect=[
            json.dumps({"translations": {"0": "整页翻译"}}),
            json.dumps({"translations": {"0": "选区翻译"}}),
        ]
    )
    extract = Mock(return_value=["Full page passage"])
    monkeypatch.setattr(bilingual, "_extract_reading_order_paragraphs", extract)
    translate = bilingual.translate_reading_page_bilingual
    selected = "Full page passage"  # Exactly the page text, different cache domain.
    for selection in ("", selected):
        await translate(store, mid, 1, selection_text=selection, cache=cache, llm_complete=caller)
    assert caller.await_count == 2 and extract.call_count == 1
    prepare = Mock(side_effect=AssertionError("model preparation"))
    inference = AsyncMock(side_effect=AssertionError("inference"))
    monkeypatch.setattr("deeptutor.services.llm.get_llm_config", prepare)
    monkeypatch.setattr("deeptutor.services.llm.complete", inference)
    extract.side_effect = AssertionError("cache-only should not extract PDF paragraphs")
    for changed in (False, True):
        if changed:
            _edit(store, mid, 1, "Updated paragraph for the revised source.")
        for force in (False, True):
            for selection, target, expected in (
                ("", "zh", "整页翻译"),
                (selected, "zh", "选区翻译"),
                ("uncached text", "zh", None),
                ("", "en", None),
                (selected, "en", None),
            ):
                result = await translate(
                    store,
                    mid,
                    1,
                    target_lang=target,
                    selection_text=selection,
                    force=force,
                    cache_only=True,
                    cache=cache,
                    llm_complete=inference if force else None,
                )
                hit = bool(expected) and not changed
                assert result["cached"] is hit and result["cache_miss"] is not hit
                if hit:
                    assert result["pairs"][0]["translation"] == expected
                else:
                    assert result["pairs"] == []
    prepare.assert_not_called()
    inference.assert_not_awaited()
    assert caller.await_count == 2 and extract.call_count == 1


async def test_overlay_cache_only_verifies_current_layout_without_inference(tmp_path, monkeypatch):
    store, mid = _book(tmp_path, (PROSE,), scans=())
    cache = overlay._BilingualOverlayCache(db_path=tmp_path / "overlay.sqlite3")
    block = dict(
        block_id="b",
        block_type="text",
        bbox_norm_01=[0.1, 0.1, 0.8, 0.2],
        protected_zone=False,
        text="A paragraph about light energy.",
    )
    layout = Mock(return_value={"blocks": [block]})
    monkeypatch.setattr(overlay, "extract_mineru_layout_blocks", layout)
    caller = AsyncMock(return_value=json.dumps({"translations": {"0": "光能"}}))
    translate = overlay.translate_page_bilingual_overlay
    initial = await translate(store, mid, 1, cache=cache, llm_complete=caller)
    assert initial["layout_hash"] and not initial["cached"]
    caller.assert_awaited_once()
    prepare = Mock(side_effect=AssertionError("model preparation"))
    monkeypatch.setattr("deeptutor.services.llm.get_llm_config", prepare)
    monkeypatch.setattr("deeptutor.services.llm.complete", caller)
    for state in ("same", "moved", "missing", "unavailable", "revised"):
        layout.side_effect = None
        layout.return_value = {"blocks": [block]}
        if state == "moved":
            layout.return_value = {"blocks": [{**block, "bbox_norm_01": [0.2, 0.4, 0.7, 0.6]}]}
        elif state == "missing":
            layout.return_value = {"blocks": [], "scan_only": True}
        elif state == "unavailable":
            layout.side_effect = OSError("layout unreadable")
        elif state == "revised":
            _edit(store, mid, 1, "A new page in the same PDF layout.")
        for force in (False, True):
            result = await translate(
                store,
                mid,
                1,
                cache=cache,
                cache_only=True,
                force=force,
                llm_complete=caller if force else None,
            )
            hit = state == "same"
            assert result["cached"] is hit and result["cache_miss"] is not hit
            assert result["blocks"] == (initial["blocks"] if hit else [])
    prepare.assert_not_called()
    caller.assert_awaited_once()


async def test_later_batch_cannot_overwrite_an_already_reviewed_page(tmp_path, monkeypatch):
    store, mid = _book(tmp_path)
    _edit(store, mid, 1, "Corrected by the reader")
    monkeypatch.setattr(ocr, "render_pdf_page_png", lambda *_a, **_k: b"page")
    result = await ocr.ocr_pdf_batch(
        store, mid, [1], vision_caller=AsyncMock(return_value=(CANDIDATE, "vlm"))
    )
    assert result["succeeded"] == 0
    assert result["pages"][0]["reason"] == "page_already_revised"
    assert result["pages"][0]["markdown"] == CANDIDATE
    assert store.unit_text(mid, 1) == "Corrected by the reader"


async def test_cached_ingest_supplements_folios_without_replacing_short_native_text(tmp_path, monkeypatch):
    from deeptutor.reading import cached_ocr
    from deeptutor.reading.extract import extract_material

    path = tmp_path / "book.pdf"
    with PdfFixture() as pdf:
        for text in ("17", "[image]", "(cid:32)" * 8, "Valid title"):
            pdf.add_page().text((50, 50), text)
        pdf.save(path)
    cached = SimpleNamespace(pages=(CANDIDATE, "I cannot see the image", CANDIDATE, "Wrong"), outline=())
    monkeypatch.setattr(cached_ocr, "cached_pdf_pages", lambda *_a, **_kw: cached)
    ext = extract_material(path)
    assert ext.units[0] == ext.units[2] == CANDIDATE
    assert ext.units[1].strip() == "[image]" and ext.units[3].strip() == "Valid title"
    assert 2 in ext.scan_empty_pages + ext.garbled_text_pages
