"""Zero-SSRF local loopback bridge for Umi-OCR and unified 4-tier OCR routing.

Security & Cold-Start Guarantees:
- Headless: 0 imports of ``fastapi``, ``starlette``, ``deeptutor.api``, or ``electron``.
- 0 top-level imports of heavy ML/PDF/CAS packages.
- Strict loopback-only URL validation: ``http`` scheme ONLY, no userinfo, hostname in
  ``{"127.0.0.1", "localhost", "::1"}``, and ``socket.getaddrinfo`` verified so EVERY
  resolved IP satisfies ``ipaddress.ip_address(ip).is_loopback``.
- All HTTP requests use ``httpx.AsyncClient(trust_env=False, follow_redirects=False)``.
- Zero startup probing: ``probe_umi_ocr`` is triggered lazily only on explicit call,
  bounded by a ``0.6s`` timeout, and cached for ``30s`` TTL.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import logging
import os
import socket
import struct
import time
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx

from deeptutor.services.ocr.formula_onnx import (
    PACK_ID as FORMULA_PACK_ID,
    is_local_formula_ocr_available,
    recognize_formula_png,
)

logger = logging.getLogger(__name__)

DEFAULT_UMI_OCR_URL = "http://127.0.0.1:1224"
UMI_OCR_ENV_VAR = "LUCERN_UMI_OCR_URL"
_ALLOWED_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_PROBE_TIMEOUT_SEC = 0.6
_PROBE_TTL_SEC = 30.0
_REDIRECT_STATUS_CODES: frozenset[int] = frozenset({301, 302, 303, 307, 308})

_PROBE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def clear_umi_ocr_probe_cache() -> None:
    """Clear the in-process Umi-OCR probe cache (for tests)."""
    _PROBE_CACHE.clear()


def validate_umi_ocr_url(raw_url: str | None = None) -> str:
    """Validate and normalize the Umi-OCR base URL under a strict loopback-only SSRF policy.

    Raises :class:`ValueError` on any non-HTTP scheme, userinfo, non-loopback hostname,
    DNS failure, or non-loopback resolved IP address.
    """
    if raw_url is None:
        candidate = os.environ.get(UMI_OCR_ENV_VAR, DEFAULT_UMI_OCR_URL)
        if not str(candidate or "").strip():
            candidate = DEFAULT_UMI_OCR_URL
    else:
        candidate = str(raw_url)

    clean = candidate.strip()
    if not clean:
        raise ValueError("Umi-OCR URL must not be empty.")

    try:
        parsed = urlsplit(clean)
        port_val = parsed.port
    except ValueError as exc:
        raise ValueError(f"Malformed Umi-OCR URL: {clean!r}") from exc

    if parsed.scheme.lower() != "http":
        raise ValueError(f"Umi-OCR URL must use strict 'http' scheme, got {parsed.scheme!r}.")

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("Umi-OCR URL must not contain userinfo credentials.")

    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("Umi-OCR URL must be a root origin without path, query, or fragment.")

    host = (parsed.hostname or "").strip().rstrip(".").lower()
    if not host or host not in _ALLOWED_LOOPBACK_HOSTS:
        raise ValueError(
            f"Umi-OCR hostname {host!r} rejected; only loopback ('127.0.0.1', 'localhost', '::1') is allowed."
        )

    eff_port = 80 if port_val is None else int(port_val)
    if not (1 <= eff_port <= 65535):
        raise ValueError(f"Invalid Umi-OCR port: {eff_port!r}")

    try:
        addr_infos = socket.getaddrinfo(host, eff_port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Failed to resolve Umi-OCR loopback host {host!r}: {exc}") from exc

    if not addr_infos:
        raise ValueError(f"No socket addresses resolved for Umi-OCR host {host!r}.")

    for info in addr_infos:
        sockaddr = info[4]
        ip_raw = str(sockaddr[0]).split("%", 1)[0].strip()
        try:
            ip_obj = ipaddress.ip_address(ip_raw)
        except ValueError as exc:
            raise ValueError(f"Invalid resolved IP {ip_raw!r} for Umi-OCR host {host!r}.") from exc
        if not ip_obj.is_loopback:
            raise ValueError(
                f"SSRF guard rejected non-loopback address {ip_raw!r} for Umi-OCR host {host!r}."
            )

    formatted_host = f"[{host}]" if ":" in host else host
    if port_val is None:
        return f"http://{formatted_host}"
    return f"http://{formatted_host}:{eff_port}"


async def probe_umi_ocr(
    *,
    force: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Lazily probe local Umi-OCR HTTP daemon with a 600ms timeout and 30s TTL cache."""
    now_wall = time.time()
    try:
        safe_url = validate_umi_ocr_url()
    except ValueError as exc:
        return {
            "available": False,
            "url": "",
            "reason": f"ssrf_rejected:{exc}",
            "checked_at": now_wall,
        }

    now_mono = time.monotonic()
    if not force and transport is None:
        cached = _PROBE_CACHE.get(safe_url)
        if cached is not None and (now_mono - cached[0]) < _PROBE_TTL_SEC:
            return dict(cached[1])

    available = False
    reason = "unreachable"
    timeout = httpx.Timeout(_PROBE_TIMEOUT_SEC, connect=_PROBE_TIMEOUT_SEC)
    try:
        async with httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=timeout,
            transport=transport,
        ) as client:
            resp = await client.get(f"{safe_url}/api/ocr/get_options")
        if resp.is_redirect or resp.status_code in _REDIRECT_STATUS_CODES:
            available = False
            reason = "redirect_rejected"
        elif resp.status_code == 200:
            available = True
            reason = "ok"
        else:
            available = False
            reason = f"http_{resp.status_code}"
    except (httpx.TimeoutException, TimeoutError, asyncio.TimeoutError):
        available = False
        reason = "timeout"
    except Exception as exc:
        available = False
        reason = f"unreachable:{type(exc).__name__}"

    result = {
        "available": available,
        "url": safe_url,
        "reason": reason,
        "checked_at": now_wall,
    }
    if transport is None:
        _PROBE_CACHE[safe_url] = (now_mono, dict(result))
    return result


def _format_umi_ocr_blocks(data: Any) -> str:
    """Sort Umi-OCR JSON block boxes in reading order and merge into clean Markdown."""
    if isinstance(data, str):
        return data.strip()
    if not isinstance(data, list) or not data:
        return ""

    items: list[tuple[float, float, float, str]] = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        txt = str(entry.get("text") or "").strip()
        if not txt:
            continue
        box = entry.get("box")
        if isinstance(box, list) and box and isinstance(box[0], (list, tuple)) and len(box[0]) >= 2:
            try:
                xs = [float(pt[0]) for pt in box]
                ys = [float(pt[1]) for pt in box]
                y_top = min(ys)
                y_bot = max(ys)
                x_left = min(xs)
                items.append((y_top, y_bot, x_left, txt))
                continue
            except (TypeError, ValueError, IndexError):
                pass
        items.append((0.0, 0.0, 0.0, txt))

    if not items:
        return ""

    # Sort primarily by y_top, secondarily by x_left
    items.sort(key=lambda t: (round(t[0] / 8.0), t[2]))

    lines: list[list[tuple[float, float, float, str]]] = []
    for item in items:
        y_top, y_bot, _x_left, _txt = item
        h = max(8.0, y_bot - y_top)
        if lines:
            prev = lines[-1][0]
            prev_h = max(8.0, prev[1] - prev[0])
            tol = max(h, prev_h) * 0.55
            if abs(y_top - prev[0]) <= tol:
                lines[-1].append(item)
                continue
        lines.append([item])

    paragraphs: list[str] = []
    prev_line_bot: float | None = None
    prev_line_h = 12.0
    for line in lines:
        line.sort(key=lambda t: t[2])
        line_text = " ".join(t[3] for t in line).strip()
        if not line_text:
            continue
        line_top = min(t[0] for t in line)
        line_bot = max(t[1] for t in line)
        line_h = max(8.0, line_bot - line_top)
        if prev_line_bot is not None and (line_top - prev_line_bot) > max(line_h, prev_line_h) * 1.1:
            paragraphs.append("")
        paragraphs.append(line_text)
        prev_line_bot = line_bot
        prev_line_h = line_h

    out_lines: list[str] = []
    for p in paragraphs:
        if p == "" and (not out_lines or out_lines[-1] == ""):
            continue
        out_lines.append(p)
    return "\n".join(out_lines).strip()


async def recognize_image_via_umi_ocr(
    png_bytes: bytes,
    *,
    timeout_sec: float = 20.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Recognize an image via the local loopback Umi-OCR ``POST /api/ocr`` endpoint."""
    if not png_bytes:
        return {
            "ok": False,
            "reason": "empty_image",
            "markdown": "",
            "text": "",
            "latex": "",
            "engine": "umi_ocr",
        }
    try:
        safe_url = validate_umi_ocr_url()
    except ValueError as exc:
        return {
            "ok": False,
            "reason": "ssrf_rejected",
            "detail": str(exc),
            "markdown": "",
            "text": "",
            "latex": "",
            "engine": "umi_ocr",
        }

    t0 = time.perf_counter()
    b64 = base64.b64encode(png_bytes).decode("ascii")
    payload = {"base64": b64, "options": {"data.format": "json"}}
    timeout = httpx.Timeout(max(0.5, float(timeout_sec)), connect=1.0)
    try:
        async with httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=timeout,
            transport=transport,
        ) as client:
            resp = await client.post(f"{safe_url}/api/ocr", json=payload)
        if resp.is_redirect or resp.status_code in _REDIRECT_STATUS_CODES:
            return {
                "ok": False,
                "reason": "redirect_rejected",
                "markdown": "",
                "text": "",
                "latex": "",
                "engine": "umi_ocr",
            }
        if resp.status_code != 200:
            return {
                "ok": False,
                "reason": f"http_{resp.status_code}",
                "markdown": "",
                "text": "",
                "latex": "",
                "engine": "umi_ocr",
            }
        body = resp.json()
    except (httpx.TimeoutException, TimeoutError, asyncio.TimeoutError):
        return {
            "ok": False,
            "reason": "timeout",
            "markdown": "",
            "text": "",
            "latex": "",
            "engine": "umi_ocr",
        }
    except Exception as exc:
        return {
            "ok": False,
            "reason": f"request_error:{type(exc).__name__}",
            "detail": str(exc),
            "markdown": "",
            "text": "",
            "latex": "",
            "engine": "umi_ocr",
        }

    code = body.get("code") if isinstance(body, dict) else None
    if code == 101:
        return {
            "ok": False,
            "reason": "empty_output",
            "markdown": "",
            "text": "",
            "latex": "",
            "engine": "umi_ocr",
        }
    if code != 100:
        return {
            "ok": False,
            "reason": f"umi_ocr_code_{code}",
            "markdown": "",
            "text": "",
            "latex": "",
            "engine": "umi_ocr",
        }

    markdown = _format_umi_ocr_blocks(body.get("data"))
    if not markdown:
        return {
            "ok": False,
            "reason": "empty_output",
            "markdown": "",
            "text": "",
            "latex": "",
            "engine": "umi_ocr",
        }

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": True,
        "markdown": markdown,
        "text": markdown,
        "latex": "",
        "engine": "umi_ocr",
        "elapsed_ms": elapsed_ms,
    }


def _inspect_vlm_availability() -> tuple[bool, str]:
    try:
        from deeptutor.services.llm.vision_bridge import (
            primary_llm_supports_vision,
            resolve_vision_client,
        )

        client, source_tag = resolve_vision_client()
        if client is not None:
            model_name = str(getattr(getattr(client, "config", None), "model", "") or source_tag)
            return True, model_name
        return bool(primary_llm_supports_vision()), ""
    except Exception:
        return False, ""


async def get_ocr_capabilities(*, force_probe: bool = False) -> dict[str, Any]:
    """Return offline & VLM OCR capability flags without performing startup probing."""
    local_formula = is_local_formula_ocr_available()
    probe = await probe_umi_ocr(force=force_probe)
    umi_avail = bool(probe.get("available"))
    vlm_avail, vlm_model_name = _inspect_vlm_availability()

    if local_formula:
        recommended_engine = "formula_onnx"
        recommended_mode = "auto"
    elif umi_avail:
        recommended_engine = "umi_ocr"
        recommended_mode = "text"
    elif vlm_avail:
        recommended_engine = "vlm"
        recommended_mode = "vlm"
    else:
        recommended_engine = "none"
        recommended_mode = "auto"

    return {
        "local_formula_ocr_available": local_formula,
        "umi_ocr_available": umi_avail,
        "umi_ocr_url": str(probe.get("url") or DEFAULT_UMI_OCR_URL),
        "umi_ocr_reason": str(probe.get("reason") or ""),
        "vlm_available": vlm_avail,
        "vlm_model_name": vlm_model_name,
        "active_pack_id": FORMULA_PACK_ID if local_formula else None,
        "recommended_engine": recommended_engine,
        "recommended_mode": recommended_mode,
    }


def _png_dimensions(raw_bytes: bytes) -> tuple[int, int]:
    """Parse PNG IHDR dimensions in O(1) without importing PIL."""
    if len(raw_bytes) >= 24 and raw_bytes[:8] == b"\x89PNG\r\n\x1a\n" and raw_bytes[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw_bytes[16:24])
        return int(w), int(h)
    return 0, 0


def _is_formula_like_crop(png_bytes: bytes) -> bool:
    w, h = _png_dimensions(png_bytes)
    if w <= 0 or h <= 0:
        return True
    aspect = w / max(1, h)
    # Wide formula strip or compact formula snippet
    if aspect >= 1.5 and h <= 360:
        return True
    if w <= 900 and h <= 320:
        return True
    return False


async def _call_vlm_ocr(png_bytes: bytes, *, language: str) -> dict[str, Any]:
    from deeptutor.reading.vision_ocr import _default_vision_call, _vision_prompts, get_vlm_page_semaphore

    sys_p, usr_p = _vision_prompts(is_crop=True, language=language)
    t0 = time.perf_counter()
    try:
        async with get_vlm_page_semaphore():
            called = await _default_vision_call(png_bytes, sys_p, usr_p)
    except (asyncio.TimeoutError, TimeoutError):
        return {"ok": False, "vision_required": False, "reason": "timeout", "markdown": "", "latex": "", "engine": "vlm"}
    except Exception as exc:
        return {
            "ok": False,
            "vision_required": False,
            "reason": f"vlm_error:{type(exc).__name__}",
            "markdown": "",
            "latex": "",
            "engine": "vlm",
        }
    if called is None:
        return {
            "ok": False,
            "vision_required": True,
            "reason": "vision_required",
            "markdown": "",
            "latex": "",
            "engine": "none",
        }
    markdown, model_used = called
    clean_md = (markdown or "").strip()
    if not clean_md:
        return {
            "ok": False,
            "vision_required": False,
            "reason": "empty_output",
            "markdown": "",
            "latex": "",
            "engine": model_used or "vlm",
        }
    return {
        "ok": True,
        "vision_required": False,
        "markdown": clean_md,
        "latex": "",
        "engine": model_used or "vlm",
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def build_ocr_wiki_ingest_payload(
    *,
    markdown: str,
    engine_used: str,
    png_bytes: bytes,
    material_id: str | None = None,
    page_1based: int | None = None,
    bbox_norm: list[float] | None = None,
    title: str = "",
) -> dict[str, Any]:
    """Construct an ``ExternalWikiClipInput``-compatible payload (zero mastery/FSRS mutation)."""
    source_kind = "umi_ocr" if engine_used == "umi_ocr" else "ocr_formula"
    digest = hashlib.sha256(png_bytes).hexdigest()[:16] if png_bytes else "empty"
    mid = str(material_id or "").strip()
    idempotency_key = f"{source_kind}:{mid or 'snip'}:{page_1based or 0}:{digest}"
    clean_title = str(title or "").strip()
    if not clean_title:
        clean_title = f"OCR Excerpt (p.{page_1based})" if page_1based else "OCR Excerpt"
    return {
        "source_kind": source_kind,
        "idempotency_key": idempotency_key,
        "title": clean_title,
        "excerpt_markdown": markdown,
        "material_id": mid,
        "page_1based": page_1based,
        "bbox_norm": [float(v) for v in bbox_norm] if bbox_norm else None,
        "fallback_quote": markdown[:240],
        "metadata": {
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
            "engine": engine_used,
        },
        "mutates_verified_mastered": False,
        "mutates_fsrs": False,
    }


async def extract_ocr_markdown(
    png_bytes: bytes,
    *,
    mode: Literal["auto", "formula", "text", "vlm"] = "auto",
    language: str = "zh",
    material_id: str | None = None,
    page_1based: int | None = None,
    locator: int | None = None,
    bbox_norm: list[float] | None = None,
    title: str = "",
    source_title: str = "",
    build_wiki_block: bool = True,
) -> dict[str, Any]:
    """4-tier zero-cost-first OCR extraction (`formula_onnx` / `umi_ocr` -> VLM)."""
    eff_page = page_1based if page_1based is not None else locator
    eff_title = str(title or source_title or "").strip()
    zh = str(language or "zh").lower().startswith("zh")

    if not png_bytes:
        return {
            "ok": False,
            "vision_required": False,
            "reason": "empty_image",
            "markdown": "",
            "latex": "",
            "engine": "none",
            "engine_used": "none",
            "elapsed_ms": 0.0,
        }

    t_start = time.perf_counter()
    res: dict[str, Any] | None = None

    async def _try_formula() -> dict[str, Any] | None:
        if not is_local_formula_ocr_available():
            return None
        out = await recognize_formula_png(png_bytes)
        if out.get("ok") and out.get("markdown"):
            return out
        return None

    async def _try_umi() -> dict[str, Any] | None:
        probe = await probe_umi_ocr()
        if not probe.get("available"):
            return None
        out = await recognize_image_via_umi_ocr(png_bytes)
        if out.get("ok") and out.get("markdown"):
            return out
        return None

    if mode == "formula":
        res = await _try_formula() or await _try_umi()
    elif mode == "text":
        res = await _try_umi() or await _try_formula()
    elif mode == "vlm":
        res = await _call_vlm_ocr(png_bytes, language=language)
    else:  # auto
        if _is_formula_like_crop(png_bytes):
            res = await _try_formula() or await _try_umi()
        else:
            res = await _try_umi() or await _try_formula()

    if res is None and mode != "vlm":
        vlm_res = await _call_vlm_ocr(png_bytes, language=language)
        if vlm_res.get("ok"):
            res = vlm_res
        elif not vlm_res.get("vision_required", True):
            res = vlm_res

    if res is not None and res.get("ok"):
        engine_used = str(res.get("engine") or "rapid_latex_onnx")
        markdown = str(res.get("markdown") or "").strip()
        latex = str(res.get("latex") or "").strip()
        elapsed_ms = float(res.get("elapsed_ms") or round((time.perf_counter() - t_start) * 1000.0, 2))
        out: dict[str, Any] = {
            "ok": True,
            "vision_required": False,
            "markdown": markdown,
            "latex": latex,
            "engine": engine_used,
            "engine_used": engine_used,
            "elapsed_ms": elapsed_ms,
            "reason": "",
        }
        if build_wiki_block:
            out["wiki_ingest_payload"] = build_ocr_wiki_ingest_payload(
                markdown=markdown,
                engine_used=engine_used,
                png_bytes=png_bytes,
                material_id=material_id,
                page_1based=eff_page,
                bbox_norm=bbox_norm,
                title=eff_title,
            )
        return out

    reason = str((res or {}).get("reason") or "vision_required")
    vision_req = bool((res or {}).get("vision_required", True))
    return {
        "ok": False,
        "vision_required": vision_req,
        "reason": reason,
        "markdown": "",
        "latex": "",
        "engine": "none",
        "engine_used": "none",
        "elapsed_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
        "message": (
            "未检测到本地离线 OCR 引擎或本机 Umi-OCR，且尚未配置视觉模型（VLM）。"
            if zh
            else "No local offline OCR pack, Umi-OCR daemon, or Vision model (VLM) is available."
        ),
    }


__all__ = [
    "DEFAULT_UMI_OCR_URL",
    "UMI_OCR_ENV_VAR",
    "build_ocr_wiki_ingest_payload",
    "clear_umi_ocr_probe_cache",
    "extract_ocr_markdown",
    "get_ocr_capabilities",
    "probe_umi_ocr",
    "recognize_image_via_umi_ocr",
    "validate_umi_ocr_url",
]
