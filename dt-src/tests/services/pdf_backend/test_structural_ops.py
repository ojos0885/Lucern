"""Structure, image-stream preservation, CJK destinations and rotated markup."""

import hashlib
import io

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    EncodedStreamObject,
    NameObject,
    NumberObject,
    RectangleObject,
    TextStringObject,
)
import pytest

from deeptutor.services.pdf_backend.annotations import export_annotated_pdf_bytes
from deeptutor.services.pdf_backend.pypdf_ops import StructureReader, write_cropped_single_page_pdf
from deeptutor.services.pdf_backend.structure_types import PdfAnnotationSpec
from deeptutor.services.pdf_backend.types import PdfRect


def _dictionary(**fields):
    return DictionaryObject({NameObject("/" + k): v for k, v in fields.items()})


def _source(tmp_path, rotation):
    target = tmp_path / "source.pdf"
    writer = PdfWriter()
    try:
        page = writer.add_blank_page(300, 200)
        page.cropbox = RectangleObject((50, 30, 250, 130))
        page.rotation = rotation
        writer.add_blank_page(300, 200)
        chapter = writer.add_outline_item("第一章", 0)
        writer.add_outline_item("圖表", 1, parent=chapter)
        writer.set_page_label(0, 0, prefix="封面")
        writer.set_page_label(1, 1, style="/D", prefix="第", start=1)
        writer.add_named_destination("附录", 1)
        page[NameObject("/Annots")] = ArrayObject([writer._add_object(_dictionary(
            Type=NameObject("/Annot"), Subtype=NameObject("/Link"),
            Rect=RectangleObject((60, 40, 80, 90)),
            A=_dictionary(S=NameObject("/GoTo"), D=TextStringObject("附录")),
        ))])
        writer.write(target)
    finally:
        writer.close()
    return target


@pytest.mark.parametrize(("rotation", "quad"), [
    (0, [70, 110, 150, 110, 70, 90, 150, 90]),
    (90, [90, 40, 90, 80, 130, 40, 130, 80]),
    (180, [230, 50, 150, 50, 230, 70, 150, 70]),
    (270, [210, 120, 210, 80, 170, 120, 170, 80]),
])
def test_offset_crop_multiline_quad_and_visible_appearance(tmp_path, rotation, quad):
    from deeptutor.services.pdf_backend import open_pdf_bytes

    source = _source(tmp_path, rotation)
    before = source.read_bytes()
    first = PdfRect(.1, .2, .5, .4)
    second = PdfRect(.15, .65, .65, .75)
    result = export_annotated_pdf_bytes(source, {0: [
        PdfAnnotationSpec("highlight", (first, second), (1, 1, 0), "第一段"),
        PdfAnnotationSpec("underline", (second,), (0, 0, 1), "第二段"),
        PdfAnnotationSpec("note", (), (.5, 1, .5), "复核"),
    ]})
    assert source.read_bytes() == before
    with StructureReader(result) as document:
        assert [(e.level, e.title, e.page) for e in document.toc()] == [(1, "第一章", 1), (2, "圖表", 2)]
        assert document.page_labels() == ["封面", "第1"]
        assert document.internal_links(0)[0].target_index == 1
        link, highlight, underline, note = [obj.get_object() for obj in document.page_object(0)["/Annots"]]
        assert link["/Subtype"] == "/Link"
        assert list(highlight["/QuadPoints"][:8]) == pytest.approx(quad)
        assert len(highlight["/QuadPoints"]) == 16
        assert highlight["/Contents"] == "第一段"
        assert underline["/Subtype"] == "/Underline"
        assert note["/Subtype"] == "/Text"
        assert note["/Contents"] == "复核"
        assert all(obj["/F"] & 4 for obj in (highlight, underline, note))
        appearance = highlight["/AP"]["/N"]
        state = appearance["/Resources"]["/ExtGState"]["/GS"]
        assert state["/ca"] == pytest.approx(.35)
        assert state["/BM"] == "/Multiply"
        assert appearance.get_data().count(b"h f") == 2
    # A real renderer must paint the mark at the original visual location.
    with open_pdf_bytes(result) as doc:
        pixels = doc[0].render_png(dpi=72)
    with Image.open(io.BytesIO(pixels)) as im:
        w, h = im.size
        r, g, b = im.convert("RGB").getpixel((round(.3*w), round(.3*h)))
        assert r > 235 and g > 235 and 80 < b < 230
        assert min(im.convert("RGB").getpixel((round(.85*w), round(.48*h)))) > 245


def test_repair_crop_uses_intrinsic_unrotated_units_and_sets_absolute_rotation(tmp_path):
    src = _source(tmp_path, 90)
    assert export_annotated_pdf_bytes(src, {}) == src.read_bytes()
    dst = tmp_path / "crop.pdf"
    write_cropped_single_page_pdf(src, 0, crop_norm=PdfRect(.1, .2, .5, .4),
                                  rotation_deg=270, dst_path=dst)
    with StructureReader(dst) as cropped:
        assert len(cropped.reader.pages) == 1
        geometry = cropped.inspect_geometry(0)
        assert geometry.rotation == 270
        assert geometry.crop_box == pytest.approx((70, 90, 150, 110))
    with StructureReader(src) as original:
        assert original.inspect_geometry(0).crop_box == (50, 30, 250, 130)


def test_nested_xobjects_dedup_filter_and_preserve_jpeg_and_mask_bytes(tmp_path, monkeypatch):
    writer = PdfWriter()
    path = tmp_path / "figures.pdf"
    out = io.BytesIO()
    Image.new("RGB", (100, 80), "blue").save(out, format="JPEG")
    jpeg = out.getvalue()

    def raster(w, h, content, filter_name=None):
        obj = DecodedStreamObject()
        obj.set_data(content)
        obj.update(_dictionary(Type=NameObject("/XObject"), Subtype=NameObject("/Image"),
                               Width=NumberObject(w), Height=NumberObject(h),
                               BitsPerComponent=NumberObject(8), ColorSpace=NameObject("/DeviceRGB")))
        if filter_name:
            obj[NameObject("/Filter")] = NameObject(filter_name)
        return obj

    mask_bytes = b"\xff" * (100 * 80)
    mask = raster(100, 80, mask_bytes)
    mask[NameObject("/ColorSpace")] = NameObject("/DeviceGray")
    figure = raster(100, 80, jpeg, "/DCTDecode")
    figure[NameObject("/SMask")] = writer._add_object(mask)
    figure_ref = writer._add_object(figure)
    tiny = writer._add_object(raster(1, 1, b"\x00\x00\x00"))
    form = DecodedStreamObject()
    form.set_data(b"/Picture Do")
    form.update(_dictionary(Type=NameObject("/XObject"), Subtype=NameObject("/Form"),
                            BBox=RectangleObject((0, 0, 100, 80)),
                            Resources=_dictionary(XObject=_dictionary(Picture=figure_ref, Again=figure_ref))))
    form_ref = writer._add_object(form)
    for _ in range(2):
        page = writer.add_blank_page(300, 200)
        page[NameObject("/Resources")] = _dictionary(XObject=_dictionary(F=form_ref, Small=tiny))
    writer.write(path)
    writer.close()

    def no_decode(self):
        pytest.fail("JPEG, small image and SMask streams must stay encoded during this walk")

    monkeypatch.setattr(EncodedStreamObject, "get_data", no_decode)
    with StructureReader(path) as document:
        for index in range(2):
            images = document.extract_images_lowmem(index)
            assert [(image.xref, image.ext, image.data) for image in images] == [(figure_ref.idnum, ".jpg", jpeg)]
            assert document.image_raw_hashes(index) == sorted(hashlib.sha256(buf).hexdigest()
                                                             for buf in (b"\x00"*3, jpeg, mask_bytes))
