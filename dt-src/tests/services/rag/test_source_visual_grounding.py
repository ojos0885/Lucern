from __future__ import annotations

import asyncio
import errno
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw
from pypdf import PdfWriter
import pytest

from deeptutor.services.parsing.types import ParsedDocument
from deeptutor.services.rag.source_visuals import page_image, retrieve_visual, source_state
from deeptutor.services.rag.visual_assets import VisualAssetStore, collect_visual_assets
from deeptutor.services.rag.visual_coverage import coverage_overview, record_coverage
from tests._pdf_fixtures import PdfFixture, read_pdf


@pytest.fixture
def isolated_runtime_config(tmp_path, monkeypatch):
    from deeptutor.services import config
    from deeptutor.services.config import loader
    from deeptutor.services.path_service import PathService

    runtime_home = tmp_path / "home"
    settings = runtime_home / "data" / "user" / "settings"
    settings.mkdir(parents=True)
    (settings / "main.yaml").write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("DEEPTUTOR_HOME", str(runtime_home))
    monkeypatch.setattr(config, "PROJECT_ROOT", runtime_home)
    monkeypatch.setattr(loader, "PROJECT_ROOT", runtime_home)
    PathService.reset_instance()
    yield
    PathService.reset_instance()


@pytest.fixture
def textbook(tmp_path):
    kb = tmp_path / "kb"
    raw = kb / "raw"
    raw.mkdir(parents=True)
    source = raw / "textbook.pdf"
    pdf = PdfFixture()
    images = tmp_path / "parse" / "images"
    images.mkdir(parents=True)
    blocks = []
    for i in range(100):
        path = images / f"figure-{i:03d}.png"
        picture = Image.new("RGB", (512, 320), "white")
        draw = ImageDraw.Draw(picture)
        for n in range(20):
            draw.text(
                (20 + (n % 4) * 120, 20 + (n // 4) * 55), f"{i}:{n} / 12 mm", fill=(i, 30, 70)
            )
        picture.save(path)
        page = pdf.add_page()
        page.text((50, 50), f"Figure 1.{i}: Distinct explanation for source {i}")
        page.image((50, 80, 562, 400), filename=str(path))
        blocks.append(
            {
                "type": "image",
                "img_path": str(path),
                "page_idx": i,
                "image_caption": [f"Figure 1.{i}"],
                "section": f"Chapter {i // 25}",
                "text": f"Distinct explanation for source {i}",
                "group_id": f"panel-{i}",
            }
        )
    page = pdf.add_page()
    page.text((50, 50), "Figure 2.5: vector relationship A -> B, distance 12 mm")
    page.draw_line((60, 90), (240, 90))
    page.text((60, 80), "A")
    page.text((240, 80), "B")
    page = pdf.add_page()
    page.text((50, 50), "Table 3.2: measured values")
    page.text((50, 80), "Header: mass (kg) | speed (m/s)")
    page.text((50, 100), "Row A: 2 | 12; note: measured at 20 C")
    table = images / "table.png"
    Image.new("RGB", (14, 11), (80, 120, 60)).save(table)
    page.image((50, 120, 64, 131), filename=str(table))
    blocks.append(
        {
            "type": "table",
            "img_path": str(table),
            "page_idx": 101,
            "table_caption": ["Table 3.2"],
            "table_body": "<table><tr><th>mass (kg)</th><th>speed (m/s)</th></tr><tr><td>2</td><td>12</td></tr></table>",
            "table_footnote": ["Measured at 20 C"],
        }
    )
    page = pdf.add_page()
    page.text((50, 50), "Figure 4.1: (a) first panel; (b) second panel")
    page.draw_rect((50, 80, 200, 200))
    page.draw_circle((300, 140), 60)
    pdf.save(source)
    pdf.close()
    parsed = ParsedDocument(
        markdown="Textbook",
        blocks=blocks,
        asset_dir=images,
        parser_signature="synthetic-v1",
        engine="synthetic",
    )
    candidates = collect_visual_assets(parsed, source, kb)
    VisualAssetStore(kb).publish(candidates)
    record_coverage(parsed, source, kb, candidates)
    return kb, source, parsed, candidates


def test_complete_retention_exact_early_middle_late_and_cross_language(textbook):
    kb, source, parsed, candidates = textbook
    assert len(candidates) == 101
    for number in (0, 50, 99):
        evidence = retrieve_visual(kb, "kb", source_path=source.name, query=f"请解释图1.{number}")
        assert not evidence.error
        record, pixels = evidence.images[0]
        assert record["asset_id"] == candidates[number].record["asset_id"]
        assert pixels == candidates[number].path.read_bytes()
        assert record["group_id"] == f"panel-{number}"
        assert f"source {number}" in evidence.content
        assert "source_document_id" in evidence.sources[0]
        assert "/files/textbook.pdf" in evidence.sources[0]["url"]
        assert evidence.sources[0]["url"].endswith(f"#page={number + 1}")
    overview = coverage_overview(kb, source_path=source.name, offset=100, limit=20)
    assert overview["total_assets"] == 101
    assert len(overview["assets"]) == 1
    assert overview["documents"][0]["retained_count"] == 101
    assert not overview["documents"][0]["whole_document_verified"]


def test_table_headers_units_notes_and_reference_type_are_preserved(textbook):
    kb, source, _, _ = textbook
    evidence = retrieve_visual(kb, "kb", source_path=source.name, figure="表3.2")
    assert not evidence.error
    assert "<th>mass (kg)</th>" in evidence.content
    assert "<td>12</td>" in evidence.content
    assert "Measured at 20 C" in evidence.content
    assert evidence.images[0][0]["page_number"] == 102
    wrong_kind = retrieve_visual(kb, "kb", source_path=source.name, figure="Figure 3.2")
    assert wrong_kind.error == "not_found"
    assert not wrong_kind.images


def test_multi_panel_group_inspects_the_complete_original_page(textbook):
    kb, source, parsed, _ = textbook
    blocks = []
    for n in (0, 1):
        blocks.append(
            {
                "type": "image",
                "img_path": str(parsed.asset_dir / f"figure-{n:03d}.png"),
                "page_idx": 102,
                "image_caption": [f"Figure 4.1 ({chr(97 + n)})"],
                "group_id": "combined-4.1",
            }
        )
    panels = ParsedDocument(
        markdown="",
        blocks=blocks,
        asset_dir=parsed.asset_dir,
        parser_signature="panels",
        engine="synthetic",
    )
    VisualAssetStore(kb).publish(collect_visual_assets(panels, source, kb))
    evidence = retrieve_visual(kb, "kb", source_path=source.name, figure="图4.1")
    assert not evidence.error
    assert evidence.sources[0]["page"] == 103
    assert "first panel" in evidence.content and "second panel" in evidence.content
    assert evidence.images[0][0]["kind"] == "source_page"


def test_vector_and_sparse_caption_resolve_original_page_without_cloud(textbook):
    kb, source, _, _ = textbook
    evidence = retrieve_visual(kb, "kb", source_path=source.name, figure="图2.5")
    assert not evidence.error
    assert evidence.images[0][0]["kind"] == "source_page"
    assert evidence.sources[0]["page"] == 101
    assert "distance 12 mm" in evidence.content
    assert evidence.model_message()["content"][1]["type"] == "image_url"
    crop = retrieve_visual(kb, "kb", source_path=source.name, page=101, region=[0, 0, 0.6, 0.3])
    assert not crop.error
    assert crop.images[0][0]["render_scale"] == 4
    assert "A -> B" in crop.content
    assert "region=" in crop.sources[0]["visual_asset_url"]
    assert crop.images[0][1] != evidence.images[0][1]


def test_same_label_in_two_sources_never_silently_substitutes(textbook):
    kb, source, parsed, candidates = textbook
    other = source.with_name("other.pdf")
    other.write_bytes(source.read_bytes())
    second = collect_visual_assets(parsed, other, kb)
    VisualAssetStore(kb).publish(second)
    ambiguous = retrieve_visual(kb, "kb", query="Explain Figure 1.99")
    assert ambiguous.error == "ambiguous_reference"
    assert not ambiguous.images
    assert "other.pdf" in ambiguous.content and "textbook.pdf" in ambiguous.content
    selected = retrieve_visual(kb, "kb", asset_id=candidates[99].record["asset_id"])
    assert not selected.error
    assert selected.images[0][0]["source_path"] == source.name


def test_explicit_page_hash_and_region_are_not_silently_ignored(textbook):
    kb, source, _, candidates = textbook
    wrong_page = retrieve_visual(kb, "kb", source_path=source.name, figure="Figure 1.99", page=1)
    assert wrong_page.error == "not_found"
    wrong_hash = retrieve_visual(
        kb, "kb", asset_id=candidates[99].record["asset_id"], source_hash="other-source"
    )
    assert wrong_hash.error == "source_identity_mismatch"
    region = retrieve_visual(
        kb, "kb", asset_id=candidates[99].record["asset_id"], region=[0, 0, 0.6, 0.3]
    )
    assert not region.error
    assert region.images[0][0]["kind"] == "source_page"
    assert region.images[0][0]["page_number"] == 100


def test_followup_restart_reindex_and_changed_or_missing_source_identity(textbook):
    kb, source, parsed, candidates = textbook
    old = candidates[99].record["asset_id"]
    newer = ParsedDocument(
        markdown=parsed.markdown,
        blocks=parsed.blocks,
        asset_dir=parsed.asset_dir,
        parser_signature="synthetic-v2",
        engine="synthetic",
    )
    VisualAssetStore(kb).publish(collect_visual_assets(newer, source, kb))
    evidence = retrieve_visual(kb, "kb", asset_id=old)
    assert evidence.images[0][0]["asset_id"] == old
    before = source.read_bytes()
    source.write_bytes(before + b"changed")
    assert source_state(kb, candidates[99].record) == "changed"
    failed = retrieve_visual(kb, "kb", asset_id=old)
    assert failed.error == "source_changed" and not failed.images
    with pytest.raises(ValueError, match="changed"):
        page_image(kb, source.name, 1, expected_hash=candidates[0].record["source_document_id"])
    source.unlink()
    assert retrieve_visual(kb, "kb", asset_id=old).error == "source_missing"


def test_coverage_exclusions_unverified_zero_images_and_pure_read(textbook):
    kb, source, parsed, candidates = textbook
    (parsed.asset_dir / "oversize.png").write_bytes(b"x" * (5 * 1024 * 1024 + 1))
    (parsed.asset_dir / "broken.png").write_bytes(b"not pixels")
    record_coverage(parsed, source, kb, candidates)
    report = coverage_overview(kb, source_path=source.name)["documents"][0]
    assert {issue["reason"] for issue in report["issues"]} >= {
        "exceeds_5_mib",
        "unsupported_or_invalid_pixels",
        "table_structure_requires_source_verification",
    }
    report_files = {p: p.read_bytes() for p in (kb / "visual_assets").rglob("*") if p.is_file()}
    coverage_overview(kb, source_path=source.name)
    assert all(p.read_bytes() == data for p, data in report_files.items())
    blank = ParsedDocument(markdown="plain text", engine="text_only")
    record_coverage(blank, source, kb, [])
    report = coverage_overview(kb, source_path=source.name)["documents"][0]
    assert report["validated_count"] == 0
    assert not report["whole_document_verified"]
    assert report["page_fallback"]


@pytest.mark.parametrize("region", [[0, 0, 2, 1], [1, 0, 0, 1], [0, 0, float("nan"), 1], [0, 1]])
def test_invalid_regions_are_visible_failures(textbook, region):
    kb, source, _, _ = textbook
    evidence = retrieve_visual(kb, "kb", source_path=source.name, page=1, region=region)
    assert evidence.error == "page_unavailable" and not evidence.images


def test_source_access_is_bounded_to_managed_kb(textbook, tmp_path):
    kb, source, _, _ = textbook
    outside = tmp_path / "private.pdf"
    outside.write_bytes(source.read_bytes())
    for path in ("../private.pdf", str(outside)):
        with pytest.raises(ValueError):
            page_image(kb, path, 1)


def test_source_symlink_cannot_escape_managed_kb(textbook, tmp_path):
    kb, source, _, _ = textbook
    external = tmp_path / "external"
    external.mkdir()
    outside = external / "private.pdf"
    outside.write_bytes(source.read_bytes())
    relative = "link.pdf"
    try:
        (source.parent / relative).symlink_to(outside)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            # Directory junctions exercise the same resolved-path guard on standard Windows accounts.
            import _winapi

            _winapi.CreateJunction(str(external), str(source.parent / "linked"))
            relative = "linked/private.pdf"
        elif exc.errno in {errno.EPERM, errno.ENOSYS, errno.ENOTSUP}:
            pytest.skip(f"symlink creation is unavailable: {exc}")
        else:
            raise
    with pytest.raises(ValueError):
        page_image(kb, relative, 1)


def test_real_rag_tool_exact_grounding_pixels_and_text_only_fallback(textbook, monkeypatch):
    from deeptutor.tools.builtin import RAGTool

    kb, source, _, candidates = textbook
    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda _: SimpleNamespace(base_dir=kb.parent, name=kb.name),
    )
    result = asyncio.run(
        RAGTool().execute(
            kb_name=kb.name, query="解释图1.99", source_path=source.name, _vision_supported=True
        )
    )
    assert result.success and result.model_message
    assert result.sources[0]["visual_asset_id"] == candidates[99].record["asset_id"]
    assert "data:image/png;base64," in result.model_message["content"][1]["image_url"]["url"]
    assert "base64" not in json.dumps(result.metadata)
    text_only = asyncio.run(
        RAGTool().execute(kb_name=kb.name, query="Explain Figure 1.99", source_path=source.name)
    )
    assert text_only.success and text_only.model_message is None
    assert "cannot inspect pixels" in text_only.content
    monkeypatch.setattr("deeptutor.multi_user.knowledge_access.resolve_for_rag", lambda _: None)
    denied = asyncio.run(RAGTool().execute(kb_name=kb.name, query="Explain Figure 1.99"))
    assert not denied.success and not denied.sources


def test_coverage_and_page_http_routes_retain_source_guard_and_hash(
    textbook, monkeypatch, isolated_runtime_config
):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    from deeptutor.api.routers import knowledge

    kb, source, _, candidates = textbook
    monkeypatch.setattr(knowledge, "_resolve_kb_raw_dir", lambda _: source.parent)
    app = FastAPI()
    app.include_router(knowledge.router, prefix="/api")
    client = TestClient(app)
    overview = client.get(
        "/api/knowledge-bases/kb/visual-coverage", params={"source_path": source.name}
    )
    assert overview.status_code == 200
    assert overview.json()["total_assets"] == 101
    page = client.get(
        "/api/knowledge-bases/kb/source-page",
        params={
            "source_path": source.name,
            "page": 101,
            "source_hash": candidates[0].record["source_document_id"],
        },
    )
    assert page.status_code == 200
    assert page.headers["content-type"] == "image/png"
    assert page.headers["x-source-document-id"] == candidates[0].record["source_document_id"]
    invalid = client.get(
        "/api/knowledge-bases/kb/source-page", params={"source_path": "../secret.pdf", "page": 1}
    )
    assert invalid.status_code == 422

    def deny(_):
        raise HTTPException(status_code=403, detail="Access denied")

    monkeypatch.setattr(knowledge, "_resolve_kb_raw_dir", deny)
    assert client.get("/api/knowledge-bases/kb/visual-coverage").status_code == 403
    assert (
        client.get(
            "/api/knowledge-bases/kb/source-page", params={"source_path": source.name, "page": 1}
        ).status_code
        == 403
    )


def test_coverage_report_is_read_as_utf8_regardless_of_locale(tmp_path, monkeypatch):
    from hashlib import sha256

    from deeptutor.services.rag.visual_assets import _sha256_file

    real = Path.read_text

    def read_text(self, encoding=None, errors=None, *args, **kwargs):
        return real(self, encoding=encoding or "cp1252", errors=errors, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    kb = tmp_path / "kb"
    raw = kb / "raw"
    raw.mkdir(parents=True)
    source = raw / "\u00c1LGEBRA \u6570\u5b66.pdf"
    source.write_bytes(b"%PDF-1.4")
    report = {
        "source_path": source.name,
        "source_document_id": _sha256_file(source),
        "validated_count": 3,
        "issues": [],
        "whole_document_verified": True,
        "page_fallback": True,
    }
    report_file = (
        kb / "visual_assets" / "coverage" / (sha256(source.name.encode()).hexdigest() + ".json")
    )
    report_file.parent.mkdir(parents=True)
    report_file.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")

    documents = coverage_overview(kb, source_path=source.name)["documents"]
    assert documents[0]["whole_document_verified"] is True


def _table_illustration(tmp_path, *, scanned=False, table_cells=True):
    """The indexed curve shares a table caption but omits the table's cells."""
    kb = tmp_path / "table-kb"
    raw = kb / "raw"
    raw.mkdir(parents=True)
    source = raw / "tables.pdf"
    assets = tmp_path / "table-assets"
    assets.mkdir()
    curve = assets / "curve.png"
    picture = Image.new("RGB", (240, 100), "white")
    draw = ImageDraw.Draw(picture)
    draw.line([(10, 85), (55, 20), (100, 50), (180, 85)], fill="black", width=3)
    draw.polygon([(100, 50), (180, 85), (100, 85)], fill="gray")
    picture.save(curve)
    with PdfFixture() as pdf:
        page = pdf.add_page(width=400, height=500)
        if scanned:
            sheet = Image.new("RGB", (800, 1000), "white")
            paint = ImageDraw.Draw(sheet)
            paint.text((40, 40), "Table 5: upper-tail values", fill="black")
            sheet.paste(picture, (300, 80))
            paint.rectangle((40, 300, 700, 460), outline="black", width=3)
            paint.line((350, 300, 350, 460), fill="black", width=3)
            paint.text((60, 320), "n | alpha=0.05", fill="black")
            paint.text((60, 400), "5 | 11.070", fill="black")
            scan = assets / "page-scan.png"
            sheet.save(scan)
            page.image(page.rect, filename=str(scan))
        else:
            page.text((30, 35), "Table 5: upper-tail values")
            page.image((120, 60, 360, 160), filename=str(curve))
            if table_cells:
                page.draw_rect((30, 200, 350, 300))
                page.draw_line((180, 200), (180, 300))
                page.text((40, 220), "n | alpha=0.05")
                page.text((40, 260), "5 | 11.070")
        page = pdf.add_page(width=400, height=500)
        page.text((30, 35), "Table 5 continued: n=6 | 12.592")
        pdf.save(source)
    parsed = ParsedDocument(
        markdown="",
        blocks=[{
            "type": "image", "img_path": str(curve), "page_idx": 0,
            "image_caption": ["Table 5"], "bbox": [300, 120, 900, 320],
        }],
        asset_dir=assets, parser_signature="table-illustration-v1", engine="synthetic",
    )
    candidates = collect_visual_assets(parsed, source, kb)
    store = VisualAssetStore(kb)
    store.publish(candidates)
    record = next(r for r in store.records().values() if r["caption"] == "Table 5")
    return SimpleNamespace(kb=kb, source=source, parsed=parsed, record=record, store=store)


@pytest.fixture
def table_illustration(tmp_path):
    return _table_illustration(tmp_path)


def _edit_table_record(case, **changes):
    manifest = json.loads(case.store.manifest_path.read_text(encoding="utf-8"))
    manifest["assets"][case.record["asset_id"]].update(changes)
    case.store.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize("scanned", [False, True])
def test_table_reference_to_illustration_returns_original_page(tmp_path, scanned):
    case = _table_illustration(tmp_path, scanned=scanned)
    expected, page_pixels = page_image(
        case.kb, case.source.name, 1, expected_hash=case.record["source_document_id"]
    )
    evidence = retrieve_visual(case.kb, "kb", query="核对附表5中的数值")
    assert not evidence.error
    assert len(evidence.images) == 1
    record, pixels = evidence.images[0]
    assert record == expected and pixels == page_pixels
    assert pixels != case.store.read(case.record["asset_id"])[1]
    assert record["kind"] == "source_page" and record["source_locator"] == "page:1"
    source = evidence.sources[0]
    assert source["source_document_id"] == case.record["source_document_id"]
    assert source["physical_page"] == 1 and source["page_index"] == 0
    assert source["visual_asset_id"] is None and source["bbox"] is None
    assert "source-page?" in source["visual_asset_url"]
    assert "region=" not in source["visual_asset_url"]
    assert "continuation" in evidence.content and "continuation" in evidence.private_content
    if scanned:
        assert record["text"] == record["page_context"] == ""


@pytest.mark.parametrize("table_cells", [False, True])
def test_table_fallback_does_not_trust_caption_or_incomplete_ocr(tmp_path, table_cells):
    case = _table_illustration(tmp_path, table_cells=table_cells)
    _edit_table_record(
        case, table_html="<table><tr><td>WRONG_ROW_99",
        context="WRONG_ROW_99 copied from a different page",
    )
    evidence = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert not evidence.error
    assert evidence.images == [page_image(case.kb, case.source.name, 1)]
    assert "WRONG_ROW_99" not in evidence.content + evidence.private_content
    assert ("11.070" in evidence.content) is table_cells
    assert "12.592" not in evidence.content  # No automatic continuation-page content.
    assert "does not establish complete table coverage" in evidence.content


@pytest.mark.parametrize("table_html", ["", "<table><tr><td>5</td><td>11.070</td></tr></table>"])
def test_real_table_crop_stays_exact_even_without_ocr(table_illustration, table_html):
    case = table_illustration
    _edit_table_record(case, kind="table", table_html=table_html)
    evidence = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert not evidence.error
    assert evidence.images[0] == case.store.read(case.record["asset_id"])
    assert evidence.sources[0]["visual_asset_id"] == case.record["asset_id"]
    assert "continuation" not in evidence.content


@pytest.mark.parametrize("selector", ["asset", "region", "figure"])
def test_table_caption_does_not_replace_explicit_image_selection(table_illustration, selector):
    case = table_illustration
    extra = {}
    if selector == "asset":
        extra["asset_id"] = case.record["asset_id"]
        extra["figure"] = "Table 5"
    elif selector == "region":
        extra["region"] = [0.25, 0, 1, 0.4]
    else:
        _edit_table_record(case, caption="Table 5; Figure 5")
        extra["figure"] = "Figure 5"
    evidence = retrieve_visual(case.kb, "kb", query="Inspect Table 5", **extra)
    assert not evidence.error
    if selector == "region":
        expected = page_image(case.kb, case.source.name, 1, region=extra["region"])
        assert evidence.images == [expected]
        assert evidence.sources[0]["bbox"] == [250, 0, 1000, 400]
    else:
        assert evidence.images == [case.store.read(case.record["asset_id"])]
    assert "continuation" not in evidence.content


def test_table_label_ambiguity_and_explicit_book_identity(table_illustration):
    case = table_illustration
    other = case.source.with_name("other.pdf")
    other.write_bytes(case.source.read_bytes())  # Even the same hash is not a path selector.
    case.store.publish(collect_visual_assets(case.parsed, other, case.kb))
    ambiguous = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert ambiguous.error == "ambiguous_reference" and not ambiguous.images
    selected = retrieve_visual(case.kb, "kb", figure="Table 5", source_path=case.source.name)
    assert not selected.error
    assert selected.images[0][0]["kind"] == "source_page"
    assert selected.sources[0]["file_name"] == case.source.name


def test_table_reindex_duplicates_keep_existing_asset_path(table_illustration):
    case = table_illustration
    newer = ParsedDocument(
        markdown="", blocks=case.parsed.blocks, asset_dir=case.parsed.asset_dir,
        parser_signature="table-illustration-v2", engine="synthetic",
    )
    case.store.publish(collect_visual_assets(newer, case.source, case.kb))
    assert len(case.store.records()) == 2
    evidence = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert not evidence.error and evidence.images[0][0]["kind"] == "image"
    assert evidence.sources[0]["visual_asset_id"] in case.store.records()


def test_cross_page_table_keeps_ambiguity_and_allows_explicit_continuation(table_illustration):
    case = table_illustration
    curve = Path(case.parsed.blocks[0]["img_path"])
    continuation = curve.with_name("continued.png")
    continuation.write_bytes(curve.read_bytes())
    blocks = [*case.parsed.blocks, {
        "type": "image", "img_path": str(continuation), "page_idx": 1,
        "image_caption": ["Table 5"],
    }]
    parsed = ParsedDocument(
        markdown="", blocks=blocks, asset_dir=case.parsed.asset_dir,
        parser_signature=case.parsed.parser_signature, engine="synthetic",
    )
    case.store.publish(collect_visual_assets(parsed, case.source, case.kb))
    ambiguous = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert ambiguous.error == "ambiguous_reference" and not ambiguous.images
    first = retrieve_visual(case.kb, "kb", figure="Table 5", page=1)
    second = retrieve_visual(case.kb, "kb", source_path=case.source.name, page=2)
    assert first.sources[0]["physical_page"] == 1
    assert second.sources[0]["physical_page"] == 2
    assert first.images[0][1] != second.images[0][1]
    assert "continuation" in first.content and "12.592" in second.content


@pytest.mark.parametrize("changes", [
    {"managed_source": False}, {"page_index": None}, {"page_number": None},
    {"page_index": True}, {"page_number": True}, {"page_index": "0"},
    {"page_number": "1"}, {"page_index": -1, "page_number": 0},
    {"page_index": 1, "page_number": 1},
])
def test_table_page_requires_verified_integer_provenance(table_illustration, changes):
    case = table_illustration
    _edit_table_record(case, **changes)
    evidence = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert evidence.error == "table_page_unavailable"
    assert not evidence.images and not evidence.sources


@pytest.mark.parametrize("failure", ["caller_hash", "invalid_hash", "changed", "missing", "absolute", "traversal", "symlink", "pixels"])
def test_table_fallback_preserves_source_and_pixel_failures(table_illustration, monkeypatch, failure):
    case = table_illustration
    extra = {}
    expected = "source_changed"
    if failure == "caller_hash":
        extra["source_hash"] = "0" * 64
        expected = "source_identity_mismatch"
    elif failure == "invalid_hash":
        _edit_table_record(case, source_document_id="not-a-digest")
    elif failure == "changed":
        case.source.write_bytes(case.source.read_bytes() + b"changed")
    elif failure == "missing":
        case.source.unlink()
        expected = "source_missing"
    elif failure in {"absolute", "traversal"}:
        _edit_table_record(case, source_path=str(case.source) if failure == "absolute" else "../tables.pdf")
        expected = "source_missing"
    elif failure == "symlink":
        # The real symlink test may require Windows privileges. This exercises
        # the same guard through a table request without elevating permissions.
        original = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda path: path == case.source or original(path))
        expected = "source_missing"
    else:
        case.store._path(case.record["asset_id"], case.record["mime_type"]).write_bytes(b"invalid image")
        expected = "pixels_unavailable"
    evidence = retrieve_visual(case.kb, "kb", figure="Table 5", **extra)
    assert evidence.error == expected and not evidence.images and not evidence.sources


def test_table_fallback_rejects_source_snapshot_change(table_illustration, monkeypatch):
    case = table_illustration
    original = VisualAssetStore.read

    def changed(store, asset):
        record, pixels = original(store, asset)
        return {**record, "page_index": 1, "page_number": 2}, pixels

    monkeypatch.setattr(VisualAssetStore, "read", changed)
    evidence = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert evidence.error == "source_changed" and not evidence.images


def test_table_fallback_detects_source_changed_during_page_render(table_illustration, monkeypatch):
    from deeptutor.services.rag import source_visuals

    case = table_illustration
    original = source_visuals._sha256_file
    checks = []

    def changing(path):
        checks.append(path)
        return original(path) if len(checks) < 3 else "f" * 64

    monkeypatch.setattr(source_visuals, "_sha256_file", changing)
    evidence = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert len(checks) == 3  # Current asset, before rendering, after rendering.
    assert evidence.error == "page_unavailable" and "changed" in evidence.content
    assert not evidence.images


@pytest.mark.parametrize("failure", ["out_of_bounds", "non_pdf", "damaged", "encrypted", "byte_budget", "file_budget"])
def test_table_page_render_failures_are_visible(table_illustration, monkeypatch, failure):
    from deeptutor.services.rag import source_visuals

    case = table_illustration
    expected = "page_unavailable"
    if failure == "out_of_bounds":
        _edit_table_record(case, page_index=98, page_number=99)
    elif failure == "byte_budget":
        monkeypatch.setattr(source_visuals, "MAX_IMAGE_BYTES", 1)
    elif failure == "file_budget":
        # Exercise the size gate without allocating a half-gigabyte test PDF.
        oversized = SimpleNamespace(
            suffix=".pdf", open=case.source.open,
            stat=lambda: SimpleNamespace(st_size=513 * 1024 * 1024),
        )
        monkeypatch.setattr(source_visuals, "source_file", lambda *args: oversized)
    else:
        target = case.source.with_name("replacement.txt" if failure == "non_pdf" else "replacement.pdf")
        if failure == "non_pdf":
            target.write_bytes(case.source.read_bytes())
            expected = "table_page_unavailable"
        elif failure == "damaged":
            target.write_bytes(b"%PDF-1.4 damaged")
        else:
            writer = PdfWriter(clone_from=read_pdf(case.source))
            writer.encrypt("test-reader", "test-owner", algorithm="AES-256")
            writer.write(target)
        _edit_table_record(case, source_path=target.name, source_document_id=sha256(target.read_bytes()).hexdigest())
    evidence = retrieve_visual(case.kb, "kb", figure="Table 5")
    assert evidence.error == expected and not evidence.images and not evidence.sources


@pytest.mark.parametrize("query,extra,error", [
    ("Compare Table 5 and Table 6", {}, "multiple_references"),
    ("Inspect Table 5", {"figure": "Table 5", "page": 99}, "not_found"),
])
def test_table_fallback_never_guesses_reference_or_page(table_illustration, query, extra, error):
    case = table_illustration
    evidence = retrieve_visual(case.kb, "kb", source_path=case.source.name, query=query, **extra)
    assert evidence.error == error and not evidence.images


def _local_table_rag(case, monkeypatch):
    from deeptutor.tools.builtin import RAGTool

    def forbidden_semantic(**kwargs):
        pytest.fail("Exact table fallback must not use semantic retrieval or models")

    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda _: SimpleNamespace(base_dir=case.kb.parent, name=case.kb.name),
    )
    monkeypatch.setattr("deeptutor.tools.rag_tool.rag_search", forbidden_semantic)
    return RAGTool()


@pytest.mark.parametrize("allowed", [True, False])
def test_table_rag_keeps_turn_page_window_before_model_result(table_illustration, monkeypatch, allowed):
    from deeptutor.services.rag import source_visuals

    case = table_illustration
    tool = _local_table_rag(case, monkeypatch)
    rendered = []
    original = source_visuals.page_image

    def render(kb, source, page, **kwargs):
        rendered.append(page)
        return original(kb, source, page, **kwargs)

    monkeypatch.setattr(source_visuals, "page_image", render)
    result = asyncio.run(tool.execute(
        kb_name=case.kb.name, query="Inspect Table 5", scope="book",
        _turn_scope_kind="section", _turn_page_window=(1, 1) if allowed else (2, 2),
        _vision_supported=True,
    ))
    assert rendered == [1]  # Existing scope check is after local rendering.
    if allowed:
        assert result.success and result.sources[0]["physical_page"] == 1
        assert result.model_message["content"][1]["type"] == "image_url"
        assert result.sources[0]["source_locator"] == "page:1"
    else:
        assert result.metadata["evidence_status"] == "no_match"
        assert result.metadata["scope"] == {"page_from": 2, "page_to": 2}
        assert not result.sources and result.model_message is None
        assert "11.070" not in result.content and "Source:" not in result.content
    assert "base64" not in json.dumps(result.metadata)


def test_scanned_table_rag_does_not_claim_text_only_pixel_access(tmp_path, monkeypatch):
    case = _table_illustration(tmp_path, scanned=True)
    tool = _local_table_rag(case, monkeypatch)
    result = asyncio.run(tool.execute(kb_name=case.kb.name, query="Inspect Table 5"))
    assert result.success and result.model_message is None
    assert "cannot inspect pixels" in result.content
    assert "11.070" not in result.content


@pytest.mark.parametrize("blocked", ["access", "selected"])
def test_table_rag_unauthorized_source_never_renders(table_illustration, monkeypatch, blocked):
    case = table_illustration
    tool = _local_table_rag(case, monkeypatch)
    monkeypatch.setattr("deeptutor.services.rag.source_visuals.page_image", lambda *a, **k: pytest.fail("Unauthorized source rendered"))
    extra = {}
    if blocked == "access":
        monkeypatch.setattr("deeptutor.multi_user.knowledge_access.resolve_for_rag", lambda _: None)
    else:
        extra.update(_turn_scope_kind="selected", _explicit_knowledge_bases=["another-kb"])
    result = asyncio.run(tool.execute(kb_name=case.kb.name, query="Inspect Table 5", _vision_supported=True, **extra))
    assert not result.success and not result.sources and result.model_message is None


def test_table_rag_scope_does_not_hide_stale_source_error(table_illustration, monkeypatch):
    case = table_illustration
    tool = _local_table_rag(case, monkeypatch)
    result = asyncio.run(tool.execute(
        kb_name=case.kb.name, query="Inspect Table 5", source_hash="0" * 64,
        scope="section", page_from=2, page_to=2, _vision_supported=True,
    ))
    assert not result.success and result.metadata["error_type"] == "source_identity_mismatch"
    assert result.metadata.get("evidence_status") != "no_match"
    assert not result.sources and result.model_message is None
