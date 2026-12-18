"""Embedded-image extraction for Office documents and PDFs.

Text extraction everywhere in DeepTutor is text-only by design, which silently
drops the pictures inside DOCX/PPTX/PDF attachments: the reader never sees
them and neither does the model. This module is the shared fix — bytes in,
embedded raster images out, plus the *marker strings* that let the plain-text
extraction record where each image belonged in the reading order.

Two consumers:
  * ``utils.document_extractor`` — chat attachments (and the KB/reading text
    paths that share its parsers) append the markers to the extracted text and
    emit the images as image-type attachment records so the existing
    multimodal injection pipeline forwards them to vision-capable models.
  * ``reading.extract`` — maps markers to section locators so the reader pane
    can display each image next to the section that contains it.

Markers use a fixed, greppable format (``[图片 3: image-03.png]``) so both
consumers and the model itself can tie an image back to its position without
any side-channel. Numbering is 1-based and document-wide, matching the
``name`` given to each :class:`EmbeddedImage`.

Vector formats (EMF/WMF) and other formats vision models cannot consume are
counted in the returned :class:`ImageCollection` and never emitted, but the
text keeps an unnumbered note so their existence is not silently erased.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import logging
from pathlib import Path
import posixpath
import re
from typing import Any
import zipfile

from deeptutor.utils.latex.omml_reader import omml_to_text

logger = logging.getLogger(__name__)

# Office Open XML math namespace used while walking DOCX paragraphs. Keeping
# the namespace separate from the local tag name is essential: both ordinary
# Word runs and Office Math runs use a ``t`` leaf, but only the latter carries
# structural meaning that must be rendered by its parents.
MATH_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"

# ---------------------------------------------------------------------------
# Budgets. Defaults serve the chat-attachment path; the reading-area ingest
# passes looser per-document caps because images are stored on disk there and
# never inflated into a single LLM request.
# ---------------------------------------------------------------------------
MAX_IMAGES_PER_DOC = 12
MAX_TOTAL_IMAGE_BYTES_PER_DOC = 12 * 1024 * 1024
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MIN_IMAGE_BYTES = 1_200  # below this it is a bullet point or a divider, not a figure

#: Long-edge bound for an image that will be base64-inlined into one provider
#: request. Byte budgets alone do not bound what a *page-sized* raster costs:
#: a scanned A4 page arrives at ~2900x4032 (~600 KB), so seven of them are
#: ~4.2 MB of body and ~5.6 MB encoded, while a vision model is served a raster
#: scaled toward ~1.5k on the long edge anyway. Bounding the long edge keeps the
#: detail a model can actually read and drops the rest. The reading-area ingest
#: is exempt (``max_inline_edge=0``) because those bytes are written to disk for
#: the reader pane and never inflated into a request.
#:
#: The number is deliberately looser than ``PAGE_RENDER_DPI`` (110 dpi, ~1286 px
#: on A4, ~132 KB/page), which the reading viewport already uses for its
#: whole-page fallback raster: a harvested scan is the only channel carrying a
#: page's content, so it keeps more resolution than a supplementary render.
MAX_INLINE_IMAGE_EDGE = 1600

#: Matches ``PAGE_RENDER_DPI``'s jpg_quality so a fitted raster is encoded the
#: same way the reading render already is.
INLINE_IMAGE_JPEG_QUALITY = 82

#: Fitting decodes pixels, so refuse images past this many pixels before Pillow
#: allocates for them. Mirrors ``MAX_IMAGE_PIXELS`` in
#: ``services/rag/visual_assets`` (kept as a literal so this utils module stays
#: free of a services import). Oversized candidates are left untouched and fall
#: through to the existing byte budgets.
MAX_INLINE_FIT_PIXELS = 30_000_000


def reading_image_budget() -> ImageBudget:
    """Looser per-document caps for the reading-area ingest path.

    The reading store keeps the image bytes on disk, and a single chat turn
    inflates only the *current page's* images into the request, so the caps
    split in two directions: the document-wide caps can be far looser than the
    chat-attachment defaults, while the per-page cap is tightened to what one
    request can carry. ``max_images_per_page=4`` mirrors
    ``READING_VIEWPORT_MAX_IMAGES`` in ``services/session/_turn_runtime_shared``
    (kept as a literal so this utils module stays free of a services import).

    ``max_inline_edge=0`` keeps source resolution: these bytes are stored for
    the reader pane to display, not inlined into a request.
    """
    return ImageBudget(
        max_images=120,
        max_total_bytes=60 * 1024 * 1024,
        max_images_per_page=4,
        max_inline_edge=0,
    )


# Raster formats vision models and the browser can both consume. Everything
# else (EMF/WMF vector, TIFF, SVG, …) is skipped with a note.
SUPPORTED_IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
)

_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


@dataclass(frozen=True, slots=True)
class EmbeddedImage:
    """One extracted raster image. ``name`` is unique within a document."""

    name: str
    mime_type: str
    data: bytes


@dataclass
class ImageBudget:
    """Running caps and skip counters while collecting one document's images.

    Mutable by design: the walk functions thread one instance through the
    whole document and read the counters afterwards.
    """

    max_images: int = MAX_IMAGES_PER_DOC
    max_total_bytes: int = MAX_TOTAL_IMAGE_BYTES_PER_DOC
    max_image_bytes: int = MAX_IMAGE_BYTES
    min_image_bytes: int = MIN_IMAGE_BYTES
    # 0 = unlimited. Only the per-page walkers (PDF) enforce this; it keeps one
    # page from monopolising the document budget when a single request can only
    # carry a handful of images.
    max_images_per_page: int = 0
    # 0 = keep the source resolution. Non-zero fits every admitted raster within
    # this long-edge bound, for budgets whose images are inlined into one
    # request. See ``MAX_INLINE_IMAGE_EDGE``.
    max_inline_edge: int = MAX_INLINE_IMAGE_EDGE
    count: int = 0
    total_bytes: int = 0
    skipped_vector: int = 0
    skipped_other: int = 0
    skipped_budget: int = 0
    skipped_page_budget: int = 0

    def register_vector_skip(self) -> None:
        self.skipped_vector += 1

    def register_other_skip(self) -> None:
        self.skipped_other += 1

    def try_admit(self, ext: str, data: bytes) -> EmbeddedImage | None:
        """Admit one candidate image, applying every budget. ``None`` = skip.

        The candidate is fitted to ``max_inline_edge`` first, so the byte
        budgets below weigh what will actually ship, and a page-sized raster no
        provider would read at source size still qualifies.
        """
        ext, data = fit_inline_image(ext, data, max_edge=self.max_inline_edge)
        if len(data) < self.min_image_bytes or len(data) > self.max_image_bytes:
            self.skipped_budget += 1
            return None
        if self.count >= self.max_images or self.total_bytes + len(data) > self.max_total_bytes:
            self.skipped_budget += 1
            return None
        self.count += 1
        self.total_bytes += len(data)
        return EmbeddedImage(
            name=f"image-{self.count:02d}{ext}",
            mime_type=_MIME_BY_EXT.get(ext, "application/octet-stream"),
            data=data,
        )


@dataclass(frozen=True, slots=True)
class ImageCollection:
    """Images from one document plus how many were left behind."""

    images: tuple[EmbeddedImage, ...] = ()
    skipped_vector: int = 0
    skipped_other: int = 0
    skipped_budget: int = 0
    skipped_page_budget: int = 0

    def summary_note(self) -> str:
        """One-line note for the extracted text describing what was dropped."""
        parts: list[str] = []
        if self.skipped_vector:
            parts.append(
                f"{self.skipped_vector} 张矢量图(EMF/WMF)未提取（若含 MathType 公式，建议另存为 PDF 后上传）"
            )
        if self.skipped_other:
            parts.append(f"{self.skipped_other} 张不支持的图片格式未提取")
        if self.skipped_budget:
            parts.append(f"{self.skipped_budget} 张图片超出数量/大小上限未提取")
        if self.skipped_page_budget:
            parts.append(f"{self.skipped_page_budget} 张超出单页上限未提取")
        if not parts:
            return ""
        return "[" + "，".join(parts) + "]"


@dataclass(frozen=True, slots=True)
class DocxRich:
    """Marker-annotated body paragraphs plus the images they reference."""

    paragraphs: tuple[str, ...] = ()
    collection: ImageCollection = field(default_factory=ImageCollection)


@dataclass(frozen=True, slots=True)
class PptxRich:
    """Per-slide text with image markers, plus the slide images."""

    slides: tuple[str, ...] = ()
    collection: ImageCollection = field(default_factory=ImageCollection)


@dataclass(frozen=True, slots=True)
class PdfImages:
    """PDF page images with the page each first appeared on."""

    collection: ImageCollection = field(default_factory=ImageCollection)
    page_map: tuple[tuple[int, tuple[int, ...]], ...] = ()  # (page, image indices)


def image_index_from_name(name: str) -> int:
    """``image-03.png`` → 3. Marker text and numbering stay in lockstep."""
    stem = posixpath.basename(name).rsplit(".", 1)[0]
    tail = stem.rsplit("-", 1)[-1]
    try:
        return int(tail)
    except ValueError:
        return 0


def build_marker(image: EmbeddedImage) -> str:
    """The canonical in-text marker for one image."""
    return f"[图片 {image_index_from_name(image.name)}: {image.name}]"


_MARKER_PATTERN = re.compile(r"\[图片 (\d+): ([^\]\s]+)\]")


def find_markers(text: str) -> list[tuple[int, str]]:
    """All ``(image_index, image_name)`` markers in *text*, in order."""
    return [(int(m.group(1)), m.group(2)) for m in _MARKER_PATTERN.finditer(text)]


def strip_image_markers(text: str) -> str:
    return _MARKER_PATTERN.sub("", text)


def _local_name(tag: Any) -> str:
    if isinstance(tag, str) and "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag if isinstance(tag, str) else ""


def _namespace(tag: Any) -> str:
    """Return the namespace URI from an ElementTree expanded tag."""
    if isinstance(tag, str) and tag.startswith("{") and "}" in tag:
        return tag[1:].split("}", 1)[0]
    return ""


def _parse_xml(raw: bytes) -> Any:
    from defusedxml import ElementTree as DefusedElementTree

    return DefusedElementTree.fromstring(raw)


def _child_with_local_name(node: Any, name: str) -> Any | None:
    """Return the first direct child whose expanded tag has *name*."""
    return next((child for child in node if _local_name(child.tag) == name), None)


def _attribute_with_local_name(node: Any, name: str) -> str:
    """Read an attribute without coupling the parser to an OOXML prefix."""
    for key, value in node.attrib.items():
        if _local_name(key) == name:
            return str(value)
    return ""


_DOCX_WHITE_COLORS = frozenset(
    {"FFFFFF", "FEFEFE", "FDFDFD", "FCFCFC", "FBFBFB", "FAFAFA", "F9F9F9", "F8F8F8", "F7F7F7", "F6F6F6", "F5F5F5", "F4F4F4", "WHITE"}
)
_DOCX_DARK_HIGHLIGHTS = frozenset(
    {"black", "darkblue", "darkcyan", "darkgreen", "darkmagenta", "darkred", "darkyellow", "darkgray", "blue", "red", "magenta"}
)


def _is_white_or_near_white_hex(cval: str) -> bool:
    """R17-MED-01: Treat pure white and near-white RGB >= 244 (e.g. #FFFFFF, #F7F7F7) as white ink."""
    clean = (cval or "").strip().lstrip("#").upper()
    if not clean or clean in {"AUTO", "NONE"}:
        return False
    if clean in _DOCX_WHITE_COLORS:
        return True
    if len(clean) == 6 and all(c in "0123456789ABCDEF" for c in clean):
        r, g, b = int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16)
        return r >= 244 and g >= 244 and b >= 244
    return False


def _has_dark_docx_shading(node: Any) -> bool:
    """Return True if a DOCX properties node (`rPr`/`pPr`/`tcPr`/`trPr`/`tblPr`) paints a dark fill or highlight."""
    if node is None:
        return False
    shd = _child_with_local_name(node, "shd")
    if shd is not None:
        fill = _attribute_with_local_name(shd, "fill").strip().lstrip("#").upper()
        if fill and fill not in {"AUTO", "NONE", "CLEAR"} and not _is_white_or_near_white_hex(fill):
            if len(fill) == 6 and all(c in "0123456789ABCDEF" for c in fill):
                r, g, b = int(fill[0:2], 16), int(fill[2:4], 16), int(fill[4:6], 16)
                if (0.299 * r + 0.587 * g + 0.114 * b) < 160:
                    return True
    hl = _child_with_local_name(node, "highlight")
    if hl is not None:
        hval = _attribute_with_local_name(hl, "val").strip().lower()
        if hval in _DOCX_DARK_HIGHLIGHTS:
            return True
    return False


def _load_dark_docx_style_ids(zf: zipfile.ZipFile, names: set[str]) -> set[str]:
    """Codex v19 #10: Collect paragraph/table/character styleIds in `word/styles.xml` that define dark fills."""
    dark_ids: set[str] = set()
    if "word/styles.xml" not in names:
        return dark_ids
    try:
        styles_root = _parse_xml(zf.read("word/styles.xml"))
    except Exception:  # noqa: BLE001
        return dark_ids
    for st in styles_root.iter():
        if _local_name(st.tag) != "style":
            continue
        sid = _attribute_with_local_name(st, "styleId").strip()
        if not sid:
            continue
        for pr_tag in ("pPr", "rPr", "tcPr", "tblPr"):
            pr = _child_with_local_name(st, pr_tag)
            if _has_dark_docx_shading(pr):
                dark_ids.add(sid)
                break
    return dark_ids


def _node_inherits_dark_bg(props_node: Any, dark_style_ids: set[str] | None = None) -> bool:
    if props_node is None:
        return False
    if _has_dark_docx_shading(props_node):
        return True
    if dark_style_ids:
        for st_tag in ("pStyle", "tblStyle", "rStyle"):
            st_el = _child_with_local_name(props_node, st_tag)
            if st_el is not None:
                sval = _attribute_with_local_name(st_el, "val").strip()
                if sval in dark_style_ids:
                    return True
    return False


def _is_hidden_docx_run(
    run_node: Any,
    *,
    dark_bg: bool = False,
    dark_style_ids: set[str] | None = None,
) -> bool:
    """BUG-40 + Codex v19 #10 + R17-MED-01: Detect hidden DOCX text runs (vanish/webHidden, <=3pt
    micro-font, or white/near-white ink on unshaded light backgrounds)."""
    rpr = _child_with_local_name(run_node, "rPr")
    if rpr is None:
        return False
    for flag_tag in ("vanish", "webHidden"):
        flag = _child_with_local_name(rpr, flag_tag)
        if flag is not None:
            val = _attribute_with_local_name(flag, "val").strip().lower()
            if val not in {"0", "false", "off"}:
                return True
    # R17-MED-01: MUST use `is None` (never `or`), because empty XML elements evaluate to False!
    sz = _child_with_local_name(rpr, "sz")
    if sz is None:
        sz = _child_with_local_name(rpr, "szCs")
    if sz is not None:
        raw_sz = _attribute_with_local_name(sz, "val").strip()
        try:
            if float(raw_sz) <= 6.0:  # <= 3.0 pt (OOXML measures half-points)
                return True
        except ValueError:
            pass
    color = _child_with_local_name(rpr, "color")
    effective_dark = dark_bg or _node_inherits_dark_bg(rpr, dark_style_ids)
    if color is not None and not effective_dark:
        cval = _attribute_with_local_name(color, "val")
        if _is_white_or_near_white_hex(cval):
            return True
    return False


_SUPERSCRIPT_MAP = str.maketrans("0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾")
_SUBSCRIPT_MAP = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")
_ASCII_SCRIPT_CHARS = frozenset("0123456789+-=()")


def _docx_run_vert_align(run_node: Any) -> str:
    """Return ``superscript`` / ``subscript`` when a Word run sets ``w:vertAlign``."""
    rpr = _child_with_local_name(run_node, "rPr")
    if rpr is None:
        return ""
    va = _child_with_local_name(rpr, "vertAlign")
    if va is None:
        return ""
    val = _attribute_with_local_name(va, "val").strip().lower()
    return val if val in {"superscript", "subscript"} else ""


def _format_docx_vert_align(text: str, align: str) -> str:
    stripped = text.strip()
    if not stripped:
        return text
    lead = text[: len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()) :]
    if all(ch in _ASCII_SCRIPT_CHARS for ch in stripped):
        mapped = stripped.translate(_SUPERSCRIPT_MAP if align == "superscript" else _SUBSCRIPT_MAP)
        return f"{lead}{mapped}{trail}"
    marker = "^" if align == "superscript" else "_"
    return f"{lead}{marker}{{{stripped}}}{trail}"


def _vml_imagedata_rid(node: Any) -> str:
    """Return ``r:id`` (or ``o:relid``) on a VML ``v:imagedata`` element."""
    for key, value in node.attrib.items():
        if value and _local_name(key) in {"id", "relid"}:
            return str(value)
    return ""


def render_docx_text(
    node: Any,
    *,
    _dark_bg: bool = False,
    _dark_style_ids: set[str] | None = None,
) -> str:
    """Render text below one DOCX node without flattening OMML structure, skipping hidden runs
    while inheriting dark shading from table/row/cell/paragraph/style containers."""
    name = _local_name(node.tag)
    namespace = _namespace(node.tag)
    if namespace == MATH_NS:
        return omml_to_text(node)
    if name == "tbl":
        tblpr = _child_with_local_name(node, "tblPr")
        _dark_bg = _dark_bg or _node_inherits_dark_bg(tblpr, _dark_style_ids)
    elif name == "tr":
        trpr = _child_with_local_name(node, "trPr")
        _dark_bg = _dark_bg or _node_inherits_dark_bg(trpr, _dark_style_ids)
    elif name == "tc":
        tcpr = _child_with_local_name(node, "tcPr")
        _dark_bg = _dark_bg or _node_inherits_dark_bg(tcpr, _dark_style_ids)
    elif name == "p":
        ppr = _child_with_local_name(node, "pPr")
        _dark_bg = _dark_bg or _node_inherits_dark_bg(ppr, _dark_style_ids)
    if name == "r":
        if _is_hidden_docx_run(node, dark_bg=_dark_bg, dark_style_ids=_dark_style_ids):
            return ""
        rendered = "".join(
            render_docx_text(child, _dark_bg=_dark_bg, _dark_style_ids=_dark_style_ids)
            for child in node
        )
        align = _docx_run_vert_align(node)
        if align and rendered:
            return _format_docx_vert_align(rendered, align)
        return rendered
    if name == "object":
        has_ole_or_img = any(
            _local_name(el.tag) in {"OLEObject", "imagedata"} for el in node.iter()
        )
        return "[公式/矢量图未解析]" if has_ole_or_img else ""
    if name == "t":
        return node.text or ""
    if name == "tab":
        return "\t"
    if name in {"br", "cr"}:
        return "\n"
    return "".join(
        render_docx_text(child, _dark_bg=_dark_bg, _dark_style_ids=_dark_style_ids)
        for child in node
    )


def fit_inline_image(ext: str, data: bytes, *, max_edge: int) -> tuple[str, bytes]:
    """Fit a raster within ``max_edge`` so one inline request stays affordable.

    Returns the (possibly re-encoded) image and its extension. An image already
    within the bound is returned untouched, byte for byte, so small figures and
    screenshots keep their original format and quality — re-encoding is reserved
    for images that would otherwise carry detail no vision model reads.

    ``max_edge=0`` disables fitting. Every failure — an undecodable candidate, a
    pixel count past :data:`MAX_INLINE_FIT_PIXELS`, a re-encode that would not
    even shrink the payload — returns the original bytes: a transport-size
    optimisation must never be the reason an attachment becomes unreadable.
    """
    if max_edge <= 0 or not data:
        return ext, data
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow ships with the image extras
        return ext, data
    try:
        with Image.open(io.BytesIO(data)) as probe:
            width, height = probe.size
            if max(width, height) <= max_edge or width * height > MAX_INLINE_FIT_PIXELS:
                return ext, data
            probe.load()
            has_alpha = probe.mode in {"RGBA", "LA"} or (
                probe.mode == "P" and "transparency" in probe.info
            )
            if has_alpha:
                # JPEG has no alpha channel. Composite onto white — a page or a
                # slide — rather than letting a transparent figure turn black.
                rgba = probe.convert("RGBA")
                fitted = Image.new("RGB", rgba.size, (255, 255, 255))
                fitted.paste(rgba, mask=rgba.split()[-1])
                rgba.close()
            else:
                fitted = probe.convert("RGB")
    except Exception:
        logger.debug("inline image fit probe failed", exc_info=True)
        return ext, data
    try:
        scale = max_edge / max(width, height)
        target = (max(1, round(width * scale)), max(1, round(height * scale)))
        buffer = io.BytesIO()
        fitted.resize(target, Image.LANCZOS).save(
            buffer, format="JPEG", quality=INLINE_IMAGE_JPEG_QUALITY, optimize=True
        )
        shrunk = buffer.getvalue()
    except Exception:
        logger.debug("inline image fit failed", exc_info=True)
        return ext, data
    finally:
        fitted.close()
    if not shrunk or len(shrunk) >= len(data):
        return ext, data
    return ".jpg", shrunk


def _normalise_ext(ext: str) -> str:
    ext = (ext or "").lower()
    if ext == ".jpeg":
        return ".jpg"
    return ext


# ---------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------


def extract_docx_rich(data: bytes, *, budget: ImageBudget | None = None) -> DocxRich:
    """Walk ``word/document.xml`` once, collecting ordered paragraphs and images.

    Only the main body is mined (header/footer images are decoration). A
    relationship target referenced by several paragraphs is extracted once but
    marked at every position, so repeated/floating figures stay anchored to
    the text around them.
    """
    budget = budget or ImageBudget()
    images: list[EmbeddedImage] = []
    by_target: dict[str, EmbeddedImage] = {}
    attempted: set[str] = set()

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        rel_targets = _office_rels(zf, "word/_rels/document.xml.rels")
        dark_style_ids = _load_dark_docx_style_ids(zf, names)
        root = _parse_xml(zf.read("word/document.xml"))

        paragraphs: list[str] = []

        def _walk_docx(node: Any, dark_bg: bool) -> None:
            tag = _local_name(node.tag)
            next_dark = dark_bg
            if tag == "tbl":
                next_dark = next_dark or _node_inherits_dark_bg(_child_with_local_name(node, "tblPr"), dark_style_ids)
            elif tag == "tr":
                next_dark = next_dark or _node_inherits_dark_bg(_child_with_local_name(node, "trPr"), dark_style_ids)
            elif tag == "tc":
                next_dark = next_dark or _node_inherits_dark_bg(_child_with_local_name(node, "tcPr"), dark_style_ids)
            elif tag == "p":
                p_dark = next_dark or _node_inherits_dark_bg(_child_with_local_name(node, "pPr"), dark_style_ids)
                markers: list[str] = []
                seen_rids: set[str] = set()
                for child in node.iter():
                    cname = _local_name(child.tag)
                    if cname in {"blip", "imagedata"}:
                        rid = _blip_embed_rid(child) if cname == "blip" else _vml_imagedata_rid(child)
                        if not rid or rid in seen_rids:
                            continue
                        seen_rids.add(rid)
                        target = rel_targets.get(rid, "")
                        image = by_target.get(target)
                        if image is None and target not in attempted:
                            attempted.add(target)
                            image = _load_office_image(zf, names, target, budget, images)
                            if image is not None:
                                by_target[target] = image
                        if image is not None:
                            markers.append(build_marker(image))
                paragraph = render_docx_text(
                    node, _dark_bg=p_dark, _dark_style_ids=dark_style_ids
                ).strip()
                if markers:
                    paragraph = (paragraph + "\n" if paragraph else "") + "\n".join(markers)
                if paragraph:
                    paragraphs.append(paragraph)
                return
            for child in node:
                _walk_docx(child, next_dark)

        _walk_docx(root, False)

    return DocxRich(
        paragraphs=tuple(paragraphs),
        collection=_collection_from(budget, images),
    )


def _blip_embed_rid(blip: Any) -> str:
    """The ``r:embed`` relationship id of one ``a:blip`` (external links out)."""
    for key, value in blip.attrib.items():
        if value and _local_name(key) == "embed":
            return str(value)
    return ""


def _office_rels(zf: zipfile.ZipFile, rels_member: str) -> dict[str, str]:
    """rId → normalised archive path for internal media targets."""
    try:
        raw = zf.read(rels_member)
    except KeyError:
        return {}
    try:
        root = _parse_xml(raw)
    except Exception:
        return {}
    base = posixpath.dirname(posixpath.dirname(rels_member))  # …/word/_rels → …/word
    targets: dict[str, str] = {}
    for node in root.iter():
        if _local_name(node.tag) != "Relationship":
            continue
        if (node.get("TargetMode") or "").lower() == "external":
            continue
        rid = node.get("Id") or ""
        target = node.get("Target") or ""
        if rid and target:
            targets[rid] = posixpath.normpath(posixpath.join(base, target))
    return targets


def _load_office_image(
    zf: zipfile.ZipFile,
    names: set[str],
    target: str,
    budget: ImageBudget,
    images: list[EmbeddedImage],
) -> EmbeddedImage | None:
    if not target or target not in names:
        return None
    ext = _normalise_ext(posixpath.splitext(target)[1])
    if ext in {".emf", ".wmf"}:
        budget.register_vector_skip()
        return None
    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        budget.register_other_skip()
        return None
    try:
        data = zf.read(target)
    except (KeyError, zipfile.BadZipFile):
        return None
    image = budget.try_admit(ext, data)
    if image is not None:
        images.append(image)
    return image


def _collection_from(budget: ImageBudget, images: list[EmbeddedImage]) -> ImageCollection:
    return ImageCollection(
        images=tuple(images),
        skipped_vector=budget.skipped_vector,
        skipped_other=budget.skipped_other,
        skipped_budget=budget.skipped_budget,
        skipped_page_budget=budget.skipped_page_budget,
    )


# ---------------------------------------------------------------------------
# PPTX
# ---------------------------------------------------------------------------


def extract_pptx_rich(data: bytes, *, budget: ImageBudget | None = None) -> PptxRich:
    """Slide texts with markers plus pictures, via python-pptx when available.

    python-pptx resolves picture placeholders and grouped shapes cleanly and
    only reports images actually placed on a slide (layout/master decoration
    stays out). The raw-OOXML fallback additionally catches background fills
    when python-pptx is missing or fails.
    """
    try:
        from pptx import Presentation
    except ImportError:
        return _extract_pptx_rich_ooxml(data, budget=budget)

    try:
        prs = Presentation(io.BytesIO(data))
    except Exception:
        return _extract_pptx_rich_ooxml(data, budget=budget)

    budget = budget or ImageBudget()
    images: list[EmbeddedImage] = []
    slides: list[str] = []
    slide_w = int(getattr(prs, "slide_width", 0) or 0)
    slide_h = int(getattr(prs, "slide_height", 0) or 0)
    for slide in prs.slides:
        lines: list[str] = []
        _collect_shape_rich(slide.shapes, lines, budget, images, slide_width=slide_w, slide_height=slide_h)
        notes_text = _extract_pptx_slide_notes(slide)
        if notes_text:
            lines.append(f"[Speaker Notes]\n{notes_text}")
        slides.append("\n".join(line for line in lines if line))

    return PptxRich(slides=tuple(slides), collection=_collection_from(budget, images))


def _extract_pptx_slide_notes(slide: Any) -> str:
    """BUG-18: Safely extract speaker notes from a python-pptx Slide (empty when none exist)."""
    try:
        if not getattr(slide, "has_notes_slide", False):
            return ""
        notes_slide = getattr(slide, "notes_slide", None)
        if notes_slide is None:
            return ""
        text_frame = getattr(notes_slide, "notes_text_frame", None)
        text = (getattr(text_frame, "text", "") or "").strip() if text_frame is not None else ""
        if not text:
            parts: list[str] = []
            for shape in getattr(notes_slide, "shapes", ()) or ():
                if getattr(shape, "is_placeholder", False):
                    ph_type = str(getattr(getattr(shape, "placeholder_format", None), "type", "")).lower()
                    if "slide_number" in ph_type or "header" in ph_type or "footer" in ph_type or "date" in ph_type:
                        continue
                raw = (getattr(shape, "text", "") or "").strip()
                if raw and not raw.isdigit():
                    parts.append(raw)
            text = "\n".join(parts).strip()
        return text
    except Exception:  # noqa: BLE001
        return ""


def _extract_pptx_ooxml_notes(
    zf: zipfile.ZipFile,
    names: set[str],
    rel_targets: dict[str, str],
) -> str:
    """BUG-18: Raw OOXML fallback extracting `ppt/notesSlides/notesSlide*.xml` speaker notes."""
    notes_lines: list[str] = []
    for target in rel_targets.values():
        norm = target.lstrip("/")
        if not (norm.startswith("ppt/notesSlides/") and norm.endswith(".xml") and norm in names):
            continue
        try:
            nroot = _parse_xml(zf.read(norm))
        except Exception:
            continue
        for sp in nroot.iter():
            if _local_name(sp.tag) != "sp":
                continue
            skip_ph = False
            for ph in sp.iter():
                if _local_name(ph.tag) == "ph" and (ph.get("type") or "").lower() in {
                    "sldnum",
                    "hdr",
                    "ftr",
                    "dt",
                }:
                    skip_ph = True
                    break
            if skip_ph:
                continue
            for p_node in sp.iter():
                if _local_name(p_node.tag) != "p":
                    continue
                parts: list[str] = []
                for child in p_node.iter():
                    cname = _local_name(child.tag)
                    if cname == "t" and child.text:
                        parts.append(child.text)
                    elif cname == "tab":
                        parts.append("\t")
                    elif cname in {"br", "cr"}:
                        parts.append("\n")
                para = "".join(parts).strip()
                if para and not para.isdigit():
                    notes_lines.append(para)
    return "\n".join(notes_lines).strip()


def is_pptx_shape_hidden_or_off_canvas(
    shape: Any,
    slide_width: int = 0,
    slide_height: int = 0,
) -> bool:
    """BUG-40: Detect hidden or off-canvas PPTX shapes used to smuggle invisible prompt injections."""
    # Check explicit OOXML hidden attribute (`<p:cNvPr hidden="1"/>`)
    try:
        elem = getattr(shape, "_element", None)
        if elem is not None:
            for node in elem.iter():
                if _local_name(node.tag) == "cNvPr":
                    hval = str(node.get("hidden") or "").strip().lower()
                    if hval in {"1", "true", "on"}:
                        return True
                    break
    except Exception:  # noqa: BLE001
        pass
    try:
        left = getattr(shape, "left", None)
        top = getattr(shape, "top", None)
        width = getattr(shape, "width", None)
        height = getattr(shape, "height", None)
        if left is not None and width is not None:
            l_i, w_i = int(left), int(width)
            if l_i + max(0, w_i) <= 0:
                return True
            if slide_width > 0 and l_i >= slide_width:
                return True
        if top is not None and height is not None:
            t_i, h_i = int(top), int(height)
            if t_i + max(0, h_i) <= 0:
                return True
            if slide_height > 0 and t_i >= slide_height:
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _is_ooxml_pptx_sp_hidden_or_off_canvas(sp_node: Any, slide_width: int = 0, slide_height: int = 0) -> bool:
    """BUG-40: OOXML fallback detector for hidden or off-canvas `<p:sp>` shapes."""
    for node in sp_node.iter():
        lname = _local_name(node.tag)
        if lname == "cNvPr":
            if str(node.get("hidden") or "").strip().lower() in {"1", "true", "on"}:
                return True
        elif lname == "xfrm":
            off = _child_with_local_name(node, "off")
            ext = _child_with_local_name(node, "ext")
            if off is not None:
                try:
                    x = int(off.get("x") or 0)
                    y = int(off.get("y") or 0)
                    cx = int(ext.get("cx") or 0) if ext is not None else 0
                    cy = int(ext.get("cy") or 0) if ext is not None else 0
                    if x + max(0, cx) <= 0 or y + max(0, cy) <= 0:
                        return True
                    if slide_width > 0 and x >= slide_width:
                        return True
                    if slide_height > 0 and y >= slide_height:
                        return True
                except ValueError:
                    pass
            break
    return False


def _collect_shape_rich(
    shapes: Any,
    lines: list[str],
    budget: ImageBudget,
    images: list[EmbeddedImage],
    *,
    slide_width: int = 0,
    slide_height: int = 0,
) -> None:
    for shape in shapes:
        if is_pptx_shape_hidden_or_off_canvas(shape, slide_width=slide_width, slide_height=slide_height):
            continue
        sub_shapes = getattr(shape, "shapes", None)
        if sub_shapes is not None:
            _collect_shape_rich(
                sub_shapes,
                lines,
                budget,
                images,
                slide_width=slide_width,
                slide_height=slide_height,
            )
            continue

        try:
            image = shape.image  # Picture only; other shapes raise or lack it
            blob = image.blob
            ext = _normalise_ext("." + (image.ext or ""))
        except Exception:
            blob, ext = b"", ""
        if blob:
            if ext in {".emf", ".wmf"}:
                budget.register_vector_skip()
            elif ext in SUPPORTED_IMAGE_EXTENSIONS:
                admitted = budget.try_admit(ext, blob)
                if admitted is not None:
                    images.append(admitted)
                    lines.append(build_marker(admitted))
            else:
                budget.register_other_skip()

        if getattr(shape, "has_table", False):
            for row in shape.table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                line = "\t".join(cell for cell in cells if cell)
                if line:
                    lines.append(line)
            continue
        text = getattr(shape, "text", "")
        if text and text.strip():
            lines.append(text.strip())


def _extract_pptx_rich_ooxml(data: bytes, *, budget: ImageBudget | None = None) -> PptxRich:
    """Raw fallback: per-slide paragraph text + blip markers from slide rels."""
    budget = budget or ImageBudget()
    images: list[EmbeddedImage] = []
    slides: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        slide_w, slide_h = 0, 0
        try:
            pres_root = _parse_xml(zf.read("ppt/presentation.xml"))
            for pnode in pres_root.iter():
                if _local_name(pnode.tag) == "sldSz":
                    slide_w = int(pnode.get("cx") or 0)
                    slide_h = int(pnode.get("cy") or 0)
                    break
        except Exception:  # noqa: BLE001
            pass
        slide_members = ordered_pptx_slide_members(zf)
        for member in slide_members:
            rel_targets = _office_rels(zf, _rels_for(member))
            lines: list[str] = []
            try:
                root = _parse_xml(zf.read(member))
            except Exception:
                slides.append("")
                continue
            # BUG-40: Collect nodes inside hidden / off-canvas `<p:sp>` shapes so their text is dropped
            hidden_nodes: set[Any] = set()
            for sp_node in root.iter():
                if _local_name(sp_node.tag) == "sp" and _is_ooxml_pptx_sp_hidden_or_off_canvas(
                    sp_node, slide_width=slide_w, slide_height=slide_h
                ):
                    for desc in sp_node.iter():
                        hidden_nodes.add(desc)
            handled_blips: set[Any] = set()
            for node in root.iter():
                if node in hidden_nodes:
                    continue
                if _local_name(node.tag) == "blip":
                    if node not in handled_blips:
                        image = _load_office_image(
                            zf, names, rel_targets.get(_blip_embed_rid(node), ""), budget, images
                        )
                        if image is not None:
                            lines.append(build_marker(image))
                    continue
                if _local_name(node.tag) != "p":
                    continue
                text_parts: list[str] = []
                markers: list[str] = []
                seen_rids: set[str] = set()
                for child in node.iter():
                    name = _local_name(child.tag)
                    if name == "t" and child.text:
                        text_parts.append(child.text)
                    elif name == "tab":
                        text_parts.append("\t")
                    elif name in {"br", "cr"}:
                        text_parts.append("\n")
                    elif name == "blip":
                        handled_blips.add(child)
                        rid = _blip_embed_rid(child)
                        if not rid or rid in seen_rids:
                            continue
                        seen_rids.add(rid)
                        image = _load_office_image(
                            zf, names, rel_targets.get(rid, ""), budget, images
                        )
                        if image is not None:
                            markers.append(build_marker(image))
                paragraph = "".join(text_parts).strip()
                if markers:
                    paragraph = (paragraph + "\n" if paragraph else "") + "\n".join(markers)
                if paragraph:
                    lines.append(paragraph)
            notes_text = _extract_pptx_ooxml_notes(zf, names, rel_targets)
            if notes_text:
                lines.append(f"[Speaker Notes]\n{notes_text}")
            slides.append("\n".join(lines))

    return PptxRich(slides=tuple(slides), collection=_collection_from(budget, images))


_SLIDE_MEMBER_PATTERN = re.compile(r"ppt/slides/slide\d+\.xml")


def ordered_pptx_slide_members(zf: zipfile.ZipFile) -> list[str]:
    """Resolve slide parts in presentation order, with a metadata-free fallback."""
    names = set(zf.namelist())
    try:
        root = _parse_xml(zf.read("ppt/presentation.xml"))
    except Exception:
        root = None
    if root is not None and _local_name(root.tag) == "presentation":
        slide_ids = [node for node in root.iter() if _local_name(node.tag) == "sldId"]
        if not slide_ids:
            return []
        rels_member = "ppt/_rels/presentation.xml.rels"
        try:
            # An empty mapping can mean valid-but-unresolved relationships or
            # unreadable metadata. Only unreadable metadata permits fallback.
            _parse_xml(zf.read(rels_member))
        except Exception:
            pass
        else:
            targets = _office_rels(zf, rels_member)
            ordered: list[str] = []
            for node in slide_ids:
                rid = node.get(
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
                )
                target = targets.get(rid or "", "").lstrip("/")
                if target in names:
                    ordered.append(target)
            return ordered
    # Keep best-effort extraction for older/minimal archives without usable
    # presentation metadata, rather than requiring python-pptx to read them.
    return sorted(
        (name for name in names if _SLIDE_MEMBER_PATTERN.fullmatch(name)),
        key=_natural_slide_key,
    )


def _natural_slide_key(name: str) -> list[int]:
    digits = re.findall(r"\d+", posixpath.basename(name))
    return [int(digits[0])] if digits else [0]


def _rels_for(member: str) -> str:
    directory, filename = posixpath.split(member)
    return posixpath.join(directory, "_rels", filename + ".rels")


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def extract_pdf_images(data: bytes | Path, *, budget: ImageBudget | None = None) -> PdfImages:
    """Raster images per page, deduplicated across the document.

    Running headers/footers embed the same logo xref on every page. Store its
    bytes once, but map that image to every page where it appears.

    ``budget`` defaults to the chat-attachment caps (unchanged behaviour). When
    it carries a non-zero ``max_images_per_page``, a page stops admitting once
    it hits that many images and the rest of that page's candidates are counted
    as page-budget skips. Reused xrefs still count toward the per-page cap,
    but do not consume the document-wide image or byte budgets again.
    """
    try:
        from deeptutor.services.pdf_backend import open_pdf, open_pdf_bytes
    except ImportError:
        return PdfImages()

    budget = budget or ImageBudget()
    images: list[EmbeddedImage] = []
    page_map: list[tuple[int, tuple[int, ...]]] = []
    xref_to_index: dict[int, int] = {}
    rejected_xrefs: set[int] = set()

    try:
        with (open_pdf(data) if isinstance(data, Path) else open_pdf_bytes(data)) as doc:
            for index in range(doc.page_count):
                page_number = index + 1
                indices: list[int] = []
                admitted_on_page = 0
                for ref in doc.image_refs(index):
                    xref = ref.xref
                    if budget.max_images_per_page and (
                        admitted_on_page >= budget.max_images_per_page
                    ):
                        budget.skipped_page_budget += 1
                        continue
                    if xref in xref_to_index:
                        indices.append(xref_to_index[xref])
                        admitted_on_page += 1
                        continue
                    if xref in rejected_xrefs:
                        continue
                    rejected_xrefs.add(xref)
                    if min(ref.width, ref.height) < 64:
                        continue
                    if budget.count >= budget.max_images or budget.total_bytes >= budget.max_total_bytes:
                        budget.skipped_budget += 1
                        continue
                    extracted = doc.extract_image(ref)
                    if extracted is None:
                        continue
                    raw = extracted.data
                    ext = _normalise_ext(extracted.ext)
                    if ext in {".emf", ".wmf"}:
                        budget.register_vector_skip()
                        continue
                    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
                        budget.register_other_skip()
                        continue
                    admitted = budget.try_admit(ext, raw)
                    if admitted is not None:
                        images.append(admitted)
                        xref_to_index[xref] = len(images) - 1
                        indices.append(xref_to_index[xref])
                        admitted_on_page += 1
                if indices:
                    page_map.append((page_number, tuple(indices)))
    except Exception:
        logger.warning("pdf image extraction failed", exc_info=True)
        return PdfImages()

    return PdfImages(collection=_collection_from(budget, images), page_map=tuple(page_map))


__all__ = [
    "EmbeddedImage",
    "ImageBudget",
    "ImageCollection",
    "DocxRich",
    "PptxRich",
    "PdfImages",
    "MAX_IMAGES_PER_DOC",
    "MAX_INLINE_IMAGE_EDGE",
    "SUPPORTED_IMAGE_EXTENSIONS",
    "build_marker",
    "find_markers",
    "strip_image_markers",
    "fit_inline_image",
    "image_index_from_name",
    "reading_image_budget",
    "extract_docx_rich",
    "extract_pptx_rich",
    "ordered_pptx_slide_members",
    "extract_pdf_images",
]
