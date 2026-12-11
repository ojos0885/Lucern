"""Native PDF text markup with explicit, printable appearance streams."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import io
import logging
import math
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    RectangleObject,
    TextStringObject,
)

from .coords import visual_norm_to_pdf, visual_rect
from .pypdf_ops import _geometry
from .structure_types import PdfAnnotationSpec
from .types import PdfEncryptedError, PdfRect

logger = logging.getLogger(__name__)


def _array(values):
    return ArrayObject(FloatObject(value) for value in values)


def _dict(**entries):
    return DictionaryObject({NameObject("/" + key): value for key, value in entries.items()})


def _number(value):
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def _point(point, origin):
    return " ".join(_number(a - b) for a, b in zip(point, origin))


def _quad(box, geom):
    # PDF text markup uses the text-oriented Z order (TL, TR, BL, BR).
    return tuple(visual_norm_to_pdf(x, y, geom) for x, y in (
        (box.x0, box.y0), (box.x1, box.y0), (box.x0, box.y1), (box.x1, box.y1),
    ))


def _appearance(writer, quads, kind, color, bounds, unit):
    left, bottom, right, top = bounds
    color_op = " ".join(map(_number, color))
    commands = ["q", "/GS gs", color_op + " rg", color_op + " RG"]
    for quad in quads:
        tl, tr, bl, br = (_point(point, (left, bottom)) for point in quad)
        if kind == "underline":
            commands.extend([_number(1.2 / unit) + " w", bl + " m", br + " l", "S"])
        else:
            commands.extend([tl + " m", tr + " l", br + " l", bl + " l", "h f"])
            if kind == "note":
                commands.extend(["0.2 G", _number(0.8 / unit) + " w",
                                 tl + " m", tr + " l", br + " l", bl + " l", "h S"])
    commands.append("Q")
    alpha = 0.35 if kind == "highlight" else 1.0
    state = _dict(Type=NameObject("/ExtGState"), ca=FloatObject(alpha), CA=FloatObject(alpha),
                  BM=NameObject("/Multiply" if kind == "highlight" else "/Normal"))
    stream = DecodedStreamObject()
    stream.update(_dict(Type=NameObject("/XObject"), Subtype=NameObject("/Form"),
                        FormType=NumberObject(1), BBox=RectangleObject((0, 0, right-left, top-bottom)),
                        Resources=_dict(ExtGState=_dict(GS=state))))
    stream.set_data(("\n".join(commands) + "\n").encode("ascii"))
    return _dict(N=writer._add_object(stream))


def _add(writer, page_index: int, geom, spec: PdfAnnotationSpec):
    unit = geom.user_unit
    boxes = []
    for box in spec.rects_norm:
        values = (box.x0, box.y0, box.x1, box.y1)
        if not all(math.isfinite(v) for v in values):
            continue
        clipped = PdfRect(*(min(1., max(0., v)) for v in values))
        if clipped.width > 0 and clipped.height > 0:
            boxes.append(clipped)
    kind = spec.kind if boxes else "note"
    if kind == "note":
        viewport = visual_rect(geom)
        w, h = viewport.width, viewport.height
        size_x, size_y = min(16/w, 1.), min(16/h, 1.)
        x = boxes[0].x0 if boxes else min(24/w, .25)
        y = boxes[0].y0 if boxes else min(24/h, .25)
        x, y = min(x, 1-size_x), min(y, 1-size_y)
        boxes = [PdfRect(x, y, x+size_x, y+size_y)]
    quads = [_quad(box, geom) for box in boxes]
    xs, ys = zip(*(point for quad in quads for point in quad))
    bounds = (min(xs), min(ys), max(xs), max(ys))
    if kind == "underline":
        # Leave room for both halves of the underline stroke.
        pad = .6/unit
        bounds = (bounds[0]-pad, bounds[1]-pad, bounds[2]+pad, bounds[3]+pad)
    color = tuple(float(c) for c in spec.color_rgb)
    if len(color) != 3 or not all(0 <= c <= 1 for c in color):
        raise ValueError("Invalid annotation color")
    annotation = _dict(
        Type=NameObject("/Annot"), Subtype=NameObject({"highlight": "/Highlight",
                          "underline": "/Underline", "note": "/Text"}[kind]),
        Rect=RectangleObject(bounds), F=NumberObject(4), C=_array(color),
        Contents=TextStringObject(spec.note_text),
        AP=_appearance(writer, quads, kind, color, bounds, unit),
    )
    if kind == "note":
        annotation.update(_dict(Name=NameObject("/Comment"), Open=BooleanObject(False)))
    else:
        annotation[NameObject("/QuadPoints")] = _array(
            coordinate for quad in quads for point in quad for coordinate in point
        )
    # Retain the existing indirect objects in /Annots, including forms and links.
    page = writer.pages[page_index]
    annotation[NameObject("/P")] = page.indirect_reference
    if page.get("/Annots") is None:
        page[NameObject("/Annots")] = ArrayObject()
    page["/Annots"].append(writer._add_object(annotation))


def export_annotated_pdf_bytes(src_path: Path,
                               by_page_0based: Mapping[int, Sequence[PdfAnnotationSpec]]) -> bytes:
    """Clone the complete document and append marks at zero-based page indices."""
    if not any(by_page_0based.values()):
        return Path(src_path).read_bytes()
    with Path(src_path).open("rb") as source:
        reader = PdfReader(source)
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfEncryptedError("Cannot annotate a password-protected PDF")
        writer = PdfWriter()
        try:
            writer.clone_document_from_reader(reader)
            for page_index, annotations in by_page_0based.items():
                if not 0 <= page_index < len(writer.pages):
                    continue
                geom = _geometry(writer.pages[page_index])
                for spec in annotations:
                    try:
                        _add(writer, page_index, geom, spec)
                    except (TypeError, ValueError, KeyError, ZeroDivisionError):
                        logger.warning("Skipping invalid annotation on page %d", page_index + 1,
                                       exc_info=True)
            with io.BytesIO() as output:
                writer.write(output)
                return output.getvalue()
        finally:
            writer.close()
