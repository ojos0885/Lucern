"""Author synthetic teaching documents and inspect their serialized PDF structures."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import FloatObject, NameObject, RectangleObject
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas


class FixturePage:
    """Canvas operations in top-left page coordinates, measured in points."""

    def __init__(self, canvas, width, height):
        self.canvas = canvas
        self.width, self.height = width, height
        self.rect = (0, 0, width, height)
        self.rotation = 0
        self.crop = None
        self.user_unit = 1

    def text(self, position, value, *, fontsize=11, fontname="Helvetica"):
        if fontname == "STSong-Light" and fontname not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(UnicodeCIDFont(fontname))
        x, y = position
        text = self.canvas.beginText(x, self.height - y)
        text.setFont(fontname, fontsize, leading=fontsize * 1.37)
        for line in value.split("\n"):
            text.textLine(line)
        self.canvas.drawText(text)

    def textbox(self, rect, value, *, fontsize=11):
        left, top, right, bottom = rect
        lines = simpleSplit(value, "Helvetica", fontsize, right - left)
        baseline = top + fontsize
        for line in lines:
            if baseline > bottom:
                break
            self.text((left, baseline), line, fontsize=fontsize)
            baseline += fontsize * 1.37

    def image(self, rect, *, stream=None, filename=None):
        left, top, right, bottom = rect
        source = BytesIO(stream) if stream is not None else filename
        self.canvas.drawImage(
            ImageReader(source),
            left,
            self.height - bottom,
            right - left,
            bottom - top,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )

    def draw_line(self, start, end):
        self.canvas.line(start[0], self.height - start[1], end[0], self.height - end[1])

    def draw_rect(self, rect, *, color=(0, 0, 0), fill=None, width=1):
        left, top, right, bottom = rect
        self.canvas.saveState()
        self.canvas.setStrokeColorRGB(*color)
        self.canvas.setLineWidth(width)
        if fill is not None:
            self.canvas.setFillColorRGB(*fill)
        self.canvas.rect(
            left, self.height - bottom, right - left, bottom - top, fill=fill is not None
        )
        self.canvas.restoreState()

    def draw_circle(self, center, radius, *, color=(0, 0, 0), fill=None):
        self.canvas.saveState()
        self.canvas.setStrokeColorRGB(*color)
        if fill is not None:
            self.canvas.setFillColorRGB(*fill)
        self.canvas.circle(center[0], self.height - center[1], radius, fill=fill is not None)
        self.canvas.restoreState()

    def note(self, position, value):
        x, y = position
        self.canvas.textAnnotation(value, (x, self.height - y - 12, x + 12, self.height - y))


class PdfFixture:
    def __init__(self, *, subject=""):
        self.stream = BytesIO()
        self.canvas = Canvas(self.stream, pagesize=(595, 842), invariant=True, pageCompression=1)
        self.canvas.setTitle("")
        self.canvas.setAuthor("")
        self.canvas.setSubject(subject)
        self.pages = []
        self.outline = []
        self.labels = []
        self._rendered = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        self.stream.close()

    def __len__(self):
        return len(self.pages)

    def add_page(self, *, width=595, height=842):
        if self.pages:
            self.canvas.showPage()
        self.canvas.setPageSize((width, height))
        page = FixturePage(self.canvas, width, height)
        self.pages.append(page)
        return page

    def bookmarks(self, rows):
        """Each row carries a level, a title and a one-based physical page number."""
        self.outline = rows

    def page_labels(self, rows):
        self.labels = rows

    def to_bytes(self, *, passwords=None):
        if self._rendered is None:
            self.canvas.showPage()
            self.canvas.save()
            self._rendered = self.stream.getvalue()
        if not (
            passwords
            or self.labels
            or self.outline
            or any(page.rotation or page.crop or page.user_unit != 1 for page in self.pages)
        ):
            return self._rendered
        writer = PdfWriter(clone_from=BytesIO(self._rendered))
        for target, source in zip(writer.pages, self.pages, strict=True):
            if source.rotation:
                target.rotate(source.rotation)
            if source.crop:
                left, top, right, bottom = source.crop
                target.cropbox = RectangleObject(
                    (left, source.height - bottom, right, source.height - top)
                )
            if source.user_unit != 1:
                target[NameObject("/UserUnit")] = FloatObject(source.user_unit)
        parents = {}
        for level, title, physical_page in self.outline:
            parents[level] = writer.add_outline_item(
                title, physical_page - 1, parent=parents.get(level - 1)
            )
        for index, row in enumerate(self.labels):
            end = (
                self.labels[index + 1]["startpage"] - 1
                if index + 1 < len(self.labels)
                else len(self.pages) - 1
            )
            writer.set_page_label(
                row["startpage"],
                end,
                "/" + row["style"],
                row.get("prefix"),
                row.get("firstpagenum", 1),
            )
        if passwords:
            writer.encrypt(**passwords, algorithm="AES-256")
        output = BytesIO()
        writer.write(output)
        return output.getvalue()

    def save(self, path, *, passwords=None):
        Path(path).write_bytes(self.to_bytes(passwords=passwords))


def read_pdf(source):
    """A reader over an independent in-memory copy, including for Windows in-place edits."""
    return PdfReader(BytesIO(source if isinstance(source, bytes) else Path(source).read_bytes()))


def visual_size(page):
    width, height = float(page.cropbox.width), float(page.cropbox.height)
    return (height, width) if page.rotation % 180 else (width, height)


def page_annotations(page):
    return [ref.get_object() for ref in page.get("/Annots", [])]


def edit_page(path, index, *, rotation=0, text=None):
    writer = PdfWriter(clone_from=read_pdf(path))
    target = writer.pages[index]
    if rotation:
        target.rotate(rotation)
    if text is not None:
        position, value = text
        with PdfFixture() as overlay:
            page = overlay.add_page(
                width=float(target.mediabox.width), height=float(target.mediabox.height)
            )
            page.text(position, value)
            target.merge_page(read_pdf(overlay.to_bytes()).pages[0])
    writer.write(path)


def solid_png(size, gray):
    output = BytesIO()
    Image.new("RGB", size, (gray, gray, gray)).save(output, format="PNG")
    return output.getvalue()
