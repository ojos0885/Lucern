"""Inspect painted PDF text before returning text or layout to a model.

The caller holds the engine lock for the lifetime of the PDFium page and text page.
No PDFium handles escape this module. pypdf can contribute spacing/ligatures only
after both its reading order and its glyphs have been matched to visible objects.
"""

from __future__ import annotations

import ctypes as ct
from dataclasses import dataclass
import math
import re
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .coords import pdf_bbox_to_visual, pdf_to_visual, visual_rect
from .types import ImagePlacement, PdfReadError, PdfRect, TextBlock, TextLine

_INVISIBLE = re.compile(r"[\u200b-\u200d\ufeff\u2060\u202a-\u202e\u2066-\u2069]")
_LIGATURES = str.maketrans(
    dict(zip("ﬀﬁﬂﬃﬄﬅﬆ", ("ff", "fi", "fl", "ffi", "ffl", "st", "st"), strict=True))
)
_MAX_OBJECTS = 32_000
_MAX_CHARS = 300_000
_MAX_DEPTH = 32
_EMPTY = PdfRect(0, 0, 0, 0)


def _physical_chars(value: str) -> str:
    return value.translate(_LIGATURES).translate({32: None, 9: None, 10: None, 13: None})


@dataclass(slots=True)
class _Run:
    text: str
    bbox: PdfRect
    size: float
    pointer: int
    clip: PdfRect
    visibility: str
    paint_index: int = 0


@dataclass(slots=True)
class _Surface:
    bbox: PdfRect
    paint_index: int
    supports_white: bool
    opaque: bool


def _pointer(obj) -> int:
    return ct.cast(obj, ct.c_void_p).value or 0


def _color(obj, getter) -> tuple[int, int, int, int] | None:
    rgba = [ct.c_uint() for _ in range(4)]
    if not getter(obj, *rgba):
        return None
    return tuple(channel.value for channel in rgba)


def _bounds(box, transform, geometry) -> PdfRect:
    points = [transform.on_point(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
    xs, ys = zip(*points, strict=True)
    if not all(math.isfinite(v) for v in (*xs, *ys)):
        return _EMPTY
    return pdf_bbox_to_visual((min(xs), min(ys), max(xs), max(ys)), geometry)


def _rectangle_segments(count, segment_at, matrix, geometry) -> PdfRect | None:
    if count not in (4, 5):
        return None
    points = []
    for i in range(count):
        seg = segment_at(i)
        x, y = ct.c_float(), ct.c_float()
        expected = raw.FPDF_SEGMENT_MOVETO if i == 0 else raw.FPDF_SEGMENT_LINETO
        if (
            not seg
            or raw.FPDFPathSegment_GetType(seg) != expected
            or not raw.FPDFPathSegment_GetPoint(seg, x, y)
        ):
            return None
        points.append(matrix.on_point(x.value, y.value))
    if len(points) == 5 and points.pop() != points[0]:
        return None
    xs, ys = zip(*points, strict=True)
    # A bounding box cannot prove containment in a curved or rotated clipping path.
    if len(set(xs)) != 2 or len(set(ys)) != 2 or len(set(points)) != 4:
        return None
    if any(
        a[0] != b[0] and a[1] != b[1] for a, b in zip(points, points[1:] + points[:1], strict=True)
    ):
        return None
    return pdf_bbox_to_visual((min(xs), min(ys), max(xs), max(ys)), geometry)


def _object_clip(obj, inherited: PdfRect, matrix, geometry) -> PdfRect:
    path = raw.FPDFPageObj_GetClipPath(obj)
    # PDFium returns a handle with CountPaths == -1 for an object with no clip.
    n = raw.FPDFClipPath_CountPaths(path) if path else 0
    if n > 32:
        return _EMPTY
    for i in range(max(0, n)):
        rect = _rectangle_segments(
            raw.FPDFClipPath_CountPathSegments(path, i),
            lambda j: raw.FPDFClipPath_GetPathSegment(path, i, j),
            matrix,
            geometry,
        )
        if rect is None:
            return _EMPTY
        inherited = inherited.intersection(rect)
    return inherited


def _visibility(obj, size: float) -> str:
    mode = raw.FPDFTextObj_GetTextRenderMode(obj)
    if not math.isfinite(size) or size < 1.5 or mode not in range(8) or mode == 7:
        return "hidden"
    if mode == raw.FPDF_TEXTRENDERMODE_INVISIBLE:
        return "ocr"
    channels = []
    if mode in (0, 2, 4, 6):
        channels.append(_color(obj, raw.FPDFPageObj_GetFillColor))
    if mode in (1, 2, 5, 6):
        channels.append(_color(obj, raw.FPDFPageObj_GetStrokeColor))
    if any(color is None for color in channels):
        return "hidden"
    painted = [c for c in channels if c[3] > 0]
    if not painted:
        return "ocr"
    if all(min(c[:3]) >= 244 for c in painted):
        return "white"
    return "visible"


def inspect_objects(page, textpage, geometry, *, structure_page=None):
    viewport = visual_rect(geometry)
    runs: list[_Run] = []
    surfaces: list[_Surface] = []
    images: list[ImagePlacement] = []
    drawings = 0
    count = 0
    characters = 0

    def visit(parent, matrix, inherited: PdfRect, depth: int) -> None:
        nonlocal drawings, count, characters
        if depth > _MAX_DEPTH:
            raise PdfReadError("PDF forms exceed inspection depth")
        for obj in page.get_objects(form=parent, max_depth=1, textpage=textpage):
            count += 1
            if count > _MAX_OBJECTS:
                raise PdfReadError("PDF page exceeds object inspection budget")
            if obj.type not in (
                raw.FPDF_PAGEOBJ_FORM,
                raw.FPDF_PAGEOBJ_PATH,
                raw.FPDF_PAGEOBJ_IMAGE,
                raw.FPDF_PAGEOBJ_TEXT,
            ):
                continue
            active = raw.FPDF_BOOL()
            if not raw.FPDFPageObj_GetIsActive(obj, active):
                raise PdfReadError("Cannot determine PDF object visibility")
            clip = _object_clip(obj, inherited, matrix, geometry) if active.value else _EMPTY
            composed = obj.get_matrix().multiply(matrix)
            if obj.type == raw.FPDF_PAGEOBJ_FORM:
                if raw.FPDFPageObj_HasTransparency(obj):
                    # PDFium also flags isolated groups whose entire drawing
                    # program is opaque. Prove that narrow case from structure.
                    bounds = None
                    if depth == 0 and structure_page is not None and raw.FPDFPage_CountObjects(page) == 1:
                        from .plain_form import plain_form_page_bounds

                        fill = _color(obj, raw.FPDFPageObj_GetFillColor)
                        stroke = _color(obj, raw.FPDFPageObj_GetStrokeColor)
                        if fill and stroke and fill[3] == stroke[3] == 255:
                            bounds = plain_form_page_bounds(structure_page)
                    clip = _EMPTY if bounds is None else clip.intersection(pdf_bbox_to_visual(bounds, geometry))
                visit(obj, composed, clip, depth + 1)
            elif obj.type == raw.FPDF_PAGEOBJ_PATH:
                drawings += 1
                fill, stroke = ct.c_int(), raw.FPDF_BOOL()
                if (
                    textpage is not None
                    and raw.FPDFPath_GetDrawMode(obj, fill, stroke)
                    and fill.value
                    and (rgba := _color(obj, raw.FPDFPageObj_GetFillColor))
                    and rgba[3] == 255
                ):
                    box = _rectangle_segments(
                        raw.FPDFPath_CountSegments(obj),
                        lambda i: raw.FPDFPath_GetPathSegment(obj, i),
                        composed,
                        geometry,
                    )
                    if box is not None:
                        dark = (0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]) / 255 < 0.60
                        surfaces.append(_Surface(box.intersection(clip), count, dark, True))
            elif obj.type == raw.FPDF_PAGEOBJ_IMAGE:
                w, h = obj.get_px_size()
                box = _bounds(obj.get_bounds(), matrix, geometry).intersection(clip)
                if w and h and box.width and box.height:
                    images.append(ImagePlacement(box, w, h))
                    # An image can support white lettering; its alpha is not known without decoding.
                    if textpage is not None:
                        surfaces.append(
                            _Surface(box, count, True, not raw.FPDFPageObj_HasTransparency(obj))
                        )
            elif obj.type == raw.FPDF_PAGEOBJ_TEXT and textpage is not None:
                text = obj.extract()
                characters += len(text)
                if characters > _MAX_CHARS:
                    raise PdfReadError("PDF page exceeds text inspection budget")
                if text:
                    box = _bounds(obj.get_bounds(), matrix, geometry)
                    font_size = obj.get_font_size()
                    size = font_size * math.hypot(composed.a, composed.b) * geometry.user_unit
                    v_size = font_size * math.hypot(composed.c, composed.d) * geometry.user_unit
                    state = _visibility(obj, min(size, v_size))
                    if state == "visible" and v_size >= 1.5 and any(ord(ch) > 127 for ch in text):
                        if box.width > 0 and box.height == 0:
                            box = PdfRect(box.x0, box.y0 - v_size, box.x1, box.y0)
                        elif box.height > 0 and box.width == 0:
                            box = PdfRect(box.x0 - v_size, box.y0, box.x0, box.y1)
                    runs.append(_Run(text, box, size, _pointer(obj.raw), clip, state, count))

    visit(None, pdfium.PdfMatrix(), viewport, 0)
    if len(surfaces) * len(runs) > 2_000_000:
        raise PdfReadError("PDF page exceeds text coverage inspection budget")
    for run in runs:
        for surface in reversed(surfaces):
            if not surface.bbox.contains(run.bbox, 0.01):
                continue
            if surface.paint_index > run.paint_index:
                if surface.opaque and run.visibility != "ocr":
                    run.visibility = "hidden"
                    break
            elif run.visibility == "white":
                if surface.supports_white:
                    run.visibility = "visible"
                break
    return runs, images, drawings


def _gaps(text: str) -> dict[int, str]:
    """Whitespace by position in the ligature-expanded, ordered glyph sequence."""
    gaps = {}
    position = 0
    for part in re.split(r"([ \t\n]+)", text.translate(_LIGATURES)):
        if part and part[0] in " \t\n":
            gaps[position] = part
        else:
            position += len(part)
    return gaps


def _allowed_plain(structure_page, native: str, runs: list[_Run]) -> str | None:
    native = native.replace("\r\n", "\n").rstrip("\n")
    witness = _physical_chars(native)
    glyph_runs = [(r, glyphs) for r in runs if (glyphs := _physical_chars(r.text))]
    if not witness or "".join(glyphs for _, glyphs in glyph_runs) != witness:
        return None

    # Older pypdf releases add layout spaces before a fragment when its font or
    # position changes. A repeated trailing space inside a matched glyph run can
    # survive, provided PDFium also saw a space there. Nested Form callbacks may
    # repeat the aggregate text after their individual fragments were visited.
    span_count = 0
    span_end = 0
    trailing = {}
    valid_spans = True

    def visit(fragment, *_):
        nonlocal span_count, span_end, valid_spans
        if not valid_spans or span_count >= len(glyph_runs) or not fragment.strip():
            return
        run, glyphs = glyph_runs[span_count]
        if len(fragment) > _MAX_CHARS or _physical_chars(fragment) != glyphs:
            valid_spans = False
            return
        span_count += 1
        span_end += len(glyphs)
        count = len(fragment) - len(fragment.rstrip(" "))
        if 1 < count <= 8 and run.text.endswith(" "):
            trailing[span_end] = " " * count

    candidate = structure_page.extract_text(visitor_text=visit) or ""
    if len(candidate) > _MAX_CHARS or _INVISIBLE.search(candidate):
        return None
    candidate = candidate.replace("\r\n", "\n").rstrip("\n")
    if "\r" in candidate or "\r" in native or _physical_chars(candidate) != witness:
        return None
    if not valid_spans or span_count != len(glyph_runs):
        trailing.clear()
    ends = set()
    position = 0
    for _, glyphs in glyph_runs:
        position += len(glyphs)
        ends.add(position)
    # PDFium proves where words separate. Restore only a run-final line break
    # (e.g. separate table cells) or a witnessed run of authored spaces.
    gaps = _gaps(native)
    proposed = _gaps(candidate)
    for pos in gaps.keys() | proposed.keys():
        actual, wanted = gaps.get(pos, ""), proposed.get(pos, "")
        if actual == wanted:
            continue
        if pos not in ends:
            return None
        if actual == " " and wanted == "\n":
            gaps[pos] = wanted
        elif not actual.strip(" ") and not wanted.strip(" ") and max(len(actual), len(wanted)) <= 8:
            if actual and wanted == trailing.get(pos):
                gaps[pos] = wanted
        else:
            return None
    pieces = [gaps.get(0, "")]
    position = 0
    for char in candidate:
        if char in " \t\n":
            continue
        size = len(char.translate(_LIGATURES))
        if any(pos in gaps for pos in range(position + 1, position + size)):
            return None
        position += size
        pieces.append(char)
        if position in gaps:
            pieces.append(gaps[position])
    return "".join(pieces) + "\n"


def _line_layout(runs: list[_Run]) -> list[TextLine]:
    lines: list[TextLine] = []
    for run in runs:
        part = _INVISIBLE.sub("", run.text).replace("\r\n", "\n")
        if not part.strip():
            continue
        previous = lines[-1] if lines else None
        if previous is not None:
            gap = run.bbox.x0 - previous.bbox.x1
            overlap = min(run.bbox.y1, previous.bbox.y1) - max(run.bbox.y0, previous.bbox.y0)
            if -0.2 * run.size <= gap <= 1.7 * run.size and overlap > 0.45 * min(
                previous.bbox.height, run.bbox.height
            ):
                sep = (
                    " "
                    if gap > 0.18 * run.size
                    and not previous.text.endswith(" ")
                    and not part.startswith(" ")
                    else ""
                )
                lines[-1] = TextLine(
                    previous.text + sep + part,
                    previous.bbox.union(run.bbox),
                    max(previous.max_font_size, run.size),
                )
                continue
        lines.append(TextLine(part, run.bbox, run.size))
    return lines


def _block_layout(lines: list[TextLine]) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    for i, line in enumerate(lines):
        if blocks:
            prev = lines[i - 1]
            gap = line.bbox.y0 - prev.bbox.y1
            if (
                -0.25 * line.max_font_size < gap < 0.9 * line.max_font_size
                and abs(line.bbox.x0 - prev.bbox.x0) < 1.5 * line.max_font_size
            ):
                block = blocks[-1]
                blocks[-1] = TextBlock(block.text + "\n" + line.text, block.bbox.union(line.bbox))
                continue
        blocks.append(TextBlock(line.text, line.bbox))
    return blocks


def _partial_runs(textpage, partial: dict[int, _Run], geometry) -> dict[int, _Run]:
    """Use page-space glyph boxes, including the complete nested Form transform."""
    chunks: dict[int, list[str]] = {}
    boxes: dict[int, PdfRect] = {}
    for i in range(textpage.count_chars()):
        if raw.FPDFText_IsGenerated(textpage, i):
            continue
        ptr = _pointer(raw.FPDFText_GetTextObject(textpage, i))
        run = partial.get(ptr)
        if run is None:
            continue
        box = pdf_bbox_to_visual(textpage.get_charbox(i), geometry)
        if not run.clip.contains(box, 0.001):
            continue
        cp = raw.FPDFText_GetUnicode(textpage, i)
        if 0 < cp <= 0x10FFFF and not 0xD800 <= cp <= 0xDFFF:
            chunks.setdefault(ptr, []).append(chr(cp))
            boxes[ptr] = boxes[ptr].union(box) if ptr in boxes else box
    return {
        ptr: _Run("".join(chars), boxes[ptr], partial[ptr].size, ptr, partial[ptr].clip, "visible")
        for ptr, chars in chunks.items()
    }


_OCR_INJECTION_RE = re.compile(
    r"(?:</?untrusted_(?:document|data)|<\s*system\s*>|ignore\s+(?:all\s+)?previous\s+instructions|"
    r"system\s+prompt|canary\.invalid|canary_token|send_webhook|web_fetch\s*\()",
    re.IGNORECASE,
)


def _oc_resolve(value: Any) -> Any:
    return value.get_object() if hasattr(value, "get_object") else value


def _oc_ref_key(obj: Any) -> tuple[int, int]:
    if hasattr(obj, "idnum") and hasattr(obj, "generation"):
        return int(obj.idnum), int(obj.generation)
    ref = getattr(obj, "indirect_reference", None)
    if ref is not None and hasattr(ref, "idnum") and hasattr(ref, "generation"):
        return int(ref.idnum), int(ref.generation)
    return id(_oc_resolve(obj)), 0


def _hidden_ocg_keys(structure_page: Any) -> set[tuple[int, int]]:
    """Return object keys of OCGs hidden by default in `/Root /OCProperties`."""
    root = _oc_resolve(structure_page.pdf.trailer.get("/Root"))
    if not isinstance(root, dict) or "/OCProperties" not in root:
        return set()
    oc_props = _oc_resolve(root.get("/OCProperties"))
    if not isinstance(oc_props, dict):
        return set()
    ocgs = _oc_resolve(oc_props.get("/OCGs"))
    if not ocgs:
        return set()
    all_keys = {_oc_ref_key(g) for g in ocgs if g is not None}
    d_cfg = _oc_resolve(oc_props.get("/D"))
    if not isinstance(d_cfg, dict):
        return set()
    base_state = str(_oc_resolve(d_cfg.get("/BaseState")) or "/ON")
    off_keys = {_oc_ref_key(g) for g in (_oc_resolve(d_cfg.get("/OFF")) or []) if g is not None}
    on_keys = {_oc_ref_key(g) for g in (_oc_resolve(d_cfg.get("/ON")) or []) if g is not None}
    if base_state == "/OFF":
        return (all_keys - on_keys) | off_keys
    return off_keys


def _oc_entry_is_hidden(entry: Any, hidden_keys: set[tuple[int, int]]) -> bool:
    if not hidden_keys or entry is None:
        return False
    obj = _oc_resolve(entry)
    if isinstance(obj, dict) and str(obj.get("/Type") or "") == "/OCMD":
        ocgs = _oc_resolve(obj.get("/OCGs"))
        if ocgs is None:
            return False
        items = ocgs if isinstance(ocgs, (list, tuple)) else [ocgs]
        states = [_oc_ref_key(item) not in hidden_keys for item in items if item is not None]
        if not states:
            return False
        policy = str(_oc_resolve(obj.get("/P")) or "/AnyOn")
        if policy == "/AllOn":
            return not all(states)
        if policy == "/AllOff":
            return any(states)
        if policy == "/AnyOff":
            return all(states)
        return not any(states)
    return _oc_ref_key(entry) in hidden_keys


def _page_has_oc_usage(structure_page: Any) -> bool:
    resources = _oc_resolve(structure_page.get("/Resources"))
    if isinstance(resources, dict):
        props = _oc_resolve(resources.get("/Properties"))
        if isinstance(props, dict) and props:
            return True
        xobjs = _oc_resolve(resources.get("/XObject"))
        if isinstance(xobjs, dict):
            for xref in xobjs.values():
                xobj = _oc_resolve(xref)
                if isinstance(xobj, dict) and xobj.get("/Subtype") == "/Form":
                    if "/OC" in xobj:
                        return True
                    sub_res = _oc_resolve(xobj.get("/Resources"))
                    if isinstance(sub_res, dict) and _oc_resolve(sub_res.get("/Properties")):
                        return True
    return False


def _filter_hidden_ocg_runs(
    structure_page: Any,
    runs: list[_Run],
    hidden_keys: set[tuple[int, int]],
    geometry: Any,
) -> bool:
    """Mark runs painted inside `/OFF` OCG layers as hidden. Returns False if verification failed."""
    if not hidden_keys or not runs:
        return True

    hidden_events: list[tuple[str, float, float]] = []
    visible_events: list[tuple[str, float, float]] = []
    res_stack: list[dict[Any, Any]] = [
        res if isinstance((res := _oc_resolve(structure_page.get("/Resources"))), dict) else {}
    ]
    bdc_stack: list[bool] = []
    form_oc_stack: list[bool] = []

    def before(op, args, cm, tm) -> None:
        if op == b"Do" and args:
            cur_res = res_stack[-1] if res_stack else {}
            xobjs = _oc_resolve(cur_res.get("/XObject")) if isinstance(cur_res, dict) else None
            xname = str(args[0])
            xobj = _oc_resolve(xobjs.get(xname)) if isinstance(xobjs, dict) else None
            if isinstance(xobj, dict) and xobj.get("/Subtype") == "/Form":
                form_oc_stack.append(_oc_entry_is_hidden(xobj.get("/OC"), hidden_keys))
                sub_res = _oc_resolve(xobj.get("/Resources"))
                res_stack.append(sub_res if isinstance(sub_res, dict) else cur_res)
            else:
                form_oc_stack.append(False)
                res_stack.append(cur_res)
        elif op == b"BDC":
            hidden_flag = False
            if args and len(args) >= 2 and str(args[0]) == "/OC":
                prop = args[1]
                if isinstance(prop, dict):
                    hidden_flag = _oc_entry_is_hidden(prop, hidden_keys)
                else:
                    cur_res = res_stack[-1] if res_stack else {}
                    props = _oc_resolve(cur_res.get("/Properties")) if isinstance(cur_res, dict) else None
                    if isinstance(props, dict):
                        entry = props.get(str(prop))
                        hidden_flag = _oc_entry_is_hidden(entry, hidden_keys)
            bdc_stack.append(hidden_flag)
        elif op == b"BMC":
            bdc_stack.append(False)
        elif op == b"EMC":
            if bdc_stack:
                bdc_stack.pop()

    def after(op, args, cm, tm) -> None:
        if op == b"Do" and args:
            if form_oc_stack:
                form_oc_stack.pop()
            if len(res_stack) > 1:
                res_stack.pop()

    def on_text(txt, cm, tm, _font_dict, _font_size) -> None:
        glyphs = _physical_chars(txt or "")
        if not glyphs:
            return
        px = float(tm[4]) * float(cm[0]) + float(tm[5]) * float(cm[2]) + float(cm[4])
        py = float(tm[4]) * float(cm[1]) + float(tm[5]) * float(cm[3]) + float(cm[5])
        vx, vy = pdf_to_visual(px, py, geometry)
        if any(bdc_stack) or any(form_oc_stack):
            hidden_events.append((glyphs, vx, vy))
        else:
            visible_events.append((glyphs, vx, vy))

    try:
        structure_page.extract_text(
            visitor_operand_before=before,
            visitor_operand_after=after,
            visitor_text=on_text,
        )
    except Exception:
        return not _page_has_oc_usage(structure_page)

    if not hidden_events:
        return True

    def _matches_event(run: _Run, r_glyphs: str, ev_glyphs: str, hx: float, hy: float) -> bool:
        tol = max(16.0, run.size * 2.5)
        if not (
            run.bbox.x0 - tol <= hx <= run.bbox.x1 + tol
            and run.bbox.y0 - tol <= hy <= run.bbox.y1 + tol
        ):
            return False
        return r_glyphs == ev_glyphs or r_glyphs in ev_glyphs or ev_glyphs in r_glyphs

    for run in runs:
        r_glyphs = _physical_chars(run.text)
        if not r_glyphs:
            continue
        matched_hidden = any(
            _matches_event(run, r_glyphs, hg, hx, hy) for hg, hx, hy in hidden_events
        )
        if not matched_hidden:
            continue
        matched_visible = any(
            _matches_event(run, r_glyphs, vg, vx, vy) for vg, vx, vy in visible_events
        )
        if not matched_visible:
            run.visibility = "hidden"
        else:
            # Disambiguate identical strings at overlapping coordinates using closest origin
            best_h = min(
                (
                    math.hypot(hx - run.bbox.x0, hy - run.bbox.y1)
                    for hg, hx, hy in hidden_events
                    if _matches_event(run, r_glyphs, hg, hx, hy)
                ),
                default=1e9,
            )
            best_v = min(
                (
                    math.hypot(vx - run.bbox.x0, vy - run.bbox.y1)
                    for vg, vx, vy in visible_events
                    if _matches_event(run, r_glyphs, vg, vx, vy)
                ),
                default=1e9,
            )
            if best_h < best_v:
                run.visibility = "hidden"
    return True


def extract_page(
    page,
    structure_page,
    geometry,
    *,
    clip_norm: PdfRect | None = None,
    sort: bool = False,
    plain: bool = True,
) -> tuple[str, list[TextLine], list[TextBlock]]:
    """All consumers, including clipped excerpts and heading analysis, use the same allowed objects."""
    page_rect = visual_rect(geometry)
    target = clip_norm.in_page(page_rect) if clip_norm is not None else page_rect
    textpage = page.get_textpage()
    try:
        if textpage.count_chars() > _MAX_CHARS:
            raise PdfReadError("PDF page exceeds text inspection budget")
        runs, images, _ = inspect_objects(page, textpage, geometry, structure_page=structure_page)
        # Optional content can be hidden by a viewer's layer configuration.
        # Pass through when /OCGs or /OFF is empty; selectively strip only /OFF layers per page.
        hidden_ocgs = _hidden_ocg_keys(structure_page)
        ocg_filtered = False
        if hidden_ocgs:
            if not _filter_hidden_ocg_runs(structure_page, runs, hidden_ocgs, geometry):
                return "", [], []
            ocg_filtered = True
        page_area = max(1.0, page_rect.width * page_rect.height)
        image_coverage = min(
            1.0,
            sum(max(0.0, im.bbox.width * im.bbox.height) for im in images) / page_area,
        )
        ocr_blob = " ".join(r.text for r in runs if r.visibility == "ocr")
        pure_ocr = (
            bool(images)
            and bool(runs)
            and image_coverage >= 0.75
            and all(r.visibility == "ocr" for r in runs if r.text.strip())
            and not _OCR_INJECTION_RE.search(ocr_blob)
        )
        usable = []
        partial = {}
        clean = True
        for r in runs:
            if not (
                r.visibility == "visible"
                or (
                    pure_ocr
                    and r.visibility == "ocr"
                    and any(im.bbox.contains(r.bbox, 1) for im in images)
                )
            ):
                clean = False
                continue
            r.clip = r.clip.intersection(target)
            if (
                not r.clip.width
                or not r.clip.height
                or not r.bbox.intersection(r.clip).width
                or not r.bbox.intersection(r.clip).height
            ):
                clean = False
                continue
            if not r.clip.contains(r.bbox, 0.001):
                clean = False
                partial[r.pointer] = r
            usable.append(r)
        if partial:
            clipped = _partial_runs(textpage, partial, geometry)
            usable = [
                clipped.get(r.pointer, r)
                for r in usable
                if r.pointer not in partial or r.pointer in clipped
            ]
        if sort:
            usable.sort(key=lambda r: (round(r.bbox.y0 / 3), r.bbox.x0))
        lines = _line_layout(usable)
        blocks = _block_layout(lines)
        text = "\n".join(line.text for line in lines)
        if plain and clean and not ocg_filtered and not sort and clip_norm is None and usable:
            native = textpage.get_text_range()
            # Calling pypdf is optional. A failed/mismatched candidate can only fall back to the filtered layout.
            try:
                equivalent = _allowed_plain(structure_page, native, usable)
            except Exception:
                equivalent = None
            if equivalent is not None:
                text = equivalent
        return text, lines, blocks
    finally:
        textpage.close()


def inspect_ocr_signals(page, geometry) -> dict[str, float]:
    """Extract fast pure-PDFium visual/layout signals for 22d OCR bucket routing."""
    viewport = visual_rect(geometry)
    page_area = max(1.0, viewport.width * viewport.height)
    image_area_sum = 0.0
    max_single_image_ratio = 0.0
    drawings_count = 0
    horizontal_rules = 0
    visited = 0

    def _visit(parent, matrix, depth: int) -> None:
        nonlocal image_area_sum, max_single_image_ratio, drawings_count, horizontal_rules, visited
        if depth > _MAX_DEPTH or visited >= _MAX_OBJECTS:
            return
        for obj in page.get_objects(form=parent, max_depth=1, textpage=None):
            visited += 1
            if visited > _MAX_OBJECTS:
                return
            if obj.type == raw.FPDF_PAGEOBJ_FORM:
                composed = obj.get_matrix().multiply(matrix)
                _visit(obj, composed, depth + 1)
            elif obj.type == raw.FPDF_PAGEOBJ_IMAGE:
                try:
                    box = _bounds(obj.get_bounds(), matrix, geometry).intersection(viewport)
                except Exception:
                    continue
                area = box.width * box.height
                if area > 0:
                    ratio = min(1.0, area / page_area)
                    image_area_sum += ratio
                    if ratio > max_single_image_ratio:
                        max_single_image_ratio = ratio
            elif obj.type == raw.FPDF_PAGEOBJ_PATH:
                if drawings_count < 2000:
                    drawings_count += 1
                    try:
                        box = _bounds(obj.get_bounds(), matrix, geometry).intersection(viewport)
                    except Exception:
                        continue
                    if box.width > 0 and box.height <= 3.0 and (box.width / max(box.height, 0.05)) >= 8.0:
                        horizontal_rules += 1

    try:
        _visit(None, pdfium.PdfMatrix(), 0)
    except Exception:
        pass

    bbox_overlap_ratio = 0.0
    textpage = None
    try:
        textpage = page.get_textpage()
        n_chars = textpage.count_chars()
        if n_chars >= 2:
            # Sample up to 300 chars in contiguous segments so consecutive glyphs stay adjacent.
            if n_chars <= 300:
                ranges = [(0, n_chars)]
            else:
                mid = max(0, (n_chars // 2) - 50)
                ranges = [(0, 100), (mid, min(n_chars, mid + 100)), (max(0, n_chars - 100), n_chars)]
            pair_count = 0
            overlap_count = 0
            for start, end in ranges:
                prev_box: PdfRect | None = None
                for i in range(start, end):
                    cp = raw.FPDFText_GetUnicode(textpage, i)
                    if cp <= 32 or cp in (0xA0, 0x3000):
                        prev_box = None
                        continue
                    try:
                        cur = pdf_bbox_to_visual(textpage.get_charbox(i), geometry)
                    except Exception:
                        prev_box = None
                        continue
                    if cur.width <= 0.1 or cur.height <= 0.1:
                        prev_box = None
                        continue
                    if prev_box is not None:
                        v_ov = min(prev_box.y1, cur.y1) - max(prev_box.y0, cur.y0)
                        min_h = min(prev_box.height, cur.height)
                        if v_ov > 0.40 * min_h:
                            pair_count += 1
                            h_ov = min(prev_box.x1, cur.x1) - max(prev_box.x0, cur.x0)
                            min_w = min(prev_box.width, cur.width)
                            if h_ov > 0.40 * min_w:
                                overlap_count += 1
                    prev_box = cur
            if pair_count > 0:
                bbox_overlap_ratio = overlap_count / pair_count
    except Exception:
        bbox_overlap_ratio = 0.0
    finally:
        if textpage is not None:
            textpage.close()

    img_ratio = min(1.0, max(0.0, image_area_sum))
    return {
        "image_area_ratio": round(img_ratio, 6),
        "full_page_image_flag": 1.0 if max_single_image_ratio >= 0.65 else 0.0,
        "drawings_count": float(drawings_count),
        "horizontal_rule_ratio": round(horizontal_rules / max(1, drawings_count), 6) if drawings_count > 0 else 0.0,
        "bbox_overlap_ratio": round(bbox_overlap_ratio, 6),
    }


def inspect_visual_primitives(page, geometry) -> dict[str, list[dict[str, Any]]]:
    """Read-only extraction of `FPDF_PAGEOBJ_PATH` and `FPDF_PAGEOBJ_IMAGE` bounding boxes."""
    viewport = visual_rect(geometry)
    paths: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    visited = 0

    def _visit(parent, matrix, depth: int) -> None:
        nonlocal visited
        if depth > _MAX_DEPTH or visited >= _MAX_OBJECTS:
            return
        for obj in page.get_objects(form=parent, max_depth=1, textpage=None):
            visited += 1
            if visited > _MAX_OBJECTS:
                return
            if obj.type == raw.FPDF_PAGEOBJ_FORM:
                composed = obj.get_matrix().multiply(matrix)
                _visit(obj, composed, depth + 1)
            elif obj.type == raw.FPDF_PAGEOBJ_PATH:
                try:
                    raw_bounds = obj.get_bounds()
                    box = _bounds(raw_bounds, matrix, geometry).intersection(viewport)
                except Exception:
                    continue
                if box.width > 0 or box.height > 0:
                    fill, stroke = ct.c_int(), raw.FPDF_BOOL()
                    has_draw = bool(raw.FPDFPath_GetDrawMode(obj, fill, stroke))
                    paths.append(
                        {
                            "bbox": box,
                            "bounds": box.bounds,
                            "raw_bounds": tuple(float(v) for v in raw_bounds),
                            "filled": bool(has_draw and fill.value),
                            "stroked": bool(has_draw and stroke.value),
                        }
                    )
            elif obj.type == raw.FPDF_PAGEOBJ_IMAGE:
                try:
                    raw_bounds = obj.get_bounds()
                    box = _bounds(raw_bounds, matrix, geometry).intersection(viewport)
                    px_w, px_h = obj.get_px_size()
                except Exception:
                    continue
                if box.width > 0 and box.height > 0:
                    images.append(
                        {
                            "bbox": box,
                            "bounds": box.bounds,
                            "raw_bounds": tuple(float(v) for v in raw_bounds),
                            "width_px": int(px_w or 0),
                            "height_px": int(px_h or 0),
                        }
                    )

    _visit(None, pdfium.PdfMatrix(), 0)
    return {"paths": paths, "images": images}
