"""Prove an isolated Form behaves as ordinary opaque text on a simple page."""

from __future__ import annotations

import math
import zlib

from pypdf.generic import BooleanObject, ContentStream, DecodedStreamObject

_MAX_BYTES = 128 * 1024
_IDENTITY = (1, 0, 0, 1, 0, 0)


def _ops(obj, reader):
    """Parse just the small unfiltered/Flate content programs this proof understands."""
    obj = obj.get_object()
    if isinstance(obj, list) and len(obj) == 1:
        obj = obj[0].get_object()
    data = obj._data
    if len(data) > _MAX_BYTES or obj.get("/DecodeParms") is not None:
        raise ValueError
    if obj.get("/Filter") == "/FlateDecode":
        decoder = zlib.decompressobj()
        data = decoder.decompress(data, _MAX_BYTES + 1)
        if not decoder.eof or decoder.unused_data or len(data) > _MAX_BYTES:
            raise ValueError
    elif obj.get("/Filter") is not None:
        raise ValueError
    stream = DecodedStreamObject()
    stream.set_data(data)
    ops = ContentStream(stream, reader).operations
    if len(ops) > 10000:
        raise ValueError
    return ops


def _opaque_states(resources):
    states = resources["/ExtGState"] if "/ExtGState" in resources else {}
    for state in states.values():
        state = state.get_object()
        if set(state) - {"/Type", "/ca", "/CA", "/BM", "/SMask"}:
            return False
        if (
            state.get("/ca", 1) != 1
            or state.get("/CA", 1) != 1
            or state.get("/BM", "/Normal") != "/Normal"
            or state.get("/SMask", "/None") != "/None"
        ):
            return False
    return True


def _rect(values):
    coords = tuple(float(x) for x in values)
    if len(coords) != 4 or not all(math.isfinite(x) for x in coords):
        raise ValueError
    return coords


def _axis_matrix(values):
    a, b, c, d, x, y = map(float, values)
    if not all(math.isfinite(v) for v in (a, b, c, d, x, y)):
        raise ValueError
    if not (a and d and b == c == 0 or b and c and a == d == 0):
        raise ValueError
    return a, b, c, d, x, y


def _compose(outer, inner):
    a, b, c, d, e, f = outer
    A, B, C, D, E, F = inner
    return _axis_matrix(
        (
            a * A + c * B,
            b * A + d * B,
            a * C + c * D,
            b * C + d * D,
            a * E + c * F + e,
            b * E + d * F + f,
        )
    )


def _page_box(matrix, rect):
    a, b, c, d, e, f = matrix
    x, y, r, t = _rect(rect)
    X, Y = a * x + c * y + e, b * x + d * y + f
    R, T = a * r + c * t + e, b * r + d * t + f
    return min(X, R), min(Y, T), max(X, R), max(Y, T)


def _form_is_plain(form, reader):
    group = form["/Group"]
    isolated, knockout = group.get("/I"), group.get("/K", BooleanObject(False))
    if (
        group.get("/S") != "/Transparency"
        or not isinstance(isolated, BooleanObject)
        or not isolated.value
        or not isinstance(knockout, BooleanObject)
        or knockout.value
        or set(group) - {"/Type", "/S", "/I", "/K"}
    ):
        return False
    if (
        form.get("/Subtype") != "/Form"
        or form.get("/FormType", 1) != 1
        or set(form)
        - {
            "/Type",
            "/Subtype",
            "/FormType",
            "/Resources",
            "/BBox",
            "/Group",
            "/Filter",
            "/Length",
            "/Matrix",
        }
        or tuple(form.get("/Matrix", _IDENTITY)) != _IDENTITY
    ):
        return False
    resources = form["/Resources"]
    if set(resources) - {"/ProcSet", "/Font", "/ExtGState"} or not _opaque_states(resources):
        return False
    fonts = resources["/Font"]
    for ref in fonts.values():
        font = ref.get_object()
        if font.get("/Subtype") not in ("/Type0", "/Type1", "/TrueType"):
            return False
        if font.get("/Subtype") == "/Type0" and any(
            child.get_object().get("/Subtype") not in ("/CIDFontType0", "/CIDFontType2")
            for child in font["/DescendantFonts"]
        ):
            return False
    stack, painting_text, saw_text, rectangle = 0, False, False, False
    for args, operator in _ops(form, reader):
        if rectangle and operator != b"f":
            return False
        if operator == b"q" and not painting_text:
            stack += 1
        elif operator == b"Q" and not painting_text and stack:
            stack -= 1
        elif operator == b"cm" and not painting_text:
            _axis_matrix(args)
        elif operator == b"gs" and args[0] in resources.get("/ExtGState", {}):
            pass
        elif operator in {b"rg", b"RG", b"g", b"G"}:
            pass
        elif operator == b"re" and not saw_text:
            _rect(args)
            rectangle = True
        elif operator == b"f" and rectangle:
            rectangle = False
        elif operator == b"BT" and not painting_text:
            painting_text = saw_text = True
        elif operator == b"ET" and painting_text:
            painting_text = False
        elif painting_text and operator == b"Tf" and args[0] in fonts:
            pass
        elif painting_text and operator in {b"Tm", b"Td", b"Tj", b"TJ"}:
            pass
        else:
            return False
    return saw_text and not (rectangle or painting_text or stack)


def plain_form_page_bounds(page):
    """Return raw page-space Form bounds, or None when composition is not proven."""
    try:
        if "/Group" in page or "/OCProperties" in page.pdf.trailer["/Root"]:
            return None
        resources = page["/Resources"]
        if set(resources) - {"/ProcSet", "/XObject", "/ExtGState"} or not _opaque_states(resources):
            return None
        objects = resources["/XObject"]
        if len(objects) != 1:
            return None
        ops = iter(_ops(page["/Contents"], page.pdf))
        stack, clips, matrix, bounds = [], (), _IDENTITY, None
        for args, operator in ops:
            if operator == b"q":
                stack.append((matrix, clips))
            elif operator == b"Q" and stack:
                matrix, clips = stack.pop()
            elif operator == b"cm":
                matrix = _compose(matrix, _axis_matrix(args))
            elif operator == b"re":
                x, y, w, h = _rect(args)
                if next(ops)[1] not in (b"W", b"W*") or next(ops)[1] != b"n":
                    return None
                clips += (_page_box(matrix, (x, y, x + w, y + h)),)
            elif operator in (b"rg", b"RG", b"g", b"G"):
                pass
            elif operator == b"gs" and args[0] in resources.get("/ExtGState", {}):
                pass
            elif operator == b"Do" and bounds is None:
                form = objects[args[0]]
                if not _form_is_plain(form, page.pdf):
                    return None
                bounds = _page_box(matrix, form["/BBox"])
                form_left, form_bottom, form_right, form_top = bounds
                if (
                    not form_left < form_right
                    or not form_bottom < form_top
                    or not all(
                        left <= form_left
                        and bottom <= form_bottom
                        and right >= form_right
                        and top >= form_top
                        for left, bottom, right, top in clips
                    )
                ):
                    return None
            else:
                return None
        return None if stack else bounds
    except Exception:
        # Unsupported/malformed PDF structures retain the normal closed Form rule.
        return None
