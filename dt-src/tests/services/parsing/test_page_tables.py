"""Regression cases for tables the parser attached to the previous PDF page."""

from copy import deepcopy
import json

import pytest

from deeptutor.services.parsing.page_tables import open_page_pdf, page_local_tables
from tests._pdf_fixtures import PdfFixture


def table(*values):
    return "<table>" + "".join(f"<tr><td>{value}</td></tr>" for value in values) + "</table>"


def middle_table(bbox, html):
    return {
        "type": "table",
        "bbox": bbox,
        "blocks": [{"lines": [{"spans": [{"type": "table", "html": html}]}]}],
    }


def fixture(tmp_path, *, repeated_header=True):
    top, bottom = [50, 90, 900, 335], [50, 600, 900, 900]
    merged = table("Name", "Alpha", "Beta", "Gamma")
    local = [
        table("Name", "Alpha"),
        table("Name", "Beta", "Gamma") if repeated_header else table("Beta", "Gamma"),
    ]
    blocks = [
        {"type": "text", "text": "First page", "page_idx": 0},
        {"type": "table", "table_body": merged, "bbox": bottom, "page_idx": 0},
        {"type": "footer", "text": "4", "page_idx": 0},
        {"type": "header", "text": "5", "page_idx": 1},
        {"type": "table", "bbox": top, "page_idx": 1, "img_path": ""},
        {"type": "text", "text": "Second page", "page_idx": 1},
    ]
    middle = {
        "pdf_info": [
            {
                "page_idx": i,
                "page_size": [1000, 1000],
                "para_blocks": [middle_table(bbox, merged if i == 0 else "")],
                "preproc_blocks": [middle_table(bbox, local[i])],
            }
            for i, bbox in enumerate([bottom, top])
        ]
    }
    path = tmp_path / "book_content_list.json"
    path.write_text(json.dumps(blocks), encoding="utf8")
    (tmp_path / "book_middle.json").write_text(json.dumps(middle), encoding="utf8")
    return path, blocks, middle, local


@pytest.mark.parametrize("repeated_header", [True, False])
def test_original_rows_return_to_their_own_pages(tmp_path, repeated_header):
    path, blocks, _, local = fixture(tmp_path, repeated_header=repeated_header)
    before = deepcopy(blocks)
    out = page_local_tables(blocks, path, open_pdf=lambda: pytest.fail("parser tables suffice"))
    assert blocks == before
    assert [out[i]["table_body"] for i in (1, 4)] == local
    assert out[0] is blocks[0] and out[-1] is blocks[-1]


@pytest.mark.parametrize(
    "fault", ["different_page", "different_rows", "different_box", "missing", "broken"]
)
def test_unverified_parser_rows_do_not_leak_across_pages(tmp_path, fault):
    path, blocks, middle, _ = fixture(tmp_path)
    middle = deepcopy(middle)
    second = middle["pdf_info"][1]
    if fault == "different_page":
        second["page_idx"] = 3
    elif fault == "different_rows":
        second["preproc_blocks"][0]["blocks"][0]["lines"][0]["spans"][0]["html"] = table("Foreign")
    elif fault == "different_box":
        second["preproc_blocks"][0]["bbox"][0] += 55
    file = tmp_path / "book_middle.json"
    file.write_text(json.dumps(middle), encoding="utf8")
    if fault == "missing":
        file.unlink()
    if fault == "broken":
        file.write_text("{", encoding="utf8")
    out = page_local_tables(blocks, path)
    for pos in (1, 4):
        assert "Page-local rows are unavailable" in out[pos]["table_body"]
        assert "Beta" not in out[pos]["table_body"] and "Foreign" not in out[pos]["table_body"]
    assert out[0] is blocks[0] and out[-1] is blocks[-1]


def test_missing_middle_uses_only_the_verified_pdf_rectangles(tmp_path):
    path, blocks, _, _ = fixture(tmp_path)
    (tmp_path / "book_middle.json").unlink()
    pdf = tmp_path / "book.pdf"
    with PdfFixture() as doc:
        for text, y in [
            ("Alpha on original first page", 750),
            ("Beta on original second page", 250),
        ]:
            page = doc.add_page(width=1000, height=1000)
            page.text((90, y), text)
            page.text((90, 490), "Outside table")
        doc.save(pdf)
    out = page_local_tables(blocks, path, open_pdf=lambda: open_page_pdf(pdf))
    assert out[1]["table_body"] == "Alpha on original first page"
    assert out[4]["table_body"] == "Beta on original second page"
    out = page_local_tables(
        blocks, path, open_pdf=lambda: open_page_pdf(pdf, expected_digest="0" * 64)
    )
    assert "unavailable" in out[1]["table_body"]


def test_old_visual_asset_keeps_its_original_id_and_only_its_own_rows(tmp_path):
    from hashlib import sha256

    from deeptutor.services.parsing.cache import signature_dir
    from deeptutor.services.rag.source_visuals import _page_local_asset_table

    kb = tmp_path / "data/knowledge_bases/book"
    raw = kb / "raw"
    raw.mkdir(parents=True)
    pdf = raw / "book.pdf"
    with PdfFixture() as doc:
        doc.add_page()
        doc.add_page()
        doc.save(pdf)
    digest, signature = sha256(pdf.read_bytes()).hexdigest(), "c" * 16
    work = signature_dir(tmp_path / "data/parse_cache", digest[:16], signature)
    work.mkdir(parents=True)
    (work / "manifest.json").write_text(
        json.dumps(
            {
                "created_at": "now",
                "signature": signature,
                "source_hash": digest[:16],
                "source_digest": digest,
            }
        )
    )
    _, blocks, _, local = fixture(work)
    record = {
        "kind": "table",
        "parser_engine": "mineru",
        "managed_source": True,
        "source_path": "book.pdf",
        "source_document_id": digest,
        "parser_signature": signature,
        "source_locator": "blocks.json#/1",
        "bbox": blocks[1]["bbox"],
        "table_html": blocks[1]["table_body"],
        "page_index": 0,
        "page_number": 1,
        "asset_id": "b" * 64,
    }
    current = _page_local_asset_table(kb, record)
    assert current["table_html"] == local[0] and "Beta" in record["table_html"]
    assert (
        current["asset_id"] == record["asset_id"]
        and current["source_locator"] == record["source_locator"]
    )


def test_independent_tables_are_untouched(tmp_path):
    path, blocks, _, _ = fixture(tmp_path)
    blocks[4]["table_body"] = table("Separate table")
    assert page_local_tables(blocks, path) is blocks
