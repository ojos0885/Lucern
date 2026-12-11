"""Structural PDF metadata shared by the reader and export implementations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .types import PdfRect


@dataclass(frozen=True, slots=True)
class PageGeometry:
    media_box: tuple[float, float, float, float]
    crop_box: tuple[float, float, float, float]
    rotation: int
    user_unit: float
    has_annotations: bool


@dataclass(frozen=True, slots=True)
class PdfImageRef:
    xref: int
    generation: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class ExtractedPdfImage:
    xref: int
    width: int
    height: int
    ext: str
    data: bytes


@dataclass(frozen=True, slots=True)
class PdfAnnotationSpec:
    kind: Literal["highlight", "underline", "note"]
    rects_norm: tuple[PdfRect, ...]
    color_rgb: tuple[float, float, float]
    note_text: str = ""
