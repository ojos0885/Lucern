"""An isolated, opaque print group should retain its real page text."""

import io

from pypdf import PdfWriter
from pypdf.generic import (
    BooleanObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    RectangleObject,
)
import pytest

from deeptutor.services.pdf_backend import open_pdf_bytes


def _dict(**fields):
    return DictionaryObject({NameObject("/" + k): v for k, v in fields.items()})


def _article(opacity, blend):
    writer = PdfWriter()
    try:
        page = writer.add_blank_page(240, 140)
        normal = _dict(ca=FloatObject(opacity), BM=NameObject(blend))
        states = _dict(PageInk=writer._add_object(normal))
        font = _dict(
            Type=NameObject("/Font"),
            Subtype=NameObject("/Type1"),
            BaseFont=NameObject("/Helvetica"),
        )
        form = DecodedStreamObject()
        form.update(
            _dict(
                Type=NameObject("/XObject"),
                Subtype=NameObject("/Form"),
                FormType=NumberObject(1),
                BBox=RectangleObject((0, 0, 160, 70)),
                Group=_dict(
                    Type=NameObject("/Group"), S=NameObject("/Transparency"), I=BooleanObject(True)
                ),
                Resources=_dict(Font=_dict(F1=writer._add_object(font))),
            )
        )
        form.set_data(
            b"1 1 1 rg 0 0 160 70 re f 0 0 0 rg BT /F1 12 Tf 10 24 Td (Visible heading) Tj ET"
        )
        page[NameObject("/Resources")] = _dict(
            XObject=_dict(Article=writer._add_object(form)),
            ExtGState=states,
        )
        content = DecodedStreamObject()
        content.set_data(b"q 0 0 240 140 re W n 1 0 0 1 15 10 cm /PageInk gs /Article Do Q")
        page[NameObject("/Contents")] = writer._add_object(content)
        output = io.BytesIO()
        writer.write(output)
        return output.getvalue()
    finally:
        writer.close()


@pytest.mark.parametrize(
    ("opacity", "blend", "readable"),
    [
        (1.0, "/Normal", True),
        (0.75, "/Normal", False),
        (1.0, "/Overlay", False),
    ],
)
def test_isolated_form_requires_proven_plain_composition(opacity, blend, readable):
    with open_pdf_bytes(_article(opacity, blend)) as doc:
        text = doc[0].extract_text().strip()
        assert text == ("Visible heading" if readable else "")
