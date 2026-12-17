"""TARN Practice Exporter (Phase 2 · Batch 2.2).

Exports practice / mistake cards without extra third-party runtime dependencies:
1. Anki 2.1+ ``.apkg`` archive built via Python stdlib ``sqlite3`` + ``zipfile``
   with MathJax formula normalization, options A-D, explanations, KC tags, and
   source page provenance;
2. Optional ``AnkiConnect`` (``http://127.0.0.1:8765``) direct sync;
3. Clean Markdown & UTF-8 CSV exports;
4. Structured worksheet payload for frontend dual-section A4 print/PDF rendering.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import html
import io
import json
import logging
import math
import os
from pathlib import Path
import re
import sqlite3
import struct
import time
from typing import Any, Literal
from urllib.parse import unquote, urlsplit
import urllib.request
import zipfile

from deeptutor.multi_user.learning_access import (
    assigned_reading_material_ids,
    notebook_entry_acl_sql,
    notebook_entry_material_sql,
)
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .storage import _DUE_AT_SQL, _IS_UNSEEN_BANK_SQL
from .sync_identity import entry_sync_key

logger = logging.getLogger(__name__)

ExportFormat = Literal["apkg", "markdown", "csv", "worksheet_json"]
ExportScope = Literal["mistakes", "due", "all"]
ExportPreset = Literal["default", "top20_frequent"]
TOP20_FREQUENT_PRESET: ExportPreset = "top20_frequent"
TOP20_FREQUENT_LIMIT = 20

_DISPLAY_MATH_RE = re.compile(r"\$\$([\s\S]+?)\$\$")
_INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)([^$\n]+?)(?<!\$)\$(?!\$)")
_LEGACY_ANKI_DISPLAY_TEX_RE = re.compile(r"\[\$\$\]([\s\S]+?)\[/?\$\$\]")
_LEGACY_ANKI_INLINE_TEX_RE = re.compile(r"\[\$\]([^\n]+?)\[/?\$\]")

_MAX_APKG_IMAGE_BYTES = 5 * 1024 * 1024
_MAX_APKG_TOTAL_MEDIA_BYTES = 50 * 1024 * 1024
_MAX_APKG_IMAGE_DIM = 4096
_MAX_APKG_IMAGE_PIXELS = 16_000_000
_MAX_APKG_OCCLUSION_BOXES = 24
_OCCLUSION_OPTION_KEYS = ("__lucern_image_occlusion__", "__tarn_image_occlusion__")
_ALLOWED_IMAGE_MIME_TO_EXT: dict[str, str] = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
}
_DATA_IMAGE_URL_RE = re.compile(
    r"^data:(image/(?:png|jpeg|jpg|webp));base64,([A-Za-z0-9+/=\s]+)$",
    re.IGNORECASE,
)
_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)")
_HTML_IMG_RE = re.compile(r"<img\b([^>]*?)/?>", re.IGNORECASE)
_HTML_ATTR_SRC_RE = re.compile(r"""\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.IGNORECASE)
_HTML_ATTR_ALT_RE = re.compile(r"""\balt\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
_LOCAL_ATTACHMENT_URL_RE = re.compile(
    r"^(?:/api/workspaces/[^/]+)?/files/attachments/([^/?#]+)/([^/?#]+)/([^/?#]+)$"
)


def _normalize_legacy_anki_math(text: str) -> str:
    if not text:
        return ""
    step1 = _LEGACY_ANKI_DISPLAY_TEX_RE.sub(lambda m: f"$${m.group(1).strip()}$$", text)
    return _LEGACY_ANKI_INLINE_TEX_RE.sub(lambda m: f"${m.group(1).strip()}$", step1)


def latex_to_anki_mathjax(text: str) -> str:
    """Convert Markdown ``$...$`` / ``$$...$$`` (and legacy ``[$]...[$]``) to Anki MathJax."""
    if not text:
        return ""
    norm = _normalize_legacy_anki_math(text)
    step1 = _DISPLAY_MATH_RE.sub(lambda m: f"\\[{m.group(1).strip()}\\]", norm)
    return _INLINE_MATH_RE.sub(lambda m: f"\\({m.group(1).strip()}\\)", step1)


def _detect_image_mime_from_magic(raw: bytes) -> str | None:
    if len(raw) < 12:
        return None
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _probe_image_dimensions(raw: bytes, mime: str) -> tuple[int, int] | None:
    """Inspect image dimensions without trusting untrusted metadata; enforce safety bounds."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as im:
            w, h = im.size
            if w < 1 or h < 1:
                return None
            return int(w), int(h)
    except ImportError:
        pass
    except Exception:
        return None

    # Stdlib header parser fallback when Pillow is unavailable.
    if mime == "image/png" and len(raw) >= 24 and raw.startswith(b"\x89PNG\r\n\x1a\n"):
        w, h = struct.unpack(">II", raw[16:24])
        return (int(w), int(h)) if w > 0 and h > 0 else None
    if mime == "image/jpeg" and raw.startswith(b"\xff\xd8"):
        pos = 2
        n = len(raw)
        while pos + 4 <= n:
            if raw[pos] != 0xFF:
                pos += 1
                continue
            while pos < n and raw[pos] == 0xFF:
                pos += 1
            if pos >= n:
                break
            marker = raw[pos]
            pos += 1
            if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                continue
            if pos + 2 > n:
                break
            seg_len = struct.unpack(">H", raw[pos : pos + 2])[0]
            if seg_len < 2 or pos + seg_len > n:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if seg_len >= 7:
                    h, w = struct.unpack(">HH", raw[pos + 3 : pos + 7])
                    return (int(w), int(h)) if w > 0 and h > 0 else None
            pos += seg_len
    return None


def _validate_image_bytes(raw: bytes, claimed_mime: str = "") -> tuple[bytes, str] | None:
    if not raw or len(raw) > _MAX_APKG_IMAGE_BYTES:
        return None
    detected = _detect_image_mime_from_magic(raw)
    if detected is None or detected not in _ALLOWED_IMAGE_MIME_TO_EXT:
        return None
    norm_claimed = (claimed_mime or "").strip().lower()
    if norm_claimed == "image/jpg":
        norm_claimed = "image/jpeg"
    if norm_claimed and norm_claimed != detected:
        return None
    dims = _probe_image_dimensions(raw, detected)
    if dims is not None:
        w, h = dims
        if w > _MAX_APKG_IMAGE_DIM or h > _MAX_APKG_IMAGE_DIM or (w * h) > _MAX_APKG_IMAGE_PIXELS:
            return None
    return raw, detected


def _decode_safe_image_data_url(data_url: str) -> tuple[bytes, str] | None:
    text = str(data_url or "").strip()
    m = _DATA_IMAGE_URL_RE.match(text)
    if m is None:
        return None
    claimed_mime = m.group(1).lower()
    b64_payload = re.sub(r"\s+", "", m.group(2))
    if not b64_payload or len(b64_payload) > ((_MAX_APKG_IMAGE_BYTES * 4) // 3 + 16):
        return None
    try:
        raw = base64.b64decode(b64_payload, validate=True)
    except Exception:
        return None
    return _validate_image_bytes(raw, claimed_mime)


def _decode_safe_base64_image(b64_text: str, mime_type: str = "") -> tuple[bytes, str] | None:
    cleaned = re.sub(r"\s+", "", str(b64_text or "").strip())
    if not cleaned or len(cleaned) > ((_MAX_APKG_IMAGE_BYTES * 4) // 3 + 16):
        return None
    try:
        raw = base64.b64decode(cleaned, validate=True)
    except Exception:
        return None
    return _validate_image_bytes(raw, mime_type)


class _ApkgMediaBundle:
    """SHA-256 deduplicated offline media registry for Anki ``.apkg`` archives."""

    def __init__(self) -> None:
        self._by_sha256: dict[str, str] = {}
        self._media_map: dict[str, str] = {}
        self._entries: list[tuple[str, bytes]] = []
        self._total_bytes: int = 0

    def add(self, raw: bytes, ext: str, *, prefix: str = "lucern_media") -> str | None:
        clean_ext = re.sub(r"[^a-z0-9]", "", (ext or "").lower())
        clean_prefix = re.sub(r"[^a-z0-9_]", "", (prefix or "lucern_media").lower())[:24] or "lucern_media"
        if not raw or clean_ext not in {"png", "jpg", "webp", "svg"}:
            return None
        if len(raw) > _MAX_APKG_IMAGE_BYTES:
            return None
        digest = hashlib.sha256(raw).hexdigest()
        existing = self._by_sha256.get(digest)
        if existing is not None:
            return existing
        if self._total_bytes + len(raw) > _MAX_APKG_TOTAL_MEDIA_BYTES:
            logger.warning("APKG media byte budget reached; skipping additional asset")
            return None
        slot = str(len(self._entries))
        filename = f"{clean_prefix}_{digest[:16]}.{clean_ext}"
        self._by_sha256[digest] = filename
        self._media_map[slot] = filename
        self._entries.append((slot, raw))
        self._total_bytes += len(raw)
        return filename

    @property
    def media_json(self) -> str:
        return json.dumps(self._media_map, ensure_ascii=False, separators=(",", ":"))

    @property
    def entries(self) -> list[tuple[str, bytes]]:
        return self._entries


def _is_unsafe_external_or_traversal_url(url: str) -> bool:
    u = str(url or "").strip()
    if not u:
        return True
    low = u.lower()
    if low.startswith(("http://", "https://", "//", "file:", "ftp:", "javascript:", "vbscript:")):
        return True
    if ".." in u or "\\" in u or "\x00" in u:
        return True
    return False


def _resolve_authorized_answer_image(record: dict[str, Any]) -> tuple[bytes, str] | None:
    if not isinstance(record, dict):
        return None
    data_url = str(record.get("data_url") or "").strip()
    if data_url:
        return _decode_safe_image_data_url(data_url)
    url = str(record.get("url") or "").strip()
    if url.lower().startswith("data:"):
        return _decode_safe_image_data_url(url)
    b64 = str(record.get("base64") or "").strip()
    if b64:
        return _decode_safe_base64_image(b64, str(record.get("mime_type") or ""))
    if not url or _is_unsafe_external_or_traversal_url(url):
        return None
    m = _LOCAL_ATTACHMENT_URL_RE.match(url)
    if m is None:
        return None
    sid, aid, fname = (unquote(part) for part in m.groups())
    if any(".." in part or "/" in part or "\\" in part or "\x00" in part for part in (sid, aid, fname)):
        return None
    try:
        from deeptutor.services.storage.attachment_store import get_attachment_store

        path = get_attachment_store().resolve_path(
            session_id=sid, attachment_id=aid, filename=fname
        )
    except Exception:
        return None
    if path is None or not path.is_file() or path.is_symlink():
        return None
    try:
        if path.stat().st_size > _MAX_APKG_IMAGE_BYTES:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    return _validate_image_bytes(raw, str(record.get("mime_type") or ""))


def _extract_inline_images_to_bundle(
    text: str, media_bundle: _ApkgMediaBundle
) -> tuple[str, list[tuple[str, str]], str]:
    """Extract safe inline ``data:image/*`` images into *media_bundle*.

    Returns ``(text_with_placeholders, [(filename, alt)], meta_safe_text)``.
    Remote URLs (``http://``, ``https://``, ``file://``) and path-traversal image
    targets are strictly rejected and never emitted as live ``<img>`` tags.
    """
    if not text:
        return "", [], ""
    packed: list[tuple[str, str]] = []

    def _register_data_url(src: str, alt: str) -> str:
        decoded = _decode_safe_image_data_url(src)
        if decoded is None:
            return ""
        raw, mime = decoded
        ext = _ALLOWED_IMAGE_MIME_TO_EXT[mime]
        fname = media_bundle.add(raw, ext, prefix="lucern_img")
        if fname is None:
            return ""
        idx = len(packed)
        packed.append((fname, alt))
        return f"\x01APKGIMG{idx}\x01"

    # First replace Markdown inline images: ![alt](src)
    meta_text = text

    def _md_sub(match: re.Match[str]) -> str:
        alt = match.group(1) or ""
        src = (match.group(2) or "").strip()
        if src.lower().startswith("data:"):
            return _register_data_url(src, alt)
        if _is_unsafe_external_or_traversal_url(src):
            return ""
        return match.group(0)

    step1 = _MD_IMAGE_RE.sub(_md_sub, text)

    # Next replace HTML <img ... src="data:image/..."> tags (and drop external/unsafe <img> tags)
    def _html_sub(match: re.Match[str]) -> str:
        attrs = match.group(1) or ""
        src_m = _HTML_ATTR_SRC_RE.search(attrs)
        if src_m is None:
            return ""
        src = (src_m.group(1) or src_m.group(2) or src_m.group(3) or "").strip()
        alt_m = _HTML_ATTR_ALT_RE.search(attrs)
        alt = (alt_m.group(1) or alt_m.group(2) or "") if alt_m else ""
        if src.lower().startswith("data:"):
            return _register_data_url(src, alt)
        if _is_unsafe_external_or_traversal_url(src):
            return ""
        return ""

    step2 = _HTML_IMG_RE.sub(_html_sub, step1)

    # Keep LucernMeta compact and free of raw base64 blobs
    if packed or "data:image/" in meta_text.lower():
        meta_text = _MD_IMAGE_RE.sub(
            lambda m: (
                f"![{m.group(1)}](media)"
                if (m.group(2) or "").strip().lower().startswith("data:")
                else ("" if _is_unsafe_external_or_traversal_url(m.group(2)) else m.group(0))
            ),
            meta_text,
        )
        meta_text = _HTML_IMG_RE.sub("", meta_text)
    return step2, packed, meta_text


_INLINE_DATA_IMAGE_URI_RE = re.compile(
    r"data:image/[A-Za-z0-9.+-]+;base64,[A-Za-z0-9+/=\s]{16,}",
    re.IGNORECASE,
)


def _scrub_export_privacy_paths(
    value: Any,
    *,
    extra_redactions: tuple[str, ...] = (),
) -> str:
    """Scrub host paths, emails, account/owner IDs, loopback URLs/tokens, and API keys."""
    from deeptutor.notes.anki_export import scrub_export_privacy

    return scrub_export_privacy(value, extra_redactions=extra_redactions)


def _merge_redactions(*groups: tuple[str, ...]) -> tuple[str, ...]:
    merged: list[str] = []
    seen: set[str] = set()
    for grp in groups:
        for ident in grp:
            low = ident.lower()
            if low not in seen:
                seen.add(low)
                merged.append(ident)
    return tuple(merged)


def sanitize_worksheet_export_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return privacy-scrubbed copies of practice rows suitable for ``worksheet_json`` export."""
    from deeptutor.notes.anki_export import (
        EXPORT_PII_ROW_KEYS,
        extract_row_privacy_identifiers,
        scrub_export_privacy,
    )

    global_redactions = _collect_all_row_redactions(rows)

    def _scrub_value(val: Any, redactions: tuple[str, ...], *, key_name: str = "") -> Any:
        if isinstance(val, str):
            if key_name in {"image_data_url", "data_url"} and val.strip().lower().startswith("data:image/"):
                return val
            return scrub_export_privacy(val, extra_redactions=redactions)
        if isinstance(val, list):
            return [_scrub_value(elem, redactions) for elem in val]
        if isinstance(val, dict):
            return {
                str(k): _scrub_value(v, redactions, key_name=str(k))
                for k, v in val.items()
                if str(k) not in EXPORT_PII_ROW_KEYS
                and not (key_name == "options" and str(k) in _OCCLUSION_OPTION_KEYS)
            }
        return val

    cleaned_rows: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        row_redactions = _merge_redactions(extract_row_privacy_identifiers(item), global_redactions)
        out: dict[str, Any] = {}
        for k, v in item.items():
            key_str = str(k)
            if key_str in EXPORT_PII_ROW_KEYS:
                continue
            if key_str in {"sync_key", "lucern_sync_key"} and isinstance(v, str):
                clean_opts = _clean_choice_options(item.get("options"))
                out[key_str] = _safe_export_sync_key(
                    item, clean_opts, ["Lucern"], extra_redactions=row_redactions
                )
                continue
            out[key_str] = _scrub_value(v, row_redactions, key_name=key_str)
        cleaned_rows.append(out)
    return cleaned_rows


def _strip_inline_data_uris_for_text(value: Any, *, placeholder: str = "[Image]") -> str:
    """Replace inline base64 ``data:image/*`` blobs with a compact placeholder for Markdown/CSV."""
    text = str(value or "")
    if not text:
        return ""
    if "data:image/" not in text.lower():
        return text

    def _md_sub(match: re.Match[str]) -> str:
        alt = (match.group(1) or "").strip()
        src = (match.group(2) or "").strip()
        if src.lower().startswith("data:image/"):
            return f"[{alt or 'Image'}]"
        return match.group(0)

    cleaned = _MD_IMAGE_RE.sub(_md_sub, text)
    cleaned = _HTML_IMG_RE.sub(
        lambda m: placeholder if "data:image/" in (m.group(0) or "").lower() else m.group(0),
        cleaned,
    )
    cleaned = _INLINE_DATA_IMAGE_URI_RE.sub(placeholder, cleaned)
    return cleaned


def _render_card_html_with_media(
    value: Any,
    media_bundle: _ApkgMediaBundle | None = None,
    *,
    extra_redactions: tuple[str, ...] = (),
) -> tuple[str, str]:
    """Render card text to Anki HTML (MathJax ``\\(...\\)`` / ``\\[...\\]``) and pack inline media."""
    from deeptutor.notes.anki_export import markdown_to_anki_html

    raw_text = _normalize_legacy_anki_math(str(value or ""))
    if media_bundle is None:
        safe_raw = _scrub_export_privacy_paths(raw_text, extra_redactions=extra_redactions)
        return markdown_to_anki_html(safe_raw), safe_raw
    tokenized, packed, meta_text = _extract_inline_images_to_bundle(raw_text, media_bundle)
    tokenized = _scrub_export_privacy_paths(tokenized, extra_redactions=extra_redactions)
    meta_text = _scrub_export_privacy_paths(meta_text, extra_redactions=extra_redactions)
    rendered = markdown_to_anki_html(tokenized)
    if packed:
        for idx, (fname, alt) in enumerate(packed):
            clean_alt = _scrub_export_privacy_paths(alt, extra_redactions=extra_redactions) if alt else ""
            safe_alt = html.escape(clean_alt, quote=True) if clean_alt else ""
            alt_attr = f' alt="{safe_alt}"' if safe_alt else ""
            tag = f'<img src="{html.escape(fname, quote=True)}"{alt_attr}>'
            rendered = rendered.replace(f"\x01APKGIMG{idx}\x01", tag)
    return rendered, meta_text


def _html_card_text(value):
    from deeptutor.notes.anki_export import markdown_to_anki_html

    return markdown_to_anki_html(_normalize_legacy_anki_math(str(value or "")))


def _normalize_export_occlusion(raw_occ: Any) -> dict[str, Any] | None:
    """Validate and normalize an image occlusion payload for safe offline export."""
    if isinstance(raw_occ, str) and raw_occ.strip():
        try:
            raw_occ = json.loads(raw_occ)
        except ValueError:
            return None
    if not isinstance(raw_occ, dict):
        return None
    image_data_url = str(raw_occ.get("image_data_url") or "").strip()
    decoded = _decode_safe_image_data_url(image_data_url)
    if decoded is None:
        return None
    raw_boxes = raw_occ.get("boxes")
    if not isinstance(raw_boxes, list) or not raw_boxes:
        return None
    boxes: list[dict[str, Any]] = []
    for idx, box in enumerate(raw_boxes[:_MAX_APKG_OCCLUSION_BOXES]):
        if not isinstance(box, dict):
            continue
        try:
            x0 = max(0.0, min(1.0, float(box.get("x0", 0.0))))
            y0 = max(0.0, min(1.0, float(box.get("y0", 0.0))))
            x1 = max(0.0, min(1.0, float(box.get("x1", 0.0))))
            y1 = max(0.0, min(1.0, float(box.get("y1", 0.0))))
        except (TypeError, ValueError):
            continue
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        if (x1 - x0) < 0.01 or (y1 - y0) < 0.01:
            continue
        boxes.append(
            {
                "id": str(box.get("id") or f"mask_{idx + 1}")[:40],
                "x0": round(x0, 4),
                "y0": round(y0, 4),
                "x1": round(x1, 4),
                "y1": round(y1, 4),
                "label": str(box.get("label") or "").strip()[:120],
            }
        )
    if not boxes:
        return None
    mode = str(raw_occ.get("mode") or "hide_all_guess_one").strip()
    if mode not in {"hide_all_guess_one", "hide_one_guess_one", "hide_all_guess_all"}:
        mode = "hide_all_guess_one"
    active_box_id = str(raw_occ.get("active_box_id") or "").strip()[:40]
    raw_bytes, mime = decoded
    return {
        "raw_bytes": raw_bytes,
        "mime": mime,
        "boxes": boxes,
        "active_box_id": active_box_id,
        "mode": mode,
    }


def _render_occlusion_pair_pil(
    raw_bytes: bytes,
    boxes: list[dict[str, Any]],
    target_ids: set[str],
    mode: str,
) -> tuple[bytes, bytes, str]:
    """Render front (masked) and back (revealed) occlusion PNGs using Pillow."""
    from PIL import Image, ImageDraw

    with Image.open(io.BytesIO(raw_bytes)) as src:
        base = src.convert("RGBA")
    w, h = base.size
    if w > _MAX_APKG_IMAGE_DIM or h > _MAX_APKG_IMAGE_DIM or (w * h) > _MAX_APKG_IMAGE_PIXELS:
        raise ValueError("Image occlusion source exceeds safe dimension cap.")

    border_w = max(2, min(6, min(w, h) // 160))

    def _px_rect(box: dict[str, Any]) -> tuple[int, int, int, int]:
        x0 = max(0, min(w - 2, int(round(box["x0"] * w))))
        y0 = max(0, min(h - 2, int(round(box["y0"] * h))))
        x1 = max(x0 + 2, min(w - 1, int(round(box["x1"] * w))))
        y1 = max(y0 + 2, min(h - 1, int(round(box["y1"] * h))))
        return x0, y0, x1, y1

    # Front image: target box(es) in high-contrast amber-vermilion with '?', siblings masked in slate
    front_overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(front_overlay)
    for box in boxes:
        rect = _px_rect(box)
        is_target = box["id"] in target_ids
        if is_target:
            fdraw.rectangle(rect, fill=(234, 88, 12, 248), outline=(154, 52, 18, 255), width=border_w)
            cx = (rect[0] + rect[2]) // 2
            cy = (rect[1] + rect[3]) // 2
            fdraw.text((cx, cy), "?", fill=(255, 255, 255, 255), anchor="mm")
        elif mode != "hide_one_guess_one":
            fdraw.rectangle(rect, fill=(51, 65, 85, 242), outline=(30, 41, 59, 255), width=border_w)
    front_img = Image.alpha_composite(base, front_overlay).convert("RGB")
    front_buf = io.BytesIO()
    front_img.save(front_buf, format="PNG", optimize=True)

    # Back image: target box(es) UNCOVERED with crisp emerald reveal border; siblings stay masked in hide_all_guess_one
    back_overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(back_overlay)
    for box in boxes:
        rect = _px_rect(box)
        is_target = box["id"] in target_ids
        if is_target:
            bdraw.rectangle(rect, fill=(22, 163, 74, 34), outline=(22, 163, 74, 255), width=border_w + 1)
        elif mode == "hide_all_guess_one":
            bdraw.rectangle(rect, fill=(51, 65, 85, 236), outline=(30, 41, 59, 255), width=border_w)
    back_img = Image.alpha_composite(base, back_overlay).convert("RGB")
    back_buf = io.BytesIO()
    back_img.save(back_buf, format="PNG", optimize=True)

    return front_buf.getvalue(), back_buf.getvalue(), "png"


def _render_occlusion_pair_svg(
    raw_bytes: bytes,
    mime: str,
    boxes: list[dict[str, Any]],
    target_ids: set[str],
    mode: str,
) -> tuple[bytes, bytes, str]:
    """Self-contained offline SVG fallback when Pillow is unavailable (zero external URLs)."""
    dims = _probe_image_dimensions(raw_bytes, mime) or (800, 600)
    w, h = dims
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    href = f"data:{mime};base64,{b64}"

    def _build(is_front: bool) -> bytes:
        rects: list[str] = []
        for box in boxes:
            bx = round(box["x0"] * w, 2)
            by = round(box["y0"] * h, 2)
            bw = max(2.0, round((box["x1"] - box["x0"]) * w, 2))
            bh = max(2.0, round((box["y1"] - box["y0"]) * h, 2))
            is_target = box["id"] in target_ids
            if is_front:
                if is_target:
                    cx = round(bx + bw / 2, 2)
                    cy = round(by + bh / 2, 2)
                    fs = max(12, min(32, int(bh * 0.55)))
                    rects.append(
                        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" '
                        f'fill="#ea580c" fill-opacity="0.97" stroke="#9a3412" stroke-width="2" rx="3"/>'
                        f'<text x="{cx}" y="{cy}" fill="#ffffff" font-size="{fs}" font-family="sans-serif" '
                        f'font-weight="bold" text-anchor="middle" dominant-baseline="central">?</text>'
                    )
                elif mode != "hide_one_guess_one":
                    rects.append(
                        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" '
                        f'fill="#334155" fill-opacity="0.95" stroke="#1e293b" stroke-width="2" rx="3"/>'
                    )
            else:
                if is_target:
                    rects.append(
                        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" '
                        f'fill="#16a34a" fill-opacity="0.14" stroke="#16a34a" stroke-width="3" rx="3"/>'
                    )
                elif mode == "hide_all_guess_one":
                    rects.append(
                        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" '
                        f'fill="#334155" fill-opacity="0.93" stroke="#1e293b" stroke-width="2" rx="3"/>'
                    )
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<image href="{href}" x="0" y="0" width="{w}" height="{h}"/>'
            + "".join(rects)
            + "</svg>"
        )
        return svg.encode("utf-8")

    return _build(True), _build(False), "svg"


def _render_occlusion_pair(
    occ: dict[str, Any],
    target_ids: set[str],
) -> tuple[bytes, bytes, str]:
    try:
        return _render_occlusion_pair_pil(occ["raw_bytes"], occ["boxes"], target_ids, occ["mode"])
    except ImportError:
        return _render_occlusion_pair_svg(
            occ["raw_bytes"], occ["mime"], occ["boxes"], target_ids, occ["mode"]
        )


def _active_user_redactions() -> tuple[str, ...]:
    from deeptutor.notes.anki_export import extract_active_user_privacy_identifiers

    return extract_active_user_privacy_identifiers()


def _source_citation(row: dict[str, Any]) -> str:
    active_ids = _active_user_redactions()
    mat_title = _scrub_export_privacy_paths(
        str(row.get("material_title") or "").strip(), extra_redactions=active_ids
    )
    sec_title = _scrub_export_privacy_paths(
        str(row.get("section_title") or "").strip(), extra_redactions=active_ids
    )
    sec_id = str(row.get("section_id") or "").strip()
    clean_sec = re.sub(r"\s*\[bbox:[^\]]+\]", "", sec_title).strip()
    if not clean_sec and sec_id.isdigit():
        clean_sec = f"p.{sec_id}"
    if mat_title and clean_sec:
        return f"{mat_title} · {clean_sec}"
    return mat_title or clean_sec


def _imported_anki_sources(conn, rows):
    ids = [row["id"] for row in rows if row.get("origin_ref") == "practice-import"]
    if (
        not ids
        or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_anki_sources'"
        ).fetchone()
    ):
        return {}
    return {
        row["entry_id"]: {
            "deck_path": row["deck_name"].split("::"),
            "citation": row["citation"],
            "source": row["source"],
            "lucern_sync_key": row["sync_key"],
        }
        for row in conn.execute(
            "SELECT * FROM practice_anki_sources WHERE entry_id IN (SELECT value FROM json_each(?))",
            (json.dumps(ids),),
        )
    }


def _export_kc_labels(conn, ids):
    if (
        not ids
        or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_kcs'"
        ).fetchone()
    ):
        return {}
    from deeptutor.services.cognition.identity import scope_keys

    return dict(
        conn.execute(
            """SELECT kc_id, display_name FROM cognitive_kcs
           WHERE user_id=? AND workspace_id=? AND deleted_at IS NULL
             AND kc_id IN (SELECT value FROM json_each(?))""",
            (*scope_keys(None, None), json.dumps(list(ids))),
        )
    )


def compute_worksheet_id(rows: list[dict[str, Any]], *, worksheet_id: str = "") -> str:
    """Compute a deterministic worksheet ID compatible with ``worksheet_routes.py`` (``lws_...``)."""
    explicit = (worksheet_id or "").strip()
    if explicit:
        return explicit
    entry_ids = [int(item.get("id") or 0) for item in rows if int(item.get("id") or 0) > 0]
    ws_seed = ",".join(str(eid) for eid in entry_ids) or f"ws-{len(rows)}"
    return f"lws_{hashlib.sha256(ws_seed.encode('utf-8')).hexdigest()[:10]}"


def _normalize_subject_key(row: dict[str, Any]) -> str:
    subj = str(row.get("subject_id") or row.get("_subject_id") or "").strip().lower()
    if subj:
        return subj
    kc = str(
        row.get("knowledge_point_id")
        or row.get("_knowledge_point_id")
        or row.get("kc_tag")
        or ""
    ).strip().lower()
    if "." in kc:
        return kc.split(".", 1)[0].strip()
    return ""


def rank_frequent_mistakes(
    rows: list[dict[str, Any]],
    *,
    now_ts: float | None = None,
    limit: int = TOP20_FREQUENT_LIMIT,
) -> list[dict[str, Any]]:
    """Deterministically rank mistake cards by lapses, recent wrong weight & subject/KC exam frequency."""
    if not rows:
        return []
    now = float(now_ts) if now_ts is not None else time.time()
    capped = max(1, min(int(limit), 500))

    kc_counts: dict[str, int] = {}
    subject_counts: dict[str, int] = {}
    for r in rows:
        kc_key = str(
            r.get("knowledge_point_id")
            or r.get("_knowledge_point_id")
            or r.get("kc_tag")
            or ""
        ).strip().lower()
        if kc_key:
            kc_counts[kc_key] = kc_counts.get(kc_key, 0) + 1
        subj_key = _normalize_subject_key(r)
        if subj_key:
            subject_counts[subj_key] = subject_counts.get(subj_key, 0) + 1

    scored: list[tuple[tuple[float, int, float, int], dict[str, Any]]] = []
    for item in rows:
        lapses = max(0, int(item.get("lapses") or 0))
        recent_wrong_30d = max(0, int(item.get("_recent_wrong_count") or item.get("recent_wrong_count") or 0))
        recent_wrong_7d = max(0, int(item.get("_recent_wrong_7d") or item.get("recent_wrong_7d") or 0))
        attempt_count = max(1, int(item.get("_attempt_count") or item.get("attempt_count") or 1))
        is_mistake = bool(item.get("is_mistake", True))

        effective_lapses = max(
            lapses,
            recent_wrong_30d,
            (attempt_count - 1) if is_mistake else 0,
        )
        lapse_score = effective_lapses * 10.0

        last_wrong_ts = float(
            item.get("_last_wrong_at")
            or item.get("last_wrong_at")
            or item.get("_last_review_at")
            or item.get("last_review_at")
            or item.get("_updated_at")
            or item.get("updated_at")
            or item.get("_created_at")
            or item.get("created_at")
            or 0.0
        )
        if last_wrong_ts > 0:
            age_days = max(0.0, (now - last_wrong_ts) / 86400.0)
            recency_score = (6.0 / (1.0 + age_days / 7.0)) + min(4, recent_wrong_7d) * 2.5
        else:
            recency_score = min(4, recent_wrong_7d) * 2.5

        kc_key = str(
            item.get("knowledge_point_id")
            or item.get("_knowledge_point_id")
            or item.get("kc_tag")
            or ""
        ).strip().lower()
        subj_key = _normalize_subject_key(item)
        kc_freq = kc_counts.get(kc_key, 0) if kc_key else 0
        subj_freq = subject_counts.get(subj_key, 0) if subj_key else 0
        kc_freq_score = (
            (min(8.0, math.log1p(kc_freq) * 3.0) if kc_freq > 0 else 0.0)
            + (min(3.0, math.log1p(subj_freq) * 0.8) if subj_freq > 0 else 0.0)
            + (0.5 if kc_key else 0.0)
        )

        total_score = round(lapse_score + recency_score + kc_freq_score, 6)
        entry_id = int(item.get("id") or 0)
        out = {
            k: v
            for k, v in item.items()
            if not str(k).startswith("_")
        }
        out["frequency_score"] = total_score
        out["kc_frequency"] = kc_freq
        sort_key = (-total_score, -effective_lapses, -last_wrong_ts, entry_id)
        scored.append((sort_key, out))

    scored.sort(key=lambda pair: pair[0])
    return [row for _, row in scored[:capped]]


def load_export_rows(
    db_path: Path,
    *,
    scope: ExportScope = "mistakes",
    preset: ExportPreset = "default",
    entry_ids: list[int] | None = None,
    material_id: str = "",
    kc_tag: str = "",
    grade_band: str = "",
    subject_id: str = "",
    module_id: str = "",
    misconception_code: str = "",
    limit: int = 200,
    allowed_material_ids: set[str] | None = None,
    now_ts: float | None = None,
) -> list[dict[str, Any]]:
    """Query ``notebook_entries`` joined with ``practice_review_state`` for export."""
    if entry_ids == [] or not db_path.exists():
        return []
    now = float(now_ts) if now_ts is not None else time.time()
    is_top20 = preset == TOP20_FREQUENT_PRESET
    capped = max(1, min(int(limit), 500))
    effective_scope: ExportScope = "mistakes" if (is_top20 and not entry_ids) else scope
    sql_limit = max(capped, 500) if is_top20 else capped

    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        has_entries = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_entries:
            return []
        has_state = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
        ).fetchone()

        state_join = (
            "LEFT JOIN practice_review_state r ON r.entry_id = n.id"
            if has_state
            else "LEFT JOIN (SELECT NULL AS entry_id, NULL AS due_at, NULL AS review_count, "
                 "NULL AS suspended, NULL AS last_review_at, NULL AS first_wrong_at) r ON r.entry_id = n.id"
        )
        state_cols = (
            "COALESCE(r.is_mistake, CASE WHEN n.is_correct = 0 THEN 1 ELSE 0 END) AS is_mistake, "
            "COALESCE(r.lapses, 0) AS lapses, "
            "r.last_review_at AS _last_review_at, "
            "r.first_wrong_at AS _first_wrong_at"
            if has_state
            else "CASE WHEN n.is_correct = 0 THEN 1 ELSE 0 END AS is_mistake, 0 AS lapses, "
                 "NULL AS _last_review_at, NULL AS _first_wrong_at"
        )

        from .learner_model import exclude_paper_fsrs_entry_sql
        from .taxonomy import PracticeScopeFilter, build_taxonomy_scope_sql

        clauses = [
            "(n.session_id IS NULL OR s.deleted_at IS NULL)",
            exclude_paper_fsrs_entry_sql(conn, alias="n"),
        ]
        allowed = (
            allowed_material_ids
            if allowed_material_ids is not None
            else assigned_reading_material_ids()
        )
        visible, grants = notebook_entry_acl_sql(allowed, alias="n", leading_and=False)
        if visible:
            clauses.append(visible)
        params: list[Any] = list(grants)
        if entry_ids:
            placeholders = ",".join("?" for _ in entry_ids)
            clauses.append(f"n.id IN ({placeholders})")
            params.extend(int(x) for x in entry_ids)
        elif effective_scope == "mistakes":
            clauses.append(f"(NOT {_IS_UNSEEN_BANK_SQL})")
            if has_state:
                clauses.append(
                    "(COALESCE(r.is_mistake, 0) = 1 OR n.is_correct = 0) AND COALESCE(r.suspended, 0) = 0"
                )
            else:
                clauses.append("n.is_correct = 0")
        elif effective_scope == "due":
            clauses.append(
                f"(NOT {_IS_UNSEEN_BANK_SQL}) AND {_DUE_AT_SQL} <= ? AND COALESCE(r.suspended, 0) = 0"
            )
            params.append(now)

        clean_mat = (material_id or "").strip()
        if clean_mat:
            clauses.append(f"(({notebook_entry_material_sql()}) = ? OR n.material_title = ?)")
            params.extend([clean_mat, clean_mat])
        clean_kc = (kc_tag or "").strip()
        if clean_kc:
            matching = [clean_kc]
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='kc_aliases'").fetchone():
                from deeptutor.services.cognition.identity import normalize_label, scope_keys

                matching.extend(
                    row[0]
                    for row in conn.execute(
                        """SELECT kc_id FROM kc_aliases WHERE user_id=? AND workspace_id=? AND alias_norm=?""",
                        (*scope_keys(None, None), normalize_label(clean_kc)),
                    )
                )
            clauses.append("n.knowledge_point_id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(matching))

        tax_scope = PracticeScopeFilter(
            grade_band=grade_band,
            subject_id=subject_id,
            module_id=module_id,
            misconception_code=misconception_code,
        )
        tax_sql, tax_params = build_taxonomy_scope_sql(
            conn, tax_scope, alias="n", leading_and=False
        )
        if tax_sql:
            clauses.append(tax_sql)
            params.extend(tax_params)

        order_clause = (
            "COALESCE(r.lapses, 0) DESC, COALESCE(n.attempt_count, 0) DESC, n.updated_at DESC, n.id ASC"
            if is_top20 and has_state
            else "n.updated_at DESC, n.id DESC"
        )
        sql = f"""
            SELECT n.*, {state_cols}
            FROM notebook_entries n LEFT JOIN sessions s ON s.id = n.session_id
            {state_join}
            WHERE {" AND ".join(clauses)}
            ORDER BY {order_clause}
            LIMIT ?
        """
        params.append(sql_limit)
        raw_rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        labels = _export_kc_labels(conn, {row["knowledge_point_id"] for row in raw_rows})
        anki_sources = _imported_anki_sources(conn, raw_rows)
        staged_occlusions: dict[int, dict[str, Any]] = {}
        recent_wrong_stats: dict[int, tuple[int, int, float]] = {}
        row_ids = [int(r["id"]) for r in raw_rows if r.get("id") is not None]
        if (
            is_top20
            and row_ids
            and conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
            ).fetchone()
        ):
            ev_cols = {
                str(c[1])
                for c in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
            }
            undone_guard = "AND undone_at IS NULL" if "undone_at" in ev_cols else ""
            cutoff_30d = now - 30.0 * 86400.0
            cutoff_7d = now - 7.0 * 86400.0
            for ev_row in conn.execute(
                f"""SELECT entry_id,
                           SUM(CASE WHEN reviewed_at >= ? THEN 1 ELSE 0 END) AS wrong_30d,
                           SUM(CASE WHEN reviewed_at >= ? THEN 1 ELSE 0 END) AS wrong_7d,
                           MAX(reviewed_at) AS last_wrong_at
                    FROM practice_review_events
                    WHERE entry_id IN (SELECT value FROM json_each(?))
                      AND rating = 'again'
                      {undone_guard}
                    GROUP BY entry_id""",  # nosec B608
                (cutoff_30d, cutoff_7d, json.dumps(row_ids)),
            ):
                recent_wrong_stats[int(ev_row["entry_id"])] = (
                    int(ev_row["wrong_30d"] or 0),
                    int(ev_row["wrong_7d"] or 0),
                    float(ev_row["last_wrong_at"] or 0.0),
                )
        if (
            row_ids
            and conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_staged_cards'"
            ).fetchone()
        ):
            cols = {
                str(c[1])
                for c in conn.execute("PRAGMA table_info(practice_staged_cards)").fetchall()
            }
            if {"committed_entry_id", "occlusion_json"} <= cols:
                for st_row in conn.execute(
                    """SELECT committed_entry_id, occlusion_json
                       FROM practice_staged_cards
                       WHERE committed_entry_id IN (SELECT value FROM json_each(?))
                         AND TRIM(COALESCE(occlusion_json, '')) != ''""",
                    (json.dumps(row_ids),),
                ):
                    try:
                        parsed_occ = json.loads(st_row["occlusion_json"])
                        if isinstance(parsed_occ, dict):
                            staged_occlusions[int(st_row["committed_entry_id"])] = parsed_occ
                    except ValueError:
                        continue

    normalized: list[dict[str, Any]] = []
    for row in raw_rows:
        raw_opts = row.get("options") or row.get("options_json")
        opts: dict[str, str] = {}
        occlusion: dict[str, Any] | None = None
        if isinstance(raw_opts, str) and raw_opts.strip():
            try:
                parsed = json.loads(raw_opts)
                if isinstance(parsed, dict):
                    for occ_key in _OCCLUSION_OPTION_KEYS:
                        if occ_key in parsed and isinstance(parsed[occ_key], dict):
                            occlusion = parsed[occ_key]
                    opts = {
                        str(k): str(v)
                        for k, v in parsed.items()
                        if str(k) not in _OCCLUSION_OPTION_KEYS
                    }
            except ValueError:
                opts = {}
        elif isinstance(raw_opts, dict):
            for occ_key in _OCCLUSION_OPTION_KEYS:
                if occ_key in raw_opts and isinstance(raw_opts[occ_key], dict):
                    occlusion = raw_opts[occ_key]
            opts = {
                str(k): str(v)
                for k, v in raw_opts.items()
                if str(k) not in _OCCLUSION_OPTION_KEYS
            }

        if occlusion is None:
            occlusion = staged_occlusions.get(int(row["id"]))

        raw_ans_imgs = row.get("user_answer_images") or row.get("user_answer_images_json")
        user_answer_images: list[dict[str, Any]] = []
        if isinstance(raw_ans_imgs, str) and raw_ans_imgs.strip():
            try:
                parsed_imgs = json.loads(raw_ans_imgs)
                if isinstance(parsed_imgs, list):
                    user_answer_images = [img for img in parsed_imgs if isinstance(img, dict)]
            except ValueError:
                user_answer_images = []
        elif isinstance(raw_ans_imgs, list):
            user_answer_images = [img for img in raw_ans_imgs if isinstance(img, dict)]

        eid = int(row["id"])
        w30, w7, last_wrong = recent_wrong_stats.get(eid, (0, 0, 0.0))
        entry_dict: dict[str, Any] = {
            "id": eid,
            "sync_key": entry_sync_key(row),
            "source": str(row.get("source") or ""),
            "question": str(row.get("question") or "").strip(),
            "question_type": str(
                row.get("question_type")
                or ("image_occlusion" if occlusion is not None else ("choice" if opts else "short_answer"))
            ),
            "options": opts,
            "correct_answer": str(row.get("correct_answer") or "").strip(),
            "explanation": str(row.get("explanation") or "").strip(),
            "user_answer": str(row.get("user_answer") or "").strip(),
            "kc_tag": labels.get(row["knowledge_point_id"])
            or str(row.get("knowledge_point_id") or "").strip(),
            "citation": _source_citation(row),
            **anki_sources.get(row["id"], {}),
            "lapses": int(row.get("lapses") or 0),
            "is_mistake": bool(row.get("is_mistake")),
            **({"occlusion": occlusion} if occlusion is not None else {}),
            **({"user_answer_images": user_answer_images} if user_answer_images else {}),
        }
        if is_top20:
            entry_dict["_knowledge_point_id"] = str(row.get("knowledge_point_id") or "").strip()
            entry_dict["_subject_id"] = str(row.get("subject_id") or "").strip()
            entry_dict["_attempt_count"] = int(row.get("attempt_count") or 1)
            entry_dict["_updated_at"] = float(row.get("updated_at") or 0.0)
            entry_dict["_created_at"] = float(row.get("created_at") or 0.0)
            entry_dict["_last_review_at"] = float(row.get("_last_review_at") or 0.0)
            entry_dict["_recent_wrong_count"] = w30
            entry_dict["_recent_wrong_7d"] = w7
            entry_dict["_last_wrong_at"] = last_wrong
        normalized.append(entry_dict)
    valid = [r for r in normalized if r["question"]]
    if is_top20:
        return rank_frequent_mistakes(valid, now_ts=now, limit=min(capped, TOP20_FREQUENT_LIMIT))
    return valid


def list_export_filters(
    db_path: Path, *, allowed_material_ids: set[str] | None = None
) -> dict[str, Any]:
    """Return available textbooks/materials, knowledge-point tags, and active counts for scoped export."""
    if not db_path.exists():
        return {"materials": [], "kcs": [], "mistake_count": 0, "total_count": 0}
    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        has_entries = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_entries:
            return {"materials": [], "kcs": [], "mistake_count": 0, "total_count": 0}
        has_state = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
        ).fetchone()
        allowed = (
            allowed_material_ids
            if allowed_material_ids is not None
            else assigned_reading_material_ids()
        )
        from .learner_model import exclude_paper_fsrs_entry_sql

        acl_sql, bindings = notebook_entry_acl_sql(allowed, alias="n")
        paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
        material = notebook_entry_material_sql()
        mat_rows = conn.execute(
            # The material expression and grant clauses use fixed columns and bind material IDs.
            f"""
            SELECT
                CASE WHEN ({material}) != '' THEN ({material}) ELSE TRIM(n.material_title) END AS mat_key,
                MAX(CASE WHEN TRIM(COALESCE(n.material_title, '')) != '' THEN TRIM(n.material_title) ELSE ({material}) END) AS title,
                COUNT(*) AS cnt
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE (({material}) != '' OR TRIM(COALESCE(n.material_title, '')) != '')
              AND (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND {paper_guard}
              {acl_sql}
            GROUP BY mat_key
            ORDER BY cnt DESC, title ASC
            LIMIT 80
            """,  # nosec B608
            bindings,
        ).fetchall()
        kc_rows = conn.execute(
            # The material expression and grant clauses use fixed columns and bind material IDs.
            f"""
            SELECT TRIM(n.knowledge_point_id) AS tag, COUNT(*) AS cnt
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE TRIM(COALESCE(n.knowledge_point_id, '')) != ''
              AND (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND {paper_guard}
              {acl_sql}
            GROUP BY tag
            ORDER BY cnt DESC, tag ASC
            LIMIT 120
            """,  # nosec B608
            bindings,
        ).fetchall()
        labels = _export_kc_labels(conn, [row["tag"] for row in kc_rows])
        total_count = int(
            conn.execute(
                f"""
                SELECT COUNT(*)
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE TRIM(COALESCE(n.question, '')) != ''
                  AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                  AND {paper_guard}
                  {acl_sql}
                """,  # nosec B608
                bindings,
            ).fetchone()[0]
        )
        state_join = (
            "LEFT JOIN practice_review_state r ON r.entry_id = n.id"
            if has_state
            else "LEFT JOIN (SELECT NULL AS entry_id, NULL AS is_mistake, NULL AS suspended) r ON r.entry_id = n.id"
        )
        mistake_clause = (
            "(COALESCE(r.is_mistake, 0) = 1 OR n.is_correct = 0) AND COALESCE(r.suspended, 0) = 0"
            if has_state
            else "n.is_correct = 0"
        )
        mistake_count = int(
            conn.execute(
                f"""
                SELECT COUNT(*)
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                {state_join}
                WHERE TRIM(COALESCE(n.question, '')) != ''
                  AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                  AND {paper_guard}
                  AND (NOT {_IS_UNSEEN_BANK_SQL})
                  AND {mistake_clause}
                  {acl_sql}
                """,  # nosec B608
                bindings,
            ).fetchone()[0]
        )
    active_ids = _active_user_redactions()
    return {
        "materials": [
            {
                "id": str(r["mat_key"]),
                "title": _scrub_export_privacy_paths(str(r["title"]), extra_redactions=active_ids),
                "count": int(r["cnt"]),
            }
            for r in mat_rows
            if r["mat_key"]
        ],
        "kcs": [
            {
                "tag": _scrub_export_privacy_paths(
                    labels.get(r["tag"]) or str(r["tag"]), extra_redactions=active_ids
                ),
                "count": int(r["cnt"]),
            }
            for r in kc_rows
            if r["tag"]
        ],
        "mistake_count": mistake_count,
        "total_count": total_count,
    }


def _stable_int_id(seed: str, bits: int = 46) -> int:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    val = int.from_bytes(digest[:8], "big") & ((1 << bits) - 1)
    return max(1_000_000, val)


def _clean_choice_options(raw_opts: Any) -> dict[str, str]:
    if not isinstance(raw_opts, dict):
        return {}
    return {
        str(k): str(v)
        for k, v in raw_opts.items()
        if str(k) not in _OCCLUSION_OPTION_KEYS and isinstance(v, str)
    }


def _extract_row_occlusion(item: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Return normalized occlusion payload (if any) and sanitized choice options."""
    raw_opts = item.get("options") or {}
    clean_opts: dict[str, str] = {}
    occ_candidate: Any = item.get("occlusion") or item.get("occlusion_json")
    if isinstance(raw_opts, dict):
        for k, v in raw_opts.items():
            if str(k) in _OCCLUSION_OPTION_KEYS:
                if occ_candidate is None:
                    occ_candidate = v
            else:
                clean_opts[str(k)] = str(v)
    return _normalize_export_occlusion(occ_candidate), clean_opts


_SAFE_SYNC_KEY_RE = re.compile(r"^[a-zA-Z0-9_-]{1,128}$")


def _safe_export_sync_key(
    item: dict[str, Any],
    clean_opts: dict[str, str],
    path: list[str],
    *,
    extra_redactions: tuple[str, ...] = (),
) -> str:
    candidate = str(item.get("lucern_sync_key") or item.get("sync_key") or "").strip()
    if (
        candidate
        and _SAFE_SYNC_KEY_RE.fullmatch(candidate)
        and not candidate.lower().startswith("sk-")
        and not re.match(r"^(?:owner|user|usr|acct|uid)_[A-Za-z0-9_-]{6,}$", candidate, re.IGNORECASE)
        and _scrub_export_privacy_paths(candidate, extra_redactions=extra_redactions) == candidate
    ):
        return candidate
    return entry_sync_key(
        {
            **item,
            "options": clean_opts,
            "origin_ref": item.get("origin_ref") or "::".join(path),
        }
    )


def _collect_all_row_redactions(rows: list[dict[str, Any]]) -> tuple[str, ...]:
    from deeptutor.notes.anki_export import (
        extract_active_user_privacy_identifiers,
        extract_row_privacy_identifiers,
    )

    found: list[str] = []
    seen: set[str] = set()
    for ident in extract_active_user_privacy_identifiers():
        low = ident.lower()
        if low not in seen:
            seen.add(low)
            found.append(ident)
    for row in rows:
        for ident in extract_row_privacy_identifiers(row):
            low = ident.lower()
            if low not in seen:
                seen.add(low)
                found.append(ident)
    return tuple(found)


def build_apkg_bytes(rows: list[dict[str, Any]], *, deck_name: str = "Lucern · Spaced Review") -> bytes:
    """Build a valid Anki 2.1+ ``.apkg`` zip bundle with lossless offline media & image occlusion."""
    from deeptutor.notes.anki_export import (
        EXPORT_PII_ROW_KEYS,
        encode_practice_metadata,
        extract_row_privacy_identifiers,
        practice_deck_path,
    )

    global_redactions = _collect_all_row_redactions(rows)
    deck_name = "::".join(
        practice_deck_path(
            _scrub_export_privacy_paths(
                deck_name or "Lucern · Spaced Review",
                extra_redactions=global_redactions,
            )
        )
    )
    now_sec = int(time.time())
    deck_id = _stable_int_id(f"tarn-deck:{deck_name}")
    model_id = _stable_int_id("tarn-note-model-v1")
    io_model_id = _stable_int_id("tarn-image-occlusion-model-v1")
    media_bundle = _ApkgMediaBundle()

    shared_css = (
        ".card { font-family: system-ui, serif; font-size: 17px; line-height: 1.6; color: #1f2328; background: #fcfbf8; padding: 16px; }\n"
        ".tarn-opts { margin-top: 10px; font-size: 15px; }\n"
        ".tarn-src { margin-top: 12px; font-size: 12px; color: #6b7280; }\n"
        ".tarn-q img, .tarn-a img { max-width: 100%; height: auto; border-radius: 6px; display: block; margin: 10px auto; }\n"
        ".tarn-io-cap { margin-bottom: 8px; font-weight: 600; }\n"
        ".tarn-ans-imgs { margin-top: 10px; }"
    )
    shared_flds = [
        {"name": name, "ord": idx, "sticky": False, "rtl": False, "font": "Arial", "size": 18, "media": []}
        for idx, name in enumerate(("Front", "Back", "Source", "LucernMeta"))
    ]

    note_model = {
        str(model_id): {
            "id": model_id,
            "name": "Lucern Study Card",
            "type": 0,
            "mod": now_sec,
            "usn": -1,
            "sortf": 0,
            "did": deck_id,
            "tmpls": [
                {
                    "name": "Card 1",
                    "ord": 0,
                    "qfmt": "<div class='tarn-q'>{{Front}}</div>",
                    "afmt": "{{FrontSide}}<hr id=answer><div class='tarn-a'>{{Back}}</div><div class='tarn-src'>{{Source}}</div>",
                    "bqfmt": "",
                    "bafmt": "",
                    "did": None,
                    "bfont": "",
                    "bsize": 0,
                }
            ],
            "flds": shared_flds,
            "css": shared_css,
            "latexPre": "",
            "latexPost": "",
            "latexsvg": False,
            "req": [[0, "all", [0]]],
            "tags": [],
            "vers": [],
        },
        str(io_model_id): {
            "id": io_model_id,
            "name": "Lucern Image Occlusion",
            "type": 0,
            "mod": now_sec,
            "usn": -1,
            "sortf": 0,
            "did": deck_id,
            "tmpls": [
                {
                    "name": "Image Occlusion",
                    "ord": 0,
                    "qfmt": "<div class='tarn-q tarn-io'>{{Front}}</div>",
                    "afmt": "<div class='tarn-a tarn-io'>{{Back}}</div><div class='tarn-src'>{{Source}}</div>",
                    "bqfmt": "",
                    "bafmt": "",
                    "did": None,
                    "bfont": "",
                    "bsize": 0,
                }
            ],
            "flds": shared_flds,
            "css": shared_css,
            "latexPre": "",
            "latexPost": "",
            "latexsvg": False,
            "req": [[0, "all", [0]]],
            "tags": [],
            "vers": [],
        },
    }

    decks = {
        "1": {"id": 1, "mod": now_sec, "name": "Default", "usn": -1, "lrnToday": [0, 0], "revToday": [0, 0], "newToday": [0, 0], "timeToday": [0, 0], "collapsed": False, "browserCollapsed": False, "desc": "", "dyn": 0, "conf": 1, "extendNew": 0, "extendRev": 0},
        str(deck_id): {"id": deck_id, "mod": now_sec, "name": deck_name, "usn": -1, "lrnToday": [0, 0], "revToday": [0, 0], "newToday": [0, 0], "timeToday": [0, 0], "collapsed": False, "browserCollapsed": False, "desc": "Exported from Lucern", "dyn": 0, "conf": 1, "extendNew": 0, "extendRev": 0},
    }
    card_decks = []
    for row in rows:
        row_redactions = _merge_redactions(extract_row_privacy_identifiers(row), global_redactions)
        raw_deck_val = row.get("deck_path", row.get("deck_name", deck_name))
        if isinstance(raw_deck_val, (list, tuple)):
            raw_deck_val = [
                _scrub_export_privacy_paths(seg, extra_redactions=row_redactions) or "Lucern"
                for seg in raw_deck_val
            ]
        else:
            raw_deck_val = (
                _scrub_export_privacy_paths(raw_deck_val, extra_redactions=row_redactions)
                or "Lucern · Spaced Review"
            )
        path = practice_deck_path(raw_deck_val)
        name = "::".join(path)
        did = _stable_int_id(f"tarn-deck:{name}")
        decks[str(did)] = {**decks[str(deck_id)], "id": did, "name": name}
        card_decks.append((did, path))
    dconf = {
        "1": {"id": 1, "mod": 0, "name": "Default", "usn": 0, "maxTaken": 60, "autoplay": True, "timer": 0, "replayq": True, "new": {"bury": False, "delays": [1, 10], "initialFactor": 2500, "ints": [1, 4, 0], "order": 1, "perDay": 20}, "rev": {"bury": False, "ease4": 1.3, "ivlFct": 1.0, "maxIvl": 36500, "perDay": 200, "hardFactor": 1.2}, "lapse": {"delays": [10], "leechAction": 1, "leechFails": 8, "minInt": 1, "mult": 0}}
    }
    conf = {"activeDecks": [deck_id], "curDeck": deck_id, "newSpread": 0, "collapseTime": 1200, "timeLim": 0, "estTimes": True, "dueCounts": True, "curModel": str(model_id), "nextPos": 1, "sortType": "noteFld", "sortBackwards": False, "addToCur": True}

    conn = sqlite3.connect(":memory:")
    try:
        conn.execute(
            "CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, scm integer not null, ver integer not null, dty integer not null, usn integer not null, ls integer not null, conf text not null, models text not null, decks text not null, dconf text not null, tags text not null)"
        )
        conn.execute(
            "CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null, usn integer not null, tags text not null, flds text not null, sfld integer not null, csum integer not null, flags integer not null, data text not null)"
        )
        conn.execute(
            "CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null, mod integer not null, usn integer not null, type integer not null, queue integer not null, due integer not null, ivl integer not null, factor integer not null, reps integer not null, lapses integer not null, left integer not null, odue integer not null, odid integer not null, flags integer not null, data text not null)"
        )
        conn.execute(
            "CREATE TABLE revlog (id integer primary key, cid integer not null, usn integer not null, ease integer not null, ivl integer not null, lastIvl integer not null, factor integer not null, time integer not null, type integer not null)"
        )
        conn.execute("CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null)")

        conn.execute(
            "INSERT INTO col VALUES (1, ?, ?, ?, 11, 0, -1, 0, ?, ?, ?, ?, '{}')",
            (
                now_sec,
                now_sec * 1000,
                now_sec * 1000,
                json.dumps(conf),
                json.dumps(note_model),
                json.dumps(decks),
                json.dumps(dconf),
            ),
        )

        seq = 0

        def _insert_note_and_card(
            *,
            note_mid: int,
            card_deck_id: int,
            guid: str,
            tag_str: str,
            front_html: str,
            back_html: str,
            src_html: str,
            lucern_meta: str,
            sfld: str,
            lapses: int,
            extra_redactions: tuple[str, ...] = (),
        ) -> None:
            nonlocal seq
            seq += 1
            flds = "\x1f".join((front_html, back_html, src_html, lucern_meta))
            note_id = now_sec * 1000 + seq * 2
            card_id = note_id + 1
            csum = int(hashlib.sha1(front_html.encode("utf-8"), usedforsecurity=False).hexdigest()[:8], 16)
            safe_sfld = _scrub_export_privacy_paths(sfld, extra_redactions=extra_redactions)[:64]
            safe_tags = _scrub_export_privacy_paths(tag_str, extra_redactions=extra_redactions)
            conn.execute(
                "INSERT INTO notes VALUES (?, ?, ?, ?, -1, ?, ?, ?, ?, 0, '')",
                (note_id, guid, note_mid, now_sec, safe_tags, flds, safe_sfld, csum),
            )
            conn.execute(
                "INSERT INTO cards VALUES (?, ?, ?, 0, ?, -1, 0, 0, ?, 0, 0, 0, ?, 0, 0, 0, 0, '')",
                (card_id, note_id, card_deck_id, now_sec, seq, lapses),
            )

        for idx, item in enumerate(rows, 1):
            card_deck_id, path = card_decks[idx - 1]
            row_redactions = _merge_redactions(extract_row_privacy_identifiers(item), global_redactions)
            occ, clean_opts = _extract_row_occlusion(item)
            sync_key = _safe_export_sync_key(item, clean_opts, path, extra_redactions=row_redactions)
            clean_citation = _scrub_export_privacy_paths(
                item.get("citation") or "", extra_redactions=row_redactions
            )
            src_html = html.escape(clean_citation) if clean_citation else ""
            clean_kc_tag = _scrub_export_privacy_paths(
                item.get("kc_tag") or "", extra_redactions=row_redactions
            ).strip()
            clean_tag_base = re.sub(
                r"\[(?:redacted(?:-[a-z]+)?|local-url|local-path)\]",
                " ",
                clean_kc_tag,
                flags=re.IGNORECASE,
            ).strip()
            clean_tag = re.sub(r"\s+", "_", clean_tag_base) if clean_tag_base else "Lucern"
            clean_source = _scrub_export_privacy_paths(
                item.get("source") or "", extra_redactions=row_redactions
            )
            clean_origin_ref = _scrub_export_privacy_paths(
                item.get("origin_ref") or "", extra_redactions=row_redactions
            )
            clean_mat_title = _scrub_export_privacy_paths(
                item.get("material_title") or "", extra_redactions=row_redactions
            )
            clean_sec_title = _scrub_export_privacy_paths(
                item.get("section_title") or "", extra_redactions=row_redactions
            )
            lapses = int(item.get("lapses") or 0)
            sanitized_base_item = {
                k: v for k, v in item.items() if str(k) not in EXPORT_PII_ROW_KEYS
            }

            if occ is not None:
                boxes = occ["boxes"]
                mode = occ["mode"]
                active_id = occ["active_box_id"]
                matched_active = [b for b in boxes if active_id and b["id"] == active_id]

                # Fan out multi-box cards without a pinned active_box_id into Hide-All-Test-One cards.
                if mode == "hide_all_guess_all":
                    card_targets: list[tuple[set[str], str, int]] = [
                        (
                            {b["id"] for b in boxes},
                            item.get("correct_answer")
                            or " / ".join(b["label"] or f"#{i + 1}" for i, b in enumerate(boxes)),
                            0,
                        )
                    ]
                elif matched_active:
                    target_box = matched_active[0]
                    card_targets = [
                        (
                            {target_box["id"]},
                            item.get("correct_answer") or target_box["label"] or "—",
                            0,
                        )
                    ]
                else:
                    card_targets = [
                        (
                            {box["id"]},
                            box["label"] or item.get("correct_answer") or f"#{b_idx}",
                            b_idx,
                        )
                        for b_idx, box in enumerate(boxes, 1)
                    ]

                q_html, meta_q = _render_card_html_with_media(
                    item.get("question") or "", media_bundle, extra_redactions=row_redactions
                )
                exp_html, meta_exp = _render_card_html_with_media(
                    item.get("explanation") or "", media_bundle, extra_redactions=row_redactions
                )
                multi_fanout = len(card_targets) > 1

                for target_ids, ans_label, box_ord in card_targets:
                    front_bytes, back_bytes, ext = _render_occlusion_pair(occ, target_ids)
                    front_fname = media_bundle.add(front_bytes, ext, prefix="lucern_io")
                    back_fname = media_bundle.add(back_bytes, ext, prefix="lucern_io")
                    if front_fname is None or back_fname is None:
                        continue

                    card_sync_key = f"{sync_key}_b{box_ord}" if multi_fanout else sync_key
                    safe_base_q = meta_q or _scrub_export_privacy_paths(
                        item.get("question") or "", extra_redactions=row_redactions
                    )
                    card_q = (
                        f"{safe_base_q or 'Image Occlusion'} (#{box_ord}/{len(card_targets)})"
                        if multi_fanout
                        else (safe_base_q or "Image Occlusion")
                    )
                    ans_html, meta_ans = _render_card_html_with_media(
                        ans_label, media_bundle, extra_redactions=row_redactions
                    )
                    meta_item = {
                        **sanitized_base_item,
                        "kc_tag": clean_kc_tag,
                        "source": clean_source,
                        "origin_ref": clean_origin_ref,
                        "material_title": clean_mat_title,
                        "section_title": clean_sec_title,
                        "citation": clean_citation,
                        "question_type": "image_occlusion",
                        "question": card_q[:20_000],
                        "options": {},
                        "correct_answer": meta_ans[:20_000],
                        "explanation": meta_exp[:20_000],
                    }
                    lucern_meta = encode_practice_metadata(meta_item, path, card_sync_key)

                    cap_suffix = f" ({box_ord}/{len(card_targets)})" if multi_fanout else ""
                    front_html = (
                        f"<div class='tarn-io-cap'>{q_html}{html.escape(cap_suffix)}</div>"
                        f'<img src="{html.escape(front_fname, quote=True)}" alt="Image Occlusion Question">'
                    )
                    back_parts = [
                        f'<img src="{html.escape(back_fname, quote=True)}" alt="Image Occlusion Answer">',
                    ]
                    if ans_html:
                        back_parts.append(f"<div><strong>Answer:</strong> {ans_html}</div>")
                    if exp_html:
                        back_parts.append(f"<div style='margin-top:8px'>{exp_html}</div>")
                    back_html = "".join(back_parts)

                    guid = (
                        f"lc_{sync_key[:13]}_b{box_ord}"
                        if multi_fanout
                        else ("lc_" + sync_key[:16])
                    )
                    sk_tag = f"lucern::sk_{card_sync_key}"
                    tag_str = f" {clean_tag} image_occlusion {sk_tag} "
                    _insert_note_and_card(
                        note_mid=io_model_id,
                        card_deck_id=card_deck_id,
                        guid=guid,
                        tag_str=tag_str,
                        front_html=front_html,
                        back_html=back_html,
                        src_html=src_html,
                        lucern_meta=lucern_meta,
                        sfld=card_q,
                        lapses=lapses,
                        extra_redactions=row_redactions,
                    )
                continue

            q_html, meta_q = _render_card_html_with_media(
                item["question"], media_bundle, extra_redactions=row_redactions
            )
            front_parts = [q_html]
            meta_opts: dict[str, str] = {}
            if clean_opts:
                opt_lines = []
                for k, v in sorted(clean_opts.items()):
                    opt_html, meta_opt_v = _render_card_html_with_media(
                        v, media_bundle, extra_redactions=row_redactions
                    )
                    meta_opts[k] = meta_opt_v[:20_000]
                    opt_lines.append(f"<div><strong>{html.escape(k)}.</strong> {opt_html}</div>")
                front_parts.append(f"<div class='tarn-opts'>{''.join(opt_lines)}</div>")
            front_html = "".join(front_parts)

            back_parts = []
            ans_html, meta_ans = _render_card_html_with_media(
                item.get("correct_answer") or "", media_bundle, extra_redactions=row_redactions
            )
            exp_html, meta_exp = _render_card_html_with_media(
                item.get("explanation") or "", media_bundle, extra_redactions=row_redactions
            )
            if ans_html:
                back_parts.append(f"<div><strong>Answer:</strong> {ans_html}</div>")
            if exp_html:
                back_parts.append(f"<div style='margin-top:8px'>{exp_html}</div>")

            # Pack authorized user_answer_images into local media bundle (rejecting remote/unsafe URLs)
            packed_ans_imgs: list[str] = []
            for img_rec in item.get("user_answer_images") or ():
                resolved = _resolve_authorized_answer_image(img_rec)
                if resolved is None:
                    continue
                raw_img, mime = resolved
                ext = _ALLOWED_IMAGE_MIME_TO_EXT[mime]
                fname = media_bundle.add(raw_img, ext, prefix="lucern_ans")
                if fname is not None:
                    alt = html.escape(
                        _scrub_export_privacy_paths(
                            str(img_rec.get("filename") or "Answer image"),
                            extra_redactions=row_redactions,
                        ),
                        quote=True,
                    )
                    packed_ans_imgs.append(
                        f'<img src="{html.escape(fname, quote=True)}" alt="{alt}">'
                    )
            if packed_ans_imgs:
                back_parts.append(f"<div class='tarn-ans-imgs'>{''.join(packed_ans_imgs)}</div>")
            back_html = "".join(back_parts) or "—"

            meta_item = {
                **sanitized_base_item,
                "kc_tag": clean_kc_tag,
                "source": clean_source,
                "origin_ref": clean_origin_ref,
                "material_title": clean_mat_title,
                "section_title": clean_sec_title,
                "citation": clean_citation,
                "question": (
                    meta_q
                    or _scrub_export_privacy_paths(item["question"], extra_redactions=row_redactions)
                )[:20_000],
                "options": meta_opts,
                "correct_answer": meta_ans[:20_000],
                "explanation": meta_exp[:20_000],
            }
            lucern_meta = encode_practice_metadata(meta_item, path, sync_key)

            guid = "lc_" + sync_key[:16]
            sk_tag = f"lucern::sk_{sync_key}"
            tag_str = f" {clean_tag} {sk_tag} "
            _insert_note_and_card(
                note_mid=model_id,
                card_deck_id=card_deck_id,
                guid=guid,
                tag_str=tag_str,
                front_html=front_html,
                back_html=back_html,
                src_html=src_html,
                lucern_meta=lucern_meta,
                sfld=meta_q or item["question"],
                lapses=lapses,
                extra_redactions=row_redactions,
            )
        conn.commit()
        anki_bytes = conn.serialize()
    finally:
        conn.close()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("collection.anki2", anki_bytes)
        zf.writestr("media", media_bundle.media_json)
        for slot, blob in media_bundle.entries:
            zf.writestr(slot, blob)
    return buf.getvalue()


def build_markdown_export(rows: list[dict[str, Any]], *, title: str = "Lucern 错题与间隔复习汇编") -> str:
    from deeptutor.notes.anki_export import extract_row_privacy_identifiers

    global_redactions = _collect_all_row_redactions(rows)

    def _clean_text(val: Any, redactions: tuple[str, ...] = global_redactions) -> str:
        return _scrub_export_privacy_paths(
            _strip_inline_data_uris_for_text(val), extra_redactions=redactions
        )

    lines = [f"# {_clean_text(title, global_redactions)}", ""]
    for idx, item in enumerate(rows, 1):
        row_redactions = _merge_redactions(extract_row_privacy_identifiers(item), global_redactions)
        lines.append(f"## {idx}. {_clean_text(item['question'], row_redactions)}")
        choice_opts = _clean_choice_options(item.get("options"))
        if choice_opts:
            lines.append("")
            for k, v in sorted(choice_opts.items()):
                lines.append(f"- **{k}.** {_clean_text(v, row_redactions)}")
        lines.append("")
        clean_cite = _clean_text(item.get("citation"), row_redactions)
        if clean_cite:
            lines.append(f"- **出处**：{clean_cite}")
        if item.get("kc_tag"):
            lines.append(f"- **考点标签**：`{_clean_text(item['kc_tag'], row_redactions)}`")
        lines.append(f"- **标准答案**：{_clean_text(item.get('correct_answer'), row_redactions) or '—'}")
        clean_exp = _clean_text(item.get("explanation"), row_redactions)
        if clean_exp:
            lines.append(f"- **解析**：{clean_exp}")
        lines.append("")
    return "\n".join(lines)


def _neutralize_csv_cell(value: Any) -> Any:
    """BUG-19 + R7-LOW-01: Defense-in-depth neutralization against spreadsheet formula/CSV injection on export."""
    if not isinstance(value, str) or not value:
        return value
    if value[0] in {"=", "+", "-", "@", "\t", "\r"} or value.lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"}:
        return "'" + value
    return value


def build_csv_export(rows: list[dict[str, Any]]) -> str:
    from deeptutor.notes.anki_export import extract_row_privacy_identifiers

    global_redactions = _collect_all_row_redactions(rows)

    def _clean_text(val: Any, redactions: tuple[str, ...] = global_redactions) -> str:
        return _scrub_export_privacy_paths(
            _strip_inline_data_uris_for_text(val), extra_redactions=redactions
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "question", "options", "correct_answer", "explanation", "kc_tag", "source"])
    for item in rows:
        row_redactions = _merge_redactions(extract_row_privacy_identifiers(item), global_redactions)
        choice_opts = _clean_choice_options(item.get("options"))
        opts_str = " | ".join(
            f"{k}. {_clean_text(v, row_redactions)}" for k, v in sorted(choice_opts.items())
        )
        writer.writerow(
            [
                _neutralize_csv_cell(item["id"]),
                _neutralize_csv_cell(_clean_text(item["question"], row_redactions)),
                _neutralize_csv_cell(opts_str),
                _neutralize_csv_cell(_clean_text(item.get("correct_answer"), row_redactions)),
                _neutralize_csv_cell(_clean_text(item.get("explanation"), row_redactions)),
                _neutralize_csv_cell(_clean_text(item.get("kc_tag"), row_redactions)),
                _neutralize_csv_cell(_clean_text(item.get("citation"), row_redactions)),
            ]
        )
    return buf.getvalue()


class _NoAnkiRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def push_to_anki_connect(
    rows: list[dict[str, Any]],
    *,
    deck_name: str = "Lucern::Spaced Review",
    endpoint: str = "http://127.0.0.1:8765",
) -> dict[str, Any]:
    """Push cards directly to a running local desktop Anki via AnkiConnect (127.0.0.1:8765)."""
    parsed = urlsplit(endpoint)
    allowed_ports = {8765}
    raw_extra_port = os.environ.get("DEEPTUTOR_ANKI_CONNECT_PORT", "").strip()
    if raw_extra_port.isdigit():
        allowed_ports.add(int(raw_extra_port))
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in allowed_ports
        or (parsed.path not in {"", "/"})
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "AnkiConnect endpoint must be http://127.0.0.1:8765 (or configured DEEPTUTOR_ANKI_CONNECT_PORT) with root path '/'."
        )
    safe_endpoint = f"http://{parsed.hostname}:{parsed.port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoAnkiRedirects())

    def _rpc(action: str, params: dict[str, Any] | None = None) -> Any:
        body = json.dumps({"action": action, "version": 6, "params": params or {}}).encode("utf-8")
        req = urllib.request.Request(
            safe_endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req, timeout=4.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if payload.get("error"):
            raise RuntimeError(str(payload["error"]))
        return payload.get("result")

    from deeptutor.notes.anki_export import extract_row_privacy_identifiers

    global_redactions = _collect_all_row_redactions(rows)
    clean_deck_name = _scrub_export_privacy_paths(deck_name, extra_redactions=global_redactions)
    _rpc("createDeck", {"deck": clean_deck_name})
    notes = []
    for item in rows:
        row_redactions = _merge_redactions(extract_row_privacy_identifiers(item), global_redactions)
        front = _html_card_text(
            _scrub_export_privacy_paths(item["question"], extra_redactions=row_redactions)
        )
        choice_opts = _clean_choice_options(item.get("options"))
        if choice_opts:
            opts = "".join(
                f"<div><strong>{html.escape(k)}.</strong> "
                f"{_html_card_text(_scrub_export_privacy_paths(v, extra_redactions=row_redactions))}</div>"
                for k, v in sorted(choice_opts.items())
            )
            front = f"{front}<div style='margin-top:8px'>{opts}</div>"
        back = _html_card_text(
            _scrub_export_privacy_paths(item["correct_answer"] or "—", extra_redactions=row_redactions)
        )
        if item["explanation"]:
            back = (
                f"<strong>{back}</strong><br><br>"
                f"{_html_card_text(_scrub_export_privacy_paths(item['explanation'], extra_redactions=row_redactions))}"
            )
        clean_cite = _scrub_export_privacy_paths(item.get("citation") or "", extra_redactions=row_redactions)
        if clean_cite:
            back = f"{back}<br><small>{html.escape(clean_cite)}</small>"
        sync_key = _safe_export_sync_key(
            item, choice_opts, [clean_deck_name], extra_redactions=row_redactions
        )
        tags = ["Lucern", f"lucern::sk_{sync_key}"]
        clean_kc = _scrub_export_privacy_paths(
            item.get("kc_tag") or "", extra_redactions=row_redactions
        ).strip()
        clean_kc = re.sub(
            r"\[(?:redacted(?:-[a-z]+)?|local-url|local-path)\]",
            " ",
            clean_kc,
            flags=re.IGNORECASE,
        ).strip()
        if clean_kc:
            tags.append(re.sub(r"\s+", "_", clean_kc))
        notes.append(
            {
                "deckName": clean_deck_name,
                "modelName": "Basic",
                "fields": {"Front": front, "Back": back},
                "options": {"allowDuplicate": False},
                "tags": tags,
            }
        )
    added = _rpc("addNotes", {"notes": notes}) or []
    created_count = sum(1 for item in added if item is not None)
    return {
        "added": created_count,
        "pushed": created_count,
        "duplicates_or_skipped": max(0, len(notes) - created_count),
        "total": len(notes),
        "deck_name": clean_deck_name,
    }


# ── R83-B1: A4 Blank Self-Test Worksheet & 8-Slide Journal Club PPT Outline ───


def build_blank_self_test_markdown(
    rows: list[dict[str, Any]],
    *,
    title: str = "",
    language: str = "zh",
) -> str:
    """0-Token A4 Blank Self-Test Markdown (Questions first, Answer Key strictly separated at end)."""
    from deeptutor.notes.anki_export import extract_row_privacy_identifiers

    zh = (language or "zh").lower().startswith("zh")
    global_redactions = _collect_all_row_redactions(rows)
    resolved_title = _scrub_export_privacy_paths(
        (title or "").strip(), extra_redactions=global_redactions
    ) or (
        "Lucern A4 空白自测卷（先作答，后对答案）" if zh else "Lucern A4 Blank Self-Test Worksheet"
    )
    lines: list[str] = [
        f"# {resolved_title}",
        "",
        f"> {'题量' if zh else 'Items'}: {len(rows)} · {'姓名 / 日期' if zh else 'Name / Date'}: ____________________",
        "",
        "## " + ("第一部分：空白自测题" if zh else "Part I: Blank Self-Test"),
        "",
    ]
    for idx, item in enumerate(rows, 1):
        row_redactions = _merge_redactions(extract_row_privacy_identifiers(item), global_redactions)
        clean_cite = _scrub_export_privacy_paths(
            item.get("citation") or "", extra_redactions=row_redactions
        )
        cite = f" *({clean_cite})*" if clean_cite else ""
        clean_q = _scrub_export_privacy_paths(
            _strip_inline_data_uris_for_text(item["question"]), extra_redactions=row_redactions
        )
        lines.append(f"### {idx}. {clean_q}{cite}")
        choice_opts = _clean_choice_options(item.get("options"))
        if choice_opts:
            lines.append("")
            for k, v in sorted(choice_opts.items()):
                clean_v = _scrub_export_privacy_paths(
                    _strip_inline_data_uris_for_text(v), extra_redactions=row_redactions
                )
                lines.append(f"- [ ] **{k}.** {clean_v}")
        lines.extend(
            [
                "",
                "_" * 64,
                "",
                "_" * 64,
                "",
            ]
        )

    lines.extend(
        [
            "---",
            "",
            '<div style="page-break-before: always;"></div>',
            "",
            "## " + ("第二部分：参考答案与解析（附页）" if zh else "Part II: Answer Key & Explanations"),
            "",
        ]
    )
    for idx, item in enumerate(rows, 1):
        row_redactions = _merge_redactions(extract_row_privacy_identifiers(item), global_redactions)
        ans = (
            _scrub_export_privacy_paths(
                _strip_inline_data_uris_for_text(item.get("correct_answer") or ""),
                extra_redactions=row_redactions,
            )
            or "—"
        )
        exp = _scrub_export_privacy_paths(
            _strip_inline_data_uris_for_text(item.get("explanation") or ""),
            extra_redactions=row_redactions,
        )
        lines.append(f"- **Q{idx}**: {ans}")
        if exp:
            lines.append(f"  - {exp}")
    return "\n".join(lines) + "\n"


def _katex_print_head_tags():
    from deeptutor.utils.latex.print_math import local_math_styles

    return local_math_styles()


def build_blank_self_test_html(
    rows: list[dict[str, Any]],
    *,
    title: str = "",
    language: str = "zh",
    worksheet_id: str = "",
    include_qr: bool = True,
) -> str:
    """Standalone printable A4 MathML worksheet with optional unobtrusive header QR & clean Q1..QN anchors."""
    from deeptutor.notes.anki_export import extract_row_privacy_identifiers
    from deeptutor.services.practice.pocket_server import generate_qr_svg

    zh = (language or "zh").lower().startswith("zh")
    global_redactions = _collect_all_row_redactions(rows)
    resolved_title = _scrub_export_privacy_paths(
        (title or "").strip(), extra_redactions=global_redactions
    ) or (
        "Lucern A4 空白自测卷" if zh else "Lucern A4 Blank Self-Test Worksheet"
    )
    entry_ids = [int(item.get("id") or 0) for item in rows if int(item.get("id") or 0) > 0]
    ws_seed = ",".join(str(eid) for eid in entry_ids) or f"ws-{len(rows)}"
    resolved_ws_id = compute_worksheet_id(rows, worksheet_id=worksheet_id)
    qr_ids: list[int] = []
    # The scanner uses positions, so never shift an ID across a missing question.
    for item in rows[:40]:
        entry_id = int(item.get("id") or 0)
        if entry_id <= 0:
            break
        qr_ids.append(entry_id)
    truncated = len(qr_ids) < len(rows)
    qr_payload = {
        "v": 1,
        "kind": "lucern_worksheet",
        "ws": resolved_ws_id,
        "ids": qr_ids,
        "total": len(rows),
        "truncated": truncated,
    }
    qr_svg = (
        generate_qr_svg(json.dumps(qr_payload, separators=(",", ":")))
        if include_qr and qr_ids
        else ""
    )

    from deeptutor.utils.latex.print_math import printable_math

    q_blocks: list[str] = []
    a_blocks: list[str] = []
    failures: dict[int, set[str]] = {}
    for idx, item in enumerate(rows, 1):
        row_redactions = _merge_redactions(extract_row_privacy_identifiers(item), global_redactions)
        issues: set[str] = set()
        eid = int(item.get("id") or 0)
        opts_html = ""
        choice_opts = _clean_choice_options(item.get("options"))
        if choice_opts:
            opt_items = "".join(
                f"<li><strong>{html.escape(k)}.</strong> "
                f"{printable_math(_scrub_export_privacy_paths(_strip_inline_data_uris_for_text(_normalize_legacy_anki_math(v)), extra_redactions=row_redactions), failures=issues)}</li>"
                for k, v in sorted(choice_opts.items())
            )
            opts_html = f"<ul class='opts'>{opt_items}</ul>"
        clean_cite = _scrub_export_privacy_paths(
            item.get("citation") or "", extra_redactions=row_redactions
        )
        cite_html = f"<span class='cite'>{html.escape(clean_cite)}</span>" if clean_cite else ""
        scratch_lines = (
            "<div class='scratch'></div>"
            if choice_opts
            else "<div class='scratch'></div><div class='scratch'></div><div class='scratch'></div>"
        )
        id_badge = f" <span class='q-id'>#{eid}</span>" if eid > 0 else ""
        anchor_tag = f"<span class='q-anchor' data-q-index='{idx}' data-entry-id='{eid}'>[#Q{idx}]</span>{id_badge}"
        clean_q = _scrub_export_privacy_paths(
            _strip_inline_data_uris_for_text(_normalize_legacy_anki_math(item["question"])),
            extra_redactions=row_redactions,
        )
        q_blocks.append(
            f"<article class='q-card' data-entry-id='{eid}'>"
            f"<div class='q-head'>{anchor_tag} <strong>Q{idx}.</strong> {printable_math(clean_q, failures=issues)} {cite_html}</div>"
            f"{opts_html}<div class='answer-box'>{scratch_lines}</div>"
            f"</article>"
        )
        clean_exp = _scrub_export_privacy_paths(
            _strip_inline_data_uris_for_text(_normalize_legacy_anki_math(item.get("explanation") or "")),
            extra_redactions=row_redactions,
        )
        exp_html = (
            f"<div class='exp'>{printable_math(clean_exp, failures=issues)}</div>"
            if clean_exp
            else ""
        )
        clean_ans = (
            _scrub_export_privacy_paths(
                _strip_inline_data_uris_for_text(_normalize_legacy_anki_math(item.get("correct_answer") or "")),
                extra_redactions=row_redactions,
            )
            or "—"
        )
        a_blocks.append(
            f"<div class='a-row'><strong>Q{idx}:</strong> {printable_math(clean_ans, failures=issues)}{exp_html}</div>"
        )
        if issues:
            failures[idx] = issues

    notices = []
    if failures:
        numbers = ", ".join(f"Q{i}" for i in failures)
        missing = any("dependency" in reasons for reasons in failures.values())
        if zh:
            reason = "缺少公式渲染组件" if missing else "部分公式无法转换"
            notices.append(f"{reason}，以下题目或答案保留了原公式及定界符：{numbers}。")
        else:
            reason = (
                "Math renderer unavailable" if missing else "Some formulas could not be converted"
            )
            notices.append(
                f"{reason}. Original notation retained in questions or answers for {numbers}."
            )

    part1 = "第一部分：空白自测区" if zh else "Part I: Self-Test Questions"
    part2 = "第二部分：参考答案与解析" if zh else "Part II: Answer Key & Explanations"
    print_btn = "打印 / 另存 A4 PDF" if zh else "Print / Save A4 PDF"
    covered = f"Q1–Q{len(qr_ids)}"
    qr_caption = f"{'卷号' if zh else 'Sheet'} {resolved_ws_id} · {covered}"
    if include_qr and not qr_ids:
        notices.append(
            "题目缺少编号，未生成二维码。" if zh else "No QR code. Missing question IDs."
        )
    elif include_qr and truncated:
        notices.append(
            f"二维码映射已截断，仅覆盖 {covered}，共 {len(rows)} 题。"
            if zh
            else f"QR mapping truncated. Covers only {covered} of {len(rows)} questions."
        )
    notice_html = "".join(f'<p class="notice">{html.escape(msg)}</p>' for msg in notices)
    meta_line = (
        f"共 {len(rows)} 题 · 姓名：__________ · 日期：__________ · 得分：______"
        if zh
        else f"{len(rows)} items · Name: __________ · Date: __________ · Score: ______"
    )
    qr_block_html = (
        f'<div class="ws-qr" data-worksheet-qr="{html.escape(resolved_ws_id)}">'
        f"{qr_svg}"
        f'<span class="ws-qr-cap">{html.escape(qr_caption)}</span>'
        f"</div>"
        if include_qr and qr_svg
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="{'zh-CN' if zh else 'en'}">
<head>
<meta charset="utf-8" />
<title>{html.escape(resolved_title)}</title>
{_katex_print_head_tags()}
<style>
  @page {{ size: A4; margin: 18mm 16mm; }}
  body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #111827; line-height: 1.6; margin: 0 auto; max-width: 210mm; padding: 20px; background: #fff; }}
  @media print {{ body {{ padding: 0; }} .no-print {{ display: none !important; }} }}
  .topbar {{ display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }}
  .ws-qr {{ display: flex; flex-direction: column; align-items: center; gap: 2px; border: 1px solid #d1d5db; border-radius: 6px; padding: 4px 6px; }}
  .ws-qr svg {{ width: 58px; height: 58px; display: block; }}
  .ws-qr-cap {{ font-size: 9px; color: #4b5563; font-family: ui-monospace, monospace; }}
  .q-anchor {{ display: inline-block; font-family: ui-monospace, monospace; font-size: 10.5px; font-weight: 700; padding: 1px 5px; border: 1px solid #9ca3af; border-radius: 4px; color: #374151; margin-right: 4px; }}
  .answer-box {{ border-left: 2px solid #e5e7eb; padding-left: 10px; margin-top: 6px; }}
  .print-btn {{ border: 1px solid #111827; background: #111827; color: #fff; border-radius: 8px; padding: 6px 14px; font-size: 12.5px; font-weight: 600; cursor: pointer; }}
  h1 {{ font-size: 20px; margin: 0 0 6px; }}
  h2 {{ font-size: 15px; border-bottom: 1.5px solid #111827; padding-bottom: 4px; margin: 20px 0 12px; break-after: avoid; }}
  .meta {{ font-size: 12px; color: #4b5563; margin-bottom: 16px; }}
  .notice {{ font-size: 13px; font-weight: bold; }}
  .math-fallback {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
  .q-card, math[display="block"] {{ break-inside: avoid; page-break-inside: avoid; }}
  .q-card {{ margin-bottom: 18px; }}
  .q-head {{ font-size: 13.5px; white-space: pre-wrap; }}
  .cite {{ font-size: 11px; color: #6b7280; margin-left: 6px; }}
  .opts {{ list-style: none; padding-left: 16px; margin: 6px 0 10px; font-size: 13px; }}
  .scratch {{ border-bottom: 1px dashed #9ca3af; height: 26px; margin-top: 4px; }}
  .answer-key {{ page-break-before: always; break-before: page; }}
  .a-row {{ font-size: 12.5px; margin-bottom: 10px; break-inside: avoid; }}
  .exp {{ color: #374151; font-size: 12px; margin-top: 2px; padding-left: 14px; white-space: pre-wrap; }}
</style>
</head>
<body data-worksheet-id="{html.escape(resolved_ws_id)}" data-entry-ids="{html.escape(ws_seed)}">
  <div class="topbar">
    <div>
      <h1>{html.escape(resolved_title)}</h1>
      <div class="meta">{html.escape(meta_line)}</div>
    </div>
    <div style="display:flex;align-items:center;gap:10px;">
      <button type="button" class="print-btn no-print" onclick="window.print()">{html.escape(print_btn)}</button>
      {qr_block_html}
    </div>
  </div>
  {notice_html}
  <h2>{html.escape(part1)}</h2>
  {''.join(q_blocks)}
  <section class="answer-key">
    <h2>{html.escape(part2)}</h2>
    {''.join(a_blocks)}
  </section>
</body>
</html>
"""


def build_top20_frequent_worksheet_export(
    db_path: Path,
    *,
    material_id: str = "",
    kc_tag: str = "",
    grade_band: str = "",
    subject_id: str = "",
    module_id: str = "",
    misconception_code: str = "",
    title: str = "",
    language: str = "zh",
    limit: int = TOP20_FREQUENT_LIMIT,
    include_qr: bool = True,
    allowed_material_ids: set[str] | None = None,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Deterministically build the Top-20 frequent mistakes A4 self-test package."""
    requested_limit = max(1, min(int(limit), TOP20_FREQUENT_LIMIT))
    raw_rows = load_export_rows(
        db_path,
        scope="mistakes",
        preset=TOP20_FREQUENT_PRESET,
        material_id=material_id,
        kc_tag=kc_tag,
        grade_band=grade_band,
        subject_id=subject_id,
        module_id=module_id,
        misconception_code=misconception_code,
        limit=requested_limit,
        allowed_material_ids=allowed_material_ids,
        now_ts=now_ts,
    )
    items = sanitize_worksheet_export_rows(raw_rows)
    ws_id = compute_worksheet_id(items)
    zh = (language or "zh").lower().startswith("zh")
    resolved_title = (title or "").strip() or (
        f"Lucern 高频错题 A4 重做卷（Top {len(items)}）"
        if zh
        else f"Lucern Top {len(items)} Frequent Mistakes A4 Redo Worksheet"
    )
    html_doc = (
        build_blank_self_test_html(
            items,
            title=resolved_title,
            language=language,
            worksheet_id=ws_id,
            include_qr=include_qr,
        )
        if items
        else ""
    )
    md_doc = (
        build_blank_self_test_markdown(items, title=resolved_title, language=language)
        if items
        else ""
    )
    return {
        "preset": TOP20_FREQUENT_PRESET,
        "requested_limit": requested_limit,
        "actual_count": len(items),
        "total": len(items),
        "worksheet_id": ws_id,
        "title": _scrub_export_privacy_paths(
            resolved_title, extra_redactions=_collect_all_row_redactions(raw_rows)
        ),
        "items": items,
        "html": html_doc,
        "markdown": md_doc,
    }
