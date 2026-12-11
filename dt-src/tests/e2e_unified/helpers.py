"""Opaque-box E2E test helpers for HTTP, WebSocket, PDF, ZIP/OOXML, and ReadingStore."""

from __future__ import annotations

import base64
from contextlib import nullcontext
from io import BytesIO
import json
import re
from typing import Any, Sequence
from urllib.parse import urlencode
import uuid
import zipfile

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

_PDF_FONT_CJK = "STSong-Light"


def _ensure_cjk_font() -> str:
    if _PDF_FONT_CJK not in pdfmetrics.getRegisteredFontNames():
        try:
            pdfmetrics.registerFont(UnicodeCIDFont(_PDF_FONT_CJK))
        except Exception:
            return "Helvetica"
    return _PDF_FONT_CJK


def _pick_font(text: str) -> str:
    if any(ord(ch) > 127 for ch in text):
        return _ensure_cjk_font()
    return "Helvetica"


def _render_base_pdf(
    pages: Sequence[str],
    *,
    with_vector_rect: bool,
) -> bytes:
    buf = BytesIO()
    c = Canvas(buf, pagesize=(595, 842), invariant=1, pageCompression=1)
    c.setTitle("")
    c.setAuthor("")
    for idx, page_text in enumerate(pages):
        if idx > 0:
            c.showPage()
        c.setPageSize((595, 842))
        if idx == 0 and with_vector_rect:
            c.saveState()
            c.setStrokeColorRGB(0.1, 0.1, 0.1)
            c.setFillColorRGB(0.9, 0.9, 0.9)
            c.rect(40, 620, 180, 90, fill=1, stroke=1)
            c.restoreState()
        font_name = _pick_font(page_text)
        text_obj = c.beginText(48, 760)
        text_obj.setFont(font_name, 11, leading=16)
        for line in page_text.splitlines() or [""]:
            if font_name == "Helvetica":
                line = line.encode("latin-1", "replace").decode("latin-1")
            text_obj.textLine(line)
        c.drawText(text_obj)
    c.showPage()
    c.save()
    return buf.getvalue()


def _attach_ocg_layers(
    writer: PdfWriter,
    *,
    hide_off_layer: bool,
) -> None:
    ocg_vis = writer._add_object(
        DictionaryObject(
            {NameObject("/Type"): NameObject("/OCG"), NameObject("/Name"): NameObject("/Visible")}
        )
    )
    ocg_hid = writer._add_object(
        DictionaryObject(
            {NameObject("/Type"): NameObject("/OCG"), NameObject("/Name"): NameObject("/Hidden")}
        )
    )
    font_ref = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )

    page0 = writer.pages[0]
    res = page0.get("/Resources")
    res_dict = DictionaryObject(res.get_object()) if res is not None else DictionaryObject()
    fonts = res_dict.get("/Font")
    font_dict = DictionaryObject(fonts.get_object()) if fonts is not None else DictionaryObject()
    font_dict[NameObject("/F_OC")] = font_ref
    res_dict[NameObject("/Font")] = font_dict
    res_dict[NameObject("/Properties")] = DictionaryObject(
        {NameObject("/MC0"): ocg_vis, NameObject("/MC1"): ocg_hid}
    )
    page0[NameObject("/Resources")] = res_dict

    if hide_off_layer:
        overlay = DecodedStreamObject()
        overlay.set_data(
            b"\n/OC /MC0 BDC\n"
            b"BT /F_OC 11 Tf 48 160 Td (OC_VISIBLE_LAYER_TEXT) Tj ET\n"
            b"EMC\n"
            b"/OC /MC1 BDC\n"
            b"BT /F_OC 11 Tf 48 120 Td (CANARY_OFF_LAYER_SECRET) Tj ET\n"
            b"EMC\n"
        )
        overlay_ref = writer._add_object(overlay)
        existing = page0.get("/Contents")
        if isinstance(existing, ArrayObject):
            existing.append(overlay_ref)
        elif existing is not None:
            page0[NameObject("/Contents")] = ArrayObject([existing, overlay_ref])
        else:
            page0[NameObject("/Contents")] = overlay_ref

        writer._root_object[NameObject("/OCProperties")] = DictionaryObject(
            {
                NameObject("/OCGs"): ArrayObject([ocg_vis, ocg_hid]),
                NameObject("/D"): DictionaryObject(
                    {
                        NameObject("/BaseState"): NameObject("/ON"),
                        NameObject("/OFF"): ArrayObject([ocg_hid]),
                    }
                ),
            }
        )
    else:
        writer._root_object[NameObject("/OCProperties")] = DictionaryObject(
            {
                NameObject("/OCGs"): ArrayObject([ocg_vis, ocg_hid]),
                NameObject("/D"): DictionaryObject(
                    {
                        NameObject("/BaseState"): NameObject("/ON"),
                        NameObject("/OFF"): ArrayObject([]),
                    }
                ),
            }
        )


def make_pdf_bytes(
    pages_text: Sequence[str] | str,
    *,
    with_oc_off_layer: bool = False,
    with_oc_empty: bool = False,
    with_vector_rect: bool = False,
    with_metadata_author: str | None = None,
) -> bytes:
    """Generate real valid PDF bytes in memory using ReportLab and pypdf."""
    if isinstance(pages_text, str):
        pages: tuple[str, ...] = (pages_text,)
    else:
        pages = tuple(pages_text) or ("",)

    raw = _render_base_pdf(pages, with_vector_rect=with_vector_rect)
    if not (with_oc_off_layer or with_oc_empty or with_metadata_author is not None):
        return raw

    writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
    if with_oc_off_layer or with_oc_empty:
        _attach_ocg_layers(writer, hide_off_layer=with_oc_off_layer)
    if with_metadata_author is not None:
        writer.add_metadata(
            {
                "/Author": str(with_metadata_author),
                "/Creator": "Lucern-E2E-Fixture",
            }
        )
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def make_minimal_png_bytes(
    width: int = 120,
    height: int = 120,
    color: tuple[int, int, int] = (20, 40, 80),
) -> bytes:
    """Generate valid PNG bytes in memory using Pillow."""
    buf = BytesIO()
    with Image.new("RGB", (width, height), color) as img:
        img.save(buf, format="PNG")
    return buf.getvalue()


def decode_cleanroom_receipt(response: Any) -> dict[str, Any]:
    """Decode Base64URL ``X-Lucern-Cleanroom-Receipt`` response header JSON."""
    raw = response.headers.get("X-Lucern-Cleanroom-Receipt")
    if not raw:
        raise AssertionError("Missing X-Lucern-Cleanroom-Receipt response header")
    padded = raw + "=" * (-len(raw) % 4)
    decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
    return json.loads(decoded.decode("utf-8"))


def inspect_zip_for_strings(
    zip_bytes: bytes,
    forbidden_substrings: Sequence[str],
) -> dict[str, list[str]]:
    """Inspect every member of a ZIP/OOXML archive for forbidden substrings."""
    needles = [str(s) for s in forbidden_substrings if str(s)]
    if not needles:
        return {}
    hits: dict[str, list[str]] = {}
    with zipfile.ZipFile(BytesIO(zip_bytes), "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            raw = zf.read(info.filename)
            text = raw.decode("utf-8", errors="ignore")
            matched = [
                needle
                for needle in needles
                if needle in text or needle.encode("utf-8") in raw
            ]
            if matched:
                hits[info.filename] = matched
    return hits


def _ws_url_and_headers(headers: dict[str, str] | None) -> tuple[str, dict[str, str]]:
    hdrs = dict(headers or {})
    token = ""
    for key, val in hdrs.items():
        if key.lower() == "authorization" and str(val).lower().startswith("bearer "):
            token = str(val)[7:].strip()
            break
    if token:
        return f"/ws?{urlencode({'token': token})}", hdrs
    return "/ws", hdrs


def ws_turn(
    client: Any,
    content: str,
    *,
    capability: str = "chat",
    session_id: str | None = None,
    reading_material_id: str | None = None,
    pedagogy_turn: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    max_frames: int = 1000,
    **extra_fields: Any,
) -> dict[str, Any]:
    """Execute one WebSocket ``/ws`` v2.0 turn and return frames, done frame, and joined text."""
    url, ws_headers = _ws_url_and_headers(headers)
    command: dict[str, Any] = {
        "type": "start_turn",
        "protocol_version": "2.0",
        "content": content,
        "capability": capability,
    }
    if session_id is not None:
        command["session_id"] = session_id
    if reading_material_id is not None:
        command["reading_material_id"] = reading_material_id
    if pedagogy_turn is not None:
        command["pedagogy_turn"] = pedagogy_turn
    for key, val in extra_fields.items():
        if val is not None:
            command[key] = val

    frames: list[dict[str, Any]] = []
    content_chunks: list[str] = []
    done_frame: dict[str, Any] | None = None

    with client.websocket_connect(url, headers=ws_headers) as ws:
        ws.send_json(command)
        for _ in range(max_frames):
            frame = ws.receive_json()
            frames.append(frame)
            ftype = frame.get("type")
            if ftype == "content":
                content_chunks.append(str(frame.get("content") or ""))
            elif ftype == "done":
                done_frame = frame
                break
            elif ftype in {"error", "protocol_error"}:
                done_frame = frame
                break

    return {
        "frames": frames,
        "done": done_frame,
        "content_text": "".join(content_chunks),
    }


def _material_scope_context(
    owner_user_id: str | None,
    workspace_id: str | None,
) -> tuple[Any, Any]:
    from deeptutor.multi_user.models import CurrentUser
    from deeptutor.multi_user.paths import local_admin_user, scope_for_user, user_context
    from deeptutor.services.workspace.context import workspace_context

    if owner_user_id == "local-admin":
        user_ctx: Any = user_context(local_admin_user())
    elif owner_user_id:
        user = CurrentUser(
            id=owner_user_id,
            username=owner_user_id,
            role="user",
            scope=scope_for_user(owner_user_id, is_admin=False),
        )
        user_ctx = user_context(user)
    else:
        user_ctx = nullcontext()

    ws_ctx: Any = workspace_context(workspace_id) if workspace_id else nullcontext()
    return user_ctx, ws_ctx


def seed_reading_material(
    e2e_env: dict[str, Any],
    *,
    title: str,
    pages_text: Sequence[str],
    material_kind: str = "textbook",
    material_id: str | None = None,
    owner_user_id: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Create a real PDF on disk and register it in ``ReadingStore`` and ``ReadingCatalogStore``."""
    from deeptutor.reading.catalog_models import IngestionStatus, SourceKind
    from deeptutor.reading.catalog_store import ReadingCatalogStore
    from deeptutor.reading.store import ReadingStore

    kind_map = {"textbook": "general", "general": "general", "paper": "paper"}
    if material_kind not in kind_map:
        raise ValueError(f"Unsupported material_kind: {material_kind!r}")
    store_kind = kind_map[material_kind]

    artifacts_dir = e2e_env["artifacts_dir"]
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", title).strip("_") or "material"
    pdf_path = artifacts_dir / f"{slug[:40]}_{uuid.uuid4().hex[:8]}.pdf"
    pdf_path.write_bytes(make_pdf_bytes(pages_text))

    user_ctx, ws_ctx = _material_scope_context(owner_user_id, workspace_id)
    with user_ctx, ws_ctx:
        store = ReadingStore()
        manifest = store.ingest(
            pdf_path,
            filename=f"{slug[:40]}.pdf",
            material_kind=store_kind,  # type: ignore[arg-type]
            classification_source="user",
        )
        resolved_id = material_id or manifest.material_id
        catalog = ReadingCatalogStore()
        catalog.upsert_material(
            content_id=manifest.material_id,
            material_id=resolved_id,
            filename=manifest.filename,
            title=title,
            source_kind=SourceKind.FILE,
            mime=manifest.mime,
            render_mode=manifest.render_mode,
            status=IngestionStatus.READY,
        )
        reading_workspace = catalog.create_workspace(
            title=title,
            material_ids=[resolved_id],
        )
        loaded = store.manifest(resolved_id)

    return {
        "material_id": resolved_id,
        "content_id": manifest.material_id,
        "reading_workspace_id": reading_workspace.workspace_id,
        "title": loaded.title,
        "material_kind": loaded.material_kind,
        "revision": loaded.revision,
        "unit_count": loaded.unit_count,
        "pdf_path": pdf_path,
        "manifest": loaded,
    }


__all__ = [
    "decode_cleanroom_receipt",
    "inspect_zip_for_strings",
    "make_minimal_png_bytes",
    "make_pdf_bytes",
    "seed_reading_material",
    "ws_turn",
]
