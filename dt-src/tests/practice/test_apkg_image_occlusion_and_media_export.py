"""Comprehensive tests for lossless offline `.apkg` Image Occlusion & Local Media Export (Task 5)."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import re
import sqlite3
import zipfile

from PIL import Image, ImageDraw
import pytest

from deeptutor.services.practice.card_inbox import stage_image_occlusion_set
from deeptutor.services.practice.exporter import (
    build_apkg_bytes,
    latex_to_anki_mathjax,
    load_export_rows,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

_IMG_SRC_RE = re.compile(r'<img\b[^>]*\bsrc="([^"]+)"', re.IGNORECASE)


def _make_diagram_png_bytes(width: int = 360, height: int = 240) -> bytes:
    """Create a synthetic RGB PNG diagram with 3 distinct bright color zones (A, B, C)."""
    im = Image.new("RGB", (width, height), (250, 250, 245))
    draw = ImageDraw.Draw(im)
    # Zone A (blue)
    draw.rectangle((36, 24, 108, 72), fill=(37, 99, 235))
    # Zone B (purple)
    draw.rectangle((144, 84, 216, 132), fill=(147, 51, 234))
    # Zone C (teal)
    draw.rectangle((252, 156, 324, 204), fill=(13, 148, 136))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_bytes(color: tuple[int, int, int] = (20, 120, 200)) -> bytes:
    im = Image.new("RGB", (80, 60), color)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _as_data_url(raw: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _inspect_apkg(apkg_bytes: bytes, tmp_path: Path, tag: str = "out") -> tuple[dict[str, str], dict[str, bytes], list[tuple[int, str, str, str]]]:
    """Unpack .apkg and return (media_map, filename_to_bytes, notes[(mid, guid, flds, tags)])."""
    with zipfile.ZipFile(io.BytesIO(apkg_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "collection.anki2" in names
        assert "media" in names
        media_map = json.loads(zf.read("media").decode("utf-8"))
        assert isinstance(media_map, dict)
        fname_to_bytes: dict[str, bytes] = {}
        for slot, fname in media_map.items():
            assert slot in names, f"media slot {slot!r} ({fname}) missing from .apkg zip"
            blob = zf.read(slot)
            assert len(blob) > 0
            fname_to_bytes[fname] = blob
        anki_path = tmp_path / f"{tag}.anki2"
        anki_path.write_bytes(zf.read("collection.anki2"))
    with sqlite3.connect(anki_path) as conn:
        notes = conn.execute("SELECT mid, guid, flds, tags FROM notes ORDER BY id").fetchall()
        card_count = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        assert card_count == len(notes)
    return media_map, fname_to_bytes, notes


def test_apkg_multibox_image_occlusion_fanout_renders_distinct_front_and_back_pngs(
    tmp_path: Path,
) -> None:
    diagram_bytes = _make_diagram_png_bytes()
    diagram_url = _as_data_url(diagram_bytes, "image/png")

    rows = [
        {
            "id": 101,
            "question": "Recall anatomy labels on diagram",
            "question_type": "image_occlusion",
            "options": {},
            "correct_answer": "A / B / C",
            "explanation": "Key regions from chapter 3 ($E = mc^2$).",
            "citation": "Biology Atlas · p.18",
            "kc_tag": "bio.anatomy",
            "lapses": 1,
            "occlusion": {
                "image_data_url": diagram_url,
                "mode": "hide_all_guess_one",
                "boxes": [
                    {"id": "box_a", "x0": 0.1, "y0": 0.1, "x1": 0.3, "y1": 0.3, "label": "Region A"},
                    {"id": "box_b", "x0": 0.4, "y0": 0.35, "x1": 0.6, "y1": 0.55, "label": "Region B"},
                    {"id": "box_c", "x0": 0.7, "y0": 0.65, "x1": 0.9, "y1": 0.85, "label": "Region C"},
                ],
            },
        }
    ]

    apkg = build_apkg_bytes(rows, deck_name="Lucern · Anatomy")
    media_map, fname_to_bytes, notes = _inspect_apkg(apkg, tmp_path, tag="io_fanout")

    # 3 boxes without active_box_id -> 3 distinct Hide-All-Test-One cards
    assert len(notes) == 3
    assert len({guid for _, guid, _, _ in notes}) == 3
    assert len(media_map) == 6  # 3 distinct front PNGs + 3 distinct back PNGs

    front_blobs: list[bytes] = []
    back_blobs: list[bytes] = []
    expected_labels = ["Region A", "Region B", "Region C"]
    for idx, (_mid, _guid, flds, tags) in enumerate(notes):
        front, back, source, lucern_meta = flds.split("\x1f")
        assert "image_occlusion" in tags
        assert "Biology Atlas · p.18" in source
        assert r"\(E = mc^2\)" in back
        assert expected_labels[idx] in back
        assert "data:image/" not in front and "data:image/" not in back
        assert "data:image/" not in lucern_meta

        front_srcs = _IMG_SRC_RE.findall(front)
        back_srcs = _IMG_SRC_RE.findall(back)
        assert len(front_srcs) == 1 and len(back_srcs) == 1
        f_name, b_name = front_srcs[0], back_srcs[0]
        assert f_name in fname_to_bytes and b_name in fname_to_bytes
        f_bytes, b_bytes = fname_to_bytes[f_name], fname_to_bytes[b_name]
        assert f_bytes.startswith(b"\x89PNG\r\n\x1a\n")
        assert b_bytes.startswith(b"\x89PNG\r\n\x1a\n")
        assert f_bytes != b_bytes
        front_blobs.append(f_bytes)
        back_blobs.append(b_bytes)

    # Every box gets a distinct front mask and distinct revealed back
    assert len(set(front_blobs)) == 3
    assert len(set(back_blobs)) == 3

    # Verify target pixel on Card A: front center of Box A is masked amber-vermilion,
    # back center of Box A reveals original blue zone!
    with Image.open(io.BytesIO(front_blobs[0])) as im_f, Image.open(io.BytesIO(back_blobs[0])) as im_b:
        # Sample slightly off-center inside Box A (36..108, 24..72) to avoid the '?' glyph
        r_f, g_f, b_f = im_f.getpixel((50, 38))
        r_b, g_b, b_b = im_b.getpixel((50, 38))
        assert r_f > 200 and b_f < 50, f"Expected amber mask on front, got {(r_f, g_f, b_f)}"
        assert b_b > 180 and r_b < 80, f"Expected original blue revealed on back, got {(r_b, g_b, b_b)}"


@pytest.mark.asyncio
async def test_db_promoted_image_occlusion_and_regular_media_dedup_and_security(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "full_export.db"
    store = SQLiteSessionStore(db_path)

    # 1. Stage 3 Hide-All-Guess-One occlusion cards via Card Inbox & accept all 3 into notebook_entries
    diagram_url = _as_data_url(_make_diagram_png_bytes(), "image/png")
    staged = stage_image_occlusion_set(
        db_path,
        image_data_url=diagram_url,
        boxes=[
            {"id": "m1", "x0": 0.1, "y0": 0.1, "x1": 0.3, "y1": 0.3, "label": "Node A"},
            {"id": "m2", "x0": 0.4, "y0": 0.35, "x1": 0.6, "y1": 0.55, "label": "Node B"},
            {"id": "m3", "x0": 0.7, "y0": 0.65, "x1": 0.9, "y1": 0.85, "label": "Node C"},
        ],
        mode="hide_all_guess_one",
        title="Circuit Schematic",
        material_id="mat_ee",
        material_title="Circuits",
        locator=12,
        language="en",
    )
    assert staged["total_cards"] == 3
    for card in staged["cards"]:
        await store.decide_staged_card(card["draft_id"], "accept")

    # 2. Also insert regular cards with:
    #    - duplicate inline base64 PNG (must SHA-256 deduplicate!)
    #    - legacy [$]...[$] and standard $...$ / $$...$$ math
    #    - authorized local AttachmentStore user_answer_images + data_url JPEG
    #    - malicious/unsafe external URLs, file://, path traversal, forged MIME, SVG script
    inline_png_bytes = _make_diagram_png_bytes(120, 80)
    inline_png_url = _as_data_url(inline_png_bytes, "image/png")
    jpeg_bytes = _make_jpeg_bytes()
    jpeg_url = _as_data_url(jpeg_bytes, "image/jpeg")

    # Local authorized attachment file
    att_file = tmp_path / "att_scratchpad.png"
    att_file.write_bytes(inline_png_bytes)

    class _FakeAttachmentStore:
        def resolve_path(self, *, session_id: str, attachment_id: str, filename: str) -> Path | None:
            if (session_id, attachment_id, filename) == ("sess1", "aid1", "pad.png"):
                return att_file
            return None

    monkeypatch.setattr(
        "deeptutor.services.storage.attachment_store.get_attachment_store",
        lambda: _FakeAttachmentStore(),
    )

    svg_xss = _as_data_url(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "image/svg+xml")
    forged_png = _as_data_url(b"not-a-real-png-at-all-1234567890", "image/png")

    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "phys_deck",
                "question_id": "q_media_1",
                "question": (
                    f"Compute [$]F = ma[$] and $$\\int_0^1 x dx$$ "
                    f"![plot]({inline_png_url}) "
                    f"![evil](https://evil.example.com/pixel.png) "
                    f'<img src="file:///etc/passwd" onclick="evil()"> '
                    f'<img src="../../secret.png"> '
                    f"![svg]({svg_xss}) ![fake]({forged_png})"
                ),
                "question_type": "short_answer",
                "correct_answer": "$\\frac{1}{2}$",
                "explanation": f"Repeat same inline image ![dup]({inline_png_url})",
                "is_correct": False,
                "result": "wrong",
                "source": "practice",
                "user_answer_images": [
                    {"id": "u1", "url": "/files/attachments/sess1/aid1/pad.png", "filename": "pad.png", "mime_type": "image/png"},
                    {"id": "u2", "data_url": jpeg_url, "filename": "work.jpg", "mime_type": "image/jpeg"},
                    {"id": "bad1", "url": "https://evil.example.com/steal.png", "filename": "steal.png"},
                    {"id": "bad2", "url": "/files/attachments/../etc/passwd/x.png", "filename": "x.png"},
                ],
            }
        ],
    )

    rows = load_export_rows(db_path, scope="all")
    assert len(rows) == 4
    occ_rows = [r for r in rows if r.get("occlusion")]
    assert len(occ_rows) == 3
    # __lucern_image_occlusion__ MUST be stripped from choice options!
    for r in occ_rows:
        assert r["options"] == {}
        assert r["occlusion"]["active_box_id"] in {"m1", "m2", "m3"}

    apkg = build_apkg_bytes(rows, deck_name="Lucern · Mixed Media")
    media_map, fname_to_bytes, notes = _inspect_apkg(apkg, tmp_path, tag="mixed_media")

    # Exactly 4 notes: 3 already-split DB occlusion cards + 1 regular card (no duplicate fan-out!)
    assert len(notes) == 4

    # Every single <img src="..."> across all notes resolves to real non-empty PNG/JPEG bytes in media!
    all_img_srcs: list[str] = []
    for _mid, _guid, flds, _tags in notes:
        front, back, _src, lucern_meta = flds.split("\x1f")
        for field in (front, back):
            assert "https://evil.example.com" not in field
            assert "file:///" not in field
            assert "../../secret.png" not in field
            assert "onclick" not in field
            assert "[$]" not in field
            assert "data:image/" not in field
            for src in _IMG_SRC_RE.findall(field):
                assert src in fname_to_bytes
                raw = fname_to_bytes[src]
                assert raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8\xff")
                all_img_srcs.append(src)
        assert "data:image/" not in lucern_meta

    # Regular card checked specifically: MathJax present, inline PNG + attachment deduped, JPEG packed
    reg_notes = [n for n in notes if "image_occlusion" not in n[3]]
    assert len(reg_notes) == 1
    reg_front, reg_back, _, _ = reg_notes[0][2].split("\x1f")
    assert r"\(F = ma\)" in reg_front
    assert r"\[\int_0^1 x dx\]" in reg_front
    assert r"\(\frac{1}{2}\)" in reg_back

    # inline_png_bytes appeared 3 times (question inline, explanation inline, local attachment pad.png)
    # -> SHA-256 deduplication MUST pack it into ONLY ONE media file!
    reg_srcs = _IMG_SRC_RE.findall(reg_front) + _IMG_SRC_RE.findall(reg_back)
    png_srcs = [s for s in reg_srcs if fname_to_bytes[s] == inline_png_bytes]
    jpg_srcs = [s for s in reg_srcs if fname_to_bytes[s] == jpeg_bytes]
    assert len(png_srcs) == 3 and len(set(png_srcs)) == 1
    assert len(jpg_srcs) == 1
    assert len(media_map) == len(fname_to_bytes) == 8  # 6 occlusion PNGs + 1 deduped PNG + 1 JPEG


def test_apkg_image_occlusion_svg_fallback_when_pillow_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _no_pil(*_a, **_kw):
        raise ImportError("Pillow unavailable")

    monkeypatch.setattr("deeptutor.services.practice.exporter._render_occlusion_pair_pil", _no_pil)

    diagram_url = _as_data_url(_make_diagram_png_bytes(), "image/png")
    rows = [
        {
            "id": 202,
            "question": "SVG fallback occlusion",
            "question_type": "image_occlusion",
            "options": {},
            "correct_answer": "Label X",
            "explanation": "",
            "citation": "",
            "kc_tag": "fallback",
            "lapses": 0,
            "occlusion": {
                "image_data_url": diagram_url,
                "mode": "hide_all_guess_one",
                "active_box_id": "b1",
                "boxes": [
                    {"id": "b1", "x0": 0.1, "y0": 0.1, "x1": 0.4, "y1": 0.3, "label": "Label X"},
                    {"id": "b2", "x0": 0.5, "y0": 0.5, "x1": 0.8, "y1": 0.7, "label": "Label Y"},
                ],
            },
        }
    ]
    apkg = build_apkg_bytes(rows, deck_name="Lucern · Fallback")
    media_map, fname_to_bytes, notes = _inspect_apkg(apkg, tmp_path, tag="svg_fallback")

    assert len(notes) == 1
    assert len(media_map) == 2
    front, back, _, _ = notes[0][2].split("\x1f")
    f_src = _IMG_SRC_RE.findall(front)[0]
    b_src = _IMG_SRC_RE.findall(back)[0]
    assert f_src.endswith(".svg") and b_src.endswith(".svg")
    f_svg = fname_to_bytes[f_src].decode("utf-8")
    b_svg = fname_to_bytes[b_src].decode("utf-8")
    assert f_svg != b_svg
    assert "<svg " in f_svg and "data:image/png;base64," in f_svg
    assert "#ea580c" in f_svg and "#16a34a" in b_svg
    assert 'href="http' not in f_svg and 'src="http' not in f_svg and "https://" not in f_svg


def test_latex_to_anki_mathjax_normalizes_legacy_brackets() -> None:
    assert (
        latex_to_anki_mathjax("[$]a+b[$] and [$$]c=d[/$$]")
        == r"\(a+b\) and \[c=d\]"
    )
