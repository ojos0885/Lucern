"""Public behavior of safely extracted text, rotated crops and native handle lifetimes."""

from concurrent.futures import ThreadPoolExecutor
import io
from threading import Lock
import time

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject, RectangleObject
import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from deeptutor.services.pdf_backend import PdfEncryptedError, PdfReadError, PdfRect, open_pdf_bytes
from deeptutor.services.pdf_backend.coords import pdf_to_visual, visual_norm_to_pdf


def _pdf(draw):
    with io.BytesIO() as out:
        page = canvas.Canvas(out, pagesize=(240, 200), invariant=1)
        draw(page)
        page.showPage()
        page.save()
        return out.getvalue()


def _hidden(page, text, x=10, y=90):
    page.saveState()
    line = page.beginText(x, y)
    line.setTextRenderMode(3)
    line.textOut(text)
    page.drawText(line)
    page.restoreState()


def _mixed(page):
    page.drawString(12, 180, "Foreground")
    page.setFillColorRGB(0, 0, 0)
    page.rect(8, 115, 160, 25, fill=1, stroke=0)
    page.setFillColorRGB(1, 1, 1)
    page.drawString(12, 120, "Caption")
    page.drawString(12, 150, "Unpainted")
    page.setFillColorRGB(0, 0, 0)
    _hidden(page, "InvisibleMode")
    page.saveState()
    page.setFillAlpha(0)
    page.drawString(12, 80, "Transparent")
    page.restoreState()
    page.setFont("Helvetica", 1)
    page.drawString(15, 75, "Small")
    page.setFont("Helvetica", 12)
    page.drawString(10, 60, "Overpainted")
    page.setFillColorRGB(1, 1, 1)
    page.rect(0, 50, 140, 30, fill=1, stroke=0)
    page.drawString(500, 500, "Outside")


def test_visible_text_and_layout_share_the_same_policy():
    with open_pdf_bytes(_pdf(_mixed)) as document:
        page = document[0]
        visible, lines, blocks = page.text_layout()
        assert lines == page.text_lines()
        assert blocks == page.text_blocks()
        outputs = [
            visible,
            page.extract_text(),
            page.extract_text(safe=False),
            page.extract_text(sort=True),
            "\n".join(line.text for line in page.text_lines()),
            "\n".join(block.text for block in page.text_blocks()),
        ]
        for text in outputs:
            assert text.split() == ["Foreground", "Caption"]


def test_clipped_nested_form_and_font_scale():
    def draw(page):
        page.beginForm("inner", 0, 0, 70, 55)
        page.drawString(5, 28, "Inset")
        page.drawString(100, 25, "Trimmed")
        page.endForm()
        page.beginForm("outer", 0, 0, 160, 100)
        page.translate(20, 10)
        page.doForm("inner")
        page.endForm()
        page.translate(35, 45)
        page.doForm("outer")
        page.scale(0.05, 0.05)
        page.doForm("outer")

    with open_pdf_bytes(_pdf(draw)) as document:
        page = document[0]
        assert page.extract_text().split() == ["Inset"]
        (line,) = page.text_lines()
        assert 59 < line.bbox.x0 < 62
        assert page.extract_text(clip_norm=PdfRect(0, 0, 0.12, 0.20)) == ""
        assert page.extract_text(clip_norm=line.bbox.normalized(page.rect)).strip() == "Inset"


@pytest.mark.parametrize("image", [False, True])
@pytest.mark.parametrize("mixed", [False, True])
def test_ocr_layer_requires_image_and_zero_visible_or_filtered_text(image, mixed):
    def draw(page):
        if image:
            with Image.new("RGB", (100, 100), "#808080") as scan:
                page.drawImage(ImageReader(scan), 0, 0, width=240, height=200)
        _hidden(page, "ScanLayer")
        if mixed:
            page.drawString(10, 150, "Printed")

    with open_pdf_bytes(_pdf(draw)) as document:
        page = document[0]
        assert ("ScanLayer" in page.extract_text()) == (image and not mixed)
        assert ("Printed" in page.extract_text()) == mixed


def test_pypdf_candidate_cannot_inject_text_or_modify_word_boundaries(monkeypatch):
    from pypdf._page import PageObject

    with open_pdf_bytes(_pdf(lambda p: p.drawString(10, 90, "Plain page"))) as document:
        for candidate in (
            "Plain page plus",
            "P lain page",
            "Plainpage",
            "page Plain",
            "Plain\u200b page",
        ):
            monkeypatch.setattr(
                PageObject, "extract_text", lambda *args, value=candidate, **kwargs: value
            )
            assert document[0].extract_text().strip() == "Plain page"

        def broken(*args, **kwargs):
            raise ArithmeticError("Unavailable optional text source")

        monkeypatch.setattr(PageObject, "extract_text", broken)
        assert document[0].extract_text().strip() == "Plain page"


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_rotated_crop_and_local_raster_match_visual_coordinates(rotation):
    def draw(page):
        page.setFillColorRGB(1, 0, 0)
        page.rect(30, 120, 30, 20, fill=1, stroke=0)
        page.setFillColorRGB(0, 0, 0)
        page.drawString(90, 80, "Label")

    with PdfWriter() as writer, io.BytesIO(_pdf(draw)) as source, io.BytesIO() as out:
        writer.clone_document_from_reader(PdfReader(source))
        page = writer.pages[0]
        page.cropbox = RectangleObject((20, 30, 220, 160))
        page.rotate(rotation)
        page[NameObject("/UserUnit")] = NumberObject(2)
        writer.add_outline_item("第一章", 0)
        writer.set_page_label(0, 0, style="/r", start=1)
        writer.write(out)
        data = out.getvalue()

    with open_pdf_bytes(data) as document:
        page = document[0]
        assert document.toc()[0].title == "第一章"
        assert page.page_label() == "i"
        geometry = document.inspect_geometry(0)
        vx, vy = pdf_to_visual(45, 130, geometry)
        x, y = vx / page.rect.width, vy / page.rect.height
        assert visual_norm_to_pdf(x, y, geometry) == pytest.approx((45, 130))
        region = PdfRect(x - 0.016, y - 0.016, x + 0.016, y + 0.016)
        for absolute in (None, 0, 90, 180, 270):
            with Image.open(
                io.BytesIO(
                    page.render_png(
                        dpi=100, clip_norm=region, rotate_override=absolute, max_pixels=100
                    )
                )
            ) as im:
                assert im.width * im.height <= 100
                assert im.convert("RGB").getpixel((im.width // 2, im.height // 2)) == (255, 0, 0)
        (line,) = page.text_lines()
        assert line.text == "Label"
        assert page.extract_text(clip_norm=line.bbox.normalized(page.rect)).strip() == line.text
        with Image.open(io.BytesIO(page.render_jpeg(dpi=72, max_pixels=1200))) as im:
            assert im.format == "JPEG" and im.width * im.height <= 1200


def test_serialized_native_operations_and_deterministic_close(monkeypatch):
    from deeptutor.services.pdf_backend import pdfium_engine

    lock = Lock()
    active = peak = 0
    original = pdfium_engine.extract_page

    def observed(*args, **kwargs):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            time.sleep(0.01)
            return original(*args, **kwargs)
        finally:
            with lock:
                active -= 1

    blob = _pdf(lambda page: page.drawString(10, 90, "Shared"))
    monkeypatch.setattr(pdfium_engine, "extract_page", observed)
    with open_pdf_bytes(blob) as first, open_pdf_bytes(blob) as second:
        a, b = first[0], second[0]
        with ThreadPoolExecutor(max_workers=3) as executor:
            assert all(
                value.strip() == "Shared"
                for value in executor.map(lambda p: p.extract_text(), [a, b, a, b])
            )
        assert peak == 1
        first.close()
        first.close()
        with pytest.raises(PdfReadError, match="closed"):
            a.extract_text()
        assert b.extract_text().strip() == "Shared"
    with pytest.raises(PdfReadError, match="closed"):
        b.render_png()


def test_password_required_documents_are_reported_separately():
    with PdfWriter() as writer, io.BytesIO() as out:
        writer.add_blank_page(width=80, height=60)
        writer.encrypt("reader-password")
        writer.write(out)
        with pytest.raises(PdfEncryptedError):
            open_pdf_bytes(out.getvalue())
    with pytest.raises(PdfReadError):
        open_pdf_bytes(b"not a PDF")


def test_failed_visibility_review_closes_native_handles(monkeypatch):
    from deeptutor.services.pdf_backend import safe_text

    caught = []

    def fail(page, textpage, geometry, *, structure_page):
        caught.extend([page, textpage])
        raise ValueError("Unable to determine paint state")

    with open_pdf_bytes(_pdf(lambda page: page.drawString(10, 90, "Visible"))) as document:
        with monkeypatch.context() as patch:
            patch.setattr(safe_text, "inspect_objects", fail)
            with pytest.raises(PdfReadError):
                document[0].extract_text()
        assert len(caught) == 2
        assert all(handle.raw is None for handle in caught)
        assert document[0].extract_text().strip() == "Visible"


def test_partial_run_selection_only_returns_visible_glyphs():
    def draw(page):
        page.setFont("Courier", 12)
        page.drawString(10, 80, "FIRST LAST")

    with open_pdf_bytes(_pdf(draw)) as document:
        page = document[0]
        left = PdfRect(0, 0, 48 / 240, 1)
        assert page.extract_text(clip_norm=left).strip() == "FIRST"
        assert [line.text.strip() for line in page.text_lines(clip_norm=left)] == ["FIRST"]


def test_image_caption_requires_its_painted_region():
    def draw(page):
        with Image.new("RGB", (20, 20), "black") as figure:
            page.drawImage(ImageReader(figure), 8, 75, width=90, height=30)
        page.setFillColorRGB(1, 1, 1)
        page.drawString(12, 90, "Caption")
        page.drawString(130, 90, "Outside")

    with open_pdf_bytes(_pdf(draw)) as document:
        assert document[0].extract_text().strip() == "Caption"
