"""Read PDF object structure and write derived documents without rasterizing pages."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import io
import logging
from pathlib import Path
import re
import zlib

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    IndirectObject,
    NameObject,
    RectangleObject,
    StreamObject,
)

from .coords import pdf_bbox_to_visual, pdf_to_visual, visual_norm_to_pdf
from .structure_types import ExtractedPdfImage, PageGeometry, PdfImageRef
from .types import ImagePlacement, PdfEncryptedError, PdfLink, PdfReadError, PdfRect, TocEntry

logger = logging.getLogger(__name__)
_MAX_PIXELS = 30_000_000
_MAX_STREAM_BYTES = 64 * 1024 * 1024


def _resolve(value):
    return value.get_object() if isinstance(value, IndirectObject) else value


def _geometry(page) -> PageGeometry:
    media = tuple(map(float, page.mediabox))
    crop = tuple(map(float, page.cropbox))
    return PageGeometry(
        media,
        crop,
        int(page.rotation) % 360,
        float(page.user_unit),
        bool(_resolve(page.get("/Annots"))),
    )


class _BoundedReads:
    """Cap single-object reads while traversing image resources."""

    def __init__(self, stream):
        self._stream = stream
        self.limit = None

    def read(self, size=-1):
        if self.limit is not None and (size < 0 or size > self.limit):
            raise ValueError("PDF image stream exceeds the extraction budget")
        return self._stream.read(size)

    def __getattr__(self, name):
        return getattr(self._stream, name)


class _StreamCache(dict):
    """Track streams loaded during a bounded page inspection, without scanning the document."""

    new_streams: set | None = None

    def __setitem__(self, key, value):
        if self.new_streams is not None and key not in self and isinstance(value, StreamObject):
            self.new_streams.add(key)
        super().__setitem__(key, value)


class StructureReader:
    """File-backed pypdf random access. The caller owns the reader lifetime."""

    def __init__(self, source: Path | bytes):
        stream = io.BytesIO(source) if isinstance(source, bytes) else Path(source).open("rb")
        self.stream = _BoundedReads(stream)
        try:
            self.reader = PdfReader(self.stream, strict=False)
            self.reader.resolved_objects = _StreamCache(self.reader.resolved_objects)
        except Exception as exc:
            stream.close()
            raise PdfReadError("Cannot read PDF structure") from exc
        self._labels = None
        self._named = None
        self._image_metadata: dict[tuple[int, int], PdfImageRef] = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        try:
            close = getattr(self.reader, "close", None)
            if close is not None:
                close()
        finally:
            self.stream.close()

    def page_object(self, index):
        return self.reader.pages[index]

    @contextmanager
    def bounded_text_structure(self, index):
        """Bound individual raw reads and release streams first resolved for this page."""
        cache = self.reader.resolved_objects
        previous_streams, previous_limit = cache.new_streams, self.stream.limit
        cache.new_streams = set()
        self.stream.limit = _MAX_STREAM_BYTES
        try:
            yield self.page_object(index)
        finally:
            for key in cache.new_streams:
                cache.pop(key, None)
            cache.new_streams, self.stream.limit = previous_streams, previous_limit

    @property
    def metadata(self) -> dict[str, str]:
        values = self.reader.metadata or {}
        return {
            str(key).lstrip("/")[:1].lower() + str(key).lstrip("/")[1:]: str(value)
            for key, value in values.items()
            if value is not None
        }

    def inspect_geometry(self, index: int) -> PageGeometry:
        return _geometry(self.page_object(index))

    def toc(self) -> list[TocEntry]:
        result = []
        stack = [(iter(self.reader.outline), 1)]
        while stack:
            items, level = stack[-1]
            item = next(items, None)
            if item is None:
                stack.pop()
            elif isinstance(item, list):
                stack.append((iter(item), level + 1))
            else:
                page = self.reader.get_destination_page_number(item)
                if page is not None and 0 <= page < len(self.reader.pages):
                    result.append(TocEntry(level, str(item.title), page + 1))
        return result

    def _page_labels(self) -> list[str]:
        if self._labels is None:
            root = self.reader.trailer["/Root"]
            self._labels = self.reader.page_labels if "/PageLabels" in root else []
        return self._labels

    def page_labels(self) -> list[str]:
        return list(self._page_labels())

    def page_label(self, index: int) -> str:
        labels = self._page_labels()
        return labels[index] if 0 <= index < len(labels) else ""

    def _destination(self, dest):
        dest = _resolve(dest)
        if isinstance(dest, str):
            if self._named is None:
                self._named = self.reader.named_destinations
            bookmark = self._named.get(dest)
            if bookmark is None:
                bookmark = self._named.get(dest.lstrip("/"))
            dest = bookmark.dest_array if bookmark is not None else None
        if isinstance(dest, DictionaryObject):
            dest = _resolve(dest.get("/D"))
        if not isinstance(dest, (list, tuple)) or not dest:
            return None
        target = _resolve(dest[0])
        if isinstance(target, DictionaryObject):
            index = self.reader.get_page_number(target)
        elif isinstance(target, int):
            index = int(target)
        else:
            return None
        if index is None or not 0 <= index < len(self.reader.pages):
            return None
        target_y = None
        geometry = self.inspect_geometry(index)
        left = geometry.crop_box[0]
        kind = str(dest[1]) if len(dest) > 1 else ""
        top = None
        if kind == "/XYZ" and len(dest) >= 4:
            left = dest[2] if isinstance(dest[2], (int, float)) else left
            top = dest[3]
        elif kind in {"/FitH", "/FitBH"} and len(dest) >= 3:
            top = dest[2]
        elif kind == "/FitR" and len(dest) >= 6:
            left, top = dest[2], dest[5]
        if isinstance(top, (int, float)) and isinstance(left, (int, float)):
            _, target_y = pdf_to_visual(float(left), float(top), geometry)
        return index, target_y

    def internal_links(self, index: int) -> list[PdfLink]:
        geometry = self.inspect_geometry(index)
        links = []
        for reference in _resolve(self.page_object(index).get("/Annots")) or ():
            try:
                annotation = _resolve(reference)
                if annotation.get("/Subtype") != "/Link":
                    continue
                dest = annotation.get("/Dest")
                if dest is None:
                    action = _resolve(annotation.get("/A"))
                    if not isinstance(action, dict) or action.get("/S") != "/GoTo":
                        continue
                    dest = action.get("/D")
                target = self._destination(dest)
                if target is not None:
                    box = tuple(map(float, annotation["/Rect"]))
                    links.append(PdfLink(pdf_bbox_to_visual(box, geometry), *target))
            except (AttributeError, KeyError, ValueError, TypeError, IndexError):
                logger.debug("Skipping invalid internal PDF link", exc_info=True)
        return links

    @contextmanager
    def _bounded_object(self, ref):
        # pypdf normally caches every resolved (and decoded) image stream until
        # the reader closes. Keep traversal proportional to one image instead.
        key = (ref.generation, ref.idnum)
        previous_limit = self.stream.limit
        self.stream.limit = _MAX_STREAM_BYTES
        try:
            yield ref.get_object()
        finally:
            self.stream.limit = previous_limit
            self.reader.resolved_objects.pop(key, None)

    def image_refs(self, index: int, *, strict: bool = False) -> Iterator[PdfImageRef]:
        resources = self.page_object(index).get("/Resources")
        stack = [resources] if resources is not None else []
        seen = set()
        while stack:
            resources = _resolve(stack.pop())
            if not isinstance(resources, dict):
                continue
            children = _resolve(resources.get("/XObject"))
            if not isinstance(children, dict):
                continue
            # Contents use indirect stream references. Check identity before
            # fetching any bytes; nested or cyclic Form XObjects share this set.
            forms = []
            for ref in children.values():
                if not isinstance(ref, IndirectObject):
                    continue
                identity = (ref.idnum, ref.generation)
                if identity in seen:
                    continue
                seen.add(identity)
                cached = self._image_metadata.get(identity)
                if cached is not None:
                    yield cached
                    continue
                try:
                    with self._bounded_object(ref) as obj:
                        if obj.get("/Subtype") == "/Image":
                            width = int(obj.get("/Width", 0))
                            height = int(obj.get("/Height", 0))
                            result = PdfImageRef(ref.idnum, ref.generation, width, height)
                        else:
                            if obj.get("/Subtype") == "/Form" and "/Resources" in obj:
                                forms.append(obj.get("/Resources"))
                            result = None
                    if result is not None:
                        self._image_metadata[identity] = result
                        yield result
                except (AttributeError, ValueError, TypeError, KeyError):
                    if strict:
                        raise
                    logger.debug("Skipping unreadable PDF image resource", exc_info=True)
            stack.extend(reversed(forms))

    def _validate_raster(self, obj, seen):
        """Check dimensions, predictor rows and soft masks before allocating pixels."""
        width, height = int(obj["/Width"]), int(obj["/Height"])
        if min(width, height) <= 0 or width * height > _MAX_PIXELS:
            raise ValueError("Embedded PDF image exceeds the pixel budget")
        params = _resolve(obj.get("/DecodeParms"))
        for entry in params if isinstance(params, list) else [params]:
            entry = _resolve(entry)
            if isinstance(entry, dict):
                if not 1 <= int(entry.get("/Columns", 1)) <= _MAX_PIXELS:
                    raise ValueError("Invalid image predictor width")
                if int(entry.get("/Colors", 1)) not in (1, 2, 3, 4, 5, 6, 7, 8):
                    raise ValueError("Invalid image predictor components")
                bits = int(entry.get("/BitsPerComponent", 8))
                row_bytes = (
                    int(entry.get("/Columns", 1)) * int(entry.get("/Colors", 1)) * bits + 7
                ) // 8
                if bits not in (1, 2, 4, 8, 16) or row_bytes > _MAX_STREAM_BYTES:
                    raise ValueError("Image predictor row exceeds the decode budget")
        filters = _resolve(obj.get("/Filter"))
        first = filters[0] if isinstance(filters, list) and filters else filters
        if first in ("/FlateDecode", "/Fl"):
            # Some supported pypdf versions lack bounded inflate. Validate in
            # small chunks even when the declared image dimensions are tiny.
            decoder = zlib.decompressobj()
            total = 0
            raw = memoryview(obj._data)
            for offset in range(0, len(raw), 65536):
                chunk = raw[offset : offset + 65536]
                while chunk:
                    block = decoder.decompress(chunk, 65536)
                    total += len(block)
                    if total > _MAX_STREAM_BYTES:
                        raise ValueError("Embedded image exceeds the decoded-byte budget")
                    chunk = decoder.unconsumed_tail
            if not decoder.eof:
                raise ValueError("Incomplete compressed image")
        mask = obj.get("/SMask")
        if isinstance(mask, IndirectObject):
            if mask.idnum in seen or len(seen) >= 4:
                raise ValueError("Invalid PDF image mask chain")
            with self._bounded_object(mask) as mask_obj:
                self._validate_raster(mask_obj, seen | {mask.idnum})

    def extract_image(self, ref: PdfImageRef) -> ExtractedPdfImage | None:
        if min(ref.width, ref.height) <= 0 or ref.width * ref.height > _MAX_PIXELS:
            return None
        try:
            with self._bounded_object(IndirectObject(ref.xref, ref.generation, self.reader)) as obj:
                filters = _resolve(obj.get("/Filter"))
                filters = list(filters) if isinstance(filters, list) else [filters]
                if filters == ["/DCTDecode"] or filters == ["/DCT"]:
                    ext, data = ".jpg", obj._data
                elif filters == ["/JPXDecode"]:
                    ext, data = ".jp2", obj._data
                else:
                    self._validate_raster(obj, {ref.xref})
                    # Decode only this selected image.
                    # The pypdf 4 and 6 image converters live in different modules.
                    try:
                        from pypdf.generic._image_xobject import _xobj_to_image
                    except ImportError:
                        from pypdf.filters import _xobj_to_image
                    ext, data, image = _xobj_to_image(obj)
                    if image is not None:
                        image.close()
                if not ext or not data or len(data) > _MAX_STREAM_BYTES:
                    return None
                return ExtractedPdfImage(ref.xref, ref.width, ref.height, ext, data)
        except Exception:
            logger.debug("Could not decode PDF image %s", ref.xref, exc_info=True)
            return None

    def extract_images_lowmem(self, index, *, min_px=64, max_images=12):
        images = []
        for ref in self.image_refs(index):
            if len(images) >= max_images:
                break
            if min(ref.width, ref.height) >= min_px:
                image = self.extract_image(ref)
                if image is not None:
                    images.append(image)
        return images

    def image_raw_hashes(self, index: int) -> list[str]:
        hashes = []
        for ref in self.image_refs(index, strict=True):
            with self._bounded_object(IndirectObject(ref.xref, ref.generation, self.reader)) as obj:
                hashes.append(hashlib.sha256(obj._data).hexdigest())
                for key in ("/SMask", "/Mask"):
                    mask = obj.get(key)
                    if isinstance(mask, IndirectObject):
                        with self._bounded_object(mask) as mask_obj:
                            if hasattr(mask_obj, "_data"):
                                hashes.append(hashlib.sha256(mask_obj._data).hexdigest())
        return sorted(hashes)

    def has_inline_images(self, index: int) -> bool:
        from pypdf.generic import ContentStream

        page = self.page_object(index)
        contents = page.get_contents()
        if contents is None:
            return False
        pending = [(contents, page.get("/Resources"))]
        seen = set()
        while pending:
            stream, resources = pending.pop()
            resources = _resolve(resources) or {}
            objects = _resolve(resources.get("/XObject")) or {}
            for operands, operator in stream.operations:
                if operator == b"INLINE IMAGE":
                    return True
                if operator != b"Do" or not operands:
                    continue
                ref = objects.get(operands[0])
                if not isinstance(ref, IndirectObject) or ref.idnum in seen:
                    continue
                seen.add(ref.idnum)
                with self._bounded_object(ref) as obj:
                    if obj.get("/Subtype") == "/Form":
                        pending.append(
                            (ContentStream(obj, self.reader), obj.get("/Resources", resources))
                        )
        return False

    def font_stats(self, index: int) -> tuple[float, float]:
        """Return ``(math_font_ratio, missing_tounicode_font_ratio)`` from ``/Resources /Font``."""
        import re as _re

        _math_font_re = _re.compile(
            r"(?:^|[+\-_])(?:CM[A-Z]{2,4}|MSAM|MSBM|STIX|Symbol|Math|Euclid|LM(?:Math|SY|EX|MI)|"
            r"CambriaMath|MT(?:MI|SY|EX)|LatinModernMath|Asana-Math|XITS-Math|TeXGyre.*Math|"
            r"txsy|txmi|txex|pxsy|pxmi|pxex|eufm|eurm|cmsy|cmmi|cmex|cmr\d)",
            _re.IGNORECASE,
        )
        _std_encodings = {
            "/WinAnsiEncoding",
            "/MacRomanEncoding",
            "/StandardEncoding",
            "/PDFDocEncoding",
            "/MacExpertEncoding",
            # ISO 32000-1 standard predefined CJK CMaps carry built-in Unicode
            # mappings in PDFium and do not require an inline /ToUnicode stream.
            "/UniGB-UCS2-H",
            "/UniGB-UCS2-V",
            "/UniGB-UTF16-H",
            "/UniGB-UTF16-V",
            "/UniCNS-UCS2-H",
            "/UniCNS-UCS2-V",
            "/UniCNS-UTF16-H",
            "/UniCNS-UTF16-V",
            "/UniJIS-UCS2-H",
            "/UniJIS-UCS2-V",
            "/UniJIS-UTF16-H",
            "/UniJIS-UTF16-V",
            "/UniKS-UCS2-H",
            "/UniKS-UCS2-V",
            "/UniKS-UTF16-H",
            "/UniKS-UTF16-V",
            "/GBK-EUC-H",
            "/GBK-EUC-V",
            "/GBK2K-H",
            "/GBK2K-V",
        }
        try:
            page = self.page_object(index)
            resources = page.get("/Resources")
        except Exception:
            return 0.0, 0.0

        stack = [resources] if resources is not None else []
        seen_forms: set[tuple[int, int]] = set()
        seen_fonts: set[tuple[int, int] | str] = set()
        total_fonts = 0
        math_fonts = 0
        missing_tounicode_fonts = 0

        while stack:
            res = _resolve(stack.pop())
            if not isinstance(res, dict):
                continue
            fonts = _resolve(res.get("/Font"))
            if isinstance(fonts, dict):
                for fname, fref in fonts.items():
                    key: tuple[int, int] | str = (
                        (fref.idnum, fref.generation)
                        if isinstance(fref, IndirectObject)
                        else str(fname)
                    )
                    if key in seen_fonts:
                        continue
                    seen_fonts.add(key)
                    try:
                        fobj = _resolve(fref)
                        if not isinstance(fobj, dict):
                            continue
                        total_fonts += 1
                        base_font = str(fobj.get("/BaseFont") or fname or "").lstrip("/")
                        if _math_font_re.search(base_font):
                            math_fonts += 1
                        has_tounicode = fobj.get("/ToUnicode") is not None
                        if not has_tounicode:
                            enc = fobj.get("/Encoding")
                            enc_str = (
                                str(enc)
                                if enc is not None and not isinstance(enc, (dict, IndirectObject))
                                else ""
                            )
                            if enc_str not in _std_encodings:
                                missing_tounicode_fonts += 1
                    except Exception:
                        continue
            xobjs = _resolve(res.get("/XObject"))
            if isinstance(xobjs, dict):
                for xref in xobjs.values():
                    if not isinstance(xref, IndirectObject):
                        continue
                    fid = (xref.idnum, xref.generation)
                    if fid in seen_forms:
                        continue
                    seen_forms.add(fid)
                    try:
                        with self._bounded_object(xref) as xobj:
                            if isinstance(xobj, dict) and xobj.get("/Subtype") == "/Form":
                                sub_res = xobj.get("/Resources")
                                if sub_res is not None:
                                    stack.append(sub_res)
                    except Exception:
                        continue

        if total_fonts <= 0:
            return 0.0, 0.0
        return (
            round(math_fonts / total_fonts, 6),
            round(missing_tounicode_fonts / total_fonts, 6),
        )


def scale_pdf_pages(src_path: Path, changes: Sequence[tuple[int, float]], dst_path: Path):
    with src_path.open("rb") as source:
        reader = PdfReader(source)
        writer = PdfWriter()
        try:
            writer.clone_document_from_reader(reader)
            for index, factor in changes:
                writer.pages[index].scale_by(factor)
            with Path(dst_path).open("wb") as output:
                writer.write(output)
        finally:
            writer.close()


def copy_with_metadata(path: Path, metadata: dict[str, str]) -> bytes:
    """Copy a bundled document with localized metadata, preserving its page objects."""
    # PdfWriter.__enter__ reinitializes the writer in some releases. Clone
    # inside the context, while the input stream is still open.
    with path.open("rb") as original, PdfWriter() as writer:
        source = PdfReader(original)
        writer.clone_document_from_reader(source)
        if not writer.pages or len(writer.pages) != len(source.pages):
            raise PdfReadError("Unable to preserve the bundled document pages.")
        writer.add_metadata(metadata)
        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue()


def _preserve_oc_properties(reader: PdfReader, writer: PdfWriter) -> None:
    """Copy /Root /OCProperties into *writer* so /D /OFF hidden layer rules survive."""
    root = reader.trailer.get("/Root")
    if hasattr(root, "get_object"):
        root = root.get_object()
    oc_props = root.get("/OCProperties") if hasattr(root, "get") else None
    if oc_props is not None:
        if hasattr(oc_props, "get_object"):
            oc_props = oc_props.get_object()
        if hasattr(oc_props, "clone"):
            writer._root_object[NameObject("/OCProperties")] = oc_props.clone(writer)


def write_cropped_single_page_pdf(
    src_path: Path, page_index: int, *, crop_norm: PdfRect | None, rotation_deg: int, dst_path: Path
) -> None:
    """Copy one page, crop in unrotated top-left normalized space and set absolute rotation."""
    if rotation_deg % 90:
        raise ValueError("Page rotation must be a multiple of 90 degrees")
    with Path(src_path).open("rb") as source:
        reader = PdfReader(source)
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfEncryptedError("Cannot crop a password-protected PDF")
        if not 0 <= page_index < len(reader.pages):
            raise IndexError("PDF page index is outside the document")
        writer = PdfWriter()
        try:
            page = writer.add_page(reader.pages[page_index])
            _preserve_oc_properties(reader, writer)
            if crop_norm is not None:
                x0, y0, x1, y1 = crop_norm.x0, crop_norm.y0, crop_norm.x1, crop_norm.y1
                if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                    raise ValueError("Invalid normalized page crop")
                geometry = replace(_geometry(page), rotation=0)
                left, top = visual_norm_to_pdf(x0, y0, geometry)
                right, bottom = visual_norm_to_pdf(x1, y1, geometry)
                page.cropbox = RectangleObject((left, bottom, right, top))
            page.rotation = rotation_deg % 360
            with Path(dst_path).open("wb") as output:
                writer.write(output)
        finally:
            writer.close()


def split_pdf_parts(source: Path, work_dir: Path, max_pages: int) -> list[tuple[Path, int, int]]:
    """Write consecutive zero-based page ranges, opening the input only once."""
    if max_pages < 1:
        raise ValueError("max_pages must be positive")
    parts = []
    with StructureReader(source) as structure:
        reader = structure.reader
        total = len(reader.pages)
        for index, start in enumerate(range(0, total, max_pages), 1):
            stop = min(total, start + max_pages)
            path = work_dir / f"{source.stem}_part{index:02d}.pdf"
            writer = PdfWriter()
            try:
                for page_index in range(start, stop):
                    writer.add_page(reader.pages[page_index])
                _preserve_oc_properties(reader, writer)
                with path.open("wb") as output:
                    writer.write(output)
            finally:
                writer.close()
            parts.append((path, start, stop))
    return parts


def compute_effective_dpi(
    pixel_width: int,
    pixel_height: int,
    box_width_pt: float,
    box_height_pt: float,
) -> float:
    """Compute effective print DPI (limiting axis) for a raster placed in PDF points (72 pt/in)."""
    if pixel_width <= 0 or pixel_height <= 0 or box_width_pt <= 0 or box_height_pt <= 0:
        return 0.0
    dpi_x = float(pixel_width) / (float(box_width_pt) / 72.0)
    dpi_y = float(pixel_height) / (float(box_height_pt) / 72.0)
    return round(min(dpi_x, dpi_y), 2)


def image_effective_dpi(placement: ImagePlacement) -> float:
    """Return effective DPI for an `ImagePlacement` visual bounding box."""
    return compute_effective_dpi(
        placement.width,
        placement.height,
        placement.bbox.width,
        placement.bbox.height,
    )


_XMP_RESIDUE_TOKENS = (b"x:xmpmeta", b"dc:creator", b"<?xpacket")
_RAW_PIECEINFO_RE = re.compile(rb"/PieceInfo\b")
_RAW_META_TYPE_RE = re.compile(rb"/Type\s*/Metadata\b")


def _collect_indirect_ids(value, out: set[int], seen: set[int]) -> None:
    if isinstance(value, IndirectObject):
        if value.idnum in seen:
            return
        seen.add(value.idnum)
        out.add(value.idnum)
        try:
            resolved = value.get_object()
        except Exception:
            return
        _collect_indirect_ids(resolved, out, seen)
    elif isinstance(value, DictionaryObject):
        for v in value.values():
            _collect_indirect_ids(v, out, seen)
    elif isinstance(value, (list, ArrayObject)):
        for item in value:
            _collect_indirect_ids(item, out, seen)


def _strip_page_metadata_and_annots(page) -> None:
    if not isinstance(page, DictionaryObject):
        return
    page.pop("/Metadata", None)
    page.pop("/PieceInfo", None)
    annots = _resolve(page.get("/Annots"))
    if isinstance(annots, list):
        for ref in annots:
            annot = _resolve(ref)
            if isinstance(annot, DictionaryObject):
                annot.pop("/T", None)
                popup = _resolve(annot.get("/Popup"))
                if isinstance(popup, DictionaryObject):
                    popup.pop("/T", None)


def _purge_writer_metadata_objects(writer: PdfWriter) -> None:
    """Strip `/Metadata`, `/PieceInfo`, `/Info`, and orphan XMP streams from *writer*."""
    protected_ids: set[int] = set()
    if getattr(writer, "_root_object", None) is not None:
        root_ref = getattr(writer._root_object, "indirect_reference", None)
        if isinstance(root_ref, IndirectObject):
            protected_ids.add(root_ref.idnum)
    if getattr(writer, "_pages", None) is not None:
        pages_ref = getattr(writer._pages, "indirect_reference", None)
        if isinstance(pages_ref, IndirectObject):
            protected_ids.add(pages_ref.idnum)
    for page in writer.pages:
        pref = getattr(page, "indirect_reference", None)
        if isinstance(pref, IndirectObject):
            protected_ids.add(pref.idnum)

    if writer._info is not None:
        info_ref = getattr(writer._info, "indirect_reference", None) or (
            writer._info if isinstance(writer._info, IndirectObject) else None
        )
        info_obj = _resolve(writer._info)
        if isinstance(info_obj, DictionaryObject):
            info_obj.clear()
        if isinstance(info_ref, IndirectObject) and 1 <= info_ref.idnum <= len(writer._objects):
            writer._objects[info_ref.idnum - 1] = None
        writer._info = None

    root = _resolve(writer._root_object)
    purged_ids: set[int] = set()
    seen_ids: set[int] = set()

    if isinstance(root, DictionaryObject):
        for key in ("/Metadata", "/PieceInfo"):
            if key in root:
                _collect_indirect_ids(root.pop(key), purged_ids, seen_ids)

    for page in writer.pages:
        if isinstance(page, DictionaryObject):
            for key in ("/Metadata", "/PieceInfo"):
                if key in page:
                    _collect_indirect_ids(page.pop(key), purged_ids, seen_ids)
        _strip_page_metadata_and_annots(page)

    for idx, obj in enumerate(writer._objects, start=1):
        if obj is None:
            continue
        if isinstance(obj, DictionaryObject):
            for key in ("/Metadata", "/PieceInfo"):
                if key in obj:
                    _collect_indirect_ids(obj.pop(key), purged_ids, seen_ids)
            if obj.get("/Type") == "/Metadata" and idx not in protected_ids:
                purged_ids.add(idx)
        if isinstance(obj, StreamObject) and idx not in protected_ids:
            try:
                raw_data = obj.get_data()
            except Exception:
                raw_data = b""
            low_data = raw_data.lower()
            if any(tok in low_data for tok in _XMP_RESIDUE_TOKENS):
                purged_ids.add(idx)

    for pid in purged_ids:
        if pid not in protected_ids and 1 <= pid <= len(writer._objects):
            writer._objects[pid - 1] = None


def scrub_pdf_metadata(src: Path | bytes, dst_path: Path | None = None) -> bytes:
    """Strip `/Info`, `/Metadata`, `/PieceInfo`, and `/Annots /T` author fields from a PDF."""
    stream = io.BytesIO(src) if isinstance(src, bytes) else Path(src).open("rb")
    try:
        reader = PdfReader(stream, strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfEncryptedError("Cannot scrub a password-protected PDF")
        writer = PdfWriter()
        try:
            for page in reader.pages:
                writer.add_page(page)
            _preserve_oc_properties(reader, writer)
            _purge_writer_metadata_objects(writer)
            out = io.BytesIO()
            writer.write(out)
            cleaned = out.getvalue()
        finally:
            writer.close()
    finally:
        stream.close()
    if dst_path is not None:
        Path(dst_path).write_bytes(cleaned)
    return cleaned


def verify_pdf_cleanroom_residue(pdf_bytes: bytes) -> list[str]:
    """Verify scrubbed PDF has zero `/Info`, `/Metadata` XMP, `/PieceInfo`, or `/Annots /T` residue."""
    warnings: list[str] = []
    seen: set[str] = set()

    def _warn(code: str) -> None:
        if code not in seen:
            seen.add(code)
            warnings.append(code)

    with StructureReader(pdf_bytes) as structure:
        meta = structure.metadata or {}
        if any(str(v or "").strip() for v in meta.values()):
            _warn("pdf_info_metadata_remaining")
        raw_reader = structure.reader
        info_entry = _resolve(raw_reader.trailer.get("/Info"))
        if isinstance(info_entry, dict) and any(str(v or "").strip() for v in info_entry.values()):
            _warn("pdf_info_dict_remaining")

        root = _resolve(raw_reader.trailer.get("/Root"))
        if isinstance(root, dict):
            if "/Metadata" in root:
                _warn("pdf_xmp_metadata_remaining")
            if "/PieceInfo" in root:
                _warn("pdf_pieceinfo_remaining")
            pages_node = _resolve(root.get("/Pages"))
            if isinstance(pages_node, dict):
                if "/Metadata" in pages_node:
                    _warn("pdf_pages_metadata_remaining")
                if "/PieceInfo" in pages_node:
                    _warn("pdf_pages_pieceinfo_remaining")

        for page in raw_reader.pages:
            if isinstance(page, dict):
                if "/Metadata" in page:
                    _warn("pdf_page_metadata_remaining")
                if "/PieceInfo" in page:
                    _warn("pdf_page_pieceinfo_remaining")
                annots = _resolve(page.get("/Annots"))
                if isinstance(annots, list):
                    for ref in annots:
                        annot = _resolve(ref)
                        if isinstance(annot, dict):
                            if "/T" in annot and str(annot.get("/T") or "").strip():
                                _warn("pdf_annot_author_remaining")
                            popup = _resolve(annot.get("/Popup"))
                            if (
                                isinstance(popup, dict)
                                and "/T" in popup
                                and str(popup.get("/T") or "").strip()
                            ):
                                _warn("pdf_annot_author_remaining")

        # Inspect all indirect objects/streams in xref for orphan or compressed XMP/PieceInfo
        xref_tables = getattr(raw_reader, "xref", None) or []
        checked_ids: set[int] = set()
        for table in xref_tables:
            if not isinstance(table, dict):
                continue
            for idnum in table:
                if not isinstance(idnum, int) or idnum <= 0 or idnum in checked_ids:
                    continue
                checked_ids.add(idnum)
                if len(checked_ids) > 20000:
                    break
                try:
                    obj = raw_reader.get_object(IndirectObject(idnum, 0, raw_reader))
                except Exception:
                    continue
                if isinstance(obj, DictionaryObject):
                    if "/Metadata" in obj or obj.get("/Type") == "/Metadata":
                        _warn("pdf_xmp_object_remaining")
                    if "/PieceInfo" in obj:
                        _warn("pdf_pieceinfo_object_remaining")
                if isinstance(obj, StreamObject):
                    try:
                        data = obj.get_data()
                    except Exception:
                        continue
                    if len(data) <= 1_048_576:
                        low_data = data.lower()
                        if any(tok in low_data for tok in _XMP_RESIDUE_TOKENS):
                            _warn("pdf_xmp_stream_residue")

    low_raw = pdf_bytes.lower()
    if any(tok in low_raw for tok in _XMP_RESIDUE_TOKENS):
        _warn("pdf_raw_xmp_residue")
    if _RAW_META_TYPE_RE.search(pdf_bytes):
        _warn("pdf_raw_metadata_type_residue")
    if _RAW_PIECEINFO_RE.search(pdf_bytes):
        _warn("pdf_raw_pieceinfo_residue")

    return warnings


def merge_pdf_overlays(
    base_pdf_bytes: bytes,
    overlays: Sequence[dict[str, object]],
) -> bytes:
    """Merge single-page vector PDF overlays onto page 0 of *base_pdf_bytes* via pypdf.

    Each overlay dict expects:
      - ``pdf_bytes``: bytes of the source PDF
      - ``x_pt``, ``y_pt``, ``w_pt``, ``h_pt``: target slot rect in PDF points (origin bottom-left)
      - ``page_index`` (optional int, default 0)
      - ``preserve_aspect`` (optional bool, default True)
    """
    from pypdf import Transformation

    base_reader = PdfReader(io.BytesIO(base_pdf_bytes), strict=False)
    if not base_reader.pages:
        return base_pdf_bytes

    writer = PdfWriter()
    try:
        master_page = writer.add_page(base_reader.pages[0])
        for item in overlays:
            ov_bytes = item.get("pdf_bytes")
            if not isinstance(ov_bytes, (bytes, bytearray)) or not ov_bytes:
                continue
            ov_reader = PdfReader(io.BytesIO(bytes(ov_bytes)), strict=False)
            p_idx = int(item.get("page_index") or 0)
            if not 0 <= p_idx < len(ov_reader.pages):
                continue
            panel_page = ov_reader.pages[p_idx]

            box = panel_page.cropbox if panel_page.cropbox is not None else panel_page.mediabox
            src_x0 = float(box.left)
            src_y0 = float(box.bottom)
            src_w = max(1e-3, float(box.right) - src_x0)
            src_h = max(1e-3, float(box.top) - src_y0)

            target_x = float(item.get("x_pt") or 0.0)
            target_y = float(item.get("y_pt") or 0.0)
            target_w = max(1.0, float(item.get("w_pt") or src_w))
            target_h = max(1.0, float(item.get("h_pt") or src_h))
            preserve_aspect = bool(item.get("preserve_aspect", True))

            if preserve_aspect:
                scale = min(target_w / src_w, target_h / src_h)
                sx = scale
                sy = scale
            else:
                sx = target_w / src_w
                sy = target_h / src_h

            drawn_w = src_w * sx
            drawn_h = src_h * sy
            tx = target_x + (target_w - drawn_w) * 0.5 - src_x0 * sx
            ty = target_y + (target_h - drawn_h) * 0.5 - src_y0 * sy

            master_page.merge_transformed_page(
                panel_page,
                Transformation().scale(sx, sy).translate(tx, ty),
            )

        _purge_writer_metadata_objects(writer)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    finally:
        writer.close()
