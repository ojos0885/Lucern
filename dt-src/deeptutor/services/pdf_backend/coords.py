"""Map PDF user space to the rotated, cropped top-left viewport used by readers."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from .types import PdfReadError, PdfRect

if TYPE_CHECKING:
    from .structure_types import PageGeometry


def _box(geometry: PageGeometry) -> tuple[float, float, float, float]:
    ml, mb, mr, mt = geometry.media_box
    cl, cb, cr, ct = geometry.crop_box
    left, bottom, right, top = max(ml, cl), max(mb, cb), min(mr, cr), min(mt, ct)
    if not all(math.isfinite(v) for v in (left, bottom, right, top, geometry.user_unit)) or not (
        right > left
        and top > bottom
        and geometry.user_unit > 0
        and geometry.rotation in (0, 90, 180, 270)
    ):
        raise PdfReadError("Invalid PDF viewport")
    return left, bottom, right, top


def visual_rect(geometry: PageGeometry) -> PdfRect:
    left, bottom, right, top = _box(geometry)
    w, h = (right - left) * geometry.user_unit, (top - bottom) * geometry.user_unit
    return PdfRect(0, 0, h, w) if geometry.rotation in (90, 270) else PdfRect(0, 0, w, h)


def pdf_to_visual(x: float, y: float, geometry: PageGeometry) -> tuple[float, float]:
    left, bottom, right, top = _box(geometry)
    u, v = {
        0: (x - left, top - y),
        90: (y - bottom, x - left),
        180: (right - x, y - bottom),
        270: (top - y, right - x),
    }[geometry.rotation]
    return u * geometry.user_unit, v * geometry.user_unit


def visual_norm_to_pdf(x: float, y: float, geometry: PageGeometry) -> tuple[float, float]:
    left, bottom, right, top = _box(geometry)
    w, h = right - left, top - bottom
    return {
        0: (left + x * w, top - y * h),
        90: (left + y * w, bottom + x * h),
        180: (right - x * w, bottom + y * h),
        270: (right - y * w, top - x * h),
    }[geometry.rotation]


def pdf_bbox_to_visual(box: tuple[float, float, float, float], geometry: PageGeometry) -> PdfRect:
    x0, y0 = pdf_to_visual(box[0], box[1], geometry)
    x1, y1 = pdf_to_visual(box[2], box[3], geometry)
    return PdfRect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def unrotated_norm_to_visual_rect(rect: PdfRect, rotation: int) -> PdfRect:
    """Rotate a normalized top-left rectangle clockwise to the target viewport."""
    x, y, right, bottom = rect.bounds
    return {
        0: rect,
        90: PdfRect(1 - bottom, x, 1 - y, right),
        180: PdfRect(1 - right, 1 - bottom, 1 - x, 1 - y),
        270: PdfRect(y, 1 - right, bottom, 1 - x),
    }[rotation % 360]
